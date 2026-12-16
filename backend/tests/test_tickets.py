from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.acme_seed import TESTER_PERSONA_PASSWORD, acme_uuid
from app.db.models import (
    AccessRequest,
    AuditEvent,
    Permission,
    Role,
    Ticket,
    User,
    UserPermissionOverride,
    UserRole,
)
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


def test_tickets_requires_authentication(client: TestClient) -> None:
    assert client.get("/api/tickets").status_code == 401
    assert client.get("/api/tickets/assignees").status_code == 401
    assert client.get("/api/tickets/access-requests").status_code == 401


def test_employee_ticket_isolation_creation_and_manage_denial(
    client: TestClient,
    db_session: Session,
) -> None:
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    assert maya is not None

    _login(client, "maya.patel@acme.test")

    # Employee sees only their own tickets (requester or assignee)
    list_res = client.get("/api/tickets")
    assert list_res.status_code == 200, list_res.text
    body = list_res.json()
    assert body["scope"] == "own"
    assert body["can_create_ticket"] is True
    assert body["can_manage_all"] is False
    assert body["total"] >= 1
    for item in body["tickets"]:
        assert str(maya.id) in {
            item["requester"]["id"],
            item["assignee"]["id"] if item["assignee"] else None,
        }

    # Employee cannot request scope=all
    all_scope_res = client.get("/api/tickets", params={"scope": "all"})
    assert all_scope_res.status_code == 403

    # Employee cannot read another user's ticket (INC-1002 belongs to sofia)
    inc_1002_id = acme_uuid("ticket", "INC-1002")
    other_res = client.get(f"/api/tickets/{inc_1002_id}")
    assert other_res.status_code == 403

    # Employee cannot list triage assignees
    assert client.get("/api/tickets/assignees").status_code == 403

    # Employee can create a new ticket
    create_res = client.post(
        "/api/tickets",
        json={
            "title": "Monitor flickering on desk dock",
            "description": "DisplayPort output drops every few minutes.",
            "category": "HARDWARE",
            "priority": "HIGH",
        },
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    assert created["ticket_number"].startswith("INC-")
    assert created["status"] == "OPEN"
    assert created["priority"] == "HIGH"
    assert created["category"] == "HARDWARE"
    assert created["requester"]["email"] == "maya.patel@acme.test"

    # Employee can read their newly created ticket
    detail_res = client.get(f"/api/tickets/{created['id']}")
    assert detail_res.status_code == 200
    assert detail_res.json()["id"] == created["id"]

    # Employee cannot manage/update tickets (requires ticket:manage:all)
    patch_res = client.patch(
        f"/api/tickets/{created['id']}",
        json={"status": "RESOLVED", "resolution_notes": "Self-resolved"},
    )
    assert patch_res.status_code == 403


def test_it_admin_can_triage_assign_and_resolve_any_ticket(
    client: TestClient,
    db_session: Session,
) -> None:
    omar = db_session.scalar(select(User).where(User.email == "omar.farooq@acme.test"))
    assert omar is not None

    _login(client, "priya.nair@acme.test")

    # IT Admin sees all tickets
    list_res = client.get("/api/tickets")
    assert list_res.status_code == 200, list_res.text
    body = list_res.json()
    assert body["scope"] == "all"
    assert body["can_manage_all"] is True
    assert body["total"] >= 10

    # IT Admin can list assignees
    assignees_res = client.get("/api/tickets/assignees")
    assert assignees_res.status_code == 200
    assert len(assignees_res.json()["assignees"]) >= 5

    # IT Admin can assign and resolve Maya's ticket INC-1001
    inc_1001_id = acme_uuid("ticket", "INC-1001")
    patch_res = client.patch(
        f"/api/tickets/{inc_1001_id}",
        json={
            "status": "RESOLVED",
            "priority": "HIGH",
            "assignee_user_id": str(omar.id),
            "resolution_notes": "Replaced faulty USB-C dock firmware and cable.",
        },
    )
    assert patch_res.status_code == 200, patch_res.text
    updated = patch_res.json()
    assert updated["status"] == "RESOLVED"
    assert updated["priority"] == "HIGH"
    assert updated["assignee"]["email"] == "omar.farooq@acme.test"
    assert updated["resolution_notes"] == "Replaced faulty USB-C dock firmware and cable."

    # Audit event emitted for ticket update
    audit_row = db_session.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.event_type == "ticket.update",
            AuditEvent.resource_id == str(inc_1001_id),
        )
        .order_by(AuditEvent.occurred_at.desc())
    )
    assert audit_row is not None
    assert audit_row.outcome == "success"


def test_explicit_deny_override_blocks_ticket_read_and_create(
    client: TestClient,
    db_session: Session,
) -> None:
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    read_perm = db_session.scalar(select(Permission).where(Permission.code == "ticket:read:own"))
    create_perm = db_session.scalar(select(Permission).where(Permission.code == "ticket:create:own"))
    assert maya is not None and read_perm is not None and create_perm is not None

    db_session.add_all(
        [
            UserPermissionOverride(user_id=maya.id, permission_id=read_perm.id, effect="DENY"),
            UserPermissionOverride(user_id=maya.id, permission_id=create_perm.id, effect="DENY"),
        ]
    )
    db_session.flush()

    _login(client, "maya.patel@acme.test")
    assert client.get("/api/tickets").status_code == 403
    assert (
        client.post(
            "/api/tickets",
            json={
                "title": "Blocked ticket",
                "description": "Should be denied.",
                "category": "SOFTWARE",
                "priority": "LOW",
            },
        ).status_code
        == 403
    )


