"""Composition root. Replace build_services() with real service construction."""

from collections.abc import Callable
from dataclasses import dataclass

from app.application.errors import NotConfigured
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
    """No fake answers or index records while the RAG implementation is missing."""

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
    """YOUR integration point. No API keys or databases required to start HTTP."""
    pending = UnconfiguredServices()
    return Services(pending, pending, pending, configured=False)
