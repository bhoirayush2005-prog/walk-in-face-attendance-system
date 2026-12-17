"""
Step 12: Live walk-in attendance route (/attendance/process-frame).

Supports two modes (configured in app/config.py):
1. Walk-By Mode (default, REQUIRE_BLINK_LIVENESS = False):
   - Built for < 1 second casual walk-past attendance (no stopping, no blinking).
   - Checks up to MAX_FACES_PER_FRAME sharp faces per frame (~15-30 ms total).
   - Marks multiple students even if they walk past together!
2. Strict Blink Mode (REQUIRE_BLINK_LIVENESS = True):
   - Requires the student to blink once before attendance is recorded.
"""

from datetime import date, datetime
import threading
import time

from flask import current_app, jsonify, request
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.face_engine.cache import face_cache
from app.face_engine.detector import face_engine
from app.face_engine.liveness import liveness_checker
from app.models import AttendanceLog, LiveSession, User
from app.utils.decorators import admin_required

# Optional 2-frame streak tracker when WALKBY_CONFIRM_FRAMES > 1
_streak_lock = threading.Lock()
_walkby_streaks = {}  # {(client_id, user_id): (count, last_seen_monotonic)}


def _record_attendance(match_info, confidence_pct):
    """
    Save one student's attendance in the database and update RAM cache.
    Returns (outcome, payload_dict) where outcome is 'marked' or 'already_marked'.
    """
    now = datetime.now()
    today = date.today()
    cutoff = current_app.config["LATE_CUTOFF_TIME"]
    att_status = "late" if now.time() > cutoff else "present"
    time_str = now.strftime("%I:%M %p")

    log = AttendanceLog(
        user_id=match_info["user_id"],
        attendance_date=today,
        check_in_time=now.time().replace(microsecond=0),
        status=att_status,
        match_confidence=confidence_pct,
    )

    try:
        db.session.add(log)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        face_cache.reload_today_attendance(db.session, AttendanceLog, User)
        existing_time = face_cache.get_marked_time(match_info["user_id"]) or time_str
        return "already_marked", {
            "name": match_info["name"],
            "roll_no": match_info["roll_no"],
            "division": match_info["division"],
            "time": existing_time,
        }

    present_count, late_count = face_cache.mark_user_today(
        match_info["user_id"],
        time_str,
        is_late=(att_status == "late"),
    )

    return "marked", {
        "name": match_info["name"],
        "roll_no": match_info["roll_no"],
        "division": match_info["division"],
        "time": time_str,
        "match": confidence_pct,
        "attendance": att_status,
        "present_count": present_count,
        "late_count": late_count,
    }


def _passes_walkby_streak(client_id, user_id, required_frames):
    """Return True if we saw this same student enough consecutive frames within 1 second."""
    if required_frames <= 1:
        return True

    now = time.monotonic()
    key = (client_id, user_id)
    with _streak_lock:
        # Clean up expired streaks (> 1.5s old)
        stale = [k for k, (_, ts) in _walkby_streaks.items() if (now - ts) > 1.5]
        for k in stale:
            _walkby_streaks.pop(k, None)

        prev_count, prev_ts = _walkby_streaks.get(key, (0, 0.0))
        new_count = prev_count + 1 if (now - prev_ts) <= 1.0 else 1
        if new_count >= required_frames:
            _walkby_streaks.pop(key, None)
            return True

        _walkby_streaks[key] = (new_count, now)
        return False


def register_attendance_routes(app):
    @app.route("/attendance/process-frame", methods=["POST"])
    @admin_required
    def process_frame():
        # 0. Make sure the AI models were downloaded and loaded
        if not face_engine.is_ready:
            return jsonify(status="no_face")

        # 1. Make sure an admin actually started a live session
        active_session = LiveSession.query.filter_by(is_active=True).first()
        if not active_session:
            return jsonify(status="no_face")

        data = request.get_json(silent=True) or {}
        frame_data = data.get("frame")
        client_id = str(data.get("client_id") or "default")

        threshold = current_app.config["FACE_MATCH_THRESHOLD"]
        margin = current_app.config["FACE_MATCH_MARGIN"]

        # -------------------- FAST WALK-BY MODE (< 1 SECOND) --------------------
        if not current_app.config["REQUIRE_BLINK_LIVENESS"]:
            bgr_img, vectors = face_engine.detect_and_encode_many_live(
                frame_data,
                max_faces=current_app.config["MAX_FACES_PER_FRAME"],
            )
            if bgr_img is None or not vectors:
                return jsonify(status="no_face")

            marked_people = []
            already_people = []
            confirm_frames = current_app.config["WALKBY_CONFIRM_FRAMES"]

            for vec in vectors:
                match_info, confidence_pct = face_cache.find_best_match(
                    vec,
                    threshold=threshold,
                    margin=margin,
                )
                if match_info is None:
                    continue

                marked_time = face_cache.get_marked_time(match_info["user_id"])
                if marked_time is not None:
                    already_people.append(
                        {
                            "name": match_info["name"],
                            "roll_no": match_info["roll_no"],
                            "division": match_info["division"],
                            "time": marked_time,
                        }
                    )
                    continue

                if not _passes_walkby_streak(client_id, match_info["user_id"], confirm_frames):
                    continue

                outcome, payload = _record_attendance(match_info, confidence_pct)
                if outcome == "marked":
                    marked_people.append(payload)
                else:
                    already_people.append(payload)

            if marked_people:
                primary = dict(marked_people[0])
                primary["status"] = "marked"
                primary["liveness"] = "walkby"
                primary["marked_people"] = marked_people
                return jsonify(primary)

            if already_people:
                primary = dict(already_people[0])
                primary["status"] = "already_marked"
                return jsonify(primary)

            return jsonify(status="unknown")

        # -------------------- STRICT BLINK MODE --------------------
        bgr_img, query_vec = face_engine.detect_and_encode_live(frame_data)
        if bgr_img is None or query_vec is None:
            liveness_checker.note_no_face(client_id)
            return jsonify(status="no_face")

        match_info, confidence_pct = face_cache.find_best_match(
            query_vec,
            threshold=threshold,
            margin=margin,
        )

        if match_info is not None:
            marked_time = face_cache.get_marked_time(match_info["user_id"])
            if marked_time is not None:
                return jsonify(
                    status="already_marked",
                    name=match_info["name"],
                    roll_no=match_info["roll_no"],
                    division=match_info["division"],
                    time=marked_time,
                )

        if not liveness_checker.verify_blink(client_id, bgr_img):
            return jsonify(status="waiting_for_blink")

        if match_info is None:
            liveness_checker.clear_client(client_id)
            return jsonify(status="unknown")

        outcome, payload = _record_attendance(match_info, confidence_pct)
        liveness_checker.clear_client(client_id)
        payload["status"] = outcome
        payload["liveness"] = "blink"
        return jsonify(payload)
