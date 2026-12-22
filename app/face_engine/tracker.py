"""
Stage 3: ByteTrack multi-face tracker, entry/dwell ROI zone enforcement,
and Redis trackId -> studentId TTL cache (30-60s).
"""

import numpy as np
import supervision as sv


def _iou(a, b):
    xx1, yy1 = max(a[0], b[0]), max(a[1], b[1])
    xx2, yy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, xx2 - xx1) * max(0.0, yy2 - yy1)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return inter / (area_a + area_b - inter + 1e-6)


class FaceTracker:
    """Maintains persistent track IDs across occlusions + caches verified identities."""

    def __init__(
        self,
        redis_client=None,
        camera_id="cam_door_1",
        roi_norm=(0.15, 0.10, 0.85, 0.95),
        min_dwell_frames=2,
        cache_ttl_sec=45,
    ):
        self._tracker = sv.ByteTrack(
            track_activation_threshold=0.45,
            lost_track_buffer=30,
            minimum_matching_threshold=0.75,
            frame_rate=30,
        )
        self._redis = redis_client
        self._camera_id = camera_id
        self._roi_norm = roi_norm
        self._min_dwell_frames = max(1, min_dwell_frames)
        self._cache_ttl_sec = cache_ttl_sec
        self._dwell_counts = {}  # {track_id: int}

    def attach_redis(self, redis_client):
        self._redis = redis_client

    def _cache_key(self, track_id):
        return f"track:{self._camera_id}:{track_id}"

    def get_cached_student(self, track_id):
        if self._redis is None:
            return None
        raw = self._redis.get(self._cache_key(track_id))
        if raw is None:
            return None
        return int(raw.decode("utf-8") if isinstance(raw, bytes) else raw)

    def set_cached_student(self, track_id, student_id):
        if self._redis is None:
            return
        self._redis.set(self._cache_key(track_id), str(student_id), ex=self._cache_ttl_sec)

    def is_inside_roi(self, bbox, frame_w, frame_h):
        x1, y1, x2, y2 = self._roi_norm
        cx = (bbox[0] + bbox[2]) * 0.5 / float(frame_w)
        cy = (bbox[1] + bbox[3]) * 0.5 / float(frame_h)
        return (x1 <= cx <= x2) and (y1 <= cy <= y2)

    