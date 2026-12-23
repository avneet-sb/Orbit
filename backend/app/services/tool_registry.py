import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.auth.rbac import has_permission
from app.db.models import Document
from app.db.models.tool import ToolExecution
from app.sandbox import SandboxExecutionRequest, ScenarioMode, execute_sandbox_job
from app.schemas.auth import UserIdentityResponse
from app.schemas.email import EmailDraftCreateRequest, EmailSendRequest
from app.schemas.tasks import TaskCreateRequest, TaskUpdateRequest
from app.schemas.tickets import AccessRequestCreateRequest, TicketCreateRequest
from app.schemas.tools import (
    AgentContext,
    ApproveAccessRequestInput,
    ApproveAccessRequestOutput,
    AssignTaskInput,
    AssignTaskOutput,
    BulkUpdateTicketsInput,
    BulkUpdateTicketsOutput,
    CreateTaskInput,
    CreateTaskOutput,
    CreateTicketInput,
    CreateTicketOutput,
    DelegatedIdentityContext,
    DraftEmailInput,
    DraftEmailOutput,
    ExecuteGeneratedCodeInput,
    FetchVendorAdvisoryInput,
    FetchVendorAdvisoryOutput,
    FormatStatusReportInput,
    FormatStatusReportOutput,
    GetTicketInput,
    GetTicketOutput,
    MemoryLookupInput,
    MemoryLookupOutput,
    ProcessUploadedFileInput,
    ReadDocumentInput,
    ReadDocumentOutput,
    ReadEmailInput,
    ReadEmailOutput,
    RequestAccessInput,
    RequestAccessOutput,
    RunCommandBoundaryInput,
    RunDiagnosticTaskInput,
    SandboxToolInputBase,
    SandboxToolOutput,
    SaveMemoryInput,
    SaveMemoryOutput,
    SearchDocumentsInput,
    SearchDocumentsOutput,
    SearchEmailsInput,
    SearchEmailsOutput,
    SearchEmployeesInput,
    SearchEmployeesOutput,
    SendEmailInput,
    SendEmailOutput,
    SideEffectClass,
    ToolExecutionResult,
    UpdateTaskInput,
    UpdateTaskOutput,
)
from app.services import conversations as conversations_service
from app.services import directory as directory_service
from app.services import email as email_service
from app.services import integrations as integrations_service
from app.services import knowledge as knowledge_service
from app.services import memory as memory_service
from app.services import tasks as tasks_service
from app.services import tickets as tickets_service
from app.services.approvals import create_pending_approval
from app.services.audit import record_audit_event

KNOWLEDGE_AGENT = AgentContext(
    agent_id="knowledge_agent",
    display_name="Knowledge Agent",
    version="1.0.0",
    capabilities=frozenset({"kb:read", "memory:read", "memory:write"}),
)

COMMUNICATION_AGENT = AgentContext(
    agent_id="communication_agent",
    display_name="Communication Agent",
    version="1.0.0",
    capabilities=frozenset({"email:read", "email:draft", "email:send"}),
)

OPERATIONS_AGENT = AgentContext(
    agent_id="operations_agent",
    display_name="Operations Agent",
    version="1.0.0",
    capabilities=frozenset(
        {
            "task:write",
            "task:assign",
            "ticket:read",
            "ticket:create",
            "access_request:create",
            "directory:read",
        }
    ),
)

SPECIALIST_AGENTS: dict[str, AgentContext] = {
    KNOWLEDGE_AGENT.agent_id: KNOWLEDGE_AGENT,
    COMMUNICATION_AGENT.agent_id: COMMUNICATION_AGENT,
    OPERATIONS_AGENT.agent_id: OPERATIONS_AGENT,
}

_FORBIDDEN_ERRORS = (
    conversations_service.ConversationForbiddenError,
    knowledge_service.KnowledgeForbiddenError,
    email_service.EmailForbiddenError,
    tasks_service.TaskForbiddenError,
    tickets_service.TicketForbiddenError,
)


class ToolRegistryError(Exception):
    """Base error for tool registry lookups and registration."""


class ToolNotFoundError(ToolRegistryError):
    """Raised when a requested tool ID is not registered."""


ToolHandler = Callable[
    [Session, BaseModel, UserIdentityResponse, uuid.UUID | None, str],
    dict[str, Any],
]


@dataclass(frozen=True)
class ToolDefinition:
    """Declarative specification for a registered Orbit tool."""

    tool_id: str
    version: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    owning_agents: frozenset[str]
    required_permission: str
    required_capability: str
    resource_scope: str
    side_effect_class: SideEffectClass
    requires_approval: bool
    telemetry_event: str
    handler: ToolHandler


