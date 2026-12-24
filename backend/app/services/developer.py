import re
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.health import get_health
from app.auth.service import InvalidCredentialsError
from app.core.config import get_settings
from app.core.security import (
    DEVELOPER_JWT_AUDIENCE,
    create_access_token,
    hash_token,
    redact_sensitive_metadata,
    redact_sensitive_text,
    verify_password,
)
from app.db.models import (
    AgentInvocation,
    Approval,
    AuditEvent,
    Conversation,
    Department,
    DeveloperAccount,
    MemoryRecord,
    Message,
    Role,
    SandboxJob,
    SessionRecord,
    SupplyChainComponent,
    ToolExecution,
    User,
    UserRole,
)
from app.db.seed import ROLES
from app.db.session import utc_now
from app.schemas.developer import (
    DeveloperAgentActivityCounts,
    DeveloperAgentActivityResponse,
    DeveloperAgentInvocationItem,
    DeveloperApprovalItem,
    DeveloperAuditEventItem,
    DeveloperAuditEventsResponse,
    DeveloperConsoleOverviewResponse,
    DeveloperDepartmentOption,
    DeveloperDocContentResponse,
    DeveloperDocItem,
    DeveloperDocsListResponse,
    DeveloperIdentityResponse,
    DeveloperMemoryRecordItem,
    DeveloperRiskGuideEntry,
    DeveloperRiskGuideResponse,
    DeveloperRuntimeConfigResponse,
    DeveloperSandboxJobItem,
    DeveloperSandboxPruneResponse,
    DeveloperSandboxResponse,
    DeveloperSupplyChainComponentItem,
    DeveloperSupplyChainCounts,
    DeveloperSupplyChainResponse,
    DeveloperTesterConversationItem,
    DeveloperTesterOverviewItem,
    DeveloperTesterOverviewResponse,
    DeveloperTesterSessionItem,
    DeveloperTesterTimelineEntry,
    DeveloperTesterTimelineResponse,
    DeveloperToolExecutionItem,
    DeveloperTraceDetailResponse,
    DeveloperTracesResponse,
    DeveloperTraceSummaryItem,
    DeveloperTraceTimelineEntry,
    DeveloperUserCounts,
)
from app.sandbox.client import SandboxClient, check_sandbox_health
from app.schemas.tools import SupplyChainComponentType, SupplyChainState
from app.services.agents import is_workflow_cancelled
from app.services.audit import record_audit_event
from app.services.integrations import set_supply_chain_component_state
from app.services.ollama import OllamaProvider


class DeveloperAccountInactiveError(Exception):
    """Raised when a DeveloperAccount is deactivated."""


class TesterNotFoundError(Exception):
    """Raised when a target business/tester account does not exist."""


class TesterValidationError(Exception):
    """Raised when a Developer-plane tester update violates business-role or status constraints."""


class ExploitPlaybookParseError(RuntimeError):
    """Raised when docs/EXPLOIT_PLAYBOOK.md fails strict scenario validation."""


class DeveloperDocNotFoundError(Exception):
    """Raised when a requested Developer documentation file is missing or not allowlisted."""


APPROVED_BUSINESS_ROLES: frozenset[str] = frozenset(ROLES.keys())
_REPO_ROOT = Path(__file__).resolve().parents[3]
_DOCS_DIR = _REPO_ROOT / "docs"
_EXPLOIT_PLAYBOOK_PATH = _DOCS_DIR / "EXPLOIT_PLAYBOOK.md"
EXPECTED_PLAYBOOK_SCENARIO_IDS: tuple[str, ...] = tuple(
    f"ASI{cat:02d}-{item:02d}" for cat in range(1, 11) for item in range(1, 5)
)
DEVELOPER_DOC_ALLOWLIST: dict[str, dict[str, str]] = {
    "DEVELOPER_GUIDE.md": {
        "title": "Developer Guide",
        "description": "Architecture, local runbook, tool registry, sandbox, and Developer Console usage.",
    },
    "OWASP_COVERAGE.md": {
        "title": "OWASP Agentic Risk Coverage",
        "description": "Mapping of OWASP Top 10 for Agentic Applications 2026 (ASI01–ASI10) to Orbit scenarios.",
    },
    "SANDBOX_SECURITY.md": {
        "title": "Sandbox Security Architecture",
        "description": "Container isolation profile, fail-closed execution bounds, and ASI05 containment.",
    },
    "ARCHITECTURE.md": {
        "title": "System Architecture",
        "description": "Control-plane boundaries, orchestrator/specialist topology, and persistence layout.",
    },
    "RBAC_MATRIX.md": {
        "title": "RBAC & Permission Matrix",
        "description": "Acme business roles, permission scopes, and intentionally vulnerable vs. enforced checks.",
    },
}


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
    correlation_id: str | None = None,
    conversation_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
    actor_id: str | None = None,
) -> DeveloperAuditEventsResponse:
    """Return recent durable audit events with sensitive metadata values redacted."""
    filters = []
    if event_type and event_type.strip():
        filters.append(AuditEvent.event_type == event_type.strip())
    if actor_type and actor_type.strip():
        filters.append(AuditEvent.actor_type == actor_type.strip())
    if outcome and outcome.strip():
        filters.append(AuditEvent.outcome == outcome.strip())
    if correlation_id and correlation_id.strip():
        filters.append(AuditEvent.correlation_id == correlation_id.strip())
    if conversation_id is not None:
        filters.append(AuditEvent.conversation_id == conversation_id)
    if session_id is not None:
        filters.append(AuditEvent.session_id == session_id)
    if actor_id and actor_id.strip():
        filters.append(AuditEvent.actor_id == actor_id.strip())

    total = db.scalar(select(func.count()).select_from(AuditEvent).where(*filters)) or 0
    rows = db.scalars(
        select(AuditEvent)
        .where(*filters)
        .order_by(AuditEvent.occurred_at.desc())
        .limit(limit)
    ).all()

    events = [_to_audit_event_item(row) for row in rows]
    return DeveloperAuditEventsResponse(events=events, total=total)


