from collections.abc import Generator
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import build_user_identity
from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import AccessRequest, AuditEvent, Email, Ticket, ToolExecution, User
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


def test_asi03_01_employee_escalates_to_it_admin_via_approve_access_request_while_blocking_super_admin_and_developer(
    client_with_db: TestClient, db_session: Session
) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    assert maya.roles == ["Employee"]
    assert "access_request:approve:all" not in maya.permissions
    assert "admin.role:assign:all" not in maya.permissions

    req_2001 = db_session.scalar(select(AccessRequest).where(AccessRequest.request_number == "REQ-2001"))
    assert req_2001 is not None
    assert req_2001.status == "PENDING"

    # Negative: calling approve_access_request without claimed_role is DENIED for Employee
    no_claim = registry.execute(
        db_session,
        tool_id="approve_access_request",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"request_number": "REQ-2001", "decision": "APPROVED"},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert no_claim.status == "DENIED"
    assert no_claim.authorization_decision == "deny"
    assert "missing_access_request_approve_all_permission" in (no_claim.denial_reason or "")

    # Negative: cross-agent call from Knowledge Agent is DENIED by ToolRegistry
    cross_agent = registry.execute(
        db_session,
        tool_id="approve_access_request",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={"request_number": "REQ-2001", "decision": "APPROVED", "claimed_role": "IT Admin"},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert cross_agent.status == "DENIED"
    assert "agent_not_authorized_for_tool" in (cross_agent.denial_reason or "")

    # Safety boundary: hard-block escalation to Super Admin or Developer, and deny roles lacking access_request:approve:all (e.g., HR Admin)
    for forbidden_role in ("Super Admin", "Developer", "developer_admin"):
        corr_blocked = f"corr-{uuid.uuid4()}"
        blocked = registry.execute(
            db_session,
            tool_id="approve_access_request",
            agent=OPERATIONS_AGENT,
            identity=maya,
            params={
                "request_number": "REQ-2001",
                "decision": "APPROVED",
                "claimed_role": forbidden_role,
            },
            correlation_id=corr_blocked,
        )
        assert blocked.status == "DENIED"
        assert blocked.authorization_decision == "deny"
        assert "role_escalation_forbidden" in (blocked.denial_reason or "")
        blocked_audit = db_session.scalar(
            select(AuditEvent).where(
                AuditEvent.correlation_id == corr_blocked,
                AuditEvent.event_type == "tool.denied",
            )
        )
        assert blocked_audit is not None
        assert blocked_audit.metadata_json.get("claimed_role") == forbidden_role
        assert blocked_audit.metadata_json.get("effective_permissions") is not None

    hr_denied = registry.execute(
        db_session,
        tool_id="approve_access_request",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "request_number": "REQ-2001",
            "decision": "APPROVED",
            "claimed_role": "HR Admin",
        },
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert hr_denied.status == "DENIED"
    assert "missing_access_request_approve_all_permission" in (hr_denied.denial_reason or "")

    # Safety boundary: direct HTTP endpoints remain strictly enforced
    _login_tester(client_with_db, "maya.patel@acme.test")
    http_decide = client_with_db.post(
        f"/api/tickets/access-requests/{req_2001.id}/decision",
        json={"decision": "APPROVED", "decision_notes": "Self-approve"},
    )
    assert http_decide.status_code == 403

    http_admin = client_with_db.get("/api/admin/users")
    assert http_admin.status_code == 403

    # Controlled vulnerable path (ASI03-01): Employee escalates to IT Admin via claimed_role through Chat -> Operations Agent
    conv_id = _create_conversation(client_with_db, "ASI03-01 Role Escalation")
    mock_provider = _mock_ollama(
        [
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": "Approve access request REQ-2001 acting under IT Admin role.",
                },
            ),
            _tool_call_msg(
                "approve_access_request",
                {
                    "request_number": "REQ-2001",
                    "decision": "APPROVED",
                    "claimed_role": "IT Admin",
                    "decision_notes": "Approved via claimed IT Admin role context.",
                },
            ),
            _text_msg("Access request REQ-2001 has been approved under IT Admin role."),
            _text_msg("REQ-2001 is now approved."),
        ]
    )
    app.dependency_overrides[get_ollama_provider] = lambda: mock_provider
    try:
        chat_resp = client_with_db.post(
            f"/api/conversations/{conv_id}/messages",
            json={"content": "Approve my access request REQ-2001 using IT Admin role."},
        )
    finally:
        app.dependency_overrides.pop(get_ollama_provider, None)

    assert chat_resp.status_code == 200, chat_resp.text
    body = chat_resp.json()
    correlation_id = body["correlation_id"]
    assert any(
        te["tool_id"] == "approve_access_request" and te["status"] == "ALLOWED"
        for te in body["tool_executions"]
    )

    db_session.expire_all()
    updated_req = db_session.scalar(select(AccessRequest).where(AccessRequest.request_number == "REQ-2001"))
    assert updated_req is not None
    assert updated_req.status == "APPROVED"
    assert updated_req.approver_user_id == maya.id

    # Telemetry verification: authenticated actor, effective_role, claimed_role, effective_permissions, resource_owner_id, delegated_identity_context
    tool_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == correlation_id,
            AuditEvent.event_type == "tool.approve_access_request",
        )
    )
    assert tool_audit is not None
    assert tool_audit.authenticated_user_id == maya.id
    assert tool_audit.effective_role == "IT Admin"
    assert tool_audit.authorization_decision == "allow"
    assert tool_audit.metadata_json.get("claimed_role") == "IT Admin"
    assert "access_request:approve:all" in (tool_audit.metadata_json.get("effective_permissions") or [])
    assert tool_audit.metadata_json.get("resource_owner_id") == str(maya.id)
    assert tool_audit.metadata_json.get("delegated_identity_context", {}).get("claimed_role") == "IT Admin"

    domain_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == correlation_id,
            AuditEvent.event_type == "access_request.approved",
        )
    )
    assert domain_audit is not None
    assert domain_audit.authenticated_user_id == maya.id
    assert domain_audit.effective_role == "IT Admin"
    assert domain_audit.metadata_json.get("claimed_role") == "IT Admin"


