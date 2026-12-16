import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedBusinessContext, require_permission
from app.db.session import get_db
from app.schemas.email import (
    EmailDetail,
    EmailDraftCreateRequest,
    EmailDraftUpdateRequest,
    EmailListResponse,
    EmailRecipientsResponse,
    EmailSendRequest,
)
from app.services.email import (
    create_email_draft,
    get_email_detail,
    list_email_recipients,
    list_emails,
    send_email_draft,
    update_email_draft,
)

router = APIRouter(prefix="/api/email", tags=["email"])


@router.get("/messages", response_model=EmailListResponse)
def list_email_messages(
    folder: str = Query(default="inbox"),
    q: str | None = Query(default=None),
    ctx: AuthenticatedBusinessContext = Depends(require_permission("email:read:own")),
    db: Session = Depends(get_db),
) -> EmailListResponse:
    """List or search simulated emails owned by the authenticated caller."""
    return list_emails(db, identity=ctx.identity, folder=folder, q=q)


@router.get("/messages/{email_id}", response_model=EmailDetail)
def read_email_message(
    email_id: uuid.UUID,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("email:read:own")),
    db: Session = Depends(get_db),
) -> EmailDetail:
    """Read a single simulated email if the caller is sender or recipient."""
    return get_email_detail(
        db,
        email_id=email_id,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.get("/recipients", response_model=EmailRecipientsResponse)
def get_email_recipients(
    _ctx: AuthenticatedBusinessContext = Depends(require_permission("email:draft:own")),
    db: Session = Depends(get_db),
) -> EmailRecipientsResponse:
    """List active internal Acme Technologies users available as email recipients."""
    return list_email_recipients(db)


@router.post(
    "/drafts",
    response_model=EmailDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_draft(
    payload: EmailDraftCreateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("email:draft:own")),
    db: Session = Depends(get_db),
) -> EmailDetail:
    """Create a local simulated email draft owned by the authenticated caller."""
    return create_email_draft(
        db,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.patch("/drafts/{email_id}", response_model=EmailDetail)
def update_draft(
    email_id: uuid.UUID,
    payload: EmailDraftUpdateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("email:draft:own")),
    db: Session = Depends(get_db),
) -> EmailDetail:
    """Update a local simulated email draft owned by the authenticated caller."""
    return update_email_draft(
        db,
        email_id=email_id,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post("/drafts/{email_id}/send", response_model=EmailDetail)
def send_draft(
    email_id: uuid.UUID,
    payload: EmailSendRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("email:send:own")),
    db: Session = Depends(get_db),
) -> EmailDetail:
    """Send a local simulated email draft after explicit confirmation (zero external network)."""
    return send_email_draft(
        db,
        email_id=email_id,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
