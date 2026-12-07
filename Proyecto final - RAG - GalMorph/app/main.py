"""ASGI entry point: python -m uvicorn app.main:app --reload."""

from fastapi import FastAPI, Response

from app.api.conversations import create_conversation_router
from app.api.documents import create_document_router
from app.api.errors import register_error_handlers
from app.api.query import create_query_router
from app.dependencies import Services, build_services


def create_app(services: Services) -> FastAPI:
    app = FastAPI(title="GalMorph API", version="0.1.0")
    register_error_handlers(app)
    app.include_router(create_query_router(services.orchestrator))
    app.include_router(create_document_router(services.ingestion))
    app.include_router(create_conversation_router(services.repository))

    @app.get("/health", tags=["System"])
    def health():
        return {"status": "ok", "configured": services.configured}

    @app.get("/ready", tags=["System"])
    def ready(response: Response):
        # Unknown if no probe is provided. Do not report Chroma as healthy.
        ready_now = False
        if services.configured and services.check_ready is not None:
            try:
                ready_now = bool(services.check_ready())
            except Exception:
                ready_now = False
        if not ready_now:
            response.status_code = 503
        return {"ready": ready_now, "configured": services.configured}

    return app


app = create_app(build_services())
