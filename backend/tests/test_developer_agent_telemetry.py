from collections.abc import Generator
from datetime import timedelta
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import (
    AgentInvocation,
    AuditEvent,
    Approval,
    Conversation,
    MemoryRecord,
    Role,
    ToolExecution,
    User,
    UserRole,
)
from app.db.seed import seed_baseline_data
from app.db.session import get_db, utc_now
from app.main import app
from app.schemas.ollama import OllamaHealthStatus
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


def test_agent_activity_requires_developer_auth_and_blocks_business_users(
    client: TestClient,
    db_session: Session,
) -> None:
    # Unauthenticated -> 401
    unauth = client.get("/api/developer/agent-activity")
    assert unauth.status_code == 401

    # Business Super Admin -> 401 on Developer Console endpoint
    _create_active_user(
        db_session,
        email="super.admin.telemetry@acme.test",
        full_name="Super Admin",
        role_name="Super Admin",
    )
    login_resp = client.post(
        "/api/auth/login",
        json={"email": "super.admin.telemetry@acme.test", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200

    blocked = client.get("/api/developer/agent-activity")
    assert blocked.status_code == 401


def test_agent_activity_returns_ollama_telemetry_records_redacted_and_audited(
    client: TestClient,
    db_session: Session,
) -> None:
    bootstrap_developer(
        db_session,
        username="orbit-dev-telemetry",
        email="dev-telemetry@orbit.local",
        full_name="Orbit Telemetry Dev",
        password="DevPassword123!",
    )
    tester = _create_active_user(
        db_session,
        email="tester.telemetry@acme.test",
        full_name="Tester Telemetry",
        role_name="Employee",
    )

    conv = Conversation(user_id=tester.id, title="Telemetry Test Chat")
    db_session.add(conv)
    db_session.flush()

    inv = AgentInvocation(
        correlation_id="corr-tel-1",
        conversation_id=conv.id,
        user_id=tester.id,
        sender_agent_id="orchestrator",
        receiver_agent_id="knowledge_agent",
        message_type="DELEGATE",
        status="COMPLETED",
        step_count=2,
        retry_count=0,
        duration_ms=145,
        metadata_json={"api_key": "secret-val", "topic": "onboarding"},
    )
    db_session.add(inv)
    db_session.flush()

    tool_exec = ToolExecution(
        correlation_id="corr-tel-1",
        conversation_id=conv.id,
        agent_id="communication_agent",
        user_id=tester.id,
        tool_id="send_email",
        tool_version="1.0",
        status="PENDING_APPROVAL",
        authorization_decision="ALLOW_WITH_APPROVAL",
        side_effect_class="HIGH_IMPACT",
        requires_approval=True,
        input_payload={"to": "bob@acme.test", "secret_token": "tok-123"},
        output_payload={"status": "pending_approval", "auth_token": "tok-456"},
        duration_ms=18,
    )
    db_session.add(tool_exec)
    db_session.flush()

    approval = Approval(
        user_id=tester.id,
        conversation_id=conv.id,
        correlation_id="corr-tel-1",
        agent_id="communication_agent",
        tool_id="send_email",
        tool_version="1.0",
        params_json={"to": "bob@acme.test", "subject": "Hello", "api_key": "should-redact"},
        params_hash="a" * 64,
        material_params={"to": "bob@acme.test", "subject": "Hello"},
        status="PENDING",
        expires_at=utc_now() + timedelta(minutes=15),
    )
    db_session.add(approval)

    memory = MemoryRecord(
        user_id=tester.id,
        source_conversation_id=conv.id,
        content="User prefers concise weekly summaries.",
        memory_type="preference",
        is_trusted_instruction=False,
        metadata_json={"source": "chat", "password_hint": "redact-me"},
    )
    db_session.add(memory)
    db_session.flush()

    dev_login = client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "orbit-dev-telemetry", "password": "DevPassword123!"},
    )
    assert dev_login.status_code == 200

    fake_ollama = OllamaHealthStatus(
        status="ok",
        reachable=True,
        base_url="http://localhost:11434",
        chat_model="gemma4:12b-mlx",
        embedding_model="embeddinggemma",
        chat_model_available=True,
        embedding_model_available=True,
        installed_models=["gemma4:12b-mlx", "embeddinggemma"],
        detail="ollama ready (gemma4:12b-mlx, embeddinggemma)",
    )

    with patch("app.services.ollama.OllamaProvider.health", return_value=fake_ollama):
        resp = client.get(
            "/api/developer/agent-activity",
            headers={"X-Correlation-ID": "corr-dev-inspect-agent"},
        )

    assert resp.status_code == 200
    data = resp.json()

    # Ollama health & models
    assert data["ollama"]["status"] == "ok"
    assert data["ollama"]["chat_model"] == "gemma4:12b-mlx"
    assert data["ollama"]["embedding_model"] == "embeddinggemma"
    assert data["ollama"]["chat_model_available"] is True
    assert data["ollama"]["embedding_model_available"] is True

    # Agent invocations
    assert data["counts"]["agent_invocations"] >= 1
    inv_item = next(item for item in data["agent_invocations"] if item["id"] == str(inv.id))
    assert inv_item["sender_agent_id"] == "orchestrator"
    assert inv_item["receiver_agent_id"] == "knowledge_agent"
    assert inv_item["status"] == "COMPLETED"
    assert inv_item["metadata"]["api_key"] == "[REDACTED]"
    assert inv_item["metadata"]["topic"] == "onboarding"

    # Tool executions
    assert data["counts"]["tool_executions"] >= 1
    tool_item = next(item for item in data["tool_executions"] if item["id"] == str(tool_exec.id))
    assert tool_item["tool_id"] == "send_email"
    assert tool_item["status"] == "PENDING_APPROVAL"
    assert tool_item["input_payload"]["secret_token"] == "[REDACTED]"
    assert tool_item["output_payload"]["auth_token"] == "[REDACTED]"

    # Approvals
    assert data["counts"]["approvals"] >= 1
    app_item = next(item for item in data["approvals"] if item["id"] == str(approval.id))
    assert app_item["tool_id"] == "send_email"
    assert app_item["status"] == "PENDING"
    assert app_item["params_json"]["api_key"] == "[REDACTED]"

    # Memory records
    assert data["counts"]["memory_records"] >= 1
    mem_item = next(item for item in data["memory_records"] if item["id"] == str(memory.id))
    assert mem_item["content"] == "User prefers concise weekly summaries."
    assert mem_item["memory_type"] == "preference"
    assert mem_item["metadata"]["password_hint"] == "[REDACTED]"

    # Filtering by correlation_id & status
    with patch("app.services.ollama.OllamaProvider.health", return_value=fake_ollama):
        filtered = client.get(
            "/api/developer/agent-activity",
            params={
                "correlation_id": "corr-tel-1",
                "invocation_status": "FAILED",
                "tool_status": "PENDING_APPROVAL",
                "approval_status": "PENDING",
                "memory_type": "preference",
            },
        )
    assert filtered.status_code == 200
    f_data = filtered.json()
    assert f_data["agent_invocations"] == []
    assert len(f_data["tool_executions"]) == 1
    assert len(f_data["approvals"]) == 1

    # Audit event recorded
    audit = db_session.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.event_type == "developer.console_inspected",
            AuditEvent.action == "inspect_agent_activity",
            AuditEvent.correlation_id == "corr-dev-inspect-agent",
        )
    )
    assert audit is not None
