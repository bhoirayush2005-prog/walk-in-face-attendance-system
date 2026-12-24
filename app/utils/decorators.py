"""
Step 8: Simple security guards (decorators) for admin and student pages.
They make sure students cannot open admin pages, and visitors must sign in first.
"""

from functools import wraps

from flask import flash, jsonify, redirect, request, url_for
from flask_login import current_user


def _wants_json():
    return (
        request.is_json
        or request.path.startswith("/attendance/live-status")
        or (
            request.accept_mimetypes.best == "application/json"
            and request.accept_mimetypes["application/json"] > request.accept_mimetypes["text/html"]
        )
    )


def admin_required(view_func):
    """Allow only signed-in administrators to access this route."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or getattr(current_user, "role", None) != "admin":
            # If JavaScript sent an API/JSON request, return 401 so JS handles auth cleanly
            if _wants_json():
                return jsonify(status="error", message="Admin login required."), 401
            flash("Please sign in as an administrator.", "error")
            return redirect(url_for("login", role="admin"))
        return view_func(*args, **kwargs)

    return wrapped


def student_required(view_func):
    """Allow only signed-in students to access this route."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or getattr(current_user, "role", None) != "student":
            if _wants_json():
                return jsonify(status="error", message="Student login required."), 401
            flash("Please sign in as a student.", "error")
            return redirect(url_for("login", role="student"))
        return view_func(*args, **kwargs)

    return wrapped
