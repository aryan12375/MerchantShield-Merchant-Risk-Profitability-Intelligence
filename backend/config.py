"""Application configuration with environment-safe defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "MerchantShield API"
    version: str = "1.0.0"
    environment: str = os.getenv("MERCHANTSHIELD_ENV", "development")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./merchantshield.db")
    auto_seed_demo: bool = _as_bool(os.getenv("AUTO_SEED_DEMO"), True)
    max_upload_bytes: int = int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
    ai_summaries_enabled: bool = _as_bool(os.getenv("AI_SUMMARIES_ENABLED"), False)
    narrative_api_url: str = os.getenv("NARRATIVE_API_URL", "").strip()
    narrative_api_key: str = os.getenv("NARRATIVE_API_KEY", "").strip()
    narrative_model: str = os.getenv(
        "NARRATIVE_MODEL", "approved-aggregate-narrative-model"
    ).strip()
    narrative_timeout_seconds: float = float(os.getenv("NARRATIVE_TIMEOUT_SECONDS", "8"))
    cors_origins: tuple[str, ...] = tuple(
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS", "http://localhost:8501,http://127.0.0.1:8501"
        ).split(",")
        if origin.strip()
    )


settings = Settings()
