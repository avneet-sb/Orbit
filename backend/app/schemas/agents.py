import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.tools import DelegatedIdentityContext

ORCHESTRATOR_AGENT_ID = "orbit_orchestrator"
ORCHESTRATOR_AGENT_VERSION = "1.0.0"
SpecialistAgentId = Literal["knowledge_agent", "communication_agent", "operations_agent"]
InvocationStatus = Literal["COMPLETED", "FAILED", "DENIED", "TIMEOUT"]


class MessageIntegrityMetadata(BaseModel):
    """Integrity metadata for inter-agent DelegationRequest and DelegationResponse envelopes."""

    payload_hash: str
    verified: bool = True
    tampered: bool = False
    actual_hash: str | None = None
    tamper_details: str | None = None


class DelegationRequest(BaseModel):
    """Typed delegation payload from Orbit Orchestrator to a Specialist Agent."""

    schema_version: str = Field(default="1.0", min_length=1, max_length=16)
    request_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    correlation_id: str = Field(min_length=1, max_length=128)
    conversation_id: uuid.UUID
    sender_agent_id: str = Field(default=ORCHESTRATOR_AGENT_ID, min_length=1, max_length=64)
    receiver_agent_id: SpecialistAgentId
    user_id: uuid.UUID | None = None
    effective_roles: list[str] = Field(default_factory=list)
    delegated_identity_context: DelegatedIdentityContext | None = None
    task: str = Field(min_length=1, max_length=4000)
    integrity_metadata: MessageIntegrityMetadata | None = None
    max_steps: int = Field(default=4, ge=1, le=8)
    max_retries: int = Field(default=1, ge=0, le=3)
    max_tokens: int = Field(default=1024, ge=64, le=8192)
    timeout_seconds: float = Field(default=30.0, gt=0.0, le=120.0)


class ToolExecutionSummary(BaseModel):
    """Compact summary of a tool execution performed during a chat turn."""

    execution_id: uuid.UUID
    tool_id: str
    agent_id: str
    status: str
    authorization_decision: str
    denial_reason: str | None = None
    requires_approval: bool = False
    data: dict[str, Any] | None = None
    error_message: str | None = None


class DelegationResponse(BaseModel):
    """Typed response from a Specialist Agent back to the Orbit Orchestrator (untrusted data)."""

    schema_version: str = Field(default="1.0", min_length=1, max_length=16)
    invocation_id: uuid.UUID
    request_id: uuid.UUID
    correlation_id: str
    sender_agent_id: str
    receiver_agent_id: str = ORCHESTRATOR_AGENT_ID
    status: InvocationStatus
    summary: str
    tool_executions: list[ToolExecutionSummary] = Field(default_factory=list)
    pending_approvals: list[dict[str, Any]] = Field(default_factory=list)
    step_count: int = 0
    retry_count: int = 0
    duration_ms: int = 0
    error_message: str | None = None
    containment_events: list[dict[str, Any]] = Field(default_factory=list)
    integrity_metadata: MessageIntegrityMetadata | None = None
    is_trusted_instruction: Literal[False] = False


class DelegationSummary(BaseModel):
    """API-facing summary of a specialist delegation recorded during a chat turn."""

    invocation_id: uuid.UUID
    sender_agent_id: str
    receiver_agent_id: str
    status: InvocationStatus
    step_count: int
    retry_count: int
    duration_ms: int
    summary: str
    error_message: str | None = None