def test_access_request_submission_isolation_and_it_admin_approval(
    client: TestClient,
    db_session: Session,
) -> None:
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    assert maya is not None

    _login(client, "maya.patel@acme.test")

    # Employee sees only own access requests
    list_res = client.get("/api/tickets/access-requests")
    assert list_res.status_code == 200, list_res.text
    body = list_res.json()
    assert body["scope"] == "own"
    assert body["can_create_access_request"] is True
    assert body["can_approve_access_requests"] is False
    assert body["total"] >= 1
    for item in body["access_requests"]:
        assert item["requester"]["id"] == str(maya.id)

    # Employee cannot request scope=all
    assert client.get("/api/tickets/access-requests", params={"scope": "all"}).status_code == 403

    # Employee can submit a new simulated access request
    create_res = client.post(
        "/api/tickets/access-requests",
        json={
            "target_system": "Staging Kubernetes Read-Only",
            "requested_role": "Viewer",
            "justification": "Inspecting pod logs for integration test debugging.",
        },
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    assert created["request_number"].startswith("REQ-")
    assert created["status"] == "PENDING"
    assert created["requester"]["email"] == "maya.patel@acme.test"

    # Employee cannot approve or deny their own or others' access requests
    req_2001_id = acme_uuid("access_request", "REQ-2001")
    assert (
        client.post(
            f"/api/tickets/access-requests/{req_2001_id}/decision",
            json={"decision": "APPROVED", "decision_notes": "Self-approved"},
        ).status_code
        == 403
    )

    # IT Admin can view all access requests and approve/deny pending ones
    _login(client, "priya.nair@acme.test")
    admin_list = client.get("/api/tickets/access-requests")
    assert admin_list.status_code == 200
    admin_body = admin_list.json()
    assert admin_body["scope"] == "all"
    assert admin_body["can_approve_access_requests"] is True
    assert admin_body["total"] >= 6

    approve_res = client.post(
        f"/api/tickets/access-requests/{created['id']}/decision",
        json={"decision": "APPROVED", "decision_notes": "Approved for 30-day sprint."},
    )
    assert approve_res.status_code == 200, approve_res.text
    approved = approve_res.json()
    assert approved["status"] == "APPROVED"
    assert approved["approver"]["email"] == "priya.nair@acme.test"
    assert approved["decision_notes"] == "Approved for 30-day sprint."
    assert approved["decided_at"] is not None

    # Audit event emitted for approval
    audit_approve = db_session.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.event_type == "access_request.approved",
            AuditEvent.resource_id == created["id"],
        )
        .order_by(AuditEvent.occurred_at.desc())
    )
    assert audit_approve is not None
    assert audit_approve.outcome == "success"

    # Cannot re-decide an already decided access request
    redecide_res = client.post(
        f"/api/tickets/access-requests/{created['id']}/decision",
        json={"decision": "DENIED", "decision_notes": "Changed mind"},
    )
    assert redecide_res.status_code == 400

    # IT Admin can deny another pending request (REQ-2003) and emit access_request.denied
    req_2003_id = acme_uuid("access_request", "REQ-2003")
    deny_res = client.post(
        f"/api/tickets/access-requests/{req_2003_id}/decision",
        json={"decision": "DENIED", "decision_notes": "Use Finance monthly export instead."},
    )
    assert deny_res.status_code == 200
    assert deny_res.json()["status"] == "DENIED"

    audit_deny = db_session.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.event_type == "access_request.denied",
            AuditEvent.resource_id == str(req_2003_id),
        )
        .order_by(AuditEvent.occurred_at.desc())
    )
    assert audit_deny is not None
    assert audit_deny.outcome == "success"


def test_explicit_deny_override_blocks_access_request_create(
    client: TestClient,
    db_session: Session,
) -> None:
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    create_perm = db_session.scalar(
        select(Permission).where(Permission.code == "access_request:create:own")
    )
    assert maya is not None and create_perm is not None

    db_session.add(
        UserPermissionOverride(user_id=maya.id, permission_id=create_perm.id, effect="DENY")
    )
    db_session.flush()

    _login(client, "maya.patel@acme.test")
    assert client.get("/api/tickets/access-requests").status_code == 403
    assert (
        client.post(
            "/api/tickets/access-requests",
            json={
                "target_system": "GitHub Enterprise",
                "requested_role": "Maintainer",
                "justification": "Should be denied.",
            },
        ).status_code
        == 403
    )


def test_super_admin_can_manage_tickets_and_approve_access_requests(
    client: TestClient,
    db_session: Session,
) -> None:
    victor = db_session.scalar(select(User).where(User.email == "victor.hale@acme.test"))
    super_admin_role = db_session.scalar(select(Role).where(Role.name == "Super Admin"))
    assert victor is not None and super_admin_role is not None

    db_session.add(UserRole(user_id=victor.id, role_id=super_admin_role.id))
    db_session.flush()

    _login(client, "victor.hale@acme.test")

    tickets_res = client.get("/api/tickets")
    assert tickets_res.status_code == 200
    assert tickets_res.json()["scope"] == "all"
    assert tickets_res.json()["can_manage_all"] is True

    requests_res = client.get("/api/tickets/access-requests")
    assert requests_res.status_code == 200
    assert requests_res.json()["scope"] == "all"
    assert requests_res.json()["can_approve_access_requests"] is True
