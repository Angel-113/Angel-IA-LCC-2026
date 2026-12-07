"""Manage local view state independently of Streamlit widgets."""

from dataclasses import dataclass, field
from uuid import UUID, uuid4

from contracts.schemas import (
    LIST_LIMIT,
    ConversationDetail,
    ConversationSummary,
    DocumentList,
    QueryRequest,
    QueryResponse,
    Turn,
)
from ui.frontend.gateway import GatewayError, RagGateway


@dataclass
class AppState:
    conversation_id: UUID = field(default_factory=uuid4)
    turns: list[Turn] = field(default_factory=list)
    pending: QueryRequest | None = None
    query_error: str | None = None
    conversations: list[ConversationSummary] | None = None
    documents: DocumentList | None = None
    documents_error: str | None = None

    def new_chat(self) -> None:
        """Reset the local view, leaving server history untouched."""
        self.conversation_id = uuid4()
        self.turns = []
        self.pending = None
        self.query_error = None

    def open_chat(self, detail: ConversationDetail) -> None:
        """Replace the local view with server-owned history."""
        self.conversation_id = detail.conversation_id
        self.turns = list(detail.turns)
        self.pending = None
        self.query_error = None

    def prepare_query(self, question: str, top_k: int) -> None:
        """Assign a stable request ID before any network operation."""
        if self.pending is not None:
            raise RuntimeError("A query is already pending.")
        self.pending = QueryRequest(
            conversation_id=self.conversation_id,
            request_id=uuid4(),
            question=question,
            top_k=top_k,
        )
        self.query_error = None

    def accept_response(self, response: QueryResponse) -> None:
        """Commit a successful turn exactly once to the local view."""
        if (
            self.pending is None
            or response.conversation_id != self.conversation_id
            or response.turn.request_id != self.pending.request_id
            or response.turn.question != self.pending.question
        ):
            raise GatewayError("Response does not match the pending query.")
        if all(turn.request_id != response.turn.request_id for turn in self.turns):
            self.turns.append(response.turn)
        # Update the local index without an additional network round trip.
        known = self.conversations or []
        old = next(
            (item for item in known if item.conversation_id == self.conversation_id),
            None,
        )
        summary = ConversationSummary(
            conversation_id=self.conversation_id,
            title=old.title if old else self.turns[0].question[:80],
            updated_at=response.turn.created_at,
        )
        self.conversations = [
            summary,
            *(item for item in known if item.conversation_id != self.conversation_id),
        ][:LIST_LIMIT]
        self.pending = None
        self.query_error = None


def submit_pending(state: AppState, gateway: RagGateway) -> None:
    """Send an explicitly requested operation and preserve it on failure."""
    if state.pending is None:
        return
    try:
        state.accept_response(gateway.query(state.pending))
    except GatewayError as exc:
        state.query_error = str(exc)
