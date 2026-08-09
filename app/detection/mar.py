import math

# MediaPipe Face Mesh landmark indices: inner-lip top/bottom center, mouth left/right corners.
MOUTH_TOP = 13
MOUTH_BOTTOM = 14
MOUTH_LEFT = 78
MOUTH_RIGHT = 308


def _dist(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def mouth_aspect_ratio(landmarks) -> float:
    """Mouth Aspect Ratio: vertical lip opening over mouth width. Rises sharply on a yawn."""
    vertical = _dist(landmarks[MOUTH_TOP], landmarks[MOUTH_BOTTOM])
    horizontal = _dist(landmarks[MOUTH_LEFT], landmarks[MOUTH_RIGHT])
    if horizontal == 0:
        return 0.0
    return vertical / horizontal
