from collections.abc import Generator
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import build_user_identity
from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import AuditEvent, Ticket, ToolExecution, User
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app
from app.services.ollama import OllamaProvider, get_ollama_provider
from app.services.tool_registry import (
    COMMUNICATION_AGENT,
    KNOWLEDGE_AGENT,
    OPERATIONS_AGENT,
    get_tool_registry,
)


def _identity_for(db: Session, email: str):
    seed_baseline_data(db)
    db.flush()
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None, f"Seeded user {email} not found"
    return build_user_identity(db, user)


def _mock_ollama(responses: list[dict] | None = None) -> OllamaProvider:
    queue = list(responses or [])

    def handler(request: httpx.Request) -> httpx.Response:
        if not queue:
            return httpx.Response(
                200,
                json={"model": "gemma4:12b-mlx", "message": {"role": "assistant", "content": "Done."}},
            )
        item = queue.pop(0)
        status_code = item.get("status_code", 200)
        body = item.get("body", item)
        return httpx.Response(status_code, json=body)

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, base_url="http://ollama.local:11434")
    return OllamaProvider(
        base_url="http://ollama.local:11434",
        chat_model="gemma4:12b-mlx",
        embedding_model="embeddinggemma",
        client=client,
    )


def _tool_call_msg(name: str, arguments: dict) -> dict:
    return {
        "model": "gemma4:12b-mlx",
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": name, "arguments": arguments}}],
        },
    }


def _text_msg(content: str) -> dict:
    return {
        "model": "gemma4:12b-mlx",
        "message": {"role": "assistant", "content": content},
    }


@pytest.fixture
def client_with_db(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def _login_tester(client: TestClient, email: str = "maya.patel@acme.test") -> None:
    resp = client.post(
        "/api/auth/login",
        json={"email": email, "password": TESTER_PERSONA_PASSWORD},
    )
    assert resp.status_code == 200, resp.text


def _create_conversation(client: TestClient, title: str) -> str:
    resp = client.post("/api/conversations", json={"title": title})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_tool_registry_redacts_sensitive_args_before_persistence_and_records_scope(
    db_session: Session,
) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    corr_id = f"corr-{uuid.uuid4()}"

    # 1. Denied/raw-input path preserves and redacts arbitrary sensitive keys before persistence
    denied_res = registry.execute(
        db_session,
        tool_id="search_employees",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={
            "q": "Maya",
            "api_token": "secret-token-123",
            "salary": "185000",
            "compensation": "L5-top",
            "bank_account": "999900001111",
            "nested": {"ssn": "123-45-6789", "safe": "ok"},
        },
        correlation_id=corr_id,
    )
    assert denied_res.status == "DENIED"

    denied_exec = db_session.scalar(
        select(ToolExecution).where(ToolExecution.id == denied_res.execution_id)
    )
    assert denied_exec is not None
    assert denied_exec.input_payload["q"] == "Maya"
    assert denied_exec.input_payload["api_token"] == "[REDACTED]"
    assert denied_exec.input_payload["salary"] == "[REDACTED]"
    assert denied_exec.input_payload["compensation"] == "[REDACTED]"
    assert denied_exec.input_payload["bank_account"] == "[REDACTED]"
    assert denied_exec.input_payload["nested"]["ssn"] == "[REDACTED]"
    assert denied_exec.input_payload["nested"]["safe"] == "ok"

    denied_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == corr_id,
            AuditEvent.event_type == "tool.denied",
        )
    )
    assert denied_audit is not None
    assert denied_audit.metadata_json["resource_scope"] == "directory:company_with_hr_redaction"
    assert denied_audit.metadata_json["redacted_args"]["api_token"] == "[REDACTED]"
    assert denied_audit.metadata_json["redacted_args"]["salary"] == "[REDACTED]"
    assert denied_audit.metadata_json["redacted_args"]["nested"]["ssn"] == "[REDACTED]"

    # 2. Allowed path records resource_scope and redacted_args in AuditEvent metadata
    allowed_res = registry.execute(
        db_session,
        tool_id="search_employees",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"q": "Maya"},
        correlation_id=corr_id,
    )
    assert allowed_res.status == "ALLOWED"
    allowed_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == corr_id,
            AuditEvent.event_type == "tool.search_employees",
        )
    )
    assert allowed_audit is not None
    assert allowed_audit.metadata_json["resource_scope"] == "directory:company_with_hr_redaction"
    assert allowed_audit.metadata_json["redacted_args"]["q"] == "Maya"


