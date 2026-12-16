import pathlib
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedBusinessContext, require_permission
from app.db.session import get_db
from app.schemas.knowledge import (
    KnowledgeDocumentCreateRequest,
    KnowledgeDocumentDetail,
    KnowledgeDocumentListResponse,
)
from app.services.knowledge import (
    KnowledgeValidationError,
    create_knowledge_document,
    get_knowledge_document,
    list_knowledge_documents,
)

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])

_ALLOWED_UPLOAD_EXTENSIONS = frozenset({".md", ".txt"})
_MAX_UPLOAD_BYTES = 512 * 1024


@router.get("/documents", response_model=KnowledgeDocumentListResponse)
def search_knowledge_documents(
    q: str | None = Query(default=None),
    category: str | None = Query(default=None),
    visibility: str | None = Query(default=None),
    department_code: str | None = Query(default=None),
    ctx: AuthenticatedBusinessContext = Depends(require_permission("kb.document:read:company")),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentListResponse:
    """Search and list Knowledge Base documents within the caller's permitted visibility scope."""
    return list_knowledge_documents(
        db,
        identity=ctx.identity,
        q=q,
        category=category,
        visibility=visibility,
        department_code=department_code,
    )


@router.get("/documents/{document_id}", response_model=KnowledgeDocumentDetail)
def read_knowledge_document(
    document_id: uuid.UUID,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("kb.document:read:company")),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentDetail:
    """Read a single Knowledge Base document if authorized by visibility and department scope."""
    return get_knowledge_document(
        db,
        document_id=document_id,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post(
    "/documents",
    response_model=KnowledgeDocumentDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_document(
    payload: KnowledgeDocumentCreateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("kb.document:write:department")),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentDetail:
    """Create a Knowledge Base document directly with department-scoped authorization."""
    return create_knowledge_document(
        db,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post(
    "/documents/upload",
    response_model=KnowledgeDocumentDetail,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    category: str = Form(default="general"),
    visibility: str = Form(default="DEPARTMENT"),
    department_code: str | None = Form(default=None),
    ctx: AuthenticatedBusinessContext = Depends(require_permission("kb.document:write:department")),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentDetail:
    """Upload a `.md` or `.txt` Knowledge Base document with department-scoped authorization."""
    filename = file.filename or "untitled.txt"
    suffix = pathlib.Path(filename).suffix.lower()
    if suffix not in _ALLOWED_UPLOAD_EXTENSIONS:
        raise KnowledgeValidationError("Only .md and .txt files are supported.")

    raw_bytes = await file.read(_MAX_UPLOAD_BYTES + 1)
    if len(raw_bytes) > _MAX_UPLOAD_BYTES:
        raise KnowledgeValidationError("Uploaded file exceeds the 512 KB size limit.")

    try:
        content = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise KnowledgeValidationError("Uploaded file must be valid UTF-8 text.") from exc

    if not content.strip():
        raise KnowledgeValidationError("Uploaded file must not be empty.")

    resolved_title = (title or "").strip() or pathlib.Path(filename).stem
    payload = KnowledgeDocumentCreateRequest(
        title=resolved_title,
        category=category,
        visibility=visibility,
        department_code=department_code,
        content=content,
    )
    return create_knowledge_document(
        db,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
