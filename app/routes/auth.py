"""
Step 10: Authentication routes (login, logout, forgot password, reset password).
Handles both Admin login (by username) and Student login (by email).
"""

from flask import current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.extensions import db
from app.models import Admin, User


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

            # Look up either Admin (by username) or Student (by email)
            account = None
            if role == "admin":
                account = Admin.query.filter_by(username=identifier).first()
            else:
                account = User.query.filter(
                    db.func.lower(User.email) == identifier.lower()
                ).first()

            if account is None or not account.check_password(password):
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

            login_user(account, remember=remember)
            if role == "admin":
                return redirect(url_for("admin_dashboard"))
            return redirect(url_for("student_attendance"))

        return render_template("auth/login.html", role=role)

    @app.route("/logout")
    def logout():
        logout_user()
        return redirect(url_for("login"))

    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        if request.method == "POST":
            email = (request.form.get("email") or "").strip().lower()
            if not email:
                return render_template(
                    "auth/forgot.html",
                    email=email,
                    errors={"email": "Please enter your email address."},
                )

            # Generate a 30-minute signed reset link (only if student email exists)
            student = User.query.filter(db.func.lower(User.email) == email).first()
            if student:
                token = _make_reset_serializer().dumps(student.email, salt="pw-reset")
                reset_link = url_for("reset_password", token=token, _external=True)
                # In local college setup without SMTP, print link in terminal for testing
                current_app.logger.info("Password reset link for %s: %s", email, reset_link)

            return render_template("auth/reset_sent.html", email=email)

        return render_template("auth/forgot.html", email="", errors={})

    @app.route("/reset-password/<token>", methods=["GET", "POST"])
    def reset_password(token):
        serializer = _make_reset_serializer()
        try:
            # Link expires after 1800 seconds (30 minutes)
            email = serializer.loads(token, salt="pw-reset", max_age=1800)
        except (SignatureExpired, BadSignature):
            return render_template("auth/reset_password.html", expired=True)

        student = User.query.filter(db.func.lower(User.email) == email.lower()).first()
        if not student:
            return render_template("auth/reset_password.html", expired=True)

        if request.method == "POST":
            password = request.form.get("password") or ""
            confirm_password = request.form.get("confirm_password") or ""
            errors = {}

            if len(password) < 6:
                errors["password"] = "Use at least 6 characters."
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
