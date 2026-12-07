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
    embedding_rpm: int = 80
    embedding_tpm: int = 24000
    generation_rpm: int = 12
    generation_tpm: int = 200000
    embedding_daily_budget: int = 950
    embedding_query_reserve: int = 200
    quota_ledger_path: Path = ROOT / 'storage/quota/embedding.json'
    max_retries: int = 3
    retry_base_delay: float = 5.0
    retry_max_delay: float = 90.0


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
        embedding_rpm=int(env.get("GALMORPH_EMBEDDING_RPM", "80")),
        embedding_tpm=int(env.get("GALMORPH_EMBEDDING_TPM", "24000")),
        generation_rpm=int(env.get('GALMORPH_GENERATION_RPM', '12')),
        generation_tpm=int(env.get('GALMORPH_GENERATION_TPM', '200000')),
        embedding_daily_budget=int(env.get('GALMORPH_EMBEDDING_DAILY_BUDGET', '950')),
        embedding_query_reserve=int(env.get('GALMORPH_EMBEDDING_QUERY_RESERVE', '200')),
        quota_ledger_path=ROOT / env.get('GALMORPH_QUOTA_LEDGER_PATH', 'storage/quota/embedding.json'),
        max_retries=int(env.get("GALMORPH_MAX_RETRIES", "3")),
        retry_base_delay=float(env.get("GALMORPH_RETRY_BASE_DELAY", "5")),
        retry_max_delay=float(env.get("GALMORPH_RETRY_MAX_DELAY", "90")),
    )
    if not 0 <= settings.chunk_overlap < settings.chunk_words <= 500:
        raise ValueError("Invalid chunk size or overlap.")
    if not -1 <= settings.min_similarity <= 1:
        raise ValueError("Similarity must be between -1 and 1.")
    if not 1 <= settings.batch_size <= 100 or min(settings.context_chars, settings.timeout_ms) <= 0:
        raise ValueError("Invalid batch size, context budget or timeout.")
    if not settings.generation_model or not settings.embedding_model or not settings.collection:
        raise ValueError("Model and collection names must not be empty.")
    if not 1 <= settings.embedding_rpm or not 1 <= settings.embedding_tpm:
        raise ValueError("Embedding RPM and TPM must be positive.")
    if min(settings.generation_rpm, settings.generation_tpm) < 1:
        raise ValueError('Generation RPM and TPM must be positive.')
    if not 0 <= settings.embedding_query_reserve < settings.embedding_daily_budget:
        raise ValueError('Invalid embedding daily budget or query reserve.')
    if not 0 <= settings.max_retries <= 8:
        raise ValueError("GALMORPH_MAX_RETRIES must be between 0 and 8.")
    if not 0 < settings.retry_base_delay <= settings.retry_max_delay <= 300:
        raise ValueError("Invalid embedding retry delays (maximum 300 seconds).")
    return settings
