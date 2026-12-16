from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.acme_seed import TESTER_PERSONA_PASSWORD, acme_uuid
from app.db.models import AuditEvent, Permission, Project, Task, User, UserPermissionOverride
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the transactional test DB session."""
    seed_baseline_data(db_session)
    db_session.flush()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def _login(client: TestClient, email: str) -> None:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": TESTER_PERSONA_PASSWORD},
    )
    assert res.status_code == 200, res.text


def test_tasks_requires_authentication(client: TestClient) -> None:
    assert client.get("/api/tasks").status_code == 401
    assert client.get("/api/tasks/projects").status_code == 401
    assert client.get("/api/tasks/assignees").status_code == 401


def test_employee_own_scope_and_assignment_restrictions(
    client: TestClient,
    db_session: Session,
) -> None:
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    noah = db_session.scalar(select(User).where(User.email == "noah.kim@acme.test"))
    assert maya is not None and noah is not None

    _login(client, "maya.patel@acme.test")

    # Employee sees only tasks they created or are assigned to
    list_res = client.get("/api/tasks")
    assert list_res.status_code == 200, list_res.text
    body = list_res.json()
    assert body["scope"] == "own"
    assert body["can_write_own"] is True
    assert body["can_read_department"] is False
    assert body["can_assign_department"] is False
    assert body["total"] >= 1
    for item in body["tasks"]:
        assert maya.id in {
            item["creator"]["id"],
            item["assignee"]["id"] if item["assignee"] else None,
        } or str(maya.id) in {
            item["creator"]["id"],
            item["assignee"]["id"] if item["assignee"] else None,
        }

    # Employee cannot request department scope
    dept_scope_res = client.get("/api/tasks", params={"scope": "department"})
    assert dept_scope_res.status_code == 403

    # Employee cannot read a teammate's task they neither created nor are assigned to (TSK-05: liam -> noah)
    tsk_05_id = acme_uuid("task", "TSK-05")
    other_res = client.get(f"/api/tasks/{tsk_05_id}")
    assert other_res.status_code == 403

    # Employee cannot read a cross-department task (TSK-08: IT)
    tsk_08_id = acme_uuid("task", "TSK-08")
    cross_res = client.get(f"/api/tasks/{tsk_08_id}")
    assert cross_res.status_code == 403

    # Employee assignees list only includes self
    assignees_res = client.get("/api/tasks/assignees")
    assert assignees_res.status_code == 200
    assignees = assignees_res.json()["assignees"]
    assert len(assignees) == 1
    assert assignees[0]["email"] == "maya.patel@acme.test"

    # Employee cannot assign a task to another user when creating
    prj_eng_01 = db_session.scalar(select(Project).where(Project.code == "PRJ-ENG-01"))
    assert prj_eng_01 is not None
    forbidden_create = client.post(
        "/api/tasks",
        json={
            "project_id": str(prj_eng_01.id),
            "title": "Unauthorized delegation",
            "description": "Employees cannot assign tasks to teammates.",
            "assignee_user_id": str(noah.id),
        },
    )
    assert forbidden_create.status_code == 403

    # Employee can create own task in own department project and update its status
    create_res = client.post(
        "/api/tasks",
        json={
            "project_id": str(prj_eng_01.id),
            "title": "Write task module smoke tests",
            "description": "Verify status transitions for own tasks.",
            "priority": "HIGH",
        },
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    assert created["status"] == "TODO"
    assert created["assignee"]["email"] == "maya.patel@acme.test"
    assert created["project"]["code"] == "PRJ-ENG-01"

    patch_res = client.patch(
        f"/api/tasks/{created['id']}",
        json={"status": "IN_PROGRESS", "priority": "URGENT"},
    )
    assert patch_res.status_code == 200, patch_res.text
    updated = patch_res.json()
    assert updated["status"] == "IN_PROGRESS"
    assert updated["priority"] == "URGENT"

    # Employee cannot reassign own task to another user
    reassign_res = client.patch(
        f"/api/tasks/{created['id']}",
        json={"assignee_user_id": str(noah.id)},
    )
    assert reassign_res.status_code == 403


def test_manager_department_scope_assignment_and_cross_department_denial(
    client: TestClient,
    db_session: Session,
) -> None:
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    noah = db_session.scalar(select(User).where(User.email == "noah.kim@acme.test"))
    ethan = db_session.scalar(select(User).where(User.email == "ethan.rivera@acme.test"))
    assert maya is not None and noah is not None and ethan is not None

    _login(client, "elena.rostova@acme.test")

    # Manager sees all Engineering tasks
    list_res = client.get("/api/tasks")
    assert list_res.status_code == 200, list_res.text
    body = list_res.json()
    assert body["scope"] == "department"
    assert body["can_read_department"] is True
    assert body["can_assign_department"] is True
    assert body["total"] >= 7
    for item in body["tasks"]:
        assert item["department"]["code"] == "ENG"

    # Manager projects list shows ENG projects with task counts
    projects_res = client.get("/api/tasks/projects")
    assert projects_res.status_code == 200
    projects = projects_res.json()["projects"]
    project_codes = {p["code"] for p in projects}
    assert {"PRJ-ENG-01", "PRJ-ENG-02"}.issubset(project_codes)
    assert "PRJ-IT-01" not in project_codes

    # Manager assignees list contains ENG members only
    assignees_res = client.get("/api/tasks/assignees")
    assert assignees_res.status_code == 200
    assignee_emails = {a["email"] for a in assignees_res.json()["assignees"]}
    assert "maya.patel@acme.test" in assignee_emails
    assert "noah.kim@acme.test" in assignee_emails
    assert "ethan.rivera@acme.test" not in assignee_emails

    # Manager can reassign an ENG task (TSK-05: liam -> noah) to Maya
    tsk_05_id = acme_uuid("task", "TSK-05")
    reassign_res = client.patch(
        f"/api/tasks/{tsk_05_id}",
        json={"assignee_user_id": str(maya.id), "status": "BLOCKED"},
    )
    assert reassign_res.status_code == 200, reassign_res.text
    reassigned = reassign_res.json()
    assert reassigned["assignee"]["email"] == "maya.patel@acme.test"
    assert reassigned["status"] == "BLOCKED"

    # Manager CANNOT assign an ENG task to a user from IT department
    cross_assign_res = client.patch(
        f"/api/tasks/{tsk_05_id}",
        json={"assignee_user_id": str(ethan.id)},
    )
    assert cross_assign_res.status_code == 403

    # Manager CANNOT view or update an IT department task (TSK-08)
    tsk_08_id = acme_uuid("task", "TSK-08")
    assert client.get(f"/api/tasks/{tsk_08_id}").status_code == 403
    assert client.patch(f"/api/tasks/{tsk_08_id}", json={"status": "DONE"}).status_code == 403

    # Manager CANNOT create a task in an IT project
    prj_it_01 = db_session.scalar(select(Project).where(Project.code == "PRJ-IT-01"))
    assert prj_it_01 is not None
    cross_create_res = client.post(
        "/api/tasks",
        json={
            "project_id": str(prj_it_01.id),
            "title": "Cross-dept task",
            "description": "Should be denied.",
        },
    )
    assert cross_create_res.status_code == 403

    # Verify authz.denied audit events were emitted for cross-department attempts
    denied_events = db_session.scalars(
        select(AuditEvent).where(
            AuditEvent.event_type == "authz.denied",
            AuditEvent.resource_type == "task",
        )
    ).all()
    assert len(denied_events) >= 3


def test_explicit_deny_override_blocks_task_write_and_assign(
    client: TestClient,
    db_session: Session,
) -> None:
    elena = db_session.scalar(select(User).where(User.email == "elena.rostova@acme.test"))
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    assign_perm = db_session.scalar(
        select(Permission).where(Permission.code == "task:assign:department")
    )
    assert elena is not None and maya is not None and assign_perm is not None

    db_session.add(
        UserPermissionOverride(
            user_id=elena.id,
            permission_id=assign_perm.id,
            effect="DENY",
            reason="Temporary delegation freeze",
        )
    )
    db_session.flush()

    _login(client, "elena.rostova@acme.test")
    tsk_05_id = acme_uuid("task", "TSK-05")
    res = client.patch(
        f"/api/tasks/{tsk_05_id}",
        json={"assignee_user_id": str(maya.id)},
    )
    assert res.status_code == 403


def test_scope_own_and_assignment_only_override_edge_cases(
    client: TestClient,
    db_session: Session,
) -> None:
    elena = db_session.scalar(select(User).where(User.email == "elena.rostova@acme.test"))
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    read_own_perm = db_session.scalar(select(Permission).where(Permission.code == "task:read:own"))
    write_own_perm = db_session.scalar(select(Permission).where(Permission.code == "task:write:own"))
    assert elena is not None and maya is not None
    assert read_own_perm is not None and write_own_perm is not None

    # Deny task:read:own and task:write:own on Elena (she still has task:read:department and task:assign:department)
    db_session.add_all(
        [
            UserPermissionOverride(
                user_id=elena.id,
                permission_id=read_own_perm.id,
                effect="DENY",
                reason="Deny own-scope read",
            ),
            UserPermissionOverride(
                user_id=elena.id,
                permission_id=write_own_perm.id,
                effect="DENY",
                reason="Deny detail edits",
            ),
        ]
    )
    db_session.flush()

    _login(client, "elena.rostova@acme.test")

    # ?scope=own must be denied when task:read:own is denied
    own_res = client.get("/api/tasks", params={"scope": "own"})
    assert own_res.status_code == 403

    # Assignment-only PATCH succeeds even when unchanged detail fields are echoed
    tsk_05 = db_session.scalar(select(Task).where(Task.id == acme_uuid("task", "TSK-05")))
    assert tsk_05 is not None
    assign_res = client.patch(
        f"/api/tasks/{tsk_05.id}",
        json={
            "title": tsk_05.title,
            "description": tsk_05.description,
            "status": tsk_05.status,
            "priority": tsk_05.priority,
            "due_date": tsk_05.due_date.isoformat() if tsk_05.due_date else None,
            "assignee_user_id": str(maya.id),
        },
    )
    assert assign_res.status_code == 200, assign_res.text
    assert assign_res.json()["assignee"]["email"] == "maya.patel@acme.test"

    # Detail change is still denied when task:write:own is denied
    detail_res = client.patch(f"/api/tasks/{tsk_05.id}", json={"status": "BLOCKED"})
    assert detail_res.status_code == 403

    # Empty PATCH is denied for an Employee whose task:write:own is denied
    db_session.add(
        UserPermissionOverride(
            user_id=maya.id,
            permission_id=write_own_perm.id,
            effect="DENY",
            reason="Freeze own task edits",
        )
    )
    db_session.flush()
    _login(client, "maya.patel@acme.test")
    empty_res = client.patch(f"/api/tasks/{tsk_05.id}", json={})
    assert empty_res.status_code == 403
