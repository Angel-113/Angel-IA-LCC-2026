"""Safe, transport-independent quota diagnostics."""
from app.application.errors import QuotaExceeded


class QuotaNotice(QuotaExceeded):
    def __init__(self, operation: str, kind: str, retry_after: int = 0):
        self.operation = operation
        self.kind = kind
        self.retry_after = max(0, retry_after)
        label = {'embedding': 'Embedding', 'generation': 'Generation'}[operation]
        explanation = {
            'daily': 'daily Google API quota exhausted.',
            'zero': 'Google API quota is zero for this model.',
            'temporary': 'Google API rate limit reached.',
            'reserve': 'local daily ingestion budget reached; remaining capacity is reserved for questions.',
            'local_daily': 'local daily embedding budget reached.',
        }[kind]
        message = f'{label}: {explanation}'
        if self.retry_after:
            message += f' Retry after approximately {self.retry_after} seconds.'
        super().__init__(message)
