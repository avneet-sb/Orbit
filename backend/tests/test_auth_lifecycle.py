from collections.abc import Generator

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import BUSINESS_JWT_AUDIENCE, decode_access_token, hash_password, verify_password
from app.db.models import AuditEvent, Department, Role, SessionRecord, User, UserRole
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


def test_register_creates_pending_user_hashes_password_and_audits(
    client: TestClient,
    db_session: Session,
) -> None:
    response = client.post(
        "/api/auth/register",
        json={
            "email": "alice.tester@acme.test",
            "full_name": "Alice Tester",
            "password": "StrongPassword123!",
        },
        headers={"X-Correlation-ID": "corr-reg-001"},
    )

    assert response.status_code == 201
    assert response.headers.get("X-Correlation-ID") == "corr-reg-001"
    body = response.json()
    assert body["email"] == "alice.tester@acme.test"
    assert body["full_name"] == "Alice Tester"
    assert body["status"] == "PENDING"
    assert body["roles"] == []

    user = db_session.scalar(select(User).where(User.email == "alice.tester@acme.test"))
    assert user is not None
    assert user.status == "PENDING"
    assert user.is_bootstrap_admin is False
    assert user.password_hash != "StrongPassword123!"
    assert verify_password("StrongPassword123!", user.password_hash)

    roles = db_session.scalars(select(UserRole).where(UserRole.user_id == user.id)).all()
    assert roles == []

    audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "auth.register",
            AuditEvent.authenticated_user_id == user.id,
        )
    )
    assert audit is not None
    assert audit.outcome == "success"
    assert audit.authorization_decision == "allow"
    assert audit.correlation_id == "corr-reg-001"


@pytest.mark.parametrize(
    "extra_fields",
    [
        {"role": "Super Admin"},
        {"roles": ["Super Admin"]},
        {"status": "ACTIVE"},
        {"is_bootstrap_admin": True},
        {"permissions": ["admin.user:manage:all"]},
    ],
)
def test_register_rejects_client_supplied_privilege_fields(
    client: TestClient,
    db_session: Session,
    extra_fields: dict,
) -> None:
    payload = {
        "email": "bob.escalate@acme.test",
        "full_name": "Bob Escalate",
        "password": "StrongPassword123!",
        **extra_fields,
    }
    response = client.post("/api/auth/register", json=payload)

    assert response.status_code == 422
    user = db_session.scalar(select(User).where(User.email == "bob.escalate@acme.test"))
    assert user is None


def _create_user_with_role(
    db_session: Session,
    *,
    email: str,
    full_name: str,
    password: str,
    status: str = "ACTIVE",
    role_name: str = "Employee",
    department_code: str = "ENG",
) -> User:
    dept = db_session.scalar(select(Department).where(Department.code == department_code))
    role = db_session.scalar(select(Role).where(Role.name == role_name))
    assert dept is not None
    assert role is not None
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        status=status,
        department_id=dept.id,
        is_bootstrap_admin=False,
    )
    db_session.add(user)
    db_session.flush()
    db_session.add(UserRole(user_id=user.id, role_id=role.id))
    db_session.flush()
    return user


def test_register_duplicate_email_returns_409_and_audits(
    client: TestClient,
    db_session: Session,
) -> None:
    _create_user_with_role(
        db_session,
        email="dup@acme.test",
        full_name="Dup User",
        password="StrongPassword123!",
    )

    response = client.post(
        "/api/auth/register",
        json={
            "email": "dup@acme.test",
            "full_name": "Dup Again",
            "password": "StrongPassword123!",
        },
        headers={"X-Correlation-ID": "corr-dup-001"},
    )
    assert response.status_code == 409

    audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "auth.register_denied",
            AuditEvent.resource_id == "dup@acme.test",
        )
    )
    assert audit is not None
    assert audit.outcome == "denied"
    assert audit.correlation_id == "corr-dup-001"


def test_pending_user_cannot_login_or_access_business_endpoints(
    client: TestClient,
    db_session: Session,
) -> None:
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "pending.user@acme.test",
            "full_name": "Pending User",
            "password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201

    login_res = client.post(
        "/api/auth/login",
        json={"email": "pending.user@acme.test", "password": "StrongPassword123!"},
        headers={"X-Correlation-ID": "corr-pend-001"},
    )
    assert login_res.status_code == 403
    assert login_res.json()["detail"]["code"] == "ACCOUNT_PENDING"
    assert get_settings().jwt_cookie_name not in login_res.cookies

    audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "auth.login_denied",
            AuditEvent.correlation_id == "corr-pend-001",
        )
    )
    assert audit is not None
    assert audit.outcome == "denied"

    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/business/overview").status_code == 401


