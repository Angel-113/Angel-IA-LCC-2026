"""Read frontend configuration from environment variables."""

import os
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    mode: Literal["demo", "api"]
    api_url: str
    read_timeout: float


def load_settings() -> Settings:
    """Load configuration and reject invalid modes or timeouts."""
    mode = os.getenv("GALMORPH_MODE", "api")
    if mode not in ("demo", "api"):
        raise ValueError("GALMORPH_MODE must be demo or api.")
    api_url = os.getenv("GALMORPH_API_URL", "http://127.0.0.1:8000")
    parsed = urlsplit(api_url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("GALMORPH_API_URL must be an HTTP(S) server origin.")
    timeout = float(os.getenv("GALMORPH_READ_TIMEOUT", "180"))
    if not 0 < timeout <= 900:
        raise ValueError("GALMORPH_READ_TIMEOUT must be between 0 and 900.")
    return Settings(mode, api_url.rstrip("/"), timeout)
