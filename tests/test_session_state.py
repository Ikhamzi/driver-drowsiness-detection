from app.core.config import Settings
from app.detection.session_state import DriverState, SessionState


def make_settings(**overrides):
    defaults = dict(
        ear_closed_threshold=0.2,
        eyes_closed_alert_seconds=3.0,
        mar_yawn_threshold=0.6,
        yawn_alert_seconds=1.5,
        face_lost_trip_end_seconds=15.0,
    )
    defaults.update(overrides)
    return Settings(**defaults)


def test_no_face_no_trip_produces_no_events():
    state = SessionState(make_settings())
    events = state.process_frame(face_present=False, ear=None, mar=None, now=0.0)
    assert events == []
    assert state.trip_active is False


def test_face_present_starts_trip_and_reports_awake():
    state = SessionState(make_settings())
    events = state.process_frame(face_present=True, ear=0.3, mar=0.1, now=0.0)
    assert [e.kind for e in events] == ["trip_started", "status"]
    assert events[1].data["driver_status"] == "awake"
    assert state.trip_active is True
    assert state.state == DriverState.AWAKE


def test_sustained_eye_closure_fires_alert_once():
    state = SessionState(make_settings(eyes_closed_alert_seconds=3.0))
    state.process_frame(face_present=True, ear=0.3, mar=0.1, now=0.0)

    # eyes first close at t=1.0; the 3s timer starts from here, not from trip start
    assert state.process_frame(face_present=True, ear=0.1, mar=0.1, now=1.0) == []
    assert state.process_frame(face_present=True, ear=0.1, mar=0.1, now=3.9) == []  # elapsed 2.9s

    events = state.process_frame(face_present=True, ear=0.1, mar=0.1, now=4.1)  # elapsed 3.1s
    assert [e.kind for e in events] == ["alert"]
    assert state.state == DriverState.DROWSY_ALERT

    # still closed -> debounced, no repeat alert for the same episode
    assert state.process_frame(face_present=True, ear=0.1, mar=0.1, now=5.0) == []


def test_alert_clears_on_reopen_and_refires_on_new_episode():
    state = SessionState(make_settings(eyes_closed_alert_seconds=3.0))
    state.process_frame(face_present=True, ear=0.3, mar=0.1, now=0.0)
    state.process_frame(face_present=True, ear=0.1, mar=0.1, now=1.0)
    assert [e.kind for e in state.process_frame(face_present=True, ear=0.1, mar=0.1, now=4.1)] == ["alert"]

    events = state.process_frame(face_present=True, ear=0.3, mar=0.1, now=4.5)
    assert [e.kind for e in events] == ["status"]
    assert events[0].data["driver_status"] == "awake"
    assert state.drowsy_alert_fired is False

    # a fresh closure episode starting at t=5.0 must independently cross the 3s threshold
    state.process_frame(face_present=True, ear=0.1, mar=0.1, now=5.0)
    events = state.process_frame(face_present=True, ear=0.1, mar=0.1, now=8.1)
    assert [e.kind for e in events] == ["alert"]


def test_sustained_yawn_triggers_warning_not_alert():
    state = SessionState(make_settings(yawn_alert_seconds=1.5))
    state.process_frame(face_present=True, ear=0.3, mar=0.1, now=0.0)

    # yawn first detected at t=1.0; the 1.5s timer starts from here
    assert state.process_frame(face_present=True, ear=0.3, mar=0.8, now=1.0) == []

    events = state.process_frame(face_present=True, ear=0.3, mar=0.8, now=2.6)  # elapsed 1.6s
    assert [e.kind for e in events] == ["status"]
    assert events[0].data["driver_status"] == "warning"
    assert state.state == DriverState.WARNING


def test_yawn_does_not_override_active_drowsy_alert():
    state = SessionState(make_settings(eyes_closed_alert_seconds=3.0, yawn_alert_seconds=1.5))
    state.process_frame(face_present=True, ear=0.3, mar=0.1, now=0.0)
    state.process_frame(face_present=True, ear=0.1, mar=0.8, now=1.0)
    # both timers cross their thresholds in this same tick; eyes are evaluated first
    # and the alert wins, short-circuiting the yawn check for this frame
    assert [e.kind for e in state.process_frame(face_present=True, ear=0.1, mar=0.8, now=4.1)] == ["alert"]

    events = state.process_frame(face_present=True, ear=0.1, mar=0.8, now=5.0)
    assert events == []
    assert state.state == DriverState.DROWSY_ALERT


def test_face_lost_for_threshold_ends_trip():
    state = SessionState(make_settings(face_lost_trip_end_seconds=15.0))
    state.process_frame(face_present=True, ear=0.3, mar=0.1, now=0.0)

    assert state.process_frame(face_present=False, ear=None, mar=None, now=1.0) == []
    assert state.process_frame(face_present=False, ear=None, mar=None, now=14.0) == []

    events = state.process_frame(face_present=False, ear=None, mar=None, now=16.0)
    assert [e.kind for e in events] == ["trip_ended"]
    assert events[0].data["reason"] == "face_lost"
    assert state.trip_active is False
    assert state.state == DriverState.NO_DRIVER


def test_face_reappearing_before_timeout_does_not_end_trip():
    state = SessionState(make_settings(face_lost_trip_end_seconds=15.0))
    state.process_frame(face_present=True, ear=0.3, mar=0.1, now=0.0)
    state.process_frame(face_present=False, ear=None, mar=None, now=5.0)

    events = state.process_frame(face_present=True, ear=0.3, mar=0.1, now=6.0)
    assert events == []
    assert state.trip_active is True


def test_face_reappearing_after_trip_ended_starts_new_trip():
    state = SessionState(make_settings(face_lost_trip_end_seconds=15.0))
    state.process_frame(face_present=True, ear=0.3, mar=0.1, now=0.0)
    state.process_frame(face_present=False, ear=None, mar=None, now=1.0)
    assert [e.kind for e in state.process_frame(face_present=False, ear=None, mar=None, now=20.0)] == ["trip_ended"]

    events = state.process_frame(face_present=True, ear=0.3, mar=0.1, now=21.0)
    assert [e.kind for e in events] == ["trip_started", "status"]
