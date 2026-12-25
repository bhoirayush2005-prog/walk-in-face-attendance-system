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
        sess_opts = ort.SessionOptions()
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sess_opts.intra_op_num_threads = 1
        sess_opts.inter_op_num_threads = 1
        self._session = ort.InferenceSession(model_path, sess_options=sess_opts, providers=providers)
        inp = self._session.get_inputs()[0]
        self._input_name = inp.name
        if len(inp.shape) == 4 and isinstance(inp.shape[2], int):
            self._input_size = (inp.shape[3], inp.shape[2])

    @property
    def is_ready(self):
        return self._session is not None

    def _scaled_crop(self, bgr_img, bbox):
        h, w = bgr_img.shape[:2]
        x1, y1, x2, y2 = bbox
        bw, bh = x2 - x1, y2 - y1
        scale = min((h - 1) / max(bh, 1.0), min((w - 1) / max(bw, 1.0), self._scale))
        nw, nh = bw * scale, bh * scale
        cx, cy = x1 + bw * 0.5, y1 + bh * 0.5

        sx1 = int(max(0, cx - nw * 0.5))
        sy1 = int(max(0, cy - nh * 0.5))
        sx2 = int(min(w - 1, cx + nw * 0.5))
        sy2 = int(min(h - 1, cy + nh * 0.5))
        crop = bgr_img[sy1:sy2, sx1:sx2]
        if crop.size == 0:
            return None
        return cv2.resize(crop, self._input_size)

    def score_single(self, bgr_img, bbox):
        """Return raw real-face probability in [0, 1] for one face crop."""
        if not self.is_ready:
            return 1.0
        patch = self._scaled_crop(bgr_img, bbox)
        if patch is None:
            return 0.0
        blob = patch.astype(np.float32).transpose(2, 0, 1)[None, ...]  # NCHW BGR
        with self._lock:
            logits = self._session.run(None, {self._input_name: blob})[0][0]
        probs = _softmax(logits)
        return float(probs[self._real_idx])

    def update_track(self, track_id, bgr_img, bbox):
        """
        Evaluate frame and smooth liveness score over the last N frames of `track_id`.
        Returns: (avg_prob, is_live, has_enough_samples)
        """
        prob = self.score_single(bgr_img, bbox)
        now = time.monotonic()
        with self._lock:
            self._cleanup(now)
            dq, _ = self._tracks.get(track_id, (deque(maxlen=self._window), now))
            dq.append(prob)
            self._tracks[track_id] = (dq, now)
            avg_prob = float(sum(dq) / len(dq))
            ready = len(dq) >= self._min_samples
        return avg_prob, (ready and avg_prob >= self.threshold), ready

    def _cleanup(self, now, max_idle_sec=15.0):
        stale = [tid for tid, (_, ts) in self._tracks.items() if (now - ts) > max_idle_sec]
        for tid in stale:
            self._tracks.pop(tid, None)

    def clear_track(self, track_id):
        with self._lock:
            self._tracks.pop(track_id, None)


liveness_checker = MiniFASNetLiveness()