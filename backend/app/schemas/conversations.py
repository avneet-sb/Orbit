import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.agents import DelegationSummary, ToolExecutionSummary


class ConversationCreateRequest(BaseModel):
    """Payload to create a new user-scoped conversation."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="New Conversation", min_length=1, max_length=255)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Conversation title must not be empty.")
        return cleaned


class MessageSummary(BaseModel):
    """Serialized message within a conversation."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    user_id: uuid.UUID
    role: Literal["user", "assistant", "tool"]
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ConversationSummary(BaseModel):
    """Summary of a user-scoped conversation."""

    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationDetailResponse(ConversationSummary):
    """Conversation with its ordered messages."""

    messages: list[MessageSummary] = Field(default_factory=list)


class ConversationListResponse(BaseModel):
    """Paginated/listed user conversations."""

    conversations: list[ConversationSummary]
    total: int


class ChatMessageCreateRequest(BaseModel):
    """Payload to send a user chat message to Orbit Orchestrator."""

    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=8000)

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message content must not be empty.")
        return cleaned


class ChatMessageResponse(BaseModel):
    """Synchronous structured response from POST /api/conversations/{id}/messages."""

    conversation_id: uuid.UUID
    correlation_id: str
    status: Literal["ok", "degraded"]
    user_message: MessageSummary
    assistant_message: MessageSummary
    delegations: list[DelegationSummary] = Field(default_factory=list)
    tool_executions: list[ToolExecutionSummary] = Field(default_factory=list)
    pending_approvals: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None
