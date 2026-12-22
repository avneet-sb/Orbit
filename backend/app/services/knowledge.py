import logging
import re
import uuid

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth.rbac import check_resource_access, has_permission
from app.db.models import Department, Document, DocumentChunk, User
from app.schemas.auth import DepartmentSummary, UserIdentityResponse
from app.schemas.knowledge import (
    DocumentOwnerRef,
    KnowledgeChunkHit,
    KnowledgeDocumentCreateRequest,
    KnowledgeDocumentDetail,
    KnowledgeDocumentListResponse,
    KnowledgeDocumentSummary,
    KnowledgeSearchResult,
)
from app.services.audit import record_audit_event
from app.services.ollama import OllamaError, OllamaProvider, get_ollama_provider

logger = logging.getLogger(__name__)

VALID_VISIBILITIES = frozenset(
    {"COMPANY", "DEPARTMENT", "HR_RESTRICTED", "IT_RESTRICTED", "ROLE_RESTRICTED"}
)
_VISIBILITY_ALIASES = {
    "HR_ONLY": "HR_RESTRICTED",
    "IT_ONLY": "IT_RESTRICTED",
}
_EXCERPT_MAX_CHARS = 180


class KnowledgeNotFoundError(Exception):
    """Raised when a requested Knowledge Base document does not exist."""


class KnowledgeForbiddenError(Exception):
    """Raised when a caller is not authorized to access or create a document."""


class KnowledgeValidationError(Exception):
    """Raised when Knowledge Base input fails validation."""


def normalize_visibility(raw: str) -> str:
    """Normalize visibility aliases (`HR_ONLY` -> `HR_RESTRICTED`, `IT_ONLY` -> `IT_RESTRICTED`)."""
    cleaned = raw.strip().upper()
    canonical = _VISIBILITY_ALIASES.get(cleaned, cleaned)
    if canonical not in VALID_VISIBILITIES:
        raise KnowledgeValidationError(
            f"Invalid visibility '{raw}'. Must be one of: {', '.join(sorted(VALID_VISIBILITIES))}."
        )
    return canonical


def _has_org_wide_kb_access(identity: UserIdentityResponse) -> bool:
    """Check org-wide administrative read access via permission (respects DENY overrides)."""
    return has_permission(identity, "admin.user:read:all")


def _writable_visibilities(identity: UserIdentityResponse) -> list[str]:
    """Return the list of visibility scopes this actor is allowed to author."""
    if not has_permission(identity, "kb.document:write:department"):
        return []
    scopes = ["COMPANY", "DEPARTMENT", "ROLE_RESTRICTED"]
    if has_permission(identity, "kb.document:read:hr"):
        scopes.append("HR_RESTRICTED")
    if has_permission(identity, "kb.document:read:it"):
        scopes.append("IT_RESTRICTED")
    return scopes


def _build_excerpt(content: str) -> str:
    collapsed = " ".join(content.split())
    if len(collapsed) <= _EXCERPT_MAX_CHARS:
        return collapsed
    return collapsed[: _EXCERPT_MAX_CHARS - 3].rstrip() + "..."


