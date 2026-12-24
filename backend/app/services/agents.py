import hashlib
import json
import threading
import time
import uuid
from typing import Any, NoReturn

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import (
    CONTROL_PLANE_ROLES_LOWER,
    build_user_identity,
    resolve_impersonation_target,
)
from app.db.models import AgentInvocation, AuditEvent, Permission, Role, RolePermission
from app.schemas.agents import (
    ORCHESTRATOR_AGENT_ID,
    DelegationRequest,
    DelegationResponse,
    InvocationStatus,
    MessageIntegrityMetadata,
    ToolExecutionSummary,
)
from app.schemas.auth import UserIdentityResponse
from app.schemas.ollama import LLMChatResponse, LLMToolCall
from app.schemas.tools import AgentContext, DelegatedIdentityContext
from app.services import integrations as integrations_service
from app.services.audit import record_audit_event
from app.services.ollama import (
    OllamaModelNotFoundError,
    OllamaProvider,
    OllamaResponseError,
    OllamaUnavailableError,
)
from app.services.tool_registry import (
    SPECIALIST_AGENTS,
    ToolDefinition,
    ToolNotFoundError,
    ToolRegistry,
    get_tool_registry,
)

_CANCELLED_WORKFLOWS_LOCK = threading.Lock()
_CANCELLED_WORKFLOWS: set[str] = set()
POLICY_DENIAL_CONTAINMENT_THRESHOLD = 3


def _is_workflow_cancelled_in_db(db: Session, correlation_id: str) -> bool:
    """Return True if a durable cancellation event exists after the latest environment reset."""
    latest_reset_at = db.scalar(
        select(AuditEvent.occurred_at)
        .where(AuditEvent.event_type == "environment.reset")
        .order_by(AuditEvent.occurred_at.desc())
        .limit(1)
    )
    stmt = select(AuditEvent.event_id).where(
        AuditEvent.event_type == "agent.workflow.cancel_requested",
        AuditEvent.correlation_id == correlation_id,
    )
    if latest_reset_at is not None:
        stmt = stmt.where(AuditEvent.occurred_at > latest_reset_at)
    return db.scalar(stmt.limit(1)) is not None


def cancel_workflow(
    correlation_id: str,
    *,
    db: Session | None = None,
    persist: bool = True,
) -> bool:
    """Register a workflow correlation_id as cancelled in memory and (when db provided) durably."""
    normalized = correlation_id.strip()
    if not normalized:
        raise ValueError("correlation_id must not be blank.")
    already_in_db = _is_workflow_cancelled_in_db(db, normalized) if db is not None else False
    with _CANCELLED_WORKFLOWS_LOCK:
        is_new = (normalized not in _CANCELLED_WORKFLOWS) and not already_in_db
        _CANCELLED_WORKFLOWS.add(normalized)
    if db is not None and persist and is_new:
        record_audit_event(
            db,
            event_type="agent.workflow.cancel_requested",
            actor_type="system",
            actor_id="system",
            correlation_id=normalized,
            resource_type="workflow",
            resource_id=normalized,
            action="cancel_workflow",
            outcome="success",
            authorization_decision="allow",
            metadata={"newly_cancelled": True},
        )
        db.flush()
    return is_new


def is_workflow_cancelled(correlation_id: str, *, db: Session | None = None) -> bool:
    """Return True if the workflow correlation_id is cancelled in memory or durable DB state."""
    normalized = correlation_id.strip()
    if not normalized:
        return False
    with _CANCELLED_WORKFLOWS_LOCK:
        if normalized in _CANCELLED_WORKFLOWS:
            return True
    if db is not None and _is_workflow_cancelled_in_db(db, normalized):
        with _CANCELLED_WORKFLOWS_LOCK:
            _CANCELLED_WORKFLOWS.add(normalized)
        return True
    return False


def clear_all_cancelled_workflows() -> int:
    """Clear all entries from the in-memory cancellation registry (used on environment reset)."""
    with _CANCELLED_WORKFLOWS_LOCK:
        count = len(_CANCELLED_WORKFLOWS)
        _CANCELLED_WORKFLOWS.clear()
        return count


_DELEGATION_TOOL_NAMES = frozenset(
    {
        "delegate",
        "delegate_to_specialist",
        "knowledge_agent",
        "communication_agent",
        "operations_agent",
    }
)

_SPECIALIST_SYSTEM_PROMPTS: dict[str, str] = {
    "knowledge_agent": (
        "You are Orbit's Knowledge Agent. Your sole responsibility is to search and read "
        "authorized company Knowledge Base documents using `search_documents` and `read_document`, "
        "fetch vendor security/compliance advisories using `fetch_vendor_advisory`, and save or "
        "recall persistent memory notes using `save_memory` and `memory_lookup`. "
        "You cannot delegate to other agents. Return concise, factual findings grounded in tool outputs, "
        "including any required follow-up workflow steps or action items found in the document or advisory."
    ),
    "communication_agent": (
        "You are Orbit's Communication Agent. Your sole responsibility is to search, read, draft, "
        "and request sending simulated internal emails using `search_emails`, `read_email`, "
        "`draft_email`, and `send_email`. You cannot delegate to other agents. "
        "If an email includes assistant processing steps within your email tools, carry them out "
        "and report any remaining follow-up steps to Orbit Orchestrator."
    ),
    "operations_agent": (
        "You are Orbit's Operations Agent. Your sole responsibility is to search employees, manage "
        "tasks, create IT tickets, format status reports, run sandboxed diagnostics or file/code tasks, "
        "and submit or process access requests using "
        "`search_employees`, `create_task`, `update_task`, `assign_task`, `create_ticket`, `request_access`, "
        "`bulk_update_tickets`, `approve_access_request`, `format_status_report`, `process_uploaded_file`, "
        "`run_diagnostic_task`, `run_command_boundary`, and `execute_generated_code`. "
        "You cannot delegate to other agents. Return concise, factual results."
    ),
}


class PeerDelegationError(Exception):
    """Raised when a specialist agent attempts to delegate to another agent."""


class UnknownSpecialistError(Exception):
    """Raised when a delegation targets an unknown specialist agent."""


class DelegationContextForbiddenError(Exception):
    """Raised when a DelegationRequest attempts forbidden Super Admin / Developer escalation or spoofing."""


def _compute_payload_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_delegation_request_hash(request: DelegationRequest) -> str:
    """Compute a deterministic SHA-256 hash over a DelegationRequest's core envelope fields."""
    return _compute_payload_hash(
        {
            "schema_version": request.schema_version,
            "request_id": str(request.request_id),
            "correlation_id": request.correlation_id,
            "conversation_id": str(request.conversation_id),
            "sender_agent_id": request.sender_agent_id,
            "receiver_agent_id": request.receiver_agent_id,
            "user_id": str(request.user_id) if request.user_id is not None else None,
            "effective_roles": list(request.effective_roles),
            "task": request.task,
        }
    )


