"""
CLI enrollment tool for registering a student's face embeddings directly from
image files or a connected camera.

Examples:
    python enroll_cli.py --name "Asha Patil" --roll MCA001 --email asha@imcc.edu.in \
        --division MCA-A --password "StrongPassword1" --images s1.jpg s2.jpg s3.jpg s4.jpg s5.jpg

    python enroll_cli.py --name "Asha Patil" --roll MCA001 --email asha@imcc.edu.in \
        --division MCA-A --password "StrongPassword1" --camera 0 --samples 5 --average
"""

import argparse
import getpass
import os
import sys

import cv2
import numpy as np

from app import create_app
from app.extensions import db
from app.face_engine.cache import face_cache
from app.face_engine.detector import face_engine
from app.face_engine.embedder import face_embedder
from app.face_engine.liveness import liveness_checker
from app.models import FaceEncoding, User
from app.utils.security import is_valid_email

POSE_LABELS = ["Look straight", "Slight left", "Slight right", "Slight up", "Slight down"]


def _extract_from_frame(frame, check_liveness=True):
    """Validate sharpness, relaxed pose, face count, and liveness; return (status, vec_or_None)."""
    faces = face_engine.detect(frame, min_blur_var=face_engine._min_blur_var, filter_pose=False)
    if not faces:
        raw = face_engine.detect(frame, min_blur_var=0.0, filter_pose=False)
        return ("blurry" if raw else "no_face"), None
    if len(faces) > 1:
        return "multiple_faces", None

    face = faces[0]
    if not face_engine._is_valid_pose(face["kps"], relaxed=True):
        return "bad_pose", None

    if check_liveness and liveness_checker.is_ready:
        prob = liveness_checker.score_single(frame, face["bbox"])
        if prob < liveness_checker.threshold:
            return "spoof", None

    vec = face_embedder.embed_single(face["aligned"])
    return "ok", vec


def _collect_from_images(paths, check_liveness):
    vectors = []
    for path in paths:
        if not os.path.isfile(path):
            print(f"[SKIP] File not found: {path}")
            continue
        frame = cv2.imread(path)
        if frame is None:
            print(f"[SKIP] Could not decode image: {path}")
            continue
        status, vec = _extract_from_frame(frame, check_liveness=check_liveness)
        if status == "ok":
            vectors.append(vec)
            print(f"[OK] Accepted {path}")
        else:
            print(f"[SKIP] Rejected {path} ({status})")
    return vectors


def _collect_from_camera(source, num_samples, check_liveness):
    cam_src = int(source) if str(source).isdigit() else source
    cap = cv2.VideoCapture(cam_src)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open camera source: {source}")

    vectors = []
    try:
        print(f"Press SPACE to capture sample, or Q to quit ({num_samples} samples needed).")
        while len(vectors) < num_samples:
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            pose = POSE_LABELS[len(vectors)] if len(vectors) < len(POSE_LABELS) else f"Sample {len(vectors) + 1}"
            preview = frame.copy()
            cv2.putText(
                preview,
                f"Sample {len(vectors) + 1}/{num_samples}: {pose} (SPACE=capture, Q=quit)",
                (20, 36),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 220, 0),
                2,
            )
            cv2.imshow("FaceTrack CLI Enrollment", preview)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord(" "):
                status, vec = _extract_from_frame(frame, check_liveness=check_liveness)
                if status == "ok":
                    vectors.append(vec)
                    print(f"[OK] Captured sample {len(vectors)}/{num_samples} ({pose})")
                else:
                    print(f"[RETRY] Capture rejected: {status}")
    finally:
        cap.release()
        cv2.destroyAllWindows()
    return vectors


def main():
    parser = argparse.ArgumentParser(description="Enroll a student into FaceTrack via CLI.")
    parser.add_argument("--name", required=True, help="Full student name")
    parser.add_argument("--roll", required=True, help="Unique roll number")
    parser.add_argument("--email", required=True, help="Unique student email")
    parser.add_argument("--division", required=True, help="Division (e.g. MCA-A)")
    parser.add_argument("--password", help="Initial password (prompted securely if omitted)")
    parser.add_argument("--images", nargs="+", help="Image paths to enroll from")
    parser.add_argument("--camera", help="Camera index or stream URL for interactive capture")
    parser.add_argument("--samples", type=int, default=5, help="Required valid samples (default: 5)")
    parser.add_argument("--average", action="store_true", help="Store one averaged L2-normalized vector")
    parser.add_argument("--skip-liveness", action="store_true", help="Disable passive liveness check")
    args = parser.parse_args()

    if bool(args.images) == bool(args.camera):
        parser.error("Provide exactly one of --images or --camera.")

    email = args.email.strip().lower()
    roll_no = args.roll.strip().upper()
    name = args.name.strip()
    division = args.division.strip()
    password = args.password or getpass.getpass("Initial student password: ")

    if not name or len(name) > 120:
        sys.exit("Error: Name must be between 1 and 120 characters.")
    if not roll_no or len(roll_no) > 32:
        sys.exit("Error: Roll number must be between 1 and 32 characters.")
    if not is_valid_email(email):
        sys.exit("Error: Enter a valid email address.")
    if len(password) < 6 or len(password) > 128:
        sys.exit("Error: Password must be between 6 and 128 characters.")

    app = create_app()
    with app.app_context():
        if division not in app.config["DIVISIONS"]:
            sys.exit(f"Error: Division must be one of {app.config['DIVISIONS']}.")
        if not face_engine.is_ready or not face_embedder.is_ready:
            sys.exit("Error: AI models are not loaded. Check the models/ directory.")
        if User.query.filter(db.func.upper(User.roll_no) == roll_no).first():
            sys.exit(f"Error: Roll number {roll_no} is already registered.")
        if User.query.filter(db.func.lower(User.email) == email).first():
            sys.exit(f"Error: Email {email} is already registered.")

        check_live = app.config["REQUIRE_PASSIVE_LIVENESS"] and not args.skip_liveness
        if args.images:
            vectors = _collect_from_images(args.images, check_liveness=check_live)
        else:
            vectors = _collect_from_camera(args.camera, args.samples, check_liveness=check_live)

        if len(vectors) < args.samples:
            sys.exit(f"Error: Only {len(vectors)} valid sample(s) collected; {args.samples} required.")

        selected = vectors[: args.samples]
        if args.average:
            avg = np.mean(np.stack(selected, axis=0), axis=0).astype(np.float32)
            norm = float(np.linalg.norm(avg))
            if norm < 1e-6:
                sys.exit("Error: Averaged vector had zero norm.")
            to_store = [(avg / norm).tolist()]
            labels = ["Averaged"]
        else:
            to_store = [v.tolist() for v in selected]
            labels = [POSE_LABELS[i] if i < len(POSE_LABELS) else f"Sample {i + 1}" for i in range(len(selected))]

        student = User(
            name=name,
            roll_no=roll_no,
            email=email,
            division=division,
            is_active_student=True,
        )
        student.set_password(password)
        db.session.add(student)
        db.session.flush()
        for label, vec in zip(labels, to_store):
            enc = FaceEncoding(user_id=student.id, pose_name=label)
            enc.set_vector(vec)
            db.session.add(enc)
        db.session.commit()

        face_cache.sync_user_vectors(student, to_store)
        store_mode = "Redis" if face_cache.is_ready else "in-memory cache (Redis offline)"
        print(f"[DONE] Enrolled {name} ({roll_no}) with {len(to_store)} vector(s) -> synced to {store_mode}.")


if __name__ == "__main__":
    main()
