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

    # --- Reject oversized request bodies immediately before JSON/form parsing ---
    @app.before_request
    def enforce_max_content_length():
        limit = app.config.get("MAX_CONTENT_LENGTH")
        if limit and request.content_length and request.content_length > limit:
            if request.is_json or request.path.startswith(("/admin/capture-face", "/admin/register", "/admin/save-encoding")):
                return jsonify(status="error", message="Uploaded payload is too large."), 413
            return (
                render_template(
                    "errors/error.html",
                    code=413,
                    title="Request too large",
                    message="The submitted data exceeded the maximum allowed size.",
                    home_url=url_for("index"),
                ),
                413,
            )

    # --- Security response headers ---
    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(self), microphone=(), geolocation=()"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: blob:; "
            "media-src 'self' blob:; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'",
        )
        if not request.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    # Warn if insecure defaults are still active
    if app.config["SECRET_KEY"] == "dev-change-this-secret-key-2026":
        app.logger.warning(
            "SECURITY: Using default SECRET_KEY. Set a strong SECRET_KEY in .env for production."
        )
    if app.config["DEFAULT_ADMIN_PASSWORD"] == "admin123":
        app.logger.warning(
            "SECURITY: Using default ADMIN_PASSWORD. Set a strong ADMIN_PASSWORD in .env."
        )

    # --- Attach all routes ---
    register_all_routes(app)

    # --- Handle expired/missing CSRF tokens gracefully ---
    @app.errorhandler(CSRFError)
    def handle_csrf_error(_err):
        if request.is_json or request.path.startswith("/attendance/"):
            return jsonify(status="error", message="Session expired. Please sign in again."), 403
        flash("Your session expired. Please try again.", "error")
        return redirect(request.referrer or url_for("login"))

    @app.errorhandler(413)
    def payload_too_large(_err):
        if request.is_json or request.path.startswith("/admin/capture-face"):
            return jsonify(status="error", message="Uploaded payload is too large."), 413
        return (
            render_template(
                "errors/error.html",
                code=413,
                title="Request too large",
                message="The submitted data exceeded the maximum allowed size.",
                home_url=url_for("index"),
            ),
            413,
        )

    @app.errorhandler(429)
    def too_many_requests(_err):
        if request.is_json:
            return jsonify(status="error", message="Too many requests. Please slow down."), 429
        return (
            render_template(
                "errors/error.html",
                code=429,
                title="Too many requests",
                message="You have made too many requests. Please wait a moment and try again.",
                home_url=url_for("index"),
            ),
            429,
        )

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
        db.session.rollback()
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
        _ensure_sqlite_schema(app)
        _seed_default_admin(app)
        # Close any stale active live sessions left over from a previous run/restart
        LiveSession.query.filter_by(is_active=True).update(
            {"is_active": False, "ended_at": datetime.now()}
        )
        db.session.commit()

        if load_ai_models:
            _init_ai_models(app)

        # Always attach app to event_worker (enables direct DB fallback when Redis is absent)
        event_worker.set_app(app)

        # Init Redis vector index + Stage 7 DB worker (graceful RAM fallback if Redis is down)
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
            event_worker.init_and_start(
                app=app,
                redis_client=face_cache.client,
                stream_name=app.config["REDIS_STREAM_NAME"],
                group_name=app.config["REDIS_STREAM_GROUP"],
                batch_size=app.config["EVENT_BATCH_SIZE"],
                block_ms=app.config["EVENT_BLOCK_MS"],
            )
        except Exception as exc:
            app.logger.warning(
                "Redis unavailable (%s). Using in-memory vector cache & direct DB fallback.",
                exc,
            )

        # Always preload active faces and today's attendance into Redis or RAM cache
        face_cache.reload_faces_from_db(db.session, User, FaceEncoding)
        face_cache.reload_today_attendance(db.session, AttendanceLog, User)

    return app


def _ensure_sqlite_schema(app):
    """Upgrade legacy SQLite attendance_logs table missing period_id/session_id/camera_id."""
    if db.engine.dialect.name != "sqlite":
        return

    with db.engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(attendance_logs)")}
        if not cols:
            return
        if {"period_id", "session_id", "camera_id"}.issubset(cols):
            return

        app.logger.info("Migrating SQLite attendance_logs schema (period_id, session_id, camera_id)...")
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        try:
            conn.exec_driver_sql(
                """
                CREATE TABLE attendance_logs_new (
                    id INTEGER NOT NULL PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    attendance_date DATE NOT NULL,
                    period_id INTEGER NOT NULL DEFAULT 1,
                    session_id INTEGER,
                    camera_id VARCHAR(64) NOT NULL DEFAULT 'cam_door_1',
                    check_in_time TIME NOT NULL,
                    status VARCHAR(16) NOT NULL DEFAULT 'present',
                    match_confidence FLOAT,
                    created_at DATETIME NOT NULL,
                    CONSTRAINT uq_user_date_period UNIQUE (user_id, attendance_date, period_id),
                    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
                    FOREIGN KEY(session_id) REFERENCES live_sessions (id) ON DELETE SET NULL
                )
                """
            )
            period_expr = "period_id" if "period_id" in cols else "1"
            session_expr = "session_id" if "session_id" in cols else "NULL"
            camera_expr = "camera_id" if "camera_id" in cols else "'cam_door_1'"
            conn.exec_driver_sql(
                f"""
                INSERT INTO attendance_logs_new
                    (id, user_id, attendance_date, period_id, session_id, camera_id, check_in_time, status, match_confidence, created_at)
                SELECT
                    id, user_id, attendance_date, {period_expr}, {session_expr}, {camera_expr}, check_in_time, status, match_confidence, created_at
                FROM attendance_logs
                """
            )
            conn.exec_driver_sql("DROP TABLE attendance_logs")
            conn.exec_driver_sql("ALTER TABLE attendance_logs_new RENAME TO attendance_logs")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_attendance_logs_user_id ON attendance_logs (user_id)")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_attendance_logs_attendance_date ON attendance_logs (attendance_date)")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_attendance_logs_period_id ON attendance_logs (period_id)")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_attendance_logs_session_id ON attendance_logs (session_id)")
        finally:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")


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
    except Exception as exc:
        app.logger.warning("AI models not loaded yet: %s", exc)
