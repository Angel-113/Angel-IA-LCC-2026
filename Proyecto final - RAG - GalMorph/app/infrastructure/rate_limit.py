"""Process-local admission control and bounded quota retries for both models."""
import logging
import math
import random
import re
from collections import deque
from threading import Lock
from time import monotonic, sleep

from app.application.quota import QuotaNotice

logger = logging.getLogger("uvicorn.error.galmorph.rate_limit")


def estimate_tokens(text: str) -> int:
    """Conservative heuristic for scientific text, not Google's tokenizer."""
    return max(1, math.ceil(len(text.encode('utf-8')) / 3), 2 * len(text.split()))


class EmbeddingRateLimiter:
    def __init__(self, rpm: int, tpm: int, *, clock=monotonic, wait=sleep):
        if rpm < 1 or tpm < 1:
            raise ValueError('Embedding rate limits must be positive.')
        self.rpm, self.tpm = rpm, tpm
        self._clock, self._wait = clock, wait
        self._lock = Lock()
        self._events = deque()
        self._next_start = 0.0
        self._blocked_until = 0.0
        self._denial = None
        self._denied_until = 0.0

    def acquire(self, inputs: int, tokens: int) -> None:
        if not 1 <= inputs <= self.rpm or not 1 <= tokens <= self.tpm:
            raise ValueError('Embedding batch exceeds the configured minute budget.')
        while True:
            with self._lock:
                now = self._clock()
                if self._denial is not None and now < self._denied_until:
                    raise QuotaNotice(self._denial.operation, self._denial.kind,
                                      math.ceil(self._denied_until - now))
                while self._events and self._events[0][0] <= now - 60:
                    self._events.popleft()
                delay = max(0.0, self._next_start - now, self._blocked_until - now)
                if (sum(x[1] for x in self._events) + inputs > self.rpm
                        or sum(x[2] for x in self._events) + tokens > self.tpm):
                    delay = max(delay, self._events[0][0] + 60 - now)
                if delay <= 0:
                    self._events.append((now, inputs, tokens))
                    # Smooth starts instead of exhausting the budget in a burst.
                    self._next_start = now + 60 * max(inputs / self.rpm, tokens / self.tpm)
                    return
            logger.info("Rate limiter waiting %.1fs (inputs=%d, estimated_tokens=%d)", delay, inputs, tokens)
            self._wait(delay)

    def defer(self, seconds: float) -> None:
        """Share a provider cooldown with all ingestion and query threads."""
        with self._lock:
            self._blocked_until = max(self._blocked_until, self._clock() + seconds)


    def deny(self, notice: QuotaNotice, seconds: float) -> None:
        """Fail fast on later requests during a known extended provider cooldown."""
        with self._lock:
            until = self._clock() + seconds
            if until >= self._denied_until:
                self._denial, self._denied_until = notice, until


def _objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _objects(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _objects(child)


def quota_metadata(error: Exception) -> tuple[str, str, str]:
    """Extract only safe quota identifiers and numeric limits, never raw payloads."""
    for obj in _objects(getattr(error, 'details', None)):
        qid = str(obj.get('quotaId', obj.get('quota_id', '')))
        metric = str(obj.get('quotaMetric', obj.get('quota_metric', '')))
        value = str(obj.get('quotaValue', obj.get('quota_value', '')))
        if not (qid or metric or value):
            continue
        return (
            qid if re.fullmatch(r'[A-Za-z0-9_-]{1,160}', qid) else 'unknown',
            metric if re.fullmatch(r'generativelanguage\.googleapis\.com/[a-zA-Z0-9_]{1,120}', metric) else 'unknown',
            value if re.fullmatch(r'[0-9]{1,15}', value) else 'unknown',
        )
    return 'unknown', 'unknown', 'unknown'


def quota_hint(error: Exception) -> tuple[bool, float]:
    """Return (known daily/zero quota, retry delay). Never log provider payloads."""
    daily = False
    delay = 0.0
    for obj in _objects(getattr(error, 'details', None)):
        for key in ('quotaId', 'quota_id', 'quotaMetric', 'quota_metric', 'quotaLimit', 'quota_limit'):
            value = re.sub(r'[^a-z0-9]', '', str(obj.get(key, '')).lower())
            daily |= 'perday' in value or 'daily' in value
        for key in ('quotaValue', 'quota_value'):
            daily |= key in obj and str(obj[key]) == '0'
        for key in ('retryDelay', 'retry_delay'):
            raw = obj.get(key)
            try:
                if isinstance(raw, dict):
                    seconds = float(raw.get('seconds', 0)) + float(raw.get('nanos', 0)) / 1e9
                else:
                    seconds = float(str(raw).removesuffix('s'))
                if math.isfinite(seconds):
                    delay = max(delay, seconds)
            except (ValueError, TypeError):
                pass
    response = getattr(error, 'response', None)
    headers = getattr(response, 'headers', {}) or {}
    try:
        seconds = float(headers.get('Retry-After', headers.get('retry-after', '0')))
        if math.isfinite(seconds):
            delay = max(delay, seconds)
    except (ValueError, TypeError):
        pass
    return daily, delay


def call_embedding(fn, limiter, inputs, tokens, *, quota_error, max_retries,
                   base_delay, max_delay, jitter=random.uniform, operation='embedding',
                   before_attempt=None):
    """Retry only the failed call; count every attempt locally."""
    for attempt in range(max_retries + 1):
        limiter.acquire(inputs, tokens)
        if before_attempt is not None:
            before_attempt()
        try:
            return fn()
        except quota_error as exc:
            daily, hint = quota_hint(exc.__cause__ or exc)
            if isinstance(exc, QuotaNotice):
                daily = exc.kind in ('daily', 'zero')
                hint = max(hint, exc.retry_after)
            if daily:
                if isinstance(exc, QuotaNotice) and hint > 0:
                    limiter.deny(exc, hint)
                logger.warning('%s daily/zero quota unavailable; not retrying.', operation)
                raise
            delay = max(hint, min(max_delay, base_delay * 2 ** attempt + jitter(0, 1)))
            # Don't retry earlier than a provider hint, even if beyond our budget.
            if delay <= max_delay:
                limiter.defer(delay)
            elif isinstance(exc, QuotaNotice):
                limiter.deny(exc, delay)
            if attempt == max_retries or delay > max_delay:
                logger.warning('%s quota retries exhausted or provider delay exceeds retry budget.', operation)
                if isinstance(exc, QuotaNotice):
                    raise QuotaNotice(exc.operation, exc.kind, math.ceil(delay)) from (exc.__cause__ or exc)
                raise
            logger.warning('%s rate limited; retry %d/%d after at least %.1fs.',
                           operation, attempt + 1, max_retries, delay)
