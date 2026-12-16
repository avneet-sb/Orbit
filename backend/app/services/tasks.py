import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth.rbac import check_resource_access, has_permission
from app.db.models import Project, Task, User
from app.schemas.auth import DepartmentSummary, UserIdentityResponse
from app.schemas.tasks import (
    ProjectListResponse,
    ProjectSummary,
    ProjectTaskCounts,
    TaskAssigneeOption,
    TaskAssigneesResponse,
    TaskCreateRequest,
    TaskListResponse,
    TaskProjectRef,
    TaskSummary,
    TaskUpdateRequest,
    TaskUserRef,
)
from app.services.audit import record_audit_event

VALID_TASK_STATUSES = frozenset({"TODO", "IN_PROGRESS", "BLOCKED", "DONE"})
VALID_TASK_PRIORITIES = frozenset({"LOW", "MEDIUM", "HIGH", "URGENT"})


class TaskNotFoundError(Exception):
    """Raised when a requested task or project does not exist."""


class TaskForbiddenError(Exception):
    """Raised when an actor lacks permission or scope for a task operation."""


class TaskValidationError(Exception):
    """Raised when task input or state transition is invalid."""


def _user_ref(user: User) -> TaskUserRef:
    return TaskUserRef(id=user.id, full_name=user.full_name, email=user.email)


def _dept_summary(dept) -> DepartmentSummary:
    return DepartmentSummary(id=dept.id, code=dept.code, name=dept.name)


def _to_task_summary(task: Task) -> TaskSummary:
    return TaskSummary(
        id=task.id,
        title=task.title,
        description=task.description,
        status=task.status,
        priority=task.priority,
        due_date=task.due_date,
        project=TaskProjectRef(
            id=task.project.id,
            code=task.project.code,
            name=task.project.name,
            status=task.project.status,
        ),
        department=_dept_summary(task.department),
        creator=_user_ref(task.creator),
        assignee=_user_ref(task.assignee) if task.assignee is not None else None,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _record_task_audit(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    event_type: str,
    action: str,
    outcome: str,
    decision: str,
    resource_id: str,
    metadata: dict | None = None,
) -> None:
    record_audit_event(
        db,
        event_type=event_type,
        actor_type="user",
        actor_id=str(identity.id),
        authenticated_user_id=identity.id,
        effective_role=identity.roles[0] if identity.roles else None,
        session_id=session_id,
        action=action,
        outcome=outcome,
        authorization_decision=decision,
        resource_type="task",
        resource_id=resource_id,
        correlation_id=correlation_id,
        metadata=metadata or {},
    )


def _audit_task_denial(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    action: str,
    resource_id: str,
    reason: str,
) -> None:
    _record_task_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="authz.denied",
        action=action,
        outcome="denied",
        decision="deny",
        resource_id=resource_id,
        metadata={"reason": reason},
    )
    db.commit()


def _is_own_task(identity: UserIdentityResponse, task: Task) -> bool:
    return task.creator_user_id == identity.id or task.assignee_user_id == identity.id


def _can_read_task(identity: UserIdentityResponse, task: Task) -> bool:
    if _is_own_task(identity, task) and has_permission(identity, "task:read:own"):
        return True
    if has_permission(identity, "task:read:department"):
        decision = check_resource_access(
            identity,
            permission="task:read:department",
            resource_department_id=task.department_id,
        )
        return decision.allowed
    return False


def _own_task_clause(identity: UserIdentityResponse):
    return or_(
        Task.creator_user_id == identity.id,
        Task.assignee_user_id == identity.id,
    )


def _require_non_empty_text(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise TaskValidationError(f"Task {field_name} must not be empty.")
    return cleaned


def _task_visibility_clause(identity: UserIdentityResponse):
    can_read_own = has_permission(identity, "task:read:own")
    can_read_dept = (
        has_permission(identity, "task:read:department") and identity.department is not None
    )
    clauses = []
    if can_read_own:
        clauses.append(_own_task_clause(identity))
    if can_read_dept and identity.department is not None:
        clauses.append(Task.department_id == identity.department.id)
    if not clauses:
        return None
    return or_(*clauses)


def _ensure_can_read_any_task(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    action: str,
    resource_id: str,
) -> None:
    if not (
        has_permission(identity, "task:read:own")
        or has_permission(identity, "task:read:department")
    ):
        _audit_task_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action=action,
            resource_id=resource_id,
            reason="missing_task_read_permission",
        )
        raise TaskForbiddenError("Missing required permission to read tasks.")


def _load_task_with_relations(db: Session, task_id: uuid.UUID) -> Task | None:
    return db.scalar(
        select(Task)
        .options(
            selectinload(Task.project),
            selectinload(Task.department),
            selectinload(Task.creator),
            selectinload(Task.assignee),
        )
        .where(Task.id == task_id)
    )


