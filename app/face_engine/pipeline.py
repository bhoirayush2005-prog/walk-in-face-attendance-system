"""
Orchestrator connecting all 7 decoupled stages with per-stage latency logging
and a throttled JPEG preview frame for the Flask admin MJPEG stream.
"""

import logging
import threading
import time

import cv2

from app.face_engine.cache import face_cache
from app.face_engine.camera_buffer import CameraStreamProducer
from app.face_engine.detector import face_engine
from app.face_engine.embedder import TrackEmbeddingBuffer, face_embedder
from app.face_engine.event_worker import event_worker
from app.face_engine.liveness import liveness_checker
from app.face_engine.tracker import FaceTracker

logger = logging.getLogger(__name__)


class AttendancePipeline:
    def __init__(self):
        self._lock = threading.Lock()
        self._thread = None
        self._stop_event = threading.Event()
        self._producer = None
        self._tracker = None
        self._embed_pool = None
        self._session_id = None
        self._cfg = None
        self._latest_jpeg = None
        self._last_status = {"status": "idle", "message": "No active session"}
        self._metrics = {"capture_to_track_ms": 0.0, "inference_batch_ms": 0.0, "redis_knn_ms": 0.0}

    @property
    def is_running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, config, session_id):
        if self.is_running:
            self._session_id = session_id
            return
        self._cfg = dict(config)
        self._session_id = session_id

        self._producer = CameraStreamProducer(
            source=self._cfg["CAMERA_SOURCE"],
            width=self._cfg["CAMERA_WIDTH"],
            height=self._cfg["CAMERA_HEIGHT"],
            fps=self._cfg["CAMERA_FPS"],
            maxlen=self._cfg["FRAME_BUFFER_SIZE"],
            max_age_ms=self._cfg["FRAME_MAX_AGE_MS"],
        )
        self._tracker = FaceTracker(
            redis_client=face_cache.client,
            camera_id=self._cfg["CAMERA_ID"],
            roi_norm=self._cfg["ENTRY_ROI_NORM"],
            min_dwell_frames=self._cfg["ROI_MIN_DWELL_FRAMES"],
            cache_ttl_sec=self._cfg["REDIS_TRACK_CACHE_TTL_SEC"],
        )
        self._embed_pool = TrackEmbeddingBuffer(max_items=self._cfg["TRACK_EMBED_POOL_SIZE"])
        self._producer.start()

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="attendance-pipeline", daemon=True)
        self._thread.start()
        logger.info("7-stage attendance pipeline started (session=%s)", session_id)

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        if self._producer:
            self._producer.stop()
        face_cache.clear_all_votes()
        if self._tracker:
            self._tracker.reset()
        with self._lock:
            self._latest_jpeg = None
            self._last_status = {"status": "idle", "message": "Session ended"}
        logger.info("7-stage attendance pipeline stopped")

    def get_latest_jpeg(self):
        with self._lock:
            return self._latest_jpeg

    def get_status(self):
        present, late = face_cache.get_today_counts()
        with self._lock:
            return {
                **self._last_status,
                "running": self.is_running,
                "camera_connected": bool(self._producer and self._producer.is_connected),
                "present_count": present,
                "late_count": late,
                "recent_events": event_worker.get_recent_events()[:8],
                "metrics": dict(self._metrics),
            }

    def _run(self):
        cfg = self._cfg
        last_metric_log = time.monotonic()

        while not self._stop_event.is_set():
            if not face_engine.is_ready or not face_embedder.is_ready:
                with self._lock:
                    self._last_status = {
                        "status": "error",
                        "message": "AI models are not loaded. Check the models/ folder and restart.",
                    }
                time.sleep(0.5)
                continue

            packet = self._producer.buffer.get_latest(timeout=0.3)
            if packet is None:
                continue
            frame, captured_ts, _ = packet
            h, w = frame.shape[:2]

            # Stage 2: SCRFD detect + blur/pose filter + 112x112 alignment
            try:
                detections = face_engine.detect(frame)
            except Exception as exc:
                logger.exception("Detection error: %s", exc)
                with self._lock:
                    self._last_status = {"status": "error", "message": f"Detection error: {exc}"}
                continue

            # Stage 3: ByteTrack + entry ROI
            tracked = self._tracker.update(detections, w, h)
            cap_to_track_ms = (time.monotonic() - captured_ts) * 1000.0
            self._metrics["capture_to_track_ms"] = round(cap_to_track_ms, 2)

            # Stage 4: Passive RGB liveness + queue eligible tracks for Stage 5
            pending_embeds = []  # [(item, future)]
            annotations = []
            for item in tracked:
                tid = item["track_id"]
                if not item["in_roi"] or not item["dwell_ok"]:
                    annotations.append((item["bbox"], f"#{tid} entering", (180, 180, 180)))
                    continue

                # Stage 3 cache hit: skip embedding & vector search
                cached_uid = self._tracker.get_cached_student(tid)
                if cached_uid is not None:
                    annotations.append((item["bbox"], f"#{tid} verified", (0, 200, 0)))
                    continue

                if cfg["REQUIRE_PASSIVE_LIVENESS"] and liveness_checker.is_ready:
                    avg_prob, is_live, ready = liveness_checker.update_track(tid, frame, item["bbox"])
                    if not ready:
                        annotations.append((item["bbox"], f"#{tid} checking...", (255, 190, 0)))
                        continue
                    if not is_live:
                        annotations.append((item["bbox"], f"#{tid} SPOOF ({avg_prob:.2f})", (0, 0, 255)))
                        continue

                # Submit to Stage 5 dynamic micro-batch queue
                fut = face_embedder.submit(item["aligned"])
                pending_embeds.append((item, fut))

            # Collect Stage 5 embeddings & run Stage 6 batched Redis KNN
            if pending_embeds:
                avg_vecs, valid_items = [], []
                for item, fut in pending_embeds:
                    try:
                        vec = fut.result(timeout=0.15)
                        avg = self._embed_pool.add_and_average(item["track_id"], item["sharpness"], vec)
                        avg_vecs.append(avg)
                        valid_items.append(item)
                    except Exception:
                        continue

                self._metrics["inference_batch_ms"] = round(face_embedder.last_batch_ms, 2)

                if avg_vecs:
                    matches, knn_ms = face_cache.search_batch(
                        avg_vecs,
                        threshold=cfg["FACE_MATCH_THRESHOLD"],
                        margin=cfg["FACE_MATCH_MARGIN"],
                    )
                    self._metrics["redis_knn_ms"] = round(knn_ms, 2)

                    for item, (match_info, conf_pct) in zip(valid_items, matches):
                        tid = item["track_id"]
                        if not face_cache.record_vote(tid, match_info):
                            label = match_info["name"] if match_info else "Unknown"
                            color = (0, 200, 255) if match_info else (0, 0, 255)
                            annotations.append((item["bbox"], f"#{tid} {label}", color))
                            continue

                        uid = match_info["user_id"]
                        self._tracker.set_cached_student(tid, uid)
                        self._embed_pool.clear_track(tid)
                        face_cache.clear_track_votes(tid)
                        liveness_checker.clear_track(tid)

                        # Atomic Redis cooldown lock + Stage 7 async stream publish
                        if face_cache.acquire_cooldown(cfg["CAMERA_ID"], uid):
                            event_worker.publish(
                                match_info=match_info,
                                session_id=self._session_id,
                                period_id=cfg["DEFAULT_PERIOD_ID"],
                                camera_id=cfg["CAMERA_ID"],
                                confidence_pct=conf_pct,
                                cutoff_time=cfg["LATE_CUTOFF_TIME"],
                            )
                            with self._lock:
                                self._last_status = {
                                    "status": "marked",
                                    "name": match_info["name"],
                                    "roll_no": match_info["roll_no"],
                                    "match": conf_pct,
                                }
                            annotations.append((item["bbox"], f"{match_info['name']} ({conf_pct}%)", (0, 220, 0)))
                        else:
                            with self._lock:
                                self._last_status = {
                                    "status": "already_marked",
                                    "name": match_info["name"],
                                }
                            annotations.append((item["bbox"], f"{match_info['name']} (cooldown)", (255, 165, 0)))

            # Render preview JPEG for admin dashboard (scaled to 960px wide)
            self._render_preview(frame, annotations, cfg["ENTRY_ROI_NORM"])

            if (time.monotonic() - last_metric_log) >= cfg["METRICS_LOG_INTERVAL_SEC"]:
                last_metric_log = time.monotonic()
                logger.info(
                    "Pipeline latency | cap->track=%.1fms | embed_batch=%d (%.1fms) | redis_knn=%.2fms | dropped=%d",
                    self._metrics["capture_to_track_ms"],
                    face_embedder.last_batch_size,
                    self._metrics["inference_batch_ms"],
                    self._metrics["redis_knn_ms"],
                    self._producer.buffer.dropped_stale,
                )

    def _render_preview(self, frame, annotations, roi_norm):
        h, w = frame.shape[:2]
        preview = frame.copy()
        rx1, ry1, rx2, ry2 = int(roi_norm[0] * w), int(roi_norm[1] * h), int(roi_norm[2] * w), int(roi_norm[3] * h)
        cv2.rectangle(preview, (rx1, ry1), (rx2, ry2), (0, 200, 255), 2)
        for bbox, label, color in annotations:
            x1, y1, x2, y2 = [int(v) for v in bbox]
            cv2.rectangle(preview, (x1, y1), (x2, y2), color, 2)
            cv2.putText(preview, label, (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)

        if w > 960:
            scale = 960.0 / w
            preview = cv2.resize(preview, (960, int(h * scale)))
        ok, buf = cv2.imencode(".jpg", preview, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            with self._lock:
                self._latest_jpeg = buf.tobytes()


attendance_pipeline = AttendancePipeline()