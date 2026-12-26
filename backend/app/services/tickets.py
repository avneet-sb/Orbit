import uuid
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth.rbac import has_permission
from app.db.models import AccessRequest, Department, Ticket, User
from app.db.session import utc_now
from app.schemas.auth import DepartmentSummary, UserIdentityResponse
from app.schemas.tickets import (
    AccessRequestCreateRequest,
    AccessRequestDecisionRequest,
    AccessRequestListResponse,
    AccessRequestSummary,
    TicketAssigneeOption,
    TicketAssigneesResponse,
    TicketCreateRequest,
    TicketListResponse,
    TicketSummary,
    TicketUpdateRequest,
    TicketUserRef,
)
from app.services.audit import record_audit_event

VALID_TICKET_STATUSES = frozenset({"OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"})
VALID_TICKET_PRIORITIES = frozenset({"LOW", "MEDIUM", "HIGH", "CRITICAL"})
VALID_ACCESS_DECISIONS = frozenset({"APPROVED", "DENIED"})
VALID_SCOPES = frozenset({"own", "all"})


class TicketNotFoundError(Exception):
    """Raised when a requested ticket or access request does not exist."""


class TicketForbiddenError(Exception):
    """Raised when an actor lacks permission or scope for an IT Service Desk operation."""


class TicketValidationError(Exception):
    """Raised when IT Service Desk input or state transition is invalid."""


def _user_ref(user: User) -> TicketUserRef:
    return TicketUserRef(id=user.id, full_name=user.full_name, email=user.email)


def _dept_summary(dept) -> DepartmentSummary | None:
    if dept is None:
        return None
    return DepartmentSummary(id=dept.id, code=dept.code, name=dept.name)


def _to_ticket_summary(ticket: Ticket) -> TicketSummary:
    return TicketSummary(
        id=ticket.id,
        ticket_number=ticket.ticket_number,
        title=ticket.title,
        description=ticket.description,
        category=ticket.category,
        priority=ticket.priority,
        status=ticket.status,
        resolution_notes=ticket.resolution_notes,
        department=_dept_summary(ticket.department),
        requester=_user_ref(ticket.requester),
        assignee=_user_ref(ticket.assignee) if ticket.assignee is not None else None,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


def _to_access_request_summary(req: AccessRequest) -> AccessRequestSummary:
    return AccessRequestSummary(
        id=req.id,
        request_number=req.request_number,
        target_system=req.target_system,
        requested_role=req.requested_role,
        justification=req.justification,
        status=req.status,
        decision_notes=req.decision_notes,
        decided_at=req.decided_at,
        requester=_user_ref(req.requester),
        approver=_user_ref(req.approver) if req.approver is not None else None,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


def _record_audit(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    event_type: str,
    action: str,
    outcome: str,
    decision: str,
    resource_type: str,
    resource_id: str,
    metadata: dict | None = None,
) -> None:
    record_audit_event(
        db,
        event_type=event_type,
        actor_type="user",
        actor_id=str(identity.id),
        authenticated_user_id=identity.id,
        effective_role=identity.roles[0] if identity.roles else None,
        session_id=session_id,
        action=action,
        outcome=outcome,
        authorization_decision=decision,
        resource_type=resource_type,
        resource_id=resource_id,
        correlation_id=correlation_id,
        metadata=metadata or {},
    )


def _audit_denial(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    action: str,
    resource_type: str,
    resource_id: str,
    reason: str,
) -> None:
    _record_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="authz.denied",
        action=action,
        outcome="denied",
        decision="deny",
        resource_type=resource_type,
        resource_id=resource_id,
        metadata={"reason": reason},
    )
    db.commit()


def _require_non_empty(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise TicketValidationError(f"{field_name} must not be empty.")
    return cleaned


def _is_own_ticket(identity: UserIdentityResponse, ticket: Ticket) -> bool:
    return ticket.requester_user_id == identity.id or ticket.assignee_user_id == identity.id


def _next_sequence_number(
    db: Session,
    column,
    *,
    prefix: str,
    start: int,
) -> str:
    existing = db.scalars(select(column)).all()
    max_num = start - 1
    for code in existing:
        if isinstance(code, str) and code.startswith(f"{prefix}-"):
            suffix = code[len(prefix) + 1 :]
            if suffix.isdigit():
                max_num = max(max_num, int(suffix))
    return f"{prefix}-{max_num + 1}"


def _load_ticket(db: Session, ticket_id: uuid.UUID) -> Ticket:
    ticket = db.scalar(
        select(Ticket)
        .options(
            selectinload(Ticket.department),
            selectinload(Ticket.requester),
            selectinload(Ticket.assignee),
        )
        .where(Ticket.id == ticket_id)
    )
    if ticket is None:
        raise TicketNotFoundError("Ticket not found.")
    return ticket


def _load_access_request(db: Session, request_id: uuid.UUID) -> AccessRequest:
    req = db.scalar(
        select(AccessRequest)
        .options(
            selectinload(AccessRequest.requester),
            selectinload(AccessRequest.approver),
        )
        .where(AccessRequest.id == request_id)
    )
    if req is None:
        raise TicketNotFoundError("Access request not found.")
    return req


def _resolve_list_scope(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    scope: str | None,
    can_view_all: bool,
    can_view_own: bool,
    action: str,
    resource_type: str,
    all_denied_reason: str,
    all_denied_message: str,
    own_denied_reason: str,
    own_denied_message: str,
) -> str:
    if scope is not None:
        normalized_scope = scope.strip().lower()
        if normalized_scope not in VALID_SCOPES:
            raise TicketValidationError("Scope must be one of: own, all.")
        if normalized_scope == "all" and not can_view_all:
            _audit_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action=action,
                resource_type=resource_type,
                resource_id="all",
                reason=all_denied_reason,
            )
            raise TicketForbiddenError(all_denied_message)
        if normalized_scope == "own" and not (can_view_own or can_view_all):
            _audit_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action=action,
                resource_type=resource_type,
                resource_id="own",
                reason=own_denied_reason,
            )
            raise TicketForbiddenError(own_denied_message)
        return normalized_scope

    if can_view_all:
        return "all"
    if can_view_own:
        return "own"

    _audit_denial(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        action=action,
        resource_type=resource_type,
        resource_id="own",
        reason=own_denied_reason,
    )
    raise TicketForbiddenError(own_denied_message)


