"""GalMorph synchronous backend ports; interfaces, not implementations."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from contracts.schemas import (
    AbstentionReason,
    Category,
    ConversationDetail,
    ConversationList,
    DocumentList,
    QueryRequest,
    QueryResponse,
    UploadResponse,
)

Vector = Sequence[float]


@dataclass(frozen=True)
class DocumentSource:
    path: Path
    filename: str
    category: Category | None


@dataclass(frozen=True)
class Section:
    text: str
    page: int | None


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    document_id: UUID
    filename: str
    category: Category | None
    text: str
    page: int | None


@dataclass(frozen=True)
class Evidence:
    chunk: Chunk
    distance: float  # Cosine distance, not confidence.


@dataclass(frozen=True)
class RetrievalResult:
    query: str
    vector: Vector
    evidence: Sequence[Evidence]  # Ascending distance, unique chunk IDs.


@dataclass(frozen=True)
class DomainAssessment:
    label: Literal["in_domain", "out_of_domain", "uncertain"]
    score: float | None


@dataclass(frozen=True)
class Decision:
    action: Literal["generate", "abstain", "retry"]
    reason: AbstentionReason | None = None


@dataclass(frozen=True)
class Context:
    question: str
    standalone_query: str
    evidence: Sequence[Evidence]


@dataclass(frozen=True)
class Draft:
    answer: str
    insufficient_evidence: bool = False


@dataclass(frozen=True)
class ValidationResult:
    accepted: bool
    answer: str | None = None
    cited_numbers: tuple[int, ...] = ()


class Parser(Protocol):
    def parse(self, source: DocumentSource) -> Sequence[Section]: ...


class Chunker(Protocol):
    def split(
        self, document_id: UUID, source: DocumentSource, sections: Sequence[Section]
    ) -> Sequence[Chunk]: ...


class Embedder(Protocol):
    def embed_documents(self, texts: Sequence[str]) -> Sequence[Vector]: ...
    def embed_query(self, text: str) -> Vector: ...


class VectorStore(Protocol):
    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[Vector]) -> None: ...
    def search(self, vector: Vector, top_k: int) -> Sequence[Evidence]: ...
    def delete_document(self, document_id: UUID) -> None: ...


class IngestionEngine(Protocol):
    def index(self, source: DocumentSource) -> UploadResponse: ...
    def list_documents(self, limit: int) -> DocumentList: ...


class ConversationManager(Protocol):
    def resolve(self, question: str, history: ConversationDetail) -> str: ...


class Retriever(Protocol):
    def retrieve(self, query: str, top_k: int) -> RetrievalResult: ...


class DomainDetector(Protocol):
    def assess(self, retrieval: RetrievalResult) -> DomainAssessment: ...


class DecisionEngine(Protocol):
    def decide(
        self,
        question: str,
        domain: DomainAssessment,
        evidence: Sequence[Evidence],
        attempt: int,
        max_attempts: int,
    ) -> Decision: ...


class AgentController(Protocol):
    def reformulate(
        self, question: str, previous: RetrievalResult, attempt: int
    ) -> str: ...


class ContextBuilder(Protocol):
    def build(
        self, question: str, standalone_query: str, evidence: Sequence[Evidence]
    ) -> Context: ...


class Generator(Protocol):
    def generate(self, context: Context) -> Draft: ...


class ResponseValidator(Protocol):
    def validate(self, draft: Draft, context: Context) -> ValidationResult: ...


class ConversationRepository(Protocol):
    def get(self, conversation_id: UUID) -> ConversationDetail | None: ...
    def list(self, limit: int) -> ConversationList: ...
    def find_request(self, request: QueryRequest) -> QueryResponse | None: ...
    def commit(self, request: QueryRequest, response: QueryResponse) -> None: ...


class RagOrchestrator(Protocol):
    def answer(self, request: QueryRequest) -> QueryResponse: ...
