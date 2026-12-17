"""
Step 2: All app settings live here in one place.
Changing a threshold, database, or cutoff time only needs an edit here.
"""

import os
from datetime import time

# Main project folder path (e:\walk-in-face-attendance-system)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
MODELS_DIR = os.path.join(BASE_DIR, "models")


class Config:
    # --- 1. Security & Sessions ---
    # Secret key protects login cookies and CSRF tokens.
    # On a real server, set SECRET_KEY in your environment variables.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-change-this-secret-key-2026")

    # --- 2. Database ---
    # By default we use a local SQLite file (zero setup).
    # To switch to MySQL later, just set DATABASE_URL like:
    # mysql+pymysql://root:password@localhost/face_attendance
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "sqlite:///" + os.path.join(INSTANCE_DIR, "attendance.db"),
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- 3. College / Academic Settings ---
    ACADEMIC_YEAR = "2026–27"
    DIVISIONS = ["MCA-A", "MCA-B"]
    ATTENDANCE_REQUIREMENT_PCT = 75
    USERS_PER_PAGE = 10

    # Students who walk in after 09:15 AM are marked "late" instead of "present"
    LATE_CUTOFF_TIME = time(9, 15)

    # Default admin account created on first run (change password after login!)
    DEFAULT_ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    DEFAULT_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
    DEFAULT_ADMIN_NAME = "Administrator"

    # --- 4. AI Model File Paths ---
    YUNET_MODEL_PATH = os.path.join(MODELS_DIR, "face_detection_yunet_2023mar.onnx")
    SFACE_MODEL_PATH = os.path.join(MODELS_DIR, "face_recognition_sface_2021dec.onnx")
    LANDMARKER_MODEL_PATH = os.path.join(MODELS_DIR, "face_landmarker.task")

    