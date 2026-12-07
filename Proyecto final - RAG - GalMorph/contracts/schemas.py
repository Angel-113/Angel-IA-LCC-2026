"""Shared HTTP models for the GalMorph v1 API (score extension)."""

import re
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

MAX_QUESTION_LENGTH = 4_000
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_UPLOAD_FILES = 5
LIST_LIMIT = 50
ALLOWED_EXTENSIONS = ("pdf", "txt", "md")
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Category = Literal["C1", "C2", "C3", "C4", "C5"]
AbstentionReason = Literal["out_of_domain", "insufficient_evidence"]


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QueryRequest(WireModel):
    conversation_id: UUID
    request_id: UUID
    question: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH
        ),
    ]
    top_k: int = Field(default=5, ge=1, le=20)


class Citation(WireModel):
    number: int = Field(ge=1)
    document_id: UUID
    chunk_id: NonEmpty
    filename: NonEmpty
    page: int | None = Field(default=None, ge=1)
    excerpt: NonEmpty
    # Optional for legacy frontend demo fixtures; required on API answers.
    score: float | None = Field(default=None, ge=-1, le=1)


class QueryMetrics(WireModel):
    latency_ms: int = Field(ge=0)
    retrieved_chunks: int = Field(ge=0)
    retrieval_attempts: int = Field(ge=0)


class Turn(WireModel):
    request_id: UUID
    question: NonEmpty
    answer: NonEmpty
    status: Literal["answered", "abstained"]
    reason: AbstentionReason | None = None
    citations: list[Citation] = Field(default_factory=list)
    metrics: QueryMetrics | None = None
    created_at: AwareDatetime

    @model_validator(mode="after")
    def validate_outcome(self) -> Self:
        markers = {int(value) for value in re.findall(r"\[(\d+)\]", self.answer)}
        numbers = [citation.number for citation in self.citations]
        if self.status == "abstained":
            if self.reason is None or numbers or markers:
                raise ValueError("Abstention requires a reason and no citations.")
        elif (
            self.reason is not None
            or not numbers
            or numbers != list(range(1, len(numbers) + 1))
            or markers != set(numbers)
        ):
            raise ValueError("Answered turns require matching numbered citations.")
        return self


class QueryResponse(WireModel):
    conversation_id: UUID
    turn: Turn


class ConversationSummary(WireModel):
    conversation_id: UUID
    title: NonEmpty
    updated_at: AwareDatetime


class ConversationList(WireModel):
    items: list[ConversationSummary]


class ConversationDetail(WireModel):
    conversation_id: UUID
    turns: list[Turn]


class DocumentSummary(WireModel):
    document_id: UUID
    filename: NonEmpty
    category: Category | None = None
    chunk_count: int = Field(ge=1)
    indexed_at: AwareDatetime


class DocumentList(WireModel):
    items: list[DocumentSummary]
    total: int = Field(ge=0)


class UploadResponse(WireModel):
    status: Literal["indexed", "duplicate"]
    document: DocumentSummary


class ErrorDetail(WireModel):
    code: NonEmpty
    message: NonEmpty


class ErrorResponse(WireModel):
    detail: ErrorDetail
