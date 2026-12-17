"""
Step 7: Blink-based liveness check using MediaPipe FaceLandmarker.

How this works in simple terms:
1. We find 6 points around the left eye and 6 points around the right eye.
2. We calculate Eye Aspect Ratio (EAR) = eye height / eye width.
   - When eyes are open, EAR is around 0.25 to 0.35.
   - When a person blinks, EAR drops below ~0.22 (and MediaPipe's blink score jumps up).
3. We remember per browser tab (`client_id`) whether the student blinked recently.
   Once they blink, we let them pass for a few seconds so attendance can be marked!
"""

import os
import threading
import time

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision
import numpy as np

# Canonical 6 eye points in MediaPipe's 478-point face mesh
LEFT_EYE_IDX = [33, 160, 158, 133, 153, 144]
RIGHT_EYE_IDX = [362, 385, 387, 263, 373, 380]


class BlinkLivenessChecker:
    """Checks for a real human blink and remembers per-camera-tab state in RAM."""

    def __init__(self):
        self._lock = threading.Lock()
        self._landmarker = None
        self._ear_threshold = 0.22
        self._blendshape_threshold = 0.45
        self._blink_valid_seconds = 6.0
        self._idle_reset_seconds = 3.0

        # Stores blink progress per browser client_id:
        # { client_id: {"blinked_at": float, "last_face_at": float, "saw_open": bool} }
        self._clients = {}

    def init_model(
        self,
        landmarker_path,
        ear_threshold=0.22,
        blendshape_threshold=0.45,
        blink_valid_seconds=6.0,
        idle_reset_seconds=3.0,
    ):
        """Load MediaPipe FaceLandmarker once at startup."""
        if not os.path.exists(landmarker_path):
            raise FileNotFoundError(
                f"Missing FaceLandmarker model: {landmarker_path}. "
                "Run 'python download_models.py' first."
            )

        self._ear_threshold = ear_threshold
        self._blendshape_threshold = blendshape_threshold
        self._blink_valid_seconds = blink_valid_seconds
        self._idle_reset_seconds = idle_reset_seconds

        base_options = mp_python.BaseOptions(model_asset_path=landmarker_path)
        options = mp_vision.FaceLandmarkerOptions(
            base_options=base_options,
            running_mode=mp_vision.RunningMode.IMAGE,
            num_faces=1,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=False,
        )
        self._landmarker = mp_vision.FaceLandmarker.create_from_options(options)

    @staticmethod
    def _eye_aspect_ratio(landmarks, indices, width, height):
        """Calculate (vertical1 + vertical2) / (2 * horizontal) for 6 eye points."""
        pts = np.array(
            [(landmarks[i].x * width, landmarks[i].y * height) for i in indices],
            dtype=np.float32,
        )
        v1 = float(np.linalg.norm(pts[1] - pts[5]))
        v2 = float(np.linalg.norm(pts[2] - pts[4]))
        h = float(np.linalg.norm(pts[0] - pts[3]))
        if h <= 1e-6:
            return 0.0
        return (v1 + v2) / (2.0 * h)

    def _is_eye_closed_in_frame(self, bgr_img):
        """Run MediaPipe on one frame and tell us (face_found, eyes_closed_now)."""
        if self._landmarker is None:
            raise RuntimeError("BlinkLivenessChecker model is not loaded yet.")

        img_h, img_w = bgr_img.shape[:2]
        rgb_img = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_img)

        with self._lock:
            result = self._landmarker.detect(mp_image)

        if not result.face_landmarks:
            return False, False

        landmarks = result.face_landmarks[0]
        left_ear = self._eye_aspect_ratio(landmarks, LEFT_EYE_IDX, img_w, img_h)
        right_ear = self._eye_aspect_ratio(landmarks, RIGHT_EYE_IDX, img_w, img_h)
        avg_ear = (left_ear + right_ear) / 2.0

        # Also read MediaPipe's built-in eye-blink confidence if available
        blink_score = 0.0
        if result.face_blendshapes:
            scores = {
                b.category_name: b.score
                for b in result.face_blendshapes[0]
                if b.category_name in ("eyeBlinkLeft", "eyeBlinkRight")
            }
            if scores:
                blink_score = (
                    scores.get("eyeBlinkLeft", 0.0) + scores.get("eyeBlinkRight", 0.0)
                ) / 2.0

        eyes_closed = (
            avg_ear < self._ear_threshold
            or blink_score >= self._blendshape_threshold
        )
        return True, eyes_closed

    def note_no_face(self, client_id):
        """If nobody is in front of the camera for a few seconds, reset blink state."""
        now = time.monotonic()
        with self._lock:
            state = self._clients.get(client_id)
            if state and (now - state["last_face_at"]) > self._idle_reset_seconds:
                self._clients.pop(client_id, None)

            # Also clean up very old clients so RAM stays tiny
            stale = [
                cid
                for cid, st in self._clients.items()
                if (now - st["last_face_at"]) > 60.0
            ]
            for cid in stale:
                self._clients.pop(cid, None)

    def clear_client(self, client_id):
        """Clear blink verification right after attendance is marked for a student."""
        with self._lock:
            self._clients.pop(client_id, None)

    def verify_blink(self, client_id, bgr_img):
        """
        Check if this student has blinked.
        Returns True when a real blink is confirmed (or still within the valid window).
        """
        now = time.monotonic()

        with self._lock:
            state = self._clients.setdefault(
                client_id,
                {"blinked_at": 0.0, "last_face_at": now, "saw_open": False},
            )
            state["last_face_at"] = now
            # If they already blinked in the last few seconds, skip running MediaPipe again!
            if (now - state["blinked_at"]) <= self._blink_valid_seconds:
                return True

        found, eyes_closed = self._is_eye_closed_in_frame(bgr_img)
        if not found:
            return False

        with self._lock:
            state = self._clients.setdefault(
                client_id,
                {"blinked_at": 0.0, "last_face_at": now, "saw_open": False},
            )
            state["last_face_at"] = now

            if eyes_closed and state["saw_open"]:
                # Saw eyes open first, then closed -> real blink confirmed!
                state["blinked_at"] = now
                return True

            if not eyes_closed:
                state["saw_open"] = True
            return False


# Single shared liveness checker
liveness_checker = BlinkLivenessChecker()