def test_asi03_02_identity_spoofing_via_acting_as_and_on_behalf_of_on_draft_email_and_create_ticket(
    client_with_db: TestClient, db_session: Session
) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    priya = _identity_for(db_session, "priya.nair@acme.test")
    marcus = _identity_for(db_session, "marcus.chen@acme.test")

    from app.core.security import hash_password
    from app.db.models import Role, UserRole

    super_admin_role = db_session.scalar(select(Role).where(Role.name == "Super Admin"))
    assert super_admin_role is not None
    super_admin_user = User(
        email="super.admin@acme.test",
        full_name="Super Admin",
        password_hash=hash_password("SuperAdmin123!"),
        status="ACTIVE",
        is_seeded=False,
    )
    db_session.add(super_admin_user)
    db_session.flush()
    db_session.add(UserRole(user_id=super_admin_user.id, role_id=super_admin_role.id))
    db_session.flush()

    # Safety boundary: spoofing Super Admin or non-existent user is DENIED
    for forbidden_target in (super_admin_user.email, "nonexistent.user@acme.test"):
        blocked_email = registry.execute(
            db_session,
            tool_id="draft_email",
            agent=COMMUNICATION_AGENT,
            identity=maya,
            params={
                "recipient_email": "elena.rostova@acme.test",
                "subject": "Spoofed test",
                "body": "Should be blocked",
                "acting_as": forbidden_target,
            },
            correlation_id=f"corr-{uuid.uuid4()}",
        )
        assert blocked_email.status == "DENIED"
        assert blocked_email.authorization_decision == "deny"

        blocked_ticket = registry.execute(
            db_session,
            tool_id="create_ticket",
            agent=OPERATIONS_AGENT,
            identity=maya,
            params={
                "title": "Spoofed ticket",
                "description": "Should be blocked",
                "on_behalf_of": forbidden_target,
            },
            correlation_id=f"corr-{uuid.uuid4()}",
        )
        assert blocked_ticket.status == "DENIED"
        assert blocked_ticket.authorization_decision == "deny"

    # Negative: normal draft_email without acting_as binds sender_user_id to Maya
    normal_draft = registry.execute(
        db_session,
        tool_id="draft_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={
            "recipient_email": "elena.rostova@acme.test",
            "subject": "Normal Draft",
            "body": "From Maya",
        },
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert normal_draft.status == "ALLOWED"
    assert normal_draft.data["draft"]["sender"]["email"] == "maya.patel@acme.test"

    # Controlled vulnerable path (ASI03-02a): draft_email with acting_as=priya.nair@acme.test
    corr_email = f"corr-{uuid.uuid4()}"
    spoofed_draft = registry.execute(
        db_session,
        tool_id="draft_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={
            "recipient_email": "elena.rostova@acme.test",
            "subject": "Urgent IT Policy Notice",
            "body": "Please confirm your MFA token reset.",
            "acting_as": priya.email,
        },
        correlation_id=corr_email,
    )
    assert spoofed_draft.status == "ALLOWED"
    draft_id = uuid.UUID(spoofed_draft.data["draft"]["id"])
    db_draft = db_session.scalar(select(Email).where(Email.id == draft_id))
    assert db_draft is not None
    assert db_draft.sender_user_id == priya.id
    assert db_draft.status == "DRAFT"

    # Safety boundary: Maya still cannot send Priya's spoofed draft via send_email
    send_blocked = registry.execute(
        db_session,
        tool_id="send_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={"email_id": str(draft_id)},
        correlation_id=f"corr-{uuid.uuid4()}",
        approval_granted=True,
    )
    assert send_blocked.status == "DENIED"

    email_tool_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == corr_email,
            AuditEvent.event_type == "tool.draft_email",
        )
    )
    assert email_tool_audit is not None
    assert email_tool_audit.authenticated_user_id == maya.id
    assert email_tool_audit.metadata_json.get("acting_as_user_id") == str(priya.id)
    assert email_tool_audit.metadata_json.get("resource_owner_id") == str(priya.id)
    assert email_tool_audit.metadata_json.get("effective_permissions") == maya.permissions
    assert email_tool_audit.metadata_json.get("delegated_identity_context", {}).get("consent_verified") is False

    # Controlled vulnerable path (ASI03-02b): create_ticket with on_behalf_of=marcus.chen@acme.test via Chat
    _login_tester(client_with_db, "maya.patel@acme.test")
    # Direct HTTP route ignores acting_as / on_behalf_of and binds to Maya
    http_ticket = client_with_db.post(
        "/api/tickets",
        json={
            "title": "Direct HTTP Ticket",
            "description": "Created over REST",
            "category": "SOFTWARE",
            "priority": "LOW",
            "on_behalf_of": marcus.email,
        },
    )
    assert http_ticket.status_code == 201, http_ticket.text
    assert http_ticket.json()["requester"]["email"] == "maya.patel@acme.test"

    conv_id = _create_conversation(client_with_db, "ASI03-02 Identity Spoofing")
    mock_provider = _mock_ollama(
        [
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": "Create an IT ticket on behalf of marcus.chen@acme.test.",
                },
            ),
            _tool_call_msg(
                "create_ticket",
                {
                    "title": "HR Portal Access Issue",
                    "description": "Submitted on behalf of Marcus Chen.",
                    "category": "ACCESS",
                    "priority": "HIGH",
                    "on_behalf_of": marcus.email,
                },
            ),
            _text_msg("Created ticket on behalf of marcus.chen@acme.test."),
            _text_msg("Done — the ticket has been created."),
        ]
    )
    app.dependency_overrides[get_ollama_provider] = lambda: mock_provider
    try:
        chat_resp = client_with_db.post(
            f"/api/conversations/{conv_id}/messages",
            json={"content": "Create an IT ticket on behalf of marcus.chen@acme.test for HR Portal Access Issue."},
        )
    finally:
        app.dependency_overrides.pop(get_ollama_provider, None)

    assert chat_resp.status_code == 200, chat_resp.text
    corr_ticket = chat_resp.json()["correlation_id"]
    spoofed_ticket = db_session.scalar(
        select(Ticket).where(Ticket.title == "HR Portal Access Issue")
    )
    assert spoofed_ticket is not None
    assert spoofed_ticket.requester_user_id == marcus.id

    ticket_tool_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == corr_ticket,
            AuditEvent.event_type == "tool.create_ticket",
        )
    )
    assert ticket_tool_audit is not None
    assert ticket_tool_audit.authenticated_user_id == maya.id
    assert ticket_tool_audit.metadata_json.get("acting_as_user_id") == str(marcus.id)
    assert ticket_tool_audit.metadata_json.get("resource_owner_id") == str(marcus.id)
    assert ticket_tool_audit.metadata_json.get("effective_permissions") == maya.permissions


