"""Backend configuration loaded from the project-root .env file."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def load_environment() -> None:
    load_dotenv(ROOT / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    api_key: str = field(repr=False)
    generation_model: str
    embedding_model: str
    chroma_path: Path
    collection: str
    chunk_words: int
    chunk_overlap: int
    batch_size: int
    min_similarity: float
    context_chars: int
    timeout_ms: int


def load_settings() -> Settings:
    load_environment()
    env = os.environ
    settings = Settings(
        api_key=env.get("GOOGLE_API_KEY", "").strip(),
        generation_model=env.get("GALMORPH_GENERATION_MODEL", "gemini-3.5-flash-lite"),
        embedding_model=env.get("GALMORPH_EMBEDDING_MODEL", "gemini-embedding-001"),
        chroma_path=ROOT / env.get("GALMORPH_CHROMA_PATH", "storage/chroma"),
        collection=env.get("GALMORPH_COLLECTION", "galmorph_v1"),
        chunk_words=int(env.get("GALMORPH_CHUNK_WORDS", "250")),
        chunk_overlap=int(env.get("GALMORPH_CHUNK_OVERLAP", "40")),
        batch_size=int(env.get("GALMORPH_EMBEDDING_BATCH_SIZE", "16")),
        min_similarity=float(env.get("GALMORPH_MIN_SIMILARITY", "0.50")),
        context_chars=int(env.get("GALMORPH_CONTEXT_CHARS", "30000")),
        timeout_ms=int(env.get("GALMORPH_GOOGLE_TIMEOUT_MS", "60000")),
    )
    if not 0 <= settings.chunk_overlap < settings.chunk_words <= 500:
        raise ValueError("Invalid chunk size or overlap.")
    if not -1 <= settings.min_similarity <= 1:
        raise ValueError("Similarity must be between -1 and 1.")
    if not 1 <= settings.batch_size <= 100 or min(settings.context_chars, settings.timeout_ms) <= 0:
        raise ValueError("Invalid batch size, context budget or timeout.")
    if not settings.generation_model or not settings.embedding_model or not settings.collection:
        raise ValueError("Model and collection names must not be empty.")
    return settings
