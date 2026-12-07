"""Parse, segment, embed and persist uploaded PDF/Markdown/text documents."""
import logging
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pypdf import PdfReader

from app.application.errors import InvalidDocument, StorageUnavailable
from contracts.backend_ports import Chunk, DocumentSource, Section
from contracts.schemas import DocumentSummary, UploadResponse

logger = logging.getLogger(__name__)


def parse(source: DocumentSource) -> list[Section]:
    try:
        if Path(source.filename).suffix.lower() == ".pdf":
            reader = PdfReader(source.path)
            sections = [Section(page.extract_text() or "", i) for i, page in enumerate(reader.pages, 1)]
        elif Path(source.filename).suffix.lower() in {".txt", ".md"}:
            sections = [Section(source.path.read_text(encoding="utf-8-sig"), None)]
        else:
            raise InvalidDocument("Unsupported format.")
    except InvalidDocument:
        raise
    except Exception as exc:
        raise InvalidDocument("Unable to extract document text.") from exc
    return sections


def split(document_id, source, sections, size, overlap):
    chunks = []
    for section in sections:
        words = section.text.split()
        for i in range(0, len(words), size - overlap):
            text = " ".join(words[i:i + size])
            if text:
                chunks.append(Chunk(f"{document_id}:{len(chunks)}", document_id,
                                  source.filename, source.category, text, section.page))
            if i + size >= len(words):
                break
    return chunks


class IngestionService:
    def __init__(self, embedder, store, chunk_words, chunk_overlap):
        self.embedder, self.store = embedder, store
        self.chunk_words, self.chunk_overlap = chunk_words, chunk_overlap

    def index(self, source: DocumentSource):
        doc_id = uuid4()
        chunks = split(doc_id, source, parse(source), self.chunk_words, self.chunk_overlap)
        if not chunks:
            raise InvalidDocument("No extractable text (OCR is not implemented).")
        vectors = self.embedder.embed_documents([c.text for c in chunks])
        try:
            self.store.upsert(chunks, vectors)
        except StorageUnavailable:
            # Remove partial records if the store wrote anything before failing.
            try:
                self.store.delete_document(doc_id)
            except StorageUnavailable:
                logger.warning("Unable to remove a partially indexed document.")
            raise
        return UploadResponse(status="indexed", document=DocumentSummary(
            document_id=doc_id, filename=source.filename, category=source.category,
            chunk_count=len(chunks), indexed_at=datetime.now(UTC)))

    def list_documents(self, limit: int):
        return self.store.list_documents(limit)
