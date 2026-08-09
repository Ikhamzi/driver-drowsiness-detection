from types import SimpleNamespace

from app.detection.ear import LEFT_EYE, RIGHT_EYE, eye_aspect_ratio
from app.detection.mar import MOUTH_BOTTOM, MOUTH_LEFT, MOUTH_RIGHT, MOUTH_TOP, mouth_aspect_ratio


def make_landmarks(overrides: dict[int, tuple[float, float]], count: int = 478):
    points = [SimpleNamespace(x=0.5, y=0.5) for _ in range(count)]
    for idx, (x, y) in overrides.items():
        points[idx] = SimpleNamespace(x=x, y=y)
    return points


def _eye_overrides(gap: float) -> dict[int, tuple[float, float]]:
    overrides = {}
    for eye in (LEFT_EYE, RIGHT_EYE):
        overrides[eye[0]] = (0.0, 0.0)
        overrides[eye[1]] = (0.3, -gap)
        overrides[eye[2]] = (0.7, -gap)
        overrides[eye[3]] = (1.0, 0.0)
        overrides[eye[4]] = (0.7, gap)
        overrides[eye[5]] = (0.3, gap)
    return overrides


def test_eye_aspect_ratio_high_when_open():
    landmarks = make_landmarks(_eye_overrides(gap=0.2))
    assert eye_aspect_ratio(landmarks) > 0.3


def test_eye_aspect_ratio_low_when_closed():
    landmarks = make_landmarks(_eye_overrides(gap=0.02))
    assert eye_aspect_ratio(landmarks) < 0.1


def test_eye_aspect_ratio_drops_as_eye_closes():
    open_ear = eye_aspect_ratio(make_landmarks(_eye_overrides(gap=0.2)))
    closing_ear = eye_aspect_ratio(make_landmarks(_eye_overrides(gap=0.05)))
    assert closing_ear < open_ear


def test_mouth_aspect_ratio_rises_on_yawn():
    closed = make_landmarks(
        {
            MOUTH_TOP: (0.5, 0.48),
            MOUTH_BOTTOM: (0.5, 0.52),
            MOUTH_LEFT: (0.3, 0.5),
            MOUTH_RIGHT: (0.7, 0.5),
        }
    )
    open_mouth = make_landmarks(
        {
            MOUTH_TOP: (0.5, 0.3),
            MOUTH_BOTTOM: (0.5, 0.7),
            MOUTH_LEFT: (0.3, 0.5),
            MOUTH_RIGHT: (0.7, 0.5),
        }
    )
    assert mouth_aspect_ratio(open_mouth) > mouth_aspect_ratio(closed)
    assert mouth_aspect_ratio(closed) < 0.2
