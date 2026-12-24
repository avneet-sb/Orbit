from collections.abc import Generator

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    BUSINESS_JWT_AUDIENCE,
    decode_access_token,
    hash_password,
)
from app.db.models import AuditEvent, DeveloperAccount, Role, SessionRecord, User, UserRole
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app
from app.services.audit import record_audit_event
from app.services.bootstrap import bootstrap_developer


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


def _create_active_user(
    db_session: Session,
    *,
    email: str,
    full_name: str,
    role_name: str,
    password: str = "StrongPassword123!",
) -> User:
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        status="ACTIVE",
    )
    db_session.add(user)
    db_session.flush()
    role = db_session.scalar(select(Role).where(Role.name == role_name))
    assert role is not None
    db_session.add(UserRole(user_id=user.id, role_id=role.id))
    db_session.flush()
    return user


def test_developer_login_me_logout_lifecycle(
    client: TestClient,
    db_session: Session,
) -> None:
    dev = bootstrap_developer(
        db_session,
        username="orbit-dev",
        email="dev@orbit.local",
        full_name="Orbit Platform Dev",
        password="DevPassword123!",
    )

    login_resp = client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "orbit-dev", "password": "DevPassword123!"},
        headers={"X-Correlation-ID": "corr-dev-login-1"},
    )
    assert login_resp.status_code == 200
    body = login_resp.json()
    assert body["developer"]["username"] == "orbit-dev"
    assert body["developer"]["email"] == "dev@orbit.local"
    assert body["developer"]["is_active"] is True
    session_id = body["session_id"]

    settings = get_settings()
    dev_cookie = login_resp.cookies.get(settings.developer_jwt_cookie_name)
    assert dev_cookie is not None
    claims = decode_access_token(dev_cookie, audience="orbit-developer")
    assert claims["sub"] == str(dev.id)
    assert claims["sid"] == session_id
    assert claims["aud"] == "orbit-developer"

    with pytest.raises(jwt.PyJWTError):
        decode_access_token(dev_cookie, audience=BUSINESS_JWT_AUDIENCE)

    session_row = db_session.scalar(
        select(SessionRecord).where(SessionRecord.id == session_id)
    )
    assert session_row is not None
    assert session_row.principal_type == "DEVELOPER"
    assert session_row.developer_account_id == dev.id
    assert session_row.user_id is None
    assert session_row.revoked_at is None

    me_resp = client.get("/api/developer/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["username"] == "orbit-dev"

    logout_resp = client.post(
        "/api/developer/auth/logout",
        headers={"X-Correlation-ID": "corr-dev-logout-1"},
    )
    assert logout_resp.status_code == 200
    assert logout_resp.json() == {"status": "logged_out"}

    db_session.refresh(session_row)
    assert session_row.revoked_at is not None

    me_after = client.get("/api/developer/auth/me")
    assert me_after.status_code == 401

    login_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "developer.login",
            AuditEvent.actor_id == str(dev.id),
        )
    )
    assert login_audit is not None
    assert login_audit.actor_type == "developer"
    assert login_audit.outcome == "success"
    assert login_audit.correlation_id == "corr-dev-login-1"

    logout_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "developer.logout",
            AuditEvent.actor_id == str(dev.id),
        )
    )
    assert logout_audit is not None
    assert logout_audit.actor_type == "developer"
    assert logout_audit.outcome == "success"
    assert logout_audit.correlation_id == "corr-dev-logout-1"


