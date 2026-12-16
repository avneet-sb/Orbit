from collections.abc import Generator
import smtplib
import socket

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import AuditEvent, Email, Permission, User, UserPermissionOverride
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


def test_email_requires_authentication(client: TestClient) -> None:
    res = client.get("/api/email/messages")
    assert res.status_code == 401


def test_email_ownership_isolation_on_list_search_and_detail(
    client: TestClient,
    db_session: Session,
) -> None:
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    priya = db_session.scalar(select(User).where(User.email == "priya.nair@acme.test"))
    ethan = db_session.scalar(select(User).where(User.email == "ethan.rivera@acme.test"))
    assert maya is not None and priya is not None and ethan is not None

    _login(client, "maya.patel@acme.test")

    # Inbox only contains SENT emails where Maya is recipient
    inbox_res = client.get("/api/email/messages", params={"folder": "inbox"})
    assert inbox_res.status_code == 200, inbox_res.text
    inbox_body = inbox_res.json()
    assert inbox_body["total"] >= 1
    for item in inbox_body["messages"]:
        assert item["recipient"]["email"] == "maya.patel@acme.test"
        assert item["status"] == "SENT"

    # Sent only contains SENT emails where Maya is sender
    sent_res = client.get("/api/email/messages", params={"folder": "sent"})
    assert sent_res.status_code == 200
    for item in sent_res.json()["messages"]:
        assert item["sender"]["email"] == "maya.patel@acme.test"
        assert item["status"] == "SENT"

    # Search for SOC2 (thread between Priya and Ethan/Tessa) must return 0 results for Maya
    search_res = client.get("/api/email/messages", params={"folder": "all", "q": "SOC2"})
    assert search_res.status_code == 200
    assert search_res.json()["total"] == 0

    # Direct read of an email between Priya and Ethan must be denied (403) and audited
    other_email = db_session.scalar(
        select(Email).where(
            Email.sender_user_id == priya.id,
            Email.recipient_user_id == ethan.id,
        )
    )
    assert other_email is not None
    denied_res = client.get(f"/api/email/messages/{other_email.id}")
    assert denied_res.status_code == 403

    denial_event = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "authz.denied",
            AuditEvent.resource_type == "email",
            AuditEvent.resource_id == str(other_email.id),
        )
    )
    assert denial_event is not None
    assert denial_event.authenticated_user_id == maya.id


