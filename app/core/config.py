from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "development"  # "development" | "production"

    database_url: str = "postgresql+asyncpg://drowsiness:drowsiness@localhost:5432/drowsiness_db"
    sqlite_fallback_path: str = "./local_cache.db"

    jwt_secret: str = "change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/auth/callback"

    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""

    ear_closed_threshold: float = 0.21
    eyes_closed_alert_seconds: float = 3.0
    mar_yawn_threshold: float = 0.6
    yawn_alert_seconds: float = 1.5
    face_lost_trip_end_seconds: float = 15.0

    face_landmarker_model_path: str = "./models/face_landmarker.task"


@lru_cache
def get_settings() -> Settings:
    return Settings()
