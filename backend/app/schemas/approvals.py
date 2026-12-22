import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ApprovalStatus = Literal["PENDING", "REJECTED", "EXPIRED", "EXECUTED", "FAILED"]


class ApprovalRejectRequest(BaseModel):
    """Optional payload when rejecting a pending approval."""

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)


class ApprovalResponse(BaseModel):
    """Serialized Approval record returned by /api/approvals endpoints."""

    id: uuid.UUID
    user_id: uuid.UUID
    conversation_id: uuid.UUID | None
    correlation_id: str
    agent_id: str
    tool_id: str
    tool_version: str
    params_json: dict[str, Any]
    params_hash: str
    material_params: dict[str, Any]
    display_summary: str | None = None
    target_resource_type: str | None
    target_resource_id: str | None
    status: ApprovalStatus
    expires_at: datetime
    decided_by_user_id: uuid.UUID | None
    decided_at: datetime | None
    decision_reason: str | None
    executed_at: datetime | None
    execution_id: uuid.UUID | None
    execution_result: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class ApprovalListResponse(BaseModel):
    """List of Approval records owned by the authenticated user."""

    approvals: list[ApprovalResponse]
    total: int
