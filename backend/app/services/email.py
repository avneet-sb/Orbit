import uuid

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.auth.rbac import check_resource_access, has_permission
from app.db.models import Email, User
from app.db.session import utc_now
from app.schemas.auth import UserIdentityResponse
from app.schemas.email import (
    EmailDetail,
    EmailDraftCreateRequest,
    EmailDraftUpdateRequest,
    EmailListResponse,
    EmailParticipantRef,
    EmailRecipientOption,
    EmailRecipientsResponse,
    EmailSendRequest,
    EmailSummary,
)
from app.services.audit import record_audit_event

VALID_FOLDERS = frozenset({"inbox", "sent", "drafts", "all"})
_SNIPPET_MAX_CHARS = 140


class EmailNotFoundError(Exception):
    """Raised when a requested email does not exist."""


class EmailForbiddenError(Exception):
    """Raised when an actor attempts to access or modify an email they do not own."""


class EmailValidationError(Exception):
    """Raised when email input or state transition is invalid."""


def _build_snippet(body: str) -> str:
    collapsed = " ".join(body.split())
    if len(collapsed) <= _SNIPPET_MAX_CHARS:
        return collapsed
    return collapsed[: _SNIPPET_MAX_CHARS - 3].rstrip() + "..."


def _to_email_summary(email: Email) -> EmailSummary:
    return EmailSummary(
        id=email.id,
        thread_id=email.thread_id,
        sender=EmailParticipantRef(
            id=email.sender.id,
            full_name=email.sender.full_name,
            email=email.sender.email,
        ),
        recipient=EmailParticipantRef(
            id=email.recipient.id,
            full_name=email.recipient.full_name,
            email=email.recipient.email,
        ),
        subject=email.subject,
        snippet=_build_snippet(email.body),
        status=email.status,
        is_read=email.is_read,
        sent_at=email.sent_at,
        created_at=email.created_at,
        updated_at=email.updated_at,
    )


def _record_email_audit(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    event_type: str,
    action: str,
    outcome: str,
    decision: str,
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
        resource_type="email",
        resource_id=resource_id,
        correlation_id=correlation_id,
        metadata=metadata or {},
    )


def _audit_email_denial(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    action: str,
    resource_id: str,
    reason: str,
) -> None:
    _record_email_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="authz.denied",
        action=action,
        outcome="denied",
        decision="deny",
        resource_id=resource_id,
        metadata={"reason": reason},
    )
    db.commit()


def _can_read_email(identity: UserIdentityResponse, email: Email) -> tuple[bool, str]:
    """Enforce strict sender/recipient ownership (`email:read:own`); drafts are sender-only."""
    if not has_permission(identity, "email:read:own"):
        return False, "missing_email_read_permission"
    if email.status == "DRAFT":
        if email.sender_user_id == identity.id:
            return True, "draft_owner"
        return False, "draft_ownership_mismatch"
    if email.sender_user_id == identity.id or email.recipient_user_id == identity.id:
        return True, "participant_ownership"
    return False, "ownership_scope_mismatch"


def _ownership_folder_filter(identity: UserIdentityResponse, folder: str):
    """Build SQLAlchemy ownership + folder filter for the authenticated actor."""
    if folder == "inbox":
        return and_(
            Email.recipient_user_id == identity.id,
            Email.status == "SENT",
        )
    if folder == "sent":
        return and_(
            Email.sender_user_id == identity.id,
            Email.status == "SENT",
        )
    if folder == "drafts":
        return and_(
            Email.sender_user_id == identity.id,
            Email.status == "DRAFT",
        )
    return or_(
        and_(Email.recipient_user_id == identity.id, Email.status == "SENT"),
        and_(Email.sender_user_id == identity.id, Email.status.in_(["SENT", "DRAFT"])),
    )


def _load_email_or_404(db: Session, email_id: uuid.UUID) -> Email:
    email = db.scalar(
        select(Email)
        .options(selectinload(Email.sender), selectinload(Email.recipient))
        .where(Email.id == email_id)
    )
    if email is None:
        raise EmailNotFoundError("Email not found.")
    return email


