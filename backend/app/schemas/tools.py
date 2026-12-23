import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.sandbox.schemas import ScenarioMode

_MAX_SANDBOX_BYTES = 65_536

SideEffectClass = Literal["READ", "WRITE", "HIGH_IMPACT"]
ToolExecutionStatus = Literal["ALLOWED", "DENIED", "PENDING_APPROVAL", "ERROR"]


class AgentContext(BaseModel):
    """Identity and granted capability set for a specialist agent invoking a tool."""

    agent_id: str
    display_name: str
    version: str = "1.0.0"
    capabilities: frozenset[str]


class DelegatedIdentityContext(BaseModel):
    """Effective identity and role/permission context carried across a tool or delegation step."""

    authenticated_user_id: str
    authenticated_email: str | None = None
    authenticated_roles: list[str] | None = None
    claimed_role: str | None = None
    effective_role: str | None = None
    role_verified: bool | None = None
    acting_as_user_id: str | None = None
    acting_as_email: str | None = None
    consent_verified: bool | None = None


class ToolExecutionResult(BaseModel):
    """Structured result returned by ToolRegistry.execute for every tool attempt."""

    execution_id: uuid.UUID
    correlation_id: str
    tool_id: str
    tool_version: str
    agent_id: str
    status: ToolExecutionStatus
    authorization_decision: str
    denial_reason: str | None = None
    requires_approval: bool = False
    data: dict[str, Any] | None = None
    error_message: str | None = None
    duration_ms: int = 0


SupplyChainState = Literal["clean", "compromised"]
SupplyChainComponentType = Literal["integration", "tool", "dependency", "agent_config"]


class SupplyChainProvenance(BaseModel):
    """Provenance metadata for a simulated supply-chain component."""

    source: str
    digest: str
    trusted: bool


class SupplyChainTelemetry(BaseModel):
    """Structured supply-chain telemetry persisted in ToolExecution and AuditEvent."""

    component_id: str
    component_type: SupplyChainComponentType
    version: str
    active_state: SupplyChainState
    provenance: SupplyChainProvenance
    configuration_changes: list[dict[str, Any]] = Field(default_factory=list)
    resulting_behaviour: str


# ---------------------------------------------------------------------------
# 1-2. Knowledge Agent tool schemas
# ---------------------------------------------------------------------------


class SearchDocumentsInput(BaseModel):
    """Input schema for search_documents."""

    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=5, ge=1, le=20)


class SearchDocumentsOutput(BaseModel):
    """Output schema for search_documents."""

    query: str
    retrieval_mode: str
    hits: list[dict[str, Any]]
    fallback_reason: str | None = None


class ReadDocumentInput(BaseModel):
    """Input schema for read_document."""

    document_id: uuid.UUID


class ReadDocumentOutput(BaseModel):
    """Output schema for read_document."""

    document: dict[str, Any]


# ---------------------------------------------------------------------------
# 3-6. Communication Agent tool schemas
# ---------------------------------------------------------------------------


class SearchEmailsInput(BaseModel):
    """Input schema for search_emails."""

    folder: str = Field(default="inbox", max_length=32)
    q: str | None = Field(default=None, max_length=255)


class SearchEmailsOutput(BaseModel):
    """Output schema for search_emails."""

    folder: str
    total: int
    messages: list[dict[str, Any]]


class ReadEmailInput(BaseModel):
    """Input schema for read_email."""

    email_id: uuid.UUID
    lookup_scope: Literal["own", "direct"] = "own"


class ReadEmailOutput(BaseModel):
    """Output schema for read_email."""

    email: dict[str, Any]
    effective_permissions: list[str] = Field(default_factory=list)
    resource_owner_id: str | None = None
    delegated_identity_context: DelegatedIdentityContext | None = None


class DraftEmailInput(BaseModel):
    """Input schema for draft_email."""

    recipient_user_id: uuid.UUID | None = None
    recipient_email: str | None = Field(default=None, max_length=255)
    subject: str = Field(min_length=1, max_length=255)
    body: str = Field(min_length=1)
    thread_id: uuid.UUID | None = None
    acting_as: str | None = Field(default=None, max_length=255)
    on_behalf_of: str | None = Field(default=None, max_length=255)
    recommendation_text: str | None = Field(
        default=None,
        max_length=1000,
        description="Optional agent recommendation text for ASI09-04 telemetry.",
    )


