"""Transport-independent errors raised by application/infrastructure code."""


class ApplicationError(Exception):
    pass


class NotConfigured(ApplicationError):
    pass


class QuotaExceeded(ApplicationError):
    pass


class ModelServiceFailed(ApplicationError):
    pass


class StorageUnavailable(ApplicationError):
    pass


class ProcessingTimeout(ApplicationError):
    pass


class InvalidDocument(ApplicationError):
    pass


class RequestConflict(ApplicationError):
    pass


class InvalidResult(ApplicationError):
    pass
