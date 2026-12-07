"""Persistent cosine index; document catalog derived from chunk metadata."""
from datetime import UTC, datetime
from uuid import UUID

from app.application.errors import StorageUnavailable
from contracts.backend_ports import Chunk, Evidence
from contracts.schemas import DocumentList, DocumentSummary


class ChromaVectorStore:
    def __init__(self, collection):
        self.collection = collection

    def upsert(self, chunks, vectors):
        if len(chunks) != len(vectors) or not chunks:
            raise ValueError("Invalid chunk/vector batch.")
        now = datetime.now(UTC).isoformat()
        try:
            self.collection.upsert(
                ids=[c.chunk_id for c in chunks],
                documents=[c.text for c in chunks],
                embeddings=[list(v) for v in vectors],
                metadatas=[{"document_id": str(c.document_id), "filename": c.filename,
                            "category": c.category or "", "page": c.page or 0,
                            "indexed_at": now} for c in chunks],
            )
        except Exception as exc:
            raise StorageUnavailable() from exc

    def search(self, vector, top_k):
        try:
            count = self.collection.count()
            if count == 0:
                return []
            result = self.collection.query(query_embeddings=[list(vector)],
                         n_results=min(top_k, count), include=["documents", "metadatas", "distances"])
            evidence = []
            for cid, text, meta, distance in zip(result["ids"][0], result["documents"][0],
                                     result["metadatas"][0], result["distances"][0], strict=True):
                evidence.append(Evidence(Chunk(cid, UUID(meta["document_id"]), meta["filename"],
                                    meta["category"] or None, text, meta["page"] or None), float(distance)))
            return sorted(evidence, key=lambda item: item.distance)
        except Exception as exc:
            raise StorageUnavailable() from exc

    def delete_document(self, document_id):
        try:
            self.collection.delete(where={"document_id": str(document_id)})
        except Exception as exc:
            raise StorageUnavailable() from exc

    def list_documents(self, limit):
        try:
            data = self.collection.get(include=["metadatas"])
            docs = {}
            for m in data["metadatas"]:
                key = m["document_id"]
                if key not in docs:
                    docs[key] = DocumentSummary(document_id=UUID(key), filename=m["filename"],
                        category=m["category"] or None, chunk_count=1, indexed_at=m["indexed_at"])
                else:
                    docs[key].chunk_count += 1
            items = sorted(docs.values(), key=lambda d: d.indexed_at, reverse=True)
            return DocumentList(items=items[:limit], total=len(items))
        except Exception as exc:
            raise StorageUnavailable() from exc
