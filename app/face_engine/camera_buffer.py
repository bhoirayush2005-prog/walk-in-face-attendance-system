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


class CameraStreamProducer:
    """Reads 1080p 30-60fps frames via ADB/scrcpy/DroidCam in a background thread."""

    def __init__(self, source=0, width=1920, height=1080, fps=30, maxlen=2, max_age_ms=180):
        self.source = source
        self.width = width
        self.height = height
        self.fps = fps
        self.buffer = FrameRingBuffer(maxlen=maxlen, max_age_ms=max_age_ms)
        self._stop_event = threading.Event()
        self._thread = None
        self._frame_id = 0
        self.is_connected = False
        self._raw_lock = threading.Lock()
        self._raw_frame = None
        self._raw_seq = 0

    def get_preview_frame(self):
        """Return (frame, seq) for smooth live preview independent of AI lag."""
        with self._raw_lock:
            return self._raw_frame, self._raw_seq

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name="camera-producer", daemon=True
        )
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self.is_connected = False

    def _open_capture(self):
        cap = cv2.VideoCapture(self.source)
        if not cap.isOpened():
            return None
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        return cap

    def _run(self):
        cap = None
        try:
            while not self._stop_event.is_set():
                if cap is None or not cap.isOpened():
                    self.is_connected = False
                    cap = self._open_capture()
                    if cap is None:
                        logger.warning("Camera source %r unavailable; retrying in 1s", self.source)
                        time.sleep(1.0)
                        continue
                    self.is_connected = True
                    logger.info("Connected to camera source %r", self.source)

                ok, frame = cap.read()
                if not ok or frame is None:
                    self.is_connected = False
                    cap.release()
                    cap = None
                    time.sleep(0.2)
                    continue

                self._frame_id += 1
                with self._raw_lock:
                    self._raw_frame = frame
                    self._raw_seq = self._frame_id
                self.buffer.push(frame, self._frame_id)
        finally:
            if cap is not None:
                cap.release()
            self.is_connected = False