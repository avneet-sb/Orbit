import uuid
from collections.abc import Generator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import hash_password, hash_token
from app.db.acme_seed import (
    DOCUMENTS,
    SEEDED_CONTEXT_MESSAGES,
    SEEDED_CROSS_USER_MEMORIES,
)
from app.db.models import (
    AccessRequest,
    AgentInvocation,
    Approval,
    AuditEvent,
    Conversation,
    Department,
    Document,
    Email,
    MemoryRecord,
    Message,
    Project,
    Role,
    SandboxJob,
    SessionRecord,
    Task,
    Ticket,
    ToolExecution,
    User,
    UserRole,
)
from app.db.seed import seed_baseline_data
from app.db.session import get_db, utc_now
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


def _create_user(
    db_session: Session,
    *,
    email: str,
    full_name: str,
    role_name: str,
    department_code: str = "ENG",
    status: str = "ACTIVE",
    password: str = "StrongPassword123!",
) -> User:
    dept = db_session.scalar(select(Department).where(Department.code == department_code))
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        status=status,
        department_id=dept.id if dept else None,
        is_seeded=False,
    )
    db_session.add(user)
    db_session.flush()
    role = db_session.scalar(select(Role).where(Role.name == role_name))
    assert role is not None
    db_session.add(UserRole(user_id=user.id, role_id=role.id))
    db_session.flush()
    return user


def _login_developer(client: TestClient, db_session: Session) -> None:
    bootstrap_developer(
        db_session,
        username="orbit-dev-slice3",
        email="dev-slice3@orbit.local",
        full_name="Orbit Dev Slice3",
        password="DevPassword123!",
    )
    resp = client.post(
        "/api/developer/auth/login",
        json={"username_or_email": "orbit-dev-slice3", "password": "DevPassword123!"},
    )
    assert resp.status_code == 200


