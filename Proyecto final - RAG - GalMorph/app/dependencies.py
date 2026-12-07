"""Composition root; preserve the existing FastAPI Services contract."""
from collections.abc import Callable
from dataclasses import dataclass

from app.application.errors import NotConfigured
from app.config import load_settings
from contracts.backend_ports import (
    ConversationRepository,
    IngestionEngine,
    RagOrchestrator,
)


@dataclass(frozen=True)
class Services:
    orchestrator: RagOrchestrator
    ingestion: IngestionEngine
    repository: ConversationRepository
    configured: bool = True
    check_ready: Callable[[], bool] | None = None


class UnconfiguredServices:
    def answer(self, request):
        raise NotConfigured()
    def index(self, source):
        raise NotConfigured()
    def list_documents(self, limit):
        raise NotConfigured()
    def list(self, limit):
        raise NotConfigured()
    def get(self, conversation_id):
        raise NotConfigured()
    def find_request(self, request):
        raise NotConfigured()
    def commit(self, request, response):
        raise NotConfigured()


def build_services() -> Services:
    config = load_settings()
    if not config.api_key:
        pending = UnconfiguredServices()
        return Services(pending, pending, pending, configured=False)

    import chromadb
    from google import genai
    from google.genai import types

    from app.application.ingestion import IngestionService
    from app.application.orchestrator import Orchestrator
    from app.domain.retrieval import RetrievalEngine
    from app.domain.validator import CitationValidator
    from app.infrastructure.chroma_store import ChromaVectorStore
    from app.infrastructure.daily_budget import DailyEmbeddingBudget
    from app.infrastructure.google_ai import GeminiGenerator, GoogleEmbedder
    from app.infrastructure.memory_repository import MemoryConversationRepository

    client = genai.Client(api_key=config.api_key,
                          http_options=types.HttpOptions(
                              timeout=config.timeout_ms,
                              retry_options=types.HttpRetryOptions(attempts=1),
                          ))
    chroma = chromadb.PersistentClient(path=str(config.chroma_path))
    collection = chroma.get_or_create_collection(
        name=config.collection, embedding_function=None,
        configuration={"hnsw": {"space": "cosine"}},
        metadata={"embedding_model": config.embedding_model},
    )
    if (collection.metadata or {}).get("embedding_model") != config.embedding_model:
        raise ValueError("Embedding model changed. Choose a fresh collection and reindex.")
    if (collection.configuration.get("hnsw") or {}).get("space") != "cosine":
        raise ValueError("Collection is not a cosine index. Choose a fresh collection.")
    store = ChromaVectorStore(collection)
    embedder = GoogleEmbedder(
        client, config.embedding_model, config.batch_size,
        rpm=config.embedding_rpm, tpm=config.embedding_tpm,
        max_retries=config.max_retries, base_delay=config.retry_base_delay,
        max_delay=config.retry_max_delay,
        daily_budget=DailyEmbeddingBudget(config.quota_ledger_path,
                                          config.embedding_daily_budget,
                                          config.embedding_query_reserve),
    )
    repository = MemoryConversationRepository()
    orchestrator = Orchestrator(
        RetrievalEngine(embedder, store), GeminiGenerator(
            client, config.generation_model, rpm=config.generation_rpm,
            tpm=config.generation_tpm, max_retries=config.max_retries,
            base_delay=config.retry_base_delay, max_delay=config.retry_max_delay,
        ),
        CitationValidator(), repository, config.min_similarity, config.context_chars,
    )
    ingestion = IngestionService(embedder, store, config.chunk_words, config.chunk_overlap)
    return Services(orchestrator, ingestion, repository,
                    check_ready=lambda: bool(chroma.heartbeat()))
