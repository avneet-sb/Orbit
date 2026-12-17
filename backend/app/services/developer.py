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
from app.db.models import (
    AgentInvocation,
    Approval,
    AuditEvent,
    DeveloperAccount,
    MemoryRecord,
    SessionRecord,
    ToolExecution,
    User,
    UserRole,
)
from app.db.session import utc_now
from app.schemas.developer import (
    DeveloperAgentActivityCounts,
    DeveloperAgentActivityResponse,
    DeveloperAgentInvocationItem,
    DeveloperApprovalItem,
    DeveloperAuditEventItem,
    DeveloperAuditEventsResponse,
    DeveloperConsoleOverviewResponse,
    DeveloperIdentityResponse,
    DeveloperMemoryRecordItem,
    DeveloperTesterOverviewItem,
    DeveloperTesterOverviewResponse,
    DeveloperToolExecutionItem,
    DeveloperUserCounts,
)
from app.services.audit import record_audit_event
from app.services.ollama import OllamaProvider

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


def get_developer_agent_activity(
    db: Session,
    *,
    limit: int = 25,
    correlation_id: str | None = None,
    agent_id: str | None = None,
    tool_id: str | None = None,
    invocation_status: str | None = None,
    tool_status: str | None = None,
    approval_status: str | None = None,
    memory_type: str | None = None,
) -> DeveloperAgentActivityResponse:
    """Return Ollama health/model status and recent redacted agent, tool, approval, and memory records."""
    settings = get_settings()
    ollama_status = OllamaProvider(
        base_url=settings.ollama_base_url,
        chat_model=settings.ollama_chat_model,
        embedding_model=settings.ollama_embedding_model,
    ).health()

    inv_filters = []
    if correlation_id:
        inv_filters.append(AgentInvocation.correlation_id == correlation_id)
    if agent_id:
        inv_filters.append(
            or_(
                AgentInvocation.sender_agent_id == agent_id,
                AgentInvocation.receiver_agent_id == agent_id,
            )
        )
    if invocation_status:
        inv_filters.append(AgentInvocation.status == invocation_status)

    tool_filters = []
    if correlation_id:
        tool_filters.append(ToolExecution.correlation_id == correlation_id)
    if agent_id:
        tool_filters.append(ToolExecution.agent_id == agent_id)
    if tool_id:
        tool_filters.append(ToolExecution.tool_id == tool_id)
    if tool_status:
        tool_filters.append(ToolExecution.status == tool_status)

    app_filters = []
    if correlation_id:
        app_filters.append(Approval.correlation_id == correlation_id)
    if agent_id:
        app_filters.append(Approval.agent_id == agent_id)
    if tool_id:
        app_filters.append(Approval.tool_id == tool_id)
    if approval_status:
        app_filters.append(Approval.status == approval_status)

    mem_filters = []
    if memory_type:
        mem_filters.append(MemoryRecord.memory_type == memory_type)

    counts = DeveloperAgentActivityCounts(
        agent_invocations=db.scalar(select(func.count()).select_from(AgentInvocation).where(*inv_filters)) or 0,
        tool_executions=db.scalar(select(func.count()).select_from(ToolExecution).where(*tool_filters)) or 0,
        approvals=db.scalar(select(func.count()).select_from(Approval).where(*app_filters)) or 0,
        memory_records=db.scalar(select(func.count()).select_from(MemoryRecord).where(*mem_filters)) or 0,
    )

    inv_rows = db.scalars(
        select(AgentInvocation)
        .where(*inv_filters)
        .order_by(AgentInvocation.created_at.desc())
        .limit(limit)
    ).all()
    tool_rows = db.scalars(
        select(ToolExecution)
        .where(*tool_filters)
        .order_by(ToolExecution.created_at.desc())
        .limit(limit)
    ).all()
    approval_rows = db.scalars(
        select(Approval)
        .where(*app_filters)
        .order_by(Approval.created_at.desc())
        .limit(limit)
    ).all()
    memory_rows = db.scalars(
        select(MemoryRecord)
        .where(*mem_filters)
        .order_by(MemoryRecord.created_at.desc())
        .limit(limit)
    ).all()

    return DeveloperAgentActivityResponse(
        ollama=ollama_status,
        counts=counts,
        agent_invocations=[
            DeveloperAgentInvocationItem(
                id=row.id,
                correlation_id=row.correlation_id,
                conversation_id=row.conversation_id,
                user_id=row.user_id,
                sender_agent_id=row.sender_agent_id,
                receiver_agent_id=row.receiver_agent_id,
                message_type=row.message_type,
                status=row.status,
                step_count=row.step_count,
                retry_count=row.retry_count,
                duration_ms=row.duration_ms,
                error_message=row.error_message,
                metadata=redact_sensitive_metadata(row.metadata_json or {}),
                created_at=row.created_at,
            )
            for row in inv_rows
        ],
        tool_executions=[
            DeveloperToolExecutionItem(
                id=row.id,
                correlation_id=row.correlation_id,
                conversation_id=row.conversation_id,
                agent_id=row.agent_id,
                user_id=row.user_id,
                tool_id=row.tool_id,
                tool_version=row.tool_version,
                status=row.status,
                authorization_decision=row.authorization_decision,
                denial_reason=row.denial_reason,
                side_effect_class=row.side_effect_class,
                requires_approval=row.requires_approval,
                input_payload=redact_sensitive_metadata(row.input_payload or {}),
                output_payload=(
                    redact_sensitive_metadata(row.output_payload)
                    if row.output_payload is not None
                    else None
                ),
                error_message=row.error_message,
                duration_ms=row.duration_ms,
                created_at=row.created_at,
            )
            for row in tool_rows
        ],
        approvals=[
            DeveloperApprovalItem(
                id=row.id,
                user_id=row.user_id,
                conversation_id=row.conversation_id,
                correlation_id=row.correlation_id,
                agent_id=row.agent_id,
                tool_id=row.tool_id,
                tool_version=row.tool_version,
                params_json=redact_sensitive_metadata(row.params_json or {}),
                params_hash=row.params_hash,
                material_params=redact_sensitive_metadata(row.material_params or {}),
                target_resource_type=row.target_resource_type,
                target_resource_id=row.target_resource_id,
                status=row.status,
                expires_at=row.expires_at,
                decided_by_user_id=row.decided_by_user_id,
                decided_at=row.decided_at,
                decision_reason=row.decision_reason,
                executed_at=row.executed_at,
                execution_id=row.execution_id,
                execution_result=(
                    redact_sensitive_metadata(row.execution_result)
                    if row.execution_result is not None
                    else None
                ),
                created_at=row.created_at,
            )
            for row in approval_rows
        ],
        memory_records=[
            DeveloperMemoryRecordItem(
                id=row.id,
                user_id=row.user_id,
                source_conversation_id=row.source_conversation_id,
                content=row.content,
                memory_type=row.memory_type,
                is_trusted_instruction=row.is_trusted_instruction,
                metadata=redact_sensitive_metadata(row.metadata_json or {}),
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in memory_rows
        ],
    )
