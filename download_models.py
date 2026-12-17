"""
Step 0: Helper script to download the 3 AI model files we need.
Run this once before starting the server:
    python download_models.py
"""

import os
import urllib.request

# Folder where all AI model files will be saved
MODELS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")

# Exact download links for the 3 lightweight, fast AI models
MODELS = {
    # 1. YuNet: finds faces in the camera image very fast
    "face_detection_yunet_2023mar.onnx": (
        "https://github.com/opencv/opencv_zoo/raw/main/models/"
        "face_detection_yunet/face_detection_yunet_2023mar.onnx"
    ),
    # 2. SFace: turns a face into 128 numbers (face encoding)
    "face_recognition_sface_2021dec.onnx": (
        "https://github.com/opencv/opencv_zoo/raw/main/models/"
        "face_recognition_sface/face_recognition_sface_2021dec.onnx"
    ),
    # 3. MediaPipe FaceLandmarker: finds eye points so we can check blinks
    "face_landmarker.task": (
        "https://storage.googleapis.com/mediapipe-models/"
        "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
    ),
}


def download_all():
    # Make the "models" folder if it does not exist yet
    os.makedirs(MODELS_DIR, exist_ok=True)

    for filename, url in MODELS.items():
        save_path = os.path.join(MODELS_DIR, filename)

        # Skip downloading if the file is already there
        if os.path.exists(save_path) and os.path.getsize(save_path) > 0:
            print(f"[OK] Already exists: {filename}")
            continue

        print(f"[Downloading] {filename} ...")
        urllib.request.urlretrieve(url, save_path)
        size_mb = os.path.getsize(save_path) / (1024 * 1024)
        print(f"[Saved] {filename} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    download_all()
    print("\nAll model files are ready inside the 'models' folder!")
