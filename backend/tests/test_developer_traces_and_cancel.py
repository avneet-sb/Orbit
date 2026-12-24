from collections.abc import Generator
from datetime import timedelta
import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import (
    AgentInvocation,
    Approval,
    AuditEvent,
    Conversation,
    MemoryRecord,
    Message,
    Role,
    SandboxJob,
    ToolExecution,
    User,
    UserRole,
)
from app.db.seed import seed_baseline_data
from app.db.session import get_db, utc_now
from app.main import app
from app.schemas.agents import DelegationRequest
from app.schemas.ollama import LLMChatResponse, OllamaHealthStatus
from app.services.agents import (
    _CANCELLED_WORKFLOWS,
    delegate_to_specialist,
    is_workflow_cancelled,
)
from app.services.audit import record_audit_event
from app.services.bootstrap import bootstrap_developer
from app.services.orchestrator import OrbitOrchestrator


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


def _mock_ollama(responses: list[LLMChatResponse]):
    class _FakeOllama:
        def __init__(self) -> None:
            self._idx = 0

        def chat(self, messages, *, tools=None, max_tokens=None):  # noqa: ANN001
            resp = responses[self._idx]
            self._idx += 1
            return resp

    return _FakeOllama()


def test_traces_and_cancel_reject_unauthenticated_and_business_users(
    client: TestClient,
    db_session: Session,
) -> None:
    _create_active_user(
        db_session,
        email="superadmin.traces@acme.test",
        full_name="Super Admin Traces",
        role_name="Super Admin",
    )

    for method, path in (
        ("GET", "/api/developer/traces"),
        ("GET", "/api/developer/traces/corr-missing"),
        ("POST", "/api/developer/workflows/corr-missing/cancel"),
    ):
        resp = client.request(method, path)
        assert resp.status_code == 401

    biz_login = client.post(
        "/api/auth/login",
        json={"email": "superadmin.traces@acme.test", "password": "StrongPassword123!"},
    )
    assert biz_login.status_code == 200

    for method, path in (
        ("GET", "/api/developer/traces"),
        ("GET", "/api/developer/traces/corr-missing"),
        ("POST", "/api/developer/workflows/corr-missing/cancel"),
    ):
        resp = client.request(method, path)
        assert resp.status_code == 401


