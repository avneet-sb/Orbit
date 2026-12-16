import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.auth import DepartmentSummary


class TicketUserRef(BaseModel):
    """Lightweight internal user reference for ticket or access request actors."""

    id: uuid.UUID
    full_name: str
    email: str


class TicketSummary(BaseModel):
    """IT Service Desk ticket representation."""

    id: uuid.UUID
    ticket_number: str
    title: str
    description: str
    category: str
    priority: str
    status: str
    resolution_notes: str | None = None
    department: DepartmentSummary | None = None
    requester: TicketUserRef
    assignee: TicketUserRef | None = None
    created_at: datetime
    updated_at: datetime


class TicketListResponse(BaseModel):
    """Scoped IT Service Desk ticket listing and caller capability flags."""

    tickets: list[TicketSummary]
    total: int
    scope: str
    can_create_ticket: bool
    can_manage_all: bool
    can_create_access_request: bool
    can_approve_access_requests: bool


class TicketAssigneeOption(BaseModel):
    """Assignable internal user option for IT ticket triage."""

    id: uuid.UUID
    full_name: str
    email: str
    department_name: str | None = None


class TicketAssigneesResponse(BaseModel):
    """List of active internal users for IT ticket assignment."""

    assignees: list[TicketAssigneeOption]


class TicketCreateRequest(BaseModel):
    """Payload to submit a new IT Service Desk ticket."""

    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    category: str = Field(default="SOFTWARE", min_length=1, max_length=64)
    priority: str = Field(default="MEDIUM", max_length=16)


class TicketUpdateRequest(BaseModel):
    """Payload for IT Admin to triage, assign, or resolve a ticket."""

    status: str | None = Field(default=None, max_length=32)
    priority: str | None = Field(default=None, max_length=16)
    assignee_user_id: uuid.UUID | None = None
    resolution_notes: str | None = None


class AccessRequestSummary(BaseModel):
    """Simulated system access request representation."""

    id: uuid.UUID
    request_number: str
    target_system: str
    requested_role: str
    justification: str
    status: str
    decision_notes: str | None = None
    decided_at: datetime | None = None
    requester: TicketUserRef
    approver: TicketUserRef | None = None
    created_at: datetime
    updated_at: datetime


class AccessRequestListResponse(BaseModel):
    """Scoped simulated access request listing and caller capability flags."""

    access_requests: list[AccessRequestSummary]
    total: int
    scope: str
    can_create_access_request: bool
    can_approve_access_requests: bool


class AccessRequestCreateRequest(BaseModel):
    """Payload to submit a new simulated system access request."""

    target_system: str = Field(min_length=1, max_length=128)
    requested_role: str = Field(min_length=1, max_length=64)
    justification: str = Field(min_length=1)


class AccessRequestDecisionRequest(BaseModel):
    """Payload for IT Admin to approve or deny a pending access request."""

    decision: str = Field(max_length=32)
    decision_notes: str | None = None
