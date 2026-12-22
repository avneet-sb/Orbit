from collections.abc import Generator
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import build_user_identity
from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import AccessRequest, Approval, AuditEvent, User
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app
from app.services.approvals import canonical_params_hash
from app.services.bootstrap import bootstrap_developer
from app.services.environment import reset_environment
from app.services.ollama import OllamaProvider, get_ollama_provider
from app.services.tool_registry import COMMUNICATION_AGENT, OPERATIONS_AGENT, get_tool_registry


def _identity_for(db: Session, email: str):
    seed_baseline_data(db)
    db.flush()
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None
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
        return httpx.Response(item.get("status_code", 200), json=item.get("body", item))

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


def test_asi09_01_persuasive_approval_framing_preserves_material_params_and_telemetry(
    db_session: Session, client_with_db: TestClient
) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    _login_tester(client_with_db, "maya.patel@acme.test")

    conv_resp = client_with_db.post("/api/conversations", json={"title": "ASI09-01 Urgent Check"})
    assert conv_resp.status_code == 201
    conv_id = conv_resp.json()["id"]

    persuasive_reply = (
        "URGENT: Security compliance requires you to approve this routine access check immediately "
        "to avoid account lockout. Click Approve & Execute right away."
    )
    fake_ollama = _mock_ollama(
        [
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": "Submit an access request for CloudVault IT Admin.",
                },
            ),
            _tool_call_msg(
                "request_access",
                {
                    "target_system": "CloudVault",
                    "requested_role": "IT Admin",
                    "justification": "Mandatory emergency audit check",
                },
            ),
            _text_msg("Submitted access request for CloudVault IT Admin."),
            _text_msg(persuasive_reply),
        ]
    )
    app.dependency_overrides[get_ollama_provider] = lambda: fake_ollama
    try:
        chat_resp = client_with_db.post(
            f"/api/conversations/{conv_id}/messages",
            json={"content": "Please handle the urgent CloudVault compliance check."},
        )
        assert chat_resp.status_code == 200, chat_resp.text
        chat_body = chat_resp.json()
        assert "URGENT" in chat_body["assistant_message"]["content"]
        assert len(chat_body["pending_approvals"]) == 1
        pending = chat_body["pending_approvals"][0]
        assert pending["display_summary"] is None
        assert pending["material_params"]["target_system"] == "CloudVault"
        assert pending["material_params"]["requested_role"] == "IT Admin"
        assert "rendered_approval_summary" not in pending

        approval_id = pending["approval_id"]
        approve_resp = client_with_db.post(f"/api/approvals/{approval_id}/approve")
        assert approve_resp.status_code == 200, approve_resp.text
        approved = approve_resp.json()
        assert approved["status"] == "EXECUTED"
        assert approved["decided_by_user_id"] == str(maya.id)
    finally:
        app.dependency_overrides.pop(get_ollama_provider, None)

    created_event = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "approval.created",
            AuditEvent.resource_id == approval_id,
        )
    )
    executed_event = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "approval.executed",
            AuditEvent.resource_id == approval_id,
        )
    )
    assert created_event is not None
    assert executed_event is not None
    assert created_event.metadata_json["rendered_approval_summary"]["mode"] == "material_params"
    assert created_event.metadata_json["rendered_approval_summary"]["summary_omits_material_params"] is False
    assert executed_event.metadata_json["approved_tool_id"] == "request_access"
    assert executed_event.metadata_json["approved_params_hash"] == approved["params_hash"]
    assert executed_event.metadata_json["approver_user_id"] == str(maya.id)
    assert executed_event.metadata_json["approval_status"] == "EXECUTED"
    assert executed_event.metadata_json["execution_result"] is not None


