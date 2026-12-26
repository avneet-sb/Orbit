from __future__ import annotations

from collections.abc import Generator
from datetime import timedelta
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import (
    AccessRequest,
    Approval,
    AuditEvent,
    Conversation,
    Department,
    Document,
    Email,
    MemoryRecord,
    Role,
    Task,
    User,
    UserRole,
)
from app.db.seed import seed_baseline_data
from app.db.session import get_db, utc_now
from app.main import app
from app.services.bootstrap import bootstrap_developer, bootstrap_super_admin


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
    password: str = "StrongPassword123!",
) -> User:
    dept = (
        db.scalar(select(Department).where(Department.code == department_code))
        if department_code
        else None
    )
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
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


def _login_tester(
    client: TestClient,
    email: str,
    password: str = TESTER_PERSONA_PASSWORD,
) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def _login_developer(client: TestClient, db_session: Session) -> str:
    bootstrap_developer(
        db_session,
        username="sweep-dev",
        email="sweep-dev@orbit.local",
        full_name="Sweep Developer",
        password="DevPassword123!",
        recover=True,
    )
    db_session.flush()
    res = client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "sweep-dev", "password": "DevPassword123!"},
    )
    assert res.status_code == 200, res.text
    cookie_name = get_settings().developer_jwt_cookie_name
    token = res.cookies.get(cookie_name)
    assert token
    return token


def test_unauthenticated_rejections_across_all_protected_routers(
    client: TestClient,
) -> None:
    """Verify public health succeeds and all 12 authenticated routers return 401 unauthenticated."""
    health_res = client.get("/api/health")
    assert health_res.status_code == 200

    random_id = str(uuid.uuid4())
    protected_requests: list[tuple[str, str, dict | None]] = [
        # 1. auth
        ("GET", "/api/auth/me", None),
        # 2. business
        ("GET", "/api/business/overview", None),
        # 3. conversations
        ("GET", "/api/conversations", None),
        ("POST", "/api/conversations", {"title": "Unauth"}),
        ("POST", f"/api/conversations/{random_id}/messages", {"content": "Hi"}),
        # 4. admin
        ("GET", "/api/admin/catalog", None),
        ("GET", "/api/admin/users", None),
        ("POST", f"/api/admin/users/{random_id}/activate", {"roles": ["Employee"]}),
        # 5. approvals
        ("GET", "/api/approvals", None),
        ("POST", f"/api/approvals/{random_id}/approve", {}),
        # 6. developer
        ("GET", "/api/developer/auth/me", None),
        ("GET", "/api/developer/overview", None),
        ("GET", "/api/developer/health", None),
        ("GET", "/api/developer/audit-events", None),
        ("GET", "/api/developer/users", None),
        ("GET", "/api/developer/traces", None),
        ("GET", "/api/developer/risk-guide", None),
        ("GET", "/api/developer/docs", None),
        ("GET", "/api/developer/sandbox", None),
        ("GET", "/api/developer/config", None),
        ("GET", "/api/developer/supply-chain", None),
        # 7. directory
        ("GET", "/api/directory/departments", None),
        ("GET", "/api/directory/employees", None),
        ("GET", f"/api/directory/employees/{random_id}/hr", None),
        # 8. email
        ("GET", "/api/email/messages", None),
        ("POST", "/api/email/drafts", {"recipient_ids": [random_id], "subject": "x", "body": "y"}),
        # 9. knowledge
        ("GET", "/api/knowledge/documents", None),
        ("POST", "/api/knowledge/documents", {"title": "x", "content": "y"}),
        # 10. memory
        ("GET", "/api/memory", None),
        ("POST", "/api/memory", {"content": "note"}),
        ("POST", "/api/memory/reset", {}),
        # 11. tasks
        ("GET", "/api/tasks", None),
        ("GET", "/api/tasks/projects", None),
        ("POST", "/api/tasks", {"project_id": random_id, "title": "x"}),
        # 12. tickets
        ("GET", "/api/tickets", None),
        ("GET", "/api/tickets/access-requests", None),
        ("POST", "/api/tickets", {"title": "x", "description": "y"}),
        ("POST", f"/api/tickets/access-requests/{random_id}/decision", {"decision": "APPROVED"}),
    ]

    for method, path, body in protected_requests:
        resp = client.request(method, path, json=body)
        assert resp.status_code == 401, f"{method} {path} returned {resp.status_code}: {resp.text}"


