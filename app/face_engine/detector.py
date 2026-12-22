"""
Stage 2: SCRFD ONNX face detection, blur/pose filtering, rescaling, and
canonical 112x112 similarity/affine landmark alignment.
"""

import base64
import math
import os
import threading

import cv2
import numpy as np
import onnxruntime as ort

# Standard ArcFace 5-point destination template for 112x112 crops
ARCFACE_DST = np.array(
    [
        [38.2946, 51.6963],  # left eye
        [73.5318, 51.5014],  # right eye
        [56.0252, 71.7366],  # nose tip
        [41.5493, 92.3655],  # left mouth corner
        [70.7299, 92.2041],  # right mouth corner
    ],
    dtype=np.float32,
)


def _get_providers(use_cuda=True):
    available = ort.get_available_providers()
    if use_cuda and "CUDAExecutionProvider" in available:
        return ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


class SCRFDDetector:
    """ONNX SCRFD detector (with 5-point landmarks) + alignment pipeline."""

    def __init__(self):
        self._lock = threading.Lock()
        self._session = None
        self._input_name = None
        self._input_size = (640, 640)  # (W, H)
        self._score_thresh = 0.60
        self._nms_thresh = 0.40
        self._min_face_pixels = 60
        self._min_blur_var = 35.0
        self._live_min_blur_var = 20.0
        self._max_roll_deg = 30.0
        self._max_yaw_ratio = 0.40
        self._min_pitch_ratio = 0.18
        self._max_pitch_ratio = 0.82
        self._anchor_cache = {}
        self._strides = (8, 16, 32)
        self._num_anchors = 2

    def init_model(
        self,
        model_path,
        input_size=(640, 640),
        score_threshold=0.60,
        nms_threshold=0.40,
        min_face_pixels=60,
        min_blur_variance=35.0,
        live_min_blur_variance=20.0,
        max_roll_deg=30.0,
        max_yaw_ratio=0.40,
        min_pitch_ratio=0.18,
        max_pitch_ratio=0.82,
        use_cuda=True,
    ):
        if not os.path.exists(model_path):
            raise FileNotFoundError(
                f"Missing SCRFD model: {model_path}. Download scrfd_2.5g_bnkps.onnx into models/."
            )
        self._input_size = tuple(input_size)
        self._score_thresh = score_threshold
        self._nms_thresh = nms_threshold
        self._min_face_pixels = min_face_pixels
        self._min_blur_var = min_blur_variance
        self._live_min_blur_var = live_min_blur_variance
        self._max_roll_deg = max_roll_deg
        self._max_yaw_ratio = max_yaw_ratio
        self._min_pitch_ratio = min_pitch_ratio
        self._max_pitch_ratio = max_pitch_ratio

        sess_opts = ort.SessionOptions()
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self._session = ort.InferenceSession(
            model_path, sess_options=sess_opts, providers=_get_providers(use_cuda)
        )
        self._input_name = self._session.get_inputs()[0].name

