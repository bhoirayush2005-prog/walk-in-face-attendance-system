"""
Stage 7: Non-blocking SQL attendance persistence.
Publishes confirmed events to a Redis Stream off the hot path; a background
worker batch-upserts into PostgreSQL/MySQL (with SQLite fallback) using the
idempotent UNIQUE(user_id, attendance_date, period_id) constraint.
"""

from collections import deque
from datetime import datetime
import logging
import threading

import redis
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.extensions import db
from app.face_engine.cache import face_cache
from app.models import AttendanceLog

logger = logging.getLogger(__name__)


class AttendanceEventWorker:
    """Publishes to Redis Streams and consumes in batches for async SQL upserts."""

    def __init__(self):
        self._app = None
        self._redis = None
        self._stream = "stream:attendance"
        self._group = "attendance_workers"
        self._consumer = "worker-1"
        self._batch_size = 25
        self._block_ms = 200
        self._stop_event = threading.Event()
        self._thread = None
        self._feed_lock = threading.Lock()
        self._recent_events = deque(maxlen=20)

    def set_app(self, app):
        self._app = app

    def init_and_start(self, app, redis_client, stream_name, group_name, batch_size=25, block_ms=200):
        self._app = app
        self._redis = redis_client
        self._stream = stream_name
        self._group = group_name
        self._batch_size = batch_size
        self._block_ms = block_ms

        try:
            self._redis.xgroup_create(self._stream, self._group, id="$", mkstream=True)
        except redis.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._consume_loop, name="attendance-db-worker", daemon=True
        )
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def publish(self, match_info, session_id, period_id, camera_id, confidence_pct, cutoff_time):
        """Hot-path call: non-blocking Redis XADD (microseconds, zero SQL), or direct DB fallback."""
        if self._redis is None and self._app is None:
            logger.warning("Attendance event dropped: neither Redis nor DB app is attached.")
            return False
        now = datetime.now()
        att_status = "late" if now.time() > cutoff_time else "present"
        time_str = now.strftime("%I:%M %p")

        if self._redis is not None:
            self._redis.xadd(
                self._stream,
                {
                    "user_id": str(match_info["user_id"]),
                    "name": match_info["name"],
                    "roll_no": match_info["roll_no"],
                    "division": match_info["division"],
                    "session_id": str(session_id or 0),
                    "period_id": str(period_id),
                    "camera_id": camera_id,
                    "confidence": str(confidence_pct),
                    "status": att_status,
                    "captured_at": now.isoformat(),
                },
            )
        elif self._app is not None:
            self._batch_upsert(
                [
                    {
                        "user_id": int(match_info["user_id"]),
                        "attendance_date": now.date(),
                        "period_id": int(period_id),
                        "session_id": int(session_id) if session_id else None,
                        "camera_id": camera_id,
                        "check_in_time": now.time().replace(microsecond=0),
                        "status": att_status,
                        "match_confidence": float(confidence_pct),
                        "created_at": now,
                    }
                ]
            )

        # Immediately update in-memory feed & counts for live dashboard UI
        present_count, late_count = face_cache.mark_user_today(
            match_info["user_id"], time_str, is_late=(att_status == "late")
        )
        with self._feed_lock:
            self._recent_events.appendleft(
                {
                    "name": match_info["name"],
                    "roll_no": match_info["roll_no"],
                    "division": match_info["division"],
                    "time": time_str,
                    "match": confidence_pct,
                    "attendance": att_status,
                    "present_count": present_count,
                    "late_count": late_count,
                }
            )
        return True

    def get_recent_events(self):
        with self._feed_lock:
            return list(self._recent_events)

    def _batch_upsert(self, rows):
        """Idempotent bulk insert respecting UNIQUE(user_id, attendance_date, period_id)."""
        if not rows:
            return

        # Deduplicate inside the batch
        unique_map = {}
        for r in rows:
            unique_map[(r["user_id"], r["attendance_date"], r["period_id"])] = r
        deduped = list(unique_map.values())

        with self._app.app_context():
            dialect = db.engine.dialect.name
            table = AttendanceLog.__table__
            if dialect == "postgresql":
                stmt = pg_insert(table).values(deduped).on_conflict_do_nothing(
                    constraint="uq_user_date_period"
                )
            elif dialect == "mysql":
                stmt = mysql_insert(table).values(deduped).prefix_with("IGNORE")
            else:
                stmt = sqlite_insert(table).values(deduped).on_conflict_do_nothing(
                    index_elements=["user_id", "attendance_date", "period_id"]
                )
            db.session.execute(stmt)
            db.session.commit()

    def _consume_loop(self):
        while not self._stop_event.is_set():
            try:
                messages = self._redis.xreadgroup(
                    groupname=self._group,
                    consumername=self._consumer,
                    streams={self._stream: ">"},
                    count=self._batch_size,
                    block=self._block_ms,
                )
                if not messages:
                    continue

                rows, msg_ids = [], []
                for _, entries in messages:
                    for msg_id, fields in entries:
                        msg_ids.append(msg_id)
                        captured = datetime.fromisoformat(fields[b"captured_at"].decode("utf-8"))
                        raw_session = fields.get(b"session_id", b"0")
                        sess_val = int(raw_session) if raw_session else 0
                        rows.append(
                            {
                                "user_id": int(fields[b"user_id"]),
                                "attendance_date": captured.date(),
                                "period_id": int(fields[b"period_id"]),
                                "session_id": sess_val if sess_val > 0 else None,
                                "camera_id": fields[b"camera_id"].decode("utf-8"),
                                "check_in_time": captured.time().replace(microsecond=0),
                                "status": fields[b"status"].decode("utf-8"),
                                "match_confidence": float(fields[b"confidence"]),
                                "created_at": datetime.now(),
                            }
                        )

                self._batch_upsert(rows)
                if msg_ids:
                    self._redis.xack(self._stream, self._group, *msg_ids)
            except Exception as exc:
                logger.exception("AttendanceEventWorker error: %s", exc)


event_worker = AttendanceEventWorker()