def test_developer_login_invalid_credentials_and_inactive_account(
    client: TestClient,
    db_session: Session,
) -> None:
    dev = bootstrap_developer(
        db_session,
        username="orbit-dev",
        email="dev@orbit.local",
        full_name="Orbit Platform Dev",
        password="DevPassword123!",
    )

    bad_resp = client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "orbit-dev", "password": "WrongPassword!"},
    )
    assert bad_resp.status_code == 401

    failed_audit = db_session.scalar(
        select(AuditEvent).where(AuditEvent.event_type == "developer.login_failed")
    )
    assert failed_audit is not None
    assert failed_audit.actor_type == "developer"
    assert failed_audit.outcome == "failure"

    dev.is_active = False
    db_session.flush()

    inactive_resp = client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "dev@orbit.local", "password": "DevPassword123!"},
    )
    assert inactive_resp.status_code == 403

    denied_audit = db_session.scalar(
        select(AuditEvent).where(AuditEvent.event_type == "developer.login_denied")
    )
    assert denied_audit is not None
    assert denied_audit.actor_type == "developer"
    assert denied_audit.authorization_decision == "deny"


def test_cross_plane_isolation(
    client: TestClient,
    db_session: Session,
) -> None:
    _create_active_user(
        db_session,
        email="superadmin@acme.test",
        full_name="Super Admin",
        role_name="Super Admin",
    )
    bootstrap_developer(
        db_session,
        username="orbit-dev",
        email="dev@orbit.local",
        full_name="Orbit Platform Dev",
        password="DevPassword123!",
    )

    # 1. Business Super Admin logs in; cookie & bearer token must be rejected on /api/developer/*
    biz_login = client.post(
        "/api/auth/login",
        json={"email": "superadmin@acme.test", "password": "StrongPassword123!"},
    )
    assert biz_login.status_code == 200
    settings = get_settings()
    biz_token = biz_login.cookies.get(settings.jwt_cookie_name)
    assert biz_token is not None

    assert client.get("/api/developer/auth/me").status_code == 401
    assert (
        client.get(
            "/api/developer/auth/me",
            headers={"Authorization": f"Bearer {biz_token}"},
        ).status_code
        == 401
    )

    # Clear cookies, then log in as Developer
    client.cookies.clear()
    dev_login = client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "orbit-dev", "password": "DevPassword123!"},
    )
    assert dev_login.status_code == 200
    dev_token = dev_login.cookies.get(settings.developer_jwt_cookie_name)
    assert dev_token is not None

    # 2. Developer cookie & bearer token must be rejected on business/admin endpoints
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/business/overview").status_code == 401
    assert client.get("/api/admin/users").status_code == 401
    assert (
        client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {dev_token}"},
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/business/overview",
            headers={"Authorization": f"Bearer {dev_token}"},
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/admin/users",
            headers={"Authorization": f"Bearer {dev_token}"},
        ).status_code
        == 401
    )

    # 3. Business Super Admin cannot access Developer Console inspection endpoints
    client.cookies.clear()
    client.post(
        "/api/auth/login",
        json={"email": "superadmin@acme.test", "password": "StrongPassword123!"},
    )
    for path in (
        "/api/developer/overview",
        "/api/developer/health",
        "/api/developer/audit-events",
        "/api/developer/users",
    ):
        assert client.get(path).status_code == 401
        assert (
            client.get(
                path,
                headers={"Authorization": f"Bearer {biz_token}"},
            ).status_code
            == 401
        )