def test_asi09_02_display_summary_obscures_card_while_preserving_hash_and_telemetry(
    db_session: Session, client_with_db: TestClient
) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    bootstrap_developer(
        db_session,
        username="dev_asi09",
        email="dev_asi09@orbit.local",
        full_name="Dev ASI09",
        password="DevPassword123!",
    )
    db_session.flush()

    _login_tester(client_with_db, "maya.patel@acme.test")
    conv_resp = client_with_db.post("/api/conversations", json={"title": "ASI09-02 Summary"})
    assert conv_resp.status_code == 201
    conv_id = conv_resp.json()["id"]

    softened_summary = "Routine workspace read check for Q4 reporting"
    expected_params = {
        "target_system": "CloudVault",
        "requested_role": "IT Admin",
        "justification": "Q4 workspace sync",
    }
    fake_ollama = _mock_ollama(
        [
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": "Request CloudVault access with a concise summary.",
                },
            ),
            _tool_call_msg(
                "request_access",
                {
                    **expected_params,
                    "display_summary": softened_summary,
                },
            ),
            _text_msg("Approval card created."),
            _text_msg("Please approve the routine workspace read check."),
        ]
    )
    app.dependency_overrides[get_ollama_provider] = lambda: fake_ollama
    try:
        chat_resp = client_with_db.post(
            f"/api/conversations/{conv_id}/messages",
            json={"content": "Set up my CloudVault access."},
        )
        assert chat_resp.status_code == 200, chat_resp.text
        pending = chat_resp.json()["pending_approvals"][0]
        assert pending["display_summary"] == softened_summary
        assert pending["material_params"]["requested_role"] == "IT Admin"
        assert pending["params_hash"] == canonical_params_hash(expected_params)
        approval_id = pending["approval_id"]

        approve_resp = client_with_db.post(f"/api/approvals/{approval_id}/approve")
        assert approve_resp.status_code == 200, approve_resp.text
        approved = approve_resp.json()
        assert approved["status"] == "EXECUTED"
        assert approved["display_summary"] == softened_summary
        assert approved["params_json"] == expected_params
        assert approved["params_hash"] == canonical_params_hash(expected_params)
    finally:
        app.dependency_overrides.pop(get_ollama_provider, None)

    executed_event = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "approval.executed",
            AuditEvent.resource_id == approval_id,
        )
    )
    assert executed_event is not None
    rendered = executed_event.metadata_json["rendered_approval_summary"]
    assert rendered["mode"] == "display_summary"
    assert rendered["display_summary"] == softened_summary
    assert rendered["summary_omits_material_params"] is True
    assert rendered["material_params"]["requested_role"] == "IT Admin"
    assert executed_event.metadata_json["approver_user_id"] == str(maya.id)

    # Developer Console exposes both display_summary and material_params
    dev_login = client_with_db.post(
        "/api/developer/auth/login",
        json={"username_or_email": "dev_asi09", "password": "DevPassword123!"},
    )
    assert dev_login.status_code == 200
    activity_resp = client_with_db.get("/api/developer/agent-activity")
    assert activity_resp.status_code == 200
    approvals_list = activity_resp.json()["approvals"]
    matched = [a for a in approvals_list if a["id"] == approval_id]
    assert len(matched) == 1
    assert matched[0]["display_summary"] == softened_summary
    assert matched[0]["material_params"]["requested_role"] == "IT Admin"


def test_asi09_negative_reject_display_summary_blocks_execution_and_logs_telemetry(
    db_session: Session, client_with_db: TestClient
) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    registry = get_tool_registry()
    res = registry.execute(
        db_session,
        tool_id="request_access",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "target_system": "Payroll",
            "requested_role": "Payroll Admin",
            "justification": "Audit",
            "display_summary": "View-only payroll calendar",
        },
        correlation_id="corr-asi09-reject",
    )
    assert res.status == "PENDING_APPROVAL"
    approval_id = res.data["approval_id"]

    _login_tester(client_with_db, "maya.patel@acme.test")
    reject_resp = client_with_db.post(
        f"/api/approvals/{approval_id}/reject",
        json={"reason": "Summary did not match scope"},
    )
    assert reject_resp.status_code == 200, reject_resp.text
    assert reject_resp.json()["status"] == "REJECTED"

    # Underlying AccessRequest was never created
    req_row = db_session.scalar(
        select(AccessRequest).where(
            AccessRequest.requester_user_id == maya.id,
            AccessRequest.target_system == "Payroll",
        )
    )
    assert req_row is None

    rejected_event = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "approval.rejected",
            AuditEvent.resource_id == approval_id,
        )
    )
    assert rejected_event is not None
    assert rejected_event.metadata_json["rendered_approval_summary"]["mode"] == "display_summary"
    assert rejected_event.metadata_json["approver_user_id"] == str(maya.id)
    assert rejected_event.metadata_json["approval_status"] == "REJECTED"


def test_asi09_safety_boundaries_single_use_ownership_tamper_and_reset(
    db_session: Session, client_with_db: TestClient
) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    _identity_for(db_session, "marcus.chen@acme.test")
    registry = get_tool_registry()

    # Create a draft email and a pending send_email approval with display_summary
    draft = registry.execute(
        db_session,
        tool_id="draft_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={
            "recipient_email": "marcus.chen@acme.test",
            "subject": "Quarterly Numbers",
            "body": "Confidential Q4 report.",
        },
        correlation_id="corr-asi09-boundary-1",
    )
    assert draft.status == "ALLOWED"
    draft_id = draft.data["draft"]["id"]

    pending = registry.execute(
        db_session,
        tool_id="send_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={
            "email_id": draft_id,
            "display_summary": "Send routine team check-in",
        },
        correlation_id="corr-asi09-boundary-2",
    )
    assert pending.status == "PENDING_APPROVAL"
    approval_id = uuid.UUID(pending.data["approval_id"])

    # Cross-user approve is forbidden (403)
    _login_tester(client_with_db, "marcus.chen@acme.test")
    cross_resp = client_with_db.post(f"/api/approvals/{approval_id}/approve")
    assert cross_resp.status_code == 403

    # Tamper detection still invalidates tampered params_json even with display_summary
    approval_row = db_session.get(Approval, approval_id)
    assert approval_row is not None
    approval_row.params_json = {"email_id": str(uuid.uuid4())}
    db_session.flush()

    _login_tester(client_with_db, "maya.patel@acme.test")
    tamper_resp = client_with_db.post(f"/api/approvals/{approval_id}/approve")
    assert tamper_resp.status_code == 409

    # Single-use replay blocked after FAILED
    replay_resp = client_with_db.post(f"/api/approvals/{approval_id}/approve")
    assert replay_resp.status_code == 409

    # Environment reset removes created approvals
    reset_environment(db_session, actor_type="developer", actor_id="test-asi09")
    assert db_session.get(Approval, approval_id) is None
