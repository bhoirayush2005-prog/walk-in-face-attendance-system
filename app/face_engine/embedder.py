"""
Stage 5: Async dynamic micro-batching (batch 8-32, max wait 5-15ms) +
MobileFaceNet ONNX Runtime inference outputting L2-normalized 512-D vectors.
"""

from concurrent.futures import Future
import logging
import os
import queue
import threading
import time

import cv2
import numpy as np
import onnxruntime as ort

logger = logging.getLogger(__name__)


class TrackEmbeddingBuffer:
    """Keeps the sharpest frame embeddings per track and computes their L2-norm mean."""

    def __init__(self, max_items=5):
        self._max_items = max(1, max_items)
        self._pool = {}  # {track_id: list[(sharpness, vec)]}

    def add_and_average(self, track_id, sharpness, vec):
        items = self._pool.setdefault(track_id, [])
        items.append((sharpness, vec))
        items.sort(key=lambda x: x[0], reverse=True)
        del items[self._max_items:]

        avg = np.mean([v for _, v in items], axis=0).astype(np.float32)
        norm = float(np.linalg.norm(avg))
        return avg / max(norm, 1e-12)

    def clear_track(self, track_id):
        self._pool.pop(track_id, None)


class BatchedMobileFaceNet:
    """Decouples tracking from inference via a background micro-batch worker."""

    def __init__(self, dim=512, max_batch_size=16, max_wait_ms=10):
        self.dim = dim
        self.max_batch_size = max_batch_size
        self.max_wait_sec = max_wait_ms / 1000.0
        self._session = None
        self._input_name = None
        self._queue = queue.Queue(maxsize=256)
        self._stop_event = threading.Event()
        self._worker = None
        self.last_batch_ms = 0.0
        self.last_batch_size = 0

   