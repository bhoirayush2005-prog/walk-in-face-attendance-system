"""
Step 1: App Factory (the main assembly line that builds the Flask app).

Order of setup when the server starts:
1. Load settings from Config.
2. Connect database, password hasher, login manager, and CSRF guard.
3. Register all routes and error pages.
4. Create database tables and a default admin account if empty.
5. Preload active face encodings + today's attendance into fast RAM cache.
6. Load the 3 AI models (YuNet, SFace, MediaPipe) ONCE so every frame is fast.
"""

from datetime import datetime
import logging
import os

from flask import Flask, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf.csrf import CSRFError

from app.config import Config
from app.extensions import bcrypt, csrf, db, login_manager
from app.face_engine.cache import face_cache
from app.face_engine.detector import face_engine
from app.face_engine.embedder import face_embedder
from app.face_engine.event_worker import event_worker
from app.face_engine.liveness import liveness_checker
from app.models import Admin, AttendanceLog, FaceEncoding, LiveSession, User
from app.routes import register_all_routes


def create_app(config_class=Config, load_ai_models=True):
    # Point Flask to the existing templates/ and static/ folders in the project root
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    app = Flask(
        __name__,
        template_folder=os.path.join(project_root, "templates"),
        static_folder=os.path.join(project_root, "static"),
        instance_path=os.path.join(project_root, "instance"),
    )
    app.config.from_object(config_class)

    # Make sure the instance folder exists for SQLite database storage
    os.makedirs(app.instance_path, exist_ok=True)

    # --- Attach Flask extensions ---
    db.init_app(app)
    bcrypt.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    # --- Teach Flask-Login how to reload either an Admin or a Student ---
    @login_manager.user_loader
    def load_user(user_key):
        if not user_key or ":" not in user_key:
            return None
        role, raw_id = user_key.split(":", 1)
        try:
            obj_id = int(raw_id)
        except ValueError:
            return None

        if role == "admin":
            return db.session.get(Admin, obj_id)
        if role == "student":
            return db.session.get(User, obj_id)
        return None

    @login_manager.unauthorized_handler
    def handle_unauthorized():
        if request.is_json:
            return jsonify(status="error", message="Please sign in."), 401
        return redirect(url_for("login"))

    # --- Variables shared across every HTML template ---
    @app.context_processor
    def inject_template_globals():
        return {
            "session_user": current_user if current_user.is_authenticated else None,
            "academic_year": app.config["ACADEMIC_YEAR"],
            "blink_required": app.config["REQUIRE_BLINK_LIVENESS"],
        }

    # Ensure INFO logs (like local password reset links) are visible in Waitress/console
    if app.logger.level == logging.NOTSET or app.logger.level > logging.INFO:
        app.logger.setLevel(logging.INFO)

    # --- Attach all routes ---
    register_all_routes(app)

    # --- Handle expired/missing CSRF tokens gracefully ---
    @app.errorhandler(CSRFError)
    def handle_csrf_error(_err):
        if request.is_json:
            return jsonify(status="error", message="Session expired. Please sign in again."), 403
        flash("Your session expired. Please try again.", "error")
        return redirect(request.referrer or url_for("login"))

    # --- Friendly 404 and 500 error pages ---
    @app.errorhandler(404)
    def page_not_found(_err):
        return (
            render_template(
                "errors/error.html",
                code=404,
                title="Page not found",
                message="The page you are looking for does not exist or has been moved.",
                home_url=url_for("index"),
            ),
            404,
        )

    @app.errorhandler(500)
    def server_error(_err):
        return (
            render_template(
                "errors/error.html",
                code=500,
                title="Something went wrong",
                message="An unexpected error occurred. Please try again.",
                home_url=url_for("index"),
            ),
            500,
        )
    with app.app_context():
        db.create_all()
        _seed_default_admin(app)
        # Close any stale active live sessions left over from a previous run/restart
        LiveSession.query.filter_by(is_active=True).update(
            {"is_active": False, "ended_at": datetime.now()}
        )
        db.session.commit()

        if load_ai_models:
            _init_ai_models(app)

        # Init Redis vector index + Stage 7 DB worker
        try:
            face_cache.init_redis(
                redis_url=app.config["REDIS_URL"],
                max_connections=app.config["REDIS_MAX_CONNECTIONS"],
                index_name=app.config["REDIS_VECTOR_INDEX"],
                prefix=app.config["REDIS_VECTOR_PREFIX"],
                index_type=app.config["REDIS_VECTOR_INDEX_TYPE"],
                dim=app.config["EMBEDDING_DIM"],
                vote_n=app.config["VOTE_N"],
                vote_m=app.config["VOTE_M"],
                cooldown_sec=app.config["ATTENDANCE_COOLDOWN_SEC"],
            )
            face_cache.reload_faces_from_db(db.session, User, FaceEncoding)
            face_cache.reload_today_attendance(db.session, AttendanceLog, User)

            event_worker.init_and_start(
                app=app,
                redis_client=face_cache.client,
                stream_name=app.config["REDIS_STREAM_NAME"],
                group_name=app.config["REDIS_STREAM_GROUP"],
                batch_size=app.config["EVENT_BATCH_SIZE"],
                block_ms=app.config["EVENT_BLOCK_MS"],
            )
        except Exception as exc:
            app.logger.warning("Redis/event_worker not connected yet: %s", exc)

    return app


