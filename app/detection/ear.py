import math

# MediaPipe Face Mesh landmark indices, ordered [outer_corner, top1, top2, inner_corner, bottom2, bottom1]
# matching the classic 6-point EAR formula (Soukupova & Cech).
LEFT_EYE = [362, 385, 387, 263, 373, 380]
RIGHT_EYE = [33, 160, 158, 133, 153, 144]


def _dist(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _eye_aspect_ratio(landmarks, indices: list[int]) -> float:
    p1, p2, p3, p4, p5, p6 = (landmarks[i] for i in indices)
    vertical = _dist(p2, p6) + _dist(p3, p5)
    horizontal = _dist(p1, p4)
    if horizontal == 0:
        return 0.0
    return vertical / (2.0 * horizontal)


def eye_aspect_ratio(landmarks) -> float:
    """Average EAR across both eyes for a MediaPipe FaceLandmarker landmark list."""
    left = _eye_aspect_ratio(landmarks, LEFT_EYE)
    right = _eye_aspect_ratio(landmarks, RIGHT_EYE)
    return (left + right) / 2.0
