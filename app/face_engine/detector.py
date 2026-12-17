"""
Step 6: Face detection and 128-number encoding engine (YuNet + SFace).

Why YuNet + SFace is fast and accurate:
- YuNet finds the face AND 5 key points (eyes, nose, mouth corners) in ~8-15 ms on CPU.
- SFace straightens/aligns the face using those 5 points before creating the 128-d vector,
  so small head tilts do not hurt accuracy.
- Both models are loaded ONCE at server startup and reused for every request.
"""

import base64
import os
import threading

import cv2
import numpy as np


class FaceEngine:
    """Loads YuNet & SFace once and handles image decoding, face finding, and encoding."""

    def __init__(self):
        self._lock = threading.Lock()
        self._detector = None
        self._recognizer = None
        self._min_face_pixels = 60
        self._min_blur_variance = 35.0
        self._live_min_blur_variance = 18.0

    def init_models(
        self,
        yunet_path,
        sface_path,
        score_threshold=0.85,
        min_face_pixels=60,
        min_blur_variance=35.0,
        live_min_blur_variance=18.0,
    ):
        """Load the two ONNX models into memory once when the app starts."""
        if not os.path.exists(yunet_path):
            raise FileNotFoundError(
                f"Missing YuNet model: {yunet_path}. Run 'python download_models.py' first."
            )
        if not os.path.exists(sface_path):
            raise FileNotFoundError(
                f"Missing SFace model: {sface_path}. Run 'python download_models.py' first."
            )

        self._min_face_pixels = min_face_pixels
        self._min_blur_variance = min_blur_variance
        self._live_min_blur_variance = live_min_blur_variance

        self._detector = cv2.FaceDetectorYN.create(
            model=yunet_path,
            config="",
            input_size=(640, 480),
            score_threshold=score_threshold,
            nms_threshold=0.3,
            top_k=50,
        )
        self._recognizer = cv2.FaceRecognizerSF.create(
            model=sface_path,
            config="",
        )

    @property
    def is_ready(self):
        return self._detector is not None and self._recognizer is not None

    @staticmethod
    def decode_base64_image(data_url):
        """Convert a browser 'data:image/jpeg;base64,...' string into an OpenCV BGR image."""
        if not data_url or not isinstance(data_url, str):
            return None

        # Remove the 'data:image/jpeg;base64,' header if present
        encoded = data_url.split(",", 1)[1] if "," in data_url else data_url
        try:
            raw_bytes = base64.b64decode(encoded)
            np_arr = np.frombuffer(raw_bytes, dtype=np.uint8)
            img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
            return img
        except Exception:
            return None

    @staticmethod
    def _is_sharp_enough(bgr_img, face_box, min_variance):
        """Check if the face area is sharp (not blurry) using Laplacian variance."""
        x, y, w, h = [int(v) for v in face_box[:4]]
        img_h, img_w = bgr_img.shape[:2]
        x1 = max(0, x)
        y1 = max(0, y)
        x2 = min(img_w, x + w)
        y2 = min(img_h, y + h)

        crop = bgr_img[y1:y2, x1:x2]
        if crop.size == 0:
            return False

        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        return sharpness >= min_variance

    def _detect_faces(self, bgr_img):
        """Run YuNet safely inside a lock and return valid face boxes."""
        if not self.is_ready:
            raise RuntimeError("FaceEngine models are not loaded yet.")

        img_h, img_w = bgr_img.shape[:2]
        with self._lock:
            self._detector.setInputSize((img_w, img_h))
            _, faces = self._detector.detect(bgr_img)

        if faces is None or len(faces) == 0:
            return []

        # Keep only faces that are big enough (skip tiny background faces)
        valid = [
            f
            for f in faces
            if f[2] >= self._min_face_pixels and f[3] >= self._min_face_pixels
        ]
        return valid

    def _encode_face(self, bgr_img, face_box):
        """Straighten the face using its 5 landmarks and turn it into 128 numbers."""
        with self._lock:
            aligned = self._recognizer.alignCrop(bgr_img, face_box)
            feature = self._recognizer.feature(aligned)

        # Flatten from shape (1, 128) to simple Python list of 128 floats
        return feature.flatten().astype(np.float32).tolist()

    def extract_for_registration(self, data_url):
        """
        Used during Step 2 of Student Registration and Face Re-capture.
        Must see EXACTLY ONE clear, sharp face.

        Returns:
            (status, encoding_list_or_None)
            status is one of: 'ok', 'no_face', 'multiple_faces', 'blurry', 'error'
        """
        bgr_img = self.decode_base64_image(data_url)
        if bgr_img is None:
            return "error", None

        faces = self._detect_faces(bgr_img)
        if len(faces) == 0:
            return "no_face", None
        if len(faces) > 1:
            return "multiple_faces", None

        face_box = faces[0]
        if not self._is_sharp_enough(bgr_img, face_box, self._min_blur_variance):
            return "blurry", None

        encoding = self._encode_face(bgr_img, face_box)
        return "ok", encoding

    def detect_and_encode_live(self, data_url):
        """
        Used during live walk-in attendance (/attendance/process-frame).
        Picks the largest/closest face in front of the camera.

        Returns:
            (bgr_img, encoding_vector_or_None)
        """
        bgr_img = self.decode_base64_image(data_url)
        if bgr_img is None:
            return None, None

        faces = self._detect_faces(bgr_img)
        if not faces:
            return bgr_img, None

        # Pick the biggest face (the student standing closest to the camera)
        closest_face = max(faces, key=lambda f: float(f[2] * f[3]))
        encoding = self._encode_face(bgr_img, closest_face)
        return bgr_img, encoding

    def detect_and_encode_many_live(self, data_url, max_faces=3):
        """
        Used during fast walk-by attendance.
        Finds up to `max_faces` closest, sharp faces in one frame so even
        2-3 students walking past together in < 1 second can all be marked!

        Returns:
            (bgr_img, list_of_128d_vectors)
        """
        bgr_img = self.decode_base64_image(data_url)
        if bgr_img is None:
            return None, []

        faces = self._detect_faces(bgr_img)
        if not faces:
            return bgr_img, []

        # Sort biggest (closest) faces first
        faces_sorted = sorted(faces, key=lambda f: float(f[2] * f[3]), reverse=True)

        vectors = []
        for face_box in faces_sorted[:max_faces]:
            # Skip heavily smeared motion-blur faces so the next 120ms frame gets a crisp match
            if not self._is_sharp_enough(bgr_img, face_box, self._live_min_blur_variance):
                continue
            vectors.append(self._encode_face(bgr_img, face_box))

        return bgr_img, vectors


# Single shared FaceEngine object used by all routes
face_engine = FaceEngine()
