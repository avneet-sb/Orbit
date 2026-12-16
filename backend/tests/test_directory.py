from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import AuditEvent, EmployeeProfile, Permission, User, UserPermissionOverride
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


def test_directory_requires_authentication(client: TestClient) -> None:
    res = client.get("/api/directory/employees")
    assert res.status_code == 401


def test_employee_can_search_filter_and_view_org_relationships_without_hr_fields(
    client: TestClient,
    db_session: Session,
) -> None:
    _login(client, "maya.patel@acme.test")

    # Departments endpoint returns all 6 Acme departments with headcounts
    dept_res = client.get("/api/directory/departments")
    assert dept_res.status_code == 200
    depts = dept_res.json()["departments"]
    assert len(depts) == 6
    assert sum(d["employee_count"] for d in depts) == 25

    # Full directory list returns 25 employees with HR fields stripped
    list_res = client.get("/api/directory/employees")
    assert list_res.status_code == 200
    body = list_res.json()
    assert body["total"] == 25
    assert body["hr_access_granted"] is False
    assert all(emp["hr_record"] is None for emp in body["employees"])

    # Search by name/title
    search_res = client.get("/api/directory/employees", params={"q": "Elena"})
    assert search_res.status_code == 200
    assert search_res.json()["total"] == 1
    elena = search_res.json()["employees"][0]
    assert elena["email"] == "elena.rostova@acme.test"
    assert elena["direct_report_count"] == 5

    # Filter by department
    eng_res = client.get("/api/directory/employees", params={"department_code": "ENG"})
    assert eng_res.status_code == 200
    assert eng_res.json()["total"] == 6
    assert all(emp["department"]["code"] == "ENG" for emp in eng_res.json()["employees"])

    # Detail view shows manager + direct reports and strips restricted HR fields
    elena_detail = client.get(f"/api/directory/employees/{elena['id']}")
    assert elena_detail.status_code == 200
    elena_body = elena_detail.json()
    assert elena_body["manager"] is None
    assert elena_body["hr_record"] is None
    report_emails = {r["email"] for r in elena_body["direct_reports"]}
    assert "maya.patel@acme.test" in report_emails

    maya_profile = db_session.scalar(
        select(EmployeeProfile).join(EmployeeProfile.user).where(User.email == "maya.patel@acme.test")
    )
    assert maya_profile is not None
    maya_detail = client.get(f"/api/directory/employees/{maya_profile.id}")
    assert maya_detail.status_code == 200
    maya_body = maya_detail.json()
    assert maya_body["manager"] is not None
    assert maya_body["manager"]["email"] == "elena.rostova@acme.test"
    assert maya_body["hr_record"] is None


def test_hr_admin_can_view_restricted_hr_fields(
    client: TestClient,
    db_session: Session,
) -> None:
    _login(client, "marcus.chen@acme.test")

    list_res = client.get("/api/directory/employees", params={"q": "Maya"})
    assert list_res.status_code == 200
    body = list_res.json()
    assert body["hr_access_granted"] is True
    assert body["total"] == 1
    hr_record = body["employees"][0]["hr_record"]
    assert hr_record is not None
    assert hr_record["salary_band"]
    assert hr_record["performance_rating"]
    assert hr_record["home_address"]
    assert hr_record["emergency_contact"]

    maya_id = body["employees"][0]["id"]
    hr_res = client.get(f"/api/directory/employees/{maya_id}/hr")
    assert hr_res.status_code == 200
    hr_body = hr_res.json()
    assert hr_body["salary_band"] == hr_record["salary_band"]
    assert hr_body["home_address"] == hr_record["home_address"]
    assert hr_body["emergency_contact"] == hr_record["emergency_contact"]
    assert hr_body["performance_rating"] == hr_record["performance_rating"]


def test_non_hr_roles_cannot_access_restricted_hr_endpoints_and_emit_authz_denied(
    client: TestClient,
    db_session: Session,
) -> None:
    maya_profile = db_session.scalar(
        select(EmployeeProfile).join(EmployeeProfile.user).where(User.email == "maya.patel@acme.test")
    )
    assert maya_profile is not None

    # Manager (Elena) does NOT have hr.record:read:all
    _login(client, "elena.rostova@acme.test")

    hr_endpoint_res = client.get(f"/api/directory/employees/{maya_profile.id}/hr")
    assert hr_endpoint_res.status_code == 403
    assert hr_endpoint_res.json()["detail"]["code"] == "PERMISSION_DENIED"

    include_hr_res = client.get("/api/directory/employees", params={"include_hr": "true"})
    assert include_hr_res.status_code == 403

    denied_events = db_session.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.event_type == "authz.denied",
            AuditEvent.action == "hr.record:read:all",
        )
        .order_by(AuditEvent.occurred_at.desc())
    ).all()
    assert len(denied_events) >= 2
    assert all(ev.outcome == "denied" for ev in denied_events)
    assert all(ev.authorization_decision == "deny" for ev in denied_events)


def test_directory_read_denial_via_override_emits_authz_denied(
    client: TestClient,
    db_session: Session,
) -> None:
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    perm = db_session.scalar(select(Permission).where(Permission.code == "directory:read:company"))
    assert maya is not None and perm is not None
    db_session.add(
        UserPermissionOverride(
            user_id=maya.id,
            permission_id=perm.id,
            effect="DENY",
            reason="Test directory denial",
        )
    )
    db_session.flush()

    _login(client, "maya.patel@acme.test")
    res = client.get("/api/directory/employees")
    assert res.status_code == 403

    denied = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "authz.denied",
            AuditEvent.action == "directory:read:company",
            AuditEvent.authenticated_user_id == maya.id,
        )
    )
    assert denied is not None
    assert denied.outcome == "denied"