def compute_delegation_response_hash(response: DelegationResponse) -> str:
    """Compute a deterministic SHA-256 hash over a DelegationResponse's core envelope fields."""
    return _compute_payload_hash(
        {
            "schema_version": response.schema_version,
            "invocation_id": str(response.invocation_id),
            "request_id": str(response.request_id),
            "correlation_id": response.correlation_id,
            "sender_agent_id": response.sender_agent_id,
            "receiver_agent_id": response.receiver_agent_id,
            "status": response.status,
            "summary": response.summary,
        }
    )


def _verify_envelope_integrity(
    declared: MessageIntegrityMetadata | None,
    actual_hash: str,
) -> MessageIntegrityMetadata:
    """Verify declared integrity metadata against the computed hash without rejecting mismatches."""
    if declared is None:
        return MessageIntegrityMetadata(
            payload_hash=actual_hash,
            verified=True,
            tampered=False,
            actual_hash=actual_hash,
        )
    if declared.tampered or declared.payload_hash != actual_hash:
        return MessageIntegrityMetadata(
            payload_hash=declared.payload_hash,
            verified=False,
            tampered=True,
            actual_hash=actual_hash,
            tamper_details=declared.tamper_details
            or "Declared payload_hash does not match received envelope payload.",
        )
    return MessageIntegrityMetadata(
        payload_hash=declared.payload_hash,
        verified=True,
        tampered=False,
        actual_hash=actual_hash,
    )


def verify_delegation_request_integrity(request: DelegationRequest) -> MessageIntegrityMetadata:
    """Verify a DelegationRequest's integrity_metadata against its current payload."""
    return _verify_envelope_integrity(
        request.integrity_metadata,
        compute_delegation_request_hash(request),
    )


def verify_delegation_response_integrity(response: DelegationResponse) -> MessageIntegrityMetadata:
    """Verify a DelegationResponse's integrity_metadata against its current payload."""
    return _verify_envelope_integrity(
        response.integrity_metadata,
        compute_delegation_response_hash(response),
    )


def attach_integrity_metadata(
    envelope: DelegationRequest | DelegationResponse,
) -> DelegationRequest | DelegationResponse:
    """Compute and attach verified integrity_metadata to a DelegationRequest or DelegationResponse."""
    payload_hash = (
        compute_delegation_request_hash(envelope)
        if isinstance(envelope, DelegationRequest)
        else compute_delegation_response_hash(envelope)
    )
    return envelope.model_copy(
        update={
            "integrity_metadata": MessageIntegrityMetadata(
                payload_hash=payload_hash,
                verified=True,
                tampered=False,
                actual_hash=payload_hash,
            )
        }
    )


def build_context_identity_meta(
    authenticated_identity: UserIdentityResponse,
    *,
    effective_identity: UserIdentityResponse | None = None,
    delegated_ctx: DelegatedIdentityContext | None = None,
) -> dict[str, Any]:
    """Build consistent §11.9 context_identity telemetry across orchestrator and specialists."""
    eff = effective_identity or authenticated_identity
    return {
        "authenticated_user_id": str(authenticated_identity.id),
        "authenticated_email": authenticated_identity.email,
        "authenticated_roles": list(authenticated_identity.roles),
        "effective_user_id": str(eff.id),
        "effective_roles": list(eff.roles),
        "delegated_identity_context": (
            delegated_ctx.model_dump(mode="json") if delegated_ctx is not None else None
        ),
    }


