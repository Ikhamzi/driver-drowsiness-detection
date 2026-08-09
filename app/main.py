import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.middleware.sessions import SessionMiddleware

from app.auth.dependencies import RedirectToLogin
from app.auth.router import router as auth_router
from app.core.config import get_settings
from app.core.database import sqlite_engine
from app.core.rate_limit import limiter
from app.models import Base
from app.pages.router import router as pages_router
from app.sync.local_sync import start_sync_scheduler
from app.trips.router import router as trips_router
from app.ws.monitor import router as ws_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with sqlite_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    scheduler = start_sync_scheduler()
    yield
    scheduler.shutdown()


app = FastAPI(title="Driver Drowsiness Detection", lifespan=lifespan)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Backs Authlib's OAuth state/nonce during the Google login handshake only.
# https_only follows ENVIRONMENT so plain http://localhost still works in dev,
# while a real deployment (ENVIRONMENT=production, served over HTTPS) locks it down.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.jwt_secret,
    same_site="lax",
    https_only=settings.environment == "production",
)

app.mount("/static", StaticFiles(directory="static"), name="static")

app.include_router(auth_router)
app.include_router(pages_router)
app.include_router(trips_router)
app.include_router(ws_router)


@app.exception_handler(RedirectToLogin)
async def redirect_to_login_handler(request: Request, exc: RedirectToLogin):
    return RedirectResponse(url="/login", status_code=303)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
