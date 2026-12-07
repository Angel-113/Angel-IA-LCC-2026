from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.dependencies import build_services
from app.application.errors import InvalidDocument, QuotaExceeded, RequestConflict
from app.dependencies import Services
from app.main import app, create_app
from contracts.schemas import (
    Citation,
    ConversationDetail,
    ConversationList,
    DocumentList,
    DocumentSummary,
    QueryRequest,
    QueryResponse,
    Turn,
    UploadResponse,
)


@pytest.fixture
def services():
    orchestrator, ingestion, repository = Mock(), Mock(), Mock()
    repository.list.return_value = ConversationList(items=[])
    ingestion.list_documents.return_value = DocumentList(items=[], total=0)
    repository.get.return_value = None

    def answer(request):
        return QueryResponse(
            conversation_id=request.conversation_id,
            turn=Turn(
                request_id=request.request_id,
                question=request.question,
                answer="No tengo evidencia suficiente.",
                status="abstained",
                reason="insufficient_evidence",
                created_at=datetime.now(UTC),
            ),
        )

    orchestrator.answer.side_effect = answer
    return Services(orchestrator, ingestion, repository, check_ready=lambda: True)


@pytest.fixture
def client(services):
    with TestClient(create_app(services), raise_server_exceptions=False) as c:
        yield c


def payload():
    return dict(
        conversation_id=str(uuid4()),
        request_id=str(uuid4()),
        question="¿Qué es una galaxia?",
        top_k=5,
    )


def test_public_query(client, services):
    r = client.post("/query", json={"question": "  ¿Qué es una galaxia?  "})
    assert r.status_code == 200
    assert r.json()["abstained"] is True
    request = services.orchestrator.answer.call_args.args[0]
    assert type(request) is QueryRequest
    assert request.question == "¿Qué es una galaxia?" and request.top_k == 5
    assert str(request.request_id) == r.json()["request_id"]


def test_versioned_query(client, services):
    p = payload()
    r = client.post("/api/v1/query", json=p)
    assert r.status_code == 200
    assert r.json()["turn"]["request_id"] == p["request_id"]
    assert services.orchestrator.answer.call_args.args[
        0
    ] == QueryRequest.model_validate(p)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": " "},
        {"question": "a" * 4001},
        {"question": "x", "top_k": 0},
        {"question": "x", "top_k": 21},
        {"question": "x", "request_id": "bad"},
        {"question": "x", "unexpected": True},
    ],
)
def test_invalid_query(client, services, body):
    r = client.post("/query", json=body)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "validation_error"
    services.orchestrator.answer.assert_not_called()


def test_versioned_requires_ids(client, services):
    assert client.post("/api/v1/query", json={"question": "x"}).status_code == 422
    services.orchestrator.answer.assert_not_called()


@pytest.mark.parametrize("route", ["/query", "/api/v1/query"])
def test_grounded_response(client, services, route):
    def answer(req):
        return QueryResponse(
            conversation_id=req.conversation_id,
            turn=Turn(
                request_id=req.request_id,
                question=req.question,
                answer="Respuesta de prueba. [1]",
                status="answered",
                created_at=datetime.now(UTC),
                citations=[
                    Citation(
                        number=1,
                        document_id=uuid4(),
                        chunk_id="chunk-1",
                        filename="test.txt",
                        excerpt="Synthetic evidence",
                        score=0.87,
                    )
                ],
            ),
        )

    services.orchestrator.answer.side_effect = answer
    r = client.post(route, json=payload())
    assert r.status_code == 200
    c = (
        r.json()["citations"][0]
        if route == "/query"
        else r.json()["turn"]["citations"][0]
    )
    assert c["score"] == 0.87
    if route == "/query":
        assert (
            c["source"] == "test.txt"
            and c["id"] == "chunk-1"
            and not r.json()["abstained"]
        )


def test_missing_score_is_not_an_abstention(client, services):
    def answer(req):
        return QueryResponse(
            conversation_id=req.conversation_id,
            turn=Turn(
                request_id=req.request_id,
                question=req.question,
                answer="Test. [1]",
                status="answered",
                created_at=datetime.now(UTC),
                citations=[
                    Citation(
                        number=1,
                        document_id=uuid4(),
                        chunk_id="chunk-1",
                        filename="test.txt",
                        excerpt="test",
                    )
                ],
            ),
        )

    services.orchestrator.answer.side_effect = answer
    r = client.post("/query", json=payload())
    assert r.status_code == 500 and r.json()["detail"]["code"] == "invalid_result"