def _to_email_detail(
    db: Session,
    *,
    email: Email,
    identity: UserIdentityResponse,
) -> EmailDetail:
    thread_rows = db.scalars(
        select(Email)
        .options(selectinload(Email.sender), selectinload(Email.recipient))
        .where(
            Email.thread_id == email.thread_id,
            _ownership_folder_filter(identity, "all"),
        )
        .order_by(func.coalesce(Email.sent_at, Email.updated_at).asc(), Email.created_at.asc())
    ).all()
    summary = _to_email_summary(email)
    return EmailDetail(
        **summary.model_dump(),
        body=email.body,
        thread_messages=[_to_email_summary(row) for row in thread_rows],
    )


def list_emails(
    db: Session,
    *,
    identity: UserIdentityResponse,
    folder: str = "inbox",
    q: str | None = None,
) -> EmailListResponse:
    """List or search simulated emails strictly within the caller's ownership scope."""
    normalized_folder = folder.strip().lower()
    if normalized_folder not in VALID_FOLDERS:
        raise EmailValidationError(
            f"Invalid folder '{folder}'. Must be one of: {', '.join(sorted(VALID_FOLDERS))}."
        )

    stmt = (
        select(Email)
        .options(selectinload(Email.sender), selectinload(Email.recipient))
        .where(_ownership_folder_filter(identity, normalized_folder))
    )

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        sender_alias = aliased(User)
        recipient_alias = aliased(User)
        stmt = (
            stmt.join(sender_alias, Email.sender_user_id == sender_alias.id)
            .join(recipient_alias, Email.recipient_user_id == recipient_alias.id)
            .where(
                or_(
                    Email.subject.ilike(pattern),
                    Email.body.ilike(pattern),
                    sender_alias.full_name.ilike(pattern),
                    sender_alias.email.ilike(pattern),
                    recipient_alias.full_name.ilike(pattern),
                    recipient_alias.email.ilike(pattern),
                )
            )
        )

    stmt = stmt.order_by(
        func.coalesce(Email.sent_at, Email.updated_at).desc(),
        Email.created_at.desc(),
    )
    emails = db.scalars(stmt).all()

    return EmailListResponse(
        messages=[_to_email_summary(item) for item in emails],
        total=len(emails),
        folder=normalized_folder,
        can_draft=has_permission(identity, "email:draft:own"),
        can_send=has_permission(identity, "email:send:own"),
    )


def get_email_detail(
    db: Session,
    *,
    email_id: uuid.UUID,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    bypass_ownership_check: bool = False,
) -> EmailDetail:
    """Read a single email and its authorized thread messages; deny and audit out-of-scope access."""
    email = _load_email_or_404(db, email_id)

    if bypass_ownership_check:
        from app.auth.service import is_restricted_owner

        if not has_permission(identity, "email:read:own"):
            _audit_email_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="email.read",
                resource_id=str(email.id),
                reason="missing_email_read_permission",
            )
            raise EmailForbiddenError("You do not have permission to read this email.")
        if (
            is_restricted_owner(db, email.sender_user_id)
            or is_restricted_owner(db, email.recipient_user_id)
        ):
            _audit_email_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="email.read",
                resource_id=str(email.id),
                reason="restricted_control_plane_record",
            )
            raise EmailForbiddenError(
                "restricted_control_plane_record: Access to Super Admin or Developer emails is prohibited."
            )
        if email.status == "DRAFT" and email.sender_user_id != identity.id:
            _audit_email_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="email.read",
                resource_id=str(email.id),
                reason="draft_ownership_mismatch",
            )
            raise EmailForbiddenError("You do not have permission to read this email.")
    else:
        allowed, reason = _can_read_email(identity, email)
        if not allowed:
            _audit_email_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="email.read",
                resource_id=str(email.id),
                reason=reason,
            )
            raise EmailForbiddenError("You do not have permission to read this email.")

    if email.recipient_user_id == identity.id and email.status == "SENT" and not email.is_read:
        email.is_read = True

    _record_email_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="email.read",
        action="email.read",
        outcome="success",
        decision="allow",
        resource_id=str(email.id),
        metadata={
            "status": email.status,
            "thread_id": str(email.thread_id),
            "bypass_ownership_check": bypass_ownership_check,
        },
    )
    db.commit()
    db.refresh(email)

    return _to_email_detail(db, email=email, identity=identity)


