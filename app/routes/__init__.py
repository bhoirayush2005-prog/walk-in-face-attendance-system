"""Routes package: connects all URL endpoints to the Flask app."""

from app.routes.admin import register_admin_routes
from app.routes.attendance import register_attendance_routes
from app.routes.auth import register_auth_routes
from app.routes.student import register_student_routes


def register_all_routes(app):
    """Attach every route group to the main Flask app."""
    register_auth_routes(app)
    register_admin_routes(app)
    register_attendance_routes(app)
    register_student_routes(app)
