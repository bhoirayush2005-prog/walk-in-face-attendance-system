"""
Stage 3: ByteTrack multi-face tracker, entry/dwell ROI zone enforcement,
and Redis trackId -> studentId TTL cache (30-60s).
"""

import time

import numpy as np
import supervision as sv

try:
    from trackers import ByteTrackTracker as _ByteTrackTracker
    _USE_TRACKERS_PKG = True
except ImportError:
    _ByteTrackTracker = sv.ByteTrack
    _USE_TRACKERS_PKG = False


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
        if _USE_TRACKERS_PKG:
            self._tracker = _ByteTrackTracker(
                track_activation_threshold=0.45,
                lost_track_buffer=30,
                minimum_iou_threshold=0.25,
                minimum_consecutive_frames=1,
                frame_rate=30,
            )
        else:
            self._tracker = _ByteTrackTracker(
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
        self._mem_cache = {}  # Fallback {key: (student_id, expires_at_monotonic)}

    def attach_redis(self, redis_client):
        self._redis = redis_client

    def _cache_key(self, track_id):
        return f"track:{self._camera_id}:{track_id}"

    def get_cached_student(self, track_id):
        key = self._cache_key(track_id)
        if self._redis is not None:
            raw = self._redis.get(key)
            if raw is None:
                return None
            return int(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
        entry = self._mem_cache.get(key)
        if entry is None:
            return None
        student_id, exp = entry
        if exp <= time.monotonic():
            self._mem_cache.pop(key, None)
            return None
        return student_id

    def set_cached_student(self, track_id, student_id):
        key = self._cache_key(track_id)
        if self._redis is not None:
            self._redis.set(key, str(student_id), ex=self._cache_ttl_sec)
            return
        self._mem_cache[key] = (int(student_id), time.monotonic() + self._cache_ttl_sec)

    def is_inside_roi(self, bbox, frame_w, frame_h):
        x1, y1, x2, y2 = self._roi_norm
        cx = (bbox[0] + bbox[2]) * 0.5 / float(frame_w)
        cy = (bbox[1] + bbox[3]) * 0.5 / float(frame_h)
        return (x1 <= cx <= x2) and (y1 <= cy <= y2)

    def _tracker_update(self, sv_dets):
        if _USE_TRACKERS_PKG:
            return self._tracker.update(sv_dets)
        return self._tracker.update_with_detections(sv_dets)

    def update(self, detections, frame_w, frame_h):
        """
        Update ByteTrack with SCRFD detections.
        Returns list of dicts enriched with `track_id`, `in_roi`, `dwell_ok`.
        """
        if not detections:
            self._tracker_update(sv.Detections.empty())
            return []

        xyxy = np.array([d["bbox"] for d in detections], dtype=np.float32)
        confs = np.array([d["score"] for d in detections], dtype=np.float32)
        sv_dets = sv.Detections(xyxy=xyxy, confidence=confs)
        tracked = self._tracker_update(sv_dets)

        if tracked.tracker_id is None or len(tracked.tracker_id) == 0:
            return []

        active_ids = set()
        out = []
        for idx, tid_raw in enumerate(tracked.tracker_id):
            tid = int(tid_raw)
            if tid < 0:
                continue
            active_ids.add(tid)
            tbox = tracked.xyxy[idx]

            best_det = max(detections, key=lambda d: _iou(tbox, d["bbox"]))
            if _iou(tbox, best_det["bbox"]) < 0.25:
                continue

            in_roi = self.is_inside_roi(best_det["bbox"], frame_w, frame_h)
            if in_roi:
                self._dwell_counts[tid] = self._dwell_counts.get(tid, 0) + 1
            else:
                self._dwell_counts.pop(tid, None)

            item = dict(best_det)
            item["track_id"] = tid
            item["in_roi"] = in_roi
            item["dwell_ok"] = self._dwell_counts.get(tid, 0) >= self._min_dwell_frames
            out.append(item)

        # Clean up dropped tracks
        stale = [tid for tid in self._dwell_counts if tid not in active_ids]
        for tid in stale:
            self._dwell_counts.pop(tid, None)

        return out

    def reset(self):
        self._tracker.reset()
        self._dwell_counts.clear()
        self._mem_cache.clear()