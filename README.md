# Driver Drowsiness Detection

Hands-free driver drowsiness detection: FastAPI + PostgreSQL (with an offline SQLite fallback), server-side OpenCV/MediaPipe eye/yawn detection, Google OAuth login, and Twilio SMS+voice alerts.

Full architecture and design decisions live in [`docs/architecture.md`](docs/architecture.md). This file is just the practical "how do I run it" guide.

## How it works

Open `/monitor` and the camera starts watching for a face immediately — there's no "start trip" button. A trip auto-starts the moment a face is detected and auto-ends after 15 seconds with no face. A yawn sets a "warning" status on screen; 3 seconds of continuous eye closure fires a full drowsy alert (flashing overlay, siren, and an SMS + phone call to your emergency contact).

## Prerequisites

- Python 3.11 (MediaPipe does not yet support 3.12+/3.13+/3.14 — check with `py -0p` on Windows if you have multiple versions installed)
- Docker Desktop (for PostgreSQL)
- A Google Cloud project with an OAuth 2.0 Web application client (Google Auth Platform → Clients). Authorized redirect URI: `http://localhost:8000/auth/callback`
- (Optional, for live SMS/voice alerts) A Twilio account with a phone number

## Setup

```bash
# 1. Create and activate a Python 3.11 virtualenv
py -3.11 -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy the env template and fill in your values
cp .env.example .env
# at minimum: GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, JWT_SECRET
# (Twilio vars can stay empty — alerts just no-op with a warning until set)

# 4. Start Postgres (runs on host port 5434, not 5432 -- see docs/architecture.md)
docker compose up -d db

# 5. Run migrations
alembic upgrade head

# 6. Download the MediaPipe face landmark model (~3.7MB, one-time)
python scripts/download_models.py

# 7. Run the app
uvicorn app.main:app --reload --port 8000
```

Visit `http://localhost:8000` and sign in with Google.

> Note: on some machines `uvicorn --reload` (WatchFiles) can stop picking up file changes after the first reload. If edits don't seem to take effect, kill the process and restart without `--reload`.

## Running the whole stack in Docker

`docker compose up -d` builds and runs both the API and Postgres together. The `.env` file is passed through via `env_file`. You'll still need to run the model download and `alembic upgrade head` once (either locally against the mapped Postgres port, or via `docker compose exec api ...`).

## Tests

```bash
pytest
```

Covers the EAR/MAR math and the full drowsiness state machine (debounce behavior, yawn-vs-alert precedence, face-lost trip-ending) in `tests/`.

## Simulating a Postgres outage

To verify the offline fallback path (the scenario the tests don't cover, since it needs a real outage):

```bash
docker compose stop db
# ...use the app; trip data now lands in local_cache.db (SQLite) instead
docker compose start db
# within 60s, the background sync job merges local_cache.db rows into Postgres
```

You can also trigger a sync immediately instead of waiting:

```bash
python -c "import asyncio; from app.sync.local_sync import sync_unsynced_rows; asyncio.run(sync_unsynced_rows())"
```

## Environment variables

See [`.env.example`](.env.example) for the full list with defaults. A few worth knowing about:

- `EAR_CLOSED_THRESHOLD` / `EYES_CLOSED_ALERT_SECONDS` — how closed, for how long, before a drowsy alert fires
- `MAR_YAWN_THRESHOLD` / `YAWN_ALERT_SECONDS` — same, for the yawn "warning" status
- `FACE_LOST_TRIP_END_SECONDS` — how long with no face before a trip auto-ends
- `ENVIRONMENT` — set to `production` to make the OAuth session cookie `Secure`/HTTPS-only; leave as `development` for local `http://localhost` use

These thresholds are starting points — tune them against your own webcam and lighting.

## Setting your emergency contact

There's a small form on the Dashboard page (`/dashboard`) to set the phone number that gets the SMS + call on a drowsy alert.
