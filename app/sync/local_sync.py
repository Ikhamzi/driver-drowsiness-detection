import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.core.database import PostgresSession, SQLiteSession
from app.models.alert_event import AlertEvent
from app.models.trip import Trip

logger = logging.getLogger(__name__)


async def sync_unsynced_rows() -> None:
    await _sync_trips()
    await _sync_alert_events()


async def _sync_trips() -> None:
    async with SQLiteSession() as sqlite_session:
        result = await sqlite_session.execute(select(Trip).where(Trip.synced.is_(False)))
        unsynced = result.scalars().all()

    for trip in unsynced:
        try:
            async with PostgresSession() as pg_session:
                existing = await pg_session.get(Trip, trip.id)
                if existing is None:
                    pg_session.add(
                        Trip(
                            id=trip.id,
                            user_id=trip.user_id,
                            started_at=trip.started_at,
                            ended_at=trip.ended_at,
                            duration_seconds=trip.duration_seconds,
                            webcam_active_seconds=trip.webcam_active_seconds,
                            had_alert=trip.had_alert,
                            status=trip.status,
                            start_latitude=trip.start_latitude,
                            start_longitude=trip.start_longitude,
                            end_latitude=trip.end_latitude,
                            end_longitude=trip.end_longitude,
                            synced=True,
                        )
                    )
                else:
                    existing.ended_at = trip.ended_at
                    existing.duration_seconds = trip.duration_seconds
                    existing.webcam_active_seconds = trip.webcam_active_seconds
                    existing.had_alert = trip.had_alert
                    existing.status = trip.status
                    existing.end_latitude = trip.end_latitude
                    existing.end_longitude = trip.end_longitude
                    pg_session.add(existing)
                await pg_session.commit()
        except Exception:
            logger.exception("Failed to sync trip %s to Postgres; will retry next cycle", trip.id)
            continue

        async with SQLiteSession() as sqlite_session:
            local_trip = await sqlite_session.get(Trip, trip.id)
            if local_trip is not None:
                local_trip.synced = True
                sqlite_session.add(local_trip)
                await sqlite_session.commit()

        logger.info("Synced trip %s from SQLite fallback to Postgres", trip.id)


async def _sync_alert_events() -> None:
    async with SQLiteSession() as sqlite_session:
        result = await sqlite_session.execute(select(AlertEvent).where(AlertEvent.synced.is_(False)))
        unsynced = result.scalars().all()

    for event in unsynced:
        try:
            async with PostgresSession() as pg_session:
                parent_trip = await pg_session.get(Trip, event.trip_id)
                if parent_trip is None:
                    # parent trip hasn't synced yet (would violate the FK) -- retry next cycle
                    continue

                existing = await pg_session.get(AlertEvent, event.id)
                if existing is None:
                    pg_session.add(
                        AlertEvent(
                            id=event.id,
                            trip_id=event.trip_id,
                            kind=event.kind,
                            triggered_at=event.triggered_at,
                            eyes_closed_seconds=event.eyes_closed_seconds,
                            latitude=event.latitude,
                            longitude=event.longitude,
                            sms_sent=event.sms_sent,
                            call_sent=event.call_sent,
                            resolved_at=event.resolved_at,
                            synced=True,
                        )
                    )
                else:
                    existing.sms_sent = event.sms_sent
                    existing.call_sent = event.call_sent
                    existing.resolved_at = event.resolved_at
                    pg_session.add(existing)
                await pg_session.commit()
        except Exception:
            logger.exception("Failed to sync alert_event %s to Postgres; will retry next cycle", event.id)
            continue

        async with SQLiteSession() as sqlite_session:
            local_event = await sqlite_session.get(AlertEvent, event.id)
            if local_event is not None:
                local_event.synced = True
                sqlite_session.add(local_event)
                await sqlite_session.commit()

        logger.info("Synced alert_event %s from SQLite fallback to Postgres", event.id)


def start_sync_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    scheduler.add_job(sync_unsynced_rows, "interval", seconds=60, id="local_sync", max_instances=1)
    scheduler.start()
    return scheduler