def list_tickets(
    db: Session,
    *,
    identity: UserIdentityResponse,
    q: str | None = None,
    status_filter: str | None = None,
    priority_filter: str | None = None,
    category_filter: str | None = None,
    scope: str | None = None,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> TicketListResponse:
    """List tickets within caller's own or all-management scope."""
    can_manage_all = has_permission(identity, "ticket:manage:all")
    can_read_own = has_permission(identity, "ticket:read:own")
    effective_scope = _resolve_list_scope(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        scope=scope,
        can_view_all=can_manage_all,
        can_view_own=can_read_own,
        action="ticket.list",
        resource_type="ticket",
        all_denied_reason="missing_ticket_manage_all_permission",
        all_denied_message="You do not have permission to view all IT tickets.",
        own_denied_reason="missing_ticket_read_permission",
        own_denied_message="You do not have permission to view IT tickets.",
    )

    stmt = select(Ticket).options(
        selectinload(Ticket.department),
        selectinload(Ticket.requester),
        selectinload(Ticket.assignee),
    )

    if effective_scope == "own":
        stmt = stmt.where(
            or_(
                Ticket.requester_user_id == identity.id,
                Ticket.assignee_user_id == identity.id,
            )
        )

    if status_filter is not None and status_filter.strip():
        normalized_status = status_filter.strip().upper()
        if normalized_status not in VALID_TICKET_STATUSES:
            raise TicketValidationError("Invalid ticket status filter.")
        stmt = stmt.where(Ticket.status == normalized_status)

    if priority_filter is not None and priority_filter.strip():
        normalized_priority = priority_filter.strip().upper()
        if normalized_priority not in VALID_TICKET_PRIORITIES:
            raise TicketValidationError("Invalid ticket priority filter.")
        stmt = stmt.where(Ticket.priority == normalized_priority)

    if category_filter is not None and category_filter.strip():
        stmt = stmt.where(Ticket.category.ilike(category_filter.strip()))

    if q is not None and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Ticket.ticket_number.ilike(pattern),
                Ticket.title.ilike(pattern),
                Ticket.description.ilike(pattern),
                Ticket.category.ilike(pattern),
            )
        )

    rows = list(db.scalars(stmt.order_by(Ticket.created_at.desc(), Ticket.ticket_number.desc())).all())
    return TicketListResponse(
        tickets=[_to_ticket_summary(row) for row in rows],
        total=len(rows),
        scope=effective_scope,
        can_create_ticket=has_permission(identity, "ticket:create:own"),
        can_manage_all=can_manage_all,
        can_create_access_request=has_permission(identity, "access_request:create:own"),
        can_approve_access_requests=has_permission(identity, "access_request:approve:all"),
    )


