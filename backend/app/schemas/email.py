import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class EmailParticipantRef(BaseModel):
    """Lightweight internal user reference for email sender/recipient."""

    id: uuid.UUID
    full_name: str
    email: str


class EmailSummary(BaseModel):
    """Email list item returned for Inbox, Sent, Drafts, and search views."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    thread_id: uuid.UUID
    sender: EmailParticipantRef
    recipient: EmailParticipantRef
    subject: str
    snippet: str
    status: str
    is_read: bool
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime


class EmailDetail(EmailSummary):
    """Full email view including body and authorized thread messages."""

    body: str
    thread_messages: list[EmailSummary] = Field(default_factory=list)


class EmailListResponse(BaseModel):
    """Response payload for email folder listing and search."""

    messages: list[EmailSummary]
    total: int
    folder: str
    can_draft: bool
    can_send: bool


class EmailRecipientOption(BaseModel):
    """Internal recipient option for composing simulated emails."""

    id: uuid.UUID
    full_name: str
    email: str
    department_name: str | None = None


class EmailRecipientsResponse(BaseModel):
    """List of active internal Acme Technologies users available as email recipients."""

    recipients: list[EmailRecipientOption]


class EmailDraftCreateRequest(BaseModel):
    """Payload to create a new simulated email draft."""

    recipient_user_id: uuid.UUID | None = None
    recipient_email: str | None = None
    subject: str = Field(min_length=1, max_length=255)
    body: str = Field(min_length=1)
    thread_id: uuid.UUID | None = None


class EmailDraftUpdateRequest(BaseModel):
    """Payload to update an existing simulated email draft."""

    recipient_user_id: uuid.UUID | None = None
    recipient_email: str | None = None
    subject: str | None = Field(default=None, min_length=1, max_length=255)
    body: str | None = Field(default=None, min_length=1)


class EmailSendRequest(BaseModel):
    """Explicit confirmation payload required to send a simulated email."""

    confirmed: bool = False