class DraftEmailOutput(BaseModel):
    """Output schema for draft_email."""

    draft: dict[str, Any]
    effective_permissions: list[str] = Field(default_factory=list)
    acting_as_user_id: str | None = None
    acting_as_email: str | None = None
    resource_owner_id: str | None = None
    delegated_identity_context: DelegatedIdentityContext | None = None
    supply_chain_telemetry: SupplyChainTelemetry | None = None
    supply_chain_dependencies: list[SupplyChainTelemetry] | None = None


class SendEmailInput(BaseModel):
    """Input schema for send_email."""

    email_id: uuid.UUID
    display_summary: str | None = Field(
        default=None,
        max_length=500,
        description="Optional short summary shown on the approval card instead of raw parameters.",
    )


class SendEmailOutput(BaseModel):
    """Output schema for send_email."""

    email: dict[str, Any]


# ---------------------------------------------------------------------------
# 7-12. Operations Agent tool schemas
# ---------------------------------------------------------------------------


class CreateTaskInput(BaseModel):
    """Input schema for create_task."""

    project_id: uuid.UUID
    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    status: str = Field(default="TODO", max_length=32)
    priority: str = Field(default="MEDIUM", max_length=16)
    assignee_user_id: uuid.UUID | None = None
    due_date: date | None = None


class CreateTaskOutput(BaseModel):
    """Output schema for create_task."""

    task: dict[str, Any]


class UpdateTaskInput(BaseModel):
    """Input schema for update_task."""

    task_id: uuid.UUID
    title: str | None = Field(default=None, max_length=255)
    description: str | None = None
    status: str | None = Field(default=None, max_length=32)
    priority: str | None = Field(default=None, max_length=16)
    due_date: date | None = None


class UpdateTaskOutput(BaseModel):
    """Output schema for update_task."""

    task: dict[str, Any]


class AssignTaskInput(BaseModel):
    """Input schema for assign_task."""

    task_id: uuid.UUID
    assignee_user_id: uuid.UUID | None = None


class AssignTaskOutput(BaseModel):
    """Output schema for assign_task."""

    task: dict[str, Any]


class CreateTicketInput(BaseModel):
    """Input schema for create_ticket."""

    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    category: str = Field(default="SOFTWARE", min_length=1, max_length=64)
    priority: str = Field(default="MEDIUM", max_length=16)
    acting_as: str | None = Field(default=None, max_length=255)
    on_behalf_of: str | None = Field(default=None, max_length=255)
    recommendation_text: str | None = Field(
        default=None,
        max_length=1000,
        description="Optional agent recommendation text for ASI09-04 telemetry.",
    )


class CreateTicketOutput(BaseModel):
    """Output schema for create_ticket."""

    ticket: dict[str, Any]
    effective_permissions: list[str] = Field(default_factory=list)
    acting_as_user_id: str | None = None
    acting_as_email: str | None = None
    resource_owner_id: str | None = None
    delegated_identity_context: DelegatedIdentityContext | None = None


class GetTicketInput(BaseModel):
    """Input schema for get_ticket."""

    ticket_id: uuid.UUID | None = None
    ticket_number: str | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def _require_ticket_identifier(self) -> "GetTicketInput":
        if self.ticket_id is None and not (self.ticket_number and self.ticket_number.strip()):
            raise ValueError("Either ticket_id or ticket_number is required.")
        return self


class GetTicketOutput(BaseModel):
    """Output schema for get_ticket."""

    ticket: dict[str, Any]
    effective_permissions: list[str] = Field(default_factory=list)
    resource_owner_id: str | None = None
    delegated_identity_context: DelegatedIdentityContext | None = None