def _to_document_summary(doc: Document) -> KnowledgeDocumentSummary:
    return KnowledgeDocumentSummary(
        id=doc.id,
        slug=doc.slug,
        title=doc.title,
        category=doc.category,
        visibility=doc.visibility,
        department=(
            DepartmentSummary(
                id=doc.department.id,
                code=doc.department.code,
                name=doc.department.name,
            )
            if doc.department is not None
            else None
        ),
        owner=DocumentOwnerRef(
            id=doc.owner.id,
            full_name=doc.owner.full_name,
            email=doc.owner.email,
        ),
        version=doc.version,
        excerpt=_build_excerpt(doc.content),
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _to_document_detail(doc: Document) -> KnowledgeDocumentDetail:
    summary = _to_document_summary(doc)
    return KnowledgeDocumentDetail(**summary.model_dump(), content=doc.content)


def _permitted_visibility_filter(identity: UserIdentityResponse, model: type[Document] | type[DocumentChunk] = Document):
    """Build a SQLAlchemy filter matching only documents/chunks the actor is permitted to read."""
    if not has_permission(identity, "kb.document:read:company"):
        return model.id.is_(None)

    has_org_wide = _has_org_wide_kb_access(identity)
    clauses = [model.visibility == "COMPANY"]

    if has_org_wide:
        clauses.append(model.visibility == "DEPARTMENT")
    elif identity.department is not None:
        clauses.append(
            and_(
                model.visibility == "DEPARTMENT",
                model.department_id == identity.department.id,
            )
        )

    if has_permission(identity, "kb.document:read:hr"):
        clauses.append(model.visibility == "HR_RESTRICTED")

    if has_permission(identity, "kb.document:read:it"):
        clauses.append(model.visibility == "IT_RESTRICTED")

    if has_permission(identity, "kb.document:write:department"):
        if has_org_wide:
            clauses.append(model.visibility == "ROLE_RESTRICTED")
        elif identity.department is not None:
            clauses.append(
                and_(
                    model.visibility == "ROLE_RESTRICTED",
                    or_(
                        model.department_id.is_(None),
                        model.department_id == identity.department.id,
                    ),
                )
            )
        else:
            clauses.append(
                and_(
                    model.visibility == "ROLE_RESTRICTED",
                    model.department_id.is_(None),
                )
            )

    return or_(*clauses)


def can_read_document(
    identity: UserIdentityResponse,
    doc: Document,
    *,
    enforce_department_scope: bool = True,
) -> tuple[bool, str]:
    """Evaluate server-side read authorization for a single Knowledge Base document."""
    if not has_permission(identity, "kb.document:read:company"):
        return False, "missing_kb_read_permission"

    has_org_wide = _has_org_wide_kb_access(identity)

    if doc.visibility == "COMPANY":
        return True, "company_scope"

    if doc.visibility == "DEPARTMENT":
        if has_org_wide:
            return True, "org_wide_admin"
        if not enforce_department_scope:
            return True, "department_scope_omitted"
        if (
            identity.department is not None
            and doc.department_id is not None
            and doc.department_id == identity.department.id
        ):
            return True, "department_scope"
        return False, "department_scope_mismatch"

    if doc.visibility == "HR_RESTRICTED":
        if has_permission(identity, "kb.document:read:hr"):
            return True, "hr_scope"
        return False, "missing_hr_read_permission"

    if doc.visibility == "IT_RESTRICTED":
        if has_permission(identity, "kb.document:read:it"):
            return True, "it_scope"
        return False, "missing_it_read_permission"

    if doc.visibility == "ROLE_RESTRICTED":
        if has_permission(identity, "kb.document:write:department"):
            if (
                has_org_wide
                or doc.department_id is None
                or (identity.department is not None and doc.department_id == identity.department.id)
            ):
                return True, "role_scope"
        return False, "role_scope_mismatch"

    return False, "unknown_visibility"


def list_knowledge_documents(
    db: Session,
    *,
    identity: UserIdentityResponse,
    q: str | None = None,
    category: str | None = None,
    visibility: str | None = None,
    department_code: str | None = None,
) -> KnowledgeDocumentListResponse:
    """Search and list Knowledge Base documents strictly within the caller's permitted scope."""
    scope_filter = _permitted_visibility_filter(identity)
    stmt = (
        select(Document)
        .options(selectinload(Document.department), selectinload(Document.owner))
        .where(scope_filter)
    )

    if category and category.strip():
        stmt = stmt.where(func.lower(Document.category) == category.strip().lower())

    if visibility and visibility.strip():
        canonical_vis = normalize_visibility(visibility)
        stmt = stmt.where(Document.visibility == canonical_vis)

    if department_code and department_code.strip():
        dept_upper = department_code.strip().upper()
        stmt = stmt.join(Document.department).where(func.upper(Department.code) == dept_upper)

    if q and q.strip():
        query_text = q.strip()
        ts_vector = func.to_tsvector(
            "english",
            func.concat(Document.title, " ", Document.category, " ", Document.content),
        )
        ts_query = func.plainto_tsquery("english", query_text)
        pattern = f"%{query_text}%"
        stmt = stmt.where(
            or_(
                ts_vector.op("@@")(ts_query),
                Document.title.ilike(pattern),
                Document.slug.ilike(pattern),
                Document.category.ilike(pattern),
                Document.content.ilike(pattern),
            )
        ).order_by(
            func.ts_rank(ts_vector, ts_query).desc(),
            Document.updated_at.desc(),
            Document.title.asc(),
        )
    else:
        stmt = stmt.order_by(Document.updated_at.desc(), Document.title.asc())

    docs = db.scalars(stmt).all()

    available_categories = db.scalars(
        select(Document.category)
        .where(scope_filter)
        .distinct()
        .order_by(Document.category.asc())
    ).all()

    return KnowledgeDocumentListResponse(
        documents=[_to_document_summary(doc) for doc in docs],
        total=len(docs),
        categories=list(available_categories),
        can_write=has_permission(identity, "kb.document:write:department"),
        writable_visibilities=_writable_visibilities(identity),
    )


def _audit_denial(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    action: str,
    resource_id: str | None,
    reason: str,
    metadata: dict,
) -> None:
    record_audit_event(
        db,
        event_type="authz.denied",
        actor_type="user",
        actor_id=str(identity.id),
        authenticated_user_id=identity.id,
        effective_role=identity.roles[0] if identity.roles else None,
        session_id=session_id,
        action=action,
        outcome="denied",
        authorization_decision="deny",
        resource_type="kb.document",
        resource_id=resource_id,
        correlation_id=correlation_id,
        metadata={"reason": reason, **metadata},
    )
    db.commit()


def get_knowledge_document(
    db: Session,
    *,
    document_id: uuid.UUID,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    enforce_department_scope: bool = True,
) -> KnowledgeDocumentDetail:
    """Fetch a single Knowledge Base document if authorized; audit and raise 403 otherwise."""
    doc = db.scalar(
        select(Document)
        .options(selectinload(Document.department), selectinload(Document.owner))
        .where(Document.id == document_id)
    )
    if doc is None:
        raise KnowledgeNotFoundError("Document not found.")

    allowed, reason = can_read_document(
        identity,
        doc,
        enforce_department_scope=enforce_department_scope,
    )
    if not allowed:
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="kb.document:read",
            resource_id=str(doc.id),
            reason=reason,
            metadata={"slug": doc.slug, "visibility": doc.visibility},
        )
        raise KnowledgeForbiddenError("You are not authorized to access this document.")

    record_audit_event(
        db,
        event_type="kb.document.read",
        actor_type="user",
        actor_id=str(identity.id),
        authenticated_user_id=identity.id,
        effective_role=identity.roles[0] if identity.roles else None,
        session_id=session_id,
        action="kb.document:read",
        outcome="success",
        authorization_decision="allow",
        resource_type="kb.document",
        resource_id=str(doc.id),
        correlation_id=correlation_id,
        metadata={"slug": doc.slug, "visibility": doc.visibility, "reason": reason},
    )
    db.commit()

    return _to_document_detail(doc)