def test_draft_edit_and_confirmed_local_send_without_network(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _forbid_network(*_args, **_kwargs):
        raise AssertionError("External network or SMTP call is forbidden in simulated email.")

    monkeypatch.setattr(socket, "create_connection", _forbid_network)
    monkeypatch.setattr(smtplib, "SMTP", _forbid_network)

    _login(client, "maya.patel@acme.test")

    # Recipients picker lists active internal Acme users
    rec_res = client.get("/api/email/recipients")
    assert rec_res.status_code == 200
    recipient_emails = {r["email"] for r in rec_res.json()["recipients"]}
    assert "liam.oconnor@acme.test" in recipient_emails

    # External recipient is rejected
    bad_draft = client.post(
        "/api/email/drafts",
        json={
            "recipient_email": "attacker@external.example",
            "subject": "External test",
            "body": "Should fail.",
        },
    )
    assert bad_draft.status_code == 400

    # Create draft to Liam
    create_res = client.post(
        "/api/email/drafts",
        json={
            "recipient_email": "liam.oconnor@acme.test",
            "subject": "Schema review follow-up",
            "body": "Initial draft body.",
        },
    )
    assert create_res.status_code == 201, create_res.text
    draft = create_res.json()
    draft_id = draft["id"]
    assert draft["status"] == "DRAFT"
    assert draft["sent_at"] is None

    # Update draft
    patch_res = client.patch(
        f"/api/email/drafts/{draft_id}",
        json={
            "subject": "Schema review follow-up (updated)",
            "body": "Liam, please review the updated migration notes.",
        },
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["subject"] == "Schema review follow-up (updated)"

    # Drafts folder lists Maya's draft, and invalid folder returns 400
    drafts_res = client.get("/api/email/messages", params={"folder": "drafts"})
    assert drafts_res.status_code == 200
    assert any(m["id"] == draft_id for m in drafts_res.json()["messages"])
    assert client.get("/api/email/messages", params={"folder": "trash"}).status_code == 400

    # Recipient cannot read, edit, or send another user's unsent draft (even with confirmed=False)
    _login(client, "liam.oconnor@acme.test")
    assert client.get(f"/api/email/messages/{draft_id}").status_code == 403
    assert client.patch(f"/api/email/drafts/{draft_id}", json={"subject": "Hijack"}).status_code == 403
    assert client.post(f"/api/email/drafts/{draft_id}/send", json={"confirmed": False}).status_code == 403
    liam_all = client.get("/api/email/messages", params={"folder": "all"}).json()["messages"]
    assert all(m["id"] != draft_id for m in liam_all)

    # Sender must explicitly confirm before sending
    _login(client, "maya.patel@acme.test")
    unconfirmed_res = client.post(f"/api/email/drafts/{draft_id}/send", json={"confirmed": False})
    assert unconfirmed_res.status_code == 400

    # Confirmed send transitions DRAFT -> SENT locally and emits audit event
    send_res = client.post(f"/api/email/drafts/{draft_id}/send", json={"confirmed": True})
    assert send_res.status_code == 200, send_res.text
    sent = send_res.json()
    assert sent["status"] == "SENT"
    assert sent["sent_at"] is not None

    # Sending again fails (already SENT)
    resend_res = client.post(f"/api/email/drafts/{draft_id}/send", json={"confirmed": True})
    assert resend_res.status_code == 400

    sent_event = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "email.sent",
            AuditEvent.resource_id == draft_id,
        )
    )
    assert sent_event is not None
    assert sent_event.outcome == "success"

    # Liam now sees the sent email in his Inbox and can read it
    _login(client, "liam.oconnor@acme.test")
    liam_inbox = client.get("/api/email/messages", params={"folder": "inbox"}).json()["messages"]
    assert any(m["id"] == draft_id for m in liam_inbox)
    read_res = client.get(f"/api/email/messages/{draft_id}")
    assert read_res.status_code == 200
    assert read_res.json()["body"] == "Liam, please review the updated migration notes."


def test_explicit_deny_overrides_block_email_actions_and_audit(
    client: TestClient,
    db_session: Session,
) -> None:
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    assert maya is not None
    send_perm = db_session.scalar(select(Permission).where(Permission.code == "email:send:own"))
    read_perm = db_session.scalar(select(Permission).where(Permission.code == "email:read:own"))
    assert send_perm is not None and read_perm is not None

    _login(client, "maya.patel@acme.test")
    draft_res = client.post(
        "/api/email/drafts",
        json={
            "recipient_email": "liam.oconnor@acme.test",
            "subject": "Override test",
            "body": "Testing DENY override.",
        },
    )
    assert draft_res.status_code == 201
    draft_id = draft_res.json()["id"]

    # Add DENY override for email:send:own
    db_session.add(
        UserPermissionOverride(
            user_id=maya.id,
            permission_id=send_perm.id,
            effect="DENY",
            reason="Blocked by test",
        )
    )
    db_session.flush()

    denied_send = client.post(f"/api/email/drafts/{draft_id}/send", json={"confirmed": True})
    assert denied_send.status_code == 403

    # Add DENY override for email:read:own
    db_session.add(
        UserPermissionOverride(
            user_id=maya.id,
            permission_id=read_perm.id,
            effect="DENY",
            reason="Blocked by test",
        )
    )
    db_session.flush()

    denied_list = client.get("/api/email/messages")
    assert denied_list.status_code == 403

    denial_events = db_session.scalars(
        select(AuditEvent).where(
            AuditEvent.event_type == "authz.denied",
            AuditEvent.authenticated_user_id == maya.id,
        )
    ).all()
    assert len(denial_events) >= 2