def test_active_user_login_me_overview_and_logout_lifecycle(
    client: TestClient,
    db_session: Session,
) -> None:
    user = _create_user_with_role(
        db_session,
        email="active.emp@acme.test",
        full_name="Active Employee",
        password="StrongPassword123!",
        status="ACTIVE",
        role_name="Employee",
        department_code="ENG",
    )

    login_res = client.post(
        "/api/auth/login",
        json={"email": "active.emp@acme.test", "password": "StrongPassword123!"},
        headers={"X-Correlation-ID": "corr-login-001"},
    )
    assert login_res.status_code == 200
    cookie_name = get_settings().jwt_cookie_name
    token = login_res.cookies.get(cookie_name)
    assert token is not None

    claims = decode_access_token(token, audience=BUSINESS_JWT_AUDIENCE)
    assert claims["sub"] == str(user.id)
    assert claims["aud"] == BUSINESS_JWT_AUDIENCE
    session_id = login_res.json()["session_id"]
    assert claims["sid"] == session_id

    # Verify wrong audience is rejected
    with pytest.raises(jwt.InvalidAudienceError):
        decode_access_token(token, audience="orbit-developer")

    session_row = db_session.scalar(
        select(SessionRecord).where(SessionRecord.id == session_id)
    )
    assert session_row is not None
    assert session_row.revoked_at is None

    login_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "auth.login",
            AuditEvent.authenticated_user_id == user.id,
        )
    )
    assert login_audit is not None
    assert str(login_audit.session_id) == session_id
    assert login_audit.correlation_id == "corr-login-001"
    assert login_audit.effective_role == "Employee"

    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 200
    me_body = me_res.json()
    assert me_body["email"] == "active.emp@acme.test"
    assert me_body["status"] == "ACTIVE"
    assert me_body["roles"] == ["Employee"]
    assert me_body["department"]["code"] == "ENG"
    assert "agent.chat:use:own" in me_body["permissions"]

    overview_res = client.get("/api/business/overview")
    assert overview_res.status_code == 200
    assert overview_res.json()["organization"] == "Acme Technologies"
    assert len(overview_res.json()["modules"]) == 6

    logout_res = client.post(
        "/api/auth/logout",
        headers={"X-Correlation-ID": "corr-logout-001"},
    )
    assert logout_res.status_code == 200

    db_session.refresh(session_row)
    assert session_row.revoked_at is not None

    logout_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "auth.logout",
            AuditEvent.authenticated_user_id == user.id,
        )
    )
    assert logout_audit is not None
    assert str(logout_audit.session_id) == session_id
    assert logout_audit.correlation_id == "corr-logout-001"

    # Old token is rejected after logout even if re-sent directly
    client.cookies.set(cookie_name, token)
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/business/overview").status_code == 401


def test_login_failure_emits_audit_event(
    client: TestClient,
    db_session: Session,
) -> None:
    _create_user_with_role(
        db_session,
        email="badpass@acme.test",
        full_name="Bad Pass",
        password="StrongPassword123!",
    )

    res = client.post(
        "/api/auth/login",
        json={"email": "badpass@acme.test", "password": "WrongPassword!"},
        headers={"X-Correlation-ID": "corr-fail-001"},
    )
    assert res.status_code == 401

    audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "auth.login_failed",
            AuditEvent.correlation_id == "corr-fail-001",
        )
    )
    assert audit is not None
    assert audit.outcome == "failure"
    assert audit.authorization_decision == "deny"


def test_deactivated_user_immediately_rejected_even_with_valid_token(
    client: TestClient,
    db_session: Session,
) -> None:
    user = _create_user_with_role(
        db_session,
        email="deact@acme.test",
        full_name="Deactivated User",
        password="StrongPassword123!",
        status="ACTIVE",
        role_name="Employee",
    )

    login_res = client.post(
        "/api/auth/login",
        json={"email": "deact@acme.test", "password": "StrongPassword123!"},
    )
    assert login_res.status_code == 200
    assert client.get("/api/auth/me").status_code == 200

    # Deactivate user in DB while they still hold a valid cookie
    user.status = "DEACTIVATED"
    db_session.flush()

    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 403
    assert me_res.json()["detail"]["code"] == "ACCOUNT_DEACTIVATED"

    overview_res = client.get("/api/business/overview")
    assert overview_res.status_code == 403

    # Also cannot log in again
    relogin_res = client.post(
        "/api/auth/login",
        json={"email": "deact@acme.test", "password": "StrongPassword123!"},
    )
    assert relogin_res.status_code == 403
    assert relogin_res.json()["detail"]["code"] == "ACCOUNT_DEACTIVATED"
