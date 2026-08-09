# Driver Drowsiness Detection — Architecture

Pure Python stack: FastAPI backend, PostgreSQL, server-side computer vision, Google OAuth, Twilio alerts.

Locked-in decisions: detection runs server-side in Python (not in-browser JS); the "dashboard" is a personal per-user trip history (not a multi-user admin panel); offline data is buffered in local SQLite on the backend and synced to Postgres later; Twilio sends both SMS and a voice call on a sustained drowsy-eyes alert; the whole trip lifecycle is hands-free — no manual "start" button, the webcam and face detection begin the moment the monitor page loads.

---

## 1. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Backend framework | FastAPI (Python 3.11+), Uvicorn | async, native WebSocket support for video streaming |
| Computer vision | OpenCV + MediaPipe Face Mesh | eyelid + lip landmarks for both EAR (eye closure) and MAR (yawn); pip-installable, no build tools |
| Primary DB | PostgreSQL | source of truth for users, trips, alerts |
| Offline fallback DB | SQLite (local file) | buffers writes when Postgres is unreachable |
| ORM / migrations | SQLAlchemy 2.0 (async) + Alembic | one model layer, two engines (Postgres + SQLite) |
| Auth | Google OAuth 2.0 via Authlib, JWT in httpOnly cookie | matches Google sign-in requirement, keeps user data isolated per account |
| Alerts | Twilio (SMS + Voice) | matches requirement |
| Background sync | APScheduler (in-process) | periodically flushes unsynced SQLite rows into Postgres |
| Frontend | Server-rendered Jinja2 templates + vanilla JS (no build step) | 3 simple pages, webcam capture + WebSocket client is all the JS needs to do; avoids a separate frontend server and CORS complexity |

---

## 2. Pages (3)

1. **Login** (`/login`) — Google sign-in button, plus a **Try demo** button. Public.
2. **Monitor** (`/monitor`) — on load, immediately requests camera + geolocation permission and opens the WebSocket. No button, no confirmation step. A side panel shows live trip/driver status (see §5). `Trip` rows are created and finalized automatically based on face presence, not by user action.
3. **Dashboard** (`/dashboard`) — the logged-in user's own trip history: duration, webcam-active time, whether alerts fired, awake/drowsy status per trip, and start/end location.

Route guards: every page except `/login` checks the session cookie server-side (FastAPI dependency) before rendering; unauthenticated requests redirect to `/login`. After login, the user lands on `/monitor` directly.

### Demo mode

`GET /monitor?demo=1` bypasses auth entirely and skips *all* persistence — no `Trip`, no `AlertEvent`, no Twilio dispatch. The WebSocket (`/ws/monitor?demo=1`) still runs the full detection state machine and pushes the same `trip_started`/`status`/`alert`/`trip_ended` messages so the side panel behaves identically; it just never calls into `app/trips/service.py`. Because nothing is written anywhere, "session-only" falls out for free: a demo trip lives entirely in that WebSocket connection's local Python variables, and a page reload opens a brand new connection with a clean slate. There's no separate demo user, demo table, or cleanup job needed.

---

## 3. Backend module layout

```
app/
├── main.py                    # FastAPI app, mounts routers, static files, templates
├── core/
│   ├── config.py               # pydantic-settings: DB urls, Twilio creds, Google client id/secret, JWT secret, thresholds
│   ├── security.py              # JWT issue/verify, cookie helpers
│   └── database.py              # two engines: postgres (primary), sqlite (fallback)
├── auth/
│   ├── router.py                 # /auth/login, /auth/callback, /auth/logout, /auth/me
│   └── dependencies.py           # get_current_user(request) -> User | 401
├── models/
│   ├── user.py                   # User
│   ├── trip.py                   # Trip
│   └── alert_event.py            # AlertEvent (kind: drowsy | yawn)
├── schemas/                       # Pydantic request/response models
├── detection/
│   ├── ear.py                     # eyelid landmark indices + EAR formula
│   ├── mar.py                     # lip landmark indices + MAR formula (yawn)
│   ├── frame_decoder.py           # base64/binary -> numpy frame
│   └── session_state.py           # per-connection state machine (see §5)
├── alerts/
│   └── twilio_client.py           # send_sms(), place_call()
├── trips/
│   ├── router.py                  # GET /trips (own trips only, incl. start/end location)
│   └── service.py
├── ws/
│   └── monitor.py                 # WebSocket endpoint: auth, frame loop, state machine drive, trip create/finalize
├── sync/
│   └── local_sync.py              # APScheduler job: SQLite unsynced rows -> Postgres
└── alembic/                        # migrations (Postgres schema)

templates/
├── login.html
├── monitor.html                   # <video>, canvas capture, WS client, side panel, flash overlay, <audio> siren
└── dashboard.html

static/
├── js/{auth.js, camera-capture.js, ws-client.js, alarm-ui.js}
└── audio/alarm.wav
```

