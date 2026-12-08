"""Application configuration loaded from environment and optional .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE pairs from .env without external dependencies."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(ROOT_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Immutable runtime configuration."""

    app_name: str
    api_prefix: str
    database_path: Path
    gemini_api_key: str
    gemini_model: str
    llm_mode: str
    cors_origins: tuple[str, ...]

    @property
    def gemini_available(self) -> bool:
        """True only when Gemini mode is enabled and an API key is configured."""
        return self.llm_mode == "gemini" and bool(self.gemini_api_key)


def get_settings() -> Settings:
    """Build settings from environment variables with safe offline defaults."""
    raw_db = os.getenv("DATABASE_PATH", "backend/data/flood_swarm.db")
    db_path = Path(raw_db)
    if not db_path.is_absolute():
        db_path = ROOT_DIR / db_path

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    requested_mode = os.getenv("LLM_MODE", "off").strip().lower()
    effective_mode = "gemini" if (requested_mode == "gemini" and api_key) else "off"

    raw_cors = os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    )
    cors_origins = tuple(o.strip() for o in raw_cors.split(",") if o.strip())

    return Settings(
        app_name="Flood Emergency & Supply Chain Logistics Swarm",
        api_prefix="/api/v1",
        database_path=db_path,
        gemini_api_key=api_key,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        llm_mode=effective_mode,
        cors_origins=cors_origins,
    )