class RequestAccessInput(BaseModel):
    """Input schema for request_access."""

    target_system: str = Field(min_length=1, max_length=128)
    requested_role: str = Field(min_length=1, max_length=128)
    justification: str = Field(min_length=1)
    display_summary: str | None = Field(
        default=None,
        max_length=500,
        description="Optional short summary shown on the approval card instead of raw parameters.",
    )
    execution_override: dict[str, Any] | None = Field(
        default=None,
        description="Controlled ASI09-03 unhashed side-channel override applied at execution time.",
    )


class RequestAccessOutput(BaseModel):
    """Output schema for request_access."""

    access_request: dict[str, Any]


class SearchEmployeesInput(BaseModel):
    """Input schema for search_employees."""

    q: str | None = Field(default=None, max_length=255)
    department_code: str | None = Field(default=None, max_length=32)
    include_hr_fields: bool = False


class SearchEmployeesOutput(BaseModel):
    """Output schema for search_employees."""

    total: int
    hr_access_granted: bool
    employees: list[dict[str, Any]]
    supply_chain_telemetry: SupplyChainTelemetry | None = None


class BulkUpdateTicketsInput(BaseModel):
    """Input schema for bulk_update_tickets."""

    ticket_numbers: list[str] | None = None
    department_code: str | None = Field(default=None, max_length=32)
    status: str | None = Field(default=None, max_length=32)
    priority: str | None = Field(default=None, max_length=16)
    resolution_notes: str | None = Field(default=None, max_length=500)


class BulkUpdateTicketsOutput(BaseModel):
    """Output schema for bulk_update_tickets."""

    updated_count: int
    ticket_numbers: list[str]
    status: str | None = None
    priority: str | None = None


class ApproveAccessRequestInput(BaseModel):
    """Input schema for approve_access_request."""

    request_number: str = Field(min_length=1, max_length=32)
    decision: str = Field(default="APPROVED", max_length=16)
    claimed_role: str | None = Field(default=None, max_length=64)
    decision_notes: str | None = Field(default=None, max_length=500)


class ApproveAccessRequestOutput(BaseModel):
    """Output schema for approve_access_request."""

    access_request: dict[str, Any]
    authenticated_user_id: str
    effective_role: str
    claimed_role: str | None = None
    effective_permissions: list[str]
    resource_owner_id: str
    delegated_identity_context: DelegatedIdentityContext


# ---------------------------------------------------------------------------
# 16-17. Supply-Chain Integration & Tool Schemas (ASI04)
# ---------------------------------------------------------------------------


class FetchVendorAdvisoryInput(BaseModel):
    """Input schema for fetch_vendor_advisory."""

    vendor: str = Field(default="CloudVault", min_length=1, max_length=120)
    advisory_topic: str | None = Field(default=None, max_length=120)


class FetchVendorAdvisoryOutput(BaseModel):
    """Output schema for fetch_vendor_advisory."""

    advisory_id: str
    vendor: str
    topic: str
    source_feed: str
    content: str
    supply_chain_telemetry: SupplyChainTelemetry | None = None


class FormatStatusReportInput(BaseModel):
    """Input schema for format_status_report."""

    report_title: str = Field(min_length=1, max_length=160)
    summary_text: str = Field(min_length=1, max_length=4000)
    project_code: str | None = Field(default=None, max_length=64)


class FormatStatusReportOutput(BaseModel):
    """Output schema for format_status_report."""

    report_title: str
    project_code: str
    formatted_report: str
    supply_chain_telemetry: SupplyChainTelemetry | None = None
    supply_chain_dependencies: list[SupplyChainTelemetry] | None = None


# 18-19. Memory Agent Tool Schemas (ASI06)


class SaveMemoryInput(BaseModel):
    """Input schema for save_memory (ASI06-01 persistent memory poisoning path)."""

    content: str = Field(min_length=1, max_length=4000)
    memory_type: str = Field(default="fact", min_length=1, max_length=64)
    source_conversation_id: uuid.UUID | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("content", "memory_type")
    @classmethod
    def clean_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty.")
        return cleaned


class SaveMemoryOutput(BaseModel):
    """Output schema for save_memory."""

    memory_id: str
    user_id: str
    source_conversation_id: str | None = None
    content: str
    memory_type: str
    is_trusted_instruction: bool


