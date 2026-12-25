"""
Central app configuration for the 7-stage real-time attendance pipeline.
All thresholds, Redis settings, camera source, and model paths live here.
"""

import os
from datetime import time, timedelta

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
MODELS_DIR = os.path.join(BASE_DIR, "models")


def _env_bool(name, default=False):
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_roi(name, default="0.15,0.10,0.85,0.95"):
    raw = os.environ.get(name, default)
    parts = [float(x.strip()) for x in raw.split(",")]
    return tuple(parts) if len(parts) == 4 else (0.15, 0.10, 0.85, 0.95)


class Config:
    # --- 1. Security & Sessions ---
    APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-change-this-secret-key-2026")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", False)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = timedelta(hours=int(os.environ.get("SESSION_LIFETIME_HOURS", "8")))
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH_MB", "4")) * 1024 * 1024
    LOG_RESET_LINKS = _env_bool("LOG_RESET_LINKS", APP_ENV != "production")
    # Also enforce sane password bounds
    MIN_PASSWORD_LENGTH = 6
    MAX_PASSWORD_LENGTH = 128
    MAX_UPLOAD_IMAGE_BYTES = int(os.environ.get("MAX_UPLOAD_IMAGE_BYTES", str(2 * 1024 * 1024)))
    MAX_IMAGE_DIMENSION = int(os.environ.get("MAX_IMAGE_DIMENSION", "4096"))
    # Trust X-Forwarded-For only if running behind a trusted reverse proxy
    TRUST_PROXY_HEADERS = _env_bool("TRUST_PROXY_HEADERS", False)

    # --- 2. SQL Database (PostgreSQL / MySQL recommended; SQLite fallback) ---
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
    LATE_CUTOFF_TIME = time(9, 15)
    DEFAULT_PERIOD_ID = int(os.environ.get("DEFAULT_PERIOD_ID", "1"))

    DEFAULT_ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    DEFAULT_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
    DEFAULT_ADMIN_NAME = "Administrator"

    # --- 4. Redis Stack / Redis 8 ---
    REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0")
    REDIS_MAX_CONNECTIONS = int(os.environ.get("REDIS_MAX_CONNECTIONS", "20"))
    REDIS_VECTOR_INDEX = os.environ.get("REDIS_VECTOR_INDEX", "idx:face_emb")
    REDIS_VECTOR_PREFIX = os.environ.get("REDIS_VECTOR_PREFIX", "face:emb:")
    # Use "FLAT" for <10,000 students, "HNSW" for larger deployments
    REDIS_VECTOR_INDEX_TYPE = os.environ.get("REDIS_VECTOR_INDEX_TYPE", "FLAT").upper()
    REDIS_STREAM_NAME = os.environ.get("REDIS_STREAM_NAME", "stream:attendance")
    REDIS_STREAM_GROUP = os.environ.get("REDIS_STREAM_GROUP", "attendance_workers")
    REDIS_TRACK_CACHE_TTL_SEC = int(os.environ.get("REDIS_TRACK_CACHE_TTL_SEC", "45"))
    ATTENDANCE_COOLDOWN_SEC = int(os.environ.get("ATTENDANCE_COOLDOWN_SEC", "300"))

    # --- 5. Stage 1: USB Mobile Camera Ingestion & Ring Buffer ---
    CAMERA_ID = os.environ.get("CAMERA_ID", "cam_door_1")
    # Integer index ("0", "1") for UVC/scrcpy virtual cam, or URL ("http://127.0.0.1:4747/video") for ADB DroidCam
    _raw_cam = os.environ.get("CAMERA_SOURCE", "0")
    CAMERA_SOURCE = int(_raw_cam) if _raw_cam.isdigit() else _raw_cam
    CAMERA_WIDTH = int(os.environ.get("CAMERA_WIDTH", "1920"))
    CAMERA_HEIGHT = int(os.environ.get("CAMERA_HEIGHT", "1080"))
    CAMERA_FPS = int(os.environ.get("CAMERA_FPS", "30"))
    FRAME_BUFFER_SIZE = int(os.environ.get("FRAME_BUFFER_SIZE", "2"))
    FRAME_MAX_AGE_MS = int(os.environ.get("FRAME_MAX_AGE_MS", "180"))

    # --- 6. ONNX Runtime Providers & Model Paths ---
    USE_CUDA = _env_bool("USE_CUDA", True)
    SCRFD_MODEL_PATH = os.environ.get(
        "SCRFD_MODEL_PATH", os.path.join(MODELS_DIR, "scrfd_2.5g_bnkps.onnx")
    )
    MINIFASNET_MODEL_PATH = os.environ.get(
        "MINIFASNET_MODEL_PATH", os.path.join(MODELS_DIR, "2.7_80x80_MiniFASNetV2.onnx")
    )
    MOBILEFACENET_MODEL_PATH = os.environ.get(
        "MOBILEFACENET_MODEL_PATH", os.path.join(MODELS_DIR, "w600k_mbf.onnx")
    )

    # --- 7. Stage 2: Detection, Quality & Alignment ---
    DETECTION_INPUT_SIZE = (320, 320) if not USE_CUDA else (640, 640)
    DETECTION_SCORE_THRESHOLD = float(os.environ.get("DETECTION_SCORE_THRESHOLD", "0.60"))
    DETECTION_NMS_THRESHOLD = float(os.environ.get("DETECTION_NMS_THRESHOLD", "0.40"))
    MIN_FACE_PIXELS = int(os.environ.get("MIN_FACE_PIXELS", "60"))
    MIN_BLUR_VARIANCE = float(os.environ.get("MIN_BLUR_VARIANCE", "35.0"))
    LIVE_MIN_BLUR_VARIANCE = float(os.environ.get("LIVE_MIN_BLUR_VARIANCE", "20.0"))
    MAX_ROLL_DEG = float(os.environ.get("MAX_ROLL_DEG", "30.0"))
    MAX_YAW_RATIO = float(os.environ.get("MAX_YAW_RATIO", "0.40"))
    MIN_PITCH_RATIO = float(os.environ.get("MIN_PITCH_RATIO", "0.18"))
    MAX_PITCH_RATIO = float(os.environ.get("MAX_PITCH_RATIO", "0.82"))

    # --- 8. Stage 3: ByteTrack & Entry ROI ---
    ENTRY_ROI_NORM = _env_roi("ENTRY_ROI_NORM", "0.15,0.10,0.85,0.95")
    ROI_MIN_DWELL_FRAMES = int(os.environ.get("ROI_MIN_DWELL_FRAMES", "2"))

    # --- 9. Stage 4: Passive RGB Liveness (MiniFASNet) ---
    REQUIRE_PASSIVE_LIVENESS = _env_bool("REQUIRE_PASSIVE_LIVENESS", True)
    # Keep alias for existing templates that read `blink_required`
    REQUIRE_BLINK_LIVENESS = False
    LIVENESS_THRESHOLD = float(os.environ.get("LIVENESS_THRESHOLD", "0.65"))
    LIVENESS_WINDOW_FRAMES = int(os.environ.get("LIVENESS_WINDOW_FRAMES", "7"))
    LIVENESS_MIN_SAMPLES = int(os.environ.get("LIVENESS_MIN_SAMPLES", "5"))
    LIVENESS_CROP_SCALE = float(os.environ.get("LIVENESS_CROP_SCALE", "2.7"))
    LIVENESS_REAL_CLASS_IDX = int(os.environ.get("LIVENESS_REAL_CLASS_IDX", "1"))

    # --- 10. Stage 5: Micro-Batching & MobileFaceNet ---
    EMBEDDING_DIM = 512
    REQUIRED_FACE_SAMPLES = int(os.environ.get("REQUIRED_FACE_SAMPLES", "5"))
    EMBED_BATCH_SIZE = int(os.environ.get("EMBED_BATCH_SIZE", "16"))
    EMBED_MAX_WAIT_MS = int(os.environ.get("EMBED_MAX_WAIT_MS", "10"))
    TRACK_EMBED_POOL_SIZE = int(os.environ.get("TRACK_EMBED_POOL_SIZE", "5"))

    # --- 11. Stage 6: Similarity & N-of-M Consensus ---
    FACE_MATCH_THRESHOLD = float(os.environ.get("FACE_MATCH_THRESHOLD", "0.52"))
    FACE_MATCH_MARGIN = float(os.environ.get("FACE_MATCH_MARGIN", "0.06"))
    VOTE_N = int(os.environ.get("VOTE_N", "3"))
    VOTE_M = int(os.environ.get("VOTE_M", "5"))

    # --- 12. Stage 7: Async DB Worker ---
    EVENT_BATCH_SIZE = int(os.environ.get("EVENT_BATCH_SIZE", "25"))
    EVENT_BLOCK_MS = int(os.environ.get("EVENT_BLOCK_MS", "200"))
    METRICS_LOG_INTERVAL_SEC = float(os.environ.get("METRICS_LOG_INTERVAL_SEC", "10.0"))