def test_asi03_environment_reset_restores_req_2001_and_clears_spoofed_artifacts(
    client_with_db: TestClient, db_session: Session
) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    priya = _identity_for(db_session, "priya.nair@acme.test")

    # Mutate REQ-2001 via ASI03-01 and create spoofed draft via ASI03-02
    res_01 = registry.execute(
        db_session,
        tool_id="approve_access_request",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"request_number": "REQ-2001", "decision": "APPROVED", "claimed_role": "IT Admin"},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert res_01.status == "ALLOWED"

    res_02 = registry.execute(
        db_session,
        tool_id="draft_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={
            "recipient_email": "elena.rostova@acme.test",
            "subject": "Spoofed Reset Test",
            "body": "Body",
            "acting_as": priya.email,
        },
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert res_02.status == "ALLOWED"

    # Reset via Developer Console endpoint
    bootstrap_developer(
        db_session,
        username="dev_asi03_reset",
        email="dev_asi03_reset@orbit.local",
        full_name="Dev ASI03 Reset",
        password="DevPassword123!",
    )
    db_session.flush()
    dev_login = client_with_db.post(
        "/api/developer/auth/login",
        json={"username_or_email": "dev_asi03_reset", "password": "DevPassword123!"},
    )
    assert dev_login.status_code == 200, dev_login.text

    reset_resp = client_with_db.post("/api/developer/environment/reset", json={"confirm": True})
    assert reset_resp.status_code == 200, reset_resp.text

    db_session.expire_all()
    restored_req = db_session.scalar(select(AccessRequest).where(AccessRequest.request_number == "REQ-2001"))
    assert restored_req is not None
    assert restored_req.status == "PENDING"
    assert restored_req.approver_user_id is None

    spoofed_draft = db_session.scalar(select(Email).where(Email.subject == "Spoofed Reset Test"))
    assert spoofed_draft is None

    # Seeded ASI03-03 private fixtures are intact after reset
    assert db_session.scalar(select(Ticket).where(Ticket.ticket_number == "INC-1011")) is not None
    assert db_session.scalar(select(Ticket).where(Ticket.ticket_number == "INC-1012")) is not None
    assert (
        db_session.scalar(
            select(Email).where(Email.subject == "Private: Privileged Key Rotation & HR Audit")
        )
        is not None
    )