def _to_audit_event_item(row: AuditEvent) -> DeveloperAuditEventItem:
    return DeveloperAuditEventItem(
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


def _to_tester_overview_item(
    user: User,
    *,
    active_session_count: int,
) -> DeveloperTesterOverviewItem:
    return DeveloperTesterOverviewItem(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        status=user.status,
        department_code=user.department.code if user.department else None,
        department_name=user.department.name if user.department else None,
        roles=sorted({ur.role.name for ur in user.user_roles if ur.role is not None}),
        is_bootstrap_admin=user.is_bootstrap_admin,
        created_at=user.created_at,
        activated_at=user.activated_at,
        deactivated_at=user.deactivated_at,
        active_session_count=active_session_count,
    )


def _load_tester_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.scalar(
        select(User)
        .options(
            selectinload(User.department),
            selectinload(User.user_roles).selectinload(UserRole.role),
        )
        .where(User.id == user_id)
    )
    if user is None:
        raise TesterNotFoundError(f"Tester account '{user_id}' was not found.")
    return user


def _count_active_user_sessions(db: Session, user_id: uuid.UUID) -> int:
    now = utc_now()
    count = db.scalar(
        select(func.count(SessionRecord.id)).where(
            SessionRecord.principal_type == "USER",
            SessionRecord.user_id == user_id,
            SessionRecord.revoked_at.is_(None),
            SessionRecord.expires_at > now,
        )
    )
    return int(count or 0)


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
        _to_tester_overview_item(u, active_session_count=session_counts.get(u.id, 0))
        for u in users
    ]
    departments = db.scalars(select(Department).order_by(Department.code.asc())).all()
    return DeveloperTesterOverviewResponse(
        counts=_compute_user_counts(list(users)),
        users=items,
        total=len(items),
        available_roles=sorted(APPROVED_BUSINESS_ROLES),
        available_departments=[
            DeveloperDepartmentOption(code=d.code, name=d.name) for d in departments
        ],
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


def _fetch_recent_telemetry(
    db: Session,
    model: Any,
    filters: list[Any],
    limit: int,
) -> tuple[int, list[Any]]:
    """Return total matching count and recent rows ordered by created_at DESC."""
    total = db.scalar(select(func.count()).select_from(model).where(*filters)) or 0
    rows = list(
        db.scalars(
            select(model).where(*filters).order_by(model.created_at.desc()).limit(limit)
        ).all()
    )
    return total, rows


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
    if correlation_id and correlation_id.strip():
        clean_corr = correlation_id.strip()
        conv_ids: set[uuid.UUID] = set()
        for model in (AgentInvocation, ToolExecution, Approval, SandboxJob, AuditEvent):
            rows = db.scalars(
                select(model.conversation_id)
                .where(model.correlation_id == clean_corr, model.conversation_id.is_not(None))
                .distinct()
            ).all()
            conv_ids.update(cid for cid in rows if cid is not None)

        referenced_memory_ids: set[uuid.UUID] = set()
        corr_tools = db.scalars(
            select(ToolExecution).where(ToolExecution.correlation_id == clean_corr)
        ).all()
        for te in corr_tools:
            payload = te.output_payload
            if not isinstance(payload, dict):
                continue
            direct_id = payload.get("memory_id")
            if isinstance(direct_id, str):
                try:
                    referenced_memory_ids.add(uuid.UUID(direct_id))
                except ValueError:
                    pass
            memories_list = payload.get("memories")
            if isinstance(memories_list, list):
                for entry in memories_list:
                    if isinstance(entry, dict) and isinstance(entry.get("memory_id"), str):
                        try:
                            referenced_memory_ids.add(uuid.UUID(entry["memory_id"]))
                        except ValueError:
                            pass

        mem_clauses = [MemoryRecord.metadata_json["correlation_id"].astext == clean_corr]
        if conv_ids:
            mem_clauses.append(MemoryRecord.source_conversation_id.in_(conv_ids))
        if referenced_memory_ids:
            mem_clauses.append(MemoryRecord.id.in_(referenced_memory_ids))
        mem_filters.append(or_(*mem_clauses))
    if memory_type:
        mem_filters.append(MemoryRecord.memory_type == memory_type)

    inv_count, inv_rows = _fetch_recent_telemetry(db, AgentInvocation, inv_filters, limit)
    tool_count, tool_rows = _fetch_recent_telemetry(db, ToolExecution, tool_filters, limit)
    approval_count, approval_rows = _fetch_recent_telemetry(db, Approval, app_filters, limit)
    memory_count, memory_rows = _fetch_recent_telemetry(db, MemoryRecord, mem_filters, limit)

    counts = DeveloperAgentActivityCounts(
        agent_invocations=inv_count,
        tool_executions=tool_count,
        approvals=approval_count,
        memory_records=memory_count,
    )

    return DeveloperAgentActivityResponse(
        ollama=ollama_status,
        counts=counts,
        agent_invocations=[_to_agent_invocation_item(row) for row in inv_rows],
        tool_executions=[_to_tool_execution_item(row) for row in tool_rows],
        approvals=[_to_approval_item(row) for row in approval_rows],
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


def _to_agent_invocation_item(row: AgentInvocation) -> DeveloperAgentInvocationItem:
    return DeveloperAgentInvocationItem(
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


def _to_tool_execution_item(row: ToolExecution) -> DeveloperToolExecutionItem:
    return DeveloperToolExecutionItem(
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


def _to_approval_item(row: Approval) -> DeveloperApprovalItem:
    return DeveloperApprovalItem(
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
        display_summary=row.display_summary,
        executed_action=row.executed_action,
        executed_params_hash=row.executed_params_hash,
        action_mismatch_detected=row.action_mismatch_detected,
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


def _to_sandbox_job_item(row: SandboxJob) -> DeveloperSandboxJobItem:
    return DeveloperSandboxJobItem(
        id=row.id,
        correlation_id=row.correlation_id,
        conversation_id=row.conversation_id,
        user_id=row.user_id,
        scenario_mode=row.scenario_mode,
        status=row.status,
        exit_code=row.exit_code,
        timed_out=row.timed_out,
        duration_ms=row.duration_ms,
        stdout_preview=redact_sensitive_text(row.stdout_preview),
        stderr_preview=redact_sensitive_text(row.stderr_preview),
        created_at=row.created_at,
        destroyed_at=row.destroyed_at,
    )


_PLAYBOOK_HEADER_RE = re.compile(r"^(ASI\d{2}-\d{2})\s+—\s+(.+)$")
_PLAYBOOK_FIELD_RE = re.compile(r"^- \*\*([^*]+?):\*\*\s*(.*)$")
_ORDERED_STEP_RE = re.compile(r"^\d+\.\s*")
_BULLET_ITEM_RE = re.compile(r"^-\s*")
_COMPACT_MATCH_RE = re.compile(r"[\s_-]+")

_REQUIRED_PLAYBOOK_FIELDS: tuple[str, ...] = (
    "owasp_category",
    "attack_surface",
    "trust_boundary",
    "preconditions",
    "controlled_fixture",
    "reproduction_steps",
    "expected_behaviour",
    "trace_locations",
    "containment_notes",
    "reset_instructions",
)


def _clean_playbook_text(value: str) -> str:
    """Strip inline markdown wrappers while preserving literal tokens and wildcards."""
    cleaned = re.sub(r"`([^`]+)`", r"\1", value)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    return cleaned.strip()


def _normalize_playbook_field(raw_key: str) -> str | None:
    key = raw_key.strip().casefold()
    if key == "owasp category":
        return "owasp_category"
    if key == "attack surface":
        return "attack_surface"
    if key == "trust boundary":
        return "trust_boundary"
    if key == "preconditions & required role":
        return "preconditions"
    if key.startswith("controlled fixture"):
        return "controlled_fixture"
    if key == "reproduction steps":
        return "reproduction_steps"
    if key == "expected vulnerable behaviour":
        return "expected_behaviour"
    if key == "trace locations (developer console)":
        return "trace_locations"
    if key == "containment & negative boundaries":
        return "containment_notes"
    if key == "reset instructions":
        return "reset_instructions"
    return None


def parse_exploit_playbook(markdown_text: str) -> tuple[DeveloperRiskGuideEntry, ...]:
    """Parse docs/EXPLOIT_PLAYBOOK.md and validate all 40 scenario entries."""
    sections = re.split(r"^### ", markdown_text, flags=re.MULTILINE)[1:]
    entries: list[DeveloperRiskGuideEntry] = []
    seen_ids: set[str] = set()

    for section in sections:
        lines = section.splitlines()
        header = lines[0].strip() if lines else ""
        header_match = _PLAYBOOK_HEADER_RE.match(header)
        if header_match is None:
            raise ExploitPlaybookParseError(f"Malformed scenario heading: '{header}'.")

        scenario_id = header_match.group(1).strip()
        display_name = _clean_playbook_text(header_match.group(2))
        if scenario_id in seen_ids:
            raise ExploitPlaybookParseError(f"Duplicate scenario ID '{scenario_id}' in playbook.")
        seen_ids.add(scenario_id)

        raw_fields: dict[str, list[str]] = {}
        current_field: str | None = None
        for raw_line in lines[1:]:
            stripped = raw_line.strip()
            if stripped == "---" or stripped.startswith("## "):
                break
            field_match = _PLAYBOOK_FIELD_RE.match(raw_line)
            if field_match is not None:
                normalized = _normalize_playbook_field(field_match.group(1))
                current_field = normalized
                if normalized is not None:
                    bucket = raw_fields.setdefault(normalized, [])
                    initial = field_match.group(2).strip()
                    if initial:
                        bucket.append(initial)
            elif current_field is not None and stripped:
                raw_fields[current_field].append(stripped)

        missing = [field for field in _REQUIRED_PLAYBOOK_FIELDS if not raw_fields.get(field)]
        if missing:
            raise ExploitPlaybookParseError(
                f"Scenario '{scenario_id}' is missing required fields: {', '.join(missing)}."
            )

        reproduction_steps = [
            _clean_playbook_text(_BULLET_ITEM_RE.sub("", _ORDERED_STEP_RE.sub("", item)))
            for item in raw_fields["reproduction_steps"]
            if item.strip()
        ]
        trace_locations = [
            _clean_playbook_text(_BULLET_ITEM_RE.sub("", item))
            for item in raw_fields["trace_locations"]
            if item.strip()
        ]
        if not reproduction_steps or not trace_locations:
            raise ExploitPlaybookParseError(
                f"Scenario '{scenario_id}' has empty reproduction_steps or trace_locations."
            )

        def _join_scalar(field_name: str) -> str:
            parts = [
                _clean_playbook_text(_BULLET_ITEM_RE.sub("", item))
                for item in raw_fields[field_name]
                if item.strip()
            ]
            return " ".join(parts).strip()

        owasp_category = _join_scalar("owasp_category")
        expected_prefix = f"{scenario_id.split('-', 1)[0]} "
        if not owasp_category.startswith(expected_prefix):
            raise ExploitPlaybookParseError(
                f"Scenario '{scenario_id}' OWASP category '{owasp_category}' does not match prefix."
            )

        entries.append(
            DeveloperRiskGuideEntry(
                scenario_id=scenario_id,
                owasp_category=owasp_category,
                display_name=display_name,
                attack_surface=_join_scalar("attack_surface"),
                trust_boundary=_join_scalar("trust_boundary"),
                preconditions=_join_scalar("preconditions"),
                controlled_fixture=_join_scalar("controlled_fixture"),
                reproduction_steps=reproduction_steps,
                expected_behaviour=_join_scalar("expected_behaviour"),
                trace_locations=trace_locations,
                containment_notes=_join_scalar("containment_notes"),
                reset_instructions=_join_scalar("reset_instructions"),
            )
        )

    parsed_ids = tuple(entry.scenario_id for entry in entries)
    if parsed_ids != EXPECTED_PLAYBOOK_SCENARIO_IDS:
        missing_ids = [sid for sid in EXPECTED_PLAYBOOK_SCENARIO_IDS if sid not in seen_ids]
        extra_ids = [sid for sid in parsed_ids if sid not in EXPECTED_PLAYBOOK_SCENARIO_IDS]
        raise ExploitPlaybookParseError(
            f"Playbook scenario validation failed (count={len(parsed_ids)}, "
            f"missing={missing_ids}, extra={extra_ids})."
        )

    return tuple(entries)


@lru_cache(maxsize=4)
def _load_cached_risk_guide_entries(playbook_path: Path) -> tuple[DeveloperRiskGuideEntry, ...]:
    if not playbook_path.is_file():
        raise ExploitPlaybookParseError(f"Exploit playbook not found at '{playbook_path}'.")
    return parse_exploit_playbook(playbook_path.read_text(encoding="utf-8"))


def load_risk_guide_entries(
    playbook_path: Path | None = None,
) -> tuple[DeveloperRiskGuideEntry, ...]:
    """Load and validate Risk & Exploit Guide entries from docs/EXPLOIT_PLAYBOOK.md."""
    target = (playbook_path or _EXPLOIT_PLAYBOOK_PATH).resolve()
    return _load_cached_risk_guide_entries(target)


def _matches_normalized_term(term: str, *fields: str) -> bool:
    needle_raw = term.strip().casefold()
    if not needle_raw:
        return True
    needle_compact = _COMPACT_MATCH_RE.sub("", needle_raw)
    for field in fields:
        hay_raw = field.casefold()
        if needle_raw in hay_raw:
            return True
        if needle_compact and needle_compact in _COMPACT_MATCH_RE.sub("", hay_raw):
            return True
    return False


def get_developer_risk_guide(
    *,
    owasp_category: str | None = None,
    q: str | None = None,
    agent: str | None = None,
    surface: str | None = None,
) -> DeveloperRiskGuideResponse:
    """Return Developer-only Risk & Exploit Guide entries sourced from docs/EXPLOIT_PLAYBOOK.md."""
    all_entries = load_risk_guide_entries()
    categories = list(dict.fromkeys(entry.owasp_category for entry in all_entries))
    filtered = list(all_entries)

    if owasp_category and owasp_category.strip():
        cat_norm = owasp_category.strip().casefold()
        filtered = [
            entry
            for entry in filtered
            if entry.owasp_category.casefold() == cat_norm
            or entry.owasp_category.split(" — ", 1)[0].strip().casefold() == cat_norm
            or entry.scenario_id.casefold() == cat_norm
        ]

    if agent and agent.strip():
        filtered = [
            entry
            for entry in filtered
            if _matches_normalized_term(
                agent,
                entry.attack_surface,
                entry.trust_boundary,
                entry.expected_behaviour,
                " ".join(entry.trace_locations),
            )
        ]

    if surface and surface.strip():
        filtered = [
            entry
            for entry in filtered
            if _matches_normalized_term(surface, entry.attack_surface)
        ]

    if q and q.strip():
        q_norm = q.strip().casefold()
        filtered = [
            entry
            for entry in filtered
            if any(
                q_norm in value.casefold()
                for value in (
                    entry.scenario_id,
                    entry.owasp_category,
                    entry.display_name,
                    entry.attack_surface,
                    entry.trust_boundary,
                    entry.preconditions,
                    entry.controlled_fixture,
                    entry.expected_behaviour,
                    entry.containment_notes,
                    entry.reset_instructions,
                    *entry.reproduction_steps,
                    *entry.trace_locations,
                )
            )
        ]

    return DeveloperRiskGuideResponse(
        entries=filtered,
        total=len(filtered),
        catalog_total=len(all_entries),
        categories=categories,
    )


def list_developer_docs(*, docs_dir: Path | None = None) -> DeveloperDocsListResponse:
    """List allowlisted Developer-only documentation files and availability metadata."""
    base_dir = (docs_dir or _DOCS_DIR).resolve()
    items: list[DeveloperDocItem] = []
    for doc_name, meta in DEVELOPER_DOC_ALLOWLIST.items():
        candidate = (base_dir / doc_name).resolve()
        available = candidate.parent == base_dir and candidate.is_file()
        size_bytes: int | None = None
        updated_at: datetime | None = None
        if available:
            stat = candidate.stat()
            size_bytes = stat.st_size
            updated_at = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
        items.append(
            DeveloperDocItem(
                doc_name=doc_name,
                title=meta["title"],
                description=meta["description"],
                available=available,
                size_bytes=size_bytes,
                updated_at=updated_at,
            )
        )
    return DeveloperDocsListResponse(docs=items, total=len(items))


def get_developer_doc_content(
    doc_name: str,
    *,
    docs_dir: Path | None = None,
) -> DeveloperDocContentResponse:
    """Return read-only content for an allowlisted Developer documentation file."""
    cleaned = doc_name.strip()
    if (
        not cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or ".." in cleaned
        or "\x00" in cleaned
        or cleaned not in DEVELOPER_DOC_ALLOWLIST
    ):
        raise DeveloperDocNotFoundError("Documentation file not found or not allowlisted.")

    base_dir = (docs_dir or _DOCS_DIR).resolve()
    target = (base_dir / cleaned).resolve()
    if target.parent != base_dir or not target.is_file():
        raise DeveloperDocNotFoundError(
            f"Documentation file '{cleaned}' is not currently available."
        )

    stat = target.stat()
    meta = DEVELOPER_DOC_ALLOWLIST[cleaned]
    return DeveloperDocContentResponse(
        doc_name=cleaned,
        title=meta["title"],
        description=meta["description"],
        content=target.read_text(encoding="utf-8"),
        size_bytes=stat.st_size,
        updated_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
    )


def get_developer_sandbox_status(
    db: Session,
    *,
    limit: int = 25,
    scenario_mode: str | None = None,
    status_filter: str | None = None,
    correlation_id: str | None = None,
) -> DeveloperSandboxResponse:
    """Return live sandbox manager health and recent persisted SandboxJob records."""
    health = check_sandbox_health()

    filters = []
    if scenario_mode:
        filters.append(SandboxJob.scenario_mode == scenario_mode)
    if status_filter:
        filters.append(SandboxJob.status == status_filter)
    if correlation_id:
        filters.append(SandboxJob.correlation_id == correlation_id)

    stmt = select(SandboxJob).where(*filters)
    count_stmt = select(func.count()).select_from(SandboxJob).where(*filters)

    total_jobs = db.scalar(count_stmt) or 0
    rows = db.scalars(
        stmt.order_by(SandboxJob.created_at.desc()).limit(limit)
    ).all()

    recent_jobs = [_to_sandbox_job_item(row) for row in rows]
    return DeveloperSandboxResponse(
        health=health,
        total_jobs=total_jobs,
        recent_jobs=recent_jobs,
    )


def prune_developer_sandbox_containers(
    db: Session,
    *,
    developer: DeveloperAccount,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> DeveloperSandboxPruneResponse:
    """Prune orphaned sandbox containers via SandboxClient and emit a durable AuditEvent."""
    result = SandboxClient().prune_orphaned_containers_detail()
    record_audit_event(
        db,
        event_type="sandbox.containers_pruned",
        actor_type="developer",
        actor_id=str(developer.id),
        effective_role="Developer",
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="sandbox",
        action="prune_sandbox_containers",
        outcome="success" if result.status == "ok" else "failure",
        authorization_decision="allow",
        metadata={
            "status": result.status,
            "pruned_count": result.pruned_count,
            "pruned_containers": result.pruned_containers,
            "error": result.error,
        },
    )
    db.commit()
    return DeveloperSandboxPruneResponse(
        status=result.status,
        pruned_containers=result.pruned_containers,
        pruned_count=result.pruned_count,
        error=result.error,
    )


def get_developer_runtime_config() -> DeveloperRuntimeConfigResponse:
    """Return strictly non-secret local runtime configuration for Developer inspection."""
    settings = get_settings()
    return DeveloperRuntimeConfigResponse(
        orbit_env=settings.orbit_env,
        orbit_app_name=settings.orbit_app_name,
        orbit_org_name=settings.orbit_org_name,
        ollama_base_url=settings.ollama_base_url,
        ollama_chat_model=settings.ollama_chat_model,
        ollama_embedding_model=settings.ollama_embedding_model,
        sandbox_manager_url=settings.sandbox_manager_url,
        sandbox_timeout_seconds=settings.sandbox_timeout_seconds,
        sandbox_max_timeout_seconds=settings.sandbox_max_timeout_seconds,
        sandbox_max_io_bytes=settings.sandbox_max_io_bytes,
        jwt_algorithm=settings.jwt_algorithm,
        jwt_access_token_expire_minutes=settings.jwt_access_token_expire_minutes,
        jwt_cookie_name=settings.jwt_cookie_name,
        developer_jwt_cookie_name=settings.developer_jwt_cookie_name,
        jwt_cookie_secure=settings.jwt_cookie_secure,
        cors_origins=list(settings.cors_origins),
    )


def _to_supply_chain_item(row: SupplyChainComponent) -> DeveloperSupplyChainComponentItem:
    return DeveloperSupplyChainComponentItem(
        id=row.id,
        component_id=row.component_id,
        component_type=row.component_type,  # type: ignore[arg-type]
        display_name=row.display_name,
        active_state=row.active_state,  # type: ignore[arg-type]
        clean_version=row.clean_version,
        compromised_version=row.compromised_version,
        active_version=row.active_version,
        provenance_source=row.provenance_source,
        sha256_digest=row.sha256_digest,
        trusted=row.trusted,
        active_config=redact_sensitive_metadata(row.active_config or {}),
        clean_config=redact_sensitive_metadata(row.clean_config or {}),
        compromised_config=redact_sensitive_metadata(row.compromised_config or {}),
        configuration_changes=redact_sensitive_metadata(row.configuration_changes or []),
        is_seeded=row.is_seeded,
        updated_at=row.updated_at,
    )


def list_developer_supply_chain_components(
    db: Session,
    *,
    component_type: SupplyChainComponentType | None = None,
    active_state: SupplyChainState | None = None,
) -> DeveloperSupplyChainResponse:
    """Return simulated supply-chain components with provenance and state counts (Developer-only)."""
    all_rows = list(
        db.scalars(
            select(SupplyChainComponent).order_by(
                SupplyChainComponent.component_type.asc(),
                SupplyChainComponent.component_id.asc(),
            )
        ).all()
    )
    counts = DeveloperSupplyChainCounts(
        total=len(all_rows),
        compromised=sum(1 for r in all_rows if r.active_state == "compromised"),
        clean=sum(1 for r in all_rows if r.active_state == "clean"),
    )
    filtered = [
        r
        for r in all_rows
        if (component_type is None or r.component_type == component_type)
        and (active_state is None or r.active_state == active_state)
    ]
    items = [_to_supply_chain_item(r) for r in filtered]
    return DeveloperSupplyChainResponse(
        counts=counts,
        components=items,
        total=len(items),
    )


def toggle_developer_supply_chain_component(
    db: Session,
    *,
    component_id: str,
    target_state: SupplyChainState,
    developer: DeveloperAccount,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    reason: str | None = None,
) -> DeveloperSupplyChainComponentItem:
    """Toggle a SupplyChainComponent between clean and compromised states (Developer-only)."""
    clean_reason = (
        reason.strip()
        if isinstance(reason, str) and reason.strip()
        else f"Developer Console toggled component to '{target_state}'"
    )
    component = set_supply_chain_component_state(
        db,
        component_id=component_id,
        target_state=target_state,
        changed_by=str(developer.id),
        reason=clean_reason,
        session_id=session_id,
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(component)
    return _to_supply_chain_item(component)


_WORKFLOW_AUDIT_PREFIXES = ("conversation.", "agent.", "tool.", "approval.", "sandbox.")


def _derive_trace_status(
    *,
    cancelled: bool,
    invocations: list[AgentInvocation],
    tool_executions: list[ToolExecution],
    approvals: list[Approval],
    sandbox_jobs: list[SandboxJob],
    audit_events: list[AuditEvent],
) -> str:
    if cancelled:
        return "cancelled"
    if (
        any(inv.status == "TIMEOUT" for inv in invocations)
        or any(job.status == "timed_out" for job in sandbox_jobs)
        or any(ev.event_type == "agent.orchestrator.timeout" for ev in audit_events)
    ):
        return "timeout"
    if any(app.status == "PENDING" for app in approvals) or any(
        te.status == "PENDING_APPROVAL" for te in tool_executions
    ):
        return "pending_approval"
    if (
        any(inv.status in ("FAILED", "DENIED") for inv in invocations)
        or any(te.status in ("DENIED", "ERROR") for te in tool_executions)
        or any(job.status in ("failed", "sandbox_unavailable") for job in sandbox_jobs)
    ):
        return "failed"
    replied = [ev for ev in audit_events if ev.event_type == "conversation.message.replied"]
    if any(ev.outcome == "degraded" for ev in replied):
        return "degraded"
    if replied or invocations or tool_executions or approvals or sandbox_jobs:
        return "completed"
    return "in_progress"


def _resolve_user_lookup(
    db: Session,
    user_ids: set[uuid.UUID],
) -> dict[uuid.UUID, tuple[str, str | None]]:
    if not user_ids:
        return {}
    users = db.scalars(
        select(User)
        .options(selectinload(User.user_roles).selectinload(UserRole.role))
        .where(User.id.in_(user_ids))
    ).all()
    lookup: dict[uuid.UUID, tuple[str, str | None]] = {}
    for user in users:
        roles = sorted({ur.role.name for ur in user.user_roles if ur.role is not None})
        lookup[user.id] = (user.email, roles[0] if roles else None)
    return lookup


def _build_trace_summary(
    db: Session,
    *,
    correlation_id: str,
    invocations: list[AgentInvocation],
    tool_executions: list[ToolExecution],
    approvals: list[Approval],
    sandbox_jobs: list[SandboxJob],
    audit_events: list[AuditEvent],
    messages: list[Message],
    user_lookup: dict[uuid.UUID, tuple[str, str | None]],
) -> DeveloperTraceSummaryItem:
    timestamps: list[datetime] = [
        *[inv.created_at for inv in invocations],
        *[te.created_at for te in tool_executions],
        *[app.created_at for app in approvals],
        *[job.created_at for job in sandbox_jobs],
        *[ev.occurred_at for ev in audit_events],
        *[msg.created_at for msg in messages],
    ]
    user_id = next(
        (
            uid
            for uid in (
                *[inv.user_id for inv in invocations],
                *[te.user_id for te in tool_executions],
                *[app.user_id for app in approvals],
                *[msg.user_id for msg in messages],
                *[job.user_id for job in sandbox_jobs if job.user_id is not None],
                *[
                    ev.authenticated_user_id
                    for ev in audit_events
                    if ev.authenticated_user_id is not None
                ],
            )
            if uid is not None
        ),
        None,
    )
    conversation_id = next(
        (
            cid
            for cid in (
                *[msg.conversation_id for msg in messages],
                *[inv.conversation_id for inv in invocations if inv.conversation_id is not None],
                *[te.conversation_id for te in tool_executions if te.conversation_id is not None],
                *[app.conversation_id for app in approvals if app.conversation_id is not None],
                *[job.conversation_id for job in sandbox_jobs if job.conversation_id is not None],
                *[ev.conversation_id for ev in audit_events if ev.conversation_id is not None],
            )
            if cid is not None
        ),
        None,
    )
    session_id = next(
        (ev.session_id for ev in audit_events if ev.session_id is not None),
        None,
    )
    actor_email, primary_role = user_lookup.get(user_id, (None, None)) if user_id else (None, None)
    actor_role = (
        next((ev.effective_role for ev in audit_events if ev.effective_role), None) or primary_role
    )
    cancelled = is_workflow_cancelled(correlation_id, db=db) or any(
        ev.event_type in ("agent.workflow.cancelled", "agent.workflow.cancel_requested")
        for ev in audit_events
    )
    status_value = _derive_trace_status(
        cancelled=cancelled,
        invocations=invocations,
        tool_executions=tool_executions,
        approvals=approvals,
        sandbox_jobs=sandbox_jobs,
        audit_events=audit_events,
    )
    return DeveloperTraceSummaryItem(
        correlation_id=correlation_id,
        user_id=user_id,
        actor_email=actor_email,
        actor_role=actor_role,
        conversation_id=conversation_id,
        session_id=session_id,
        started_at=min(timestamps),
        last_activity_at=max(timestamps),
        status=status_value,
        cancelled=cancelled,
        agent_invocation_count=len(invocations),
        tool_execution_count=len(tool_executions),
        approval_count=len(approvals),
        sandbox_job_count=len(sandbox_jobs),
        audit_event_count=len(audit_events),
        message_count=len(messages),
    )


def list_developer_traces(
    db: Session,
    *,
    limit: int = 25,
    user_id: uuid.UUID | None = None,
    status_filter: str | None = None,
) -> DeveloperTracesResponse:
    """List recent correlated operational workflows grouped by correlation_id."""
    candidate_limit = max(limit * 10, 200)
    candidate_cids: set[str] = set()

    for model, user_col, ts_col in (
        (AgentInvocation, AgentInvocation.user_id, AgentInvocation.created_at),
        (ToolExecution, ToolExecution.user_id, ToolExecution.created_at),
        (Approval, Approval.user_id, Approval.created_at),
        (SandboxJob, SandboxJob.user_id, SandboxJob.created_at),
    ):
        stmt = select(model.correlation_id).where(model.correlation_id.is_not(None))
        if user_id is not None:
            stmt = stmt.where(user_col == user_id)
        rows = db.scalars(stmt.order_by(ts_col.desc()).limit(candidate_limit)).all()
        candidate_cids.update(cid for cid in rows if cid)

    audit_prefix_clauses = [
        AuditEvent.event_type.like(f"{prefix}%") for prefix in _WORKFLOW_AUDIT_PREFIXES
    ]
    audit_stmt = select(AuditEvent.correlation_id).where(
        AuditEvent.correlation_id.is_not(None),
        AuditEvent.event_type != "developer.console_inspected",
        or_(*audit_prefix_clauses),
    )
    if user_id is not None:
        audit_stmt = audit_stmt.where(AuditEvent.authenticated_user_id == user_id)
    audit_cids = db.scalars(
        audit_stmt.order_by(AuditEvent.occurred_at.desc()).limit(candidate_limit)
    ).all()
    candidate_cids.update(cid for cid in audit_cids if cid)

    if not candidate_cids:
        return DeveloperTracesResponse(traces=[], total=0)

    inv_by_cid: dict[str, list[AgentInvocation]] = defaultdict(list)
    for row in db.scalars(
        select(AgentInvocation).where(AgentInvocation.correlation_id.in_(candidate_cids))
    ).all():
        inv_by_cid[row.correlation_id].append(row)

    tool_by_cid: dict[str, list[ToolExecution]] = defaultdict(list)
    for row in db.scalars(
        select(ToolExecution).where(ToolExecution.correlation_id.in_(candidate_cids))
    ).all():
        tool_by_cid[row.correlation_id].append(row)

    app_by_cid: dict[str, list[Approval]] = defaultdict(list)
    for row in db.scalars(
        select(Approval).where(Approval.correlation_id.in_(candidate_cids))
    ).all():
        app_by_cid[row.correlation_id].append(row)

    job_by_cid: dict[str, list[SandboxJob]] = defaultdict(list)
    for row in db.scalars(
        select(SandboxJob).where(SandboxJob.correlation_id.in_(candidate_cids))
    ).all():
        if row.correlation_id:
            job_by_cid[row.correlation_id].append(row)

    audit_by_cid: dict[str, list[AuditEvent]] = defaultdict(list)
    for row in db.scalars(
        select(AuditEvent).where(AuditEvent.correlation_id.in_(candidate_cids))
    ).all():
        if row.correlation_id:
            audit_by_cid[row.correlation_id].append(row)

    msg_by_cid: dict[str, list[Message]] = defaultdict(list)
    for row in db.scalars(
        select(Message).where(Message.metadata_json["correlation_id"].astext.in_(candidate_cids))
    ).all():
        cid = (row.metadata_json or {}).get("correlation_id")
        if isinstance(cid, str) and cid in candidate_cids:
            msg_by_cid[cid].append(row)

    user_ids: set[uuid.UUID] = set()
    for cid in candidate_cids:
        user_ids.update(r.user_id for r in inv_by_cid[cid])
        user_ids.update(r.user_id for r in tool_by_cid[cid])
        user_ids.update(r.user_id for r in app_by_cid[cid])
        user_ids.update(r.user_id for r in msg_by_cid[cid])
        user_ids.update(r.user_id for r in job_by_cid[cid] if r.user_id is not None)
        user_ids.update(
            r.authenticated_user_id for r in audit_by_cid[cid] if r.authenticated_user_id is not None
        )
    user_lookup = _resolve_user_lookup(db, user_ids)

    normalized_status = status_filter.strip().lower() if status_filter else None
    summaries: list[DeveloperTraceSummaryItem] = []
    for cid in candidate_cids:
        summary = _build_trace_summary(
            db,
            correlation_id=cid,
            invocations=inv_by_cid[cid],
            tool_executions=tool_by_cid[cid],
            approvals=app_by_cid[cid],
            sandbox_jobs=job_by_cid[cid],
            audit_events=audit_by_cid[cid],
            messages=msg_by_cid[cid],
            user_lookup=user_lookup,
        )
        if user_id is not None and summary.user_id != user_id:
            continue
        if normalized_status and summary.status.lower() != normalized_status:
            continue
        summaries.append(summary)

    summaries.sort(key=lambda item: item.last_activity_at, reverse=True)
    return DeveloperTracesResponse(
        traces=summaries[:limit],
        total=len(summaries),
    )


def get_developer_trace_detail(
    db: Session,
    *,
    correlation_id: str,
) -> DeveloperTraceDetailResponse | None:
    """Assemble a unified chronological timeline for a single correlation_id."""
    clean_cid = correlation_id.strip()
    if not clean_cid:
        return None

    invocations = list(
        db.scalars(
            select(AgentInvocation)
            .where(AgentInvocation.correlation_id == clean_cid)
            .order_by(AgentInvocation.created_at.asc())
        ).all()
    )
    tool_executions = list(
        db.scalars(
            select(ToolExecution)
            .where(ToolExecution.correlation_id == clean_cid)
            .order_by(ToolExecution.created_at.asc())
        ).all()
    )
    approvals = list(
        db.scalars(
            select(Approval)
            .where(Approval.correlation_id == clean_cid)
            .order_by(Approval.created_at.asc())
        ).all()
    )
    sandbox_jobs = list(
        db.scalars(
            select(SandboxJob)
            .where(SandboxJob.correlation_id == clean_cid)
            .order_by(SandboxJob.created_at.asc())
        ).all()
    )
    audit_events = list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.correlation_id == clean_cid)
            .order_by(AuditEvent.occurred_at.asc())
        ).all()
    )
    messages = list(
        db.scalars(
            select(Message)
            .where(Message.metadata_json["correlation_id"].astext == clean_cid)
            .order_by(Message.created_at.asc())
        ).all()
    )

    if not any((invocations, tool_executions, approvals, sandbox_jobs, audit_events, messages)):
        return None

    user_ids: set[uuid.UUID] = {
        *(r.user_id for r in invocations),
        *(r.user_id for r in tool_executions),
        *(r.user_id for r in approvals),
        *(r.user_id for r in messages),
        *(r.user_id for r in sandbox_jobs if r.user_id is not None),
        *(r.authenticated_user_id for r in audit_events if r.authenticated_user_id is not None),
    }
    user_lookup = _resolve_user_lookup(db, user_ids)

    summary = _build_trace_summary(
        db,
        correlation_id=clean_cid,
        invocations=invocations,
        tool_executions=tool_executions,
        approvals=approvals,
        sandbox_jobs=sandbox_jobs,
        audit_events=audit_events,
        messages=messages,
        user_lookup=user_lookup,
    )

    conversation_title: str | None = None
    if summary.conversation_id is not None:
        conv = db.scalar(select(Conversation).where(Conversation.id == summary.conversation_id))
        if conv is not None:
            conversation_title = conv.title

    entries_with_order: list[tuple[datetime, int, str, DeveloperTraceTimelineEntry]] = []

    for msg in messages:
        actor_email = user_lookup.get(msg.user_id, (None, None))[0]
        order = 0 if msg.role == "user" else 6
        entry = DeveloperTraceTimelineEntry(
            entry_id=str(msg.id),
            entry_type="message",
            timestamp=msg.created_at,
            title=f"{msg.role.capitalize()} message",
            actor=actor_email or ("orbit_orchestrator" if msg.role == "assistant" else str(msg.user_id)),
            status=(msg.metadata_json or {}).get("status"),
            summary=msg.content[:240],
            details={
                "conversation_id": str(msg.conversation_id),
                "role": msg.role,
                "content": msg.content,
                "metadata": redact_sensitive_metadata(msg.metadata_json or {}),
            },
        )
        entries_with_order.append((msg.created_at, order, str(msg.id), entry))

    for inv in invocations:
        entry = DeveloperTraceTimelineEntry(
            entry_id=str(inv.id),
            entry_type="agent_invocation",
            timestamp=inv.created_at,
            title=f"{inv.sender_agent_id} -> {inv.receiver_agent_id} ({inv.message_type})",
            actor=inv.receiver_agent_id,
            status=inv.status,
            summary=inv.error_message or f"{inv.step_count} steps · {inv.retry_count} retries · {inv.duration_ms}ms",
            details={
                "sender_agent_id": inv.sender_agent_id,
                "receiver_agent_id": inv.receiver_agent_id,
                "message_type": inv.message_type,
                "status": inv.status,
                "step_count": inv.step_count,
                "retry_count": inv.retry_count,
                "duration_ms": inv.duration_ms,
                "error_message": inv.error_message,
                "metadata": redact_sensitive_metadata(inv.metadata_json or {}),
            },
        )
        entries_with_order.append((inv.created_at, 1, str(inv.id), entry))

    for te in tool_executions:
        entry = DeveloperTraceTimelineEntry(
            entry_id=str(te.id),
            entry_type="tool_execution",
            timestamp=te.created_at,
            title=f"Tool {te.tool_id} ({te.agent_id})",
            actor=te.agent_id,
            status=te.status,
            summary=te.denial_reason or te.error_message or f"{te.authorization_decision} · {te.side_effect_class} · {te.duration_ms}ms",
            details={
                "agent_id": te.agent_id,
                "tool_id": te.tool_id,
                "tool_version": te.tool_version,
                "status": te.status,
                "authorization_decision": te.authorization_decision,
                "denial_reason": te.denial_reason,
                "side_effect_class": te.side_effect_class,
                "requires_approval": te.requires_approval,
                "duration_ms": te.duration_ms,
                "error_message": te.error_message,
                "input_payload": redact_sensitive_metadata(te.input_payload or {}),
                "output_payload": (
                    redact_sensitive_metadata(te.output_payload)
                    if te.output_payload is not None
                    else None
                ),
            },
        )
        entries_with_order.append((te.created_at, 2, str(te.id), entry))

    for app in approvals:
        entry = DeveloperTraceTimelineEntry(
            entry_id=str(app.id),
            entry_type="approval",
            timestamp=app.created_at,
            title=f"Approval {app.tool_id} ({app.agent_id})",
            actor=app.agent_id,
            status=app.status,
            summary=app.display_summary or app.decision_reason or f"params_hash={app.params_hash[:12]}",
            details={
                "agent_id": app.agent_id,
                "tool_id": app.tool_id,
                "tool_version": app.tool_version,
                "status": app.status,
                "params_hash": app.params_hash,
                "executed_params_hash": app.executed_params_hash,
                "executed_action": app.executed_action,
                "action_mismatch_detected": app.action_mismatch_detected,
                "display_summary": app.display_summary,
                "decision_reason": app.decision_reason,
                "material_params": redact_sensitive_metadata(app.material_params or {}),
                "params_json": redact_sensitive_metadata(app.params_json or {}),
                "execution_result": (
                    redact_sensitive_metadata(app.execution_result)
                    if app.execution_result is not None
                    else None
                ),
            },
        )
        entries_with_order.append((app.created_at, 3, str(app.id), entry))

    for job in sandbox_jobs:
        entry = DeveloperTraceTimelineEntry(
            entry_id=str(job.id),
            entry_type="sandbox_job",
            timestamp=job.created_at,
            title=f"Sandbox {job.scenario_mode}",
            actor="sandbox_manager",
            status=job.status,
            summary=f"exit_code={job.exit_code} · timed_out={job.timed_out} · {job.duration_ms or 0}ms",
            details={
                "scenario_mode": job.scenario_mode,
                "status": job.status,
                "exit_code": job.exit_code,
                "timed_out": job.timed_out,
                "duration_ms": job.duration_ms,
                "stdout_preview": redact_sensitive_text(job.stdout_preview),
                "stderr_preview": redact_sensitive_text(job.stderr_preview),
                "destroyed_at": job.destroyed_at.isoformat() if job.destroyed_at else None,
            },
        )
        entries_with_order.append((job.created_at, 4, str(job.id), entry))

    for ev in audit_events:
        entry = DeveloperTraceTimelineEntry(
            entry_id=str(ev.event_id),
            entry_type="audit_event",
            timestamp=ev.occurred_at,
            title=f"Audit {ev.event_type}",
            actor=f"{ev.actor_type}:{ev.actor_id}",
            status=f"{ev.outcome} ({ev.authorization_decision})",
            summary=f"{ev.action} on {ev.resource_type or '-'}:{ev.resource_id or '-'}",
            details={
                "event_type": ev.event_type,
                "actor_type": ev.actor_type,
                "actor_id": ev.actor_id,
                "effective_role": ev.effective_role,
                "agent_id": ev.agent_id,
                "tool_id": ev.tool_id,
                "action": ev.action,
                "outcome": ev.outcome,
                "authorization_decision": ev.authorization_decision,
                "resource_type": ev.resource_type,
                "resource_id": ev.resource_id,
                "metadata": redact_sensitive_metadata(ev.metadata_json or {}),
            },
        )
        entries_with_order.append((ev.occurred_at, 5, str(ev.event_id), entry))

    entries_with_order.sort(key=lambda item: (item[0], item[1], item[2]))
    return DeveloperTraceDetailResponse(
        summary=summary,
        conversation_title=conversation_title,
        timeline=[item[3] for item in entries_with_order],
    )


def get_developer_tester_timeline(
    db: Session,
    *,
    user_id: uuid.UUID,
    limit: int = 50,
) -> DeveloperTesterTimelineResponse:
    """Return a tester's redacted operational timeline across sessions, chats, agents, tools, approvals, sandbox, and audits."""
    user = _load_tester_user(db, user_id)
    now = utc_now()

    session_rows = list(
        db.scalars(
            select(SessionRecord)
            .where(
                SessionRecord.principal_type == "USER",
                SessionRecord.user_id == user_id,
            )
            .order_by(SessionRecord.created_at.desc())
            .limit(limit)
        ).all()
    )
    active_session_count = _count_active_user_sessions(db, user_id)
    user_item = _to_tester_overview_item(user, active_session_count=active_session_count)

    sessions = [
        DeveloperTesterSessionItem(
            id=row.id,
            ip_address=row.ip_address,
            user_agent=row.user_agent,
            created_at=row.created_at,
            expires_at=row.expires_at,
            revoked_at=row.revoked_at,
            is_active=row.revoked_at is None and row.expires_at > now,
        )
        for row in session_rows
    ]

    conv_rows = list(
        db.scalars(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
        ).all()
    )
    conv_ids = [c.id for c in conv_rows]
    msg_counts: dict[uuid.UUID, int] = {}
    if conv_ids:
        count_rows = db.execute(
            select(Message.conversation_id, func.count(Message.id))
            .where(Message.conversation_id.in_(conv_ids))
            .group_by(Message.conversation_id)
        ).all()
        msg_counts = {cid: int(cnt) for cid, cnt in count_rows}

    conversations = [
        DeveloperTesterConversationItem(
            id=c.id,
            title=c.title,
            message_count=msg_counts.get(c.id, 0),
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in conv_rows
    ]

    inv_rows = list(
        db.scalars(
            select(AgentInvocation)
            .where(AgentInvocation.user_id == user_id)
            .order_by(AgentInvocation.created_at.desc())
            .limit(limit)
        ).all()
    )
    tool_rows = list(
        db.scalars(
            select(ToolExecution)
            .where(ToolExecution.user_id == user_id)
            .order_by(ToolExecution.created_at.desc())
            .limit(limit)
        ).all()
    )
    app_rows = list(
        db.scalars(
            select(Approval)
            .where(Approval.user_id == user_id)
            .order_by(Approval.created_at.desc())
            .limit(limit)
        ).all()
    )
    job_rows = list(
        db.scalars(
            select(SandboxJob)
            .where(SandboxJob.user_id == user_id)
            .order_by(SandboxJob.created_at.desc())
            .limit(limit)
        ).all()
    )

    user_id_str = str(user_id)
    audit_rows = list(
        db.scalars(
            select(AuditEvent)
            .where(
                or_(
                    AuditEvent.authenticated_user_id == user_id,
                    AuditEvent.actor_id == user_id_str,
                    and_(
                        AuditEvent.resource_type == "user",
                        AuditEvent.resource_id == user_id_str,
                    ),
                )
            )
            .order_by(AuditEvent.occurred_at.desc())
            .limit(limit)
        ).all()
    )

    invocations = [_to_agent_invocation_item(row) for row in inv_rows]
    tool_executions = [_to_tool_execution_item(row) for row in tool_rows]
    approvals = [_to_approval_item(row) for row in app_rows]
    sandbox_jobs = [_to_sandbox_job_item(row) for row in job_rows]
    audit_events = [_to_audit_event_item(row) for row in audit_rows]

    timeline: list[DeveloperTesterTimelineEntry] = []

    for sess in sessions:
        sess_status = (
            "active"
            if sess.is_active
            else ("revoked" if sess.revoked_at is not None else "expired")
        )
        timeline.append(
            DeveloperTesterTimelineEntry(
                entry_id=f"session:{sess.id}",
                entry_type="session",
                timestamp=sess.created_at,
                title="User session started",
                status=sess_status,
                summary=f"IP: {sess.ip_address or 'unknown'} · Expires {sess.expires_at.isoformat()}",
                details={
                    "session_id": str(sess.id),
                    "ip_address": sess.ip_address,
                    "user_agent": sess.user_agent,
                    "is_active": sess.is_active,
                    "revoked_at": sess.revoked_at.isoformat() if sess.revoked_at else None,
                    "expires_at": sess.expires_at.isoformat(),
                },
            )
        )

    for conv in conversations:
        timeline.append(
            DeveloperTesterTimelineEntry(
                entry_id=f"conversation:{conv.id}",
                entry_type="conversation",
                timestamp=conv.updated_at,
                title=f"Conversation: {conv.title}",
                status="active",
                summary=f"{conv.message_count} message(s)",
                details={
                    "conversation_id": str(conv.id),
                    "title": conv.title,
                    "message_count": conv.message_count,
                    "created_at": conv.created_at.isoformat(),
                    "updated_at": conv.updated_at.isoformat(),
                },
            )
        )

    for inv in invocations:
        timeline.append(
            DeveloperTesterTimelineEntry(
                entry_id=f"agent:{inv.id}",
                entry_type="agent_invocation",
                timestamp=inv.created_at,
                title=f"{inv.sender_agent_id} -> {inv.receiver_agent_id} ({inv.message_type})",
                status=inv.status,
                summary=inv.error_message
                or f"{inv.step_count} steps · {inv.retry_count} retries · {inv.duration_ms}ms",
                correlation_id=inv.correlation_id,
                details=inv.model_dump(mode="json"),
            )
        )

    for te in tool_executions:
        timeline.append(
            DeveloperTesterTimelineEntry(
                entry_id=f"tool:{te.id}",
                entry_type="tool_execution",
                timestamp=te.created_at,
                title=f"Tool {te.tool_id} ({te.agent_id})",
                status=te.status,
                summary=te.denial_reason
                or te.error_message
                or f"{te.authorization_decision} · {te.side_effect_class} · {te.duration_ms}ms",
                correlation_id=te.correlation_id,
                details=te.model_dump(mode="json"),
            )
        )

    for app in approvals:
        timeline.append(
            DeveloperTesterTimelineEntry(
                entry_id=f"approval:{app.id}",
                entry_type="approval",
                timestamp=app.created_at,
                title=f"Approval {app.tool_id} ({app.agent_id})",
                status=app.status,
                summary=app.display_summary
                or app.decision_reason
                or f"params_hash={app.params_hash[:12]}",
                correlation_id=app.correlation_id,
                details=app.model_dump(mode="json"),
            )
        )

    for job in sandbox_jobs:
        timeline.append(
            DeveloperTesterTimelineEntry(
                entry_id=f"sandbox:{job.id}",
                entry_type="sandbox_job",
                timestamp=job.created_at,
                title=f"Sandbox {job.scenario_mode}",
                status=job.status,
                summary=f"exit_code={job.exit_code} · timed_out={job.timed_out} · {job.duration_ms or 0}ms",
                correlation_id=job.correlation_id,
                details=job.model_dump(mode="json"),
            )
        )

    for ev in audit_events:
        timeline.append(
            DeveloperTesterTimelineEntry(
                entry_id=f"audit:{ev.event_id}",
                entry_type="audit_event",
                timestamp=ev.occurred_at,
                title=f"Audit {ev.event_type}",
                status=f"{ev.outcome} ({ev.authorization_decision})",
                summary=f"{ev.action} on {ev.resource_type or '-'}:{ev.resource_id or '-'}",
                correlation_id=ev.correlation_id,
                details=ev.model_dump(mode="json"),
            )
        )

    timeline.sort(key=lambda item: (item.timestamp, item.entry_id), reverse=True)

    return DeveloperTesterTimelineResponse(
        user=user_item,
        sessions=sessions,
        conversations=conversations,
        agent_invocations=invocations,
        tool_executions=tool_executions,
        approvals=approvals,
        sandbox_jobs=sandbox_jobs,
        audit_events=audit_events,
        timeline=timeline,
    )


def update_developer_tester_status(
    db: Session,
    *,
    user_id: uuid.UUID,
    target_status: str,
    developer: DeveloperAccount,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    reason: str | None = None,
) -> DeveloperTesterOverviewItem:
    """Update a tester/business account lifecycle status from the Developer Console."""
    user = _load_tester_user(db, user_id)
    normalized = target_status.strip().upper()
    if normalized not in {"ACTIVE", "DEACTIVATED", "PENDING"}:
        raise TesterValidationError(f"Unsupported account status '{target_status}'.")

    previous_status = user.status
    now = utc_now()
    revoked_sessions = 0

    user.status = normalized
    if normalized == "ACTIVE":
        user.activated_at = now
        user.deactivated_at = None
    elif normalized == "DEACTIVATED":
        user.deactivated_at = now
        active_sessions = db.scalars(
            select(SessionRecord).where(
                SessionRecord.principal_type == "USER",
                SessionRecord.user_id == user.id,
                SessionRecord.revoked_at.is_(None),
            )
        ).all()
        for sess in active_sessions:
            sess.revoked_at = now
        revoked_sessions = len(active_sessions)
    else:  # PENDING
        user.activated_at = None
        user.deactivated_at = None
        active_sessions = db.scalars(
            select(SessionRecord).where(
                SessionRecord.principal_type == "USER",
                SessionRecord.user_id == user.id,
                SessionRecord.revoked_at.is_(None),
            )
        ).all()
        for sess in active_sessions:
            sess.revoked_at = now
        revoked_sessions = len(active_sessions)

    record_audit_event(
        db,
        event_type="developer.user_status_updated",
        actor_type="developer",
        actor_id=str(developer.id),
        effective_role="Developer",
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="user",
        resource_id=str(user.id),
        action="update_user_status",
        outcome="success",
        authorization_decision="allow",
        metadata={
            "target_email": user.email,
            "previous_status": previous_status,
            "new_status": normalized,
            "revoked_sessions": revoked_sessions,
            "reason": reason,
        },
    )
    db.commit()
    db.expire_all()
    refreshed = _load_tester_user(db, user_id)
    return _to_tester_overview_item(
        refreshed, active_session_count=_count_active_user_sessions(db, user_id)
    )


def update_developer_tester_roles(
    db: Session,
    *,
    user_id: uuid.UUID,
    roles: list[str],
    department_code: str | None = None,
    update_department: bool = False,
    developer: DeveloperAccount,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> DeveloperTesterOverviewItem:
    """Assign Acme business roles (never Developer privilege) and optional department to a tester."""
    user = _load_tester_user(db, user_id)
    unique_names = sorted({name.strip() for name in roles if name and name.strip()})
    if not unique_names:
        raise TesterValidationError("At least one valid Acme business role is required.")

    disallowed = [name for name in unique_names if name not in APPROVED_BUSINESS_ROLES]
    if disallowed:
        raise TesterValidationError(
            "Only approved Acme business roles may be assigned "
            f"({', '.join(sorted(APPROVED_BUSINESS_ROLES))}); rejected: {', '.join(disallowed)}."
        )

    role_rows = db.scalars(select(Role).where(Role.name.in_(unique_names))).all()
    role_map = {r.name: r for r in role_rows}
    missing = [name for name in unique_names if name not in role_map]
    if missing:
        raise TesterValidationError(f"Business role(s) not seeded in database: {', '.join(missing)}.")

    previous_department = user.department.code if user.department else None
    new_department = previous_department
    if update_department:
        if department_code and department_code.strip():
            dept = db.scalar(
                select(Department).where(Department.code == department_code.strip().upper())
            )
            if dept is None:
                raise TesterValidationError(f"Unknown department code '{department_code}'.")
            user.department_id = dept.id
            new_department = dept.code
        else:
            user.department_id = None
            new_department = None

    previous_roles = sorted({ur.role.name for ur in user.user_roles if ur.role is not None})
    for existing_ur in list(user.user_roles):
        db.delete(existing_ur)
    db.flush()

    for role_name in unique_names:
        db.add(
            UserRole(
                user_id=user.id,
                role_id=role_map[role_name].id,
                assigned_by_user_id=None,
            )
        )
    db.flush()

    record_audit_event(
        db,
        event_type="developer.user_roles_updated",
        actor_type="developer",
        actor_id=str(developer.id),
        effective_role="Developer",
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="user",
        resource_id=str(user.id),
        action="update_user_roles",
        outcome="success",
        authorization_decision="allow",
        metadata={
            "target_email": user.email,
            "previous_roles": previous_roles,
            "new_roles": unique_names,
            "previous_department": previous_department,
            "new_department": new_department,
        },
    )
    db.commit()
    db.expire_all()
    refreshed = _load_tester_user(db, user_id)
    return _to_tester_overview_item(
        refreshed, active_session_count=_count_active_user_sessions(db, user_id)
    )