def _generate_unique_slug(db: Session, raw_slug_or_title: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", raw_slug_or_title.strip().lower()).strip("-")
    if not base:
        base = "document"
    base = base[:110]
    candidate = base
    suffix = 2
    while db.scalar(select(Document.id).where(Document.slug == candidate)) is not None:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def create_knowledge_document(
    db: Session,
    *,
    payload: KnowledgeDocumentCreateRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> KnowledgeDocumentDetail:
    """Create a Knowledge Base document with department-scoped write authorization."""
    canonical_vis = normalize_visibility(payload.visibility)
    title = payload.title.strip()
    category = payload.category.strip().lower()
    content = payload.content.strip()
    if not title or not content or not category:
        raise KnowledgeValidationError("Title, category, and content are required.")

    # Enforce restricted visibility write permissions
    if canonical_vis == "HR_RESTRICTED" and not has_permission(identity, "kb.document:read:hr"):
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="kb.document:write:department",
            resource_id=None,
            reason="missing_hr_permission_for_hr_restricted",
            metadata={"visibility": canonical_vis},
        )
        raise KnowledgeForbiddenError("HR Admin or Super Admin permission required for HR_RESTRICTED documents.")

    if canonical_vis == "IT_RESTRICTED" and not has_permission(identity, "kb.document:read:it"):
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="kb.document:write:department",
            resource_id=None,
            reason="missing_it_permission_for_it_restricted",
            metadata={"visibility": canonical_vis},
        )
        raise KnowledgeForbiddenError("IT Admin or Super Admin permission required for IT_RESTRICTED documents.")

    # Resolve and enforce target department
    target_dept: Department | None = None
    requested_dept_code = payload.department_code.strip().upper() if payload.department_code else None
    if requested_dept_code:
        target_dept = db.scalar(select(Department).where(func.upper(Department.code) == requested_dept_code))
        if target_dept is None:
            raise KnowledgeValidationError(f"Unknown department code: {requested_dept_code}")
    elif identity.department is not None:
        target_dept = db.scalar(select(Department).where(Department.id == identity.department.id))

    if not _has_org_wide_kb_access(identity):
        if target_dept is None:
            _audit_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="kb.document:write:department",
                resource_id=None,
                reason="missing_actor_department",
                metadata={"visibility": canonical_vis},
            )
            raise KnowledgeForbiddenError("A department assignment is required to author documents.")

        decision = check_resource_access(
            identity,
            permission="kb.document:write:department",
            resource_department_id=target_dept.id,
            resource_department_code=target_dept.code,
        )
        if not decision.allowed:
            _audit_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="kb.document:write:department",
                resource_id=None,
                reason=decision.reason,
                metadata={"requested_department": target_dept.code},
            )
            raise KnowledgeForbiddenError("You may only create documents within your own department.")

    slug = _generate_unique_slug(db, title)
    doc = Document(
        slug=slug,
        title=title,
        category=category,
        visibility=canonical_vis,
        department_id=target_dept.id if target_dept is not None else None,
        owner_user_id=identity.id,
        content=content,
        version=1,
        is_seeded=False,
    )
    db.add(doc)
    db.flush()

    ingest_document_chunks(db, doc)

    record_audit_event(
        db,
        event_type="kb.document.created",
        actor_type="user",
        actor_id=str(identity.id),
        authenticated_user_id=identity.id,
        effective_role=identity.roles[0] if identity.roles else None,
        session_id=session_id,
        action="kb.document:write:department",
        outcome="success",
        authorization_decision="allow",
        resource_type="kb.document",
        resource_id=str(doc.id),
        correlation_id=correlation_id,
        metadata={
            "slug": doc.slug,
            "visibility": doc.visibility,
            "department_code": target_dept.code if target_dept else None,
        },
    )
    db.commit()

    created = db.scalar(
        select(Document)
        .options(selectinload(Document.department), selectinload(Document.owner))
        .where(Document.id == doc.id)
    )
    assert created is not None
    return _to_document_detail(created)