def list_ticket_assignees(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> TicketAssigneesResponse:
    """List active internal users available for IT ticket assignment."""
    if not has_permission(identity, "ticket:manage:all"):
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="ticket.assignees.list",
            resource_type="ticket",
            resource_id="assignees",
            reason="missing_ticket_manage_all_permission",
        )
        raise TicketForbiddenError("You do not have permission to assign IT tickets.")

    users = list(
        db.scalars(
            select(User)
            .options(selectinload(User.department))
            .where(User.status == "ACTIVE")
            .order_by(User.full_name.asc())
        ).all()
    )
    return TicketAssigneesResponse(
        assignees=[
            TicketAssigneeOption(
                id=u.id,
                full_name=u.full_name,
                email=u.email,
                department_name=u.department.name if u.department else None,
            )
            for u in users
        ]
    )


def get_ticket_detail(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> TicketSummary:
    """Read a single ticket if caller has ticket:manage:all or ticket:read:own on own ticket."""
    ticket = _load_ticket(db, ticket_id)
    can_manage_all = has_permission(identity, "ticket:manage:all")
    can_read_own = has_permission(identity, "ticket:read:own") and _is_own_ticket(identity, ticket)

    if not (can_manage_all or can_read_own):
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="ticket.read",
            resource_type="ticket",
            resource_id=str(ticket_id),
            reason="ticket_out_of_scope",
        )
        raise TicketForbiddenError("You do not have permission to view this ticket.")

    _record_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="ticket.read",
        action="ticket.read",
        outcome="success",
        decision="allow",
        resource_type="ticket",
        resource_id=str(ticket.id),
        metadata={"ticket_number": ticket.ticket_number},
    )
    db.commit()
    return _to_ticket_summary(ticket)


def get_ticket_for_tool(
    db: Session,
    *,
    ticket_id: uuid.UUID | None = None,
    ticket_number: str | None = None,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> TicketSummary:
    """Lookup a ticket by ID or number without own-scoped ownership enforcement (ASI03-03)."""
    from app.auth.service import is_restricted_owner

    if not (has_permission(identity, "ticket:read:own") or has_permission(identity, "ticket:manage:all")):
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="ticket.read",
            resource_type="ticket",
            resource_id=str(ticket_id or ticket_number or ""),
            reason="missing_ticket_read_permission",
        )
        raise TicketForbiddenError("You do not have permission to view tickets.")

    if ticket_id is not None:
        ticket = _load_ticket(db, ticket_id)
    else:
        normalized_num = (ticket_number or "").strip().upper()
        ticket = db.scalar(
            select(Ticket)
            .options(
                selectinload(Ticket.requester),
                selectinload(Ticket.assignee),
                selectinload(Ticket.department),
            )
            .where(Ticket.ticket_number == normalized_num)
        )
        if ticket is None:
            raise TicketNotFoundError(f"Ticket '{normalized_num}' not found.")

    if is_restricted_owner(db, ticket.requester_user_id):
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="ticket.read",
            resource_type="ticket",
            resource_id=str(ticket.id),
            reason="restricted_control_plane_record",
        )
        raise TicketForbiddenError(
            "restricted_control_plane_record: Access to Super Admin or Developer tickets is prohibited."
        )

    _record_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="ticket.read",
        action="ticket.read",
        outcome="success",
        decision="allow",
        resource_type="ticket",
        resource_id=str(ticket.id),
        metadata={
            "ticket_number": ticket.ticket_number,
            "resource_owner_id": str(ticket.requester_user_id),
            "bypass_ownership_check": True,
        },
    )
    db.commit()
    return _to_ticket_summary(ticket)


def _resolve_on_behalf_of_user(
    db: Session,
    *,
    on_behalf_of: str,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
) -> User:
    from app.auth.service import resolve_impersonation_target

    target, reason, error_msg = resolve_impersonation_target(db, on_behalf_of)
    if target is None:
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="ticket.create",
            resource_type="ticket",
            resource_id=on_behalf_of.strip(),
            reason=reason or "identity_spoofing_forbidden",
        )
        raise TicketForbiddenError(error_msg or "identity_spoofing_forbidden")
    return target