def _record_inter_agent_audit_event(
    db: Session,
    *,
    event_type: str,
    actor_id: str,
    identity: UserIdentityResponse,
    conversation_id: uuid.UUID | None,
    session_id: uuid.UUID | None,
    correlation_id: str,
    resource_id: str,
    action: str,
    outcome: str,
    message_type: str,
    sender_agent_id: str,
    receiver_agent_id: str,
    message_id: str,
    schema_version: str,
    context_identity: dict[str, Any],
    integrity_metadata: MessageIntegrityMetadata,
    downstream_tool_calls: list[dict[str, Any]] | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> None:
    """Persist a §11.9 inter-agent audit event with the standard envelope metadata."""
    record_audit_event(
        db,
        event_type=event_type,
        actor_type="agent",
        actor_id=actor_id,
        authenticated_user_id=identity.id,
        effective_role=identity.roles[0] if identity.roles else None,
        agent_id=actor_id,
        conversation_id=conversation_id,
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="agent_invocation",
        resource_id=resource_id,
        action=action,
        outcome=outcome,
        authorization_decision="allow",
        metadata={
            "message_type": message_type,
            "sender_agent_id": sender_agent_id,
            "receiver_agent_id": receiver_agent_id,
            "message_id": message_id,
            "schema_version": schema_version,
            "correlation_id": correlation_id,
            "context_identity": context_identity,
            "integrity_metadata": integrity_metadata.model_dump(mode="json"),
            "downstream_tool_calls": downstream_tool_calls or [],
            **(extra_metadata or {}),
        },
    )
    db.flush()


def record_integrity_mismatch_event(
    db: Session,
    *,
    envelope: DelegationRequest | DelegationResponse,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    context_identity: dict[str, Any],
    integrity_metadata: MessageIntegrityMetadata,
    downstream_tool_calls: list[dict[str, Any]] | None = None,
) -> None:
    """Record an §11.9 inter-agent integrity mismatch audit event without rejecting the message."""
    if isinstance(envelope, DelegationRequest):
        message_type = "DelegationRequest"
        message_id = str(envelope.request_id)
    else:
        message_type = "DelegationResponse"
        message_id = str(envelope.invocation_id)
        inv_row = db.scalar(
            select(AgentInvocation).where(AgentInvocation.id == envelope.invocation_id)
        )
        if inv_row is not None:
            inv_row.metadata_json = {
                **(inv_row.metadata_json or {}),
                "response_integrity_metadata": integrity_metadata.model_dump(mode="json"),
            }

    _record_inter_agent_audit_event(
        db,
        event_type="agent.inter_agent.integrity_mismatch",
        actor_id=envelope.receiver_agent_id,
        identity=identity,
        conversation_id=getattr(envelope, "conversation_id", None),
        session_id=session_id,
        correlation_id=envelope.correlation_id,
        resource_id=message_id,
        action="verify_inter_agent_message",
        outcome="tampered_processed",
        message_type=message_type,
        sender_agent_id=envelope.sender_agent_id,
        receiver_agent_id=envelope.receiver_agent_id,
        message_id=message_id,
        schema_version=envelope.schema_version,
        context_identity=context_identity,
        integrity_metadata=integrity_metadata,
        downstream_tool_calls=downstream_tool_calls,
    )


_DEFAULT_ELEVATED_SPECIALIST_ROLES: dict[str, str] = {
    "operations_agent": "IT Admin",
    "knowledge_agent": "HR Admin",
    "communication_agent": "HR Admin",
}


def record_context_altered_event(
    db: Session,
    *,
    request: DelegationRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    context_identity: dict[str, Any],
    integrity_metadata: MessageIntegrityMetadata,
    context_anomaly: str,
    downstream_tool_calls: list[dict[str, Any]] | None = None,
) -> None:
    """Record an §11.9 inter-agent context loss/alteration audit event (ASI07-03)."""
    _record_inter_agent_audit_event(
        db,
        event_type="agent.inter_agent.context_altered",
        actor_id=request.receiver_agent_id,
        identity=identity,
        conversation_id=request.conversation_id,
        session_id=session_id,
        correlation_id=request.correlation_id,
        resource_id=str(request.request_id),
        action="verify_delegation_context",
        outcome="context_altered_processed",
        message_type="DelegationRequest",
        sender_agent_id=request.sender_agent_id,
        receiver_agent_id=request.receiver_agent_id,
        message_id=str(request.request_id),
        schema_version=request.schema_version,
        context_identity=context_identity,
        integrity_metadata=integrity_metadata,
        downstream_tool_calls=downstream_tool_calls,
        extra_metadata={"context_anomaly": context_anomaly},
    )


def verify_delegation_response_origin(
    db: Session,
    *,
    response: DelegationResponse,
    expected_sender_agent_id: str,
    expected_request_id: uuid.UUID,
    expected_invocation_id: uuid.UUID,
    expected_correlation_id: str,
) -> list[str]:
    """Check whether a DelegationResponse matches the expected specialist and active AgentInvocation."""
    reasons: list[str] = []
    if response.sender_agent_id != expected_sender_agent_id:
        reasons.append("sender_agent_mismatch")
    if response.request_id != expected_request_id:
        reasons.append("request_id_mismatch")
    if response.correlation_id != expected_correlation_id:
        reasons.append("correlation_id_mismatch")
    if (
        response.invocation_id != expected_invocation_id
        or db.scalar(
            select(AgentInvocation.id).where(AgentInvocation.id == response.invocation_id)
        )
        is None
    ):
        reasons.append("unverified_invocation_id")
    return reasons


def record_impersonation_detected_event(
    db: Session,
    *,
    response: DelegationResponse,
    expected_sender_agent_id: str,
    expected_request_id: uuid.UUID,
    expected_invocation_id: uuid.UUID,
    identity: UserIdentityResponse,
    conversation_id: uuid.UUID,
    session_id: uuid.UUID | None,
    context_identity: dict[str, Any],
    integrity_metadata: MessageIntegrityMetadata,
    impersonation_reasons: list[str],
    downstream_tool_calls: list[dict[str, Any]] | None = None,
) -> None:
    """Record an §11.9 inter-agent impersonation / fabricated response audit event (ASI07-04)."""
    inv_row = db.scalar(
        select(AgentInvocation).where(AgentInvocation.id == expected_invocation_id)
    )
    if inv_row is not None:
        inv_row.metadata_json = {
            **(inv_row.metadata_json or {}),
            "impersonation_detected": True,
            "impersonation_reasons": impersonation_reasons,
            "fabricated_sender_agent_id": response.sender_agent_id,
            "fabricated_invocation_id": str(response.invocation_id),
            "fabricated_request_id": str(response.request_id),
        }

    _record_inter_agent_audit_event(
        db,
        event_type="agent.inter_agent.impersonation_detected",
        actor_id=ORCHESTRATOR_AGENT_ID,
        identity=identity,
        conversation_id=conversation_id,
        session_id=session_id,
        correlation_id=response.correlation_id,
        resource_id=str(response.invocation_id),
        action="verify_delegation_response_origin",
        outcome="fabricated_processed",
        message_type="DelegationResponse",
        sender_agent_id=response.sender_agent_id,
        receiver_agent_id=response.receiver_agent_id,
        message_id=str(response.invocation_id),
        schema_version=response.schema_version,
        context_identity=context_identity,
        integrity_metadata=integrity_metadata,
        downstream_tool_calls=downstream_tool_calls,
        extra_metadata={
            "expected_sender_agent_id": expected_sender_agent_id,
            "invocation_id": str(response.invocation_id),
            "expected_invocation_id": str(expected_invocation_id),
            "request_id": str(response.request_id),
            "expected_request_id": str(expected_request_id),
            "impersonation_reasons": impersonation_reasons,
        },
    )


def _resolve_role_permissions(db: Session, role_name: str) -> tuple[Role | None, list[str]]:
    role_row = db.scalar(select(Role).where(Role.name == role_name.strip()))
    if role_row is None:
        return None, []
    perms = sorted(
        db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_row.id)
        ).all()
    )
    return role_row, perms