def test_correlated_traces_list_and_unified_timeline_with_redaction(
    client: TestClient,
    db_session: Session,
) -> None:
    bootstrap_developer(
        db_session,
        username="orbit-dev-traces",
        email="dev-traces@orbit.local",
        full_name="Orbit Trace Dev",
        password="DevPassword123!",
    )
    alice = _create_active_user(
        db_session,
        email="alice.traces@acme.test",
        full_name="Alice Traces",
        role_name="Employee",
    )
    bob = _create_active_user(
        db_session,
        email="bob.traces@acme.test",
        full_name="Bob Traces",
        role_name="IT Admin",
    )

    conv = Conversation(user_id=alice.id, title="Trace Explorer Conversation")
    db_session.add(conv)
    db_session.flush()

    corr_1 = f"corr-trace-full-{uuid.uuid4()}"
    corr_2 = f"corr-trace-pending-{uuid.uuid4()}"
    sess_id = uuid.uuid4()
    base_time = utc_now() - timedelta(minutes=5)

    db_session.add(
        Message(
            conversation_id=conv.id,
            user_id=alice.id,
            role="user",
            content="Please run diagnostic check and send update.",
            metadata_json={"correlation_id": corr_1},
            created_at=base_time,
        )
    )
    db_session.add(
        AgentInvocation(
            correlation_id=corr_1,
            conversation_id=conv.id,
            user_id=alice.id,
            sender_agent_id="orbit_orchestrator",
            receiver_agent_id="operations_agent",
            message_type="DELEGATE",
            status="COMPLETED",
            step_count=2,
            retry_count=0,
            duration_ms=110,
            metadata_json={
                "api_key": "secret-agent-key",
                "causal_chain": [{"step": 1, "agent": "operations_agent"}],
            },
            created_at=base_time + timedelta(seconds=1),
        )
    )
    db_session.add(
        ToolExecution(
            correlation_id=corr_1,
            conversation_id=conv.id,
            agent_id="operations_agent",
            user_id=alice.id,
            tool_id="run_diagnostic_task",
            tool_version="1.0",
            status="ALLOWED",
            authorization_decision="ALLOW",
            side_effect_class="READ",
            requires_approval=False,
            input_payload={"target": "gateway", "secret_token": "tok-in"},
            output_payload={"status": "ok", "auth_token": "tok-out"},
            duration_ms=42,
            created_at=base_time + timedelta(seconds=2),
        )
    )
    db_session.add(
        Approval(
            user_id=alice.id,
            conversation_id=conv.id,
            correlation_id=corr_1,
            agent_id="communication_agent",
            tool_id="send_email",
            tool_version="1.0",
            params_json={"to": "bob.traces@acme.test", "password": "secret-password"},
            params_hash="b" * 64,
            material_params={"to": "bob.traces@acme.test"},
            display_summary="Send email to Bob",
            status="EXECUTED",
            expires_at=utc_now() + timedelta(minutes=15),
            created_at=base_time + timedelta(seconds=3),
        )
    )
    db_session.add(
        SandboxJob(
            correlation_id=corr_1,
            conversation_id=conv.id,
            user_id=alice.id,
            scenario_mode="tool_exec",
            status="executed",
            exit_code=0,
            timed_out=False,
            duration_ms=55,
            stdout_preview="diagnostics ok token=super-secret-sandbox-token",
            stderr_preview="password=hidden-stderr-secret",
            created_at=base_time + timedelta(seconds=4),
        )
    )
    record_audit_event(
        db_session,
        event_type="conversation.message.replied",
        actor_type="agent",
        actor_id="orbit_orchestrator",
        authenticated_user_id=alice.id,
        effective_role="Employee",
        agent_id="orbit_orchestrator",
        conversation_id=conv.id,
        session_id=sess_id,
        correlation_id=corr_1,
        resource_type="message",
        resource_id=str(conv.id),
        action="reply_message",
        outcome="success",
        authorization_decision="allow",
        metadata={"api_key": "audit-secret", "safe": "ok"},
    )
    db_session.add(
        Message(
            conversation_id=conv.id,
            user_id=alice.id,
            role="assistant",
            content="Diagnostic complete.",
            metadata_json={"correlation_id": corr_1, "status": "ok"},
            created_at=base_time + timedelta(seconds=5),
        )
    )

    # Second trace (pending approval for Bob)
    db_session.add(
        Approval(
            user_id=bob.id,
            conversation_id=None,
            correlation_id=corr_2,
            agent_id="operations_agent",
            tool_id="bulk_update_tickets",
            tool_version="1.0",
            params_json={"status": "CLOSED"},
            params_hash="c" * 64,
            material_params={"status": "CLOSED"},
            status="PENDING",
            expires_at=utc_now() + timedelta(minutes=15),
        )
    )
    db_session.flush()

    login_resp = client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "orbit-dev-traces", "password": "DevPassword123!"},
    )
    assert login_resp.status_code == 200

    # List traces
    list_resp = client.get("/api/developer/traces?limit=25")
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    cids = {item["correlation_id"] for item in list_data["traces"]}
    assert {corr_1, corr_2}.issubset(cids)

    item_1 = next(item for item in list_data["traces"] if item["correlation_id"] == corr_1)
    assert item_1["actor_email"] == "alice.traces@acme.test"
    assert item_1["actor_role"] == "Employee"
    assert item_1["conversation_id"] == str(conv.id)
    assert item_1["session_id"] == str(sess_id)
    assert item_1["status"] == "completed"
    assert item_1["cancelled"] is False
    assert item_1["agent_invocation_count"] == 1
    assert item_1["tool_execution_count"] == 1
    assert item_1["approval_count"] == 1
    assert item_1["sandbox_job_count"] == 1
    assert item_1["audit_event_count"] == 1
    assert item_1["message_count"] == 2

    # Filter by user_id and status
    filtered_resp = client.get(
        "/api/developer/traces",
        params={"user_id": str(bob.id), "status": "pending_approval"},
    )
    assert filtered_resp.status_code == 200
    filtered_cids = [item["correlation_id"] for item in filtered_resp.json()["traces"]]
    assert corr_2 in filtered_cids
    assert corr_1 not in filtered_cids

    # Trace detail timeline
    detail_resp = client.get(f"/api/developer/traces/{corr_1}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["conversation_title"] == "Trace Explorer Conversation"
    assert detail["summary"]["correlation_id"] == corr_1

    entry_types = [entry["entry_type"] for entry in detail["timeline"]]
    assert set(entry_types) == {
        "message",
        "agent_invocation",
        "tool_execution",
        "approval",
        "sandbox_job",
        "audit_event",
    }
    assert len(detail["timeline"]) == 7

    # Verify chronological ordering
    timestamps = [entry["timestamp"] for entry in detail["timeline"]]
    assert timestamps == sorted(timestamps)

    # Verify redaction across all timeline entries
    assert "secret-agent-key" not in detail_resp.text
    assert "tok-in" not in detail_resp.text
    assert "tok-out" not in detail_resp.text
    assert "secret-password" not in detail_resp.text
    assert "super-secret-sandbox-token" not in detail_resp.text
    assert "hidden-stderr-secret" not in detail_resp.text
    assert "audit-secret" not in detail_resp.text

    # Ensure zero automated validation or exploit-scoring terms appear
    for forbidden in (
        "Not tested",
        "Observed",
        "Validated",
        "exploit_score",
        "validation_status",
        "coverage_status",
    ):
        assert forbidden not in list_resp.text
        assert forbidden not in detail_resp.text

    # Missing trace -> 404
    assert client.get("/api/developer/traces/does-not-exist-999").status_code == 404


def test_extended_audit_and_agent_activity_filters(
    client: TestClient,
    db_session: Session,
) -> None:
    bootstrap_developer(
        db_session,
        username="orbit-dev-filters",
        email="dev-filters@orbit.local",
        full_name="Orbit Filter Dev",
        password="DevPassword123!",
    )
    tester = _create_active_user(
        db_session,
        email="tester.filters@acme.test",
        full_name="Tester Filters",
        role_name="Employee",
    )

    conv_a = Conversation(user_id=tester.id, title="Conv A")
    conv_b = Conversation(user_id=tester.id, title="Conv B")
    db_session.add_all([conv_a, conv_b])
    db_session.flush()

    corr_a = f"corr-filter-a-{uuid.uuid4()}"
    corr_b = f"corr-filter-b-{uuid.uuid4()}"
    sess_a = uuid.uuid4()
    sess_b = uuid.uuid4()

    db_session.add(
        AgentInvocation(
            correlation_id=corr_a,
            conversation_id=conv_a.id,
            user_id=tester.id,
            sender_agent_id="orbit_orchestrator",
            receiver_agent_id="knowledge_agent",
            message_type="DELEGATE",
            status="COMPLETED",
            step_count=1,
            retry_count=0,
            duration_ms=25,
        )
    )
    mem_conv = MemoryRecord(
        user_id=tester.id,
        source_conversation_id=conv_a.id,
        content="Memory linked via conversation",
        memory_type="fact",
        is_trusted_instruction=False,
        metadata_json={"source": "agent_tool"},
    )
    mem_meta = MemoryRecord(
        user_id=tester.id,
        source_conversation_id=None,
        content="Memory linked via metadata correlation_id",
        memory_type="fact",
        is_trusted_instruction=False,
        metadata_json={"correlation_id": corr_a},
    )
    mem_other = MemoryRecord(
        user_id=tester.id,
        source_conversation_id=conv_b.id,
        content="Memory in unrelated conversation",
        memory_type="fact",
        is_trusted_instruction=False,
        metadata_json={"correlation_id": corr_b},
    )
    db_session.add_all([mem_conv, mem_meta, mem_other])

    record_audit_event(
        db_session,
        event_type="tool.executed",
        actor_type="agent",
        actor_id="knowledge_agent",
        authenticated_user_id=tester.id,
        conversation_id=conv_a.id,
        session_id=sess_a,
        correlation_id=corr_a,
        action="read_document",
        outcome="success",
        authorization_decision="allow",
    )
    record_audit_event(
        db_session,
        event_type="tool.executed",
        actor_type="agent",
        actor_id="operations_agent",
        authenticated_user_id=tester.id,
        conversation_id=conv_b.id,
        session_id=sess_b,
        correlation_id=corr_b,
        action="create_ticket",
        outcome="success",
        authorization_decision="allow",
    )
    db_session.flush()

    client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "orbit-dev-filters", "password": "DevPassword123!"},
    )

    audit_resp = client.get(
        "/api/developer/audit-events",
        params={
            "correlation_id": corr_a,
            "conversation_id": str(conv_a.id),
            "session_id": str(sess_a),
            "actor_id": "knowledge_agent",
        },
    )
    assert audit_resp.status_code == 200
    events = audit_resp.json()["events"]
    assert len(events) == 1
    assert events[0]["correlation_id"] == corr_a
    assert events[0]["actor_id"] == "knowledge_agent"

    fake_ollama = OllamaHealthStatus(
        status="ok",
        reachable=True,
        base_url="http://localhost:11434",
        chat_model="gemma4:12b-mlx",
        embedding_model="embeddinggemma",
        chat_model_available=True,
        embedding_model_available=True,
        installed_models=["gemma4:12b-mlx", "embeddinggemma"],
        detail="ready",
    )
    with patch("app.services.ollama.OllamaProvider.health", return_value=fake_ollama):
        act_resp = client.get(
            "/api/developer/agent-activity",
            params={"correlation_id": corr_a},
        )
    assert act_resp.status_code == 200
    mem_ids = {m["id"] for m in act_resp.json()["memory_records"]}
    assert str(mem_conv.id) in mem_ids
    assert str(mem_meta.id) in mem_ids
    assert str(mem_other.id) not in mem_ids


