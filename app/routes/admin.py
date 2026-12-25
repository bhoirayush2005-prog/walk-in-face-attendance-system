"""
Step 11: Administrator routes.
Covers dashboard, student registration, 5-pose face capture, user management,
re-capture, live session start/stop, and Excel/PDF reports.
"""

from datetime import date, datetime
import io
import math

from flask import (
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.face_engine.cache import face_cache
from app.face_engine.detector import face_engine
from app.face_engine.embedder import face_embedder
from app.face_engine.liveness import liveness_checker
from app.face_engine.pipeline import attendance_pipeline
from app.models import AttendanceLog, FaceEncoding, LiveSession, User
from app.utils.decorators import admin_required
from app.utils.reports import build_excel_report, build_pdf_report
from app.utils.security import get_client_ip, is_valid_email, rate_limiter

POSE_LABELS = ["Look straight", "Slight left", "Slight right", "Slight up", "Slight down"]


def _format_user_dict(user):
    """Turn a User database row into the exact dict the HTML templates expect."""
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "roll_no": user.roll_no,
        "division": user.division,
        "samples": len(user.encodings),
        "is_active": user.is_active_student,
        "registered_at": user.created_at.strftime("%d %b %Y"),
    }


def _get_today_stats():
    """Calculate live today stats for the admin dashboard and live page."""
    today = date.today()
    total_active = User.query.filter_by(is_active_student=True).count()
    present_count, late_count = face_cache.get_today_counts()
    absent_count = max(0, total_active - present_count)

    recent_logs = (
        db.session.query(AttendanceLog, User)
        .join(User, User.id == AttendanceLog.user_id)
        .filter(
            AttendanceLog.attendance_date == today,
            User.is_active_student.is_(True),
        )
        .order_by(AttendanceLog.created_at.desc())
        .limit(8)
        .all()
    )

    recent = [
        {
            "name": user.name,
            "roll_no": user.roll_no,
            "division": user.division,
            "date": log.attendance_date.strftime("%d %b %Y"),
            "time": log.check_in_time.strftime("%I:%M %p"),
            "status": log.status,
        }
        for log, user in recent_logs
    ]

    stats = {
        "total": total_active,
        "present": present_count,
        "absent": absent_count,
        "late": late_count,
        "division": "All Divisions",
    }
    return stats, recent


def _parse_encodings(encodings, required, expected_dim=512):
    """Validate and L2-normalize at least `required` finite non-zero float vectors."""
    if not isinstance(encodings, list) or len(encodings) < required:
        return None, f"Please capture all {required} face samples."

    cleaned = []
    for vec in encodings[:required]:
        if not isinstance(vec, (list, tuple)) or len(vec) != expected_dim:
            return None, "Invalid face encoding data. Please re-capture face samples."
        try:
            floats = [float(x) for x in vec]
        except (TypeError, ValueError):
            return None, "Invalid face encoding data. Please re-capture face samples."
        if not all(math.isfinite(x) for x in floats):
            return None, "Invalid face encoding data. Please re-capture face samples."
        norm = math.sqrt(sum(x * x for x in floats))
        if norm < 1e-6:
            return None, "Invalid face encoding data. Please re-capture face samples."
        cleaned.append([x / norm for x in floats])
    return cleaned, None


def _save_user_encodings(user_id, cleaned_vectors):
    """Create FaceEncoding rows for a user inside the current transaction."""
    for idx, vec in enumerate(cleaned_vectors):
        pose = POSE_LABELS[idx] if idx < len(POSE_LABELS) else f"Sample {idx + 1}"
        enc = FaceEncoding(user_id=user_id, pose_name=pose)
        enc.set_vector(vec)
        db.session.add(enc)


