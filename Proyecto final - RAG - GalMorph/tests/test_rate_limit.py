"""Deterministic offline tests; no credentials, provider calls or real sleeps."""
from types import SimpleNamespace

import pytest

from app.config import load_settings
from app.infrastructure.rate_limit import (
    EmbeddingRateLimiter,
    call_embedding,
    estimate_tokens,
    quota_hint,
)


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        assert seconds > 0
        self.sleeps.append(seconds)
        self.now += seconds


class QuotaError(Exception):
    pass


class ProviderError(Exception):
    def __init__(self, details=None, headers=None):
        self.details = details
        self.response = SimpleNamespace(headers=headers or {})


def denied(details=None, headers=None):
    try:
        raise ProviderError(details, headers)
    except ProviderError as exc:
        raise QuotaError() from exc


def make_limiter(rpm=80, tpm=24000):
    clock = FakeClock()
    return clock, EmbeddingRateLimiter(rpm, tpm, clock=clock.time, wait=clock.sleep)


def test_weighted_pacing_and_shared_query_budget():
    clock, limiter = make_limiter()
    limiter.acquire(16, 8000)
    assert clock.now == 0
    limiter.acquire(1, 20)
    assert clock.now == 20
    limiter.acquire(16, 8000)
    assert clock.now == pytest.approx(20.75)


@pytest.mark.parametrize('rpm,tpm,weights', [
    (80, 24000, [(16, 8000), (1, 50), (16, 8000), (16, 8000)] * 4),
    (10, 10000, [(1, 100), (9, 100), (5, 100)] * 4),
])
def test_rolling_minute_budget(rpm, tpm, weights):
    clock, limiter = make_limiter(rpm, tpm)
    events = []
    for inputs, tokens in weights:
        limiter.acquire(inputs, tokens)
        events.append((clock.now, inputs, tokens))
        active = [x for x in events if x[0] > clock.now - 60]
        assert sum(x[1] for x in active) <= rpm
        assert sum(x[2] for x in active) <= tpm


def test_oversized_batch_fails_without_waiting():
    clock, limiter = make_limiter()
    with pytest.raises(ValueError):
        limiter.acquire(81, 100)
    with pytest.raises(ValueError):
        limiter.acquire(1, 24001)
    assert not clock.sleeps


def test_quota_details_and_retry_after():
    error = ProviderError({'error': {'details': [
        {'@type': 'type.googleapis.com/google.rpc.QuotaFailure',
         'violations': [{'quotaId': 'EmbedContentRequestsPerDayPerProject'}]},
        {'retryDelay': '24.5s'},
    ]}}, {'Retry-After': '30'})
    assert quota_hint(error) == (True, 30)
    assert quota_hint(ProviderError({'retryDelay': {'seconds': 7, 'nanos': 500000000}})) == (False, 7.5)
    assert quota_hint(ProviderError({'quotaValue': '0'})) == (True, 0)


def retry(fn, limiter, retries=3, max_delay=90):
    return call_embedding(fn, limiter, 1, 10, quota_error=QuotaError,
                          max_retries=retries, base_delay=5, max_delay=max_delay,
                          jitter=lambda a, b: 0)


def test_transient_429_respects_provider_delay():
    clock, limiter = make_limiter()
    starts = []
    def fn():
        starts.append(clock.now)
        if len(starts) == 1:
            denied({'error': {'details': [{'retryDelay': '32s'}]}})
        return 'ok'
    assert retry(fn, limiter) == 'ok'
    assert starts == [0, 32]


def test_retry_exponential_and_bounded():
    clock, limiter = make_limiter()
    starts = []
    def fn():
        starts.append(clock.now)
        denied()
    with pytest.raises(QuotaError):
        retry(fn, limiter)
    assert starts == [0, 5, 15, 35]


@pytest.mark.parametrize('details', [
    {'violations': [{'quotaId': 'EmbedContentRequestsPerDayPerProject'}]},
    {'violations': [{'quotaValue': '0'}]},
    {'retryDelay': '3600s'},
])
def test_permanent_or_long_quota_error_fails_fast(details):
    clock, limiter = make_limiter()
    calls = []
    def fn():
        calls.append(clock.now)
        denied(details)
    with pytest.raises(QuotaError):
        retry(fn, limiter)
    assert calls == [0]
    assert not clock.sleeps


def test_non_quota_error_is_not_retried():
    clock, limiter = make_limiter()
    def fn():
        raise RuntimeError('invalid model')
    with pytest.raises(RuntimeError):
        retry(fn, limiter)
    assert not clock.sleeps


def test_cooldown_is_shared():
    clock, limiter = make_limiter()
    limiter.defer(12)
    limiter.acquire(1, 10)
    assert clock.now == 12


def test_token_estimate():
    assert estimate_tokens('a b c') >= 6
    assert estimate_tokens('αβγ') >= 2
    assert estimate_tokens('') == 1


@pytest.mark.parametrize('key,value', [
    ('GALMORPH_EMBEDDING_RPM', '0'),
    ('GALMORPH_EMBEDDING_TPM', '-1'),
    ('GALMORPH_MAX_RETRIES', '9'),
    ('GALMORPH_RETRY_BASE_DELAY', 'nan'),
    ('GALMORPH_RETRY_MAX_DELAY', '0'),
])
def test_configuration_validation(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError):
        load_settings()


def test_adapter_splits_batches_and_reuses_budget():
    pytest.importorskip('google.genai')
    from app.infrastructure.google_ai import GoogleEmbedder
    clock, limiter = make_limiter(rpm=2, tpm=100)
    calls = []
    def embed_content(**kwargs):
        calls.append((clock.now, kwargs['contents']))
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[float(len(t)), 1.0])
                                           for t in kwargs['contents']])
    client = SimpleNamespace(models=SimpleNamespace(embed_content=embed_content))
    adapter = GoogleEmbedder(client, 'gemini-embedding-001', 16, limiter=limiter)
    assert adapter.embed_documents(['a', 'bb', 'ccc']) == [[1., 1.], [2., 1.], [3., 1.]]
    assert adapter.embed_query('dddd') == [4., 1.]
    assert calls == [(0., ['a', 'bb']), (60., ['ccc']), (90., ['dddd'])]


def test_adapter_only_retries_failed_batch():
    pytest.importorskip('google.genai')
    from app.application.errors import QuotaExceeded
    from app.infrastructure.google_ai import GoogleEmbedder
    clock, limiter = make_limiter()
    calls = []
    def embed_content(**kwargs):
        calls.append(list(kwargs['contents']))
        if len(calls) == 2:
            raise QuotaExceeded()
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[1., 2.])])
    client = SimpleNamespace(models=SimpleNamespace(embed_content=embed_content))
    adapter = GoogleEmbedder(client, 'gemini-embedding-001', 1, limiter=limiter)
    assert adapter.embed_documents(['one', 'two', 'three']) == [[1., 2.]] * 3
    assert calls == [['one'], ['two'], ['two'], ['three']]
