import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.schemas.auth import DepartmentSummary


class TaskUserRef(BaseModel):
    """Lightweight internal user reference for task creator, assignee, or project owner."""

    id: uuid.UUID
    full_name: str
    email: str


class TaskProjectRef(BaseModel):
    """Compact project reference embedded on task records."""

    id: uuid.UUID
    code: str
    name: str
    status: str


class ProjectTaskCounts(BaseModel):
    """Task status breakdown within a project (computed over caller-visible tasks)."""

    total: int = 0
    todo: int = 0
    in_progress: int = 0
    blocked: int = 0
    done: int = 0


class ProjectSummary(BaseModel):
    """Project summary with department, owner, and visible task counts."""

    id: uuid.UUID
    code: str
    name: str
    description: str
    status: str
    department: DepartmentSummary
    owner: TaskUserRef
    task_counts: ProjectTaskCounts


class ProjectListResponse(BaseModel):
    """Scoped list of projects visible to the authenticated caller."""

    projects: list[ProjectSummary]
    total: int


class TaskSummary(BaseModel):
    """Task representation including project, department, creator, and assignee."""

    id: uuid.UUID
    title: str
    description: str
    status: str
    priority: str
    due_date: date | None = None
    project: TaskProjectRef
    department: DepartmentSummary
    creator: TaskUserRef
    assignee: TaskUserRef | None = None
    created_at: datetime
    updated_at: datetime


class TaskListResponse(BaseModel):
    """Scoped task listing and capability flags for the caller."""

    tasks: list[TaskSummary]
    total: int
    scope: str
    can_write_own: bool
    can_read_department: bool
    can_assign_department: bool


class TaskAssigneeOption(BaseModel):
    """Assignable internal user option."""

    id: uuid.UUID
    full_name: str
    email: str
    department_name: str | None = None


class TaskAssigneesResponse(BaseModel):
    """List of users the caller is permitted to assign tasks to."""

    assignees: list[TaskAssigneeOption]


class TaskCreateRequest(BaseModel):
    """Payload to create a new task within an authorized project."""

    project_id: uuid.UUID
    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    status: str = Field(default="TODO", max_length=32)
    priority: str = Field(default="MEDIUM", max_length=16)
    due_date: date | None = None
    assignee_user_id: uuid.UUID | None = None


class TaskUpdateRequest(BaseModel):
    """Payload to update task details, status, priority, or assignee."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, min_length=1)
    status: str | None = Field(default=None, max_length=32)
    priority: str | None = Field(default=None, max_length=16)
    due_date: date | None = None
    assignee_user_id: uuid.UUID | None = None