def register_admin_routes(app):
    # -------------------- DASHBOARD --------------------

    @app.route("/admin/dashboard")
    @admin_required
    def admin_dashboard():
        stats, recent = _get_today_stats()
        live_active = LiveSession.query.filter_by(is_active=True).first() is not None
        return render_template(
            "admin/dashboard.html",
            stats=stats,
            recent=recent,
            today=date.today().strftime("%d %b %Y"),
            live_active=live_active,
        )

    # -------------------- REGISTRATION & FACE CAPTURE --------------------

    @app.route("/admin/register", methods=["GET", "POST"])
    @admin_required
    def admin_register():
        divisions = current_app.config["DIVISIONS"]

        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            name = (data.get("name") or "").strip()
            roll_no = (data.get("roll_no") or "").strip().upper()
            email = (data.get("email") or "").strip().lower()
            division = (data.get("division") or divisions[0]).strip()
            password = data.get("password") or ""
            confirm_password = data.get("confirm_password") or ""
            encodings = data.get("encodings") or []

            errors = {}
            min_pw = current_app.config["MIN_PASSWORD_LENGTH"]
            max_pw = current_app.config["MAX_PASSWORD_LENGTH"]
            if not name:
                errors["name"] = "Enter the student’s full name."
            elif len(name) > 120:
                errors["name"] = "Name must be 120 characters or fewer."
            if not roll_no:
                errors["roll_no"] = "Enter a roll number."
            elif len(roll_no) > 32:
                errors["roll_no"] = "Roll number must be 32 characters or fewer."
            elif User.query.filter(db.func.upper(User.roll_no) == roll_no).first():
                errors["roll_no"] = "This roll number is already registered."

            if not is_valid_email(email):
                errors["email"] = "Enter a valid email address."
            elif User.query.filter(db.func.lower(User.email) == email).first():
                errors["email"] = "This email is already registered."

            if division not in divisions:
                errors["division"] = "Select a valid division."
            if len(password) < min_pw:
                errors["password"] = f"Use at least {min_pw} characters."
            elif len(password) > max_pw:
                errors["password"] = f"Use at most {max_pw} characters."
            if password != confirm_password:
                errors["confirm_password"] = "Passwords do not match."

            if errors:
                return jsonify(status="error", errors=errors)

            required = current_app.config["REQUIRED_FACE_SAMPLES"]
            cleaned_vectors, enc_err = _parse_encodings(
                encodings, required, expected_dim=current_app.config["EMBEDDING_DIM"]
            )
            if enc_err:
                return jsonify(status="error", message=enc_err)

            # Save student and their 5 pose encodings in one safe database transaction
            student = User(
                name=name,
                roll_no=roll_no,
                email=email,
                division=division,
                is_active_student=True,
            )
            student.set_password(password)
            db.session.add(student)
            try:
                db.session.flush()  # Gets student.id before committing
                _save_user_encodings(student.id, cleaned_vectors)
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                return jsonify(
                    status="error",
                    message="Roll number or email is already registered.",
                ), 409

            # Refresh the RAM cache immediately so the student can walk in right now!
            face_cache.sync_user_vectors(student, cleaned_vectors)

            return jsonify(
                status="ok",
                user={
                    "name": student.name,
                    "roll_no": student.roll_no,
                    "division": student.division,
                    "email": student.email,
                },
            )

        return render_template("admin/register.html", divisions=divisions)

    @app.route("/admin/capture-face", methods=["POST"])
    @admin_required
    def admin_capture_face():
        rl_key = f"capture:{current_user.get_id()}:{get_client_ip()}"
        if not rate_limiter.hit(rl_key, limit=30, window_sec=60, redis_client=face_cache.client):
            return (
                jsonify(
                    status="error",
                    message="Too many capture requests. Please wait a moment and try again.",
                ),
                429,
            )

        if not face_engine.is_ready or not face_embedder.is_ready:
            return jsonify(
                status="error",
                message="AI models are missing. Download the ONNX models into models/ first.",
            )

        data = request.get_json(silent=True) or {}
        image_data = data.get("image")

        status, encoding = face_engine.extract_for_registration(
            image_data,
            embedder=face_embedder,
            liveness_checker=liveness_checker if current_app.config["REQUIRE_PASSIVE_LIVENESS"] else None,
            max_image_bytes=current_app.config["MAX_UPLOAD_IMAGE_BYTES"],
            max_image_dim=current_app.config["MAX_IMAGE_DIMENSION"],
        )
        if status == "ok":
            return jsonify(status="ok", encoding=encoding)
        return jsonify(status=status)

    @app.route("/admin/save-encoding", methods=["POST"])
    @admin_required
    def admin_save_encoding():
        data = request.get_json(silent=True) or {}
        try:
            user_id = int(data.get("user_id"))
        except (TypeError, ValueError):
            return jsonify(status="error", message="Invalid student ID."), 400

        encodings = data.get("encodings") or []
        required = current_app.config["REQUIRED_FACE_SAMPLES"]

        student = db.session.get(User, user_id)
        if not student:
            return jsonify(status="error", message="Student not found."), 404

        cleaned_vectors, enc_err = _parse_encodings(
            encodings, required, expected_dim=current_app.config["EMBEDDING_DIM"]
        )
        if enc_err:
            return jsonify(status="error", message=enc_err)

        # Replace old encodings with the newly captured 5 poses
        FaceEncoding.query.filter_by(user_id=student.id).delete()
        _save_user_encodings(student.id, cleaned_vectors)

        db.session.commit()
        face_cache.sync_user_vectors(student, cleaned_vectors)

        return jsonify(status="ok")

    # -------------------- USER MANAGEMENT --------------------

    @app.route("/admin/users")
    @admin_required
    def admin_users():
        divisions = current_app.config["DIVISIONS"]
        per_page = current_app.config["USERS_PER_PAGE"]

        raw_query = (request.args.get("q") or "").strip()
        division = (request.args.get("division") or "").strip()
        try:
            page = max(1, int(request.args.get("page", 1)))
        except ValueError:
            page = 1

        query = User.query
        if raw_query:
            like_val = f"%{raw_query}%"
            query = query.filter(
                db.or_(
                    User.name.ilike(like_val),
                    User.roll_no.ilike(like_val),
                    User.email.ilike(like_val),
                )
            )
        if division:
            query = query.filter(User.division == division)

        total = query.count()
        pages = max(1, math.ceil(total / per_page))
        page = min(page, pages)

        users_rows = (
            query.order_by(User.created_at.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )
        users = [_format_user_dict(u) for u in users_rows]

        return render_template(
            "admin/users.html",
            users=users,
            total=total,
            page=page,
            pages=pages,
            q=raw_query,
            division=division,
            divisions=divisions,
        )

    @app.route("/admin/users/<int:user_id>")
    @admin_required
    def admin_user_detail(user_id):
        student = db.session.get(User, user_id) or abort(404)
        recent = (
            AttendanceLog.query.filter_by(user_id=student.id)
            .order_by(AttendanceLog.attendance_date.desc())
            .limit(15)
            .all()
        )
        logs = [
            {
                "date": l.attendance_date.strftime("%d %b %Y"),
                "time": l.check_in_time.strftime("%I:%M %p"),
                "status": l.status,
            }
            for l in recent
        ]

        return render_template(
            "admin/user_detail.html",
            u=_format_user_dict(student),
            logs=logs,
            divisions=current_app.config["DIVISIONS"],
            errors={},
        )

    @app.route("/admin/users/<int:user_id>/edit", methods=["POST"])
    @admin_required
    def admin_user_edit(user_id):
        student = db.session.get(User, user_id) or abort(404)
        divisions = current_app.config["DIVISIONS"]

        name = (request.form.get("name") or "").strip()
        roll_no = (request.form.get("roll_no") or "").strip().upper()
        email = (request.form.get("email") or "").strip().lower()
        division = (request.form.get("division") or student.division).strip()

        errors = {}
        if not name:
            errors["name"] = "Enter full name."
        elif len(name) > 120:
            errors["name"] = "Name must be 120 characters or fewer."
        if not roll_no:
            errors["roll_no"] = "Enter roll number."
        elif len(roll_no) > 32:
            errors["roll_no"] = "Roll number must be 32 characters or fewer."
        elif (
            User.query.filter(
                db.func.upper(User.roll_no) == roll_no, User.id != student.id
            ).first()
        ):
            errors["roll_no"] = "Roll number already belongs to another student."

        if not is_valid_email(email):
            errors["email"] = "Enter a valid email."
        elif (
            User.query.filter(
                db.func.lower(User.email) == email, User.id != student.id
            ).first()
        ):
            errors["email"] = "Email already belongs to another student."

        if division not in divisions:
            division = student.division

        if errors:
            recent = (
                AttendanceLog.query.filter_by(user_id=student.id)
                .order_by(AttendanceLog.attendance_date.desc())
                .limit(15)
                .all()
            )
            logs = [
                {
                    "date": l.attendance_date.strftime("%d %b %Y"),
                    "time": l.check_in_time.strftime("%I:%M %p"),
                    "status": l.status,
                }
                for l in recent
            ]
            u_dict = _format_user_dict(student)
            u_dict.update({"name": name, "roll_no": roll_no, "email": email, "division": division})
            return render_template(
                "admin/user_detail.html",
                u=u_dict,
                logs=logs,
                divisions=divisions,
                errors=errors,
            )

        student.name = name
        student.roll_no = roll_no
        student.email = email
        student.division = division
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("Roll number or email already belongs to another student.", "error")
            return redirect(url_for("admin_user_detail", user_id=student.id))

        # Refresh RAM cache so live kiosk shows updated name/roll_no/division
        face_cache.reload_faces_from_db(db.session, User, FaceEncoding)

        flash("Student details updated.", "success")
        return redirect(url_for("admin_user_detail", user_id=student.id))

    @app.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
    @admin_required
    def admin_user_toggle(user_id):
        student = db.session.get(User, user_id) or abort(404)
        student.is_active_student = not student.is_active_student
        db.session.commit()

        # Immediately add or remove this student from the live RAM caches
        face_cache.reload_faces_from_db(db.session, User, FaceEncoding)
        face_cache.reload_today_attendance(db.session, AttendanceLog, User)

        flash(
            "Student reactivated." if student.is_active_student else "Student deactivated.",
            "success",
        )
        return redirect(url_for("admin_user_detail", user_id=student.id))

    # -------------------- REPORTS & EXPORT --------------------

    def _query_report_rows(date_from_str, date_to_str, division):
        try:
            d_from = datetime.strptime(date_from_str, "%Y-%m-%d").date()
        except ValueError:
            d_from = date.today().replace(day=1)
        try:
            d_to = datetime.strptime(date_to_str, "%Y-%m-%d").date()
        except ValueError:
            d_to = date.today()

        query = (
            db.session.query(AttendanceLog, User)
            .join(User, User.id == AttendanceLog.user_id)
            .filter(
                AttendanceLog.attendance_date >= d_from,
                AttendanceLog.attendance_date <= d_to,
            )
        )
        if division:
            query = query.filter(User.division == division)

        results = query.order_by(
            AttendanceLog.attendance_date.desc(),
            AttendanceLog.check_in_time.desc(),
        ).all()

        rows = [
            {
                "name": user.name,
                "roll_no": user.roll_no,
                "division": user.division,
                "date": log.attendance_date.strftime("%d %b %Y"),
                "time": log.check_in_time.strftime("%I:%M %p"),
                "status": log.status,
            }
            for log, user in results
        ]
        return rows, d_from.isoformat(), d_to.isoformat()

    @app.route("/admin/reports")
    @admin_required
    def admin_reports():
        today = date.today()
        date_from = request.args.get("from", today.replace(day=1).isoformat())
        date_to = request.args.get("to", today.isoformat())
        division = (request.args.get("division") or "").strip()

        rows, date_from, date_to = _query_report_rows(date_from, date_to, division)

        return render_template(
            "admin/reports.html",
            rows=rows,
            total=len(rows),
            date_from=date_from,
            date_to=date_to,
            division=division,
            divisions=current_app.config["DIVISIONS"],
        )

    @app.route("/admin/reports/download/<format>")
    @admin_required
    def admin_reports_download(format):
        today = date.today()
        date_from = request.args.get("from", today.replace(day=1).isoformat())
        date_to = request.args.get("to", today.isoformat())
        division = (request.args.get("division") or "").strip()

        rows, date_from, date_to = _query_report_rows(date_from, date_to, division)
        fmt = format.lower()

        if fmt == "xlsx":
            file_bytes = build_excel_report(rows, date_from, date_to, division)
            return send_file(
                io.BytesIO(file_bytes),
                as_attachment=True,
                download_name=f"attendance_{date_from}_to_{date_to}.xlsx",
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

        if fmt == "pdf":
            file_bytes = build_pdf_report(rows, date_from, date_to, division)
            return send_file(
                io.BytesIO(file_bytes),
                as_attachment=True,
                download_name=f"attendance_{date_from}_to_{date_to}.pdf",
                mimetype="application/pdf",
            )

        abort(404)

    # -------------------- LIVE SESSION CONTROLS --------------------

    @app.route("/admin/live")
    @admin_required
    def admin_live():
        active = LiveSession.query.filter_by(is_active=True).first()
        live_session = None
        if active:
            live_session = {
                "division": active.division,
                "date": active.session_date.strftime("%d %b %Y"),
                "started": active.started_at.strftime("%I:%M %p"),
            }

        stats, recent = _get_today_stats()
        return render_template(
            "admin/live.html",
            live_session=live_session,
            checkins=recent,
            stats=stats,
            blink_required=current_app.config["REQUIRE_BLINK_LIVENESS"],
        )

    @app.route("/admin/live/start", methods=["POST"])
    @admin_required
    def admin_live_start():
        # End any leftover open sessions first
        LiveSession.query.filter_by(is_active=True).update(
            {"is_active": False, "ended_at": datetime.now()}
        )

        allowed_divisions = ["All Divisions", *current_app.config["DIVISIONS"]]
        division = (request.form.get("division") or "All Divisions").strip()
        if division not in allowed_divisions:
            division = "All Divisions"

        new_session = LiveSession(
            division=division,
            session_date=date.today(),
            started_at=datetime.now(),
            is_active=True,
        )
        db.session.add(new_session)
        db.session.commit()

        # Make sure Redis caches are fresh before the camera turns on
        face_cache.reload_faces_from_db(db.session, User, FaceEncoding)
        face_cache.reload_today_attendance(db.session, AttendanceLog, User)
        attendance_pipeline.start(dict(current_app.config), new_session.id)

        return redirect(url_for("admin_live"))

    @app.route("/admin/live/stop", methods=["POST"])
    @admin_required
    def admin_live_stop():
        LiveSession.query.filter_by(is_active=True).update(
            {"is_active": False, "ended_at": datetime.now()}
        )
        db.session.commit()
        attendance_pipeline.stop()
        flash("Session ended.", "success")
        return redirect(url_for("admin_dashboard"))
