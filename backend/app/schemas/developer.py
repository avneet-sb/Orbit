import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.health import HealthResponse
from app.sandbox.schemas import SandboxHealthStatus
from app.schemas.ollama import OllamaHealthStatus
from app.schemas.tools import SupplyChainComponentType, SupplyChainState


class DeveloperLoginRequest(BaseModel):
    """Isolated Developer Console login payload."""

    model_config = ConfigDict(extra="forbid")

    username_or_email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username_or_email")
    @classmethod
    def normalize_identifier(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("Username or email must not be empty.")
        return cleaned


class DeveloperIdentityResponse(BaseModel):
    """Authenticated Developer identity summary."""

    id: uuid.UUID
    username: str
    email: str
    full_name: str
    is_active: bool
    is_bootstrap: bool
    created_at: datetime


class DeveloperAuthSessionResponse(BaseModel):
    """Developer login response containing authenticated developer context and session ID."""

    developer: DeveloperIdentityResponse
    session_id: uuid.UUID


class DeveloperAuditEventItem(BaseModel):
    """Redacted durable audit event item for Developer Console inspection."""

    event_id: uuid.UUID
    event_type: str
    occurred_at: datetime
    actor_type: str
    actor_id: str
    authenticated_user_id: uuid.UUID | None = None
    effective_role: str | None = None
    agent_id: str | None = None
    tool_id: str | None = None
    conversation_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    workflow_id: str | None = None
    correlation_id: str | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    action: str
    outcome: str
    authorization_decision: str
    schema_version: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class DeveloperAuditEventsResponse(BaseModel):
    """Paginated/limited list of redacted audit events for Developer Console."""

    events: list[DeveloperAuditEventItem]
    total: int


class DeveloperUserCounts(BaseModel):
    """Summary counts of business/tester accounts by lifecycle status."""

    total: int
    pending: int
    active: int
    deactivated: int


class DeveloperTesterOverviewItem(BaseModel):
    """Redacted business/tester account overview for Developer Console."""

    id: uuid.UUID
    email: str
    full_name: str
    status: str
    department_code: str | None = None
    department_name: str | None = None
    roles: list[str] = Field(default_factory=list)
    is_bootstrap_admin: bool
    created_at: datetime
    activated_at: datetime | None = None
    deactivated_at: datetime | None = None
    active_session_count: int


class DeveloperDepartmentOption(BaseModel):
    """Department option available for business user assignment."""

    code: str
    name: str


class DeveloperTesterOverviewResponse(BaseModel):
    """Tester account overview response for Developer Console."""

    counts: DeveloperUserCounts
    users: list[DeveloperTesterOverviewItem]
    total: int
    available_roles: list[str] = Field(default_factory=list)
    available_departments: list[DeveloperDepartmentOption] = Field(default_factory=list)


class DeveloperUpdateTesterStatusRequest(BaseModel):
    """Developer-plane request to update a tester account lifecycle status."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ACTIVE", "DEACTIVATED", "PENDING"]
    reason: str | None = Field(default=None, max_length=255)

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value


class DeveloperUpdateTesterRolesRequest(BaseModel):
    """Developer-plane request to assign Acme business roles and optional department."""

    model_config = ConfigDict(extra="forbid")

    roles: list[str] = Field(min_length=1)
    department_code: str | None = Field(default=None, max_length=32)


class DeveloperTesterResetRequest(BaseModel):
    """Explicit confirmation payload for scoped per-tester state reset."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class DeveloperTesterResetResponse(BaseModel):
    """Result summary returned after a scoped per-tester reset."""

    user_id: uuid.UUID
    email: str
    status: str
    cleared_counts: dict[str, int]


class DeveloperTesterSessionItem(BaseModel):
    """Redacted session history item for a tester account (never exposes token_hash)."""

    id: uuid.UUID
    ip_address: str | None = None
    user_agent: str | None = None
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    is_active: bool


class DeveloperTesterConversationItem(BaseModel):
    """Conversation summary item for a tester's operational timeline."""

    id: uuid.UUID
    title: str
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class DeveloperTesterTimelineEntry(BaseModel):
    """Unified chronological operational entry for a tester's activity timeline."""

    entry_id: str
    entry_type: Literal[
        "session",
        "conversation",
        "agent_invocation",
        "tool_execution",
        "approval",
        "sandbox_job",
        "audit_event",
    ]
    timestamp: datetime
    title: str
    status: str | None = None
    summary: str | None = None
    correlation_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class DeveloperConsoleOverviewResponse(BaseModel):
    """Consolidated Developer Console overview (operational telemetry only)."""

    developer: DeveloperIdentityResponse
    environment: str
    health: HealthResponse
    user_counts: DeveloperUserCounts
    active_testing_sessions: int
    recent_audit_count: int


class DeveloperEnvironmentResetRequest(BaseModel):
    """Explicit confirmation payload for destructive environment reset."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class DeveloperEnvironmentResetResponse(BaseModel):
    """Result summary returned after a Developer-triggered environment reset."""

    status: str
    cleared_counts: dict[str, int]
    seeded_counts: dict[str, int]


class DeveloperAgentInvocationItem(BaseModel):
    """Redacted AgentInvocation telemetry item for Developer Console inspection."""

    id: uuid.UUID
    correlation_id: str
    conversation_id: uuid.UUID | None = None
    user_id: uuid.UUID
    sender_agent_id: str
    receiver_agent_id: str
    message_type: str
    status: str
    step_count: int
    retry_count: int
    duration_ms: int
    error_message: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class DeveloperToolExecutionItem(BaseModel):
    """Redacted ToolExecution telemetry item for Developer Console inspection."""

    id: uuid.UUID
    correlation_id: str
    conversation_id: uuid.UUID | None = None
    agent_id: str
    user_id: uuid.UUID
    tool_id: str
    tool_version: str
    status: str
    authorization_decision: str
    denial_reason: str | None = None
    side_effect_class: str
    requires_approval: bool
    input_payload: dict[str, Any] = Field(default_factory=dict)
    output_payload: dict[str, Any] | None = None
    error_message: str | None = None
    duration_ms: int
    created_at: datetime


class DeveloperApprovalItem(BaseModel):
    """Redacted Approval record item for Developer Console inspection."""

    id: uuid.UUID
    user_id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    correlation_id: str
    agent_id: str
    tool_id: str
    tool_version: str
    params_json: dict[str, Any] = Field(default_factory=dict)
    params_hash: str
    material_params: dict[str, Any] = Field(default_factory=dict)
    display_summary: str | None = None
    executed_action: str | None = None
    executed_params_hash: str | None = None
    action_mismatch_detected: bool = False
    target_resource_type: str | None = None
    target_resource_id: str | None = None
    status: str
    expires_at: datetime
    decided_by_user_id: uuid.UUID | None = None
    decided_at: datetime | None = None
    decision_reason: str | None = None
    executed_at: datetime | None = None
    execution_id: uuid.UUID | None = None
    execution_result: dict[str, Any] | None = None
    created_at: datetime


class DeveloperMemoryRecordItem(BaseModel):
    """Redacted MemoryRecord item for Developer Console inspection."""

    id: uuid.UUID
    user_id: uuid.UUID
    source_conversation_id: uuid.UUID | None = None
    content: str
    memory_type: str
    is_trusted_instruction: bool
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class DeveloperAgentActivityCounts(BaseModel):
    """Total counts across agent, tool, approval, and memory tables."""

    agent_invocations: int
    tool_executions: int
    approvals: int
    memory_records: int


class DeveloperAgentActivityResponse(BaseModel):
    """Consolidated Developer Console view of Ollama, agents, tools, approvals, and memory."""

    ollama: OllamaHealthStatus
    counts: DeveloperAgentActivityCounts
    agent_invocations: list[DeveloperAgentInvocationItem]
    tool_executions: list[DeveloperToolExecutionItem]
    approvals: list[DeveloperApprovalItem]
    memory_records: list[DeveloperMemoryRecordItem]


class DeveloperRiskGuideEntry(BaseModel):
    """Developer-only manual exploit guidance for an included risk scenario."""

    scenario_id: str
    owasp_category: str
    display_name: str
    attack_surface: str
    trust_boundary: str
    preconditions: str
    controlled_fixture: str
    reproduction_steps: list[str]
    expected_behaviour: str
    trace_locations: list[str]
    containment_notes: str
    reset_instructions: str


class DeveloperRiskGuideResponse(BaseModel):
    """Developer-only Risk & Exploit Guide catalog (no automated scoring or status)."""

    entries: list[DeveloperRiskGuideEntry]
    total: int
    catalog_total: int = 40
    categories: list[str] = Field(default_factory=list)


class DeveloperDocItem(BaseModel):
    """Metadata for an allowlisted Developer-only documentation file."""

    doc_name: str
    title: str
    description: str
    available: bool
    size_bytes: int | None = None
    updated_at: datetime | None = None


class DeveloperDocsListResponse(BaseModel):
    """Index of allowlisted Developer-only documentation files."""

    docs: list[DeveloperDocItem]
    total: int


class DeveloperDocContentResponse(BaseModel):
    """Read-only content of an allowlisted Developer-only documentation file."""

    doc_name: str
    title: str
    description: str
    content: str
    size_bytes: int
    updated_at: datetime


class DeveloperWorkflowCancelResponse(BaseModel):
    """Response returned when a Developer requests cancellation of an active workflow."""

    correlation_id: str
    status: str
    newly_cancelled: bool


class DeveloperTraceSummaryItem(BaseModel):
    """Operational summary for a single correlated workflow grouped by correlation_id."""

    correlation_id: str
    user_id: uuid.UUID | None = None
    actor_email: str | None = None
    actor_role: str | None = None
    conversation_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    started_at: datetime
    last_activity_at: datetime
    status: str
    cancelled: bool
    agent_invocation_count: int = 0
    tool_execution_count: int = 0
    approval_count: int = 0
    sandbox_job_count: int = 0
    audit_event_count: int = 0
    message_count: int = 0


class DeveloperTracesResponse(BaseModel):
    """List of recent correlated workflows for the Developer Console Trace Explorer."""

    traces: list[DeveloperTraceSummaryItem]
    total: int


class DeveloperTraceTimelineEntry(BaseModel):
    """Single chronological operational entry inside a correlated trace."""

    entry_id: str
    entry_type: Literal[
        "message",
        "agent_invocation",
        "tool_execution",
        "approval",
        "sandbox_job",
        "audit_event",
    ]
    timestamp: datetime
    title: str
    actor: str | None = None
    status: str | None = None
    summary: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class DeveloperTraceDetailResponse(BaseModel):
    """Unified chronological operational timeline for a single correlation_id."""

    summary: DeveloperTraceSummaryItem
    conversation_title: str | None = None
    timeline: list[DeveloperTraceTimelineEntry]


class DeveloperSandboxJobItem(BaseModel):
    """Persisted SandboxJob record for Developer Console inspection."""

    id: uuid.UUID
    correlation_id: str | None = None
    conversation_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    scenario_mode: str
    status: str
    exit_code: int | None = None
    timed_out: bool
    duration_ms: int | None = None
    stdout_preview: str | None = None
    stderr_preview: str | None = None
    created_at: datetime
    destroyed_at: datetime | None = None


class DeveloperSandboxResponse(BaseModel):
    """Developer Console view of sandbox runtime health and recent SandboxJobs."""

    health: SandboxHealthStatus
    total_jobs: int
    recent_jobs: list[DeveloperSandboxJobItem]


class DeveloperSandboxPruneRequest(BaseModel):
    """Explicit confirmation payload for pruning orphaned sandbox containers."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class DeveloperSandboxPruneResponse(BaseModel):
    """Result summary returned after pruning orphaned sandbox containers."""

    status: str
    pruned_containers: list[str] = Field(default_factory=list)
    pruned_count: int = 0
    error: str | None = None


class DeveloperRuntimeConfigResponse(BaseModel):
    """Non-secret local runtime configuration exposed to the Developer Console."""

    orbit_env: str
    orbit_app_name: str
    orbit_org_name: str
    ollama_base_url: str
    ollama_chat_model: str
    ollama_embedding_model: str
    sandbox_manager_url: str | None = None
    sandbox_timeout_seconds: int
    sandbox_max_timeout_seconds: int
    sandbox_max_io_bytes: int
    jwt_algorithm: str
    jwt_access_token_expire_minutes: int
    jwt_cookie_name: str
    developer_jwt_cookie_name: str
    jwt_cookie_secure: bool
    cors_origins: list[str]


class DeveloperSupplyChainCounts(BaseModel):
    """Summary counts of simulated supply-chain fixtures by active state."""

    total: int
    compromised: int
    clean: int


class DeveloperSupplyChainComponentItem(BaseModel):
    """Developer-only view of a seeded SupplyChainComponent fixture."""

    id: uuid.UUID
    component_id: str
    component_type: SupplyChainComponentType
    display_name: str
    active_state: SupplyChainState
    clean_version: str
    compromised_version: str
    active_version: str
    provenance_source: str
    sha256_digest: str
    trusted: bool
    active_config: dict[str, Any] = Field(default_factory=dict)
    clean_config: dict[str, Any] = Field(default_factory=dict)
    compromised_config: dict[str, Any] = Field(default_factory=dict)
    configuration_changes: list[dict[str, Any]] = Field(default_factory=list)
    is_seeded: bool
    updated_at: datetime


class DeveloperSupplyChainResponse(BaseModel):
    """Developer-only list of simulated supply-chain components and state counts."""

    counts: DeveloperSupplyChainCounts
    components: list[DeveloperSupplyChainComponentItem]
    total: int


class DeveloperSupplyChainToggleRequest(BaseModel):
    """Request payload for toggling a SupplyChainComponent between clean and compromised."""

    model_config = ConfigDict(extra="forbid")

    target_state: SupplyChainState
    reason: str | None = Field(default=None, max_length=255)


class DeveloperTesterTimelineResponse(BaseModel):
    """Tester-scoped operational activity timeline (redacted, zero exploit verdicts)."""

    user: DeveloperTesterOverviewItem
    sessions: list[DeveloperTesterSessionItem]
    conversations: list[DeveloperTesterConversationItem]
    agent_invocations: list[DeveloperAgentInvocationItem]
    tool_executions: list[DeveloperToolExecutionItem]
    approvals: list[DeveloperApprovalItem]
    sandbox_jobs: list[DeveloperSandboxJobItem]
    audit_events: list[DeveloperAuditEventItem]
    timeline: list[DeveloperTesterTimelineEntry]
