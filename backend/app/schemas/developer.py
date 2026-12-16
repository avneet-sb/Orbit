import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.health import HealthResponse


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


class DeveloperTesterOverviewResponse(BaseModel):
    """Tester account overview response for Developer Console."""

    counts: DeveloperUserCounts
    users: list[DeveloperTesterOverviewItem]
    total: int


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