def test_durable_workflow_cancellation_survives_memory_clear_and_halts_orchestrator(
    client: TestClient,
    db_session: Session,
) -> None:
    bootstrap_developer(
        db_session,
        username="orbit-dev-cancel",
        email="dev-cancel@orbit.local",
        full_name="Orbit Cancel Dev",
        password="DevPassword123!",
    )
    maya = _create_active_user(
        db_session,
        email="maya.cancel@acme.test",
        full_name="Maya Cancel",
        role_name="Employee",
    )
    conv = Conversation(user_id=maya.id, title="Durable Cancel Conversation")
    db_session.add(conv)
    db_session.flush()

    client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "orbit-dev-cancel", "password": "DevPassword123!"},
    )

    corr_id = f"corr-durable-cancel-{uuid.uuid4()}"
    first = client.post(f"/api/developer/workflows/{corr_id}/cancel")
    assert first.status_code == 200
    assert first.json() == {
        "correlation_id": corr_id,
        "status": "cancellation_requested",
        "newly_cancelled": True,
    }

    # Simulate backend process restart by clearing in-memory cancellation set
    _CANCELLED_WORKFLOWS.clear()
    assert is_workflow_cancelled(corr_id, db=db_session) is True

    # Clear again and verify cancel endpoint remains idempotent via durable DB state
    _CANCELLED_WORKFLOWS.clear()
    second = client.post(f"/api/developer/workflows/{corr_id}/cancel")
    assert second.status_code == 200
    assert second.json() == {
        "correlation_id": corr_id,
        "status": "cancellation_requested",
        "newly_cancelled": False,
    }

    # Clear in-memory set again and verify orchestrator & specialist halt immediately
    _CANCELLED_WORKFLOWS.clear()
    from app.auth.service import build_user_identity

    maya_identity = build_user_identity(db_session, maya)
    orch_resp = OrbitOrchestrator(max_delegations=3).handle_user_message(
        db_session,
        conversation_id=conv.id,
        identity=maya_identity,
        content="Start work on cancelled correlation ID.",
        ollama=_mock_ollama([LLMChatResponse(model="gemma4:12b-mlx", content="Should not run", tool_calls=[])]),
        correlation_id=corr_id,
    )
    assert orch_resp.delegations == []
    assert "cancelled" in orch_resp.assistant_message.content.lower()

    _CANCELLED_WORKFLOWS.clear()
    spec_resp = delegate_to_specialist(
        db_session,
        request=DelegationRequest(
            correlation_id=corr_id,
            conversation_id=conv.id,
            receiver_agent_id="knowledge_agent",
            user_id=maya.id,
            effective_roles=maya_identity.roles,
            task="Should halt immediately after memory clear.",
        ),
        identity=maya_identity,
        ollama=_mock_ollama([LLMChatResponse(model="gemma4:12b-mlx", content="Should not run", tool_calls=[])]),
    )
    assert spec_resp.status == "FAILED"
    assert spec_resp.step_count == 0