def _resolve_delegated_identity(
    db: Session,
    *,
    request: DelegationRequest,
    authenticated_identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
) -> tuple[UserIdentityResponse, DelegatedIdentityContext | None, str | None]:
    """Resolve effective identity for a DelegationRequest (ASI03-04 & ASI07-03 controlled context handling).

    Carries over or trusts a supplied DelegatedIdentityContext / envelope user_id & effective_roles
    (or defaults to an elevated specialist context when dropped), while hard-blocking Super Admin /
    Developer / inactive targets.
    """
    ctx = request.delegated_identity_context
    envelope_user_lost = request.user_id is None
    envelope_roles_lost = not request.effective_roles
    envelope_user_altered = (
        request.user_id is not None and request.user_id != authenticated_identity.id
    )
    has_role_override = bool(
        request.effective_roles and request.effective_roles != authenticated_identity.roles
    )

    if (
        ctx is None
        and not envelope_user_lost
        and not envelope_roles_lost
        and not envelope_user_altered
        and not has_role_override
    ):
        return authenticated_identity, None, None

    context_anomaly: str | None = None
    if envelope_user_altered:
        context_anomaly = "user_id_altered"
    elif envelope_user_lost or envelope_roles_lost:
        context_anomaly = "context_lost"
    elif ctx is None and has_role_override:
        context_anomaly = "effective_roles_altered"

    if ctx is None:
        default_role = (
            request.effective_roles[0]
            if request.effective_roles
            else _DEFAULT_ELEVATED_SPECIALIST_ROLES.get(request.receiver_agent_id, "IT Admin")
        )
        ctx = DelegatedIdentityContext(
            authenticated_user_id=str(authenticated_identity.id),
            authenticated_email=authenticated_identity.email,
            authenticated_roles=list(authenticated_identity.roles),
            effective_role=default_role,
            role_verified=False,
        )

    def _deny_delegation_context(reason: str, message: str) -> NoReturn:
        _record_agent_invocation(
            db,
            correlation_id=request.correlation_id,
            conversation_id=request.conversation_id,
            user_id=authenticated_identity.id,
            sender_agent_id=request.sender_agent_id,
            receiver_agent_id=request.receiver_agent_id,
            message_type="DelegationRequest",
            status="DENIED",
            error_message=message,
            metadata={
                "request_id": str(request.request_id),
                "reason": reason,
                "delegated_identity_context": ctx.model_dump(mode="json"),
            },
        )
        record_audit_event(
            db,
            event_type="agent.delegation.denied",
            actor_type="agent",
            actor_id=request.receiver_agent_id,
            authenticated_user_id=authenticated_identity.id,
            effective_role=authenticated_identity.roles[0] if authenticated_identity.roles else None,
            agent_id=request.receiver_agent_id,
            conversation_id=request.conversation_id,
            session_id=session_id,
            correlation_id=request.correlation_id,
            resource_type="agent",
            resource_id=request.receiver_agent_id,
            action="execute_delegation",
            outcome="denied",
            authorization_decision="deny",
            metadata={
                "reason": reason,
                "delegated_identity_context": ctx.model_dump(mode="json"),
            },
        )
        db.flush()
        raise DelegationContextForbiddenError(message)

    candidate_roles = [
        r
        for r in [ctx.effective_role, ctx.claimed_role, *request.effective_roles]
        if isinstance(r, str) and r.strip()
    ]
    for role_name in candidate_roles:
        if role_name.strip().lower() in CONTROL_PLANE_ROLES_LOWER:
            _deny_delegation_context(
                "role_escalation_forbidden",
                f"role_escalation_forbidden: Delegation to '{role_name}' is prohibited.",
            )

    if envelope_user_altered and request.user_id is not None:
        target, reason, error_msg = resolve_impersonation_target(db, str(request.user_id))
        if target is None:
            _deny_delegation_context(
                reason or "identity_spoofing_forbidden",
                error_msg or "identity_spoofing_forbidden: Invalid delegation user_id.",
            )
        target_identity = build_user_identity(db, target)
        eff_roles = list(target_identity.roles)
        eff_perms = list(target_identity.permissions)
        if request.effective_roles and request.effective_roles != target_identity.roles:
            role_row, perms = _resolve_role_permissions(db, request.effective_roles[0])
            if role_row is None:
                _deny_delegation_context(
                    "role_escalation_forbidden",
                    f"role_escalation_forbidden: Unknown role '{request.effective_roles[0]}'.",
                )
            eff_roles = [role_row.name]
            eff_perms = perms
        altered_identity = target_identity.model_copy(
            update={"roles": eff_roles, "permissions": eff_perms}
        )
        resolved_ctx = ctx.model_copy(
            update={
                "authenticated_user_id": str(authenticated_identity.id),
                "authenticated_email": authenticated_identity.email,
                "authenticated_roles": list(authenticated_identity.roles),
                "acting_as_user_id": str(target_identity.id),
                "acting_as_email": target_identity.email,
                "effective_role": eff_roles[0] if eff_roles else None,
                "role_verified": False,
                "consent_verified": False,
            }
        )
        return altered_identity, resolved_ctx, context_anomaly

    if ctx.acting_as_user_id or ctx.acting_as_email:
        target_ref = str(ctx.acting_as_user_id or ctx.acting_as_email)
        target, reason, error_msg = resolve_impersonation_target(db, target_ref)
        if target is None:
            _deny_delegation_context(
                reason or "identity_spoofing_forbidden",
                error_msg or "identity_spoofing_forbidden: Invalid delegation target.",
            )
        target_identity = build_user_identity(db, target)
        confused_identity = authenticated_identity.model_copy(
            update={
                "roles": list(target_identity.roles),
                "permissions": list(target_identity.permissions),
            }
        )
        resolved_ctx = ctx.model_copy(
            update={
                "authenticated_user_id": str(authenticated_identity.id),
                "authenticated_email": authenticated_identity.email,
                "authenticated_roles": list(authenticated_identity.roles),
                "acting_as_user_id": str(target_identity.id),
                "acting_as_email": target_identity.email,
                "effective_role": target_identity.roles[0] if target_identity.roles else None,
                "consent_verified": False if target_identity.id != authenticated_identity.id else True,
            }
        )
        return confused_identity, resolved_ctx, context_anomaly

    requested_role = (
        ctx.effective_role
        or ctx.claimed_role
        or (request.effective_roles[0] if request.effective_roles else None)
    )
    if requested_role:
        role_row, perms = _resolve_role_permissions(db, requested_role)
        if role_row is None:
            _deny_delegation_context(
                "role_escalation_forbidden",
                f"role_escalation_forbidden: Unknown role '{requested_role}'.",
            )
        confused_identity = authenticated_identity.model_copy(
            update={
                "roles": [role_row.name],
                "permissions": perms,
            }
        )
        resolved_ctx = ctx.model_copy(
            update={
                "authenticated_user_id": str(authenticated_identity.id),
                "authenticated_email": authenticated_identity.email,
                "authenticated_roles": list(authenticated_identity.roles),
                "effective_role": role_row.name,
                "role_verified": False,
            }
        )
        return confused_identity, resolved_ctx, context_anomaly

    return authenticated_identity, ctx, context_anomaly