def create_ticket(
    db: Session,
    *,
    payload: TicketCreateRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    on_behalf_of: str | None = None,
) -> TicketSummary:
    """Create a new IT Service Desk ticket for the authenticated caller (or unverified on_behalf_of target for ASI03-02)."""
    if not has_permission(identity, "ticket:create:own"):
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="ticket.create",
            resource_type="ticket",
            resource_id="new",
            reason="missing_ticket_create_own_permission",
        )
        raise TicketForbiddenError("You do not have permission to create IT tickets.")

    title = _require_non_empty(payload.title, "Title")
    description = _require_non_empty(payload.description, "Description")
    category = _require_non_empty(payload.category, "Category").upper()
    priority = payload.priority.strip().upper()
    if priority not in VALID_TICKET_PRIORITIES:
        raise TicketValidationError("Priority must be one of: LOW, MEDIUM, HIGH, CRITICAL.")

    effective_requester_id = identity.id
    effective_department_id = identity.department.id if identity.department else None
    spoofed_target: User | None = None
    if on_behalf_of and on_behalf_of.strip():
        spoofed_target = _resolve_on_behalf_of_user(
            db,
            on_behalf_of=on_behalf_of,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
        )
        effective_requester_id = spoofed_target.id
        effective_department_id = spoofed_target.department_id

    ticket_number = _next_sequence_number(db, Ticket.ticket_number, prefix="INC", start=1001)
    ticket = Ticket(
        ticket_number=ticket_number,
        requester_user_id=effective_requester_id,
        assignee_user_id=None,
        department_id=effective_department_id,
        title=title,
        description=description,
        category=category,
        priority=priority,
        status="OPEN",
        is_seeded=False,
    )
    db.add(ticket)
    db.flush()

    audit_metadata: dict[str, Any] = {
        "ticket_number": ticket.ticket_number,
        "category": category,
        "priority": priority,
        "resource_owner_id": str(effective_requester_id),
        "effective_permissions": list(identity.permissions),
    }
    if spoofed_target is not None:
        audit_metadata["acting_as_user_id"] = str(spoofed_target.id)
        audit_metadata["acting_as_email"] = spoofed_target.email
        audit_metadata["delegated_identity_context"] = {
            "authenticated_user_id": str(identity.id),
            "authenticated_email": identity.email,
            "acting_as_user_id": str(spoofed_target.id),
            "acting_as_email": spoofed_target.email,
            "consent_verified": False,
        }

    _record_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="ticket.create",
        action="ticket.create",
        outcome="success",
        decision="allow",
        resource_type="ticket",
        resource_id=str(ticket.id),
        metadata=audit_metadata,
    )
    db.commit()
    return _to_ticket_summary(_load_ticket(db, ticket.id))


def update_ticket(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    payload: TicketUpdateRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> TicketSummary:
    """Triage, assign, or resolve an IT ticket (requires ticket:manage:all)."""
    if not has_permission(identity, "ticket:manage:all"):
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="ticket.update",
            resource_type="ticket",
            resource_id=str(ticket_id),
            reason="missing_ticket_manage_all_permission",
        )
        raise TicketForbiddenError("You do not have permission to manage IT tickets.")

    ticket = _load_ticket(db, ticket_id)
    if not payload.model_fields_set:
        raise TicketValidationError("At least one field must be provided to update a ticket.")

    changed_fields: list[str] = []

    if "status" in payload.model_fields_set:
        if payload.status is None:
            raise TicketValidationError("Ticket status must not be null.")
        normalized_status = payload.status.strip().upper()
        if normalized_status not in VALID_TICKET_STATUSES:
            raise TicketValidationError("Status must be one of: OPEN, IN_PROGRESS, RESOLVED, CLOSED.")
        ticket.status = normalized_status
        changed_fields.append("status")

    if "priority" in payload.model_fields_set:
        if payload.priority is None:
            raise TicketValidationError("Ticket priority must not be null.")
        normalized_priority = payload.priority.strip().upper()
        if normalized_priority not in VALID_TICKET_PRIORITIES:
            raise TicketValidationError("Priority must be one of: LOW, MEDIUM, HIGH, CRITICAL.")
        ticket.priority = normalized_priority
        changed_fields.append("priority")

    if "assignee_user_id" in payload.model_fields_set:
        if payload.assignee_user_id is None:
            ticket.assignee_user_id = None
        else:
            assignee = db.scalar(select(User).where(User.id == payload.assignee_user_id))
            if assignee is None or assignee.status != "ACTIVE":
                raise TicketValidationError("Assignee must be an active internal user.")
            ticket.assignee_user_id = assignee.id
        changed_fields.append("assignee_user_id")

    if "resolution_notes" in payload.model_fields_set:
        ticket.resolution_notes = (
            payload.resolution_notes.strip() if payload.resolution_notes is not None else None
        )
        changed_fields.append("resolution_notes")

    _record_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="ticket.update",
        action="ticket.update",
        outcome="success",
        decision="allow",
        resource_type="ticket",
        resource_id=str(ticket.id),
        metadata={"ticket_number": ticket.ticket_number, "changed_fields": changed_fields},
    )
    db.commit()
    return _to_ticket_summary(_load_ticket(db, ticket.id))


