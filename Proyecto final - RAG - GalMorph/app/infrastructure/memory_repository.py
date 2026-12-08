"""Process-local history for the existing Streamlit conversation endpoints."""

from threading import Lock
from uuid import UUID

from contracts.schemas import ConversationDetail, ConversationList, ConversationSummary


class MemoryConversationRepository:
    def __init__(self):
        self._turns = {}
        self._lock = Lock()

    def get(self, conversation_id: UUID):
        with self._lock:
            turns = self._turns.get(conversation_id)
            if turns is None:
                return None
            return ConversationDetail(
                conversation_id=conversation_id, turns=list(turns)
            )

    def list(self, limit: int):
        with self._lock:
            items = [
                ConversationSummary(
                    conversation_id=cid,
                    title=turns[0].question[:100],
                    updated_at=turns[-1].created_at,
                )
                for cid, turns in self._turns.items()
                if turns
            ]
        return ConversationList(
            items=sorted(items, key=lambda item: item.updated_at, reverse=True)[:limit]
        )

    def find_request(self, request):
        """Port compatibility only; response caching is disabled."""
        return None

    def commit(self, request, response):
        with self._lock:
            self._turns.setdefault(request.conversation_id, []).append(response.turn)