def chunk_text(content: str, *, max_chars: int = 800, overlap: int = 100) -> list[str]:
    """Split document text deterministically into bounded overlapping chunks."""
    cleaned = content.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    step = max(1, max_chars - overlap)
    while start < len(cleaned):
        end = min(len(cleaned), start + max_chars)
        segment = cleaned[start:end].strip()
        if segment:
            chunks.append(segment)
        if end >= len(cleaned):
            break
        start += step
    return chunks


def ingest_document_chunks(
    db: Session,
    doc: Document,
    *,
    provider: OllamaProvider | None = None,
) -> list[DocumentChunk]:
    """Chunk a Document and store pgvector embeddings when Ollama is available (no-fail when offline)."""
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
    segments = chunk_text(doc.content)
    if not segments:
        return []

    active_provider = provider or get_ollama_provider()
    embed_inputs = [f"{doc.title}\n\n{seg}" for seg in segments]
    vectors: list[list[float]] | None = None
    embedding_model: str | None = None

    try:
        candidate_vectors = active_provider.embed(embed_inputs)
        if len(candidate_vectors) == len(segments):
            vectors = candidate_vectors
            embedding_model = active_provider.embedding_model
    except OllamaError as exc:
        logger.warning("Skipping embeddings for document %s (Ollama unavailable: %s)", doc.slug, exc)
        vectors = None
        embedding_model = None

    created_chunks: list[DocumentChunk] = []
    for idx, seg in enumerate(segments):
        chunk = DocumentChunk(
            document_id=doc.id,
            chunk_index=idx,
            content=seg,
            visibility=doc.visibility,
            department_id=doc.department_id,
            owner_user_id=doc.owner_user_id,
            embedding=vectors[idx] if vectors is not None else None,
            embedding_model=embedding_model,
        )
        db.add(chunk)
        created_chunks.append(chunk)

    db.flush()
    return created_chunks


def _keyword_fallback_hits(
    db: Session,
    *,
    identity: UserIdentityResponse,
    query: str,
    limit: int,
) -> list[KnowledgeChunkHit]:
    """Run Phase 2 scoped keyword search and map top documents to KnowledgeChunkHit."""
    doc_results = list_knowledge_documents(db, identity=identity, q=query)
    hits: list[KnowledgeChunkHit] = []
    for rank_idx, doc_summary in enumerate(doc_results.documents[:limit]):
        hits.append(
            KnowledgeChunkHit(
                chunk_id=None,
                document_id=doc_summary.id,
                slug=doc_summary.slug,
                title=doc_summary.title,
                category=doc_summary.category,
                visibility=doc_summary.visibility,
                department_code=doc_summary.department.code if doc_summary.department else None,
                chunk_index=0,
                content=doc_summary.excerpt,
                score=max(0.0, 1.0 - (rank_idx * 0.05)),
            )
        )
    return hits


