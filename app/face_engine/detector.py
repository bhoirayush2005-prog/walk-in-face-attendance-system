"""
Stage 2: SCRFD ONNX face detection, blur/pose filtering, rescaling, and
canonical 112x112 similarity/affine landmark alignment.
"""

import base64
import math
import os
import threading

import cv2
import numpy as np
import onnxruntime as ort

# Standard ArcFace 5-point destination template for 112x112 crops
ARCFACE_DST = np.array(
    [
        [38.2946, 51.6963],  # left eye
        [73.5318, 51.5014],  # right eye
        [56.0252, 71.7366],  # nose tip
        [41.5493, 92.3655],  # left mouth corner
        [70.7299, 92.2041],  # right mouth corner
    ],
    dtype=np.float32,
)


def _get_providers(use_cuda=True):
    available = ort.get_available_providers()
    if use_cuda and "CUDAExecutionProvider" in available:
        return ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


class SCRFDDetector:
    """ONNX SCRFD detector (with 5-point landmarks) + alignment pipeline."""

    def __init__(self):
        self._lock = threading.Lock()
        self._session = None
        self._input_name = None
        self._input_size = (640, 640)  # (W, H)
        self._score_thresh = 0.60
        self._nms_thresh = 0.40
        self._min_face_pixels = 60
        self._min_blur_var = 35.0
        self._live_min_blur_var = 20.0
        self._max_roll_deg = 30.0
        self._max_yaw_ratio = 0.40
        self._min_pitch_ratio = 0.18
        self._max_pitch_ratio = 0.82
        self._anchor_cache = {}
        self._strides = (8, 16, 32)
        self._num_anchors = 2

    def init_model(
        self,
        model_path,
        input_size=(640, 640),
        score_threshold=0.60,
        nms_threshold=0.40,
        min_face_pixels=60,
        min_blur_variance=35.0,
        live_min_blur_variance=20.0,
        max_roll_deg=30.0,
        max_yaw_ratio=0.40,
        min_pitch_ratio=0.18,
        max_pitch_ratio=0.82,
        use_cuda=True,
    ):
        if not os.path.exists(model_path):
            raise FileNotFoundError(
                f"Missing SCRFD model: {model_path}. Download scrfd_2.5g_bnkps.onnx into models/."
            )
        self._input_size = tuple(input_size)
        self._score_thresh = score_threshold
        self._nms_thresh = nms_threshold
        self._min_face_pixels = min_face_pixels
        self._min_blur_var = min_blur_variance
        self._live_min_blur_var = live_min_blur_variance
        self._max_roll_deg = max_roll_deg
        self._max_yaw_ratio = max_yaw_ratio
        self._min_pitch_ratio = min_pitch_ratio
        self._max_pitch_ratio = max_pitch_ratio

        sess_opts = ort.SessionOptions()
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sess_opts.intra_op_num_threads = 2
        sess_opts.inter_op_num_threads = 1
        self._session = ort.InferenceSession(
            model_path, sess_options=sess_opts, providers=_get_providers(use_cuda)
        )
        self._input_name = self._session.get_inputs()[0].name

    @property
    def is_ready(self):
        return self._session is not None

    @staticmethod
    def decode_base64_image(data_url, max_bytes=2 * 1024 * 1024, max_dim=4096):
        if not data_url or not isinstance(data_url, str):
            return None
        if "," in data_url:
            header, encoded = data_url.split(",", 1)
            allowed_headers = (
                "data:image/jpeg;base64",
                "data:image/jpg;base64",
                "data:image/png;base64",
                "data:image/webp;base64",
            )
            if header.strip().lower() not in allowed_headers:
                return None
        else:
            encoded = data_url

        # Quick upper-bound check before allocating decoded buffer
        if len(encoded) > int(max_bytes * 1.4) + 16:
            return None
        try:
            raw = base64.b64decode(encoded, validate=True)
            if not raw or len(raw) > max_bytes:
                return None
            arr = np.frombuffer(raw, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is None:
                return None
            h, w = img.shape[:2]
            if h < 16 or w < 16 or h > max_dim or w > max_dim:
                return None
            return img
        except Exception:
            return None

    def _get_anchors(self, fh, fw, stride):
        key = (fh, fw, stride)
        if key not in self._anchor_cache:
            centers = np.stack(
                np.mgrid[:fh, :fw][::-1], axis=-1
            ).astype(np.float32)
            centers = (centers * stride).reshape((-1, 2))
            if self._num_anchors > 1:
                centers = np.stack([centers] * self._num_anchors, axis=1).reshape((-1, 2))
            self._anchor_cache[key] = centers
        return self._anchor_cache[key]

    @staticmethod
    def _distance2bbox(points, distance):
        x1 = points[:, 0] - distance[:, 0]
        y1 = points[:, 1] - distance[:, 1]
        x2 = points[:, 0] + distance[:, 2]
        y2 = points[:, 1] + distance[:, 3]
        return np.stack([x1, y1, x2, y2], axis=-1)

    @staticmethod
    def _distance2kps(points, distance):
        preds = []
        for i in range(0, distance.shape[1], 2):
            preds.append(points[:, 0] + distance[:, i])
            preds.append(points[:, 1] + distance[:, i + 1])
        return np.stack(preds, axis=-1).reshape((-1, 5, 2))

    @staticmethod
    def _nms(boxes, scores, iou_thresh):
        x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
        areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
        order = scores.argsort()[::-1]
        keep = []
        while order.size > 0:
            i = order[0]
            keep.append(i)
            xx1 = np.maximum(x1[i], x1[order[1:]])
            yy1 = np.maximum(y1[i], y1[order[1:]])
            xx2 = np.minimum(x2[i], x2[order[1:]])
            yy2 = np.minimum(y2[i], y2[order[1:]])
            inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
            union = areas[i] + areas[order[1:]] - inter + 1e-6
            inds = np.where((inter / union) <= iou_thresh)[0]
            order = order[inds + 1]
        return keep

    def _split_outputs(self, outputs):
        """Group SCRFD heads dynamically by last dim (1=score, 4=bbox, 10=kps)."""
        scores_l, bboxes_l, kps_l = [], [], []
        for out in outputs:
            arr = out[0] if out.ndim == 3 else out
            last_dim = arr.shape[-1]
            if last_dim == 1:
                scores_l.append(arr)
            elif last_dim == 4:
                bboxes_l.append(arr)
            elif last_dim == 10:
                kps_l.append(arr)
        scores_l.sort(key=lambda a: a.shape[0], reverse=True)
        bboxes_l.sort(key=lambda a: a.shape[0], reverse=True)
        kps_l.sort(key=lambda a: a.shape[0], reverse=True)
        return scores_l, bboxes_l, kps_l

    def compute_blur_variance(self, bgr_img, bbox):
        h, w = bgr_img.shape[:2]
        x1, y1, x2, y2 = [int(v) for v in bbox]
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w, x2), min(h, y2)
        crop = bgr_img[y1:y2, x1:x2]
        if crop.size == 0:
            return 0.0
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())

    def _is_valid_pose(self, kps, relaxed=False):
        max_roll = max(self._max_roll_deg, 38.0) if relaxed else self._max_roll_deg
        max_yaw = max(self._max_yaw_ratio, 0.55) if relaxed else self._max_yaw_ratio
        min_pitch = min(self._min_pitch_ratio, 0.10) if relaxed else self._min_pitch_ratio
        max_pitch = max(self._max_pitch_ratio, 0.90) if relaxed else self._max_pitch_ratio

        le, re, nose, lm, rm = kps
        dx, dy = float(re[0] - le[0]), float(re[1] - le[1])
        roll_deg = abs(math.degrees(math.atan2(dy, dx + 1e-6)))
        if roll_deg > max_roll:
            return False

        eye_dist = math.hypot(dx, dy) + 1e-6
        eye_mid_x = (le[0] + re[0]) * 0.5
        yaw_ratio = abs(nose[0] - eye_mid_x) / eye_dist
        if yaw_ratio > max_yaw:
            return False

        eye_mid_y = (le[1] + re[1]) * 0.5
        mouth_mid_y = (lm[1] + rm[1]) * 0.5
        face_h = mouth_mid_y - eye_mid_y
        if face_h <= 1e-3:
            return False
        pitch_ratio = (nose[1] - eye_mid_y) / face_h
        return min_pitch <= pitch_ratio <= max_pitch

    @staticmethod
    def align_face_112(bgr_img, landmarks):
        """Apply similarity/affine warp to produce canonical 112x112 face crop."""
        src = np.asarray(landmarks, dtype=np.float32)
        matrix, _ = cv2.estimateAffinePartial2D(src, ARCFACE_DST, method=cv2.LMEDS)
        if matrix is None:
            return None
        return cv2.warpAffine(
            bgr_img,
            matrix,
            (112, 112),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0,
        )

    def detect(self, bgr_img, min_blur_var=None, filter_pose=True):
        """
        Detect faces on downscaled frame, rescale back via rx/ry to native resolution,
        filter by size/blur/pose, and return aligned 112x112 crops.

        Returns list of dicts:
          {"bbox": [x1,y1,x2,y2], "score": float, "kps": (5,2), "aligned": 112x112, "sharpness": float}
        """
        if not self.is_ready:
            raise RuntimeError("SCRFDDetector model is not loaded yet.")

        orig_h, orig_w = bgr_img.shape[:2]
        det_w, det_h = self._input_size
        rx = orig_w / float(det_w)
        ry = orig_h / float(det_h)

        resized = cv2.resize(bgr_img, (det_w, det_h))
        blob = cv2.dnn.blobFromImage(
            resized, scalefactor=1.0 / 128.0, size=(det_w, det_h),
            mean=(127.5, 127.5, 127.5), swapRB=True,
        )

        with self._lock:
            outputs = self._session.run(None, {self._input_name: blob})

        scores_l, bboxes_l, kps_l = self._split_outputs(outputs)
        all_boxes, all_scores, all_kps = [], [], []

        for idx, stride in enumerate(self._strides):
            scores = scores_l[idx].reshape(-1)
            bbox_preds = bboxes_l[idx].reshape(-1, 4) * stride
            kps_preds = kps_l[idx].reshape(-1, 10) * stride
            fh, fw = det_h // stride, det_w // stride
            anchors = self._get_anchors(fh, fw, stride)

            pos = np.where(scores >= self._score_thresh)[0]
            if pos.size == 0:
                continue

            boxes = self._distance2bbox(anchors[pos], bbox_preds[pos])
            kps = self._distance2kps(anchors[pos], kps_preds[pos])
            all_boxes.append(boxes)
            all_scores.append(scores[pos])
            all_kps.append(kps)

        if not all_boxes:
            return []

        boxes = np.vstack(all_boxes)
        scores = np.concatenate(all_scores)
        kps = np.vstack(all_kps)

        keep = self._nms(boxes, scores, self._nms_thresh)
        blur_limit = self._live_min_blur_var if min_blur_var is None else min_blur_var

        results = []
        for i in keep:
            b = boxes[i].copy()
            b[[0, 2]] *= rx
            b[[1, 3]] *= ry
            b[0] = np.clip(b[0], 0, orig_w - 1)
            b[1] = np.clip(b[1], 0, orig_h - 1)
            b[2] = np.clip(b[2], 0, orig_w - 1)
            b[3] = np.clip(b[3], 0, orig_h - 1)

            if (b[2] - b[0]) < self._min_face_pixels or (b[3] - b[1]) < self._min_face_pixels:
                continue

            pts = kps[i].copy()
            pts[:, 0] *= rx
            pts[:, 1] *= ry

            if filter_pose and not self._is_valid_pose(pts):
                continue

            sharpness = self.compute_blur_variance(bgr_img, b)
            if sharpness < blur_limit:
                continue

            aligned = self.align_face_112(bgr_img, pts)
            if aligned is None:
                continue

            results.append(
                {
                    "bbox": [float(b[0]), float(b[1]), float(b[2]), float(b[3])],
                    "score": float(scores[i]),
                    "kps": pts,
                    "aligned": aligned,
                    "sharpness": sharpness,
                }
            )
        return results

    def extract_for_registration(
        self,
        data_url,
        embedder,
        liveness_checker=None,
        max_image_bytes=2 * 1024 * 1024,
        max_image_dim=4096,
    ):
        """
        Compatibility helper for /admin/capture-face (5-pose capture UI).
        Validates face count, relaxed pose angle, sharpness, and passive liveness.
        Returns: (status, encoding_512d_or_None)
        """
        bgr_img = self.decode_base64_image(
            data_url, max_bytes=max_image_bytes, max_dim=max_image_dim
        )
        if bgr_img is None:
            return "error", None

        faces = self.detect(bgr_img, min_blur_var=self._min_blur_var, filter_pose=False)
        if len(faces) == 0:
            raw_faces = self.detect(bgr_img, min_blur_var=0.0, filter_pose=False)
            if len(raw_faces) > 0:
                return "blurry", None
            return "no_face", None
        if len(faces) > 1:
            return "multiple_faces", None

        face = faces[0]
        if not self._is_valid_pose(face["kps"], relaxed=True):
            return "bad_pose", None

        if liveness_checker is not None and liveness_checker.is_ready:
            prob = liveness_checker.score_single(bgr_img, face["bbox"])
            if prob < liveness_checker.threshold:
                return "spoof", None

        encoding = embedder.embed_single(face["aligned"])
        return "ok", encoding.tolist()


face_engine = SCRFDDetector()