---

## 4. Data model (Postgres, mirrored schema in SQLite fallback)

Client-generated UUID primary keys throughout, so rows written offline in SQLite can merge into Postgres without collisions.

- **users** — `id (uuid)`, `google_sub`, `email`, `name`, `emergency_contact_number`, `phone_verified`, `created_at`
- **trips** — `id (uuid)`, `user_id (fk)`, `started_at`, `ended_at`, `duration_seconds`, `webcam_active_seconds`, `had_alert (bool)`, `status` (`active`/`completed`), `start_latitude`, `start_longitude`, `end_latitude`, `end_longitude`, `synced (bool)`
- **alert_events** — `id (uuid)`, `trip_id (fk)`, `kind` (`drowsy`/`yawn`), `triggered_at`, `eyes_closed_seconds` (nullable, drowsy only), `latitude`, `longitude`, `sms_sent (bool)`, `call_sent (bool)`, `resolved_at`

The SQLite file holds the same three tables plus `synced=false` as the default; the sync job flips it to `true` once the row lands in Postgres.

---

## 5. Detection & trip lifecycle (server-side, the core loop)

Fully hands-free — no manual start/stop. Per WebSocket connection, the backend runs a state machine:

```
NO_DRIVER → AWAKE ⇄ WARNING → DROWSY_ALERT
         ↑________________________|
         (face lost 15s continuously, from any state)
```