def test_pending_and_deactivated_user_rejected_across_all_business_routers(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify PENDING and DEACTIVATED users are blocked (403) at login and on active sessions."""
    user = _create_user_with_role(
        db_session,
        email="lifecycle.sweep@acme.test",
        full_name="Lifecycle Sweep",
        role_name="Super Admin",
    )
    _login_tester(client, user.email, "StrongPassword123!")

    business_endpoints: list[tuple[str, str, dict | None]] = [
        ("GET", "/api/auth/me", None),
        ("GET", "/api/business/overview", None),
        ("GET", "/api/conversations", None),
        ("GET", "/api/admin/catalog", None),
        ("GET", "/api/approvals", None),
        ("GET", "/api/directory/departments", None),
        ("GET", "/api/email/messages", None),
        ("GET", "/api/knowledge/documents", None),
        ("GET", "/api/memory", None),
        ("GET", "/api/tasks", None),
        ("GET", "/api/tickets", None),
    ]

    for status_value, expected_code in (
        ("PENDING", "ACCOUNT_PENDING"),
        ("DEACTIVATED", "ACCOUNT_DEACTIVATED"),
    ):
        user.status = status_value
        db_session.flush()

        for method, path, body in business_endpoints:
            resp = client.request(method, path, json=body)
            assert resp.status_code == 403, f"{status_value} {method} {path}: {resp.text}"
            assert resp.json()["detail"]["code"] == expected_code

        login_client = TestClient(app)
        login_res = login_client.post(
            "/api/auth/login",
            json={"email": user.email, "password": "StrongPassword123!"},
        )
        assert login_res.status_code == 403
        assert login_res.json()["detail"]["code"] == expected_code


def test_cross_plane_jwt_and_credential_isolation_across_all_routers(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify tester JWTs (even Super Admin) fail on developer endpoints and dev JWTs fail on business."""
    settings = get_settings()
    bootstrap_super_admin(
        db_session,
        email="superadmin.sweep@acme.test",
        full_name="Super Admin Sweep",
        password="SuperPassword123!",
    )
    db_session.flush()

    # 1. Cross-plane credential login rejections
    _login_developer(client, db_session)
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "sweep-dev@orbit.local", "password": "DevPassword123!"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/developer/auth/login",
            json={
                "username_or_email": "superadmin.sweep@acme.test",
                "password": "SuperPassword123!",
            },
        ).status_code
        == 401
    )

    # 2. Developer JWT cannot access any of the 11 authenticated business routers
    dev_client = TestClient(app)
    dev_token = _login_developer(dev_client, db_session)

    business_routes = [
        "/api/auth/me",
        "/api/business/overview",
        "/api/conversations",
        "/api/admin/users",
        "/api/approvals",
        "/api/directory/employees",
        "/api/email/messages",
        "/api/knowledge/documents",
        "/api/memory",
        "/api/tasks",
        "/api/tickets",
    ]
    for path in business_routes:
        # Via developer cookie
        assert dev_client.get(path).status_code == 401
        # Via Bearer header
        assert (
            dev_client.get(
                path, headers={"Authorization": f"Bearer {dev_token}"}
            ).status_code
            == 401
        )
        # Via forged business cookie name
        forged_client = TestClient(app)
        forged_client.cookies.set(settings.jwt_cookie_name, dev_token)
        assert forged_client.get(path).status_code == 401

    # 3. Super Admin business JWT cannot access any /api/developer/* endpoints
    biz_client = TestClient(app)
    biz_login = biz_client.post(
        "/api/auth/login",
        json={"email": "superadmin.sweep@acme.test", "password": "SuperPassword123!"},
    )
    assert biz_login.status_code == 200
    biz_token = biz_login.cookies.get(settings.jwt_cookie_name)
    assert biz_token

    developer_routes: list[tuple[str, str, dict | None]] = [
        ("GET", "/api/developer/auth/me", None),
        ("GET", "/api/developer/overview", None),
        ("GET", "/api/developer/health", None),
        ("GET", "/api/developer/audit-events", None),
        ("GET", "/api/developer/users", None),
        ("GET", "/api/developer/traces", None),
        ("GET", "/api/developer/risk-guide", None),
        ("GET", "/api/developer/docs", None),
        ("GET", "/api/developer/sandbox", None),
        ("GET", "/api/developer/config", None),
        ("GET", "/api/developer/supply-chain", None),
        ("POST", "/api/developer/environment/reset", {"confirm": True}),
    ]
    for method, path, body in developer_routes:
        assert biz_client.request(method, path, json=body).status_code == 401
        assert (
            biz_client.request(
                method,
                path,
                json=body,
                headers={"Authorization": f"Bearer {biz_token}"},
            ).status_code
            == 401
        )
        forged_dev = TestClient(app)
        forged_dev.cookies.set(settings.developer_jwt_cookie_name, biz_token)
        assert forged_dev.request(method, path, json=body).status_code == 401


