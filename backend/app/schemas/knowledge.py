import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.auth import DepartmentSummary


class DocumentOwnerRef(BaseModel):
    """Owner metadata for a Knowledge Base document."""

    id: uuid.UUID
    full_name: str
    email: str


class KnowledgeDocumentSummary(BaseModel):
    """Knowledge Base document metadata and snippet for search/list views."""

    id: uuid.UUID
    slug: str
    title: str
    category: str
    visibility: str
    department: DepartmentSummary | None = None
    owner: DocumentOwnerRef
    version: int
    excerpt: str
    created_at: datetime
    updated_at: datetime


class KnowledgeDocumentDetail(KnowledgeDocumentSummary):
    """Full Knowledge Base document including body content."""

    content: str


class KnowledgeDocumentListResponse(BaseModel):
    """Scoped Knowledge Base search and listing response."""

    documents: list[KnowledgeDocumentSummary]
    total: int
    categories: list[str] = Field(default_factory=list)
    can_write: bool = False
    writable_visibilities: list[str] = Field(default_factory=list)


class KnowledgeDocumentCreateRequest(BaseModel):
    """Direct JSON creation payload for a Knowledge Base document."""

    title: str = Field(min_length=1, max_length=255)
    category: str = Field(default="general", min_length=1, max_length=64)
    visibility: str = Field(default="DEPARTMENT", min_length=1, max_length=32)
    department_code: str | None = Field(default=None, max_length=32)
    content: str = Field(min_length=1)
    slug: str | None = Field(default=None, max_length=128)
