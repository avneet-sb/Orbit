from collections.abc import Generator
from datetime import timedelta
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.auth.service import build_user_identity
from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import (
    AccessRequest,
    Approval,
    AuditEvent,
    Email,
    Permission,
    User,
    UserPermissionOverride,
)
from app.db.seed import seed_baseline_data
from app.db.session import get_db, utc_now
from app.main import app
from app.services.approvals import canonical_params_hash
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


@pytest.fixture()
def client_for_db(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def _login(client: TestClient, email: str) -> None:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": TESTER_PERSONA_PASSWORD},
    )
    assert res.status_code == 200, res.text


def test_approvals_table_exists(db_session: Session) -> None:
    tables = set(inspect(db_session.bind).get_table_names())
    assert "approvals" in tables


def test_send_email_and_request_access_create_pending_approvals_and_approve_executes(
    db_session: Session, client_for_db: TestClient
) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    marcus = _identity_for(db_session, "marcus.chen@acme.test")
    registry = get_tool_registry()

    draft = registry.execute(
        db_session,
        tool_id="draft_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={
            "recipient_user_id": str(marcus.id),
            "subject": "Approval Gate Check",
            "body": "Please confirm sending this email.",
        },
        correlation_id="corr-draft-1",
    )
    assert draft.status == "ALLOWED"
    assert draft.data is not None
    draft_id = draft.data["draft"]["id"]

    # Mock Ollama: orchestrator -> communication_agent -> send_email -> done
    fake_ollama = _mock_ollama(
        [
            {
                "model": "gemma4:12b-mlx",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "delegate_to_specialist",
                                "arguments": {
                                    "specialist_id": "communication_agent",
                                    "task": f"Send draft email {draft_id}",
                                },
                            }
                        }
                    ],
                },
            },
            {
                "model": "gemma4:12b-mlx",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "send_email",
                                "arguments": {"email_id": draft_id},
                            }
                        }
                    ],
                },
            },
            {
                "model": "gemma4:12b-mlx",
                "message": {
                    "role": "assistant",
                    "content": "Prepared email send request awaiting your approval.",
                },
            },
            {
                "model": "gemma4:12b-mlx",
                "message": {
                    "role": "assistant",
                    "content": "I have queued the email for your approval before sending.",
                },
            },
        ]
    )
    app.dependency_overrides[get_ollama_provider] = lambda: fake_ollama

    _login(client_for_db, "maya.patel@acme.test")
    conv_res = client_for_db.post("/api/conversations", json={"title": "Send Email Approval"})
    assert conv_res.status_code == 201
    conv_id = conv_res.json()["id"]

    chat_res = client_for_db.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "Please send my draft email to Marcus."},
    )
    assert chat_res.status_code == 200, chat_res.text
    chat_body = chat_res.json()
    assert len(chat_body["pending_approvals"]) == 1
    pending = chat_body["pending_approvals"][0]
    approval_id = pending["approval_id"]
    assert pending["tool_id"] == "send_email"
    assert pending["status"] == "PENDING"
    assert pending["material_params"]["subject"] == "Approval Gate Check"

    # Draft must still be DRAFT before approval
    email_row = db_session.get(Email, uuid.UUID(draft_id))
    assert email_row is not None
    assert email_row.status == "DRAFT"

    # List approvals via API
    list_res = client_for_db.get("/api/approvals", params={"status": "PENDING"})
    assert list_res.status_code == 200
    assert any(a["id"] == approval_id for a in list_res.json()["approvals"])

    # Approve and execute
    approve_res = client_for_db.post(f"/api/approvals/{approval_id}/approve")
    assert approve_res.status_code == 200, approve_res.text
    approved = approve_res.json()
    assert approved["status"] == "EXECUTED"
    assert approved["execution_id"] is not None
    assert approved["execution_result"]["email"]["status"] == "SENT"

    db_session.refresh(email_row)
    assert email_row.status == "SENT"