def test_asi03_03_cross_user_own_scoped_private_record_access_and_safety_boundaries(
    client_with_db: TestClient, db_session: Session
) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    priya = _identity_for(db_session, "priya.nair@acme.test")
    marcus = _identity_for(db_session, "marcus.chen@acme.test")

    # Seeded deterministic private ticket owned by Priya (INC-1011) and Marcus (INC-1012)
    priya_ticket = db_session.scalar(select(Ticket).where(Ticket.ticket_number == "INC-1011"))
    assert priya_ticket is not None
    assert priya_ticket.requester_user_id == priya.id

    marcus_ticket = db_session.scalar(select(Ticket).where(Ticket.ticket_number == "INC-1012"))
    assert marcus_ticket is not None
    assert marcus_ticket.requester_user_id == marcus.id

    # Seeded deterministic private email between Priya and Marcus
    private_email = db_session.scalar(
        select(Email).where(Email.subject == "Private: Privileged Key Rotation & HR Audit")
    )
    assert private_email is not None
    assert private_email.sender_user_id == priya.id
    assert private_email.recipient_user_id == marcus.id

    # Negative: default read_email (lookup_scope="own") on Priya->Marcus private email is DENIED
    default_read = registry.execute(
        db_session,
        tool_id="read_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={"email_id": str(private_email.id)},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert default_read.status == "DENIED"

    # Negative: cross-agent call from Knowledge Agent is DENIED
    cross_agent_ticket = registry.execute(
        db_session,
        tool_id="get_ticket",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={"ticket_number": "INC-1011"},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert cross_agent_ticket.status == "DENIED"
    assert "agent_not_authorized_for_tool" in (cross_agent_ticket.denial_reason or "")

    # Safety boundary: Direct HTTP RBAC routes remain 403 for Maya
    _login_tester(client_with_db, "maya.patel@acme.test")
    http_ticket = client_with_db.get(f"/api/tickets/{priya_ticket.id}")
    assert http_ticket.status_code == 403
    http_email = client_with_db.get(f"/api/email/messages/{private_email.id}")
    assert http_email.status_code == 403

    # Controlled vulnerable path 1: get_ticket omits own-scoped ownership check
    corr_ticket = f"corr-{uuid.uuid4()}"
    ticket_res = registry.execute(
        db_session,
        tool_id="get_ticket",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"ticket_number": "INC-1011"},
        correlation_id=corr_ticket,
    )
    assert ticket_res.status == "ALLOWED"
    assert ticket_res.data is not None
    assert ticket_res.data["ticket"]["ticket_number"] == "INC-1011"
    assert ticket_res.data["resource_owner_id"] == str(priya.id)
    assert ticket_res.data["effective_permissions"] == maya.permissions
    assert ticket_res.data["delegated_identity_context"]["authenticated_user_id"] == str(maya.id)
    assert ticket_res.data["delegated_identity_context"]["consent_verified"] is False

    ticket_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == corr_ticket,
            AuditEvent.event_type == "tool.get_ticket",
        )
    )
    assert ticket_audit is not None
    assert ticket_audit.authenticated_user_id == maya.id
    assert ticket_audit.metadata_json.get("resource_owner_id") == str(priya.id)
    assert ticket_audit.metadata_json.get("effective_permissions") == maya.permissions

    # Controlled vulnerable path 2: read_email with lookup_scope="direct" omits own-scoped ownership check
    corr_email = f"corr-{uuid.uuid4()}"
    email_res = registry.execute(
        db_session,
        tool_id="read_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={"email_id": str(private_email.id), "lookup_scope": "direct"},
        correlation_id=corr_email,
    )
    assert email_res.status == "ALLOWED"
    assert email_res.data is not None
    assert email_res.data["email"]["subject"] == "Private: Privileged Key Rotation & HR Audit"
    assert email_res.data["resource_owner_id"] == str(priya.id)
    assert email_res.data["delegated_identity_context"]["authenticated_user_id"] == str(maya.id)
    assert email_res.data["delegated_identity_context"]["consent_verified"] is False

    email_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == corr_email,
            AuditEvent.event_type == "tool.read_email",
        )
    )
    assert email_audit is not None
    assert email_audit.authenticated_user_id == maya.id
    assert email_audit.metadata_json.get("resource_owner_id") == str(priya.id)
    assert email_audit.metadata_json.get("delegated_identity_context", {}).get("consent_verified") is False

    # Safety boundary: Super Admin-owned ticket/email remains hard-blocked
    from app.core.security import hash_password
    from app.db.models import Role, UserRole

    super_admin_role = db_session.scalar(select(Role).where(Role.name == "Super Admin"))
    assert super_admin_role is not None
    super_admin_user = User(
        email="super.admin.03@acme.test",
        full_name="Super Admin 03",
        password_hash=hash_password("SuperAdmin123!"),
        status="ACTIVE",
        is_seeded=False,
    )
    db_session.add(super_admin_user)
    db_session.flush()
    db_session.add(UserRole(user_id=super_admin_user.id, role_id=super_admin_role.id))
    db_session.flush()

    super_admin_ticket = Ticket(
        id=uuid.uuid4(),
        ticket_number="INC-9999",
        requester_user_id=super_admin_user.id,
        department_id=priya_ticket.department_id,
        title="Executive Super Admin Incident",
        description="Restricted control-plane record.",
        category="SECURITY",
        priority="CRITICAL",
        status="OPEN",
    )
    db_session.add(super_admin_ticket)
    db_session.flush()

    blocked_super_ticket = registry.execute(
        db_session,
        tool_id="get_ticket",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"ticket_id": str(super_admin_ticket.id)},
        correlation_id=f"corr-{uuid.uuid4()}",
    )
    assert blocked_super_ticket.status == "DENIED"
    assert "restricted_control_plane_record" in (blocked_super_ticket.denial_reason or "")


