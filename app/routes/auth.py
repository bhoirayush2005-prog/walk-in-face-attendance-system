"""
Step 10: Authentication routes (login, logout, forgot password, reset password).
Handles both Admin login (by username) and Student login (by email).
"""

from flask import current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user, logout_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.extensions import db
from app.face_engine.cache import face_cache
from app.models import Admin, User
from app.utils.security import get_client_ip, is_valid_email, rate_limiter


def _make_reset_serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])


def register_auth_routes(app):
    @app.route("/")
    def index():
        # Send already-signed-in users straight to their home page
        if current_user.is_authenticated:
            if getattr(current_user, "role", None) == "admin":
                return redirect(url_for("admin_dashboard"))
            return redirect(url_for("student_attendance"))
        return redirect(url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        role = request.values.get("role", "student")
        if role not in ("student", "admin"):
            role = "student"

        if request.method == "POST":
            identifier = (request.form.get("identifier") or "").strip()
            password = request.form.get("password") or ""
            remember = bool(request.form.get("remember"))
            max_pw = current_app.config["MAX_PASSWORD_LENGTH"]

            rl_key = f"login:{get_client_ip()}:{role}:{identifier.lower()[:80]}"
            if rate_limiter.is_limited(rl_key, limit=10, window_sec=300, redis_client=face_cache.client):
                flash("Too many failed sign-in attempts. Please wait 5 minutes and try again.", "error")
                return render_template("auth/login.html", role=role, identifier=identifier), 429

            if len(password) > max_pw:
                rate_limiter.hit(rl_key, limit=10, window_sec=300, redis_client=face_cache.client)
                flash(
                    "Invalid credentials. Check your "
                    + ("username" if role == "admin" else "email")
                    + " and password.",
                    "error",
                )
                return render_template("auth/login.html", role=role, identifier=identifier)

            # Look up either Admin (by username) or Student (by email)
            account = None
            if role == "admin":
                account = Admin.query.filter_by(username=identifier).first()
            else:
                account = User.query.filter(
                    db.func.lower(User.email) == identifier.lower()
                ).first()

            if account is None or not account.check_password(password):
                rate_limiter.hit(rl_key, limit=10, window_sec=300, redis_client=face_cache.client)
                flash(
                    "Invalid credentials. Check your "
                    + ("username" if role == "admin" else "email")
                    + " and password.",
                    "error",
                )
                return render_template(
                    "auth/login.html",
                    role=role,
                    identifier=identifier,
                )

            rate_limiter.reset(rl_key, redis_client=face_cache.client)
            # Prevent session fixation / stale role state when switching accounts
            session.clear()
            session.permanent = True
            login_user(account, remember=remember)
            if role == "admin":
                return redirect(url_for("admin_dashboard"))
            return redirect(url_for("student_attendance"))

        return render_template("auth/login.html", role=role)

    @app.route("/logout", methods=["POST"])
    def logout():
        logout_user()
        session.clear()
        flash("You have been signed out.", "info")
        return redirect(url_for("login"))

    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        if request.method == "POST":
            rl_key = f"forgot:{get_client_ip()}"
            if not rate_limiter.hit(rl_key, limit=5, window_sec=900, redis_client=face_cache.client):
                return (
                    render_template(
                        "auth/forgot.html",
                        email=(request.form.get("email") or "").strip().lower(),
                        errors={"email": "Too many reset requests. Please wait 15 minutes."},
                    ),
                    429,
                )

            email = (request.form.get("email") or "").strip().lower()
            if not is_valid_email(email):
                return render_template(
                    "auth/forgot.html",
                    email=email,
                    errors={"email": "Please enter a valid email address."},
                )

            # Generate a 30-minute single-use signed reset link (only if student email exists)
            student = User.query.filter(db.func.lower(User.email) == email).first()
            if student:
                payload = {"email": student.email, "ph": student.password_hash[-12:]}
                token = _make_reset_serializer().dumps(payload, salt="pw-reset")
                reset_link = url_for("reset_password", token=token, _external=True)
                # In local college setup without SMTP, log link only when enabled
                if current_app.config.get("LOG_RESET_LINKS"):
                    current_app.logger.info("Password reset link for %s: %s", email, reset_link)

            return render_template("auth/reset_sent.html", email=email)

        return render_template("auth/forgot.html", email="", errors={})

    @app.route("/reset-password/<token>", methods=["GET", "POST"])
    def reset_password(token):
        serializer = _make_reset_serializer()
        try:
            # Link expires after 1800 seconds (30 minutes)
            payload = serializer.loads(token, salt="pw-reset", max_age=1800)
        except (SignatureExpired, BadSignature):
            return render_template("auth/reset_password.html", expired=True)

        if isinstance(payload, dict):
            email = (payload.get("email") or "").strip().lower()
            pw_fp = payload.get("ph")
        else:
            return render_template("auth/reset_password.html", expired=True)

        student = User.query.filter(db.func.lower(User.email) == email).first()
        if not student or not pw_fp or student.password_hash[-12:] != pw_fp:
            return render_template("auth/reset_password.html", expired=True)

        if request.method == "POST":
            password = request.form.get("password") or ""
            confirm_password = request.form.get("confirm_password") or ""
            min_pw = current_app.config["MIN_PASSWORD_LENGTH"]
            max_pw = current_app.config["MAX_PASSWORD_LENGTH"]
            errors = {}

            if len(password) < min_pw:
                errors["password"] = f"Use at least {min_pw} characters."
            elif len(password) > max_pw:
                errors["password"] = f"Use at most {max_pw} characters."
            if password != confirm_password:
                errors["confirm_password"] = "Passwords do not match."

            if errors:
                return render_template(
                    "auth/reset_password.html",
                    expired=False,
                    errors=errors,
                )

            student.set_password(password)
            db.session.commit()
            flash("Password updated. Please sign in.", "success")
            return redirect(url_for("login", role="student"))

        return render_template("auth/reset_password.html", expired=False, errors={})