1. `/monitor` loads → JS requests camera + geolocation permission → opens `WebSocket /ws/monitor?token=...` (JWT as query param since browsers can't set WS headers) → captures frames from `<video>` via canvas at ~10–15 fps, sending them as binary/base64, plus periodic `{type:"geo", lat, lng}` messages from `watchPosition`.
2. Backend, per frame: decode → MediaPipe Face Mesh.
   - **No face found**: state → `NO_DRIVER`. If a trip is active and this persists for `FACE_LOST_TRIP_END_SECONDS` (default 15s) continuously, finalize the trip (`ended_at`, `end_latitude/longitude` from the last geo ping, `duration_seconds`, `webcam_active_seconds`, `had_alert`, `status=completed`) and push `{type:"trip_ended", trip_id, ended_at, reason:"face_lost"}`.
   - **Face found while in `NO_DRIVER`**: create a new `Trip` (`started_at=now`, `start_latitude/longitude` from last geo ping, `status=active`), push `{type:"trip_started", trip_id, started_at}`, state → `AWAKE`.
3. While a trip is active, each frame also computes:
   - **EAR** (Eye Aspect Ratio, averaged both eyes) → tracks "eyes closed since" timestamp. Continuously below `EAR_CLOSED_THRESHOLD` for `EYES_CLOSED_ALERT_SECONDS` (default 3s) → state → `DROWSY_ALERT`: push `{type:"alert", ...}` (client flashes red/white + plays siren), write an `AlertEvent(kind=drowsy)`, fire Twilio SMS + voice call as background asyncio tasks (never block the frame loop). Debounced — one continuous closed-eye episode fires once; resets only when eyes reopen.
   - **MAR** (Mouth Aspect Ratio) → continuously above `MAR_YAWN_THRESHOLD` for `YAWN_ALERT_SECONDS` (default 1.5s, to filter out talking) → state → `WARNING`: push `{type:"status", driver_status:"warning", face_present:true}` and write a lightweight `AlertEvent(kind=yawn)`. **No Twilio** for yawns — UI badge only, to avoid alert fatigue on a signal that's often a false positive. Reverts to `AWAKE` once MAR drops back down.
4. On WebSocket disconnect while a trip is active (tab closed, network drop): finalize the trip the same way as the 15s face-lost path, `reason="disconnect"`.
5. If a Postgres write fails at any point (timeout/unreachable): the repository layer catches it and writes the same row to SQLite instead, `synced=false`. The APScheduler job retries every ~60s until it succeeds.

### WebSocket protocol (server → client)

```
{type: "trip_started", trip_id, started_at}
{type: "status", driver_status: "awake"|"warning"|"drowsy", face_present: bool}
{type: "alert", ...}
{type: "trip_ended", trip_id, ended_at, reason: "face_lost"|"disconnect"}
```

### Side panel (on `/monitor`)

- Status chip: "Waiting for driver" / "Trip in progress" / "Trip ended" (returns to waiting automatically after `trip_ended`)
- Live runtime counter — client-side interval counting up from `started_at` in the `trip_started` message (no server round-trip needed for this)
- Driver status badge: Awake (green) / Warning – Yawning (yellow) / Drowsy Alert (red, flashing) — driven directly by `status`/`alert` messages

---

## 6. Auth flow

- `GET /auth/login` redirects to Google's OAuth consent screen (Authlib).
- `GET /auth/callback` exchanges the code, upserts the `User` by `google_sub`, issues a JWT set as an httpOnly, secure, `SameSite=Lax` cookie.
- `get_current_user` FastAPI dependency validates the JWT on every protected HTTP route and on the WebSocket handshake.
- Every query is scoped to `current_user.id` server-side — no client-supplied `user_id` param anywhere in the trips/alerts APIs.
- Direct navigation to `/monitor` or `/dashboard` without a valid session redirects to `/login`.

---

## 7. Twilio integration

- Credentials (Account SID, Auth Token, Twilio number) in environment variables via `core/config.py`.
- Fires **only** on `DROWSY_ALERT` (sustained eye closure), never on `WARNING` (yawn). Both dispatched as background tasks so the detection loop isn't blocked:
  - **SMS** — `messages.create(to=user.emergency_contact_number, body="Possible drowsy driving detected. Location: <maps link>")`
  - **Voice call** — `calls.create(...)` with TwiML speaking a short warning message.
- Location comes from the browser Geolocation API (`watchPosition`, sent continuously); the most recent lat/lng is stamped on the `AlertEvent`.
- One Twilio dispatch per continuous eyes-closed episode (debounced), not per frame.

---

## 8. Offline / local-storage handling

- `core/database.py` exposes two SQLAlchemy engines: `postgres_engine` (primary) and `sqlite_engine` (`./local_cache.db`).
- Repository methods (`TripRepository.save()`, `AlertRepository.save()`) try Postgres first; on `OperationalError`/connection timeout, fall back to writing the row into SQLite with `synced=false`.
- An APScheduler job runs every ~60s: reads `synced=false` rows from SQLite, attempts to insert/upsert them into Postgres, marks `synced=true` on success.
- UUID primary keys make this merge collision-free regardless of which DB a row was first written to.

---

## 9. Build order

1. Scaffold FastAPI project, Postgres connection, SQLAlchemy models, Alembic migrations, docker-compose.
2. Google OAuth login/callback, JWT session cookie, route-guard dependency.
3. Page shells: login, monitor (camera/geo permission request only, no detection yet), empty dashboard — confirm auth redirect chain.
4. WebSocket plumbing: stream frames browser → backend, no detection logic yet — confirm frames arrive.
5. Face presence + EAR + MAR + the full state machine (`NO_DRIVER → AWAKE ⇄ WARNING → DROWSY_ALERT`), auto trip create/finalize, side panel wiring, flash overlay + siren audio.
6. Twilio SMS + voice integration, drowsy-only, debounced.
7. Trip lifecycle persistence to Postgres (auto start/end, duration, webcam-active time, had_alert, start/end location).
8. SQLite fallback + APScheduler sync job; test by killing the Postgres connection mid-trip.
9. Dashboard: trip list, alert counts, awake/drowsy status, start/end location per trip.
10. Hardening: WebSocket reconnect handling, rate limiting, CORS/cookie security, secrets management, Docker Compose one-command run, README.

---

## 10. Environment variables (.env)

```
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/drowsiness_db
SQLITE_FALLBACK_PATH=./local_cache.db
JWT_SECRET=
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=http://localhost:8000/auth/callback
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
TWILIO_FROM_NUMBER=
EAR_CLOSED_THRESHOLD=0.21
EYES_CLOSED_ALERT_SECONDS=3
MAR_YAWN_THRESHOLD=0.6
YAWN_ALERT_SECONDS=1.5
FACE_LOST_TRIP_END_SECONDS=15
```

---

## Notes / things worth tuning empirically

- **EAR threshold (0.21), MAR threshold (0.6), and their sustained-duration windows** are starting points — tune against real webcam/lighting once running.
- **Frame rate (10–15fps)** balances detection responsiveness against WebSocket bandwidth; MediaPipe on CPU can usually keep up at this rate for a single stream.
- If backend CPU load becomes a problem, client-side (in-browser MediaPipe) detection is a drop-in swap of just the detection layer — auth, DB, Twilio, offline sync all stay the same.