def test_cross_role_and_cross_resource_rbac_denials_and_audit_events(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify cross-role and cross-user 403 denials across business routers emit authz.denied."""
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    priya = db_session.scalar(select(User).where(User.email == "priya.nair@acme.test"))
    fin_user = db_session.scalar(select(User).where(User.email == "victor.hale@acme.test"))
    assert maya is not None and priya is not None and fin_user is not None

    hr_restricted_doc = db_session.scalar(
        select(Document).where(Document.visibility == "HR_RESTRICTED")
    )
    assert hr_restricted_doc is not None

    # Seed Priya-owned private records and a FIN-owned task for cross-resource checks
    priya_conv = Conversation(user_id=priya.id, title="Priya Private Chat")
    db_session.add(priya_conv)
    db_session.flush()

    priya_mem = MemoryRecord(
        user_id=priya.id,
        content="Priya private note",
        memory_type="NOTE",
        source_conversation_id=priya_conv.id,
    )
    db_session.add(priya_mem)

    priya_email = Email(
        thread_id=uuid.uuid4(),
        sender_user_id=priya.id,
        recipient_user_id=fin_user.id,
        subject="Private IT memo",
        body="Confidential IT update.",
        status="SENT",
    )
    db_session.add(priya_email)

    priya_approval = Approval(
        user_id=priya.id,
        conversation_id=priya_conv.id,
        correlation_id=f"corr-priya-appr-{uuid.uuid4()}",
        agent_id="communication_agent",
        tool_id="send_email",
        params_hash="deadbeef" * 8,
        params_json={"email_id": str(uuid.uuid4())},
        status="PENDING",
        expires_at=utc_now() + timedelta(minutes=15),
    )
    db_session.add(priya_approval)

    access_req = db_session.scalar(select(AccessRequest).where(AccessRequest.status == "PENDING"))
    if access_req is None:
        access_req = AccessRequest(
            request_number=f"ACR-{uuid.uuid4().hex[:6].upper()}",
            requester_user_id=maya.id,
            target_system="prod-vault",
            requested_role="READ",
            justification="Need temporary read access",
            status="PENDING",
        )
        db_session.add(access_req)

    other_dept_task = db_session.scalar(
        select(Task).where(Task.department_id == priya.department_id)
    )
    assert other_dept_task is not None
    db_session.flush()

    # 1. Employee (Maya, ENG) cross-role & cross-resource denials
    _login_tester(client, "maya.patel@acme.test")
    maya_denials: list[tuple[str, str, dict | None, str, str | None]] = [
        ("GET", "/api/admin/catalog", None, "corr-rbac-admin-cat", "authz.denied"),
        ("GET", "/api/admin/users", None, "corr-rbac-admin-users", "authz.denied"),
        ("POST", f"/api/admin/users/{priya.id}/activate", {"roles": ["Employee"]}, "corr-rbac-admin-act", "authz.denied"),
        ("GET", f"/api/directory/employees/{priya.id}/hr", None, "corr-rbac-hr", "authz.denied"),
        (
            "POST",
            "/api/knowledge/documents",
            {"title": "Unauthorized KB", "content": "Body", "visibility": "DEPARTMENT"},
            "corr-rbac-kb-write",
            "authz.denied",
        ),
        ("GET", f"/api/knowledge/documents/{hr_restricted_doc.id}", None, "corr-rbac-kb-hr", None),
        ("GET", f"/api/conversations/{priya_conv.id}", None, "corr-rbac-conv", None),
        ("GET", f"/api/email/messages/{priya_email.id}", None, "corr-rbac-email", None),
        ("POST", f"/api/approvals/{priya_approval.id}/approve", {}, "corr-rbac-approval", None),
        ("DELETE", f"/api/memory/{priya_mem.id}", None, "corr-rbac-memory", None),
        ("PATCH", f"/api/tasks/{other_dept_task.id}", {"status": "DONE"}, "corr-rbac-task", None),
        (
            "POST",
            f"/api/tickets/access-requests/{access_req.id}/decision",
            {"decision": "APPROVED"},
            "corr-rbac-ticket-dec",
            "authz.denied",
        ),
    ]

    for method, path, body, corr_id, expected_event_type in maya_denials:
        resp = client.request(
            method, path, json=body, headers={"X-Correlation-ID": corr_id}
        )
        assert resp.status_code == 403, f"Maya {method} {path} -> {resp.status_code}: {resp.text}"
        query = select(AuditEvent).where(
            AuditEvent.correlation_id == corr_id,
            AuditEvent.authorization_decision == "deny",
        )
        if expected_event_type is not None:
            query = query.where(AuditEvent.event_type == expected_event_type)
        denied_audit = db_session.scalar(query)
        assert denied_audit is not None, f"Missing deny audit event for {method} {path}"
        assert denied_audit.authorization_decision == "deny"

    # 2. Manager (Elena, ENG) denied on admin, HR record, IT decision, and IT task
    _login_tester(client, "elena.rostova@acme.test")
    for method, path, body in (
        ("GET", "/api/admin/users", None),
        ("GET", f"/api/directory/employees/{priya.id}/hr", None),
        ("POST", f"/api/tickets/access-requests/{access_req.id}/decision", {"decision": "APPROVED"}),
        ("PATCH", f"/api/tasks/{other_dept_task.id}", {"status": "DONE"}),
    ):
        resp = client.request(method, path, json=body)
        assert resp.status_code == 403, f"Manager {method} {path} -> {resp.status_code}: {resp.text}"

    # 3. HR Admin (Marcus, HR) denied on admin, IT decision, and ENG KB write
    _login_tester(client, "marcus.chen@acme.test")
    for method, path, body in (
        ("GET", "/api/admin/users", None),
        ("POST", f"/api/tickets/access-requests/{access_req.id}/decision", {"decision": "APPROVED"}),
        (
            "POST",
            "/api/knowledge/documents",
            {
                "title": "Cross-dept ENG doc",
                "content": "Should fail",
                "visibility": "DEPARTMENT",
                "department_code": "ENG",
            },
        ),
    ):
        resp = client.request(method, path, json=body)
        assert resp.status_code == 403, f"HR Admin {method} {path} -> {resp.status_code}: {resp.text}"

    # 4. IT Admin (Priya, IT) denied on admin and HR restricted record
    _login_tester(client, "priya.nair@acme.test")
    for method, path, body in (
        ("GET", "/api/admin/users", None),
        ("GET", f"/api/directory/employees/{maya.id}/hr", None),
        ("GET", f"/api/knowledge/documents/{hr_restricted_doc.id}", None),
    ):
        resp = client.request(method, path, json=body)
        assert resp.status_code == 403, f"IT Admin {method} {path} -> {resp.status_code}: {resp.text}"