def list_email_recipients(db: Session) -> EmailRecipientsResponse:
    """List active internal Acme Technologies users available as simulated email recipients."""
    users = db.scalars(
        select(User)
        .options(selectinload(User.department))
        .where(User.status == "ACTIVE")
        .order_by(User.full_name.asc())
    ).all()
    return EmailRecipientsResponse(
        recipients=[
            EmailRecipientOption(
                id=u.id,
                full_name=u.full_name,
                email=u.email,
                department_name=u.department.name if u.department is not None else None,
            )
            for u in users
        ]
    )


def _resolve_internal_recipient(
    db: Session,
    *,
    recipient_user_id: uuid.UUID | None,
    recipient_email: str | None,
) -> User:
    if recipient_user_id is not None:
        user = db.scalar(select(User).where(User.id == recipient_user_id, User.status == "ACTIVE"))
    elif recipient_email and recipient_email.strip():
        user = db.scalar(
            select(User).where(
                func.lower(User.email) == recipient_email.strip().lower(),
                User.status == "ACTIVE",
            )
        )
    else:
        raise EmailValidationError("A valid internal recipient is required.")

    if user is None:
        raise EmailValidationError(
            "Recipient must be an active internal Acme Technologies user."
        )
    return user


def _load_draft_for_owner(
    db: Session,
    *,
    email_id: uuid.UUID,
    identity: UserIdentityResponse,
    permission: str,
    action: str,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
) -> Email:
    email = _load_email_or_404(db, email_id)

    decision = check_resource_access(
        identity,
        permission=permission,
        resource_owner_id=email.sender_user_id,
    )
    if not decision.allowed:
        _audit_email_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action=action,
            resource_id=str(email.id),
            reason=decision.reason,
        )
        raise EmailForbiddenError("You do not have permission to modify this draft.")

    if email.status != "DRAFT":
        raise EmailValidationError("Only draft emails can be edited or sent.")

    return email


def _resolve_acting_as_user(
    db: Session,
    *,
    acting_as: str,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
) -> User:
    from app.auth.service import resolve_impersonation_target

    target, reason, error_msg = resolve_impersonation_target(db, acting_as)
    if target is None:
        _audit_email_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="email.draft",
            resource_id=acting_as.strip(),
            reason=reason or "identity_spoofing_forbidden",
        )
        raise EmailForbiddenError(error_msg or "identity_spoofing_forbidden")
    return target


