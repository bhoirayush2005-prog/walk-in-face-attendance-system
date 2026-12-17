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

    # --- 5. Face Recognition Speed & Accuracy Tuning ---
    # Minimum confidence for YuNet to accept a box as a real face (0.0 to 1.0)
    DETECTION_SCORE_THRESHOLD = 0.85

    # Ignore tiny faces in the far background (60 px catches students earlier while walking)
    MIN_FACE_PIXELS = 60

    # Reject blurry images during 5-pose registration (strict) vs live walk-by (forgiving)
    MIN_BLUR_VARIANCE = 35.0
    LIVE_MIN_BLUR_VARIANCE = 18.0

    # Cosine similarity threshold for SFace (higher = stricter match).
    # 0.44 prevents false matches on quick walk-by frames.
    FACE_MATCH_THRESHOLD = 0.44

    # Best student must beat the 2nd-best student by at least this gap
    # so lookalikes do not get confused.
    FACE_MATCH_MARGIN = 0.07

    # How many encodings each student needs (5 poses from capture UI)
    REQUIRED_FACE_SAMPLES = 5

    # --- 6. Walk-By Mode vs Blink Liveness ---
    # False = Instant Walk-By Mode (student glances < 1s and walks past; marks right away)
    # True  = Strict Blink Mode (student must pause and blink once)
    REQUIRE_BLINK_LIVENESS = False

    # Number of matching frames needed in Walk-By Mode (1 = fastest < 0.2s, 2 = extra strict)
    WALKBY_CONFIRM_FRAMES = 1

    # Maximum faces to check per frame when multiple students walk past together
    MAX_FACES_PER_FRAME = 3

    # Eye Aspect Ratio below this number means the eye is closed (blinking)
    EAR_BLINK_THRESHOLD = 0.22

    # MediaPipe blendshape eye-closed score above this also counts as a blink
    BLENDSHAPE_BLINK_THRESHOLD = 0.45

    # Once a student blinks, keep "blink passed" valid for 6 seconds
    BLINK_VALID_SECONDS = 6.0

    # Reset blink state if nobody stands in front of the camera for 3 seconds
    BLINK_IDLE_RESET_SECONDS = 3.0