@pytest.mark.parametrize(
    "exc,status,code",
    [
        (QuotaExceeded, 429, "quota_exceeded"),
        (RequestConflict, 409, "request_conflict"),
        (RuntimeError, 500, "internal_error"),
    ],
)
def test_error_mapping(client, services, exc, status, code):
    services.orchestrator.answer.side_effect = exc("private details")
    r = client.post("/query", json=payload())
    assert r.status_code == status and r.json()["detail"]["code"] == code
    assert "private details" not in r.text


def test_out_of_domain(client, services):
    original = services.orchestrator.answer.side_effect

    def answer(req):
        response = original(req)
        response.turn.reason = "out_of_domain"
        return response

    services.orchestrator.answer.side_effect = answer
    r = client.post("/query", json=payload())
    assert r.status_code == 200 and r.json()["reason"] == "out_of_domain"


@pytest.mark.parametrize(
    "route,status",
    [
        ("/ingest", "indexed"),
        ("/ingest", "duplicate"),
        ("/api/v1/documents", "indexed"),
    ],
)
def test_upload(client, services, route, status):
    paths = []

    def index(source):
        paths.append(source.path)
        assert source.filename == "test.txt" and source.category == "C2"
        assert source.path.read_bytes() == b"test content"
        return UploadResponse(
            status=status,
            document=DocumentSummary(
                document_id=uuid4(),
                filename=source.filename,
                category=source.category,
                chunk_count=3,
                indexed_at=datetime.now(UTC),
            ),
        )

    services.ingestion.index.side_effect = index
    r = client.post(
        route,
        files={"file": ("../../test.txt", b"test content", "text/plain")},
        data={"category": "C2"},
    )
    assert r.status_code == 200 and not paths[0].exists()
    if route == "/ingest":
        assert r.json()["documents_indexed"] == int(status == "indexed")
        assert r.json()["chunks_indexed"] == (3 if status == "indexed" else 0)


@pytest.mark.parametrize(
    "name,content,status",
    [("a.exe", b"test", 415), ("a.txt", b"", 400), ("a.txt", b"x" * 33, 413)],
)
def test_bad_upload(client, services, monkeypatch, name, content, status):
    monkeypatch.setattr("app.api.documents.MAX_UPLOAD_BYTES", 32)
    r = client.post("/ingest", files={"file": (name, content)})
    assert r.status_code == status
    services.ingestion.index.assert_not_called()


def test_upload_invalid_category(client, services):
    r = client.post("/ingest", files={"file": ("a.txt", b"x")}, data={"category": "C6"})
    assert r.status_code == 422
    services.ingestion.index.assert_not_called()


def test_staging_cleaned_on_error(client, services):
    paths = []

    def index(source):
        paths.append(source.path)
        raise InvalidDocument()

    services.ingestion.index.side_effect = index
    r = client.post("/ingest", files={"file": ("test.pdf", b"bad pdf")})
    assert r.status_code == 422 and not paths[0].exists()


def test_catalogs(client, services):
    assert client.get("/api/v1/documents?limit=10").json() == {"items": [], "total": 0}
    services.ingestion.list_documents.assert_called_once_with(10)
    assert client.get("/api/v1/conversations?limit=7").json() == {"items": []}
    services.repository.list.assert_called_once_with(7)
    cid = uuid4()
    assert client.get(f"/api/v1/conversations/{cid}").status_code == 404
    services.repository.get.return_value = ConversationDetail(
        conversation_id=cid, turns=[]
    )
    assert client.get(f"/api/v1/conversations/{cid}").json()["conversation_id"] == str(
        cid
    )
    assert client.get("/api/v1/documents?limit=51").status_code == 422


def test_health_and_openapi(client):
    assert client.get("/health").json() == {"status": "ok", "configured": True}
    assert client.get("/ready").status_code == 200
    routes = client.get("/openapi.json").json()["paths"]
    assert {
        "/health",
        "/query",
        "/ingest",
        "/api/v1/query",
        "/api/v1/documents",
    } <= routes.keys()


def test_unconfigured(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    services = build_services()
    with TestClient(create_app(services)) as client:
        assert client.get("/health").json() == {
            "status": "ok",
            "configured": False,
        }

        assert client.get("/ready").status_code == 503

        assert client.post("/query", json={"question": "x"}).status_code == 503
