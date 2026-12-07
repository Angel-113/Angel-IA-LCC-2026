"""Deterministic, session-local fixtures; no retrieval or generation."""

from datetime import UTC, datetime
from hashlib import sha256
from typing import BinaryIO
from uuid import UUID, uuid4

from contracts.schemas import (
    LIST_LIMIT,
    Category,
    Citation,
    ConversationDetail,
    ConversationList,
    ConversationSummary,
    DocumentList,
    DocumentSummary,
    QueryRequest,
    QueryResponse,
    Turn,
    UploadResponse,
)
from ui.frontend.gateway import GatewayError


class DemoGateway:
    """Simulate the service contract without network or AI calls."""

    def __init__(self) -> None:
        self._turns: dict[UUID, list[Turn]] = {}
        self._requests: dict[UUID, tuple[QueryRequest, QueryResponse]] = {}
        self._documents: dict[str, DocumentSummary] = {}
        self._fixture = DocumentSummary(
            document_id=uuid4(),
            filename="demo-fixture.txt",
            category="C1",
            chunk_count=1,
            indexed_at=datetime.now(UTC),
        )

    def query(self, request: QueryRequest) -> QueryResponse:
        if previous := self._requests.get(request.request_id):
            if previous[0] != request:
                raise GatewayError("Request ID was reused with new data.", 409)
            return previous[1]

        if request.question.casefold() == "demo answer":
            turn = Turn(
                request_id=request.request_id,
                question=request.question,
                answer="Synthetic example of a grounded response. [1]",
                status="answered",
                created_at=datetime.now(UTC),
                citations=[
                    Citation(
                        number=1,
                        document_id=self._fixture.document_id,
                        chunk_id="demo-chunk-1",
                        filename=self._fixture.filename,
                        excerpt="Synthetic test evidence; not a scientific source.",
                    )
                ],
            )
        else:
            outside = request.question.casefold() == "demo outside"
            turn = Turn(
                request_id=request.request_id,
                question=request.question,
                answer="Demo abstention. No real evidence was evaluated.",
                status="abstained",
                created_at=datetime.now(UTC),
                reason="out_of_domain" if outside else "insufficient_evidence",
            )
        result = QueryResponse(conversation_id=request.conversation_id, turn=turn)
        self._turns.setdefault(request.conversation_id, []).append(turn)
        self._requests[request.request_id] = (request, result)
        return result

    def conversations(self) -> ConversationList:
        items = [
            ConversationSummary(
                conversation_id=identifier,
                title=turns[0].question[:80],
                updated_at=turns[-1].created_at,
            )
            for identifier, turns in self._turns.items()
        ]
        items.sort(key=lambda item: item.updated_at, reverse=True)
        return ConversationList(items=items[:LIST_LIMIT])

    def conversation(self, conversation_id: UUID) -> ConversationDetail:
        if conversation_id not in self._turns:
            raise GatewayError("Conversation not found.", 404)
        return ConversationDetail(
            conversation_id=conversation_id, turns=self._turns[conversation_id]
        )

    def documents(self) -> DocumentList:
        items = [self._fixture, *self._documents.values()]
        items.sort(key=lambda item: item.indexed_at, reverse=True)
        return DocumentList(items=items[:LIST_LIMIT], total=len(items))

    def upload(
        self,
        filename: str,
        content: BinaryIO,
        media_type: str,
        category: Category | None,
    ) -> UploadResponse:
        content.seek(0)
        digest = sha256()
        while block := content.read(64 * 1024):
            digest.update(block)
        key = digest.hexdigest()
        if existing := self._documents.get(key):
            return UploadResponse(status="duplicate", document=existing)
        document = DocumentSummary(
            document_id=uuid4(),
            filename=filename,
            category=category,
            chunk_count=1,
            indexed_at=datetime.now(UTC),
        )
        self._documents[key] = document
        return UploadResponse(status="indexed", document=document)
