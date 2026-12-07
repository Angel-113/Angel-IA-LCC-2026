"""HTTP translation preserving the existing ErrorResponse envelope."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.application import errors as e
from app.application.quota import QuotaNotice
from contracts.schemas import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)
ERRORS = {
    e.NotConfigured: (503, 'not_configured', 'RAG services are not configured.'),
    e.QuotaExceeded: (429, 'quota_exceeded', 'AI service quota exhausted.'),
    e.ModelServiceFailed: (502, 'model_service_failed', 'AI service failed.'),
    e.StorageUnavailable: (503, 'storage_unavailable', 'Storage unavailable.'),
    e.ProcessingTimeout: (504, 'processing_timeout', 'Processing timed out.'),
    e.InvalidDocument: (422, 'invalid_document', 'Invalid document content.'),
    e.RequestConflict: (409, 'request_conflict', 'Request ID conflicts with an existing operation.'),
    e.InvalidResult: (500, 'invalid_result', 'Backend returned an invalid result.'),
}


def error_response(status: int, code: str, message: str, headers=None) -> JSONResponse:
    body = ErrorResponse(detail=ErrorDetail(code=code, message=message))
    return JSONResponse(status_code=status, content=body.model_dump(mode='json'), headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(e.ApplicationError)
    async def application_error(request: Request, exc: e.ApplicationError):
        status, code, message = next(
            (entry for cls, entry in ERRORS.items() if isinstance(exc, cls)),
            (500, 'internal_error', 'Internal application error.'),
        )
        if isinstance(exc, QuotaNotice):
            headers = {'Retry-After': str(exc.retry_after)} if exc.retry_after else None
            return error_response(status, code, str(exc), headers)
        if status >= 500:
            logger.warning('Application error: %s', code)
        return error_response(status, code, message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        fields = '; '.join('.'.join(map(str, err['loc'])) + ': ' + err['msg'] for err in exc.errors())
        return error_response(422, 'validation_error', fields or 'Invalid request.')

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        message = exc.detail if isinstance(exc.detail, str) else 'HTTP request failed.'
        return error_response(exc.status_code, f'http_{exc.status_code}', message, exc.headers)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.error('Unexpected API error: %s', type(exc).__name__)
        return error_response(500, 'internal_error', 'Internal application error.')
