"""
Stage 4: Passive RGB anti-spoofing using MiniFASNet (Silent-Face-Anti-Spoofing)
with temporal probability smoothing over 5-10 frames per track ID.
No blinking or head turns required.
"""

from collections import deque
import os
import threading
import time

import cv2
import numpy as np
import onnxruntime as ort


def _softmax(logits):
    shifted = logits - np.max(logits)
    exp = np.exp(shifted)
    return exp / (np.sum(exp) + 1e-12)


class MiniFASNetLiveness:
    """Passive anti-spoofing ONNX checker with per-track smoothing."""

    def __init__(self):
        self._lock = threading.Lock()
        self._session = None
        self._input_name = None
        self._input_size = (80, 80)
        self._scale = 2.7
        self._real_idx = 1
        self.threshold = 0.65
        self._window = 7
        self._min_samples = 5
        self._tracks = {}  # {track_id: (deque[float], last_seen_ts)}

    def init_model(
        self,
        model_path,
        threshold=0.65,
        window_frames=7,
        min_samples=5,
        crop_scale=2.7,
        real_class_idx=1,
        use_cuda=True,
    ):
        if not os.path.exists(model_path):
            raise FileNotFoundError(
                f"Missing MiniFASNet model: {model_path}. "
                "Place 2.7_80x80_MiniFASNetV2.onnx inside models/."
            )
        self.threshold = threshold
        self._window = max(3, window_frames)
        self._min_samples = max(1, min(min_samples, self._window))
        self._scale = crop_scale
        self._real_idx = real_class_idx

        available = ort.get_available_providers()
        providers = (
            ["CUDAExecutionProvider", "CPUExecutionProvider"]
            if use_cuda and "CUDAExecutionProvider" in available
            else ["CPUExecutionProvider"]
        )
        self._session = ort.InferenceSession(model_path, providers=providers)
        inp = self._session.get_inputs()[0]
        self._input_name = inp.name
        if len(inp.shape) == 4 and isinstance(inp.shape[2], int):
            self._input_size = (inp.shape[3], inp.shape[2])

   