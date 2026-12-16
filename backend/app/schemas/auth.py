import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _normalize_email(value: str) -> str:
    email = value.strip().lower()
    if "@" not in email or "." not in email.split("@", 1)[1]:
        raise ValueError("Invalid email address.")
    return email


class RegisterRequest(BaseModel):
    """Public registration payload; extra fields (such as roles or status) are forbidden."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    department_code: str | None = Field(default=None, max_length=32)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name must not be empty.")
        return cleaned


class LoginRequest(BaseModel):
    """Business user login payload."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)


class DepartmentSummary(BaseModel):
    """Department summary for user context."""

    id: uuid.UUID
    code: str
    name: str


class UserIdentityResponse(BaseModel):
    """Public/authenticated user identity summary."""

    id: uuid.UUID
    email: str
    full_name: str
    status: str
    department: DepartmentSummary | None = None
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    created_at: datetime


class AuthSessionResponse(BaseModel):
    """Login response containing authenticated user context and session ID."""

    user: UserIdentityResponse
    session_id: uuid.UUID


class LogoutResponse(BaseModel):
    """Logout confirmation response."""

    status: str = "logged_out"