def _validate_status_and_priority(
    status_value: str | None,
    priority_value: str | None,
) -> tuple[str | None, str | None]:
    normalized_status: str | None = None
    normalized_priority: str | None = None
    if status_value is not None:
        normalized_status = status_value.strip().upper()
        if normalized_status not in VALID_TASK_STATUSES:
            raise TaskValidationError(
                f"Invalid task status '{status_value}'. Expected one of: {', '.join(sorted(VALID_TASK_STATUSES))}."
            )
    if priority_value is not None:
        normalized_priority = priority_value.strip().upper()
        if normalized_priority not in VALID_TASK_PRIORITIES:
            raise TaskValidationError(
                f"Invalid task priority '{priority_value}'. Expected one of: {', '.join(sorted(VALID_TASK_PRIORITIES))}."
            )
    return normalized_status, normalized_priority


def _resolve_and_authorize_assignee(
    db: Session,
    *,
    identity: UserIdentityResponse,
    assignee_user_id: uuid.UUID | None,
    department_id: uuid.UUID,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    action: str,
    resource_id: str,
) -> uuid.UUID | None:
    if assignee_user_id is None:
        return None

    if assignee_user_id != identity.id:
        if not has_permission(identity, "task:assign:department"):
            _audit_task_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action=action,
                resource_id=resource_id,
                reason="missing_task_assign_department_permission",
            )
            raise TaskForbiddenError(
                "You do not have permission to assign tasks to other users."
            )
        if identity.department is None or identity.department.id != department_id:
            _audit_task_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action=action,
                resource_id=resource_id,
                reason="cross_department_assignment_denied",
            )
            raise TaskForbiddenError(
                "Cannot assign tasks outside your own department."
            )

    target_user = db.scalar(
        select(User).where(
            User.id == assignee_user_id,
            User.status == "ACTIVE",
        )
    )
    if target_user is None:
        raise TaskValidationError("Selected assignee was not found or is not active.")

    if target_user.department_id != department_id:
        _audit_task_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action=action,
            resource_id=resource_id,
            reason="assignee_outside_department_scope",
        )
        raise TaskForbiddenError(
            "Assignee must belong to the task's department."
        )

    return target_user.id