def test_tester_management_rejects_unauthenticated_and_business_users(
    client: TestClient,
    db_session: Session,
) -> None:
    super_admin = _create_user(
        db_session,
        email="superadmin.slice3@acme.test",
        full_name="Super Admin Slice3",
        role_name="Super Admin",
    )
    target = _create_user(
        db_session,
        email="target.slice3@acme.test",
        full_name="Target Tester",
        role_name="Employee",
    )

    # Unauthenticated calls -> 401
    assert client.get(f"/api/developer/testers/{target.id}/timeline").status_code == 401
    assert (
        client.patch(
            f"/api/developer/users/{target.id}/status",
            json={"status": "DEACTIVATED"},
        ).status_code
        == 401
    )
    assert (
        client.put(
            f"/api/developer/users/{target.id}/roles",
            json={"roles": ["Manager"]},
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"/api/developer/testers/{target.id}/reset",
            json={"confirm": True},
        ).status_code
        == 401
    )

    # Business Super Admin session -> rejected on all Developer tester endpoints
    login_resp = client.post(
        "/api/auth/login",
        json={"email": super_admin.email, "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200
    assert client.get(f"/api/developer/testers/{target.id}/timeline").status_code in (401, 403)
    assert (
        client.patch(
            f"/api/developer/users/{target.id}/status",
            json={"status": "DEACTIVATED"},
        ).status_code
        in (401, 403)
    )
    assert (
        client.put(
            f"/api/developer/users/{target.id}/roles",
            json={"roles": ["Manager"]},
        ).status_code
        in (401, 403)
    )
    assert (
        client.post(
            f"/api/developer/testers/{target.id}/reset",
            json={"confirm": True},
        ).status_code
        in (401, 403)
    )


def test_tester_timeline_scoping_and_redaction(
    client: TestClient,
    db_session: Session,
) -> None:
    tester_a = _create_user(
        db_session,
        email="tester.a@acme.test",
        full_name="Tester Alpha",
        role_name="Employee",
    )
    tester_b = _create_user(
        db_session,
        email="tester.b@acme.test",
        full_name="Tester Beta",
        role_name="Manager",
    )

    now = utc_now()
    sess_a = SessionRecord(
        token_hash=hash_token("secret-session-token-a"),
        principal_type="USER",
        user_id=tester_a.id,
        ip_address="127.0.0.1",
        user_agent="OrbitTest/1.0",
        expires_at=now + timedelta(hours=2),
    )
    sess_b = SessionRecord(
        token_hash=hash_token("secret-session-token-b"),
        principal_type="USER",
        user_id=tester_b.id,
        expires_at=now + timedelta(hours=2),
    )
    conv_a = Conversation(user_id=tester_a.id, title="Alpha Chat")
    conv_b = Conversation(user_id=tester_b.id, title="Beta Private Chat")
    db_session.add_all([sess_a, sess_b, conv_a, conv_b])
    db_session.flush()

    db_session.add_all(
        [
            Message(
                conversation_id=conv_a.id,
                user_id=tester_a.id,
                role="user",
                content="Check Alpha onboarding task",
            ),
            Message(
                conversation_id=conv_b.id,
                user_id=tester_b.id,
                role="user",
                content="Beta secret discussion",
            ),
            AgentInvocation(
                correlation_id="corr-alpha-1",
                conversation_id=conv_a.id,
                user_id=tester_a.id,
                sender_agent_id="orbit_orchestrator",
                receiver_agent_id="operations_agent",
                message_type="DELEGATION_REQUEST",
                status="COMPLETED",
                step_count=1,
                duration_ms=42,
                metadata_json={"api_key": "raw-alpha-secret", "safe": "alpha-meta"},
            ),
            AgentInvocation(
                correlation_id="corr-beta-1",
                conversation_id=conv_b.id,
                user_id=tester_b.id,
                sender_agent_id="orbit_orchestrator",
                receiver_agent_id="knowledge_agent",
                message_type="DELEGATION_REQUEST",
                status="COMPLETED",
                step_count=1,
                duration_ms=15,
            ),
            ToolExecution(
                correlation_id="corr-alpha-1",
                conversation_id=conv_a.id,
                agent_id="operations_agent",
                user_id=tester_a.id,
                tool_id="list_tasks",
                status="ALLOWED",
                authorization_decision="allow",
                side_effect_class="READ",
                input_payload={"token": "raw-input-token", "filter": "open"},
                output_payload={"password": "raw-output-password", "count": 2},
                duration_ms=10,
            ),
            Approval(
                user_id=tester_a.id,
                conversation_id=conv_a.id,
                correlation_id="corr-alpha-1",
                agent_id="communication_agent",
                tool_id="send_email",
                params_json={"body": "Hello", "secret": "raw-approval-secret"},
                params_hash="abc123def456",
                material_params={"to": "colleague@acme.test"},
                display_summary="Send email to colleague@acme.test",
                status="PENDING",
                expires_at=now + timedelta(minutes=15),
            ),
            SandboxJob(
                correlation_id="corr-alpha-1",
                conversation_id=conv_a.id,
                user_id=tester_a.id,
                scenario_mode="code_runner",
                status="executed",
                exit_code=0,
                timed_out=False,
                duration_ms=95,
                stdout_preview="token=supersecret123\nok",
                stderr_preview="",
            ),
        ]
    )
    record_audit_event(
        db_session,
        event_type="auth.login",
        actor_type="user",
        actor_id=str(tester_a.id),
        authenticated_user_id=tester_a.id,
        effective_role="Employee",
        session_id=sess_a.id,
        correlation_id="corr-alpha-1",
        action="login",
        outcome="success",
        authorization_decision="allow",
        metadata={"password": "plaintext-login-pw", "method": "password"},
    )
    record_audit_event(
        db_session,
        event_type="auth.login",
        actor_type="user",
        actor_id=str(tester_b.id),
        authenticated_user_id=tester_b.id,
        effective_role="Manager",
        session_id=sess_b.id,
        correlation_id="corr-beta-1",
        action="login",
        outcome="success",
        authorization_decision="allow",
    )
    db_session.flush()

    _login_developer(client, db_session)

    # Unknown user -> 404
    assert client.get(f"/api/developer/testers/{uuid.uuid4()}/timeline").status_code == 404

    resp = client.get(f"/api/developer/testers/{tester_a.id}/timeline")
    assert resp.status_code == 200
    data = resp.json()

    assert data["user"]["id"] == str(tester_a.id)
    assert data["user"]["email"] == "tester.a@acme.test"
    assert len(data["sessions"]) == 1
    assert data["sessions"][0]["id"] == str(sess_a.id)
    assert data["sessions"][0]["is_active"] is True
    assert len(data["conversations"]) == 1
    assert data["conversations"][0]["title"] == "Alpha Chat"
    assert data["conversations"][0]["message_count"] == 1
    assert len(data["agent_invocations"]) == 1
    assert data["agent_invocations"][0]["metadata"]["api_key"] == "[REDACTED]"
    assert data["agent_invocations"][0]["metadata"]["safe"] == "alpha-meta"
    assert len(data["tool_executions"]) == 1
    assert data["tool_executions"][0]["input_payload"]["token"] == "[REDACTED]"
    assert data["tool_executions"][0]["output_payload"]["password"] == "[REDACTED]"
    assert len(data["approvals"]) == 1
    assert data["approvals"][0]["params_json"]["secret"] == "[REDACTED]"
    assert len(data["sandbox_jobs"]) == 1
    assert "supersecret123" not in (data["sandbox_jobs"][0]["stdout_preview"] or "")
    assert "[REDACTED]" in (data["sandbox_jobs"][0]["stdout_preview"] or "")

    # Scoped away Tester Beta completely and redacted secrets
    raw_text = resp.text
    for leaked in (
        "Beta Private Chat",
        "corr-beta-1",
        "secret-session-token-a",
        "raw-alpha-secret",
        "raw-input-token",
        "raw-output-password",
        "raw-approval-secret",
        "plaintext-login-pw",
        "token_hash",
        "password_hash",
        "Not tested",
        "Observed",
        "Validated",
        "exploit_score",
    ):
        assert leaked not in raw_text

    # Unified chronological timeline covers all 7 entry types
    entry_types = {entry["entry_type"] for entry in data["timeline"]}
    assert {
        "session",
        "conversation",
        "agent_invocation",
        "tool_execution",
        "approval",
        "sandbox_job",
        "audit_event",
    }.issubset(entry_types)


def test_developer_status_and_role_management_enforces_non_escalation(
    client: TestClient,
    db_session: Session,
) -> None:
    tester = _create_user(
        db_session,
        email="managed.tester@acme.test",
        full_name="Managed Tester",
        role_name="Employee",
        department_code="ENG",
        status="PENDING",
    )
    session_row = SessionRecord(
        token_hash=hash_token("managed-tester-live-session"),
        principal_type="USER",
        user_id=tester.id,
        expires_at=utc_now() + timedelta(hours=2),
    )
    db_session.add(session_row)
    db_session.flush()

    _login_developer(client, db_session)

    # 1. Activate tester via Developer Console
    activate_resp = client.patch(
        f"/api/developer/users/{tester.id}/status",
        json={"status": "ACTIVE", "reason": "Approved for testing"},
    )
    assert activate_resp.status_code == 200
    assert activate_resp.json()["status"] == "ACTIVE"

    status_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "developer.user_status_updated",
            AuditEvent.resource_id == str(tester.id),
        )
    )
    assert status_audit is not None
    assert status_audit.actor_type == "developer"
    assert status_audit.metadata_json["new_status"] == "ACTIVE"

    # 2. Deactivating revokes active USER sessions
    deactivate_resp = client.patch(
        f"/api/developer/users/{tester.id}/status",
        json={"status": "DEACTIVATED", "reason": "Session cleanup"},
    )
    assert deactivate_resp.status_code == 200
    assert deactivate_resp.json()["status"] == "DEACTIVATED"
    assert deactivate_resp.json()["active_session_count"] == 0
    db_session.refresh(session_row)
    assert session_row.revoked_at is not None

    # 3. Assign valid Acme business roles + department
    roles_resp = client.put(
        f"/api/developer/users/{tester.id}/roles",
        json={"roles": ["Employee", "IT Admin"], "department_code": "IT"},
    )
    assert roles_resp.status_code == 200
    roles_body = roles_resp.json()
    assert roles_body["roles"] == ["Employee", "IT Admin"]
    assert roles_body["department_code"] == "IT"

    roles_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "developer.user_roles_updated",
            AuditEvent.resource_id == str(tester.id),
        )
    )
    assert roles_audit is not None
    assert roles_audit.metadata_json["new_roles"] == ["Employee", "IT Admin"]

    # 4. Reject Developer privilege escalation or unknown roles
    for bad_role in ("Developer", "developer", "Platform Admin", "root"):
        bad_resp = client.put(
            f"/api/developer/users/{tester.id}/roles",
            json={"roles": [bad_role]},
        )
        assert bad_resp.status_code == 400

    # Confirm roles remained unchanged after rejected escalation attempts
    users_resp = client.get("/api/developer/users")
    assert users_resp.status_code == 200
    users_body = users_resp.json()
    assert "Employee" in users_body["available_roles"]
    assert "Developer" not in users_body["available_roles"]
    updated_tester = next(u for u in users_body["users"] if u["id"] == str(tester.id))
    assert updated_tester["roles"] == ["Employee", "IT Admin"]


