"""Regression tests for quota protection and citation integrity (no live API)."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.errors import register_error_handlers
from app.application.errors import QuotaExceeded, StorageUnavailable
from app.application.orchestrator import Orchestrator
from app.application.quota import QuotaNotice
from app.domain.validator import CitationValidator
from app.infrastructure.daily_budget import DailyEmbeddingBudget, seconds_until_reset
from app.infrastructure.memory_repository import MemoryConversationRepository
from app.infrastructure.rate_limit import (
    EmbeddingRateLimiter,
    call_embedding,
    quota_hint,
    quota_metadata,
)
from contracts.backend_ports import Chunk, Context, Draft, Evidence, RetrievalResult
from contracts.schemas import QueryRequest


@pytest.fixture
def context():
    doc = uuid4()
    return Context('Pregunta', 'Pregunta', tuple(
        Evidence(Chunk(f'c{i}', doc, 'paper.pdf', 'C1', f'Evidencia {i}', i), .1)
        for i in range(1, 6)
    ))


@pytest.mark.parametrize('raw,normalized,numbers', [
    ('Texto [4, 5] y [1, 4].', 'Texto [4][5] y [1][4].', (4, 5, 1)),
    ('Texto [ 2 ] y [3–5].', 'Texto [2] y [3][4][5].', (2, 3, 4, 5)),
    ('Texto [1, 3-4] [1].', 'Texto [1][3][4] [1].', (1, 3, 4)),
])
def test_normalization(context, raw, normalized, numbers):
    result = CitationValidator().validate(Draft(raw), context)
    assert result.accepted and result.answer == normalized
    assert result.cited_numbers == numbers


@pytest.mark.parametrize('raw', ['Texto [1, 99].', 'Texto [1, 0].', 'Texto [1][5-2].',
                               'Texto [1] [2, foo].', 'Texto [1] [2,', 'Texto [1] [-1].',
                               'Texto [1] [2;3].', 'Texto [1] [1-99999999].'])
def test_reject_invalid_group(context, raw):
    assert not CitationValidator().validate(Draft(raw), context).accepted


def test_grouped_references_survive_wire_renumbering(context):
    req = QueryRequest(conversation_id=uuid4(), request_id=uuid4(), question='Pregunta')
    retriever, generator = Mock(), Mock()
    retriever.retrieve.return_value = RetrievalResult(req.question, [1.0], context.evidence)
    generator.generate.return_value = Draft('Texto [4, 5] y [1, 4].')
    result = Orchestrator(retriever, generator, CitationValidator(),
                          MemoryConversationRepository(), .5, 1000).answer(req)
    assert result.turn.answer == 'Texto [1][2] y [3][1].'
    assert [c.chunk_id for c in result.turn.citations] == ['c4', 'c5', 'c1']


def test_daily_budget_reserves_capacity_and_survives_restart(tmp_path):
    path = tmp_path / 'quota.json'
    clock = lambda: datetime(2026, 12, 7, 7, 0, tzinfo=UTC)
    b = DailyEmbeddingBudget(path, 10, 3, clock=clock)
    b.charge(7, query=False)
    restarted = DailyEmbeddingBudget(path, 10, 3, clock=clock)
    with pytest.raises(QuotaNotice) as e:
        restarted.preflight(1)
    assert e.value.kind == 'reserve' and e.value.retry_after == 3600
    restarted.charge(3, query=True)
    with pytest.raises(QuotaNotice) as e:
        restarted.charge(1, query=True)
    assert e.value.kind == 'local_daily'


def test_daily_budget_rollover_pacific_midnight(tmp_path):
    now = [datetime(2026, 12, 7, 7, 59, tzinfo=UTC)]
    b = DailyEmbeddingBudget(tmp_path/'quota.json', 10, 3, clock=lambda: now[0])
    b.charge(10, query=True)
    assert seconds_until_reset(now[0]) == 60
    now[0] = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)
    b.charge(7, query=False)
    b.charge(3, query=True)


def test_invalid_ledger_fails_closed(tmp_path):
    p = tmp_path/'quota.json'
    p.write_text('not json')
    b = DailyEmbeddingBudget(p, 10, 3)
    with pytest.raises(StorageUnavailable):
        b.charge(1, query=True)


def test_document_preflight_does_not_spend(tmp_path):
    p = tmp_path/'quota.json'
    b = DailyEmbeddingBudget(p, 10, 3)
    with pytest.raises(QuotaNotice):
        b.preflight(8)
    assert not p.exists()
    b.preflight(7)
    assert not p.exists()


def test_confirmed_google_daily_payload():
    exc = SimpleNamespace(details={'error': {'details': [
        {'@type': 'type.googleapis.com/google.rpc.QuotaFailure', 'violations': [
            {'quotaId': 'EmbedContentRequestsPerDayPerUserPerProjectPerModel-FreeTier',
             'quotaValue': '1000'}]}, {'retryDelay': '2696s'}]}})
    assert quota_hint(exc) == (True, 2696)
    assert quota_metadata(exc) == ('EmbedContentRequestsPerDayPerUserPerProjectPerModel-FreeTier',
                                   'unknown', '1000')


def test_metadata_does_not_forward_raw_provider_content():
    exc = SimpleNamespace(details={'quotaId': 'projects/123/private',
                                   'quotaMetric': 'untrusted metric', 'quotaValue': 'secret'})
    assert quota_metadata(exc) == ('unknown', 'unknown', 'unknown')


def fake_limiter():
    now = [0.0]
    def wait(seconds):
        now[0] += seconds
    return now, EmbeddingRateLimiter(12, 200000, clock=lambda: now[0], wait=wait)


def invoke(fn, limiter, **kwargs):
    return call_embedding(fn, limiter, 1, 100, quota_error=QuotaExceeded,
                          max_retries=3, base_delay=5, max_delay=90,
                          jitter=lambda *_: 0, **kwargs)


def test_provider_daily_cooldown_fails_fast_until_expiry():
    now, limiter = fake_limiter()
    fn = Mock(side_effect=QuotaNotice('embedding', 'daily', 2696))
    with pytest.raises(QuotaNotice):
        invoke(fn, limiter)
    now[0] = 10
    with pytest.raises(QuotaNotice) as e:
        invoke(fn, limiter)
    assert e.value.retry_after == 2686 and fn.call_count == 1
    now[0] = 2696
    fn.side_effect = None
    fn.return_value = 'ok'
    assert invoke(fn, limiter) == 'ok'


def test_generation_retry_and_independent_model_budget():
    now, generation = fake_limiter()
    _, embedding = fake_limiter()
    starts = []
    def generate():
        starts.append(now[0])
        if len(starts) == 1:
            raise QuotaNotice('generation', 'temporary', 15)
        return 'ok'
    assert invoke(generate, generation, operation='generation') == 'ok'
    assert starts == [0, 15]
    embedding.acquire(1, 100)  # No shared generation cooldown.


def test_each_retry_charges_budget(tmp_path):
    _, limiter = fake_limiter()
    budget = DailyEmbeddingBudget(tmp_path/'quota.json', 2, 0)
    fn = Mock(side_effect=QuotaNotice('embedding', 'temporary', 1))
    with pytest.raises(QuotaNotice) as e:
        invoke(fn, limiter, before_attempt=lambda: budget.charge(1, query=True))
    assert e.value.kind == 'local_daily' and fn.call_count == 2


def test_api_exposes_safe_quota_message_and_header():
    app = FastAPI()
    register_error_handlers(app)
    @app.get('/quota')
    def quota():
        raise QuotaNotice('embedding', 'daily', 2696)
    @app.get('/legacy')
    def legacy():
        raise QuotaExceeded()
    with TestClient(app) as client:
        r = client.get('/quota')
        assert r.status_code == 429 and r.headers['Retry-After'] == '2696'
        assert r.json()['detail']['code'] == 'quota_exceeded'
        assert 'daily' in r.json()['detail']['message']
        assert client.get('/legacy').json()['detail']['message'] == 'AI service quota exhausted.'


def test_generator_adapter_uses_retry_policy():
    pytest.importorskip('google.genai')
    from app.infrastructure.google_ai import GeminiGenerator
    now, limiter = fake_limiter()
    fn = Mock(side_effect=[QuotaNotice('generation', 'temporary', 10),
        SimpleNamespace(text='{"answer":"Texto [1]", "insufficient_evidence":false}')])
    client = SimpleNamespace(models=SimpleNamespace(generate_content=fn))
    g = GeminiGenerator(client, 'test-model', limiter=limiter)
    draft = g.generate(Context('Pregunta', 'Pregunta', []))
    assert draft.answer == 'Texto [1]' and fn.call_count == 2 and now[0] == 10