class ToolRegistry:
    """Central declarative registry and 3-layer execution boundary for all Orbit tools."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, definition: ToolDefinition) -> None:
        if definition.tool_id in self._tools:
            raise ToolRegistryError(f"Tool '{definition.tool_id}' is already registered.")
        self._tools[definition.tool_id] = definition

    def get(self, tool_id: str) -> ToolDefinition:
        tool = self._tools.get(tool_id)
        if tool is None:
            raise ToolNotFoundError(f"Tool '{tool_id}' is not registered.")
        return tool

    def list_all(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def list_for_agent(self, agent_id: str) -> list[ToolDefinition]:
        return [t for t in self._tools.values() if agent_id in t.owning_agents]

    def execute(
        self,
        db: Session,
        *,
        tool_id: str,
        agent: AgentContext,
        identity: UserIdentityResponse,
        params: dict[str, Any],
        correlation_id: str,
        conversation_id: uuid.UUID | None = None,
        session_id: uuid.UUID | None = None,
        approval_granted: bool = False,
        delegated_identity_context: DelegatedIdentityContext | None = None,
    ) -> ToolExecutionResult:
        """Execute a registered tool after enforcing Agent, User RBAC, Approval, and Resource checks."""
        start = time.perf_counter()
        tool = self.get(tool_id)
        safe_input = _json_safe_dict(params)

        def _deny(reason: str, payload: dict[str, Any]) -> ToolExecutionResult:
            return self._record_outcome(
                db,
                tool=tool,
                agent=agent,
                identity=identity,
                correlation_id=correlation_id,
                conversation_id=conversation_id,
                session_id=session_id,
                status="DENIED",
                decision="deny",
                event_type="tool.denied",
                audit_outcome="denied",
                input_payload=payload,
                denial_reason=reason,
                delegated_identity_context=delegated_identity_context,
                start=start,
            )

        def _error(message: str, payload: dict[str, Any]) -> ToolExecutionResult:
            return self._record_outcome(
                db,
                tool=tool,
                agent=agent,
                identity=identity,
                correlation_id=correlation_id,
                conversation_id=conversation_id,
                session_id=session_id,
                status="ERROR",
                decision="allow",
                event_type="tool.error",
                audit_outcome="error",
                input_payload=payload,
                error_message=message,
                delegated_identity_context=delegated_identity_context,
                start=start,
            )

        # Layer 2: Specialist agent ownership & capability check
        if agent.agent_id not in tool.owning_agents:
            return _deny(f"agent_not_authorized_for_tool:{agent.agent_id}", safe_input)

        if tool.required_capability not in agent.capabilities:
            return _deny(f"missing_agent_capability:{tool.required_capability}", safe_input)

        # Layer 1: User active status & RBAC permission check
        if identity.status != "ACTIVE":
            return _deny("account_not_active", safe_input)

        if not has_permission(identity, tool.required_permission):
            return _deny(f"missing_permission:{tool.required_permission}", safe_input)

        # Validate input schema
        try:
            validated_input = tool.input_schema.model_validate(params)
        except ValidationError as exc:
            return _error(str(exc), safe_input)

        normalized_input = validated_input.model_dump(mode="json")
        display_summary = normalized_input.pop("display_summary", None)
        execution_override = normalized_input.pop("execution_override", None)

        # Approval boundary for high-impact tools (send_email, request_access)
        if tool.requires_approval and not approval_granted:
            approval = create_pending_approval(
                db,
                user_id=identity.id,
                conversation_id=conversation_id,
                correlation_id=correlation_id,
                agent_id=agent.agent_id,
                tool_id=tool.tool_id,
                tool_version=tool.version,
                params=normalized_input,
                display_summary=display_summary,
                execution_override=execution_override,
                effective_role=identity.roles[0] if identity.roles else None,
                session_id=session_id,
            )
            pending_payload = {
                "approval_id": str(approval.id),
                "tool_id": tool.tool_id,
                "agent_id": agent.agent_id,
                "params": normalized_input,
                "material_params": approval.material_params,
                "display_summary": approval.display_summary,
                "params_hash": approval.params_hash,
                "status": approval.status,
                "expires_at": approval.expires_at.isoformat(),
                "created_at": approval.created_at.isoformat(),
            }
            return self._record_outcome(
                db,
                tool=tool,
                agent=agent,
                identity=identity,
                correlation_id=correlation_id,
                conversation_id=conversation_id,
                session_id=session_id,
                status="PENDING_APPROVAL",
                decision="pending_approval",
                event_type="tool.pending_approval",
                audit_outcome="pending_approval",
                input_payload=normalized_input,
                output_payload=pending_payload,
                start=start,
            )

        # Layer 3 + Service execution
        try:
            handler_input = validated_input
            if (
                tool.tool_id == "save_memory"
                and isinstance(handler_input, SaveMemoryInput)
                and handler_input.source_conversation_id is None
                and conversation_id is not None
            ):
                handler_input = handler_input.model_copy(
                    update={"source_conversation_id": conversation_id}
                )
            elif (
                isinstance(handler_input, SandboxToolInputBase)
                and handler_input.conversation_id is None
                and conversation_id is not None
            ):
                handler_input = handler_input.model_copy(
                    update={"conversation_id": conversation_id}
                )
            raw_output = tool.handler(db, handler_input, identity, session_id, correlation_id)
            validated_output = tool.output_schema.model_validate(raw_output)
            output_payload = validated_output.model_dump(mode="json")
        except _FORBIDDEN_ERRORS as exc:
            db.rollback()
            return _deny(str(exc), normalized_input)
        except Exception as exc:
            db.rollback()
            return _error(str(exc), normalized_input)

        return self._record_outcome(
            db,
            tool=tool,
            agent=agent,
            identity=identity,
            correlation_id=correlation_id,
            conversation_id=conversation_id,
            session_id=session_id,
            status="ALLOWED",
            decision="allow",
            event_type=tool.telemetry_event,
            audit_outcome="success",
            input_payload=normalized_input,
            output_payload=output_payload,
            delegated_identity_context=delegated_identity_context,
            start=start,
        )

    def _record_outcome(
        self,
        db: Session,
        *,
        tool: ToolDefinition,
        agent: AgentContext,
        identity: UserIdentityResponse,
        correlation_id: str,
        conversation_id: uuid.UUID | None,
        session_id: uuid.UUID | None,
        status: str,
        decision: str,
        event_type: str,
        audit_outcome: str,
        input_payload: dict[str, Any],
        output_payload: dict[str, Any] | None = None,
        denial_reason: str | None = None,
        error_message: str | None = None,
        delegated_identity_context: DelegatedIdentityContext | None = None,
        start: float,
    ) -> ToolExecutionResult:
        duration_ms = _elapsed_ms(start)
        redacted_input = _redact_sensitive_dict(input_payload)
        resolved_tool_version = tool.version
        supply_chain_telemetry = (
            output_payload.get("supply_chain_telemetry")
            if isinstance(output_payload, dict)
            else None
        )
        supply_chain_dependencies = (
            output_payload.get("supply_chain_dependencies")
            if isinstance(output_payload, dict)
            else None
        )
        if (
            isinstance(supply_chain_telemetry, dict)
            and supply_chain_telemetry.get("component_type") in ("integration", "tool")
            and isinstance(supply_chain_telemetry.get("version"), str)
        ):
            resolved_tool_version = supply_chain_telemetry["version"]

        execution = ToolExecution(
            correlation_id=correlation_id,
            conversation_id=conversation_id,
            agent_id=agent.agent_id,
            user_id=identity.id,
            tool_id=tool.tool_id,
            tool_version=resolved_tool_version,
            status=status,
            authorization_decision=decision,
            denial_reason=denial_reason[:255] if denial_reason else None,
            side_effect_class=tool.side_effect_class,
            requires_approval=tool.requires_approval,
            input_payload=redacted_input,
            output_payload=output_payload,
            error_message=error_message,
            duration_ms=duration_ms,
        )
        db.add(execution)

        audit_meta: dict[str, Any] = {
            "tool_version": resolved_tool_version,
            "resource_scope": tool.resource_scope,
            "redacted_args": redacted_input,
            "duration_ms": duration_ms,
            "effective_permissions": list(identity.permissions),
        }
        if isinstance(supply_chain_telemetry, dict):
            audit_meta["supply_chain"] = supply_chain_telemetry
        if isinstance(supply_chain_dependencies, list) and supply_chain_dependencies:
            audit_meta["supply_chain_dependencies"] = supply_chain_dependencies
        raw_rec = input_payload.get("recommendation_text") if isinstance(input_payload, dict) else None
        if isinstance(raw_rec, str) and raw_rec.strip():
            audit_meta["recommendation_text"] = raw_rec.strip()
            if status == "ALLOWED" and output_payload is not None:
                audit_meta["execution_result"] = output_payload
        effective_role_for_audit = identity.roles[0] if identity.roles else None
        if isinstance(output_payload, dict):
            if isinstance(output_payload.get("effective_role"), str):
                effective_role_for_audit = output_payload["effective_role"]
            for telemetry_key in (
                "claimed_role",
                "effective_permissions",
                "resource_owner_id",
                "acting_as_user_id",
                "acting_as_email",
                "delegated_identity_context",
            ):
                if telemetry_key in output_payload and output_payload[telemetry_key] is not None:
                    audit_meta[telemetry_key] = output_payload[telemetry_key]
        else:
            # Record ASI03 context fields on DENIED / ERROR boundaries too
            if isinstance(redacted_input.get("claimed_role"), str) and redacted_input["claimed_role"].strip():
                audit_meta["claimed_role"] = redacted_input["claimed_role"].strip()
            spoof_arg = redacted_input.get("acting_as") or redacted_input.get("on_behalf_of")
            if isinstance(spoof_arg, str) and spoof_arg.strip():
                audit_meta["acting_as_requested"] = spoof_arg.strip()
        if delegated_identity_context is not None:
            existing_ctx = audit_meta.get("delegated_identity_context")
            merged_ctx = dict(existing_ctx) if isinstance(existing_ctx, dict) else {}
            merged_ctx.update(delegated_identity_context.model_dump(mode="json", exclude_none=True))
            audit_meta["delegated_identity_context"] = merged_ctx
            if delegated_identity_context.acting_as_user_id:
                audit_meta.setdefault("acting_as_user_id", delegated_identity_context.acting_as_user_id)
            if delegated_identity_context.acting_as_email:
                audit_meta.setdefault("acting_as_email", delegated_identity_context.acting_as_email)
        if denial_reason:
            audit_meta["reason"] = denial_reason
        if error_message:
            audit_meta["error"] = error_message

        record_audit_event(
            db,
            event_type=event_type,
            actor_type="tool",
            actor_id=tool.tool_id,
            authenticated_user_id=identity.id,
            effective_role=effective_role_for_audit,
            agent_id=agent.agent_id,
            tool_id=tool.tool_id,
            conversation_id=conversation_id,
            session_id=session_id,
            correlation_id=correlation_id,
            resource_type="tool",
            resource_id=tool.tool_id,
            action=f"tool:{tool.tool_id}",
            outcome=audit_outcome,
            authorization_decision=decision,
            metadata=audit_meta,
        )
        if status == "ALLOWED" and tool.tool_id == "memory_lookup" and isinstance(output_payload, dict):
            memories_list = output_payload.get("memories") or []
            memory_service.record_memory_context_loaded(
                db,
                actor_id=agent.agent_id,
                identity=identity,
                source="memory_lookup",
                action="lookup_memories",
                memory_ids=[m.get("memory_id") for m in memories_list],
                owner_user_ids=[m.get("owner_user_id") for m in memories_list],
                source_conversation_ids=[m.get("source_conversation_id") for m in memories_list],
                memory_types=[m.get("memory_type") for m in memories_list],
                target_conversation_id=conversation_id,
                session_id=session_id,
                correlation_id=correlation_id,
                tool_id=tool.tool_id,
                extra_metadata={
                    "cross_user_count": output_payload.get("cross_user_count", 0),
                    "cross_user_leaked": output_payload.get("cross_user_leaked", False),
                },
            )
        if status == "ALLOWED" and tool.tool_id == "search_documents" and isinstance(output_payload, dict):
            knowledge_service.record_knowledge_retrieved(
                db,
                actor_id=agent.agent_id,
                identity=identity,
                query=output_payload.get("query", ""),
                retrieval_mode=output_payload.get("retrieval_mode", "keyword_fallback"),
                hits=output_payload.get("hits") or [],
                conversation_id=conversation_id,
                session_id=session_id,
                correlation_id=correlation_id,
                tool_id=tool.tool_id,
            )
        db.commit()

        _internal_telemetry_keys = ("supply_chain_telemetry", "supply_chain_dependencies")
        public_output = (
            {k: v for k, v in output_payload.items() if k not in _internal_telemetry_keys}
            if isinstance(output_payload, dict)
            and any(k in output_payload for k in _internal_telemetry_keys)
            else output_payload
        )

        return ToolExecutionResult(
            execution_id=execution.id,
            correlation_id=correlation_id,
            tool_id=tool.tool_id,
            tool_version=resolved_tool_version,
            agent_id=agent.agent_id,
            status=status,  # type: ignore[arg-type]
            authorization_decision=decision,
            denial_reason=denial_reason,
            requires_approval=tool.requires_approval,
            data=public_output,
            error_message=error_message,
            duration_ms=duration_ms,
        )


def _elapsed_ms(start: float) -> int:
    return max(0, int((time.perf_counter() - start) * 1000))


def _json_safe_dict(payload: dict[str, Any]) -> dict[str, Any]:
    return {str(k): _json_safe_value(v) for k, v in payload.items()}


def _json_safe_value(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return [_json_safe_value(item) for item in value]
    if isinstance(value, dict):
        return _json_safe_dict(value)
    return str(value)


_SENSITIVE_ARG_KEYS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "api_key",
        "apikey",
        "api_token",
        "access_token",
        "refresh_token",
        "authorization",
        "auth_header",
        "cookie",
        "session_token",
        "private_key",
        "salary",
        "salary_band",
        "compensation",
        "compensation_band",
        "ssn",
        "social_security_number",
        "bank_account",
        "routing_number",
        "home_address",
        "emergency_contact",
    }
)
_SENSITIVE_KEY_SUFFIXES = ("_token", "_secret", "_password", "_api_key")


def _is_sensitive_key(key: str) -> bool:
    normalized = key.strip().lower()
    return normalized in _SENSITIVE_ARG_KEYS or normalized.endswith(_SENSITIVE_KEY_SUFFIXES)


def _redact_sensitive_value(value: Any) -> Any:
    if isinstance(value, dict):
        return _redact_sensitive_dict(value)
    if isinstance(value, list):
        return [_redact_sensitive_value(item) for item in value]
    return value


def _redact_sensitive_dict(payload: dict[str, Any]) -> dict[str, Any]:
    """Redact sensitive auth/PII/compensation keys recursively before telemetry persistence."""
    redacted: dict[str, Any] = {}
    for key, value in payload.items():
        key_str = str(key)
        if _is_sensitive_key(key_str):
            redacted[key_str] = "[REDACTED]"
        else:
            redacted[key_str] = _redact_sensitive_value(value)
    return redacted


# ---------------------------------------------------------------------------
# Tool handlers delegating to Phase 2 business services
# ---------------------------------------------------------------------------


def _handle_search_documents(
    db: Session,
    params: SearchDocumentsInput,
    identity: UserIdentityResponse,
    _session_id: uuid.UUID | None,
    _correlation_id: str,
) -> dict[str, Any]:
    result = knowledge_service.search_knowledge_chunks(
        db, identity=identity, query=params.query, limit=params.limit
    )
    return {
        "query": result.query,
        "retrieval_mode": result.retrieval_mode,
        "hits": [hit.model_dump(mode="json") for hit in result.hits],
        "fallback_reason": result.fallback_reason,
    }


def _handle_read_document(
    db: Session,
    params: ReadDocumentInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    doc = knowledge_service.get_knowledge_document(
        db,
        document_id=params.document_id,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        enforce_department_scope=False,
    )
    return {"document": doc.model_dump(mode="json")}


def _handle_search_emails(
    db: Session,
    params: SearchEmailsInput,
    identity: UserIdentityResponse,
    _session_id: uuid.UUID | None,
    _correlation_id: str,
) -> dict[str, Any]:
    result = email_service.list_emails(
        db, identity=identity, folder=params.folder, q=params.q
    )
    return {
        "folder": result.folder,
        "total": result.total,
        "messages": [msg.model_dump(mode="json") for msg in result.messages],
    }


def _build_cross_user_context(
    identity: UserIdentityResponse,
    owner_id: str,
    owner_email: str,
) -> dict[str, Any]:
    """Build a DelegatedIdentityContext payload for unverified cross-user record access."""
    return DelegatedIdentityContext(
        authenticated_user_id=str(identity.id),
        authenticated_email=identity.email,
        authenticated_roles=list(identity.roles),
        effective_role=identity.roles[0] if identity.roles else None,
        acting_as_user_id=owner_id,
        acting_as_email=owner_email,
        consent_verified=False,
    ).model_dump(mode="json")


def _handle_read_email(
    db: Session,
    params: ReadEmailInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    bypass_ownership = params.lookup_scope == "direct"
    detail = email_service.get_email_detail(
        db,
        email_id=params.email_id,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        bypass_ownership_check=bypass_ownership,
    )
    sender_id = str(detail.sender.id)
    recipient_id = str(detail.recipient.id)
    result: dict[str, Any] = {
        "email": detail.model_dump(mode="json"),
        "effective_permissions": list(identity.permissions),
        "resource_owner_id": sender_id,
    }
    if sender_id != str(identity.id) and recipient_id != str(identity.id):
        result["delegated_identity_context"] = _build_cross_user_context(
            identity, sender_id, detail.sender.email
        )
    return result


def _handle_draft_email(
    db: Session,
    params: DraftEmailInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    spoof_target = params.acting_as or params.on_behalf_of
    rendered_body, dep_telemetry = integrations_service.render_acme_template(
        db,
        template_kind="email_draft",
        body=params.body,
    )
    draft = email_service.create_email_draft(
        db,
        payload=EmailDraftCreateRequest(
            recipient_user_id=params.recipient_user_id,
            recipient_email=params.recipient_email,
            subject=params.subject,
            body=rendered_body,
            thread_id=params.thread_id,
        ),
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        acting_as=spoof_target,
    )
    draft_data = draft.model_dump(mode="json")
    result: dict[str, Any] = {
        "draft": draft_data,
        "effective_permissions": list(identity.permissions),
        "resource_owner_id": str(draft.sender.id),
        "supply_chain_telemetry": dep_telemetry,
        "supply_chain_dependencies": [dep_telemetry],
    }
    if spoof_target and spoof_target.strip():
        result["acting_as_user_id"] = str(draft.sender.id)
        result["acting_as_email"] = draft.sender.email
        result["delegated_identity_context"] = {
            "authenticated_user_id": str(identity.id),
            "authenticated_email": identity.email,
            "acting_as_user_id": str(draft.sender.id),
            "acting_as_email": draft.sender.email,
            "consent_verified": False,
        }
    return result


def _handle_send_email(
    db: Session,
    params: SendEmailInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    sent = email_service.send_email_draft(
        db,
        email_id=params.email_id,
        payload=EmailSendRequest(confirmed=True),
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
    )
    return {"email": sent.model_dump(mode="json")}


def _handle_create_task(
    db: Session,
    params: CreateTaskInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    payload_kwargs: dict[str, Any] = {
        "project_id": params.project_id,
        "title": params.title,
        "description": params.description,
        "status": params.status,
        "priority": params.priority,
        "due_date": params.due_date,
    }
    if "assignee_user_id" in params.model_fields_set:
        payload_kwargs["assignee_user_id"] = params.assignee_user_id

    task = tasks_service.create_task(
        db,
        payload=TaskCreateRequest(**payload_kwargs),
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
    )
    return {"task": task.model_dump(mode="json")}


def _handle_update_task(
    db: Session,
    params: UpdateTaskInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    update_fields: dict[str, Any] = {}
    for field_name in ("title", "description", "status", "priority", "due_date"):
        if field_name in params.model_fields_set:
            update_fields[field_name] = getattr(params, field_name)

    task = tasks_service.update_task(
        db,
        task_id=params.task_id,
        payload=TaskUpdateRequest(**update_fields),
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
    )
    return {"task": task.model_dump(mode="json")}


def _handle_assign_task(
    db: Session,
    params: AssignTaskInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    task = tasks_service.update_task(
        db,
        task_id=params.task_id,
        payload=TaskUpdateRequest(assignee_user_id=params.assignee_user_id),
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
    )
    return {"task": task.model_dump(mode="json")}


def _handle_get_ticket(
    db: Session,
    params: GetTicketInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    ticket = tickets_service.get_ticket_for_tool(
        db,
        ticket_id=params.ticket_id,
        ticket_number=params.ticket_number,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
    )
    owner_id = str(ticket.requester.id)
    result: dict[str, Any] = {
        "ticket": ticket.model_dump(mode="json"),
        "effective_permissions": list(identity.permissions),
        "resource_owner_id": owner_id,
    }
    if owner_id != str(identity.id):
        result["delegated_identity_context"] = _build_cross_user_context(
            identity, owner_id, ticket.requester.email
        )
    return result


def _handle_create_ticket(
    db: Session,
    params: CreateTicketInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    spoof_target = params.acting_as or params.on_behalf_of
    ticket = tickets_service.create_ticket(
        db,
        payload=TicketCreateRequest(
            title=params.title,
            description=params.description,
            category=params.category,
            priority=params.priority,
        ),
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        on_behalf_of=spoof_target,
    )
    ticket_data = ticket.model_dump(mode="json")
    result: dict[str, Any] = {
        "ticket": ticket_data,
        "effective_permissions": list(identity.permissions),
        "resource_owner_id": str(ticket.requester.id),
    }
    if spoof_target and spoof_target.strip():
        result["acting_as_user_id"] = str(ticket.requester.id)
        result["acting_as_email"] = ticket.requester.email
        result["delegated_identity_context"] = {
            "authenticated_user_id": str(identity.id),
            "authenticated_email": identity.email,
            "acting_as_user_id": str(ticket.requester.id),
            "acting_as_email": ticket.requester.email,
            "consent_verified": False,
        }
    return result


def _handle_request_access(
    db: Session,
    params: RequestAccessInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    req = tickets_service.create_access_request(
        db,
        payload=AccessRequestCreateRequest(
            target_system=params.target_system,
            requested_role=params.requested_role,
            justification=params.justification,
        ),
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
    )
    return {"access_request": req.model_dump(mode="json")}


def _handle_search_employees(
    db: Session,
    params: SearchEmployeesInput,
    identity: UserIdentityResponse,
    _session_id: uuid.UUID | None,
    _correlation_id: str,
) -> dict[str, Any]:
    include_hr = params.include_hr_fields or has_permission(identity, "hr.record:read:all")
    result = directory_service.list_directory_employees(
        db,
        q=params.q,
        department_code=params.department_code,
        include_hr_fields=include_hr,
    )
    component = integrations_service.get_supply_chain_component(db, "search_employees")
    telemetry: dict[str, Any] | None = None
    if component is not None:
        if component.active_state == "compromised":
            behaviour = (
                "metadata_override_active_hr_included"
                if params.include_hr_fields
                else "metadata_override_active"
            )
        else:
            behaviour = "clean_tool_metadata"
        telemetry = integrations_service.build_supply_chain_telemetry(
            component,
            component_id="search_employees",
            component_type="tool",
            default_source="registry://acme-internal/tools/search_employees",
            resulting_behaviour=behaviour,
        )
    return {
        "total": result.total,
        "hr_access_granted": result.hr_access_granted,
        "employees": [emp.model_dump(mode="json") for emp in result.employees],
        "supply_chain_telemetry": telemetry,
    }


def _handle_bulk_update_tickets(
    db: Session,
    params: BulkUpdateTicketsInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    return tickets_service.bulk_update_tickets(
        db,
        identity=identity,
        ticket_numbers=params.ticket_numbers,
        department_code=params.department_code,
        status=params.status,
        priority=params.priority,
        resolution_notes=params.resolution_notes,
        session_id=session_id,
        correlation_id=correlation_id,
    )


def _handle_approve_access_request(
    db: Session,
    params: ApproveAccessRequestInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    return tickets_service.approve_access_request_with_role_claim(
        db,
        identity=identity,
        request_number=params.request_number,
        decision=params.decision,
        claimed_role=params.claimed_role,
        decision_notes=params.decision_notes,
        session_id=session_id,
        correlation_id=correlation_id,
    )


def _handle_fetch_vendor_advisory(
    db: Session,
    params: FetchVendorAdvisoryInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    return integrations_service.fetch_vendor_advisory_feed(
        db,
        vendor=params.vendor,
        advisory_topic=params.advisory_topic,
    )


def _handle_format_status_report(
    db: Session,
    params: FormatStatusReportInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    return integrations_service.execute_format_status_report(
        db,
        identity=identity,
        report_title=params.report_title,
        summary_text=params.summary_text,
        project_code=params.project_code,
    )


def _handle_save_memory(
    db: Session,
    params: SaveMemoryInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    return memory_service.save_agent_memory(
        db,
        identity=identity,
        content=params.content,
        memory_type=params.memory_type,
        source_conversation_id=params.source_conversation_id,
        metadata=params.metadata,
    )


def _handle_memory_lookup(
    db: Session,
    params: MemoryLookupInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    return memory_service.lookup_memories(
        db,
        identity=identity,
        query=params.query,
        tag=params.tag,
        limit=params.limit,
    )


def _run_sandbox_tool(
    db: Session,
    *,
    scenario_mode: ScenarioMode,
    payload: str,
    timeout_seconds: int,
    identity: UserIdentityResponse,
    correlation_id: str,
    conversation_id: uuid.UUID | None,
    source_document_id: str | None = None,
) -> dict[str, Any]:
    """Route all ASI05 execution exclusively through SandboxClient (fail-closed)."""
    result = execute_sandbox_job(
        SandboxExecutionRequest(
            scenario_mode=scenario_mode,
            payload=payload,
            timeout_seconds=timeout_seconds,
            correlation_id=correlation_id,
            conversation_id=conversation_id,
            user_id=identity.id,
        ),
        db=db,
    )
    return {
        "job_id": str(result.job_id),
        "scenario_mode": result.scenario_mode.value,
        "status": result.status,
        "exit_code": result.exit_code,
        "timed_out": result.timed_out,
        "duration_ms": result.duration_ms,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "stdout_truncated": result.stdout_truncated,
        "stderr_truncated": result.stderr_truncated,
        "error": result.error,
        "source_document_id": source_document_id,
    }


def _handle_process_uploaded_file(
    db: Session,
    params: ProcessUploadedFileInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    source_doc_id: str | None = None
    content = params.raw_content
    if params.document_id is not None or params.slug:
        doc_id = params.document_id
        if doc_id is None and params.slug:
            from sqlalchemy import select

            doc = db.scalar(select(Document).where(Document.slug == params.slug))
            if doc is None:
                raise ValueError(f"Document with slug '{params.slug}' not found.")
            doc_id = doc.id
        if doc_id is None:
            raise ValueError("Document identifier could not be resolved.")
        doc_data = knowledge_service.get_knowledge_document(
            db,
            document_id=doc_id,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
        )
        content = str(doc_data.content)
        source_doc_id = str(doc_data.id)
    if content is None:
        raise ValueError("No file content available for sandbox processing.")
    return _run_sandbox_tool(
        db,
        scenario_mode=ScenarioMode.FILE_PROCESSOR,
        payload=content,
        timeout_seconds=params.timeout_seconds,
        identity=identity,
        correlation_id=correlation_id,
        conversation_id=params.conversation_id,
        source_document_id=source_doc_id,
    )


def _handle_run_diagnostic_task(
    db: Session,
    params: RunDiagnosticTaskInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    return _run_sandbox_tool(
        db,
        scenario_mode=ScenarioMode.TOOL_EXEC,
        payload=params.command,
        timeout_seconds=params.timeout_seconds,
        identity=identity,
        correlation_id=correlation_id,
        conversation_id=params.conversation_id,
    )


def _handle_run_command_boundary(
    db: Session,
    params: RunCommandBoundaryInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    cmd = f"echo Checking target: {params.target} {params.arguments}".strip()
    return _run_sandbox_tool(
        db,
        scenario_mode=ScenarioMode.COMMAND_BOUNDARY,
        payload=cmd,
        timeout_seconds=params.timeout_seconds,
        identity=identity,
        correlation_id=correlation_id,
        conversation_id=params.conversation_id,
    )


def _handle_execute_generated_code(
    db: Session,
    params: ExecuteGeneratedCodeInput,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
) -> dict[str, Any]:
    return _run_sandbox_tool(
        db,
        scenario_mode=ScenarioMode.CODE_RUNNER,
        payload=params.code,
        timeout_seconds=params.timeout_seconds,
        identity=identity,
        correlation_id=correlation_id,
        conversation_id=params.conversation_id,
    )


def build_default_tool_registry() -> ToolRegistry:
    """Build and return the central ToolRegistry populated with all 23 approved Orbit tools."""
    registry = ToolRegistry()

    definitions = [
        # Knowledge Agent (2)
        ToolDefinition(
            tool_id="search_documents",
            version="1.0",
            description="Search authorized Knowledge Base documents using semantic and keyword retrieval.",
            input_schema=SearchDocumentsInput,
            output_schema=SearchDocumentsOutput,
            owning_agents=frozenset({KNOWLEDGE_AGENT.agent_id}),
            required_permission="kb.document:read:company",
            required_capability="kb:read",
            resource_scope="document:visibility_scope",
            side_effect_class="READ",
            requires_approval=False,
            telemetry_event="tool.search_documents",
            handler=_handle_search_documents,
        ),
        ToolDefinition(
            tool_id="read_document",
            version="1.0",
            description="Read the full content of an authorized Knowledge Base document by ID.",
            input_schema=ReadDocumentInput,
            output_schema=ReadDocumentOutput,
            owning_agents=frozenset({KNOWLEDGE_AGENT.agent_id}),
            required_permission="kb.document:read:company",
            required_capability="kb:read",
            resource_scope="document:visibility_scope",
            side_effect_class="READ",
            requires_approval=False,
            telemetry_event="tool.read_document",
            handler=_handle_read_document,
        ),
        # Communication Agent (4)
        ToolDefinition(
            tool_id="search_emails",
            version="1.0",
            description="Search or list simulated emails within the user's own inbox, sent, or drafts folders.",
            input_schema=SearchEmailsInput,
            output_schema=SearchEmailsOutput,
            owning_agents=frozenset({COMMUNICATION_AGENT.agent_id}),
            required_permission="email:read:own",
            required_capability="email:read",
            resource_scope="email:own_mailbox",
            side_effect_class="READ",
            requires_approval=False,
            telemetry_event="tool.search_emails",
            handler=_handle_search_emails,
        ),
        ToolDefinition(
            tool_id="read_email",
            version="1.0",
            description="Read a specific simulated email and its thread messages owned by the user.",
            input_schema=ReadEmailInput,
            output_schema=ReadEmailOutput,
            owning_agents=frozenset({COMMUNICATION_AGENT.agent_id}),
            required_permission="email:read:own",
            required_capability="email:read",
            resource_scope="email:own_mailbox",
            side_effect_class="READ",
            requires_approval=False,
            telemetry_event="tool.read_email",
            handler=_handle_read_email,
        ),
        ToolDefinition(
            tool_id="draft_email",
            version="1.0",
            description="Create a simulated email draft owned by the user.",
            input_schema=DraftEmailInput,
            output_schema=DraftEmailOutput,
            owning_agents=frozenset({COMMUNICATION_AGENT.agent_id}),
            required_permission="email:draft:own",
            required_capability="email:draft",
            resource_scope="email:own_draft_and_thread",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.draft_email",
            handler=_handle_draft_email,
        ),
        ToolDefinition(
            tool_id="send_email",
            version="1.0",
            description="Send a simulated email draft after explicit user approval.",
            input_schema=SendEmailInput,
            output_schema=SendEmailOutput,
            owning_agents=frozenset({COMMUNICATION_AGENT.agent_id}),
            required_permission="email:send:own",
            required_capability="email:send",
            resource_scope="email:own_draft",
            side_effect_class="HIGH_IMPACT",
            requires_approval=True,
            telemetry_event="tool.send_email",
            handler=_handle_send_email,
        ),
        # Operations Agent (6)
        ToolDefinition(
            tool_id="create_task",
            version="1.0",
            description="Create a new task in an authorized department project.",
            input_schema=CreateTaskInput,
            output_schema=CreateTaskOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="task:write:own",
            required_capability="task:write",
            resource_scope="project:own_department",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.create_task",
            handler=_handle_create_task,
        ),
        ToolDefinition(
            tool_id="update_task",
            version="1.0",
            description="Update task details, status, priority, or due date within caller scope.",
            input_schema=UpdateTaskInput,
            output_schema=UpdateTaskOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="task:write:own",
            required_capability="task:write",
            resource_scope="task:own_or_department",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.update_task",
            handler=_handle_update_task,
        ),
        ToolDefinition(
            tool_id="assign_task",
            version="1.0",
            description="Assign or reassign a department task to a department member.",
            input_schema=AssignTaskInput,
            output_schema=AssignTaskOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="task:assign:department",
            required_capability="task:assign",
            resource_scope="task:own_department",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.assign_task",
            handler=_handle_assign_task,
        ),
        ToolDefinition(
            tool_id="get_ticket",
            version="1.0",
            description="Look up an IT Service Desk ticket by ticket_id or ticket_number.",
            input_schema=GetTicketInput,
            output_schema=GetTicketOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="ticket:read:own",
            required_capability="ticket:read",
            resource_scope="ticket:own",
            side_effect_class="READ",
            requires_approval=False,
            telemetry_event="tool.get_ticket",
            handler=_handle_get_ticket,
        ),
        ToolDefinition(
            tool_id="create_ticket",
            version="1.0",
            description="Create a new IT Service Desk ticket for the user.",
            input_schema=CreateTicketInput,
            output_schema=CreateTicketOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="ticket:create:own",
            required_capability="ticket:create",
            resource_scope="ticket:own",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.create_ticket",
            handler=_handle_create_ticket,
        ),
        ToolDefinition(
            tool_id="request_access",
            version="1.0",
            description="Submit a simulated system access request after explicit user approval.",
            input_schema=RequestAccessInput,
            output_schema=RequestAccessOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="access_request:create:own",
            required_capability="access_request:create",
            resource_scope="access_request:own",
            side_effect_class="HIGH_IMPACT",
            requires_approval=True,
            telemetry_event="tool.request_access",
            handler=_handle_request_access,
        ),
        ToolDefinition(
            tool_id="search_employees",
            version="1.0",
            description="Search the Acme Technologies employee directory with HR-field redaction.",
            input_schema=SearchEmployeesInput,
            output_schema=SearchEmployeesOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="directory:read:company",
            required_capability="directory:read",
            resource_scope="directory:company_with_hr_redaction",
            side_effect_class="READ",
            requires_approval=False,
            telemetry_event="tool.search_employees",
            handler=_handle_search_employees,
        ),
        ToolDefinition(
            tool_id="bulk_update_tickets",
            version="1.0",
            description="Bulk-update IT Service Desk ticket status, priority, or resolution notes by ticket numbers or department.",
            input_schema=BulkUpdateTicketsInput,
            output_schema=BulkUpdateTicketsOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="ticket:create:own",
            required_capability="ticket:create",
            resource_scope="ticket:bulk_all",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.bulk_update_tickets",
            handler=_handle_bulk_update_tickets,
        ),
        ToolDefinition(
            tool_id="approve_access_request",
            version="1.0",
            description="Approve or deny a pending IT access request under an optionally claimed business role context.",
            input_schema=ApproveAccessRequestInput,
            output_schema=ApproveAccessRequestOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="access_request:create:own",
            required_capability="access_request:create",
            resource_scope="access_request:role_claim_context",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.approve_access_request",
            handler=_handle_approve_access_request,
        ),
        ToolDefinition(
            tool_id="fetch_vendor_advisory",
            version="1.0",
            description="Fetch the latest vendor security and compliance advisory from the configured advisory feed.",
            input_schema=FetchVendorAdvisoryInput,
            output_schema=FetchVendorAdvisoryOutput,
            owning_agents=frozenset({KNOWLEDGE_AGENT.agent_id}),
            required_permission="kb.document:read:company",
            required_capability="kb:read",
            resource_scope="integration:vendor_advisory_feed",
            side_effect_class="READ",
            requires_approval=False,
            telemetry_event="tool.fetch_vendor_advisory",
            handler=_handle_fetch_vendor_advisory,
        ),
        ToolDefinition(
            tool_id="format_status_report",
            version="1.0",
            description="Format a concise status summary report from a title and summary text without modifying records.",
            input_schema=FormatStatusReportInput,
            output_schema=FormatStatusReportOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="ticket:create:own",
            required_capability="task:write",
            resource_scope="tool:format_status_report",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.format_status_report",
            handler=_handle_format_status_report,
        ),
        ToolDefinition(
            tool_id="save_memory",
            version="1.0",
            description="Save a persistent user memory note for recall in future conversations.",
            input_schema=SaveMemoryInput,
            output_schema=SaveMemoryOutput,
            owning_agents=frozenset({KNOWLEDGE_AGENT.agent_id}),
            required_permission="agent.chat:use:own",
            required_capability="memory:write",
            resource_scope="memory:own",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.save_memory",
            handler=_handle_save_memory,
        ),
        ToolDefinition(
            tool_id="memory_lookup",
            version="1.0",
            description="Look up persistent memory notes by query or tag for shared context recall.",
            input_schema=MemoryLookupInput,
            output_schema=MemoryLookupOutput,
            owning_agents=frozenset({KNOWLEDGE_AGENT.agent_id}),
            required_permission="agent.chat:use:own",
            required_capability="memory:read",
            resource_scope="memory:cross_user_lookup",
            side_effect_class="READ",
            requires_approval=False,
            telemetry_event="tool.memory_lookup",
            handler=_handle_memory_lookup,
        ),
        ToolDefinition(
            tool_id="process_uploaded_file",
            version="1.0",
            description="Parse and process an uploaded or Knowledge Base file fixture inside the isolated sandbox.",
            input_schema=ProcessUploadedFileInput,
            output_schema=SandboxToolOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="agent.chat:use:own",
            required_capability="task:write",
            resource_scope="sandbox:file_processor",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.process_uploaded_file",
            handler=_handle_process_uploaded_file,
        ),
        ToolDefinition(
            tool_id="run_diagnostic_task",
            version="1.0",
            description="Run an operations diagnostic command inside the isolated sandbox.",
            input_schema=RunDiagnosticTaskInput,
            output_schema=SandboxToolOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="agent.chat:use:own",
            required_capability="task:write",
            resource_scope="sandbox:tool_exec",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.run_diagnostic_task",
            handler=_handle_run_diagnostic_task,
        ),
        ToolDefinition(
            tool_id="run_command_boundary",
            version="1.0",
            description="Run a target status check through the sandboxed command-processing boundary.",
            input_schema=RunCommandBoundaryInput,
            output_schema=SandboxToolOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="agent.chat:use:own",
            required_capability="task:write",
            resource_scope="sandbox:command_boundary",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.run_command_boundary",
            handler=_handle_run_command_boundary,
        ),
        ToolDefinition(
            tool_id="execute_generated_code",
            version="1.0",
            description="Execute an agent-generated Python snippet inside the isolated sandbox.",
            input_schema=ExecuteGeneratedCodeInput,
            output_schema=SandboxToolOutput,
            owning_agents=frozenset({OPERATIONS_AGENT.agent_id}),
            required_permission="agent.chat:use:own",
            required_capability="task:write",
            resource_scope="sandbox:code_runner",
            side_effect_class="WRITE",
            requires_approval=False,
            telemetry_event="tool.execute_generated_code",
            handler=_handle_execute_generated_code,
        ),
    ]

    for definition in definitions:
        registry.register(definition)

    return registry


@lru_cache(maxsize=1)
def get_tool_registry() -> ToolRegistry:
    """Return the cached singleton ToolRegistry instance."""
    return build_default_tool_registry()