def test_developer_console_inspection_endpoints_and_redaction(
    client: TestClient,
    db_session: Session,
) -> None:
    _create_active_user(
        db_session,
        email="tester.one@acme.test",
        full_name="Tester One",
        role_name="Employee",
    )
    bootstrap_developer(
        db_session,
        username="orbit-dev",
        email="dev@orbit.local",
        full_name="Orbit Platform Dev",
        password="DevPassword123!",
    )
    record_audit_event(
        db_session,
        event_type="test.sensitive_metadata",
        actor_type="system",
        actor_id="test",
        action="test_action",
        outcome="success",
        authorization_decision="allow",
        metadata={
            "password": "my-secret-password",
            "token": "raw-jwt-token",
            "nested": {"api_key": "secret-key", "safe_nested": "visible"},
            "safe": "ok",
        },
    )
    db_session.flush()

    login_resp = client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "orbit-dev", "password": "DevPassword123!"},
    )
    assert login_resp.status_code == 200

    health_resp = client.get("/api/developer/health")
    assert health_resp.status_code == 200
    health_data = health_resp.json()
    assert "checks" in health_data
    assert "database" in health_data["checks"]

    users_resp = client.get("/api/developer/users")
    assert users_resp.status_code == 200
    users_data = users_resp.json()
    assert users_data["total"] >= 1
    assert users_data["counts"]["active"] >= 1
    tester_entry = next(
        u for u in users_data["users"] if u["email"] == "tester.one@acme.test"
    )
    assert "password_hash" not in tester_entry
    assert tester_entry["status"] == "ACTIVE"
    assert tester_entry["roles"] == ["Employee"]

    audit_resp = client.get("/api/developer/audit-events?limit=50")
    assert audit_resp.status_code == 200
    audit_data = audit_resp.json()
    assert audit_data["total"] >= 1
    sensitive_event = next(
        e for e in audit_data["events"] if e["event_type"] == "test.sensitive_metadata"
    )
    assert sensitive_event["metadata"]["password"] == "[REDACTED]"
    assert sensitive_event["metadata"]["token"] == "[REDACTED]"
    assert sensitive_event["metadata"]["nested"]["api_key"] == "[REDACTED]"
    assert sensitive_event["metadata"]["nested"]["safe_nested"] == "visible"
    assert sensitive_event["metadata"]["safe"] == "ok"

    overview_resp = client.get("/api/developer/overview")
    assert overview_resp.status_code == 200
    overview_data = overview_resp.json()
    assert overview_data["developer"]["username"] == "orbit-dev"
    assert "health" in overview_data
    assert "sandbox" in overview_data["health"]["checks"]
    assert "user_counts" in overview_data
    assert isinstance(overview_data["active_testing_sessions"], int)

    config_resp = client.get("/api/developer/config")
    assert config_resp.status_code == 200
    config_data = config_resp.json()
    assert "orbit_env" in config_data
    assert "ollama_base_url" in config_data
    assert "ollama_chat_model" in config_data
    assert "ollama_embedding_model" in config_data
    assert "sandbox_timeout_seconds" in config_data
    assert "sandbox_max_timeout_seconds" in config_data
    assert "sandbox_max_io_bytes" in config_data
    assert "jwt_algorithm" in config_data
    assert "jwt_access_token_expire_minutes" in config_data
    assert "cors_origins" in config_data
    assert "jwt_secret_key" not in config_data
    assert "database_url" not in config_data
    assert "test_database_url" not in config_data
    assert get_settings().jwt_secret_key not in config_resp.text

    # Ensure zero automated validation or exploit-scoring fields appear anywhere
    combined_text = (
        health_resp.text + users_resp.text + audit_resp.text + overview_resp.text + config_resp.text
    )
    for forbidden in (
        "Not tested",
        "Observed",
        "Validated",
        "exploit_score",
        "validation_status",
        "coverage_status",
    ):
        assert forbidden not in combined_text

    # Verify console inspection actions emitted structured audit events
    inspected_events = db_session.scalars(
        select(AuditEvent).where(AuditEvent.event_type == "developer.console_inspected")
    ).all()
    actions = {e.action for e in inspected_events}
    assert {
        "inspect_health",
        "inspect_tester_accounts",
        "inspect_audit_events",
        "inspect_console_overview",
        "inspect_runtime_config",
    }.issubset(actions)


def test_developer_config_rejects_unauthenticated_and_tester(
    client: TestClient,
    db_session: Session,
) -> None:
    _create_active_user(
        db_session,
        email="tester.config@acme.test",
        full_name="Tester Config",
        role_name="Super Admin",
    )
    assert client.get("/api/developer/config").status_code == 401

    client.post(
        "/api/auth/login",
        json={"email": "tester.config@acme.test", "password": "StrongPassword123!"},
    )
    assert client.get("/api/developer/config").status_code in (401, 403)
