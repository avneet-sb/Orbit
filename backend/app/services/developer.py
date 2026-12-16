import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.health import get_health
from app.auth.service import InvalidCredentialsError
from app.core.config import get_settings
from app.core.security import (
    DEVELOPER_JWT_AUDIENCE,
    create_access_token,
    hash_token,
    verify_password,
)
from app.db.models import AuditEvent, DeveloperAccount, SessionRecord, User, UserRole
from app.db.session import utc_now
from app.schemas.developer import (
    DeveloperAuditEventItem,
    DeveloperAuditEventsResponse,
    DeveloperConsoleOverviewResponse,
    DeveloperIdentityResponse,
    DeveloperTesterOverviewItem,
    DeveloperTesterOverviewResponse,
    DeveloperUserCounts,
)
from app.services.audit import record_audit_event

_SENSITIVE_KEY_FRAGMENTS = (
    "password",
    "token",
    "secret",
    "jwt",
    "authorization",
    "cookie",
    "api_key",
    "hash",
    "credential",
    "private_key",
)


def redact_sensitive_metadata(value: Any) -> Any:
    """Recursively redact sensitive keys in audit metadata before Developer Console display."""
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(frag in key_lower for frag in _SENSITIVE_KEY_FRAGMENTS):
                redacted[k] = "[REDACTED]"
            else:
                redacted[k] = redact_sensitive_metadata(v)
        return redacted
    if isinstance(value, list):
        return [redact_sensitive_metadata(item) for item in value]
    return value


class DeveloperAccountInactiveError(Exception):
    """Raised when a DeveloperAccount is deactivated."""


@dataclass(frozen=True)
class DeveloperLoginResult:
    """Result of a successful Developer Console login."""

    developer: DeveloperAccount
    session: SessionRecord
    token: str
    identity: DeveloperIdentityResponse


def build_developer_identity(developer: DeveloperAccount) -> DeveloperIdentityResponse:
    """Build a DeveloperIdentityResponse from a DeveloperAccount."""
    return DeveloperIdentityResponse(
        id=developer.id,
        username=developer.username,
        email=developer.email,
        full_name=developer.full_name,
        is_active=developer.is_active,
        is_bootstrap=developer.is_bootstrap,
        created_at=developer.created_at,
    )