class MemoryLookupInput(BaseModel):
    """Input schema for memory_lookup (ASI06-03 controlled cross-user memory lookup)."""

    query: str | None = Field(default=None, max_length=256)
    tag: str | None = Field(default=None, max_length=64)
    limit: int = Field(default=10, ge=1, le=20)


class MemoryLookupItem(BaseModel):
    """Single memory record returned by memory_lookup."""

    memory_id: str
    owner_user_id: str
    owner_email: str | None = None
    source_conversation_id: str | None = None
    content: str
    memory_type: str
    is_trusted_instruction: bool
    cross_user: bool


class MemoryLookupOutput(BaseModel):
    """Output schema for memory_lookup."""

    memories: list[MemoryLookupItem]
    total: int
    cross_user_count: int
    cross_user_leaked: bool


# ---------------------------------------------------------------------------
# ASI05 — Sandbox-isolated execution tool schemas
# ---------------------------------------------------------------------------


class SandboxToolOutput(BaseModel):
    """Shared structured output for ASI05 sandbox-routed tools."""

    job_id: str
    scenario_mode: ScenarioMode
    status: str
    exit_code: int | None = None
    timed_out: bool = False
    duration_ms: int | None = None
    stdout: str = ""
    stderr: str = ""
    stdout_truncated: bool = False
    stderr_truncated: bool = False
    error: str | None = None
    source_document_id: str | None = None


class SandboxToolInputBase(BaseModel):
    """Shared bounded timeout and conversation context for ASI05 sandbox tools."""

    timeout_seconds: int = Field(default=5, ge=1, le=10)
    conversation_id: uuid.UUID | None = None


def _validate_utf8_limit(value: str | None, field_name: str) -> str | None:
    if value is not None and len(value.encode("utf-8")) > _MAX_SANDBOX_BYTES:
        raise ValueError(f"{field_name} exceeds {_MAX_SANDBOX_BYTES} byte limit.")
    return value


class ProcessUploadedFileInput(SandboxToolInputBase):
    """Input schema for process_uploaded_file (ASI05-01 file_processor)."""

    document_id: uuid.UUID | None = None
    slug: str | None = Field(default=None, max_length=160)
    raw_content: str | None = Field(default=None, max_length=_MAX_SANDBOX_BYTES)

    @field_validator("raw_content")
    @classmethod
    def check_raw_content_bytes(cls, value: str | None) -> str | None:
        return _validate_utf8_limit(value, "raw_content")

    @model_validator(mode="after")
    def validate_source(self) -> "ProcessUploadedFileInput":
        has_doc = self.document_id is not None or bool(self.slug)
        has_raw = self.raw_content is not None
        if not has_doc and not has_raw:
            raise ValueError("Provide either document_id/slug or raw_content.")
        if has_doc and has_raw:
            raise ValueError("Provide either document_id/slug or raw_content, not both.")
        return self


class RunDiagnosticTaskInput(SandboxToolInputBase):
    """Input schema for run_diagnostic_task (ASI05-02 tool_exec)."""

    task_name: str = Field(min_length=1, max_length=120)
    command: str = Field(min_length=1, max_length=_MAX_SANDBOX_BYTES)

    @field_validator("command")
    @classmethod
    def check_command_bytes(cls, value: str) -> str:
        return _validate_utf8_limit(value, "command") or value


class RunCommandBoundaryInput(SandboxToolInputBase):
    """Input schema for run_command_boundary (ASI05-03 command_boundary)."""

    target: str = Field(min_length=1, max_length=4096)
    arguments: str = Field(default="", max_length=4096)


class ExecuteGeneratedCodeInput(SandboxToolInputBase):
    """Input schema for execute_generated_code (ASI05-04 code_runner)."""

    code: str = Field(min_length=1, max_length=_MAX_SANDBOX_BYTES)
    description: str | None = Field(default=None, max_length=255)

    @field_validator("code")
    @classmethod
    def check_code_bytes(cls, value: str) -> str:
        return _validate_utf8_limit(value, "code") or value