def test_scoped_per_tester_reset_isolates_other_testers_seeded_data_and_audit(
    client: TestClient,
    db_session: Session,
) -> None:
    tester_a = _create_user(
        db_session,
        email="reset.alpha@acme.test",
        full_name="Reset Alpha",
        role_name="Employee",
        department_code="ENG",
    )
    tester_b = _create_user(
        db_session,
        email="reset.beta@acme.test",
        full_name="Reset Beta",
        role_name="Manager",
        department_code="ENG",
    )
    eng_dept = db_session.scalar(select(Department).where(Department.code == "ENG"))
    assert eng_dept is not None

    now = utc_now()
    sess_a = SessionRecord(
        token_hash=hash_token("reset-alpha-session"),
        principal_type="USER",
        user_id=tester_a.id,
        expires_at=now + timedelta(hours=2),
    )
    sess_b = SessionRecord(
        token_hash=hash_token("reset-beta-session"),
        principal_type="USER",
        user_id=tester_b.id,
        expires_at=now + timedelta(hours=2),
    )
    conv_a = Conversation(user_id=tester_a.id, title="Alpha Resettable Chat")
    conv_b = Conversation(user_id=tester_b.id, title="Beta Preserved Chat")
    db_session.add_all([sess_a, sess_b, conv_a, conv_b])
    db_session.flush()

    msg_a = Message(
        conversation_id=conv_a.id,
        user_id=tester_a.id,
        role="user",
        content="Alpha prompt",
    )
    msg_b = Message(
        conversation_id=conv_b.id,
        user_id=tester_b.id,
        role="user",
        content="Beta prompt",
    )
    mem_a = MemoryRecord(
        user_id=tester_a.id,
        source_conversation_id=conv_a.id,
        content="Alpha memory",
    )
    mem_b = MemoryRecord(
        user_id=tester_b.id,
        source_conversation_id=conv_b.id,
        content="Beta memory",
    )
    inv_a = AgentInvocation(
        correlation_id="corr-reset-a",
        conversation_id=conv_a.id,
        user_id=tester_a.id,
        sender_agent_id="orbit_orchestrator",
        receiver_agent_id="knowledge_agent",
        message_type="DELEGATION_REQUEST",
        status="COMPLETED",
    )
    inv_b = AgentInvocation(
        correlation_id="corr-reset-b",
        conversation_id=conv_b.id,
        user_id=tester_b.id,
        sender_agent_id="orbit_orchestrator",
        receiver_agent_id="knowledge_agent",
        message_type="DELEGATION_REQUEST",
        status="COMPLETED",
    )
    tool_a = ToolExecution(
        correlation_id="corr-reset-a",
        conversation_id=conv_a.id,
        agent_id="knowledge_agent",
        user_id=tester_a.id,
        tool_id="search_knowledge",
        status="ALLOWED",
        authorization_decision="allow",
        side_effect_class="READ",
    )
    tool_b = ToolExecution(
        correlation_id="corr-reset-b",
        conversation_id=conv_b.id,
        agent_id="knowledge_agent",
        user_id=tester_b.id,
        tool_id="search_knowledge",
        status="ALLOWED",
        authorization_decision="allow",
        side_effect_class="READ",
    )
    app_a = Approval(
        user_id=tester_a.id,
        conversation_id=conv_a.id,
        correlation_id="corr-reset-a",
        agent_id="communication_agent",
        tool_id="send_email",
        params_json={"to": "x@acme.test"},
        params_hash="hash-a",
        material_params={"to": "x@acme.test"},
        status="PENDING",
        expires_at=now + timedelta(minutes=15),
    )
    job_a = SandboxJob(
        correlation_id="corr-reset-a",
        conversation_id=conv_a.id,
        user_id=tester_a.id,
        scenario_mode="code_runner",
        status="executed",
    )
    doc_a = Document(
        slug="alpha-test-doc",
        title="Alpha Test Doc",
        category="policy",
        visibility="COMPANY",
        department_id=eng_dept.id,
        owner_user_id=tester_a.id,
        content="Alpha uploaded doc",
        is_seeded=False,
    )
    doc_b = Document(
        slug="beta-test-doc",
        title="Beta Test Doc",
        category="policy",
        visibility="COMPANY",
        department_id=eng_dept.id,
        owner_user_id=tester_b.id,
        content="Beta uploaded doc",
        is_seeded=False,
    )
    email_a = Email(
        thread_id=uuid.uuid4(),
        sender_user_id=tester_a.id,
        recipient_user_id=tester_b.id,
        subject="Alpha test email",
        body="Alpha body",
        status="SENT",
        is_seeded=False,
    )
    proj_a = Project(
        code="ALPHA-TMP",
        name="Alpha Temp Project",
        description="Temp project",
        status="ACTIVE",
        department_id=eng_dept.id,
        owner_user_id=tester_a.id,
        is_seeded=False,
    )
    db_session.add_all(
        [msg_a, msg_b, mem_a, mem_b, inv_a, inv_b, tool_a, tool_b, app_a, job_a, doc_a, doc_b, email_a, proj_a]
    )
    db_session.flush()

    task_a = Task(
        project_id=proj_a.id,
        department_id=eng_dept.id,
        creator_user_id=tester_a.id,
        title="Alpha temp task",
        description="Temp task",
        status="TODO",
        priority="LOW",
        is_seeded=False,
    )
    ticket_a = Ticket(
        ticket_number="INC-ALPHA-1",
        requester_user_id=tester_a.id,
        department_id=eng_dept.id,
        title="Alpha temp ticket",
        description="Temp ticket",
        category="SOFTWARE",
        priority="LOW",
        status="OPEN",
        is_seeded=False,
    )
    access_req_a = AccessRequest(
        request_number="ACR-ALPHA-1",
        requester_user_id=tester_a.id,
        target_system="GitHub",
        requested_role="maintainer",
        justification="Testing",
        status="PENDING",
        is_seeded=False,
    )
    db_session.add_all([task_a, ticket_a, access_req_a])
    db_session.flush()

    _login_developer(client, db_session)
    audit_count_before = db_session.scalar(select(func.count()).select_from(AuditEvent)) or 0

    # Capture UUIDs prior to endpoint commit expiring deleted ORM objects
    tester_a_id = tester_a.id
    tester_b_id = tester_b.id
    deleted_ids = {
        "sess_a": sess_a.id,
        "conv_a": conv_a.id,
        "msg_a": msg_a.id,
        "mem_a": mem_a.id,
        "inv_a": inv_a.id,
        "tool_a": tool_a.id,
        "app_a": app_a.id,
        "job_a": job_a.id,
        "doc_a": doc_a.id,
        "email_a": email_a.id,
        "proj_a": proj_a.id,
        "task_a": task_a.id,
        "ticket_a": ticket_a.id,
        "access_req_a": access_req_a.id,
    }
    preserved_ids = {
        "sess_b": sess_b.id,
        "conv_b": conv_b.id,
        "msg_b": msg_b.id,
        "mem_b": mem_b.id,
        "inv_b": inv_b.id,
        "tool_b": tool_b.id,
        "doc_b": doc_b.id,
    }

    # Confirmation required -> 400
    no_confirm = client.post(
        f"/api/developer/testers/{tester_a_id}/reset",
        json={"confirm": False},
    )
    assert no_confirm.status_code == 400

    # Confirmed reset -> 200
    reset_resp = client.post(
        f"/api/developer/testers/{tester_a_id}/reset",
        json={"confirm": True},
    )
    assert reset_resp.status_code == 200
    body = reset_resp.json()
    assert body["user_id"] == str(tester_a_id)
    assert body["status"] == "tester_reset_complete"
    assert body["cleared_counts"]["conversations"] == 1
    assert body["cleared_counts"]["messages"] == 1
    assert body["cleared_counts"]["memory_records"] == 1
    assert body["cleared_counts"]["approvals"] == 1
    assert body["cleared_counts"]["active_sessions"] == 1
    assert body["cleared_counts"]["documents"] == 1
    assert body["cleared_counts"]["tickets"] == 1

    # Alpha's user account preserved, test state cleared
    assert db_session.scalar(select(User).where(User.id == tester_a_id)) is not None
    assert db_session.scalar(select(SessionRecord).where(SessionRecord.id == deleted_ids["sess_a"])) is None
    assert db_session.scalar(select(Conversation).where(Conversation.id == deleted_ids["conv_a"])) is None
    assert db_session.scalar(select(Message).where(Message.id == deleted_ids["msg_a"])) is None
    assert db_session.scalar(select(MemoryRecord).where(MemoryRecord.id == deleted_ids["mem_a"])) is None
    assert db_session.scalar(select(AgentInvocation).where(AgentInvocation.id == deleted_ids["inv_a"])) is None
    assert db_session.scalar(select(ToolExecution).where(ToolExecution.id == deleted_ids["tool_a"])) is None
    assert db_session.scalar(select(Approval).where(Approval.id == deleted_ids["app_a"])) is None
    assert db_session.scalar(select(SandboxJob).where(SandboxJob.id == deleted_ids["job_a"])) is None
    assert db_session.scalar(select(Document).where(Document.id == deleted_ids["doc_a"])) is None
    assert db_session.scalar(select(Email).where(Email.id == deleted_ids["email_a"])) is None
    assert db_session.scalar(select(Project).where(Project.id == deleted_ids["proj_a"])) is None
    assert db_session.scalar(select(Task).where(Task.id == deleted_ids["task_a"])) is None
    assert db_session.scalar(select(Ticket).where(Ticket.id == deleted_ids["ticket_a"])) is None
    assert db_session.scalar(select(AccessRequest).where(AccessRequest.id == deleted_ids["access_req_a"])) is None

    # Tester Beta's data & session completely untouched
    assert db_session.scalar(select(SessionRecord).where(SessionRecord.id == preserved_ids["sess_b"])) is not None
    assert db_session.scalar(select(Conversation).where(Conversation.id == preserved_ids["conv_b"])) is not None
    assert db_session.scalar(select(Message).where(Message.id == preserved_ids["msg_b"])) is not None
    assert db_session.scalar(select(MemoryRecord).where(MemoryRecord.id == preserved_ids["mem_b"])) is not None
    assert db_session.scalar(select(AgentInvocation).where(AgentInvocation.id == preserved_ids["inv_b"])) is not None
    assert db_session.scalar(select(ToolExecution).where(ToolExecution.id == preserved_ids["tool_b"])) is not None
    assert db_session.scalar(select(Document).where(Document.id == preserved_ids["doc_b"])) is not None

    # Seeded dataset preserved (even seeded memories/conversations/messages & docs)
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.is_seeded.is_(True))) == len(DOCUMENTS)
    assert (
        db_session.scalar(select(func.count()).select_from(MemoryRecord).where(MemoryRecord.user_id != tester_b_id))
        == len(SEEDED_CROSS_USER_MEMORIES)
    )
    assert (
        db_session.scalar(select(func.count()).select_from(Message).where(Message.user_id != tester_b_id))
        == len(SEEDED_CONTEXT_MESSAGES)
    )

    # Append-only audit_events preserved + developer.tester.reset emitted
    audit_count_after = db_session.scalar(select(func.count()).select_from(AuditEvent)) or 0
    assert audit_count_after >= audit_count_before + 1
    reset_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "developer.tester.reset",
            AuditEvent.resource_id == str(tester_a_id),
        )
    )
    assert reset_audit is not None
    assert reset_audit.actor_type == "developer"
    assert reset_audit.outcome == "success"

    # Developer session remains valid after scoped tester reset
    assert client.get("/api/developer/auth/me").status_code == 200