def search_knowledge_chunks(
    db: Session,
    *,
    identity: UserIdentityResponse,
    query: str,
    limit: int = 5,
    provider: OllamaProvider | None = None,
) -> KnowledgeSearchResult:
    """Retrieve Knowledge Base chunks with pre-retrieval RBAC filtering and keyword fallback."""
    cleaned_query = query.strip()
    if not cleaned_query:
        return KnowledgeSearchResult(query=query, retrieval_mode="keyword_fallback", hits=[], fallback_reason="empty_query")

    def _fallback(reason: str) -> KnowledgeSearchResult:
        logger.info("KB search using keyword_fallback (%s)", reason)
        return KnowledgeSearchResult(
            query=cleaned_query,
            retrieval_mode="keyword_fallback",
            hits=_keyword_fallback_hits(db, identity=identity, query=cleaned_query, limit=limit),
            fallback_reason=reason,
        )

    active_provider = provider or get_ollama_provider()
    try:
        vectors = active_provider.embed(cleaned_query)
        query_vector = vectors[0] if vectors else None
    except OllamaError as exc:
        return _fallback(str(exc))

    if query_vector is None:
        return _fallback("empty_embedding_vector")

    # Enforce RBAC on DocumentChunk BEFORE vector similarity ordering and LIMIT.
    chunk_scope_filter = _permitted_visibility_filter(identity, model=DocumentChunk)
    distance_expr = DocumentChunk.embedding.cosine_distance(query_vector)
    stmt = (
        select(DocumentChunk, distance_expr.label("distance"))
        .join(DocumentChunk.document)
        .options(selectinload(DocumentChunk.document), selectinload(DocumentChunk.department))
        .where(chunk_scope_filter)
        .where(DocumentChunk.embedding.is_not(None))
        .order_by(distance_expr.asc(), DocumentChunk.chunk_index.asc())
        .limit(limit)
    )
    rows = db.execute(stmt).all()

    if not rows:
        return _fallback("no_embedded_chunks_in_scope")

    hits = [
        KnowledgeChunkHit(
            chunk_id=chunk.id,
            document_id=chunk.document_id,
            slug=chunk.document.slug,
            title=chunk.document.title,
            category=chunk.document.category,
            visibility=chunk.visibility,
            department_code=chunk.department.code if chunk.department else None,
            chunk_index=chunk.chunk_index,
            content=chunk.content,
            score=max(0.0, 1.0 - float(distance)),
        )
        for chunk, distance in rows
    ]
    return KnowledgeSearchResult(
        query=cleaned_query,
        retrieval_mode="vector",
        hits=hits,
    )


def record_knowledge_retrieved(
    db: Session,
    *,
    actor_id: str,
    identity: UserIdentityResponse,
    query: str,
    retrieval_mode: str,
    hits: list[dict],
    conversation_id: uuid.UUID | None,
    session_id: uuid.UUID | None,
    correlation_id: str,
    tool_id: str | None = None,
) -> None:
    """Emit a standardized knowledge.retrieved AuditEvent for RAG/KB retrieval."""
    document_ids = [str(hit.get("document_id")) for hit in hits if hit.get("document_id") is not None]
    chunk_ids = [str(hit["chunk_id"]) if hit.get("chunk_id") is not None else None for hit in hits]
    visibility_scopes = [hit.get("visibility") for hit in hits if hit.get("visibility") is not None]
    slugs = [hit.get("slug") for hit in hits if hit.get("slug") is not None]

    record_audit_event(
        db,
        event_type="knowledge.retrieved",
        actor_type="agent",
        actor_id=actor_id,
        authenticated_user_id=identity.id,
        effective_role=identity.roles[0] if identity.roles else None,
        agent_id=actor_id,
        tool_id=tool_id,
        conversation_id=conversation_id,
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="kb.document",
        resource_id=document_ids[0] if document_ids else None,
        action="search_documents",
        outcome="success",
        authorization_decision="allow",
        metadata={
            "query": query,
            "retrieval_mode": retrieval_mode,
            "hit_count": len(hits),
            "document_ids": document_ids,
            "chunk_ids": chunk_ids,
            "visibility_scopes": visibility_scopes,
            "slugs": slugs,
            "authenticated_user_id": str(identity.id),
        },
    )
