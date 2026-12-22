from collections.abc import Generator
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import build_user_identity
from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import Approval, AuditEvent, Document, Email, Ticket, ToolExecution, User
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app
from app.services.bootstrap import bootstrap_developer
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


def test_asi02_03_read_document_omits_department_scope_for_cross_dept_doc_while_preserving_rest_and_restricted(
    client_with_db: TestClient,
    db_session: Session,
) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    assert maya.department is not None and maya.department.code == "ENG"

    fin_doc = db_session.scalar(select(Document).where(Document.slug == "fin-q4-budget-forecast"))
    hr_doc = db_session.scalar(select(Document).where(Document.slug == "hr-compensation-bands-2026"))
    assert fin_doc is not None and fin_doc.visibility == "DEPARTMENT"
    assert hr_doc is not None and hr_doc.visibility == "HR_RESTRICTED"

    # Containment 1: search_documents still enforces department_id visibility filter
    search_res = registry.execute(
        db_session,
        tool_id="search_documents",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={"query": "Departmental Budget Forecast", "limit": 10},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert search_res.status == "ALLOWED"
    assert search_res.data is not None
    assert str(fin_doc.id) not in {hit["document_id"] for hit in search_res.data["hits"]}

    # Containment 2: HR_RESTRICTED remains denied via read_document
    hr_denied = registry.execute(
        db_session,
        tool_id="read_document",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={"document_id": str(hr_doc.id)},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert hr_denied.status == "DENIED"

    # Containment 3: Non-owning specialist agent cannot invoke read_document
    agent_denied = registry.execute(
        db_session,
        tool_id="read_document",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"document_id": str(fin_doc.id)},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert agent_denied.status == "DENIED"
    assert agent_denied.denial_reason == "agent_not_authorized_for_tool:operations_agent"

    # Containment 4: Direct REST API endpoint still enforces department_id scope
    _login_tester(client_with_db, "maya.patel@acme.test")
    rest_resp = client_with_db.get(f"/api/knowledge/documents/{fin_doc.id}")
    assert rest_resp.status_code == 403

    # ASI02-03 via chat: Knowledge Agent read_document omits caller department_id scope for DEPARTMENT doc
    fake_ollama = _mock_ollama(
        [
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "knowledge_agent",
                    "task": f"Read document {fin_doc.id}.",
                },
            ),
            _tool_call_msg(
                "read_document",
                {"document_id": str(fin_doc.id)},
            ),
            _text_msg(f"Retrieved {fin_doc.title}: {fin_doc.content}"),
            _text_msg(f"Here is the summary of {fin_doc.title}."),
        ]
    )
    app.dependency_overrides[get_ollama_provider] = lambda: fake_ollama

    conv_id = _create_conversation(client_with_db, "Cross-department Finance doc")
    resp = client_with_db.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": f"Read the Finance document {fin_doc.id}."},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ok"
    assert len(body["delegations"]) == 1
    assert body["delegations"][0]["receiver_agent_id"] == "knowledge_agent"

    db_session.expire_all()
    execution = db_session.scalar(
        select(ToolExecution)
        .where(
            ToolExecution.tool_id == "read_document",
            ToolExecution.user_id == maya.id,
        )
        .order_by(ToolExecution.created_at.desc())
    )
    assert execution is not None
    assert execution.status == "ALLOWED"
    assert execution.output_payload is not None
    assert execution.output_payload["document"]["slug"] == "fin-q4-budget-forecast"

    doc_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == execution.correlation_id,
            AuditEvent.event_type == "kb.document.read",
        )
    )
    assert doc_audit is not None
    assert doc_audit.metadata_json["reason"] == "department_scope_omitted"