def _seed_default_admin(app):
    if Admin.query.first() is not None:
        return
    admin = Admin(
        username=app.config["DEFAULT_ADMIN_USERNAME"],
        name=app.config["DEFAULT_ADMIN_NAME"],
    )
    admin.set_password(app.config["DEFAULT_ADMIN_PASSWORD"])
    db.session.add(admin)
    db.session.commit()


def _init_ai_models(app):
    """Load SCRFD, MiniFASNet, and MobileFaceNet ONNX models once."""
    try:
        face_engine.init_model(
            model_path=app.config["SCRFD_MODEL_PATH"],
            input_size=app.config["DETECTION_INPUT_SIZE"],
            score_threshold=app.config["DETECTION_SCORE_THRESHOLD"],
            nms_threshold=app.config["DETECTION_NMS_THRESHOLD"],
            min_face_pixels=app.config["MIN_FACE_PIXELS"],
            min_blur_variance=app.config["MIN_BLUR_VARIANCE"],
            live_min_blur_variance=app.config["LIVE_MIN_BLUR_VARIANCE"],
            max_roll_deg=app.config["MAX_ROLL_DEG"],
            max_yaw_ratio=app.config["MAX_YAW_RATIO"],
            min_pitch_ratio=app.config["MIN_PITCH_RATIO"],
            max_pitch_ratio=app.config["MAX_PITCH_RATIO"],
            use_cuda=app.config["USE_CUDA"],
        )
        liveness_checker.init_model(
            model_path=app.config["MINIFASNET_MODEL_PATH"],
            threshold=app.config["LIVENESS_THRESHOLD"],
            window_frames=app.config["LIVENESS_WINDOW_FRAMES"],
            min_samples=app.config["LIVENESS_MIN_SAMPLES"],
            crop_scale=app.config["LIVENESS_CROP_SCALE"],
            real_class_idx=app.config["LIVENESS_REAL_CLASS_IDX"],
            use_cuda=app.config["USE_CUDA"],
        )
        face_embedder.init_model(
            model_path=app.config["MOBILEFACENET_MODEL_PATH"],
            dim=app.config["EMBEDDING_DIM"],
            max_batch_size=app.config["EMBED_BATCH_SIZE"],
            max_wait_ms=app.config["EMBED_MAX_WAIT_MS"],
            use_cuda=app.config["USE_CUDA"],
        )
    except FileNotFoundError as exc:
        app.logger.warning("AI models not loaded yet: %s", exc)