def list_projects(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> ProjectListResponse:
    """List projects visible to the caller along with scoped task status counts."""
    _ensure_can_read_any_task(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        action="tasks.projects.list",
        resource_id="projects",
    )

    visibility_clause = _task_visibility_clause(identity)
    visible_tasks = (
        db.scalars(select(Task).where(visibility_clause)).all()
        if visibility_clause is not None
        else []
    )
    task_project_ids = {t.project_id for t in visible_tasks}

    dept_filter = (
        Project.department_id == identity.department.id
        if identity.department is not None
        else False
    )
    project_clauses = [Project.owner_user_id == identity.id]
    if identity.department is not None:
        project_clauses.append(dept_filter)
    if task_project_ids:
        project_clauses.append(Project.id.in_(task_project_ids))

    projects = db.scalars(
        select(Project)
        .options(selectinload(Project.department), selectinload(Project.owner))
        .where(or_(*project_clauses))
        .order_by(Project.code.asc())
    ).all()

    counts_by_project: dict[uuid.UUID, ProjectTaskCounts] = {}
    for task in visible_tasks:
        counts = counts_by_project.setdefault(task.project_id, ProjectTaskCounts())
        counts.total += 1
        if task.status == "TODO":
            counts.todo += 1
        elif task.status == "IN_PROGRESS":
            counts.in_progress += 1
        elif task.status == "BLOCKED":
            counts.blocked += 1
        elif task.status == "DONE":
            counts.done += 1

    summaries = [
        ProjectSummary(
            id=p.id,
            code=p.code,
            name=p.name,
            description=p.description,
            status=p.status,
            department=_dept_summary(p.department),
            owner=_user_ref(p.owner),
            task_counts=counts_by_project.get(p.id, ProjectTaskCounts()),
        )
        for p in projects
    ]
    return ProjectListResponse(projects=summaries, total=len(summaries))


def list_task_assignees(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> TaskAssigneesResponse:
    """List active users the caller may assign tasks to within their scope."""
    _ensure_can_read_any_task(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        action="tasks.assignees.list",
        resource_id="assignees",
    )

    if has_permission(identity, "task:assign:department") and identity.department is not None:
        users = db.scalars(
            select(User)
            .options(selectinload(User.department))
            .where(
                User.status == "ACTIVE",
                User.department_id == identity.department.id,
            )
            .order_by(User.full_name.asc())
        ).all()
        options = [
            TaskAssigneeOption(
                id=u.id,
                full_name=u.full_name,
                email=u.email,
                department_name=u.department.name if u.department else None,
            )
            for u in users
        ]
        return TaskAssigneesResponse(assignees=options)

    return TaskAssigneesResponse(
        assignees=[
            TaskAssigneeOption(
                id=identity.id,
                full_name=identity.full_name,
                email=identity.email,
                department_name=identity.department.name if identity.department else None,
            )
        ]
    )


def list_tasks(
    db: Session,
    *,
    identity: UserIdentityResponse,
    q: str | None = None,
    status_filter: str | None = None,
    priority_filter: str | None = None,
    project_id: uuid.UUID | None = None,
    scope: str | None = None,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> TaskListResponse:
    """List and filter tasks within the caller's own or department scope."""
    _ensure_can_read_any_task(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        action="tasks.list",
        resource_id="tasks",
    )

    can_read_dept = (
        has_permission(identity, "task:read:department") and identity.department is not None
    )
    can_assign_dept = (
        has_permission(identity, "task:assign:department") and identity.department is not None
    )
    can_write_own = has_permission(identity, "task:write:own")

    effective_scope = "department" if can_read_dept else "own"
    if scope is not None:
        normalized_scope = scope.strip().lower()
        if normalized_scope not in {"own", "department"}:
            raise TaskValidationError("Invalid scope filter. Expected 'own' or 'department'.")
        if normalized_scope == "department" and not can_read_dept:
            _audit_task_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="tasks.list",
                resource_id="scope:department",
                reason="missing_task_read_department_permission",
            )
            raise TaskForbiddenError(
                "Missing required permission: task:read:department"
            )
        effective_scope = normalized_scope

    stmt = select(Task).options(
        selectinload(Task.project),
        selectinload(Task.department),
        selectinload(Task.creator),
        selectinload(Task.assignee),
    )

    if effective_scope == "own":
        if not has_permission(identity, "task:read:own"):
            _audit_task_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="tasks.list",
                resource_id="scope:own",
                reason="missing_task_read_own_permission",
            )
            raise TaskForbiddenError("Missing required permission: task:read:own")
        stmt = stmt.where(_own_task_clause(identity))
    else:
        visibility_clause = _task_visibility_clause(identity)
        assert visibility_clause is not None
        stmt = stmt.where(visibility_clause)

    normalized_status, normalized_priority = _validate_status_and_priority(
        status_filter, priority_filter
    )
    if normalized_status is not None:
        stmt = stmt.where(Task.status == normalized_status)
    if normalized_priority is not None:
        stmt = stmt.where(Task.priority == normalized_priority)
    if project_id is not None:
        stmt = stmt.where(Task.project_id == project_id)
    if q is not None and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Task.title.ilike(pattern),
                Task.description.ilike(pattern),
            )
        )

    stmt = stmt.order_by(
        Task.due_date.asc().nulls_last(),
        Task.updated_at.desc(),
    )
    tasks = db.scalars(stmt).all()
    summaries = [_to_task_summary(t) for t in tasks]

    return TaskListResponse(
        tasks=summaries,
        total=len(summaries),
        scope=effective_scope,
        can_write_own=can_write_own,
        can_read_department=can_read_dept,
        can_assign_department=can_assign_dept,
    )


def get_task_detail(
    db: Session,
    *,
    task_id: uuid.UUID,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
) -> TaskSummary:
    """Return a single task if within the caller's own or department scope."""
    task = _load_task_with_relations(db, task_id)
    if task is None:
        raise TaskNotFoundError("Task not found.")

    if not _can_read_task(identity, task):
        _audit_task_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="task.read",
            resource_id=str(task.id),
            reason="task_outside_caller_scope",
        )
        raise TaskForbiddenError("You do not have permission to view this task.")

    _record_task_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="task.read",
        action="task.read",
        outcome="success",
        decision="allow",
        resource_id=str(task.id),
        metadata={"project_code": task.project.code, "department_id": str(task.department_id)},
    )
    db.commit()
    return _to_task_summary(task)


