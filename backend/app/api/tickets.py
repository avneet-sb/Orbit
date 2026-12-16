import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedBusinessContext, get_current_active_user
from app.db.session import get_db
from app.schemas.tickets import (
    AccessRequestCreateRequest,
    AccessRequestDecisionRequest,
    AccessRequestListResponse,
    AccessRequestSummary,
    TicketAssigneesResponse,
    TicketCreateRequest,
    TicketListResponse,
    TicketSummary,
    TicketUpdateRequest,
)
from app.services.tickets import (
    create_access_request,
    create_ticket,
    decide_access_request,
    get_ticket_detail,
    list_access_requests,
    list_ticket_assignees,
    list_tickets,
    update_ticket,
)

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


@router.get("/assignees", response_model=TicketAssigneesResponse)
def get_ticket_assignees(
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> TicketAssigneesResponse:
    """List active internal users available for IT ticket assignment."""
    return list_ticket_assignees(
        db,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.get("/access-requests", response_model=AccessRequestListResponse)
def get_access_requests(
    request: Request,
    q: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    scope: str | None = Query(default=None),
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> AccessRequestListResponse:
    """List or filter simulated access requests within caller scope."""
    return list_access_requests(
        db,
        identity=ctx.identity,
        q=q,
        status_filter=status_filter,
        scope=scope,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post(
    "/access-requests",
    response_model=AccessRequestSummary,
    status_code=status.HTTP_201_CREATED,
)
def submit_access_request(
    payload: AccessRequestCreateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> AccessRequestSummary:
    """Submit a new simulated system access request."""
    return create_access_request(
        db,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post("/access-requests/{request_id}/decision", response_model=AccessRequestSummary)
def decide_on_access_request(
    request_id: uuid.UUID,
    payload: AccessRequestDecisionRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> AccessRequestSummary:
    """Approve or deny a pending simulated access request."""
    return decide_access_request(
        db,
        request_id=request_id,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.get("", response_model=TicketListResponse)
def get_tickets(
    request: Request,
    q: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = Query(default=None),
    category: str | None = Query(default=None),
    scope: str | None = Query(default=None),
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> TicketListResponse:
    """List or filter IT Service Desk tickets within caller scope."""
    return list_tickets(
        db,
        identity=ctx.identity,
        q=q,
        status_filter=status_filter,
        priority_filter=priority,
        category_filter=category,
        scope=scope,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.get("/{ticket_id}", response_model=TicketSummary)
def read_ticket(
    ticket_id: uuid.UUID,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> TicketSummary:
    """Read a single IT ticket if within caller scope."""
    return get_ticket_detail(
        db,
        ticket_id=ticket_id,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post(
    "",
    response_model=TicketSummary,
    status_code=status.HTTP_201_CREATED,
)
def submit_ticket(
    payload: TicketCreateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> TicketSummary:
    """Create a new IT Service Desk ticket."""
    return create_ticket(
        db,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.patch("/{ticket_id}", response_model=TicketSummary)
def patch_ticket(
    ticket_id: uuid.UUID,
    payload: TicketUpdateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> TicketSummary:
    """Triage, assign, or resolve an IT Service Desk ticket."""
    return update_ticket(
        db,
        ticket_id=ticket_id,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
