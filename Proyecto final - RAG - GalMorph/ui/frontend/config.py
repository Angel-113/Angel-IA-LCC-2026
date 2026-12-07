"""Read frontend configuration from the project-root .env file."""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from dotenv import dotenv_values


@dataclass(frozen=True)
class Settings:
    mode: Literal["demo", "api"]
    api_url: str
    read_timeout: float


def load_settings() -> Settings:
    values = dotenv_values(Path(__file__).resolve().parents[2] / ".env")

    def setting(name, default):
        return os.environ.get(name, values.get(name) or default)

    mode = setting("GALMORPH_MODE", "api")
    if mode not in ("demo", "api"):
        raise ValueError("GALMORPH_MODE must be demo or api.")
    host = setting("GALMORPH_HOST", "127.0.0.1")
    port = setting("GALMORPH_API_PORT", "8000")
    api_url = setting("GALMORPH_API_URL", f"http://{host}:{port}")
    parsed = urlsplit(api_url)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("GALMORPH_API_URL must be an HTTP(S) server origin.")
    timeout = float(setting("GALMORPH_READ_TIMEOUT", "180"))
    if not 0 < timeout <= 900:
        raise ValueError("GALMORPH_READ_TIMEOUT must be between 0 and 900.")
    return Settings(mode, api_url.rstrip("/"), timeout)