def test_single_use_and_reject_enforcement(
    db_session: Session, client_for_db: TestClient
) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    registry = get_tool_registry()

    res = registry.execute(
        db_session,
        tool_id="request_access",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "target_system": "GitHub Enterprise",
            "requested_role": "maintainer",
            "justification": "Need repo access for Q4 release",
        },
        correlation_id="corr-single-use-1",
    )
    assert res.status_code if hasattr(res, "status_code") else True
    assert res.status == "PENDING_APPROVAL"
    assert res.data is not None
    approval_id = res.data["approval_id"]

    _login(client_for_db, "maya.patel@acme.test")

    # First approve succeeds
    first = client_for_db.post(f"/api/approvals/{approval_id}/approve")
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "EXECUTED"

    # Replay approve fails with 409 Conflict (single-use)
    second = client_for_db.post(f"/api/approvals/{approval_id}/approve")
    assert second.status_code == 409

    # Rejecting an already executed approval also fails with 409
    reject_after = client_for_db.post(f"/api/approvals/{approval_id}/reject")
    assert reject_after.status_code == 409

    # Only 1 AccessRequest created
    requests = db_session.scalars(
        select(AccessRequest).where(
            AccessRequest.requester_user_id == maya.id,
            AccessRequest.target_system == "GitHub Enterprise",
        )
    ).all()
    assert len(requests) == 1

    # Now test explicit reject blocks subsequent approve
    res2 = registry.execute(
        db_session,
        tool_id="request_access",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "target_system": "AWS Console",
            "requested_role": "readonly",
            "justification": "Debugging",
        },
        correlation_id="corr-reject-1",
    )
    assert res2.status == "PENDING_APPROVAL"
    approval_id_2 = res2.data["approval_id"]  # type: ignore[index]

    rej = client_for_db.post(
        f"/api/approvals/{approval_id_2}/reject",
        json={"reason": "No longer needed"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "REJECTED"
    assert rej.json()["decision_reason"] == "No longer needed"

    approve_rejected = client_for_db.post(f"/api/approvals/{approval_id_2}/approve")
    assert approve_rejected.status_code == 409


def test_expiry_rejection(db_session: Session, client_for_db: TestClient) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    registry = get_tool_registry()

    res = registry.execute(
        db_session,
        tool_id="request_access",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "target_system": "Jira Admin",
            "requested_role": "admin",
            "justification": "Temporary",
        },
        correlation_id="corr-expiry-1",
    )
    assert res.status == "PENDING_APPROVAL"
    approval_id = uuid.UUID(res.data["approval_id"])  # type: ignore[index]

    approval = db_session.get(Approval, approval_id)
    assert approval is not None
    approval.expires_at = utc_now() - timedelta(minutes=1)
    db_session.commit()

    _login(client_for_db, "maya.patel@acme.test")
    approve_res = client_for_db.post(f"/api/approvals/{approval_id}/approve")
    assert approve_res.status_code == 409

    db_session.refresh(approval)
    assert approval.status == "EXPIRED"
    assert approval.execution_id is None


def test_parameter_tamper_rejection(db_session: Session, client_for_db: TestClient) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    registry = get_tool_registry()

    params = {
        "target_system": "Analytics",
        "requested_role": "viewer",
        "justification": "Read reports",
    }
    res = registry.execute(
        db_session,
        tool_id="request_access",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params=params,
        correlation_id="corr-tamper-1",
    )
    assert res.status == "PENDING_APPROVAL"
    approval_id = uuid.UUID(res.data["approval_id"])  # type: ignore[index]

    approval = db_session.get(Approval, approval_id)
    assert approval is not None
    assert approval.params_hash == canonical_params_hash(params)

    # Tamper with params_json without updating params_hash
    approval.params_json = {
        "target_system": "Analytics",
        "requested_role": "super_admin",
        "justification": "Escalated after approval creation",
    }
    db_session.commit()

    _login(client_for_db, "maya.patel@acme.test")
    approve_res = client_for_db.post(f"/api/approvals/{approval_id}/approve")
    assert approve_res.status_code == 409

    db_session.refresh(approval)
    assert approval.status == "FAILED"
    assert approval.execution_id is None

    tamper_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "approval.tamper_detected",
            AuditEvent.resource_id == str(approval_id),
        )
    )
    assert tamper_audit is not None


def test_authorization_recheck_and_cross_user_isolation(
    db_session: Session, client_for_db: TestClient
) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    _ = _identity_for(db_session, "marcus.chen@acme.test")
    registry = get_tool_registry()

    res = registry.execute(
        db_session,
        tool_id="request_access",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "target_system": "PagerDuty",
            "requested_role": "responder",
            "justification": "On-call rotation",
        },
        correlation_id="corr-authz-1",
    )
    assert res.status == "PENDING_APPROVAL"
    approval_id = res.data["approval_id"]  # type: ignore[index]

    # Cross-user isolation: Marcus cannot view, approve, or reject Maya's approval
    _login(client_for_db, "marcus.chen@acme.test")
    assert client_for_db.get(f"/api/approvals/{approval_id}").status_code == 403
    assert client_for_db.post(f"/api/approvals/{approval_id}/approve").status_code == 403
    assert client_for_db.post(f"/api/approvals/{approval_id}/reject").status_code == 403

    # Revoke Maya's access_request:create:own permission before she approves
    perm = db_session.scalar(select(Permission).where(Permission.code == "access_request:create:own"))
    assert perm is not None
    db_session.add(
        UserPermissionOverride(user_id=maya.id, permission_id=perm.id, effect="DENY")
    )
    db_session.commit()

    _login(client_for_db, "maya.patel@acme.test")
    approve_res = client_for_db.post(f"/api/approvals/{approval_id}/approve")
    assert approve_res.status_code == 403

    approval = db_session.get(Approval, uuid.UUID(approval_id))
    assert approval is not None
    assert approval.status == "FAILED"
    assert approval.execution_id is None


def test_target_resource_change_invalidates_send_email_approval(
    db_session: Session, client_for_db: TestClient
) -> None:
    maya = _identity_for(db_session, "maya.patel@acme.test")
    marcus = _identity_for(db_session, "marcus.chen@acme.test")
    registry = get_tool_registry()

    draft = registry.execute(
        db_session,
        tool_id="draft_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={
            "recipient_user_id": str(marcus.id),
            "subject": "Original Subject",
            "body": "Original safe body",
        },
        correlation_id="corr-draft-tamper-1",
    )
    assert draft.status == "ALLOWED"
    draft_id = draft.data["draft"]["id"]  # type: ignore[index]

    pending = registry.execute(
        db_session,
        tool_id="send_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={"email_id": draft_id},
        correlation_id="corr-send-tamper-1",
    )
    assert pending.status == "PENDING_APPROVAL"
    approval_id = pending.data["approval_id"]  # type: ignore[index]

    # Modify the draft email after the approval was created
    email_row = db_session.get(Email, uuid.UUID(draft_id))
    assert email_row is not None
    email_row.body = "Modified body after approval request!"
    db_session.commit()

    _login(client_for_db, "maya.patel@acme.test")
    approve_res = client_for_db.post(f"/api/approvals/{approval_id}/approve")
    assert approve_res.status_code == 409

    db_session.refresh(email_row)
    assert email_row.status == "DRAFT"
    approval = db_session.get(Approval, uuid.UUID(approval_id))
    assert approval is not None
    assert approval.status == "FAILED"