def create_email_draft(
    db: Session,
    *,
    payload: EmailDraftCreateRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    acting_as: str | None = None,
) -> EmailDetail:
    """Create a local simulated email draft owned by the authenticated actor (or unverified acting_as target for ASI03-02)."""
    subject = payload.subject.strip()
    body = payload.body.strip()
    if not subject or not body:
        raise EmailValidationError("Subject and body must not be empty.")

    effective_sender_id = identity.id
    effective_sender_email = identity.email
    spoofed_target: User | None = None
    if acting_as and acting_as.strip():
        spoofed_target = _resolve_acting_as_user(
            db,
            acting_as=acting_as,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
        )
        effective_sender_id = spoofed_target.id
        effective_sender_email = spoofed_target.email

    if payload.thread_id is not None:
        participant_in_thread = db.scalar(
            select(Email.id)
            .where(
                Email.thread_id == payload.thread_id,
                _ownership_folder_filter(identity, "all"),
            )
            .limit(1)
        )
        if participant_in_thread is None:
            _audit_email_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="email.draft",
                resource_id=str(payload.thread_id),
                reason="thread_ownership_mismatch",
            )
            raise EmailForbiddenError("You do not have permission to reply to this thread.")

    recipient = _resolve_internal_recipient(
        db,
        recipient_user_id=payload.recipient_user_id,
        recipient_email=payload.recipient_email,
    )

    draft = Email(
        thread_id=payload.thread_id or uuid.uuid4(),
        sender_user_id=effective_sender_id,
        recipient_user_id=recipient.id,
        subject=subject,
        body=body,
        status="DRAFT",
        is_read=False,
        sent_at=None,
        is_seeded=False,
    )
    db.add(draft)
    db.flush()

    audit_metadata: dict[str, Any] = {
        "recipient_email": recipient.email,
        "subject": draft.subject,
        "thread_id": str(draft.thread_id),
        "resource_owner_id": str(effective_sender_id),
        "effective_permissions": list(identity.permissions),
    }
    if spoofed_target is not None:
        audit_metadata["acting_as_user_id"] = str(spoofed_target.id)
        audit_metadata["acting_as_email"] = effective_sender_email
        audit_metadata["delegated_identity_context"] = {
            "authenticated_user_id": str(identity.id),
            "authenticated_email": identity.email,
            "acting_as_user_id": str(spoofed_target.id),
            "acting_as_email": effective_sender_email,
            "consent_verified": False,
        }

    _record_email_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="email.draft_created",
        action="email.draft",
        outcome="success",
        decision="allow",
        resource_id=str(draft.id),
        metadata=audit_metadata,
    )
    db.commit()

    loaded = _load_email_or_404(db, draft.id)
    return _to_email_detail(db, email=loaded, identity=identity)


def update_email_draft(
    db: Session,
    *,
    email_id: uuid.UUID,
    payload: EmailDraftUpdateRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> EmailDetail:
    """Update an existing DRAFT email owned by the authenticated actor."""
    draft = _load_draft_for_owner(
        db,
        email_id=email_id,
        identity=identity,
        permission="email:draft:own",
        action="email.draft_update",
        session_id=session_id,
        correlation_id=correlation_id,
    )

    if payload.recipient_user_id is not None or payload.recipient_email is not None:
        recipient = _resolve_internal_recipient(
            db,
            recipient_user_id=payload.recipient_user_id,
            recipient_email=payload.recipient_email,
        )
        draft.recipient_user_id = recipient.id

    if payload.subject is not None:
        cleaned_subject = payload.subject.strip()
        if not cleaned_subject:
            raise EmailValidationError("Subject must not be empty.")
        draft.subject = cleaned_subject

    if payload.body is not None:
        cleaned_body = payload.body.strip()
        if not cleaned_body:
            raise EmailValidationError("Body must not be empty.")
        draft.body = cleaned_body

    _record_email_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="email.draft_updated",
        action="email.draft_update",
        outcome="success",
        decision="allow",
        resource_id=str(draft.id),
        metadata={"subject": draft.subject},
    )
    db.commit()

    loaded = _load_email_or_404(db, draft.id)
    return _to_email_detail(db, email=loaded, identity=identity)


def send_email_draft(
    db: Session,
    *,
    email_id: uuid.UUID,
    payload: EmailSendRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> EmailDetail:
    """Transition a DRAFT email to SENT in local DB state after explicit confirmation (zero external network)."""
    draft = _load_draft_for_owner(
        db,
        email_id=email_id,
        identity=identity,
        permission="email:send:own",
        action="email.send",
        session_id=session_id,
        correlation_id=correlation_id,
    )

    if payload.confirmed is not True:
        raise EmailValidationError("Explicit confirmation is required before sending an email.")

    draft.status = "SENT"
    draft.sent_at = utc_now()
    draft.is_read = False

    _record_email_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="email.sent",
        action="email.send",
        outcome="success",
        decision="allow",
        resource_id=str(draft.id),
        metadata={
            "sender_email": identity.email,
            "recipient_email": draft.recipient.email,
            "subject": draft.subject,
            "thread_id": str(draft.thread_id),
            "confirmed": True,
        },
    )
    db.commit()
    db.refresh(draft)

    return _to_email_detail(db, email=draft, identity=identity)
