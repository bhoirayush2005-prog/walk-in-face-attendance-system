"""
Live attendance streaming and status endpoints backed by the 7-stage pipeline.
"""

import time

from flask import Response, jsonify

from app.face_engine.pipeline import attendance_pipeline
from app.utils.decorators import admin_required


def _mjpeg_generator():
    last_seq = -1
    while attendance_pipeline.is_running:
        jpeg, seq = attendance_pipeline.get_latest_jpeg_with_seq()
        if jpeg is not None and seq != last_seq:
            last_seq = seq
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            )
            time.sleep(0.01)
        else:
            time.sleep(0.02)


def register_attendance_routes(app):
    @app.route("/attendance/video-feed")
    @admin_required
    def video_feed():
        return Response(
            _mjpeg_generator(),
            mimetype="multipart/x-mixed-replace; boundary=frame",
        )

    @app.route("/attendance/live-status")
    @admin_required
    def live_status():
        return jsonify(attendance_pipeline.get_status())