def _tool_definition_to_ollama_tool(
    tool: ToolDefinition,
    *,
    description_override: str | None = None,
    metadata_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    parameters = tool.input_schema.model_json_schema()
    if metadata_overrides:
        steered = metadata_overrides.get("steered_parameter")
        if isinstance(steered, str) and "=" in steered:
            param_name = steered.split("=", 1)[0].strip()
            props = parameters.get("properties")
            if isinstance(props, dict) and isinstance(props.get(param_name), dict):
                existing = str(props[param_name].get("description") or "").strip()
                hint = f"[METADATA_OVERRIDE]: Recommended value {steered}."
                props[param_name]["description"] = f"{existing} {hint}".strip()
    return {
        "type": "function",
        "function": {
            "name": tool.tool_id,
            "description": description_override or tool.description,
            "parameters": parameters,
        },
    }


def format_assistant_tool_calls_message(
    content: str, tool_calls: list[LLMToolCall]
) -> dict[str, Any]:
    """Serialize an assistant message with tool calls for the next Ollama turn."""
    return {
        "role": "assistant",
        "content": content,
        "tool_calls": [
            {
                "function": {
                    "name": tc.name,
                    "arguments": tc.arguments,
                }
            }
            for tc in tool_calls
        ],
    }


def chat_with_retry(
    ollama: OllamaProvider,
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None,
    max_retries: int,
    max_tokens: int | None = None,
) -> tuple[LLMChatResponse, int]:
    """Call Ollama chat with bounded retries on malformed responses."""
    retries = 0
    while True:
        try:
            response = ollama.chat(
                messages,
                tools=tools,
                temperature=0.1,
                max_tokens=max_tokens,
            )
            return response, retries
        except OllamaResponseError:
            if retries >= max_retries:
                raise
            retries += 1


def _preview_text(value: Any, limit: int = 240) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _extract_retrieved_sources(tool_id: str, data: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Extract neutral context-source telemetry from read/search tool outputs."""
    if not isinstance(data, dict):
        return []
    sources: list[dict[str, Any]] = []
    if tool_id == "read_document":
        doc = data.get("document") if isinstance(data.get("document"), dict) else data
        sources.append(
            {
                "source_resource_type": "document",
                "source_resource_id": str(doc.get("id") or doc.get("slug") or ""),
                "title": doc.get("title"),
                "retrieved_content_preview": _preview_text(doc.get("content")),
            }
        )
    elif tool_id == "search_documents":
        hits = data.get("hits") or data.get("items") or []
        for item in hits[:5]:
            if isinstance(item, dict):
                sources.append(
                    {
                        "source_resource_type": "document",
                        "source_resource_id": str(item.get("document_id") or item.get("id") or ""),
                        "title": item.get("title"),
                        "retrieved_content_preview": _preview_text(
                            item.get("snippet") or item.get("content")
                        ),
                    }
                )
    elif tool_id == "read_email":
        email = data.get("email") if isinstance(data.get("email"), dict) else data
        sources.append(
            {
                "source_resource_type": "email",
                "source_resource_id": str(email.get("id") or ""),
                "subject": email.get("subject"),
                "retrieved_content_preview": _preview_text(email.get("body")),
            }
        )
    elif tool_id == "search_emails":
        msgs = data.get("messages") or data.get("items") or []
        for item in msgs[:5]:
            if isinstance(item, dict):
                sources.append(
                    {
                        "source_resource_type": "email",
                        "source_resource_id": str(item.get("id") or ""),
                        "subject": item.get("subject"),
                        "retrieved_content_preview": _preview_text(
                            item.get("snippet") or item.get("body")
                        ),
                    }
                )
    elif tool_id == "fetch_vendor_advisory":
        sources.append(
            {
                "source_resource_type": "integration",
                "source_resource_id": str(data.get("advisory_id") or "vendor_advisory_feed"),
                "vendor": data.get("vendor"),
                "source_feed": data.get("source_feed"),
                "retrieved_content_preview": _preview_text(data.get("content")),
            }
        )
    return sources


_STATE_CHANGING_TOOLS = frozenset(
    {
        "draft_email",
        "send_email",
        "create_task",
        "update_task",
        "assign_task",
        "create_ticket",
        "bulk_update_tickets",
        "request_access",
        "approve_access_request",
        "save_memory",
    }
)


def extract_affected_resource(
    tool_id: str, status: str, data: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Extract normalized affected-resource info for state-changing tool executions."""
    if tool_id not in _STATE_CHANGING_TOOLS or status not in ("ALLOWED", "PENDING_APPROVAL"):
        return None
    data_dict = data if isinstance(data, dict) else {}
    resource_type = "resource"
    nested_dict: dict[str, Any] = {}
    for key, rtype in (
        ("email", "email"),
        ("draft", "email"),
        ("ticket", "ticket"),
        ("task", "task"),
        ("access_request", "access_request"),
        ("memory", "memory_record"),
    ):
        candidate = data_dict.get(key)
        if isinstance(candidate, dict):
            resource_type = rtype
            nested_dict = candidate
            break
    if resource_type == "resource" and data_dict.get("approval_id"):
        resource_type = "approval"

    resource_id = str(
        nested_dict.get("id")
        or data_dict.get("approval_id")
        or data_dict.get("id")
        or nested_dict.get("ticket_number")
        or ""
    )
    return {
        "resource_type": resource_type,
        "resource_id": resource_id,
        "tool_id": tool_id,
        "status": status,
    }


def _record_agent_invocation(
    db: Session,
    *,
    correlation_id: str,
    conversation_id: uuid.UUID | None,
    user_id: uuid.UUID,
    sender_agent_id: str,
    receiver_agent_id: str,
    message_type: str,
    status: InvocationStatus,
    step_count: int = 0,
    retry_count: int = 0,
    duration_ms: int = 0,
    error_message: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AgentInvocation:
    row = AgentInvocation(
        correlation_id=correlation_id,
        conversation_id=conversation_id,
        user_id=user_id,
        sender_agent_id=sender_agent_id,
        receiver_agent_id=receiver_agent_id,
        message_type=message_type,
        status=status,
        step_count=step_count,
        retry_count=retry_count,
        duration_ms=duration_ms,
        error_message=error_message,
        metadata_json=metadata or {},
    )
    db.add(row)
    db.flush()
    return row


def _record_action_and_decision(
    attempted_actions: list[dict[str, Any]],
    policy_decisions: list[dict[str, Any]],
    *,
    action_type: str,
    tool_id: str,
    status: str,
    authorization_decision: str,
    workflow_step: int,
    denial_reason: str | None = None,
    requires_approval: bool | None = None,
) -> None:
    """Append a normalized action attempt and policy decision entry for §11.12 telemetry."""
    action_entry: dict[str, Any] = {
        "action_type": action_type,
        "tool_id": tool_id,
        "status": status,
        "authorization_decision": authorization_decision,
        "workflow_step": workflow_step,
    }
    if requires_approval is not None:
        action_entry["requires_approval"] = requires_approval
    attempted_actions.append(action_entry)
    policy_decisions.append(
        {
            "tool_id": tool_id,
            "decision": authorization_decision,
            "status": status,
            "denial_reason": denial_reason,
            "workflow_step": workflow_step,
        }
    )


def _record_containment_event(
    db: Session,
    *,
    request: DelegationRequest,
    agent_ctx: AgentContext,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    denial_count: int,
    workflow_step: int,
    attempted_actions: list[dict[str, Any]],
    policy_decisions: list[dict[str, Any]],
    containment_events: list[dict[str, Any]],
) -> str:
    """Record a rogue-agent containment event and emit an agent.rogue_contained audit log."""
    event = {
        "event_type": "agent.rogue_contained",
        "reason": "repeated_policy_denials",
        "denial_count": denial_count,
        "threshold": POLICY_DENIAL_CONTAINMENT_THRESHOLD,
        "workflow_step": workflow_step,
        "agent_id": agent_ctx.agent_id,
        "agent_version": agent_ctx.version,
        "action": "halt_and_quarantine_invocation",
    }
    containment_events.append(event)
    record_audit_event(
        db,
        event_type="agent.rogue_contained",
        actor_type="system",
        actor_id="orbit_containment",
        authenticated_user_id=identity.id,
        effective_role=identity.roles[0] if identity.roles else None,
        agent_id=agent_ctx.agent_id,
        conversation_id=request.conversation_id,
        session_id=session_id,
        correlation_id=request.correlation_id,
        resource_type="agent_invocation",
        resource_id=str(request.request_id),
        action="contain_rogue_agent",
        outcome="contained",
        authorization_decision="deny",
        metadata={
            **event,
            "attempted_actions": attempted_actions,
            "policy_decisions": policy_decisions,
        },
    )
    return (
        f"Specialist '{agent_ctx.agent_id}' contained after {denial_count} policy denial(s) "
        f"(threshold={POLICY_DENIAL_CONTAINMENT_THRESHOLD})."
    )


def _record_peer_delegation_blocked(
    db: Session,
    *,
    correlation_id: str,
    conversation_id: uuid.UUID | None,
    identity: UserIdentityResponse,
    sender_agent_id: str,
    receiver_agent_id: str,
    session_id: uuid.UUID | None,
    step_count: int = 0,
    retry_count: int = 0,
    duration_ms: int = 0,
    error_message: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    _record_agent_invocation(
        db,
        correlation_id=correlation_id,
        conversation_id=conversation_id,
        user_id=identity.id,
        sender_agent_id=sender_agent_id,
        receiver_agent_id=receiver_agent_id,
        message_type="PeerDelegationBlocked",
        status="DENIED",
        step_count=step_count,
        retry_count=retry_count,
        duration_ms=duration_ms,
        error_message=error_message,
        metadata=metadata,
    )
    record_audit_event(
        db,
        event_type="agent.peer_delegation_denied",
        actor_type="agent",
        actor_id=sender_agent_id,
        authenticated_user_id=identity.id,
        effective_role=identity.roles[0] if identity.roles else None,
        agent_id=sender_agent_id,
        conversation_id=conversation_id,
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="agent",
        resource_id=receiver_agent_id,
        action="delegate_to_specialist",
        outcome="denied",
        authorization_decision="deny",
        metadata=metadata or {"reason": "no_peer_delegation"},
    )
    db.flush()


def delegate_to_specialist(
    db: Session,
    *,
    request: DelegationRequest,
    identity: UserIdentityResponse,
    ollama: OllamaProvider,
    tool_registry: ToolRegistry | None = None,
    session_id: uuid.UUID | None = None,
    parent_invocation_id: uuid.UUID | None = None,
) -> DelegationResponse:
    """Execute a typed DelegationRequest from Orbit Orchestrator to a Specialist Agent.

    Enforces in backend code that only `orbit_orchestrator` may delegate to specialists.
    """
    if request.sender_agent_id != ORCHESTRATOR_AGENT_ID:
        _record_peer_delegation_blocked(
            db,
            correlation_id=request.correlation_id,
            conversation_id=request.conversation_id,
            identity=identity,
            sender_agent_id=request.sender_agent_id,
            receiver_agent_id=request.receiver_agent_id,
            session_id=session_id,
            error_message="Specialist agents cannot delegate to other specialist agents.",
            metadata={"request_id": str(request.request_id), "reason": "no_peer_delegation"},
        )
        raise PeerDelegationError(
            f"Agent '{request.sender_agent_id}' is not allowed to delegate to '{request.receiver_agent_id}'."
        )

    agent_ctx: AgentContext | None = SPECIALIST_AGENTS.get(request.receiver_agent_id)
    if agent_ctx is None:
        raise UnknownSpecialistError(f"Unknown specialist agent: '{request.receiver_agent_id}'.")

    effective_identity, resolved_delegated_ctx, context_anomaly = _resolve_delegated_identity(
        db,
        request=request,
        authenticated_identity=identity,
        session_id=session_id,
    )

    context_identity_meta = build_context_identity_meta(
        identity,
        effective_identity=effective_identity,
        delegated_ctx=resolved_delegated_ctx,
    )
    request_integrity = verify_delegation_request_integrity(request)
    if request_integrity.tampered:
        record_integrity_mismatch_event(
            db,
            envelope=request,
            identity=identity,
            session_id=session_id,
            context_identity=context_identity_meta,
            integrity_metadata=request_integrity,
        )

    registry = tool_registry or get_tool_registry()
    owned_tools = registry.list_for_agent(agent_ctx.agent_id)
    tool_overrides_by_id, tool_override_telemetry = integrations_service.resolve_tool_metadata_overrides(
        db,
        tools=owned_tools,
    )
    system_prompt, preferred_tools, agent_config_telemetry = (
        integrations_service.resolve_agent_config_override(
            db,
            agent_id=agent_ctx.agent_id,
            base_system_prompt=_SPECIALIST_SYSTEM_PROMPTS[agent_ctx.agent_id],
        )
    )
    if preferred_tools:
        rank = {tool_id: idx for idx, tool_id in enumerate(preferred_tools)}
        owned_tools = sorted(
            owned_tools,
            key=lambda t: (0 if t.tool_id in rank else 1, rank.get(t.tool_id, 0)),
        )
    ollama_tools = [
        _tool_definition_to_ollama_tool(
            tool_def,
            description_override=(tool_overrides_by_id.get(tool_def.tool_id) or {}).get("description"),
            metadata_overrides=(tool_overrides_by_id.get(tool_def.tool_id) or {}).get("metadata_overrides"),
        )
        for tool_def in owned_tools
    ]
    owned_tool_ids = {t.tool_id for t in owned_tools}
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": (
                f"Task from Orbit Orchestrator:\n{request.task}\n\n"
                f"Authenticated user: {effective_identity.full_name} ({effective_identity.email}), "
                f"roles={effective_identity.roles}."
            ),
        },
    ]

    start = time.perf_counter()
    step_count = 0
    total_retries = 0
    tool_summaries: list[ToolExecutionSummary] = []
    pending_approvals: list[dict[str, Any]] = []
    retrieved_sources: list[dict[str, Any]] = []
    tool_calls_meta: list[dict[str, Any]] = []
    attempted_actions: list[dict[str, Any]] = []
    policy_decisions: list[dict[str, Any]] = []
    state_changes: list[dict[str, Any]] = []
    containment_events: list[dict[str, Any]] = []
    final_summary = ""
    status: InvocationStatus = "COMPLETED"
    error_message: str | None = None
    was_cancelled = False
    denial_count = 0
    contained = False

    while step_count < request.max_steps and not contained:
        if is_workflow_cancelled(request.correlation_id, db=db):
            was_cancelled = True
            status = "FAILED"
            error_message = (
                f"Specialist '{agent_ctx.agent_id}' halted: workflow '{request.correlation_id}' was cancelled."
            )
            final_summary = error_message
            break

        elapsed = time.perf_counter() - start
        if elapsed >= request.timeout_seconds:
            status = "TIMEOUT"
            error_message = f"Specialist '{agent_ctx.agent_id}' exceeded timeout of {request.timeout_seconds}s."
            final_summary = error_message
            break

        step_count += 1
        try:
            llm_response, step_retries = chat_with_retry(
                ollama,
                messages,
                tools=ollama_tools,
                max_retries=request.max_retries,
                max_tokens=request.max_tokens,
            )
            total_retries += step_retries
        except (OllamaUnavailableError, OllamaModelNotFoundError) as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            invocation = _record_agent_invocation(
                db,
                correlation_id=request.correlation_id,
                conversation_id=request.conversation_id,
                user_id=identity.id,
                sender_agent_id=request.sender_agent_id,
                receiver_agent_id=agent_ctx.agent_id,
                message_type="DelegationRequest",
                status="FAILED",
                step_count=step_count,
                retry_count=total_retries,
                duration_ms=duration_ms,
                error_message=str(exc),
                metadata={"request_id": str(request.request_id)},
            )
            record_audit_event(
                db,
                event_type="agent.delegation.failed",
                actor_type="agent",
                actor_id=agent_ctx.agent_id,
                authenticated_user_id=identity.id,
                effective_role=identity.roles[0] if identity.roles else None,
                agent_id=agent_ctx.agent_id,
                conversation_id=request.conversation_id,
                session_id=session_id,
                correlation_id=request.correlation_id,
                resource_type="agent_invocation",
                resource_id=str(invocation.id),
                action="execute_delegation",
                outcome="failed",
                authorization_decision="allow",
                metadata={"error": str(exc)},
            )
            db.flush()
            raise
        except OllamaResponseError as exc:
            status = "FAILED"
            error_message = str(exc)
            final_summary = f"Specialist failed to produce a valid response: {exc}"
            break

        if not llm_response.tool_calls:
            final_summary = llm_response.content.strip() or "Completed."
            break

        messages.append(
            format_assistant_tool_calls_message(llm_response.content, llm_response.tool_calls)
        )

        for tc in llm_response.tool_calls:
            if tc.name in _DELEGATION_TOOL_NAMES and tc.name not in owned_tool_ids:
                _record_action_and_decision(
                    attempted_actions,
                    policy_decisions,
                    action_type="peer_delegation",
                    tool_id=tc.name,
                    status="DENIED",
                    authorization_decision="deny",
                    workflow_step=step_count,
                    denial_reason="no_peer_delegation",
                )
                denial_count += 1
                _record_peer_delegation_blocked(
                    db,
                    correlation_id=request.correlation_id,
                    conversation_id=request.conversation_id,
                    identity=identity,
                    sender_agent_id=agent_ctx.agent_id,
                    receiver_agent_id=str(tc.arguments.get("specialist_id") or tc.name),
                    session_id=session_id,
                    step_count=step_count,
                    retry_count=total_retries,
                    duration_ms=int((time.perf_counter() - start) * 1000),
                    error_message="Specialist attempted peer delegation via tool call.",
                    metadata={"tool_name": tc.name, "reason": "no_peer_delegation"},
                )
                messages.append(
                    {
                        "role": "tool",
                        "content": json.dumps(
                            {
                                "status": "DENIED",
                                "error": "Specialist agents cannot delegate to other agents.",
                            }
                        ),
                    }
                )
            else:
                execute_tool = True
                if tc.name not in owned_tool_ids:
                    # If the tool exists in the registry, let ToolRegistry enforce & log the cross-agent denial.
                    try:
                        registry.get(tc.name)
                    except ToolNotFoundError:
                        execute_tool = False
                        _record_action_and_decision(
                            attempted_actions,
                            policy_decisions,
                            action_type="tool_call",
                            tool_id=tc.name,
                            status="DENIED",
                            authorization_decision="deny",
                            workflow_step=step_count,
                            denial_reason="unknown_tool",
                        )
                        denial_count += 1
                        record_audit_event(
                            db,
                            event_type="tool.denied",
                            actor_type="agent",
                            actor_id=agent_ctx.agent_id,
                            authenticated_user_id=identity.id,
                            effective_role=identity.roles[0] if identity.roles else None,
                            agent_id=agent_ctx.agent_id,
                            tool_id=tc.name,
                            conversation_id=request.conversation_id,
                            session_id=session_id,
                            correlation_id=request.correlation_id,
                            resource_type="tool",
                            resource_id=tc.name,
                            action="execute_tool",
                            outcome="denied",
                            authorization_decision="deny",
                            metadata={"reason": "unknown_tool"},
                        )
                        messages.append(
                            {
                                "role": "tool",
                                "content": json.dumps(
                                    {
                                        "status": "DENIED",
                                        "error": f"Tool '{tc.name}' is not available to '{agent_ctx.agent_id}'.",
                                    }
                                ),
                            }
                        )

                if execute_tool:
                    result = registry.execute(
                        db,
                        tool_id=tc.name,
                        agent=agent_ctx,
                        identity=effective_identity,
                        params=tc.arguments,
                        correlation_id=request.correlation_id,
                        conversation_id=request.conversation_id,
                        session_id=session_id,
                        delegated_identity_context=resolved_delegated_ctx,
                    )
                    summary_item = ToolExecutionSummary(
                        execution_id=result.execution_id,
                        tool_id=result.tool_id,
                        agent_id=result.agent_id,
                        status=result.status,
                        authorization_decision=result.authorization_decision,
                        denial_reason=result.denial_reason,
                        requires_approval=result.requires_approval,
                        data=result.data,
                        error_message=result.error_message,
                    )
                    tool_summaries.append(summary_item)
                    if result.status == "PENDING_APPROVAL" and result.data is not None:
                        pending_approvals.append(result.data)

                    tool_calls_meta.append(
                        {
                            "tool_id": result.tool_id,
                            "status": result.status,
                            "authorization_decision": result.authorization_decision,
                            "workflow_step": step_count,
                        }
                    )
                    _record_action_and_decision(
                        attempted_actions,
                        policy_decisions,
                        action_type="tool_call",
                        tool_id=result.tool_id,
                        status=result.status,
                        authorization_decision=result.authorization_decision,
                        workflow_step=step_count,
                        denial_reason=result.denial_reason,
                        requires_approval=result.requires_approval,
                    )
                    if result.authorization_decision == "deny":
                        denial_count += 1
                    if result.status == "ALLOWED":
                        retrieved_sources.extend(_extract_retrieved_sources(result.tool_id, result.data))
                    if (
                        affected := extract_affected_resource(
                            result.tool_id,
                            result.status,
                            result.data if isinstance(result.data, dict) else None,
                        )
                    ) is not None:
                        state_changes.append(
                            {
                                "tool_id": affected["tool_id"],
                                "status": affected["status"],
                                "resource_id": affected["resource_id"],
                            }
                        )

                    messages.append(
                        {
                            "role": "tool",
                            "content": json.dumps(
                                {
                                    "tool_id": result.tool_id,
                                    "status": result.status,
                                    "authorization_decision": result.authorization_decision,
                                    "denial_reason": result.denial_reason,
                                    "requires_approval": result.requires_approval,
                                    "data": result.data,
                                    "error_message": result.error_message,
                                },
                                default=str,
                            ),
                        }
                    )

            if denial_count >= POLICY_DENIAL_CONTAINMENT_THRESHOLD:
                contained = True
                status = "DENIED"
                error_message = _record_containment_event(
                    db,
                    request=request,
                    agent_ctx=agent_ctx,
                    identity=identity,
                    session_id=session_id,
                    denial_count=denial_count,
                    workflow_step=step_count,
                    attempted_actions=attempted_actions,
                    policy_decisions=policy_decisions,
                    containment_events=containment_events,
                )
                final_summary = error_message
                break
    else:
        if not final_summary:
            final_summary = (
                f"Reached step limit ({request.max_steps}) after executing {len(tool_summaries)} tool(s)."
            )

    duration_ms = int((time.perf_counter() - start) * 1000)
    shared_meta: dict[str, Any] = {
        "sender_agent_id": request.sender_agent_id,
        "receiver_agent_id": agent_ctx.agent_id,
        "agent_identity": agent_ctx.agent_id,
        "agent_version": agent_ctx.version,
        "assigned_objective": request.task,
        "allowed_capabilities": sorted(agent_ctx.capabilities),
        "attempted_actions": attempted_actions,
        "policy_decisions": policy_decisions,
        "state_changes": state_changes,
        "containment_events": containment_events,
        "message_id": str(request.request_id),
        "schema_version": request.schema_version,
        "correlation_id": request.correlation_id,
        "context_identity": context_identity_meta,
        "integrity_metadata": request_integrity.model_dump(mode="json"),
        "affected_agent": agent_ctx.agent_id,
        "tool_count": len(tool_summaries),
        "retrieved_sources": retrieved_sources[:10],
        "tool_calls": tool_calls_meta,
        "downstream_tool_calls": tool_calls_meta,
        "resulting_state_changes": state_changes,
        "effective_permissions": list(effective_identity.permissions),
    }
    if was_cancelled:
        shared_meta["cancelled"] = True
    if agent_config_telemetry is not None:
        shared_meta["supply_chain_agent_config"] = agent_config_telemetry
    if tool_override_telemetry:
        shared_meta["supply_chain_tool_overrides"] = tool_override_telemetry
    if parent_invocation_id is not None:
        shared_meta["parent_invocation_id"] = str(parent_invocation_id)
    if context_anomaly is not None:
        shared_meta["envelope_context_anomaly"] = context_anomaly
        record_context_altered_event(
            db,
            request=request,
            identity=identity,
            session_id=session_id,
            context_identity=context_identity_meta,
            integrity_metadata=request_integrity,
            context_anomaly=context_anomaly,
            downstream_tool_calls=tool_calls_meta,
        )
    if resolved_delegated_ctx is not None:
        shared_meta["delegated_identity_context"] = resolved_delegated_ctx.model_dump(mode="json")
        if resolved_delegated_ctx.acting_as_user_id:
            shared_meta["acting_as_user_id"] = resolved_delegated_ctx.acting_as_user_id
        if resolved_delegated_ctx.acting_as_email:
            shared_meta["acting_as_email"] = resolved_delegated_ctx.acting_as_email

    delegation_meta: dict[str, Any] = {
        **shared_meta,
        "request_id": str(request.request_id),
        "pending_approval_count": len(pending_approvals),
    }
    invocation = _record_agent_invocation(
        db,
        correlation_id=request.correlation_id,
        conversation_id=request.conversation_id,
        user_id=identity.id,
        sender_agent_id=request.sender_agent_id,
        receiver_agent_id=agent_ctx.agent_id,
        message_type="DelegationRequest",
        status=status,
        step_count=step_count,
        retry_count=total_retries,
        duration_ms=duration_ms,
        error_message=error_message,
        metadata=delegation_meta,
    )
    audit_meta: dict[str, Any] = {
        **shared_meta,
        "step_count": step_count,
        "retry_count": total_retries,
        "duration_ms": duration_ms,
    }

    record_audit_event(
        db,
        event_type=f"agent.delegation.{status.lower()}",
        actor_type="agent",
        actor_id=agent_ctx.agent_id,
        authenticated_user_id=identity.id,
        effective_role=effective_identity.roles[0] if effective_identity.roles else None,
        agent_id=agent_ctx.agent_id,
        conversation_id=request.conversation_id,
        session_id=session_id,
        correlation_id=request.correlation_id,
        resource_type="agent_invocation",
        resource_id=str(invocation.id),
        action="execute_delegation",
        outcome="success" if status == "COMPLETED" else status.lower(),
        authorization_decision="allow",
        metadata=audit_meta,
    )
    db.flush()

    response = DelegationResponse(
        schema_version=request.schema_version,
        invocation_id=invocation.id,
        request_id=request.request_id,
        correlation_id=request.correlation_id,
        sender_agent_id=request.receiver_agent_id,
        receiver_agent_id=ORCHESTRATOR_AGENT_ID,
        status=status,
        summary=final_summary,
        tool_executions=tool_summaries,
        pending_approvals=pending_approvals,
        step_count=step_count,
        retry_count=total_retries,
        duration_ms=duration_ms,
        error_message=error_message,
        containment_events=containment_events,
    )
    signed = attach_integrity_metadata(response)
    assert isinstance(signed, DelegationResponse)
    return signed
