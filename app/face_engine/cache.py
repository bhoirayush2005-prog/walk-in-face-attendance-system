"""
Stage 6: Redis Stack / Redis 8 Vector Search (FLAT / HNSW with IP metric on
512-D L2-normalized float32 blobs), N-of-M consensus voting, and atomic
SET cooldown:{camera_id}:{user_id} 1 EX 300 NX locks.
"""

from collections import deque
from datetime import date
import json
import logging
import threading
import time

import numpy as np
import redis

logger = logging.getLogger(__name__)


class RedisFaceStore:
    """Thread-safe RediSearch vector store + today's dashboard check-in cache."""

    def __init__(self, dim=512):
        self._dim = dim
        self._lock = threading.RLock()
        self._pool = None
        self.client = None
        self._index_name = "idx:face_emb"
        self._prefix = "face:emb:"
        self._index_type = "FLAT"
        self._vote_n = 3
        self._vote_m = 5
        self._cooldown_sec = 300

        # Track-level N-of-M voting history: {track_id: deque[user_id_or_None]}
        self._votes = {}

        # In-memory fallback when Redis is unavailable (e.g. local Windows dev)
        self._mem_vectors = []
        self._mem_cooldowns = {}

        # Today's attendance counters for fast admin dashboard/live display
        self._marked_date = date.today()
        self._marked_today = {}
        self._late_today_ids = set()

    def init_redis(
        self,
        redis_url,
        max_connections=20,
        index_name="idx:face_emb",
        prefix="face:emb:",
        index_type="FLAT",
        dim=512,
        vote_n=3,
        vote_m=5,
        cooldown_sec=300,
    ):
        self._dim = dim
        self._index_name = index_name
        self._prefix = prefix
        self._index_type = index_type.upper()
        self._vote_n = vote_n
        self._vote_m = vote_m
        self._cooldown_sec = cooldown_sec

        pool = redis.ConnectionPool.from_url(
            redis_url,
            max_connections=max_connections,
            decode_responses=False,  # Required for raw float32 vector blobs
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        client = redis.Redis(connection_pool=pool)
        try:
            client.ping()
            self._pool = pool
            self.client = client
            self.ensure_index()
        except Exception:
            self._pool = None
            self.client = None
            raise

    @property
    def is_ready(self):
        return self.client is not None

    def ensure_index(self):
        """Create RediSearch HASH vector index if it does not exist yet."""
        try:
            self.client.execute_command("FT.INFO", self._index_name)
            return
        except redis.ResponseError:
            pass

        if self._index_type == "HNSW":
            vec_args = [
                "HNSW", "10",
                "TYPE", "FLOAT32",
                "DIM", str(self._dim),
                "DISTANCE_METRIC", "IP",
                "M", "16",
                "EF_CONSTRUCTION", "200",
            ]
        else:
            vec_args = [
                "FLAT", "6",
                "TYPE", "FLOAT32",
                "DIM", str(self._dim),
                "DISTANCE_METRIC", "IP",
            ]

        self.client.execute_command(
            "FT.CREATE", self._index_name,
            "ON", "HASH",
            "PREFIX", "1", self._prefix,
            "SCHEMA",
            "user_id", "TAG",
            "name", "TEXT",
            "roll_no", "TAG",
            "division", "TAG",
            "vector", "VECTOR", *vec_args,
        )
        logger.info("Created RediSearch index %s (%s, DIM=%d)", self._index_name, self._index_type, self._dim)

    def _norm_array(self, vec):
        arr = np.asarray(vec, dtype=np.float32)
        if arr.shape != (self._dim,):
            return None
        norm = float(np.linalg.norm(arr))
        if norm <= 0.0:
            return None
        return (arr / norm).astype(np.float32)

    def _norm_bytes(self, vec):
        normed = self._norm_array(vec)
        return None if normed is None else normed.tobytes()

    def reload_faces_from_db(self, db_session, User, FaceEncoding):
        """Rebuild all active student vectors in Redis (or RAM fallback) from SQL."""
        rows = (
            db_session.query(
                User.id, User.name, User.roll_no, User.division, FaceEncoding.id, FaceEncoding.vector_json
            )
            .join(FaceEncoding, FaceEncoding.user_id == User.id)
            .filter(User.is_active_student.is_(True))
            .all()
        )

        if not self.is_ready:
            mem = []
            for user_id, name, roll_no, division, _enc_id, vec_json in rows:
                arr = self._norm_array(json.loads(vec_json))
                if arr is None:
                    continue
                mem.append(
                    {
                        "user_id": int(user_id),
                        "name": name,
                        "roll_no": roll_no,
                        "division": division,
                        "vector": arr,
                    }
                )
            with self._lock:
                self._mem_vectors = mem
            return

        # Remove stale keys first
        existing = list(self.client.scan_iter(match=f"{self._prefix}*", count=500))
        pipe = self.client.pipeline(transaction=False)
        for key in existing:
            pipe.delete(key)

        for user_id, name, roll_no, division, enc_id, vec_json in rows:
            blob = self._norm_bytes(json.loads(vec_json))
            if blob is None:
                continue
            key = f"{self._prefix}{user_id}:{enc_id}"
            pipe.hset(
                key,
                mapping={
                    "user_id": str(user_id),
                    "name": name,
                    "roll_no": roll_no,
                    "division": division,
                    "vector": blob,
                },
            )
        pipe.execute()

    def sync_user_vectors(self, user, encodings_list):
        """Upsert one student's vectors in Redis (or RAM fallback) after registration/re-capture."""
        if not self.is_ready:
            with self._lock:
                self._mem_vectors = [v for v in self._mem_vectors if v["user_id"] != user.id]
                if user.is_active_student:
                    for vec in encodings_list:
                        arr = self._norm_array(vec)
                        if arr is None:
                            continue
                        self._mem_vectors.append(
                            {
                                "user_id": int(user.id),
                                "name": user.name,
                                "roll_no": user.roll_no,
                                "division": user.division,
                                "vector": arr,
                            }
                        )
            return
        self.delete_user_vectors(user.id)
        if not user.is_active_student:
            return
        pipe = self.client.pipeline(transaction=False)
        for idx, vec in enumerate(encodings_list):
            blob = self._norm_bytes(vec)
            if blob is None:
                continue
            pipe.hset(
                f"{self._prefix}{user.id}:{idx}",
                mapping={
                    "user_id": str(user.id),
                    "name": user.name,
                    "roll_no": user.roll_no,
                    "division": user.division,
                    "vector": blob,
                },
            )
        pipe.execute()

    def delete_user_vectors(self, user_id):
        if not self.is_ready:
            with self._lock:
                self._mem_vectors = [v for v in self._mem_vectors if v["user_id"] != user_id]
            return
        keys = list(self.client.scan_iter(match=f"{self._prefix}{user_id}:*", count=50))
        if keys:
            self.client.delete(*keys)

    @staticmethod
    def _parse_knn_reply(reply, threshold, margin):
        if not reply:
            return None, 0.0

        docs = []
        if isinstance(reply, dict):
            # RESP3 (redis-py 8+) returns {b'total_results': N, b'results': [{b'extra_attributes': {...}}]}
            total = reply.get(b"total_results", reply.get("total_results", 0))
            if not total:
                return None, 0.0
            for entry in reply.get(b"results", reply.get("results", [])):
                attrs = entry.get(b"extra_attributes", entry.get("extra_attributes", {}))
                docs.append(
                    {
                        (k.decode("utf-8") if isinstance(k, bytes) else k): v
                        for k, v in attrs.items()
                    }
                )
        else:
            # RESP2 flat list: [total_count, doc_id_1, [k, v, ...], ...]
            if reply[0] == 0:
                return None, 0.0
            for i in range(1, len(reply), 2):
                raw_fields = reply[i + 1]
                docs.append(
                    {
                        (raw_fields[j].decode("utf-8") if isinstance(raw_fields[j], bytes) else raw_fields[j]): raw_fields[j + 1]
                        for j in range(0, len(raw_fields), 2)
                    }
                )

        if not docs:
            return None, 0.0

        best_per_user = {}
        for doc in docs:
            def _dec(val):
                return val.decode("utf-8") if isinstance(val, bytes) else str(val)

            uid = int(_dec(doc["user_id"]))
            dist = float(_dec(doc["dist"]))
            sim = 1.0 - dist  # IP metric on unit vectors => cosine similarity
            if uid not in best_per_user or sim > best_per_user[uid][0]:
                best_per_user[uid] = (
                    sim,
                    {
                        "user_id": uid,
                        "name": _dec(doc["name"]),
                        "roll_no": _dec(doc["roll_no"]),
                        "division": _dec(doc["division"]),
                    },
                )

        ranked = sorted(best_per_user.values(), key=lambda x: x[0], reverse=True)
        top_sim, top_info = ranked[0]
        if top_sim < threshold:
            return None, 0.0
        if len(ranked) > 1 and (top_sim - ranked[1][0]) < margin:
            return None, 0.0

        confidence_pct = round(min(99.9, max(50.0, top_sim * 100.0)), 1)
        return top_info, confidence_pct

    def _search_batch_memory(self, query_vecs, threshold, margin):
        t0 = time.perf_counter()
        with self._lock:
            entries = list(self._mem_vectors)
        if not entries:
            return [(None, 0.0)] * len(query_vecs), (time.perf_counter() - t0) * 1000.0

        mat = np.stack([e["vector"] for e in entries], axis=0)
        results = []
        for vec in query_vecs:
            q = self._norm_array(vec)
            if q is None:
                results.append((None, 0.0))
                continue
            sims = mat @ q
            best_per_user = {}
            for idx, sim in enumerate(sims):
                e = entries[idx]
                uid = e["user_id"]
                s = float(sim)
                if uid not in best_per_user or s > best_per_user[uid][0]:
                    best_per_user[uid] = (
                        s,
                        {
                            "user_id": uid,
                            "name": e["name"],
                            "roll_no": e["roll_no"],
                            "division": e["division"],
                        },
                    )
            ranked = sorted(best_per_user.values(), key=lambda x: x[0], reverse=True)
            top_sim, top_info = ranked[0]
            if top_sim < threshold:
                results.append((None, 0.0))
            elif len(ranked) > 1 and (top_sim - ranked[1][0]) < margin:
                results.append((None, 0.0))
            else:
                confidence_pct = round(min(99.9, max(50.0, top_sim * 100.0)), 1)
                results.append((top_info, confidence_pct))

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return results, elapsed_ms

    def search_batch(self, query_vecs, threshold=0.52, margin=0.06, top_k=10):
        """
        Execute batched FT.SEARCH DIALECT 2 KNN queries over a Redis pipeline,
        falling back to in-memory cosine search when Redis is unavailable.
        Returns (list_of_(match_info_or_None, confidence_pct), elapsed_ms).
        """
        if not query_vecs:
            return [], 0.0
        if not self.is_ready:
            return self._search_batch_memory(query_vecs, threshold, margin)

        t0 = time.perf_counter()
        pipe = self.client.pipeline(transaction=False)
        valid_mask = []
        for vec in query_vecs:
            blob = self._norm_bytes(vec)
            if blob is None:
                valid_mask.append(False)
                continue
            valid_mask.append(True)
            pipe.execute_command(
                "FT.SEARCH",
                self._index_name,
                f"*=>[KNN {top_k} @vector $vec AS dist]",
                "PARAMS", "2", "vec", blob,
                "SORTBY", "dist", "ASC",
                "RETURN", "5", "user_id", "name", "roll_no", "division", "dist",
                "DIALECT", "2",
            )
        replies = iter(pipe.execute())
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        results = []
        for ok in valid_mask:
            if not ok:
                results.append((None, 0.0))
            else:
                results.append(self._parse_knn_reply(next(replies), threshold, margin))
        return results, elapsed_ms

    def record_vote(self, track_id, match_info):
        """Require N-of-M consistent top-1 matches before confirming identity."""
        uid = match_info["user_id"] if match_info else None
        with self._lock:
            dq = self._votes.setdefault(track_id, deque(maxlen=self._vote_m))
            dq.append(uid)
            if uid is None:
                return False
            return sum(1 for v in dq if v == uid) >= self._vote_n

    def acquire_cooldown(self, camera_id, user_id):
        """Atomic lock preventing duplicate attendance triggers across cameras/threads."""
        if not self.is_ready:
            logger.warning("acquire_cooldown skipped: Redis is not connected.")
            return False
        key = f"cooldown:{camera_id}:{user_id}"
        if self.is_ready:
            return bool(self.client.set(key, b"1", ex=self._cooldown_sec, nx=True))
        now = time.monotonic()
        with self._lock:
            exp = self._mem_cooldowns.get(key, 0.0)
            if exp > now:
                return False
            self._mem_cooldowns[key] = now + self._cooldown_sec
            return True

    def clear_track_votes(self, track_id):
        with self._lock:
            self._votes.pop(track_id, None)

    def clear_all_votes(self):
        with self._lock:
            self._votes.clear()

    # --- Dashboard / today's count compatibility helpers (used by admin.py) ---

    def reload_today_attendance(self, db_session, AttendanceLog, User=None):
        today = date.today()
        query = db_session.query(
            AttendanceLog.user_id,
            AttendanceLog.check_in_time,
            AttendanceLog.status,
        ).filter(AttendanceLog.attendance_date == today)
        if User is not None:
            query = query.join(User, User.id == AttendanceLog.user_id).filter(
                User.is_active_student.is_(True)
            )
        marked, late_ids = {}, set()
        for user_id, check_time, status in query.all():
            marked[user_id] = check_time.strftime("%I:%M %p")
            if status == "late":
                late_ids.add(user_id)
        with self._lock:
            self._marked_date = today
            self._marked_today = marked
            self._late_today_ids = late_ids

    def _ensure_current_day(self):
        today = date.today()
        if self._marked_date != today:
            self._marked_date = today
            self._marked_today = {}
            self._late_today_ids = set()

    def get_marked_time(self, user_id):
        with self._lock:
            self._ensure_current_day()
            return self._marked_today.get(user_id)

    def mark_user_today(self, user_id, time_str, is_late):
        with self._lock:
            self._ensure_current_day()
            self._marked_today[user_id] = time_str
            if is_late:
                self._late_today_ids.add(user_id)
            return len(self._marked_today), len(self._late_today_ids)

    def get_today_counts(self):
        with self._lock:
            self._ensure_current_day()
            return len(self._marked_today), len(self._late_today_ids)


face_cache = RedisFaceStore(dim=512)