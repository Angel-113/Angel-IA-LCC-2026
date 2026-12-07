"""Process-local embedding admission control and bounded quota retries."""
from collections import deque
import logging
import math
import random
import re
from threading import Lock
from time import monotonic, sleep

logger = logging.getLogger(__name__)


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

    def acquire(self, inputs: int, tokens: int) -> None:
        if not 1 <= inputs <= self.rpm or not 1 <= tokens <= self.tpm:
            raise ValueError('Embedding batch exceeds the configured minute budget.')
        while True:
            with self._lock:
                now = self._clock()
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
            self._wait(delay)

    def defer(self, seconds: float) -> None:
        """Share a provider cooldown with all ingestion and query threads."""
        with self._lock:
            self._blocked_until = max(self._blocked_until, self._clock() + seconds)


def _objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _objects(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _objects(child)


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
                   base_delay, max_delay, jitter=random.uniform):
    """Retry only the failed embedding batch; count every attempt locally."""
    for attempt in range(max_retries + 1):
        limiter.acquire(inputs, tokens)
        try:
            return fn()
        except quota_error as exc:
            daily, hint = quota_hint(exc.__cause__ or exc)
            if daily:
                logger.warning('Embedding quota unavailable for the day or set to zero; not retrying.')
                raise
            delay = max(hint, min(max_delay, base_delay * 2 ** attempt + jitter(0, 1)))
            # Don't retry earlier than a provider hint, even if beyond our budget.
            if delay <= max_delay:
                limiter.defer(delay)
            if attempt == max_retries or delay > max_delay:
                logger.warning('Embedding quota retries exhausted or provider delay exceeds retry budget.')
                raise
            logger.warning('Embedding rate limited; retry %d/%d after at least %.1fs.',
                           attempt + 1, max_retries, delay)