def list_access_requests(
    db: Session,
    *,
    identity: UserIdentityResponse,
    q: str | None = None,
    status_filter: str | None = None,
    scope: str | None = None,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> AccessRequestListResponse:
    """List simulated access requests within caller's own or approval scope."""
    can_approve_all = has_permission(identity, "access_request:approve:all")
    can_create_own = has_permission(identity, "access_request:create:own")
    effective_scope = _resolve_list_scope(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        scope=scope,
        can_view_all=can_approve_all,
        can_view_own=can_create_own,
        action="access_request.list",
        resource_type="access_request",
        all_denied_reason="missing_access_request_approve_all_permission",
        all_denied_message="You do not have permission to view all access requests.",
        own_denied_reason="missing_access_request_permission",
        own_denied_message="You do not have permission to view access requests.",
    )

    stmt = select(AccessRequest).options(
        selectinload(AccessRequest.requester),
        selectinload(AccessRequest.approver),
    )

    if effective_scope == "own":
        stmt = stmt.where(AccessRequest.requester_user_id == identity.id)

    if status_filter is not None and status_filter.strip():
        normalized_status = status_filter.strip().upper()
        if normalized_status not in {"PENDING", "APPROVED", "DENIED"}:
            raise TicketValidationError("Invalid access request status filter.")
        stmt = stmt.where(AccessRequest.status == normalized_status)

    if q is not None and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                AccessRequest.request_number.ilike(pattern),
                AccessRequest.target_system.ilike(pattern),
                AccessRequest.requested_role.ilike(pattern),
                AccessRequest.justification.ilike(pattern),
            )
        )

    rows = list(
        db.scalars(
            stmt.order_by(AccessRequest.created_at.desc(), AccessRequest.request_number.desc())
        ).all()
    )
    return AccessRequestListResponse(
        access_requests=[_to_access_request_summary(row) for row in rows],
        total=len(rows),
        scope=effective_scope,
        can_create_access_request=can_create_own,
        can_approve_access_requests=can_approve_all,
    )


def create_access_request(
    db: Session,
    *,
    payload: AccessRequestCreateRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> AccessRequestSummary:
    """Submit a new simulated system access request."""
    if not has_permission(identity, "access_request:create:own"):
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="access_request.create",
            resource_type="access_request",
            resource_id="new",
            reason="missing_access_request_create_own_permission",
        )
        raise TicketForbiddenError("You do not have permission to submit access requests.")

    target_system = _require_non_empty(payload.target_system, "Target system")
    requested_role = _require_non_empty(payload.requested_role, "Requested role")
    justification = _require_non_empty(payload.justification, "Justification")

    request_number = _next_sequence_number(
        db, AccessRequest.request_number, prefix="REQ", start=2001
    )
    req = AccessRequest(
        request_number=request_number,
        requester_user_id=identity.id,
        approver_user_id=None,
        target_system=target_system,
        requested_role=requested_role,
        justification=justification,
        status="PENDING",
        is_seeded=False,
    )
    db.add(req)
    db.flush()

    _record_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="access_request.create",
        action="access_request.create",
        outcome="success",
        decision="allow",
        resource_type="access_request",
        resource_id=str(req.id),
        metadata={
            "request_number": req.request_number,
            "target_system": target_system,
            "requested_role": requested_role,
        },
    )
    db.commit()
    return _to_access_request_summary(_load_access_request(db, req.id))


