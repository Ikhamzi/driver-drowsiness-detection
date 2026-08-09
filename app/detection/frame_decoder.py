import cv2
import numpy as np


def decode_frame(data: bytes) -> np.ndarray | None:
    array = np.frombuffer(data, dtype=np.uint8)
    if array.size == 0:
        return None
    return cv2.imdecode(array, cv2.IMREAD_COLOR)
