"""
Stage 3: Self-contained two-stage ByteTrack-style multi-face tracker,
entry/dwell ROI zone enforcement, and Redis trackId -> studentId TTL cache (30-60s)
with in-memory TTL fallback when Redis is unavailable.

Why self-contained instead of supervision.ByteTrack:
- supervision >= 0.34 removed sv.ByteTrack.
- This tracker implements the same core two-stage IoU association
  (high-confidence first, low-confidence second, plus a lost-track buffer)
  with zero extra dependencies.
"""

import time

import numpy as np


def _iou(a, b):
    xx1, yy1 = max(a[0], b[0]), max(a[1], b[1])
    xx2, yy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, xx2 - xx1) * max(0.0, yy2 - yy1)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return inter / (area_a + area_b - inter + 1e-6)


class _TrackState:
    __slots__ = ("track_id", "bbox", "score", "lost_frames")

    def __init__(self, track_id, bbox, score):
        self.track_id = track_id
        self.bbox = bbox
        self.score = score
        self.lost_frames = 0


class FaceTracker:
    """Maintains persistent track IDs across occlusions + caches verified identities."""

    def __init__(
        self,
        redis_client=None,
        camera_id="cam_door_1",
        roi_norm=(0.15, 0.10, 0.85, 0.95),
        min_dwell_frames=2,
        cache_ttl_sec=45,
        high_thresh=0.45,
        low_thresh=0.15,
        iou_thresh=0.25,
        lost_track_buffer=30,
    ):
        self._redis = redis_client
        self._camera_id = camera_id
        self._roi_norm = roi_norm
        self._min_dwell_frames = max(1, min_dwell_frames)
        self._cache_ttl_sec = cache_ttl_sec
        self._high_thresh = high_thresh
        self._low_thresh = low_thresh
        self._iou_thresh = iou_thresh
        self._lost_buffer = max(1, lost_track_buffer)

        self._next_id = 1
        self._tracks = {}  # {track_id: _TrackState}
        self._dwell_counts = {}  # {track_id: int}
        self._mem_cache = {}  # Fallback {key: (student_id, expires_at_monotonic)}

    def attach_redis(self, redis_client):
        self._redis = redis_client

    def _cache_key(self, track_id):
        return f"track:{self._camera_id}:{track_id}"

    def get_cached_student(self, track_id):
        key = self._cache_key(track_id)
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
                if raw is not None:
                    return int(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
                return None
            except Exception:
                return None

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
            try:
                self._redis.set(key, str(student_id), ex=self._cache_ttl_sec)
                return
            except Exception:
                pass
        self._mem_cache[key] = (int(student_id), time.monotonic() + self._cache_ttl_sec)

    def is_inside_roi(self, bbox, frame_w, frame_h):
        x1, y1, x2, y2 = self._roi_norm
        cx = (bbox[0] + bbox[2]) * 0.5 / float(frame_w)
        cy = (bbox[1] + bbox[3]) * 0.5 / float(frame_h)
        return (x1 <= cx <= x2) and (y1 <= cy <= y2)

    def _associate(self, track_ids, det_indices, detections, min_iou):
        """Greedy highest-IoU one-to-one matching."""
        if not track_ids or not det_indices:
            return [], list(track_ids), list(det_indices)

        pairs = []
        for tid in track_ids:
            tb = self._tracks[tid].bbox
            for di in det_indices:
                score = _iou(tb, detections[di]["bbox"])
                if score >= min_iou:
                    pairs.append((score, tid, di))
        pairs.sort(key=lambda x: x[0], reverse=True)

        matched_tids, matched_dis, matches = set(), set(), []
        for _, tid, di in pairs:
            if tid in matched_tids or di in matched_dis:
                continue
            matched_tids.add(tid)
            matched_dis.add(di)
            matches.append((tid, di))

        unmatched_tids = [t for t in track_ids if t not in matched_tids]
        unmatched_dis = [d for d in det_indices if d not in matched_dis]
        return matches, unmatched_tids, unmatched_dis

    def update(self, detections, frame_w, frame_h):
        """
        Two-stage ByteTrack-style association with SCRFD detections.
        Returns list of dicts enriched with `track_id`, `in_roi`, `dwell_ok`.
        """
        high_idx = [i for i, d in enumerate(detections) if d["score"] >= self._high_thresh]
        low_idx = [
            i for i, d in enumerate(detections)
            if self._low_thresh <= d["score"] < self._high_thresh
        ]

        existing_ids = list(self._tracks.keys())

        # Pass 1: Match existing tracks against high-confidence detections
        m1, rem_tids, rem_high = self._associate(
            existing_ids, high_idx, detections, self._iou_thresh
        )
        # Pass 2: Match remaining tracks against low-confidence detections (brief occlusions)
        m2, lost_tids, _ = self._associate(
            rem_tids, low_idx, detections, self._iou_thresh
        )

        out = []
        active_ids = set()

        for tid, di in m1 + m2:
            det = detections[di]
            tr = self._tracks[tid]
            tr.bbox = np.asarray(det["bbox"], dtype=np.float32).tolist()
            tr.score = float(det["score"])
            tr.lost_frames = 0
            active_ids.add(tid)

            in_roi = self.is_inside_roi(det["bbox"], frame_w, frame_h)
            if in_roi:
                self._dwell_counts[tid] = self._dwell_counts.get(tid, 0) + 1
            else:
                self._dwell_counts.pop(tid, None)

            item = dict(det)
            item["track_id"] = tid
            item["in_roi"] = in_roi
            item["dwell_ok"] = self._dwell_counts.get(tid, 0) >= self._min_dwell_frames
            out.append(item)

        # Spawn new tracks for unmatched high-confidence detections
        for di in rem_high:
            det = detections[di]
            tid = self._next_id
            self._next_id += 1
            self._tracks[tid] = _TrackState(
                tid,
                np.asarray(det["bbox"], dtype=np.float32).tolist(),
                float(det["score"]),
            )
            active_ids.add(tid)

            in_roi = self.is_inside_roi(det["bbox"], frame_w, frame_h)
            if in_roi:
                self._dwell_counts[tid] = 1

            item = dict(det)
            item["track_id"] = tid
            item["in_roi"] = in_roi
            item["dwell_ok"] = self._dwell_counts.get(tid, 0) >= self._min_dwell_frames
            out.append(item)

        # Age lost tracks and remove expired ones
        for tid in lost_tids:
            tr = self._tracks[tid]
            tr.lost_frames += 1
            if tr.lost_frames > self._lost_buffer:
                self._tracks.pop(tid, None)
                self._dwell_counts.pop(tid, None)

        return out

    def reset(self):
        self._tracks.clear()
        self._dwell_counts.clear()
        self._mem_cache.clear()
        self._next_id = 1
