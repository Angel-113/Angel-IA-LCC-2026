"""Both query endpoints delegate to the same synchronous orchestrator."""

from uuid import UUID, uuid4

from fastapi import APIRouter
from pydantic import Field, ValidationError

from app.application.errors import InvalidResult
from contracts.backend_ports import RagOrchestrator
from contracts.schemas import (
    AbstentionReason,
    NonEmpty,
    QueryRequest,
    QueryResponse,
    WireModel,
)


class PublicQueryRequest(QueryRequest):
    conversation_id: UUID = Field(default_factory=uuid4)
    request_id: UUID = Field(default_factory=uuid4)


class PublicCitation(WireModel):
    number: int
    id: str
    source: str
    text: str
    score: float = Field(ge=-1, le=1)
    page: int | None = None


class PublicQueryResponse(WireModel):
    conversation_id: UUID
    request_id: UUID
    answer: NonEmpty
    citations: list[PublicCitation]
    abstained: bool
    reason: AbstentionReason | None = None


def create_query_router(orchestrator: RagOrchestrator) -> APIRouter:
    router = APIRouter(tags=["Query"])

    def execute(request: QueryRequest) -> QueryResponse:
        result = orchestrator.answer(request)
        # Revalidate even if a service constructed/mutated a model unsafely.
        try:
            raw = result.model_dump() if isinstance(result, QueryResponse) else result
            result = QueryResponse.model_validate(raw)
        except ValidationError as exc:
            raise InvalidResult() from exc
        if (
            result.conversation_id != request.conversation_id
            or result.turn.request_id != request.request_id
            or result.turn.question != request.question
            or any(c.score is None for c in result.turn.citations)
        ):
            raise InvalidResult()
        return result

    @router.post("/api/v1/query", response_model=QueryResponse)
    def query(request: QueryRequest) -> QueryResponse:
        return execute(request)

    @router.post("/query", response_model=PublicQueryResponse)
    def public_query(request: PublicQueryRequest) -> PublicQueryResponse:
        result = execute(QueryRequest.model_validate(request.model_dump()))
        turn = result.turn
        return PublicQueryResponse(
            conversation_id=result.conversation_id,
            request_id=turn.request_id,
            answer=turn.answer,
            abstained=turn.status == "abstained",
            reason=turn.reason,
            citations=[
                PublicCitation(
                    number=c.number,
                    id=c.chunk_id,
                    source=c.filename,
                    text=c.excerpt,
                    score=c.score,
                    page=c.page,
                )
                for c in turn.citations
            ],
        )

    return router
