from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import AuditEvent, Department, Role, User, UserRole
from app.db.seed import seed_baseline_data
from app.db.session import get_db, utc_now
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


def _create_user_with_role(
    db: Session,
    *,
    email: str,
    full_name: str,
    role_name: str | None,
    status: str = "ACTIVE",
    department_code: str | None = "ENG",
) -> User:
    dept = (
        db.scalar(select(Department).where(Department.code == department_code))
        if department_code
        else None
    )
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password("StrongPassword123!"),
        status=status,
        department_id=dept.id if dept else None,
        activated_at=utc_now() if status == "ACTIVE" else None,
    )
    db.add(user)
    db.flush()
    if role_name is not None:
        role = db.scalar(select(Role).where(Role.name == role_name))
        assert role is not None
        db.add(UserRole(user_id=user.id, role_id=role.id))
        db.flush()
    return user


def _login(client: TestClient, email: str, password: str = "StrongPassword123!") -> None:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text


def test_super_admin_can_list_activate_assign_roles_and_overrides(
    client: TestClient,
    db_session: Session,
) -> None:
    _create_user_with_role(
        db_session,
        email="superadmin@acme.test",
        full_name="Alice Admin",
        role_name="Super Admin",
    )
    pending = _create_user_with_role(
        db_session,
        email="newbie@acme.test",
        full_name="Newbie User",
        role_name=None,
        status="PENDING",
        department_code=None,
    )
    _login(client, "superadmin@acme.test")

    list_res = client.get("/api/admin/users?status=PENDING")
    assert list_res.status_code == 200
    emails = [u["email"] for u in list_res.json()["users"]]
    assert "newbie@acme.test" in emails

    activate_res = client.post(
        f"/api/admin/users/{pending.id}/activate",
        json={"roles": ["Employee"], "department_code": "ENG"},
    )
    assert activate_res.status_code == 200
    activated_body = activate_res.json()
    assert activated_body["status"] == "ACTIVE"
    assert activated_body["roles"] == ["Employee"]
    assert activated_body["department"]["code"] == "ENG"

    role_res = client.put(
        f"/api/admin/users/{pending.id}/roles",
        json={"roles": ["Manager"]},
    )
    assert role_res.status_code == 200
    assert role_res.json()["roles"] == ["Manager"]
    assert "task:assign:department" in role_res.json()["permissions"]

    override_deny = client.put(
        f"/api/admin/users/{pending.id}/permission-overrides",
        json={
            "permission_code": "task:assign:department",
            "effect": "DENY",
            "reason": "Temporary restriction",
        },
    )
    assert override_deny.status_code == 200
    assert "task:assign:department" not in override_deny.json()["permissions"]

    override_allow = client.put(
        f"/api/admin/users/{pending.id}/permission-overrides",
        json={
            "permission_code": "hr.record:read:all",
            "effect": "ALLOW",
            "reason": "Audit review",
        },
    )
    assert override_allow.status_code == 200
    assert "hr.record:read:all" in override_allow.json()["permissions"]

    audit_events = db_session.scalars(
        select(AuditEvent).where(AuditEvent.resource_id == str(pending.id))
    ).all()
    event_types = {e.event_type for e in audit_events}
    assert "admin.user.activate" in event_types
    assert "admin.user.roles_updated" in event_types
    assert "admin.user.permission_override_set" in event_types


@pytest.mark.parametrize(
    "role_name",
    ["Employee", "Manager", "HR Admin", "IT Admin"],
)
def test_non_super_admin_roles_are_denied_admin_endpoints(
    client: TestClient,
    db_session: Session,
    role_name: str,
) -> None:
    actor = _create_user_with_role(
        db_session,
        email=f"{role_name.lower().replace(' ', '_')}@acme.test",
        full_name=f"{role_name} User",
        role_name=role_name,
    )
    target = _create_user_with_role(
        db_session,
        email="target.pending@acme.test",
        full_name="Target Pending",
        role_name=None,
        status="PENDING",
    )
    _login(client, actor.email)

    assert client.get("/api/admin/users").status_code == 403
    assert client.get("/api/admin/catalog").status_code == 403
    assert client.post(f"/api/admin/users/{target.id}/activate", json={"roles": ["Employee"]}).status_code == 403
    assert client.put(f"/api/admin/users/{target.id}/roles", json={"roles": ["Employee"]}).status_code == 403

    denied_event = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "authz.denied",
            AuditEvent.authenticated_user_id == actor.id,
        )
    )
    assert denied_event is not None
    assert denied_event.authorization_decision == "deny"

    assert client.post(f"/api/admin/users/{target.id}/deactivate").status_code == 403
    assert client.post(f"/api/admin/users/{target.id}/reactivate").status_code == 403
    assert client.patch(f"/api/admin/users/{target.id}/department", json={"department_code": "ENG"}).status_code == 403
    assert client.put(
        f"/api/admin/users/{target.id}/permission-overrides",
        json={"permission_code": "hr.record:read:all", "effect": "ALLOW"},
    ).status_code == 403
    assert client.post(f"/api/admin/users/{target.id}/access-recovery", json={}).status_code == 403
    assert client.get(f"/api/admin/users/{target.id}/audit").status_code == 403