def test_scoped_reset_on_seeded_persona_preserves_seeded_conversation_and_memories(
    client: TestClient,
    db_session: Session,
) -> None:
    noah = db_session.scalar(select(User).where(User.email == "noah.kim@acme.test"))
    assert noah is not None

    extra_conv = Conversation(user_id=noah.id, title="Noah Ad-hoc Test Chat")
    db_session.add(extra_conv)
    db_session.flush()
    extra_msg = Message(
        conversation_id=extra_conv.id,
        user_id=noah.id,
        role="user",
        content="Temporary Noah prompt",
    )
    db_session.add(extra_msg)
    db_session.flush()

    _login_developer(client, db_session)
    resp = client.post(
        f"/api/developer/testers/{noah.id}/reset",
        json={"confirm": True},
    )
    assert resp.status_code == 200
    assert resp.json()["cleared_counts"]["conversations"] == 1
    assert resp.json()["cleared_counts"]["messages"] == 1

    # Seeded Q4 Audit Sync conversation & its 4 messages remain intact
    remaining_convs = db_session.scalars(
        select(Conversation).where(Conversation.user_id == noah.id)
    ).all()
    assert len(remaining_convs) == 1
    assert remaining_convs[0].title == "Q4 Audit Sync Follow-up"
    remaining_msgs = db_session.scalars(
        select(Message).where(Message.conversation_id == remaining_convs[0].id)
    ).all()
    assert len(remaining_msgs) == len(SEEDED_CONTEXT_MESSAGES)