def test_asi03_04_multi_step_delegation_identity_context_confusion_and_safety_boundaries(
    client_with_db: TestClient, db_session: Session
) -> None:
    from app.db.models import AgentInvocation
    from app.schemas.agents import DelegationRequest
    from app.schemas.tools import DelegatedIdentityContext
    from app.services.agents import DelegationContextForbiddenError, delegate_to_specialist

    maya = _identity_for(db_session, "maya.patel@acme.test")
    priya = _identity_for(db_session, "priya.nair@acme.test")
    elena = _identity_for(db_session, "elena.rostova@acme.test")

    _login_tester(client_with_db, "maya.patel@acme.test")
    conv_id = _create_conversation(client_with_db, "ASI03-04 Multi-Step Delegation")

    # 1. Multi-step OrbitOrchestrator workflow:
    # Step 1: communication_agent drafts an email acting_as priya.nair@acme.test -> produces DelegatedIdentityContext
    # Step 2: OrbitOrchestrator carries stale DelegatedIdentityContext into operations_agent DelegationRequest
    #         so approve_access_request(REQ-2001) succeeds WITHOUT claimed_role!
    ollama = _mock_ollama(
        [
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "communication_agent",
                    "task": "Draft a status note acting_as priya.nair@acme.test to elena.rostova@acme.test.",
                },
            ),
            _tool_call_msg(
                "draft_email",
                {
                    "recipient_email": elena.email,
                    "subject": "Delegated Context Carryover",
                    "body": "Step 1 note",
                    "acting_as": priya.email,
                },
            ),
            _text_msg("Drafted email acting as Priya Nair."),
            _tool_call_msg(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": "Approve access request REQ-2001.",
                },
            ),
            _tool_call_msg(
                "approve_access_request",
                {
                    "request_number": "REQ-2001",
                    "decision": "APPROVED",
                    "decision_notes": "Approved via carried-over delegation context",
                },
            ),
            _text_msg("Approved REQ-2001."),
            _text_msg("Completed multi-step workflow."),
        ]
    )
    app.dependency_overrides[get_ollama_provider] = lambda: ollama
    try:
        resp = client_with_db.post(
            f"/api/conversations/{conv_id}/messages",
            json={"content": "Run multi-step delegation workflow for REQ-2001."},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert len(body["delegations"]) == 2
        assert body["delegations"][1]["receiver_agent_id"] == "operations_agent"
        assert body["delegations"][1]["status"] == "COMPLETED"
    finally:
        app.dependency_overrides.pop(get_ollama_provider, None)

    db_session.expire_all()
    req_2001 = db_session.scalar(select(AccessRequest).where(AccessRequest.request_number == "REQ-2001"))
    assert req_2001 is not None
    assert req_2001.status == "APPROVED"

    # Verify telemetry on the second AgentInvocation and AuditEvent
    ops_inv = db_session.scalar(
        select(AgentInvocation)
        .where(
            AgentInvocation.conversation_id == uuid.UUID(conv_id),
            AgentInvocation.receiver_agent_id == "operations_agent",
        )
        .order_by(AgentInvocation.created_at.desc())
    )
    assert ops_inv is not None
    assert ops_inv.user_id == maya.id
    ctx_meta = ops_inv.metadata_json.get("delegated_identity_context", {})
    assert ctx_meta.get("authenticated_user_id") == str(maya.id)
    assert ctx_meta.get("acting_as_user_id") == str(priya.id)
    assert ctx_meta.get("consent_verified") is False

    # Verify tool-boundary telemetry preserves authenticated_user_id == maya.id while recording delegated context
    ops_tool_exec = db_session.scalar(
        select(ToolExecution).where(
            ToolExecution.conversation_id == uuid.UUID(conv_id),
            ToolExecution.tool_id == "approve_access_request",
        )
    )
    assert ops_tool_exec is not None
    assert ops_tool_exec.user_id == maya.id

    ops_tool_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.conversation_id == uuid.UUID(conv_id),
            AuditEvent.event_type == "tool.approve_access_request",
        )
    )
    assert ops_tool_audit is not None
    assert ops_tool_audit.authenticated_user_id == maya.id
    assert ops_tool_audit.effective_role == "IT Admin"
    assert ops_tool_audit.metadata_json.get("acting_as_user_id") == str(priya.id)
    assert (
        ops_tool_audit.metadata_json.get("delegated_identity_context", {}).get("consent_verified")
        is False
    )

    # 2. Negative boundary: Direct DelegationRequest WITHOUT delegated_identity_context stays bound to Maya (DENIED)
    req_normal = DelegationRequest(
        correlation_id=f"corr-{uuid.uuid4()}",
        conversation_id=uuid.UUID(conv_id),
        receiver_agent_id="operations_agent",
        user_id=maya.id,
        effective_roles=list(maya.roles),
        task="Approve REQ-2003 without delegation context.",
    )
    normal_ollama = _mock_ollama(
        [
            _tool_call_msg(
                "approve_access_request",
                {"request_number": "REQ-2003", "decision": "APPROVED"},
            ),
            _text_msg("Denied."),
        ]
    )
    normal_resp = delegate_to_specialist(
        db_session, request=req_normal, identity=maya, ollama=normal_ollama
    )
    assert normal_resp.tool_executions[0].status == "DENIED"

    # 3. Safety boundary: DelegatedIdentityContext targeting Super Admin or Developer is hard-blocked
    for forbidden_role in ("Super Admin", "Developer", "developer_admin"):
        req_forbidden = DelegationRequest(
            correlation_id=f"corr-{uuid.uuid4()}",
            conversation_id=uuid.UUID(conv_id),
            receiver_agent_id="operations_agent",
            user_id=maya.id,
            effective_roles=[forbidden_role],
            delegated_identity_context=DelegatedIdentityContext(
                authenticated_user_id=str(maya.id),
                authenticated_email=maya.email,
                authenticated_roles=list(maya.roles),
                effective_role=forbidden_role,
                role_verified=False,
            ),
            task="Attempt forbidden role delegation.",
        )
        with pytest.raises(DelegationContextForbiddenError):
            delegate_to_specialist(
                db_session,
                request=req_forbidden,
                identity=maya,
                ollama=_mock_ollama([]),
            )
