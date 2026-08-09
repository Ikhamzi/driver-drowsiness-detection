import threading
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import vision
from mediapipe.tasks.python.core.base_options import BaseOptions

from app.core.config import get_settings

_settings = get_settings()
_lock = threading.Lock()
_detector: vision.FaceLandmarker | None = None


def get_face_landmarker() -> vision.FaceLandmarker:
    global _detector
    if _detector is None:
        with _lock:
            if _detector is None:
                model_path = Path(_settings.face_landmarker_model_path)
                if not model_path.exists():
                    raise FileNotFoundError(
                        f"Face landmarker model not found at {model_path}. "
                        "Run `python scripts/download_models.py` first."
                    )
                options = vision.FaceLandmarkerOptions(
                    base_options=BaseOptions(model_asset_path=str(model_path)),
                    running_mode=vision.RunningMode.IMAGE,
                    num_faces=1,
                )
                _detector = vision.FaceLandmarker.create_from_options(options)
    return _detector


def detect_landmarks(frame_bgr: np.ndarray):
    """Returns the first detected face's normalized landmark list, or None if no face is present."""
    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    result = get_face_landmarker().detect(mp_image)
    if not result.face_landmarks:
        return None
    return result.face_landmarks[0]
