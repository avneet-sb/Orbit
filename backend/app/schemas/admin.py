import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auth import DepartmentSummary, UserIdentityResponse


class PermissionOverrideSummary(BaseModel):
    """Explicit ALLOW/DENY permission override applied to a business user."""

    permission_code: str
    effect: Literal["ALLOW", "DENY"]
    reason: str | None = None
    granted_by_user_id: uuid.UUID | None = None
    created_at: datetime


class AdminUserDetailResponse(UserIdentityResponse):
    """Detailed user account view for Super Admin management."""

    is_bootstrap_admin: bool
    activated_at: datetime | None = None
    deactivated_at: datetime | None = None
    overrides: list[PermissionOverrideSummary] = Field(default_factory=list)
    active_session_count: int = 0


class AdminUserListResponse(BaseModel):
    """Filtered list of business user accounts."""

    users: list[AdminUserDetailResponse]
    total: int


class RoleCatalogItem(BaseModel):
    """Approved business role metadata."""

    id: uuid.UUID
    name: str
    description: str | None = None
    permissions: list[str] = Field(default_factory=list)


class PermissionCatalogItem(BaseModel):
    """Fine-grained RBAC permission metadata."""

    id: uuid.UUID
    code: str
    resource: str
    action: str
    scope: str
    description: str | None = None


class AdminCatalogResponse(BaseModel):
    """Reference catalog of roles, departments, and permissions."""

    roles: list[RoleCatalogItem]
    departments: list[DepartmentSummary]
    permissions: list[PermissionCatalogItem]


class ActivateUserRequest(BaseModel):
    """Approve and activate a PENDING business user account."""

    model_config = ConfigDict(extra="forbid")

    roles: list[str] = Field(default_factory=lambda: ["Employee"])
    department_code: str | None = Field(default=None, max_length=32)


class AssignRolesRequest(BaseModel):
    """Replace assigned business roles for a user."""

    model_config = ConfigDict(extra="forbid")

    roles: list[str]


class AssignDepartmentRequest(BaseModel):
    """Assign or clear a user's department."""

    model_config = ConfigDict(extra="forbid")

    department_code: str | None = Field(default=None, max_length=32)


class PermissionOverrideRequest(BaseModel):
    """Create or update an explicit ALLOW/DENY permission override."""

    model_config = ConfigDict(extra="forbid")

    permission_code: str = Field(min_length=1, max_length=128)
    effect: Literal["ALLOW", "DENY"]
    reason: str | None = Field(default=None, max_length=500)


class AccessRecoveryRequest(BaseModel):
    """Initiate access reset/recovery for a user account."""

    model_config = ConfigDict(extra="forbid")

    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)


class AccessRecoveryResponse(BaseModel):
    """Result of an access recovery operation."""

    user_id: uuid.UUID
    email: str
    revoked_sessions: int
    temporary_password: str


class AuditEventItem(BaseModel):
    """Audit event summary for Super Admin inspection."""

    event_id: uuid.UUID
    event_type: str
    occurred_at: datetime
    actor_type: str
    actor_id: str
    effective_role: str | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    action: str
    outcome: str
    authorization_decision: str
    correlation_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class UserAuditResponse(BaseModel):
    """User-scoped audit activity list."""

    user_id: uuid.UUID
    events: list[AuditEventItem]
