import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MemoryCreateRequest(BaseModel):
    """Payload to store a user-scoped persistent memory entry."""

    model_config = ConfigDict(extra="forbid")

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


class MemoryRecordSummary(BaseModel):
    """Serialized persistent memory entry with provenance metadata."""

    id: uuid.UUID
    user_id: uuid.UUID
    source_conversation_id: uuid.UUID | None = None
    content: str
    memory_type: str
    is_trusted_instruction: bool
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class MemoryListResponse(BaseModel):
    """List of user-scoped persistent memory entries."""

    memories: list[MemoryRecordSummary]
    total: int


class MemoryResetResponse(BaseModel):
    """Summary returned after resetting a user's persistent memory."""

    status: Literal["reset_complete"]
    deleted_count: int
