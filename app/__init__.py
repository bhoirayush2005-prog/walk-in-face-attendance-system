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

import os

from flask import Flask, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from app.config import Config
from app.extensions import bcrypt, csrf, db, login_manager
from app.face_engine.cache import face_cache
from app.face_engine.detector import face_engine
from app.face_engine.liveness import liveness_checker
from app.models import Admin, AttendanceLog, FaceEncoding, User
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
        }

   