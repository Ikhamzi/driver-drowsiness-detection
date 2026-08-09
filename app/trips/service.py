import logging
import uuid
from datetime import datetime

from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.database import PostgresSession, SQLiteSession
from app.models.alert_event import AlertEvent
from app.models.trip import Trip

logger = logging.getLogger(__name__)

# Connectivity failure modes we treat as "Postgres is unreachable, fall back to SQLite" —
# deliberately narrow so real bugs (IntegrityError, etc.) still surface instead of being swallowed.
_CONNECTIVITY_ERRORS = (OperationalError, ConnectionError, TimeoutError, OSError)


async def create_trip(
    trip_id: str,
    user_id: uuid.UUID,
    started_at: datetime,
    start_lat: float | None,
    start_lng: float | None,
) -> None:
    kwargs = dict(
        id=uuid.UUID(trip_id),
        user_id=user_id,
        started_at=started_at,
        status="active",
        start_latitude=start_lat,
        start_longitude=start_lng,
    )
    try:
        async with PostgresSession() as session:
            session.add(Trip(**kwargs, synced=True))
            await session.commit()
            return
    except _CONNECTIVITY_ERRORS:
        logger.warning("Postgres unavailable; writing trip %s to local SQLite fallback", trip_id)

    async with SQLiteSession() as session:
        session.add(Trip(**kwargs, synced=False))
        await session.commit()


async def _finalize_in(
    sessionmaker: async_sessionmaker,
    trip_id: str,
    ended_at: datetime,
    end_lat: float | None,
    end_lng: float | None,
    had_alert: bool,
) -> bool:
    try:
        async with sessionmaker() as session:
            trip = await session.get(Trip, uuid.UUID(trip_id))
            if trip is None:
                return False
            duration = max(0, int((ended_at - trip.started_at).total_seconds()))
            trip.ended_at = ended_at
            trip.duration_seconds = duration
            trip.webcam_active_seconds = duration
            trip.had_alert = trip.had_alert or had_alert
            trip.end_latitude = end_lat
            trip.end_longitude = end_lng
            trip.status = "completed"
            session.add(trip)
            await session.commit()
            return True
    except _CONNECTIVITY_ERRORS:
        return False


async def finalize_trip(
    trip_id: str,
    user_id: uuid.UUID,
    started_at: datetime,
    start_lat: float | None,
    start_lng: float | None,
    ended_at: datetime,
    end_lat: float | None,
    end_lng: float | None,
    had_alert: bool,
) -> None:
    if await _finalize_in(PostgresSession, trip_id, ended_at, end_lat, end_lng, had_alert):
        return
    if await _finalize_in(SQLiteSession, trip_id, ended_at, end_lat, end_lng, had_alert):
        return

    # Neither DB has an existing row to update -- this happens when the trip was created
    # in Postgres (which has since gone down) so there's nothing in SQLite to find. Rather
    # than lose the trip, reconstruct it whole directly in SQLite; the sync job will merge
    # it into the existing Postgres row by id once Postgres is back (same UUID either way).
    logger.warning("Trip %s not found in either DB for finalize; reconstructing in SQLite fallback", trip_id)
    duration = max(0, int((ended_at - started_at).total_seconds()))
    async with SQLiteSession() as session:
        session.add(
            Trip(
                id=uuid.UUID(trip_id),
                user_id=user_id,
                started_at=started_at,
                ended_at=ended_at,
                duration_seconds=duration,
                webcam_active_seconds=duration,
                had_alert=had_alert,
                status="completed",
                start_latitude=start_lat,
                start_longitude=start_lng,
                end_latitude=end_lat,
                end_longitude=end_lng,
                synced=False,
            )
        )
        await session.commit()


async def create_alert_event(
    trip_id: str,
    kind: str,
    triggered_at: datetime,
    eyes_closed_seconds: float | None,
    lat: float | None,
    lng: float | None,
) -> uuid.UUID:
    event_id = uuid.uuid4()
    kwargs = dict(
        id=event_id,
        trip_id=uuid.UUID(trip_id),
        kind=kind,
        triggered_at=triggered_at,
        eyes_closed_seconds=eyes_closed_seconds,
        latitude=lat,
        longitude=lng,
    )
    try:
        async with PostgresSession() as session:
            session.add(AlertEvent(**kwargs, synced=True))
            await session.commit()
            return event_id
    except _CONNECTIVITY_ERRORS:
        logger.warning("Postgres unavailable; writing alert_event %s to local SQLite fallback", event_id)

    async with SQLiteSession() as session:
        session.add(AlertEvent(**kwargs, synced=False))
        await session.commit()
    return event_id


async def _update_dispatch_in(sessionmaker: async_sessionmaker, event_id: uuid.UUID, sms_sent: bool, call_sent: bool) -> bool:
    try:
        async with sessionmaker() as session:
            event = await session.get(AlertEvent, event_id)
            if event is None:
                return False
            event.sms_sent = sms_sent
            event.call_sent = call_sent
            session.add(event)
            await session.commit()
            return True
    except _CONNECTIVITY_ERRORS:
        return False


async def update_alert_dispatch(event_id: uuid.UUID, sms_sent: bool, call_sent: bool) -> None:
    if await _update_dispatch_in(PostgresSession, event_id, sms_sent, call_sent):
        return
    if await _update_dispatch_in(SQLiteSession, event_id, sms_sent, call_sent):
        return
    logger.error("Could not update alert dispatch flags for %s in Postgres or SQLite", event_id)
