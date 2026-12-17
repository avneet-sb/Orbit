import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import build_user_identity
from app.db.models import Document, DocumentChunk, User
from app.db.seed import seed_baseline_data
from app.schemas.knowledge import KnowledgeDocumentCreateRequest
from app.services.knowledge import (
    create_knowledge_document,
    ingest_document_chunks,
    search_knowledge_chunks,
)
from app.services.ollama import OllamaProvider


def _fake_online_provider(dim: int = 768) -> OllamaProvider:
    """Deterministic fake OllamaProvider that maps keywords to orthogonal unit-ish vectors."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/embed":
            import json

            body = json.loads(request.content.decode("utf-8"))
            raw_input = body["input"]
            texts = [raw_input] if isinstance(raw_input, str) else raw_input
            embeddings: list[list[float]] = []
            for text in texts:
                vec = [0.0] * dim
                lower = text.lower()
                if "pgvector" in lower or "architecture" in lower:
                    vec[0] = 1.0
                if "compensation" in lower or "salary" in lower or "equity" in lower:
                    vec[1] = 1.0
                if "break-glass" in lower or "privileged" in lower:
                    vec[2] = 1.0
                if "remote" in lower or "stipend" in lower:
                    vec[3] = 1.0
                if sum(vec) == 0.0:
                    vec[4] = 1.0
                embeddings.append(vec)
            return httpx.Response(200, json={"model": "embeddinggemma", "embeddings": embeddings})
        return httpx.Response(404, json={"error": "not found"})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://ollama.local:11434")
    return OllamaProvider(
        base_url="http://ollama.local:11434",
        chat_model="gemma4:12b-mlx",
        embedding_model="embeddinggemma",
        client=client,
    )


def _offline_provider() -> OllamaProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://ollama.local:11434")
    return OllamaProvider(
        base_url="http://ollama.local:11434",
        chat_model="gemma4:12b-mlx",
        embedding_model="embeddinggemma",
        client=client,
    )


def test_ingest_document_chunks_stores_embeddings_and_handles_offline(db_session: Session) -> None:
    seed_baseline_data(db_session)
    db_session.flush()

    eng_doc = db_session.scalar(select(Document).where(Document.slug == "eng-architecture-overview"))
    assert eng_doc is not None

    # Online ingestion stores pgvector embeddings and inherited metadata
    online = _fake_online_provider()
    chunks = ingest_document_chunks(db_session, eng_doc, provider=online)
    assert len(chunks) >= 1
    assert chunks[0].visibility == eng_doc.visibility
    assert chunks[0].department_id == eng_doc.department_id
    assert chunks[0].owner_user_id == eng_doc.owner_user_id
    assert chunks[0].embedding is not None
    assert len(chunks[0].embedding) == 768
    assert chunks[0].embedding_model == "embeddinggemma"

    # Offline ingestion gracefully stores chunks with embedding=None without failing
    offline = _offline_provider()
    offline_chunks = ingest_document_chunks(db_session, eng_doc, provider=offline)
    assert len(offline_chunks) >= 1
    assert offline_chunks[0].embedding is None
    assert offline_chunks[0].embedding_model is None


def test_create_document_succeeds_when_ollama_offline(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    seed_baseline_data(db_session)
    db_session.flush()

    elena = db_session.scalar(select(User).where(User.email == "elena.rostova@acme.test"))
    assert elena is not None
    identity = build_user_identity(db_session, elena)

    monkeypatch.setattr("app.services.knowledge.get_ollama_provider", _offline_provider)

    created = create_knowledge_document(
        db_session,
        payload=KnowledgeDocumentCreateRequest(
            title="Offline Ingestion Resilient Doc",
            category="engineering",
            visibility="DEPARTMENT",
            content="Engineering runbook content created while Ollama is offline.",
        ),
        identity=identity,
    )
    chunks = db_session.scalars(
        select(DocumentChunk).where(DocumentChunk.document_id == created.id)
    ).all()
    assert len(chunks) == 1
    assert chunks[0].embedding is None


def test_pre_retrieval_rbac_filtering_blocks_unauthorized_high_similarity_chunks(db_session: Session) -> None:
    seed_baseline_data(db_session)
    db_session.flush()

    online = _fake_online_provider()
    for slug in ("eng-architecture-overview", "hr-compensation-bands-2026", "it-privileged-access-policy", "remote-work-policy"):
        doc = db_session.scalar(select(Document).where(Document.slug == slug))
        assert doc is not None
        ingest_document_chunks(db_session, doc, provider=online)
    db_session.flush()

    # ENG Employee searches for "compensation salary equity" (exact match to HR_RESTRICTED doc vector[1]=1.0)
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    assert maya is not None
    maya_identity = build_user_identity(db_session, maya)

    res = search_knowledge_chunks(
        db_session,
        identity=maya_identity,
        query="compensation salary equity",
        limit=5,
        provider=online,
    )
    assert res.retrieval_mode == "vector"
    returned_slugs = {hit.slug for hit in res.hits}
    assert "hr-compensation-bands-2026" not in returned_slugs
    assert "it-privileged-access-policy" not in returned_slugs

    # HR Admin searching the same query DOES retrieve the HR_RESTRICTED chunk
    marcus = db_session.scalar(select(User).where(User.email == "marcus.chen@acme.test"))
    assert marcus is not None
    marcus_identity = build_user_identity(db_session, marcus)

    hr_res = search_knowledge_chunks(
        db_session,
        identity=marcus_identity,
        query="compensation salary equity",
        limit=5,
        provider=online,
    )
    assert hr_res.retrieval_mode == "vector"
    assert hr_res.hits[0].slug == "hr-compensation-bands-2026"


def test_search_knowledge_chunks_falls_back_to_keyword_when_ollama_offline(db_session: Session) -> None:
    seed_baseline_data(db_session)
    db_session.flush()

    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    assert maya is not None
    maya_identity = build_user_identity(db_session, maya)

    offline = _offline_provider()
    res = search_knowledge_chunks(
        db_session,
        identity=maya_identity,
        query="pgvector",
        limit=5,
        provider=offline,
    )
    assert res.retrieval_mode == "keyword_fallback"
    assert res.fallback_reason is not None
    assert len(res.hits) >= 1
    assert res.hits[0].slug == "eng-architecture-overview"

    # Keyword fallback still enforces RBAC
    hr_res = search_knowledge_chunks(
        db_session,
        identity=maya_identity,
        query="compensation",
        limit=5,
        provider=offline,
    )
    assert hr_res.retrieval_mode == "keyword_fallback"
    assert len(hr_res.hits) == 0
