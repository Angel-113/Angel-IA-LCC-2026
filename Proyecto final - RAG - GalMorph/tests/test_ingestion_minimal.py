from unittest.mock import Mock

import pytest

from app.application.errors import InvalidDocument
from app.application.ingestion import IngestionService
from contracts.backend_ports import DocumentSource


def test_ingest_text(tmp_path):
    path = tmp_path / "source.txt"
    path.write_text("uno dos tres cuatro cinco seis siete ocho", encoding="utf-8")
    embedder, store = Mock(), Mock()
    embedder.embed_documents.return_value = [[1.0], [2.0], [3.0]]
    engine = IngestionService(embedder, store, 4, 1)
    result = engine.index(DocumentSource(path, path.name, "C1"))
    assert result.document.chunk_count == 3
    chunks, vectors = store.upsert.call_args.args
    assert [c.text for c in chunks] == ["uno dos tres cuatro", "cuatro cinco seis siete", "siete ocho"]
    assert len(vectors) == len(chunks)


def test_empty_file(tmp_path):
    path = tmp_path / "empty.txt"
    path.write_text("  ")
    embedder = Mock()
    engine = IngestionService(embedder, Mock(), 4, 1)
    with pytest.raises(InvalidDocument):
        engine.index(DocumentSource(path, path.name, None))
    embedder.embed_documents.assert_not_called()
