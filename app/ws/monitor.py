import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.alerts.twilio_client import dispatch_drowsy_alert
from app.auth.dependencies import resolve_user_from_token
from app.core.config import get_settings
from app.core.database import PostgresSession
from app.core.security import COOKIE_NAME
from app.detection.ear import eye_aspect_ratio
from app.detection.frame_decoder import decode_frame
from app.detection.landmarker import detect_landmarks
from app.detection.mar import mouth_aspect_ratio
from app.detection.session_state import DetectionEvent, SessionState
from app.trips.service import create_alert_event, create_trip, finalize_trip, update_alert_dispatch

logger = logging.getLogger(__name__)
router = APIRouter()


def _event_to_message(event: DetectionEvent, trip_id: str | None) -> dict:
    if event.kind == "trip_started":
        return {"type": "trip_started", "trip_id": trip_id}
    if event.kind == "trip_ended":
        return {"type": "trip_ended", "trip_id": trip_id, "reason": event.data.get("reason")}
    if event.kind == "status":
        return {"type": "status", "driver_status": event.data["driver_status"], "face_present": True}
    if event.kind == "alert":
        return {"type": "alert", "eyes_closed_seconds": event.data.get("eyes_closed_seconds")}
    return {"type": event.kind, **event.data}


async def _handle_drowsy_alert(
    trip_id: str,
    eyes_closed_seconds: float | None,
    lat: float | None,
    lng: float | None,
    to_number: str | None,
    user_id: uuid.UUID,
) -> None:
    event_id = await create_alert_event(trip_id, "drowsy", datetime.now(timezone.utc), eyes_closed_seconds, lat, lng)
    if not to_number:
        logger.warning("user=%s has no emergency_contact_number; skipping Twilio alert", user_id)
        return
    sms_sent, call_sent = await dispatch_drowsy_alert(to_number, lat, lng)
    await update_alert_dispatch(event_id, sms_sent, call_sent)


async def _handle_yawn_warning(trip_id: str, lat: float | None, lng: float | None) -> None:
    await create_alert_event(trip_id, "yawn", datetime.now(timezone.utc), None, lat, lng)


@router.websocket("/ws/monitor")
async def monitor_socket(websocket: WebSocket) -> None:
    demo = websocket.query_params.get("demo") == "1"

    user = None
    if not demo:
        token = websocket.cookies.get(COOKIE_NAME)
        async with PostgresSession() as session:
            user = await resolve_user_from_token(token, session)

        if user is None:
            await websocket.close(code=4401)
            return

    await websocket.accept()

    state = SessionState(get_settings())
    trip_id: str | None = None
    trip_had_alert = False
    trip_started_at: datetime | None = None
    trip_start_lat: float | None = None
    trip_start_lng: float | None = None
    frame_count = 0
    latest_lat: float | None = None
    latest_lng: float | None = None

    log_label = f"user={user.id}" if user else "demo"

    try:
        while True:
            message = await websocket.receive()

            if message["type"] == "websocket.disconnect":
                break

            frame_bytes = message.get("bytes")
            if frame_bytes is not None:
                frame = decode_frame(frame_bytes)
                if frame is None:
                    continue
                frame_count += 1

                landmarks = detect_landmarks(frame)
                face_present = landmarks is not None
                ear = eye_aspect_ratio(landmarks) if landmarks else None
                mar = mouth_aspect_ratio(landmarks) if landmarks else None

                for event in state.process_frame(face_present, ear, mar):
                    if event.kind == "trip_started":
                        trip_id = str(uuid.uuid4())
                        trip_had_alert = False
                        trip_started_at = datetime.now(timezone.utc)
                        trip_start_lat = latest_lat
                        trip_start_lng = latest_lng
                        # Demo trips are never written anywhere -- they exist only in this
                        # connection's in-memory state and vanish the moment it closes.
                        if not demo:
                            await create_trip(trip_id, user.id, trip_started_at, trip_start_lat, trip_start_lng)

                    await websocket.send_json(_event_to_message(event, trip_id))

                    if event.kind == "trip_ended":
                        if not demo:
                            await finalize_trip(
                                trip_id,
                                user.id,
                                trip_started_at,
                                trip_start_lat,
                                trip_start_lng,
                                datetime.now(timezone.utc),
                                latest_lat,
                                latest_lng,
                                trip_had_alert,
                            )
                        trip_id = None
                    elif event.kind == "alert":
                        trip_had_alert = True
                        if not demo:
                            asyncio.create_task(
                                _handle_drowsy_alert(
                                    trip_id,
                                    event.data.get("eyes_closed_seconds"),
                                    latest_lat,
                                    latest_lng,
                                    user.emergency_contact_number,
                                    user.id,
                                )
                            )
                    elif event.kind == "status" and event.data.get("driver_status") == "warning":
                        if not demo:
                            asyncio.create_task(_handle_yawn_warning(trip_id, latest_lat, latest_lng))

                continue

            text = message.get("text")
            if text is not None:
                try:
                    payload = json.loads(text)
                except ValueError:
                    continue
                if payload.get("type") == "geo":
                    latest_lat = payload.get("lat")
                    latest_lng = payload.get("lng")

    except WebSocketDisconnect:
        pass
    finally:
        if trip_id is not None and state.trip_active and not demo:
            await finalize_trip(
                trip_id,
                user.id,
                trip_started_at,
                trip_start_lat,
                trip_start_lng,
                datetime.now(timezone.utc),
                latest_lat,
                latest_lng,
                trip_had_alert,
            )
        logger.info("%s websocket closed after %d frames", log_label, frame_count)
