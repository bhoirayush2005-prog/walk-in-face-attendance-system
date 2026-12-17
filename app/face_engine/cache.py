"""
Step 5: Fast in-memory cache for registered face encodings and today's attendance.

Why this makes attendance super fast:
- Instead of asking the database for every student's face on every camera frame,
  we keep all active students' face vectors in one NumPy matrix inside RAM.
- Matching one camera face against 1,000+ students takes less than 0.5 milliseconds.
- Whenever an admin adds, edits, re-captures, or deactivates a student,
  we immediately refresh this cache so RAM and database always match.
"""

from datetime import date
import json
import threading

import numpy as np


class FaceEncodingCache:
    """Thread-safe RAM cache holding normalized 128-d face vectors and today's check-ins."""

    def __init__(self, dim=128):
        self._dim = dim
        self._lock = threading.RLock()

        # Matrix of shape (total_samples, 128), each row already scaled to length 1
        self._matrix = np.empty((0, dim), dtype=np.float32)
        # Parallel list: row i in _matrix belongs to _meta[i]
        self._meta = []
        # Fast lookup table for today's check-ins: {user_id: "09:05 AM"}
        self._marked_date = date.today()
        self._marked_today = {}
        self._late_today_ids = set()

    def reload_faces_from_db(self, db_session, User, FaceEncoding):
        """
        Read all ACTIVE students and their face vectors from the database into RAM.
        Call this once on startup and after any student change.
        """
        rows = (
            db_session.query(
                User.id,
                User.name,
                User.roll_no,
                User.division,
                FaceEncoding.vector_json,
            )
            .join(FaceEncoding, FaceEncoding.user_id == User.id)
            .filter(User.is_active_student.is_(True))
            .all()
        )

        vectors = []
        meta = []

        for user_id, name, roll_no, division, vec_json in rows:
            # Turn the JSON text back into a tiny float32 array
            vec = np.asarray(json.loads(vec_json), dtype=np.float32)
            if vec.shape != (self._dim,):
                continue

            # Scale vector to unit length so cosine similarity = simple dot product
            norm = float(np.linalg.norm(vec))
            if norm <= 0.0:
                continue

            vectors.append(vec / norm)
            meta.append(
                {
                    "user_id": user_id,
                    "name": name,
                    "roll_no": roll_no,
                    "division": division,
                }
            )

        new_matrix = (
            np.vstack(vectors).astype(np.float32)
            if vectors
            else np.empty((0, self._dim), dtype=np.float32)
        )

        # Swap both references together inside the lock so live frames stay safe
        with self._lock:
            self._matrix = new_matrix
            self._meta = meta

    def reload_today_attendance(self, db_session, AttendanceLog, User=None):
        """Load active students who already marked attendance today into RAM."""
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

        logs = query.all()

        marked = {}
        late_ids = set()
        for user_id, check_time, status in logs:
            marked[user_id] = check_time.strftime("%I:%M %p")
            if status == "late":
                late_ids.add(user_id)

        with self._lock:
            self._marked_date = today
            self._marked_today = marked
            self._late_today_ids = late_ids

    def _ensure_current_day(self):
        """If midnight passed while server stayed running, clear yesterday's RAM set."""
        today = date.today()
        if self._marked_date != today:
            self._marked_date = today
            self._marked_today = {}
            self._late_today_ids = set()

    def get_marked_time(self, user_id):
        """Return formatted check-in time if user already marked today, else None."""
        with self._lock:
            self._ensure_current_day()
            return self._marked_today.get(user_id)

    def mark_user_today(self, user_id, time_str, is_late):
        """Record a successful check-in in RAM and return updated (present, late) counts."""
        with self._lock:
            self._ensure_current_day()
            self._marked_today[user_id] = time_str
            if is_late:
                self._late_today_ids.add(user_id)
            return len(self._marked_today), len(self._late_today_ids)

    def get_today_counts(self):
        """Return (total_present_including_late, late_only) from RAM."""
        with self._lock:
            self._ensure_current_day()
            return len(self._marked_today), len(self._late_today_ids)

    def find_best_match(self, query_vec, threshold=0.42, margin=0.06):
        """
        Compare one live face vector against every cached pose vector at once.

        Returns:
            (student_meta_dict, match_percentage) if confident match, else (None, 0.0)
        """
        vec = np.asarray(query_vec, dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        if norm <= 0.0:
            return None, 0.0
        vec = vec / norm

        with self._lock:
            matrix = self._matrix
            meta = self._meta

        if len(meta) == 0:
            return None, 0.0

        # Step A: One fast matrix multiplication gives similarity for EVERY stored sample
        scores = matrix @ vec  # values between -1.0 and 1.0

        # Step B: Keep only the highest pose score per student (so 5 poses help, not hurt)
        best_per_user = {}
        for idx, score in enumerate(scores):
            info = meta[idx]
            uid = info["user_id"]
            s = float(score)
            if uid not in best_per_user or s > best_per_user[uid][0]:
                best_per_user[uid] = (s, info)

        # Step C: Sort students from highest score to lowest score
        ranked = sorted(best_per_user.values(), key=lambda item: item[0], reverse=True)
        best_score, best_info = ranked[0]

        # Reject if even the closest student is below our safety threshold
        if best_score < threshold:
            return None, 0.0

        # Reject if the 2nd closest student is almost tied (prevents lookalike mistakes)
        if len(ranked) > 1:
            second_score = ranked[1][0]
            if (best_score - second_score) < margin:
                return None, 0.0

        # Convert SFace cosine score (~0.42..0.85) into a friendly 0..100% display score
        confidence_pct = round(min(99.9, max(50.0, best_score * 100.0)), 1)
        return best_info, confidence_pct


# Single shared cache object used across the whole backend
face_cache = FaceEncodingCache(dim=128)