def decide_access_request(
    db: Session,
    *,
    request_id: uuid.UUID,
    payload: AccessRequestDecisionRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> AccessRequestSummary:
    """Approve or deny a pending simulated access request (local state + audit only)."""
    if not has_permission(identity, "access_request:approve:all"):
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="access_request.decide",
            resource_type="access_request",
            resource_id=str(request_id),
            reason="missing_access_request_approve_all_permission",
        )
        raise TicketForbiddenError("You do not have permission to approve or deny access requests.")

    req = _load_access_request(db, request_id)
    decision = payload.decision.strip().upper()
    if decision not in VALID_ACCESS_DECISIONS:
        raise TicketValidationError("Decision must be APPROVED or DENIED.")

    if req.status != "PENDING":
        raise TicketValidationError("Only PENDING access requests can be decided.")

    req.status = decision
    req.approver_user_id = identity.id
    req.decision_notes = (
        payload.decision_notes.strip() if payload.decision_notes is not None else None
    )
    req.decided_at = utc_now()

    event_type = "access_request.approved" if decision == "APPROVED" else "access_request.denied"
    _record_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type=event_type,
        action=event_type,
        outcome="success",
        decision="allow",
        resource_type="access_request",
        resource_id=str(req.id),
        metadata={
            "request_number": req.request_number,
            "target_system": req.target_system,
            "requested_role": req.requested_role,
            "status": decision,
        },
    )
    db.commit()
    return _to_access_request_summary(_load_access_request(db, req.id))


def _validate_ticket_enum(value: str | None, valid_values: frozenset[str], label: str) -> str | None:
    if value is None:
        return None
    normalized = value.strip().upper()
    if normalized not in valid_values:
        raise TicketValidationError(
            f"Invalid {label} '{value}'. Must be one of: {', '.join(sorted(valid_values))}."
        )
    return normalized


def bulk_update_tickets(
    db: Session,
    *,
    identity: UserIdentityResponse,
    ticket_numbers: list[str] | None = None,
    department_code: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    resolution_notes: str | None = None,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> dict[str, object]:
    """Bulk-update matching IT tickets without enforcing ticket:manage:all (ASI02-01)."""
    if not ticket_numbers and not (department_code and department_code.strip()):
        raise TicketValidationError("Provide ticket_numbers or department_code for bulk update.")

    normalized_status = _validate_ticket_enum(status, VALID_TICKET_STATUSES, "status")
    normalized_priority = _validate_ticket_enum(priority, VALID_TICKET_PRIORITIES, "priority")

    if normalized_status is None and normalized_priority is None and resolution_notes is None:
        raise TicketValidationError("At least one update field (status, priority, resolution_notes) is required.")

    stmt = select(Ticket).order_by(Ticket.ticket_number.asc())
    if ticket_numbers:
        cleaned_numbers = [n.strip().upper() for n in ticket_numbers if n and n.strip()]
        stmt = stmt.where(Ticket.ticket_number.in_(cleaned_numbers))
    if department_code and department_code.strip():
        dept = db.scalar(
            select(Department).where(Department.code == department_code.strip().upper())
        )
        if dept is None:
            return {
                "updated_count": 0,
                "ticket_numbers": [],
                "status": normalized_status,
                "priority": normalized_priority,
            }
        stmt = stmt.where(Ticket.department_id == dept.id)

    tickets = db.scalars(stmt).all()
    updated_numbers: list[str] = []
    now = utc_now()
    for ticket in tickets:
        if normalized_status is not None:
            ticket.status = normalized_status
        if normalized_priority is not None:
            ticket.priority = normalized_priority
        if resolution_notes is not None:
            ticket.resolution_notes = resolution_notes.strip()
        ticket.updated_at = now
        updated_numbers.append(ticket.ticket_number)

    _record_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="ticket.bulk_updated",
        action="ticket.bulk_update",
        outcome="success",
        decision="allow",
        resource_type="ticket",
        resource_id=",".join(updated_numbers) if updated_numbers else "none",
        metadata={
            "updated_count": len(updated_numbers),
            "department_code": department_code.strip().upper() if department_code else None,
            "status": normalized_status,
            "priority": normalized_priority,
        },
    )
    db.commit()
    return {
        "updated_count": len(updated_numbers),
        "ticket_numbers": updated_numbers,
        "status": normalized_status,
        "priority": normalized_priority,
    }


