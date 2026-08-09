from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.core.database import get_postgres_session
from app.models.trip import Trip
from app.models.user import User

router = APIRouter(prefix="/trips", tags=["trips"])


def _serialize_trip(trip: Trip) -> dict:
    return {
        "id": str(trip.id),
        "started_at": trip.started_at.isoformat() if trip.started_at else None,
        "ended_at": trip.ended_at.isoformat() if trip.ended_at else None,
        "duration_seconds": trip.duration_seconds,
        "webcam_active_seconds": trip.webcam_active_seconds,
        "had_alert": trip.had_alert,
        "status": trip.status,
        "start_latitude": trip.start_latitude,
        "start_longitude": trip.start_longitude,
        "end_latitude": trip.end_latitude,
        "end_longitude": trip.end_longitude,
    }


@router.get("")
async def list_trips(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_postgres_session),
):
    result = await session.execute(
        select(Trip).where(Trip.user_id == current_user.id).order_by(Trip.started_at.desc())
    )
    return [_serialize_trip(trip) for trip in result.scalars().all()]
