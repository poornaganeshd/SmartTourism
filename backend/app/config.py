"""Application configuration."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="STS_", extra="ignore")

    app_name: str = "Smart Tourist Safety Monitoring System"
    api_prefix: str = "/api"

    database_url: str = f"sqlite:///{BASE_DIR / 'smart_tourism.db'}"

    secret_key: str = "change-me-in-production-smart-tourist-safety-2026"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 12

    # Risk engine
    model_path: str = str(BASE_DIR / "risk_model.json")
    # A ping older than this many minutes marks a tourist as "stale/offline".
    inactivity_threshold_minutes: int = 15
    # Distance (metres) a tourist may stray from their itinerary before it counts
    # as a route deviation.
    route_deviation_metres: float = 3000.0

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
    ]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
