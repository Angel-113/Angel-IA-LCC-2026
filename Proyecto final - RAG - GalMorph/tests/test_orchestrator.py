from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.application.errors import QuotaExceeded
from app.application.orchestrator import Orchestrator
from app.domain.validator import CitationValidator
from app.infrastructure.memory_repository import MemoryConversationRepository
from contracts.backend_ports import Chunk, Draft, Evidence, RetrievalResult
from contracts.schemas import QueryRequest


@pytest.fixture
def setup():
    req = QueryRequest(conversation_id=uuid4(), request_id=uuid4(), question="¿Qué es una galaxia?")
    doc = uuid4()
    hits = [Evidence(Chunk(f"c{i}", doc, "test.pdf", "C1", f"Evidencia {i}", i), .1 * i)
            for i in (1, 2, 3)]
    retriever, generator = Mock(), Mock()
    retriever.retrieve.return_value = RetrievalResult(req.question, [1.0], hits)
    generator.generate.return_value = Draft("Respuesta [3] y [1]. [3]")
    repo = MemoryConversationRepository()
    orchestrator = Orchestrator(retriever, generator, CitationValidator(), repo, .5, 1000)
    return req, orchestrator, generator, retriever, repo


def test_sparse_citations_renumbered(setup):
    req, orch, generator, retriever, repo = setup
    result = orch.answer(req)
    assert result.turn.status == "answered"
    assert result.turn.answer == "Respuesta [1] y [2]. [1]"
    assert [c.chunk_id for c in result.turn.citations] == ["c3", "c1"]
    assert result.turn.citations[0].score == pytest.approx(.7)
    assert repo.get(req.conversation_id).turns == [result.turn]
    retriever.retrieve.assert_called_once_with(req.question, req.top_k)


def test_empty_retrieval(setup):
    req, orch, generator, retriever, repo = setup
    retriever.retrieve.return_value = RetrievalResult(req.question, [1.0], [])
    result = orch.answer(req)
    assert result.turn.status == "abstained"
    assert result.turn.reason == "insufficient_evidence"
    generator.generate.assert_not_called()


def test_distance_rejection(setup):
    req, orch, generator, retriever, _ = setup
    r = retriever.retrieve.return_value
    retriever.retrieve.return_value = RetrievalResult(r.query, r.vector, [Evidence(r.evidence[0].chunk, .9)])
    assert orch.answer(req).turn.status == "abstained"
    generator.generate.assert_not_called()


@pytest.mark.parametrize("draft", [Draft("Sin referencia"), Draft("Inventado [99]"), Draft("No sé", True)])
def test_abstention(setup, draft):
    req, orch, generator, _, _ = setup
    generator.generate.return_value = draft
    result = orch.answer(req)
    assert result.turn.status == "abstained" and not result.turn.citations


def test_failure_is_not_abstention(setup):
    req, orch, generator, _, repo = setup
    generator.generate.side_effect = QuotaExceeded()
    with pytest.raises(QuotaExceeded):
        orch.answer(req)
    assert repo.get(req.conversation_id) is None


def test_no_cached_answer(setup):
    req, orch, generator, _, _ = setup
    orch.answer(req)
    orch.answer(req)
    assert generator.generate.call_count == 2
