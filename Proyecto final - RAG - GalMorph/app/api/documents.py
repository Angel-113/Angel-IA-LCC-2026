"""Multipart uploads; parsing and indexing belong to the ingestion engine."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from contracts.backend_ports import DocumentSource, IngestionEngine
from contracts.schemas import (
    ALLOWED_EXTENSIONS,
    LIST_LIMIT,
    MAX_UPLOAD_BYTES,
    Category,
    DocumentList,
    UploadResponse,
)

BUFFER_SIZE = 64 * 1024


class PublicUploadResponse(UploadResponse):
    documents_indexed: int
    chunks_indexed: int


def create_document_router(engine: IngestionEngine) -> APIRouter:
    router = APIRouter(tags=["Documents"])

    def stage_and_index(file: UploadFile, category: Category | None) -> UploadResponse:
        filename = Path((file.filename or "").replace("\\", "/")).name
        extension = Path(filename).suffix.lower()
        if "\x00" in filename or extension.lstrip(".") not in ALLOWED_EXTENSIONS:
            raise HTTPException(415, "Unsupported document format.")
        if file.size is not None and file.size > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Document exceeds 20 MiB.")
        with TemporaryDirectory(prefix="galmorph-") as directory:
            path = Path(directory) / ("upload" + extension)
            size = 0
            with path.open("wb") as output:
                while block := file.file.read(BUFFER_SIZE):
                    size += len(block)
                    if size > MAX_UPLOAD_BYTES:
                        raise HTTPException(413, "Document exceeds 20 MiB.")
                    output.write(block)
            if not size:
                raise HTTPException(400, "Document is empty.")
            # Engine must persist anything needed before returning.
            return engine.index(DocumentSource(path, filename, category))

    @router.post("/api/v1/documents", response_model=UploadResponse)
    def upload(
        file: Annotated[UploadFile, File()],
        category: Annotated[Category | None, Form()] = None,
    ) -> UploadResponse:
        return stage_and_index(file, category)

    @router.post("/ingest", response_model=PublicUploadResponse)
    def ingest(
        file: Annotated[UploadFile, File()],
        category: Annotated[Category | None, Form()] = None,
    ) -> PublicUploadResponse:
        result = stage_and_index(file, category)
        indexed = result.status == "indexed"
        return PublicUploadResponse(
            **result.model_dump(),
            documents_indexed=int(indexed),
            chunks_indexed=result.document.chunk_count if indexed else 0,
        )

    @router.get("/api/v1/documents", response_model=DocumentList)
    def documents(
        limit: int = Query(default=LIST_LIMIT, ge=1, le=LIST_LIMIT),
    ) -> DocumentList:
        return engine.list_documents(limit)

    return router