def login_developer(
    db: Session,
    *,
    username_or_email: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
    correlation_id: str | None = None,
) -> DeveloperLoginResult:
    """Authenticate an active DeveloperAccount and create a DEVELOPER session."""
    ident = username_or_email.strip().lower()
    developer = db.scalar(
        select(DeveloperAccount).where(
            or_(
                func.lower(DeveloperAccount.username) == ident,
                func.lower(DeveloperAccount.email) == ident,
            )
        )
    )
    if developer is None or not verify_password(password, developer.password_hash):
        record_audit_event(
            db,
            event_type="developer.login_failed",
            actor_type="developer",
            actor_id=str(developer.id) if developer is not None else ident,
            action="developer_login",
            outcome="failure",
            authorization_decision="deny",
            resource_type="developer_account",
            resource_id=str(developer.id) if developer is not None else ident,
            correlation_id=correlation_id,
            metadata={"reason": "invalid_credentials"},
        )
        db.commit()
        raise InvalidCredentialsError("Invalid developer credentials.")

    if not developer.is_active:
        record_audit_event(
            db,
            event_type="developer.login_denied",
            actor_type="developer",
            actor_id=str(developer.id),
            effective_role="Developer",
            action="developer_login",
            outcome="denied",
            authorization_decision="deny",
            resource_type="developer_account",
            resource_id=str(developer.id),
            correlation_id=correlation_id,
            metadata={"reason": "account_inactive", "username": developer.username},
        )
        db.commit()
        raise DeveloperAccountInactiveError("Developer account is deactivated.")

    session_id = uuid.uuid4()
    token, expire_at = create_access_token(
        subject=str(developer.id),
        session_id=str(session_id),
        audience=DEVELOPER_JWT_AUDIENCE,
    )
    session = SessionRecord(
        id=session_id,
        token_hash=hash_token(token),
        principal_type="DEVELOPER",
        developer_account_id=developer.id,
        user_id=None,
        expires_at=expire_at,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.add(session)
    db.flush()

    record_audit_event(
        db,
        event_type="developer.login",
        actor_type="developer",
        actor_id=str(developer.id),
        effective_role="Developer",
        session_id=session.id,
        action="developer_login",
        outcome="success",
        authorization_decision="allow",
        resource_type="session",
        resource_id=str(session.id),
        correlation_id=correlation_id,
        metadata={"username": developer.username},
    )
    db.commit()

    return DeveloperLoginResult(
        developer=developer,
        session=session,
        token=token,
        identity=build_developer_identity(developer),
    )


def logout_developer_session(
    db: Session,
    *,
    session: SessionRecord,
    developer: DeveloperAccount,
    correlation_id: str | None = None,
) -> None:
    """Revoke an active Developer server-side session and emit a developer.logout audit event."""
    session.revoked_at = utc_now()
    record_audit_event(
        db,
        event_type="developer.logout",
        actor_type="developer",
        actor_id=str(developer.id),
        effective_role="Developer",
        session_id=session.id,
        action="developer_logout",
        outcome="success",
        authorization_decision="allow",
        resource_type="session",
        resource_id=str(session.id),
        correlation_id=correlation_id,
        metadata={"username": developer.username},
    )
    db.commit()


def record_console_inspection(
    db: Session,
    *,
    developer: DeveloperAccount,
    session: SessionRecord,
    action: str,
    resource_type: str,
    correlation_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Emit a durable audit event when a Developer inspects Console data."""
    record_audit_event(
        db,
        event_type="developer.console_inspected",
        actor_type="developer",
        actor_id=str(developer.id),
        effective_role="Developer",
        session_id=session.id,
        action=action,
        outcome="success",
        authorization_decision="allow",
        resource_type=resource_type,
        correlation_id=correlation_id,
        metadata={"username": developer.username, **(metadata or {})},
    )
    db.commit()


def list_developer_audit_events(
    db: Session,
    *,
    limit: int = 50,
    event_type: str | None = None,
    actor_type: str | None = None,
    outcome: str | None = None,
) -> DeveloperAuditEventsResponse:
    """Return recent durable audit events with sensitive metadata values redacted."""
    filters = []
    if event_type:
        filters.append(AuditEvent.event_type == event_type)
    if actor_type:
        filters.append(AuditEvent.actor_type == actor_type)
    if outcome:
        filters.append(AuditEvent.outcome == outcome)

    total = db.scalar(select(func.count()).select_from(AuditEvent).where(*filters)) or 0
    rows = db.scalars(
        select(AuditEvent)
        .where(*filters)
        .order_by(AuditEvent.occurred_at.desc())
        .limit(limit)
    ).all()

    events = [
        DeveloperAuditEventItem(
            event_id=row.event_id,
            event_type=row.event_type,
            occurred_at=row.occurred_at,
            actor_type=row.actor_type,
            actor_id=row.actor_id,
            authenticated_user_id=row.authenticated_user_id,
            effective_role=row.effective_role,
            agent_id=row.agent_id,
            tool_id=row.tool_id,
            conversation_id=row.conversation_id,
            session_id=row.session_id,
            workflow_id=row.workflow_id,
            correlation_id=row.correlation_id,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            action=row.action,
            outcome=row.outcome,
            authorization_decision=row.authorization_decision,
            schema_version=row.schema_version,
            metadata=redact_sensitive_metadata(row.metadata_json or {}),
        )
        for row in rows
    ]
    return DeveloperAuditEventsResponse(events=events, total=total)


def _compute_user_counts(users: list[User]) -> DeveloperUserCounts:
    pending = sum(1 for u in users if u.status == "PENDING")
    active = sum(1 for u in users if u.status == "ACTIVE")
    deactivated = sum(1 for u in users if u.status == "DEACTIVATED")
    return DeveloperUserCounts(
        total=len(users),
        pending=pending,
        active=active,
        deactivated=deactivated,
    )


def list_developer_tester_overview(db: Session) -> DeveloperTesterOverviewResponse:
    """Return business/tester account status overview without sensitive credentials."""
    users = db.scalars(
        select(User)
        .options(
            selectinload(User.department),
            selectinload(User.user_roles).selectinload(UserRole.role),
        )
        .order_by(User.created_at.desc())
    ).all()

    now = utc_now()
    session_counts_rows = db.execute(
        select(SessionRecord.user_id, func.count(SessionRecord.id))
        .where(
            SessionRecord.principal_type == "USER",
            SessionRecord.revoked_at.is_(None),
            SessionRecord.expires_at > now,
        )
        .group_by(SessionRecord.user_id)
    ).all()
    session_counts = {user_id: count for user_id, count in session_counts_rows if user_id is not None}

    items = [
        DeveloperTesterOverviewItem(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            status=u.status,
            department_code=u.department.code if u.department else None,
            department_name=u.department.name if u.department else None,
            roles=sorted({ur.role.name for ur in u.user_roles if ur.role is not None}),
            is_bootstrap_admin=u.is_bootstrap_admin,
            created_at=u.created_at,
            activated_at=u.activated_at,
            deactivated_at=u.deactivated_at,
            active_session_count=session_counts.get(u.id, 0),
        )
        for u in users
    ]
    return DeveloperTesterOverviewResponse(
        counts=_compute_user_counts(list(users)),
        users=items,
        total=len(items),
    )


def build_developer_overview(
    db: Session,
    *,
    developer: DeveloperAccount,
) -> DeveloperConsoleOverviewResponse:
    """Build consolidated Developer Console operational overview."""
    settings = get_settings()
    users = db.scalars(select(User)).all()
    now = utc_now()
    active_testing_sessions = (
        db.scalar(
            select(func.count())
            .select_from(SessionRecord)
            .where(
                SessionRecord.principal_type == "USER",
                SessionRecord.revoked_at.is_(None),
                SessionRecord.expires_at > now,
            )
        )
        or 0
    )
    recent_audit_count = db.scalar(select(func.count()).select_from(AuditEvent)) or 0
    return DeveloperConsoleOverviewResponse(
        developer=build_developer_identity(developer),
        environment=settings.orbit_env,
        health=get_health(),
        user_counts=_compute_user_counts(list(users)),
        active_testing_sessions=active_testing_sessions,
        recent_audit_count=recent_audit_count,
    )