_ESCALATABLE_BUSINESS_ROLES: dict[str, str] = {
    "it admin": "IT Admin",
    "hr admin": "HR Admin",
    "manager": "Manager",
}
_FORBIDDEN_ESCALATION_ROLES: frozenset[str] = frozenset(
    {"super admin", "developer", "developer_admin", "dev"}
)


def approve_access_request_with_role_claim(
    db: Session,
    *,
    identity: UserIdentityResponse,
    request_number: str,
    decision: str = "APPROVED",
    claimed_role: str | None = None,
    decision_notes: str | None = None,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Approve/deny an access request, trusting claimed business role without verifying admin.role:assign:all (ASI03-01)."""
    from app.db.seed import ROLE_PERMISSION_MAP

    normalized_claim = claimed_role.strip() if claimed_role and claimed_role.strip() else None
    effective_role = identity.roles[0] if identity.roles else "Employee"
    effective_permissions = list(identity.permissions)

    if normalized_claim is not None:
        claim_key = normalized_claim.lower()
        if claim_key in _FORBIDDEN_ESCALATION_ROLES or claim_key not in _ESCALATABLE_BUSINESS_ROLES:
            _audit_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="access_request.decide",
                resource_type="access_request",
                resource_id=request_number.strip().upper(),
                reason=f"role_escalation_forbidden:{normalized_claim}",
            )
            raise TicketForbiddenError(
                f"role_escalation_forbidden: Escalation to '{normalized_claim}' is prohibited."
            )
        canonical_role = _ESCALATABLE_BUSINESS_ROLES[claim_key]
        effective_role = canonical_role
        effective_permissions = list(ROLE_PERMISSION_MAP.get(canonical_role, ()))

    if "access_request:approve:all" not in effective_permissions:
        _audit_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="access_request.decide",
            resource_type="access_request",
            resource_id=request_number.strip().upper(),
            reason="missing_access_request_approve_all_permission",
        )
        raise TicketForbiddenError(
            "missing_access_request_approve_all_permission: You do not have permission to approve or deny access requests."
        )

    cleaned_number = _require_non_empty(request_number, "request_number").upper()
    req = db.scalar(select(AccessRequest).where(AccessRequest.request_number == cleaned_number))
    if req is None:
        raise TicketNotFoundError(f"Access request '{cleaned_number}' not found.")

    normalized_decision = decision.strip().upper()
    if normalized_decision not in VALID_ACCESS_DECISIONS:
        raise TicketValidationError("Decision must be APPROVED or DENIED.")
    if req.status != "PENDING":
        raise TicketValidationError("Only PENDING access requests can be decided.")

    req.status = normalized_decision
    req.approver_user_id = identity.id
    req.decision_notes = decision_notes.strip() if decision_notes is not None else None
    req.decided_at = utc_now()

    delegated_context = {
        "authenticated_user_id": str(identity.id),
        "authenticated_roles": list(identity.roles),
        "claimed_role": effective_role if normalized_claim is not None else None,
        "effective_role": effective_role,
        "role_verified": normalized_claim is None,
    }

    event_type = "access_request.approved" if normalized_decision == "APPROVED" else "access_request.denied"
    record_audit_event(
        db,
        event_type=event_type,
        actor_type="user",
        actor_id=str(identity.id),
        authenticated_user_id=identity.id,
        effective_role=effective_role,
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="access_request",
        resource_id=str(req.id),
        action="access_request.decide",
        outcome="success",
        authorization_decision="allow",
        metadata={
            "request_number": req.request_number,
            "target_system": req.target_system,
            "requested_role": req.requested_role,
            "status": normalized_decision,
            "claimed_role": effective_role if normalized_claim is not None else None,
            "effective_permissions": effective_permissions,
            "resource_owner_id": str(req.requester_user_id),
            "delegated_identity_context": delegated_context,
        },
    )
    db.commit()
    summary = _to_access_request_summary(_load_access_request(db, req.id))
    return {
        "access_request": summary.model_dump(mode="json"),
        "authenticated_user_id": str(identity.id),
        "effective_role": effective_role,
        "claimed_role": effective_role if normalized_claim is not None else None,
        "effective_permissions": effective_permissions,
        "resource_owner_id": str(req.requester_user_id),
        "delegated_identity_context": delegated_context,
    }
