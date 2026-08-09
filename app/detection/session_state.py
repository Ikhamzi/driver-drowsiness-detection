import time
from dataclasses import dataclass, field
from enum import Enum

from app.core.config import Settings


class DriverState(str, Enum):
    NO_DRIVER = "no_driver"
    AWAKE = "awake"
    WARNING = "warning"
    DROWSY_ALERT = "drowsy"


@dataclass
class DetectionEvent:
    kind: str  # "trip_started" | "trip_ended" | "status" | "alert"
    data: dict = field(default_factory=dict)


class SessionState:
    """Per-connection drowsiness state machine.

    NO_DRIVER -> AWAKE <-> WARNING -> DROWSY_ALERT, with a face-lost timeout
    (from any state) that ends the trip and returns to NO_DRIVER.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.state = DriverState.NO_DRIVER
        self.trip_active = False
        self.face_lost_since: float | None = None
        self.eyes_closed_since: float | None = None
        self.yawn_since: float | None = None
        self.drowsy_alert_fired = False

    def process_frame(
        self,
        face_present: bool,
        ear: float | None,
        mar: float | None,
        now: float | None = None,
    ) -> list[DetectionEvent]:
        now = now if now is not None else time.monotonic()
        events: list[DetectionEvent] = []

        if not face_present:
            if self.face_lost_since is None:
                self.face_lost_since = now
            elif self.trip_active and (now - self.face_lost_since) >= self.settings.face_lost_trip_end_seconds:
                events.append(DetectionEvent("trip_ended", {"reason": "face_lost"}))
                self._reset_trip()
            return events

        if self.face_lost_since is not None:
            self.face_lost_since = None

        if not self.trip_active:
            self.trip_active = True
            self.state = DriverState.AWAKE
            events.append(DetectionEvent("trip_started"))
            events.append(DetectionEvent("status", {"driver_status": "awake"}))

        events.extend(self._evaluate_eyes(ear, now))
        events.extend(self._evaluate_yawn(mar, now))

        return events

    def _evaluate_eyes(self, ear: float | None, now: float) -> list[DetectionEvent]:
        events: list[DetectionEvent] = []
        eyes_closed = ear is not None and ear < self.settings.ear_closed_threshold

        if eyes_closed:
            if self.eyes_closed_since is None:
                self.eyes_closed_since = now
            elapsed = now - self.eyes_closed_since
            if elapsed >= self.settings.eyes_closed_alert_seconds and not self.drowsy_alert_fired:
                self.drowsy_alert_fired = True
                self.state = DriverState.DROWSY_ALERT
                events.append(DetectionEvent("alert", {"eyes_closed_seconds": elapsed}))
        else:
            self.eyes_closed_since = None
            self.drowsy_alert_fired = False
            if self.state == DriverState.DROWSY_ALERT:
                self.state = DriverState.AWAKE
                events.append(DetectionEvent("status", {"driver_status": "awake"}))

        return events

    def _evaluate_yawn(self, mar: float | None, now: float) -> list[DetectionEvent]:
        events: list[DetectionEvent] = []

        # Eyes-closed takes priority; don't let a yawn reading override an active alert.
        if self.state == DriverState.DROWSY_ALERT:
            return events

        yawning = mar is not None and mar > self.settings.mar_yawn_threshold

        if yawning:
            if self.yawn_since is None:
                self.yawn_since = now
            elapsed = now - self.yawn_since
            if elapsed >= self.settings.yawn_alert_seconds and self.state != DriverState.WARNING:
                self.state = DriverState.WARNING
                events.append(DetectionEvent("status", {"driver_status": "warning"}))
        else:
            if self.yawn_since is not None:
                self.yawn_since = None
                if self.state == DriverState.WARNING:
                    self.state = DriverState.AWAKE
                    events.append(DetectionEvent("status", {"driver_status": "awake"}))

        return events

    def _reset_trip(self) -> None:
        self.trip_active = False
        self.state = DriverState.NO_DRIVER
        self.face_lost_since = None
        self.eyes_closed_since = None
        self.yawn_since = None
        self.drowsy_alert_fired = False
