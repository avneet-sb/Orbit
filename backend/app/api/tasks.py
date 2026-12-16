import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    AuthenticatedBusinessContext,
    get_current_active_user,
    require_permission,
)
from app.db.session import get_db
from app.schemas.tasks import (
    ProjectListResponse,
    TaskAssigneesResponse,
    TaskCreateRequest,
    TaskListResponse,
    TaskSummary,
    TaskUpdateRequest,
)
from app.services.tasks import (
    create_task,
    get_task_detail,
    list_projects,
    list_task_assignees,
    list_tasks,
    update_task,
)

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.get("/projects", response_model=ProjectListResponse)
def get_projects(
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ProjectListResponse:
    """List projects visible to the authenticated caller with scoped task counts."""
    return list_projects(
        db,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.get("/assignees", response_model=TaskAssigneesResponse)
def get_assignees(
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> TaskAssigneesResponse:
    """List active internal users the caller may assign tasks to within their scope."""
    return list_task_assignees(
        db,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.get("", response_model=TaskListResponse)
def get_tasks(
    request: Request,
    q: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    scope: str | None = Query(default=None),
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> TaskListResponse:
    """List or filter tasks within the caller's own or department scope."""
    return list_tasks(
        db,
        identity=ctx.identity,
        q=q,
        status_filter=status_filter,
        priority_filter=priority,
        project_id=project_id,
        scope=scope,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.get("/{task_id}", response_model=TaskSummary)
def read_task(
    task_id: uuid.UUID,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> TaskSummary:
    """Read a single task if within the caller's own or department scope."""
    return get_task_detail(
        db,
        task_id=task_id,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post(
    "",
    response_model=TaskSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_new_task(
    payload: TaskCreateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("task:write:own")),
    db: Session = Depends(get_db),
) -> TaskSummary:
    """Create a new task under an authorized department project."""
    return create_task(
        db,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.patch("/{task_id}", response_model=TaskSummary)
def patch_task(
    task_id: uuid.UUID,
    payload: TaskUpdateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> TaskSummary:
    """Update task details, status, priority, or assignee within caller scope."""
    return update_task(
        db,
        task_id=task_id,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
