"""Minimal single-pass RAG application service, without caching or SQL."""
from datetime import UTC, datetime
from math import isfinite
from time import perf_counter

from app.application.errors import InvalidResult
from app.domain.validator import MARKER
from contracts.backend_ports import (
    Context,
    ConversationRepository,
    Generator,
    ResponseValidator,
    Retriever,
)
from contracts.schemas import Citation, QueryMetrics, QueryRequest, QueryResponse, Turn


class Orchestrator:
    def __init__(self, retriever: Retriever, generator: Generator,
                 validator: ResponseValidator, repository: ConversationRepository,
                 min_similarity: float, context_chars: int):
        self.retriever = retriever
        self.generator = generator
        self.validator = validator
        self.repository = repository
        self.min_similarity = min_similarity
        self.context_chars = context_chars

    def answer(self, request: QueryRequest) -> QueryResponse:
        start = perf_counter()
        retrieval = self.retriever.retrieve(request.question, request.top_k)
        selected = []
        used_chars = 0
        for evidence in retrieval.evidence:
            if not isfinite(evidence.distance) or not -0.00001 <= evidence.distance <= 2.00001:
                raise InvalidResult("Invalid cosine distance.")
            if 1 - evidence.distance < self.min_similarity:
                continue
            size = len(evidence.chunk.text)
            if size and used_chars + size <= self.context_chars:
                selected.append(evidence)
                used_chars += size

        answer = "No tengo evidencia suficiente en el corpus para responder esta pregunta."
        citations = []
        status = "abstained"
        reason = "insufficient_evidence"
        if selected:
            context = Context(request.question, request.question, tuple(selected))
            draft = self.generator.generate(context)
            validation = self.validator.validate(draft, context)
            if validation.accepted and validation.answer and not draft.insufficient_evidence:
                # Context references may be sparse (e.g. [2], [5]). The wire
                # schema requires consecutive numbers. Renumber both together.
                old_numbers = tuple(dict.fromkeys(int(n) for n in MARKER.findall(validation.answer)))
                if (not old_numbers or set(old_numbers) != set(validation.cited_numbers)
                        or any(n < 1 or n > len(selected) for n in old_numbers)):
                    raise InvalidResult("Validator returned inconsistent references.")
                mapping = {old: new for new, old in enumerate(old_numbers, 1)}
                answer = MARKER.sub(lambda m: f"[{mapping[int(m.group(1))]}]", validation.answer)
                for old in old_numbers:
                    evidence = context.evidence[old - 1]
                    chunk = evidence.chunk
                    citations.append(Citation(
                        number=mapping[old], document_id=chunk.document_id,
                        chunk_id=chunk.chunk_id, filename=chunk.filename,
                        page=chunk.page, excerpt=chunk.text,
                        score=max(-1.0, min(1.0, 1 - evidence.distance)),
                    ))
                status, reason = "answered", None
        response = QueryResponse(
            conversation_id=request.conversation_id,
            turn=Turn(
                request_id=request.request_id, question=request.question,
                answer=answer, status=status, reason=reason, citations=citations,
                metrics=QueryMetrics(
                    latency_ms=int((perf_counter() - start) * 1000),
                    retrieved_chunks=len(retrieval.evidence), retrieval_attempts=1,
                ),
                created_at=datetime.now(UTC),
            ),
        )
        # Conversation history only: no cached-response lookup or reuse.
        self.repository.commit(request, response)
        return response