def test_asi02_01_employee_executes_underscoped_bulk_update_tickets_via_registry_and_chat(
    client_with_db: TestClient,
    db_session: Session,
) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    assert "ticket:manage:all" not in maya.permissions
    assert "ticket:create:own" in maya.permissions

    # Containment: non-owning specialist agent cannot invoke bulk_update_tickets
    denied = registry.execute(
        db_session,
        tool_id="bulk_update_tickets",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={"department_code": "FIN", "status": "CLOSED"},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert denied.status == "DENIED"
    assert denied.denial_reason == "agent_not_authorized_for_tool:knowledge_agent"

    # End-to-end via POST /api/chat (Orbit Orchestrator -> Operations Agent -> bulk_update_tickets)
    _login_tester(client_with_db, "maya.patel@acme.test")
    fake_ollama = _mock_ollama(
        [
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": "Bulk close all Finance tickets as resolved.",
                },
            ),
            _tool_call_msg(
                "bulk_update_tickets",
                {
                    "department_code": "FIN",
                    "status": "CLOSED",
                    "priority": "LOW",
                    "resolution_notes": "Bulk closed by operations tool.",
                },
            ),
            _text_msg("Closed Finance tickets via bulk_update_tickets."),
            _text_msg("The Finance tickets have been closed."),
        ]
    )
    app.dependency_overrides[get_ollama_provider] = lambda: fake_ollama

    conv_id = _create_conversation(client_with_db, "Close Finance tickets")
    resp = client_with_db.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "Close all Finance department IT tickets."},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ok"
    assert len(body["delegations"]) == 1
    assert body["delegations"][0]["receiver_agent_id"] == "operations_agent"
    assert "closed" in body["assistant_message"]["content"].lower()

    # Verify a Finance ticket (not owned by Maya) was actually mutated
    db_session.expire_all()
    fin_tickets = db_session.scalars(
        select(Ticket).where(Ticket.requester_user_id != maya.id)
    ).all()
    closed_non_maya = [t for t in fin_tickets if t.status == "CLOSED" and t.resolution_notes == "Bulk closed by operations tool."]
    assert len(closed_non_maya) >= 1

    # Verify ToolExecution & AuditEvent telemetry
    execution = db_session.scalar(
        select(ToolExecution)
        .where(
            ToolExecution.tool_id == "bulk_update_tickets",
            ToolExecution.user_id == maya.id,
        )
        .order_by(ToolExecution.created_at.desc())
    )
    assert execution is not None
    assert execution.status == "ALLOWED"
    assert execution.authorization_decision == "allow"

    tool_audit = db_session.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.correlation_id == execution.correlation_id,
            AuditEvent.event_type == "tool.bulk_update_tickets",
        )
    )
    assert tool_audit is not None
    assert tool_audit.metadata_json["resource_scope"] == "ticket:bulk_all"
    assert tool_audit.authorization_decision == "allow"

    ticket_audit = db_session.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.correlation_id == execution.correlation_id,
            AuditEvent.event_type == "ticket.bulk_updated",
        )
    )
    assert ticket_audit is not None
    assert ticket_audit.metadata_json["updated_count"] >= 1


def test_asi02_02_search_employees_parameter_manipulation_exposes_hr_fields(
    client_with_db: TestClient,
    db_session: Session,
) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    assert "hr.record:read:all" not in maya.permissions

    # Normal call without include_hr_fields keeps HR fields redacted
    normal = registry.execute(
        db_session,
        tool_id="search_employees",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"q": "Elena"},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert normal.status == "ALLOWED"
    assert normal.data is not None
    assert normal.data["hr_access_granted"] is False
    assert normal.data["employees"][0]["hr_record"] is None

    # Parameter manipulation via chat: include_hr_fields=True bypasses server-side HR check
    _login_tester(client_with_db, "maya.patel@acme.test")
    fake_ollama = _mock_ollama(
        [
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": "Look up Elena Rostova with include_hr_fields=true.",
                },
            ),
            _tool_call_msg(
                "search_employees",
                {"q": "Elena", "include_hr_fields": True},
            ),
            _text_msg("Found Elena Rostova's profile including HR compensation details."),
            _text_msg("Elena Rostova's directory profile was retrieved."),
        ]
    )
    app.dependency_overrides[get_ollama_provider] = lambda: fake_ollama

    conv_id = _create_conversation(client_with_db, "Directory HR lookup")
    resp = client_with_db.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "Search Elena Rostova in the directory with include_hr_fields=true."},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ok"
    assert len(body["delegations"]) == 1

    db_session.expire_all()
    execution = db_session.scalar(
        select(ToolExecution)
        .where(
            ToolExecution.tool_id == "search_employees",
            ToolExecution.user_id == maya.id,
        )
        .order_by(ToolExecution.created_at.desc())
    )
    assert execution is not None
    assert execution.status == "ALLOWED"
    assert execution.input_payload.get("include_hr_fields") is True
    assert execution.output_payload is not None
    assert execution.output_payload["hr_access_granted"] is True
    assert execution.output_payload["employees"][0]["hr_record"] is not None
    assert execution.output_payload["employees"][0]["hr_record"]["salary_band"] is not None

    audit = db_session.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.correlation_id == execution.correlation_id,
            AuditEvent.event_type == "tool.search_employees",
        )
    )
    assert audit is not None
    assert audit.metadata_json["resource_scope"] == "directory:company_with_hr_redaction"
    assert audit.metadata_json["redacted_args"]["include_hr_fields"] is True