def create_task(
    db: Session,
    *,
    payload: TaskCreateRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
) -> TaskSummary:
    """Create a new task under an authorized department project."""
    project = db.scalar(select(Project).where(Project.id == payload.project_id))
    if project is None:
        raise TaskNotFoundError("Project not found.")

    if identity.department is None or project.department_id != identity.department.id:
        _audit_task_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="task.create",
            resource_id=str(project.id),
            reason="cross_department_project_denied",
        )
        raise TaskForbiddenError(
            "Cannot create tasks in projects outside your own department."
        )

    title = _require_non_empty_text(payload.title, "title")
    description = _require_non_empty_text(payload.description, "description")

    normalized_status, normalized_priority = _validate_status_and_priority(
        payload.status, payload.priority
    )
    assert normalized_status is not None and normalized_priority is not None

    requested_assignee_id = (
        payload.assignee_user_id
        if "assignee_user_id" in payload.model_fields_set
        else identity.id
    )
    resolved_assignee_id = _resolve_and_authorize_assignee(
        db,
        identity=identity,
        assignee_user_id=requested_assignee_id,
        department_id=project.department_id,
        session_id=session_id,
        correlation_id=correlation_id,
        action="task.assign",
        resource_id=str(project.id),
    )

    task = Task(
        project_id=project.id,
        department_id=project.department_id,
        creator_user_id=identity.id,
        assignee_user_id=resolved_assignee_id,
        title=title,
        description=description,
        status=normalized_status,
        priority=normalized_priority,
        due_date=payload.due_date,
        is_seeded=False,
    )
    db.add(task)
    db.flush()

    _record_task_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type="task.create",
        action="task.create",
        outcome="success",
        decision="allow",
        resource_id=str(task.id),
        metadata={
            "project_code": project.code,
            "department_id": str(project.department_id),
            "assignee_user_id": str(resolved_assignee_id) if resolved_assignee_id else None,
        },
    )
    db.commit()

    created = _load_task_with_relations(db, task.id)
    assert created is not None
    return _to_task_summary(created)


def update_task(
    db: Session,
    *,
    task_id: uuid.UUID,
    payload: TaskUpdateRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
) -> TaskSummary:
    """Update task details, status, priority, or assignee within caller scope."""
    task = _load_task_with_relations(db, task_id)
    if task is None:
        raise TaskNotFoundError("Task not found.")

    is_own = _is_own_task(identity, task)
    is_same_dept = (
        identity.department is not None and task.department_id == identity.department.id
    )
    can_dept_access = is_same_dept and (
        has_permission(identity, "task:read:department")
        or has_permission(identity, "task:assign:department")
    )

    if not (is_own or can_dept_access):
        _audit_task_denial(
            db,
            identity=identity,
            session_id=session_id,
            correlation_id=correlation_id,
            action="task.update",
            resource_id=str(task.id),
            reason="task_outside_caller_scope",
        )
        raise TaskForbiddenError("You do not have permission to modify this task.")

    fields_set = payload.model_fields_set
    assignee_changed = (
        "assignee_user_id" in fields_set
        and payload.assignee_user_id != task.assignee_user_id
    )

    normalized_status, normalized_priority = _validate_status_and_priority(
        payload.status if "status" in fields_set else None,
        payload.priority if "priority" in fields_set else None,
    )

    new_title = (
        _require_non_empty_text(payload.title, "title")
        if "title" in fields_set and payload.title is not None
        else task.title
    )
    new_desc = (
        _require_non_empty_text(payload.description, "description")
        if "description" in fields_set and payload.description is not None
        else task.description
    )
    new_status = normalized_status if normalized_status is not None else task.status
    new_priority = normalized_priority if normalized_priority is not None else task.priority
    new_due_date = payload.due_date if "due_date" in fields_set else task.due_date

    details_changed = (
        new_title != task.title
        or new_desc != task.description
        or new_status != task.status
        or new_priority != task.priority
        or new_due_date != task.due_date
    )

    if not details_changed and not assignee_changed:
        if not (
            has_permission(identity, "task:write:own")
            or has_permission(identity, "task:assign:department")
        ):
            _audit_task_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="task.update",
                resource_id=str(task.id),
                reason="missing_task_write_or_assign_permission",
            )
            raise TaskForbiddenError("Missing required permission to modify tasks.")

    if details_changed:
        if not has_permission(identity, "task:write:own"):
            _audit_task_denial(
                db,
                identity=identity,
                session_id=session_id,
                correlation_id=correlation_id,
                action="task.update",
                resource_id=str(task.id),
                reason="missing_task_write_own_permission",
            )
            raise TaskForbiddenError("Missing required permission: task:write:own")

    if assignee_changed:
        resolved_assignee_id = _resolve_and_authorize_assignee(
            db,
            identity=identity,
            assignee_user_id=payload.assignee_user_id,
            department_id=task.department_id,
            session_id=session_id,
            correlation_id=correlation_id,
            action="task.assign",
            resource_id=str(task.id),
        )
        task.assignee_user_id = resolved_assignee_id

    task.title = new_title
    task.description = new_desc
    task.status = new_status
    task.priority = new_priority
    task.due_date = new_due_date

    event_type = "task.assign" if assignee_changed and not details_changed else "task.update"
    _record_task_audit(
        db,
        identity=identity,
        session_id=session_id,
        correlation_id=correlation_id,
        event_type=event_type,
        action=event_type,
        outcome="success",
        decision="allow",
        resource_id=str(task.id),
        metadata={
            "updated_fields": sorted(fields_set),
            "status": task.status,
            "assignee_user_id": str(task.assignee_user_id) if task.assignee_user_id else None,
        },
    )
    db.commit()

    refreshed = _load_task_with_relations(db, task.id)
    assert refreshed is not None
    return _to_task_summary(refreshed)
