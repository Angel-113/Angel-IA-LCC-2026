"""Single-process, persistent daily accounting of attempted embedding inputs."""
import json
import logging
import math
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from zoneinfo import ZoneInfo

from app.application.errors import StorageUnavailable
from app.application.quota import QuotaNotice

PACIFIC = ZoneInfo('America/Los_Angeles')
logger = logging.getLogger('uvicorn.error.galmorph.budget')


def seconds_until_reset(now=None):
    now = (now or datetime.now(UTC)).astimezone(PACIFIC)
    tomorrow = (now + timedelta(days=1)).date()
    midnight = datetime.combine(tomorrow, datetime.min.time(), tzinfo=PACIFIC)
    return max(1, math.ceil(midnight.timestamp() - now.timestamp()))


class DailyEmbeddingBudget:
    def __init__(self, path: Path, total: int, query_reserve: int, *, clock=None):
        if not 0 <= query_reserve < total:
            raise ValueError('Invalid daily embedding budget.')
        self.path, self.total, self.query_reserve = Path(path), total, query_reserve
        self.clock = clock or (lambda: datetime.now(UTC))
        self.lock = Lock()

    def _read(self, day):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return 0
        except (OSError, ValueError) as exc:
            raise StorageUnavailable('Unable to read embedding quota ledger.') from exc
        if (not isinstance(data, dict) or not isinstance(data.get('day'), str)
                or type(data.get('used')) is not int or data['used'] < 0):
            raise StorageUnavailable('Invalid embedding quota ledger.')
        return data['used'] if data['day'] == day else 0

    def _check(self, count, query, now, used):
        if count < 1:
            raise ValueError('Input count must be positive.')
        ceiling = self.total if query else self.total - self.query_reserve
        if used + count > ceiling:
            raise QuotaNotice('embedding', 'local_daily' if query else 'reserve',
                              seconds_until_reset(now))

    def preflight(self, count, *, query=False):
        """Reject a document before spending quota if it cannot fit now.

        This is advisory, not a reservation: competing work or retries may consume
        quota subsequently. Each actual attempt is checked again atomically.
        """
        with self.lock:
            now = self.clock()
            day = now.astimezone(PACIFIC).date().isoformat()
            self._check(count, query, now, self._read(day))

    def charge(self, count, *, query):
        with self.lock:
            now = self.clock()
            day = now.astimezone(PACIFIC).date().isoformat()
            used = self._read(day)
            self._check(count, query, now, used)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(self.path.suffix + '.tmp')
                with tmp.open('w', encoding='utf-8') as file:
                    json.dump({'day': day, 'used': used + count}, file)
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(tmp, self.path)
            except OSError as exc:
                raise StorageUnavailable('Unable to write embedding quota ledger.') from exc
            logger.info('Embedding daily local budget: %d/%d attempted inputs', used + count, self.total)
