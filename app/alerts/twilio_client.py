import asyncio
import logging

from twilio.rest import Client

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _build_maps_link(latitude: float | None, longitude: float | None) -> str | None:
    if latitude is None or longitude is None:
        return None
    return f"https://maps.google.com/?q={latitude},{longitude}"


def _dispatch_sync(to_number: str, latitude: float | None, longitude: float | None) -> tuple[bool, bool]:
    settings = get_settings()
    if not (settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number):
        logger.warning("Twilio not configured; skipping alert dispatch")
        return False, False

    client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
    maps_link = _build_maps_link(latitude, longitude)
    body = "Possible drowsy driving detected." + (f" Location: {maps_link}" if maps_link else "")

    sms_sent = False
    call_sent = False

    try:
        client.messages.create(to=to_number, from_=settings.twilio_from_number, body=body)
        sms_sent = True
    except Exception:
        logger.exception("Failed to send drowsy alert SMS")

    try:
        twiml = (
            "<Response><Say>Warning. Possible drowsy driving detected. "
            "Please check on the driver immediately.</Say></Response>"
        )
        client.calls.create(to=to_number, from_=settings.twilio_from_number, twiml=twiml)
        call_sent = True
    except Exception:
        logger.exception("Failed to place drowsy alert voice call")

    return sms_sent, call_sent


async def dispatch_drowsy_alert(
    to_number: str, latitude: float | None, longitude: float | None
) -> tuple[bool, bool]:
    """Sends the SMS + places the voice call for a drowsy-alert episode.

    Runs Twilio's blocking SDK calls in a worker thread. Callers should launch this via
    asyncio.create_task() rather than awaiting it inline, so the detection loop is never
    blocked on SMS/voice delivery.
    """
    return await asyncio.to_thread(_dispatch_sync, to_number, latitude, longitude)
