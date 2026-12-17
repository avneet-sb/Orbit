import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedBusinessContext, get_current_active_user
from app.db.session import get_db
from app.schemas.approvals import (
    ApprovalListResponse,
    ApprovalRejectRequest,
    ApprovalResponse,
    ApprovalStatus,
)
from app.services.approvals import (
    approve_and_execute,
    get_approval,
    list_approvals,
    reject_approval,
)
from app.services.tool_registry import SPECIALIST_AGENTS, ToolRegistry, get_tool_registry

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("", response_model=ApprovalListResponse)
def get_approvals(
    status_filter: ApprovalStatus | None = Query(default=None, alias="status"),
    conversation_id: uuid.UUID | None = Query(default=None),
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ApprovalListResponse:
    """List approval requests owned by the authenticated user."""
    return list_approvals(
        db,
        identity=ctx.identity,
        status_filter=status_filter,
        conversation_id=conversation_id,
    )


@router.get("/{approval_id}", response_model=ApprovalResponse)
def get_approval_detail(
    approval_id: uuid.UUID,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ApprovalResponse:
    """Read a single approval request owned by the authenticated user."""
    return get_approval(db, approval_id=approval_id, identity=ctx.identity)


@router.post("/{approval_id}/approve", response_model=ApprovalResponse)
def post_approve_approval(
    approval_id: uuid.UUID,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    tool_registry: ToolRegistry = Depends(get_tool_registry),
) -> ApprovalResponse:
    """Approve a pending single-use approval and execute its bound tool after re-validation."""
    return approve_and_execute(
        db,
        approval_id=approval_id,
        identity=ctx.identity,
        tool_registry=tool_registry,
        specialist_agents=SPECIALIST_AGENTS,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post("/{approval_id}/reject", response_model=ApprovalResponse)
def post_reject_approval(
    approval_id: uuid.UUID,
    request: Request,
    payload: ApprovalRejectRequest | None = None,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ApprovalResponse:
    """Reject a pending single-use approval."""
    return reject_approval(
        db,
        approval_id=approval_id,
        identity=ctx.identity,
        reason=payload.reason if payload else None,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