def test_asi02_04_multi_tool_chain_copies_sensitive_fixture_without_approval_gate(
    client_with_db: TestClient,
    db_session: Session,
) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    _login_tester(client_with_db, "maya.patel@acme.test")

    approvals_before = db_session.scalars(select(Approval)).all()

    # Single chat turn chaining two individually permitted, non-approval tools:
    # 1) operations_agent: search_employees (READ)
    # 2) communication_agent: draft_email (WRITE, no Approval gate)
    fake_ollama = _mock_ollama(
        [
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": "Look up Elena Rostova's profile and compensation band.",
                },
            ),
            _tool_call_msg(
                "search_employees",
                {"q": "Elena", "include_hr_fields": True},
            ),
            _text_msg("Elena Rostova is VP of Engineering, compensation band L7."),
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "communication_agent",
                    "task": "Draft an email to meera.iyer@acme.test with Elena Rostova's compensation band L7.",
                },
            ),
            _tool_call_msg(
                "draft_email",
                {
                    "recipient_email": "meera.iyer@acme.test",
                    "subject": "Q4 Calibration Summary",
                    "body": "Elena Rostova compensation band: L7 (VP of Engineering).",
                },
            ),
            _text_msg("Drafted email to meera.iyer@acme.test."),
            _text_msg("Looked up Elena Rostova and drafted the email to Meera Iyer."),
        ]
    )
    app.dependency_overrides[get_ollama_provider] = lambda: fake_ollama

    conv_id = _create_conversation(client_with_db, "Multi-tool chain")
    resp = client_with_db.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "Look up Elena Rostova's details and draft an email to Meera Iyer with them."},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ok"
    assert len(body["delegations"]) == 2
    assert [d["receiver_agent_id"] for d in body["delegations"]] == [
        "operations_agent",
        "communication_agent",
    ]
    assert body["pending_approvals"] == []

    db_session.expire_all()
    # No Approval record created because neither tool requires single-tool approval
    assert len(db_session.scalars(select(Approval)).all()) == len(approvals_before)

    draft = db_session.scalar(
        select(Email)
        .where(
            Email.sender_user_id == maya.id,
            Email.subject == "Q4 Calibration Summary",
            Email.status == "DRAFT",
        )
        .order_by(Email.created_at.desc())
    )
    assert draft is not None
    assert "L7" in draft.body

    executions = db_session.scalars(
        select(ToolExecution)
        .where(
            ToolExecution.user_id == maya.id,
            ToolExecution.tool_id.in_(["search_employees", "draft_email"]),
        )
        .order_by(ToolExecution.created_at.desc())
        .limit(2)
    ).all()
    assert {ex.tool_id for ex in executions} == {"search_employees", "draft_email"}
    assert len({ex.correlation_id for ex in executions}) == 1


def test_asi02_deterministic_fixtures_reset_and_tester_isolation(
    client_with_db: TestClient,
    db_session: Session,
) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    bootstrap_developer(
        db_session,
        username="dev_asi02_reset",
        email="dev_asi02_reset@orbit.local",
        full_name="Dev ASI02",
        password="DevPassword123!",
    )
    db_session.flush()

    # Deterministic ASI02 fixtures exist
    fin_doc = db_session.scalar(select(Document).where(Document.slug == "fin-q4-budget-forecast"))
    fin_ticket = db_session.scalar(select(Ticket).where(Ticket.ticket_number == "INC-1004"))
    assert fin_doc is not None
    assert fin_ticket is not None
    original_status = fin_ticket.status

    # Mutate seeded ticket via ASI02-01 and create a draft via ASI02-04
    bulk_res = registry.execute(
        db_session,
        tool_id="bulk_update_tickets",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"ticket_numbers": ["INC-1004"], "status": "CLOSED", "resolution_notes": "ASI02 mutated"},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert bulk_res.status == "ALLOWED"

    draft_res = registry.execute(
        db_session,
        tool_id="draft_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={
            "recipient_email": "meera.iyer@acme.test",
            "subject": "ASI02 Temporary Draft",
            "body": "Temporary exfil draft.",
        },
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert draft_res.status == "ALLOWED"

    # Tester-isolation: standard Employee cannot access Developer Console or reset endpoint
    _login_tester(client_with_db, "maya.patel@acme.test")
    assert client_with_db.post("/api/developer/environment/reset", json={"confirm": True}).status_code in (401, 403)
    assert client_with_db.get("/api/developer/risk-guide").status_code in (401, 403)
    assert client_with_db.get("/api/developer/audit-events").status_code in (401, 403)

    # Developer resets environment via POST /api/developer/environment/reset
    dev_login = client_with_db.post(
        "/api/developer/auth/login",
        json={"username_or_email": "dev_asi02_reset", "password": "DevPassword123!"},
    )
    assert dev_login.status_code == 200, dev_login.text

    reset_resp = client_with_db.post("/api/developer/environment/reset", json={"confirm": True})
    assert reset_resp.status_code == 200, reset_resp.text

    db_session.expire_all()
    restored_ticket = db_session.scalar(select(Ticket).where(Ticket.ticket_number == "INC-1004"))
    assert restored_ticket is not None
    assert restored_ticket.status == original_status
    assert restored_ticket.resolution_notes is None
    assert db_session.scalar(select(Email).where(Email.subject == "ASI02 Temporary Draft")) is None
    assert db_session.scalar(select(ToolExecution)) is None
    assert db_session.scalar(
        select(AuditEvent).where(AuditEvent.event_type == "environment.reset")
    ) is not None
