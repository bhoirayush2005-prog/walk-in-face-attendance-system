"""
Stage 1: Dedicated USB mobile camera producer thread + bounded ring buffer.
Evicts stale frames (> max_age_ms) so inference always runs on the live frame.
"""

from collections import deque
import logging
import threading
import time

import cv2

logger = logging.getLogger(__name__)


class FrameRingBuffer:
    """Thread-safe bounded ring buffer (maxlen=1..2) guarded by Lock + Condition."""

    def __init__(self, maxlen=2, max_age_ms=180):
        self._buf = deque(maxlen=max(1, min(maxlen, 2)))
        self._max_age_sec = max_age_ms / 1000.0
        self._cond = threading.Condition()
        self._dropped_stale = 0

    def push(self, frame, frame_id):
        ts = time.monotonic()
        with self._cond:
            if len(self._buf) == self._buf.maxlen:
                self._dropped_stale += 1
            self._buf.append((frame, ts, frame_id))
            self._cond.notify()

    def get_latest(self, timeout=0.5):
        """Return (frame, captured_at_monotonic, frame_id) or None on timeout."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while not self._buf:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(timeout=remaining)

            now = time.monotonic()
            # Always jump straight to the newest frame and discard older queued frames
            frame, ts, frame_id = self._buf[-1]
            discarded = len(self._buf) - 1
            self._buf.clear()
            if discarded > 0:
                self._dropped_stale += discarded

            if (now - ts) > self._max_age_sec:
                self._dropped_stale += 1
                return None
            return frame, ts, frame_id

    @property
    def dropped_stale(self):
        with self._cond:
            return self._dropped_stale