def test_deactivate_reactivate_access_recovery_and_audit_inspection(
    client: TestClient,
    db_session: Session,
) -> None:
    admin = _create_user_with_role(
        db_session,
        email="superadmin2@acme.test",
        full_name="Alice Admin",
        role_name="Super Admin",
    )
    emp = _create_user_with_role(
        db_session,
        email="emp.lifecycle@acme.test",
        full_name="Emp Lifecycle",
        role_name="Employee",
        department_code="ENG",
    )

    # Employee logs in and has an active session
    _login(client, emp.email)
    assert client.get("/api/auth/me").status_code == 200
    emp_cookie = client.cookies.get("orbit_business_session")
    assert emp_cookie is not None

    # Super Admin logs in
    _login(client, admin.email)

    # Self-deactivation is prevented
    self_deact = client.post(f"/api/admin/users/{admin.id}/deactivate")
    assert self_deact.status_code == 400

    # Deactivate employee -> active session count drops to 0
    deact_res = client.post(f"/api/admin/users/{emp.id}/deactivate")
    assert deact_res.status_code == 200
    assert deact_res.json()["status"] == "DEACTIVATED"
    assert deact_res.json()["active_session_count"] == 0

    # Activating a DEACTIVATED account via /activate must be rejected (must use /reactivate)
    bad_act = client.post(f"/api/admin/users/{emp.id}/activate", json={"roles": ["Employee"]})
    assert bad_act.status_code == 400

    # Reactivate employee
    react_res = client.post(f"/api/admin/users/{emp.id}/reactivate")
    assert react_res.status_code == 200
    assert react_res.json()["status"] == "ACTIVE"

    # Department update
    dept_res = client.patch(
        f"/api/admin/users/{emp.id}/department",
        json={"department_code": "FIN"},
    )
    assert dept_res.status_code == 200
    assert dept_res.json()["department"]["code"] == "FIN"

    # Override set and remove
    set_res = client.put(
        f"/api/admin/users/{emp.id}/permission-overrides",
        json={"permission_code": "hr.record:read:all", "effect": "ALLOW", "reason": "Temp"},
    )
    assert set_res.status_code == 200
    assert "hr.record:read:all" in set_res.json()["permissions"]

    del_res = client.delete(f"/api/admin/users/{emp.id}/permission-overrides/hr.record:read:all")
    assert del_res.status_code == 200
    assert "hr.record:read:all" not in del_res.json()["permissions"]

    # Access recovery issues a temporary password
    rec_res = client.post(f"/api/admin/users/{emp.id}/access-recovery", json={})
    assert rec_res.status_code == 200
    temp_pw = rec_res.json()["temporary_password"]
    assert len(temp_pw) >= 12

    # Inspect user audit trail
    audit_res = client.get(f"/api/admin/users/{emp.id}/audit")
    assert audit_res.status_code == 200
    event_types = {e["event_type"] for e in audit_res.json()["events"]}
    assert {
        "admin.user.deactivate",
        "admin.user.reactivate",
        "admin.user.department_updated",
        "admin.user.permission_override_set",
        "admin.user.permission_override_removed",
        "admin.user.access_recovery",
    }.issubset(event_types)

    # Employee can log in using the temporary password
    client.cookies.clear()
    _login(client, emp.email, password=temp_pw)
    assert client.get("/api/auth/me").status_code == 200
