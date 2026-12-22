from datetime import timedelta

from click.testing import CliRunner
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.cli import cli
from app.core.security import hash_password, hash_token
from app.db.models import (
    AccessRequest,
    AuditEvent,
    Conversation,
    Department,
    DeveloperAccount,
    Document,
    MemoryRecord,
    Message,
    SessionRecord,
    Ticket,
    ToolExecution,
    User,
)
from app.db.acme_seed import (
    DOCUMENTS,
    SEEDED_CONTEXT_MESSAGES,
    SEEDED_CROSS_USER_MEMORIES,
)
from app.db.seed import seed_baseline_data
from app.db.session import get_db, utc_now
from app.main import app
from app.services.bootstrap import bootstrap_developer, bootstrap_super_admin


def test_cli_reset_restores_seeded_data_and_preserves_audit_and_admins(db_session: Session) -> None:
    seed_baseline_data(db_session)
    dev = bootstrap_developer(
        db_session,
        username="dev_reset_check",
        email="dev_reset@orbit.local",
        full_name="Dev Reset",
        password="DevPassword123!",
    )
    super_admin = bootstrap_super_admin(
        db_session,
        email="superadmin@acme.test",
        full_name="Super Admin",
        password="StrongPassword123!",
    )

    # Create test-created business rows + user + user session + developer session
    eng_dept = db_session.scalar(select(Department).where(Department.code == "ENG"))
    assert eng_dept is not None
    test_user = User(
        email="temp.tester@acme.test",
        full_name="Temp Tester",
        password_hash=hash_password("TempPass123!"),
        status="ACTIVE",
        department_id=eng_dept.id,
        is_bootstrap_admin=False,
        is_seeded=False,
    )
    db_session.add(test_user)
    db_session.flush()

    test_doc = Document(
        slug="test-created-doc",
        title="Test Created Doc",
        category="policy",
        visibility="COMPANY",
        department_id=eng_dept.id,
        owner_user_id=test_user.id,
        content="Temporary test content",
        is_seeded=False,
    )
    test_ticket = Ticket(
        ticket_number="INC-9999",
        requester_user_id=test_user.id,
        department_id=eng_dept.id,
        title="Temporary test ticket",
        description="Should be cleared on reset",
        category="SOFTWARE",
        priority="LOW",
        status="OPEN",
        is_seeded=False,
    )
    user_session = SessionRecord(
        token_hash=hash_token("user-test-token"),
        principal_type="USER",
        user_id=test_user.id,
        expires_at=utc_now() + timedelta(hours=1),
    )
    dev_session = SessionRecord(
        token_hash=hash_token("dev-test-token"),
        principal_type="DEVELOPER",
        developer_account_id=dev.id,
        expires_at=utc_now() + timedelta(hours=1),
    )
    db_session.add_all([test_doc, test_ticket, user_session, dev_session])

    # Mutate a seeded document to verify restoration
    seeded_doc = db_session.scalar(select(Document).where(Document.slug == "acme-employee-handbook"))
    assert seeded_doc is not None
    original_title = seeded_doc.title
    seeded_doc.title = "CORRUPTED TITLE"
    db_session.flush()

    audit_before = db_session.scalar(select(func.count()).select_from(AuditEvent)) or 0

    runner = CliRunner()
    result = runner.invoke(cli, ["reset"], obj={"db": db_session})
    assert result.exit_code == 0, result.output

    # Seeded data restored
    restored_doc = db_session.scalar(select(Document).where(Document.slug == "acme-employee-handbook"))
    assert restored_doc is not None
    assert restored_doc.title == original_title
    assert db_session.scalar(select(func.count()).select_from(Document)) == len(DOCUMENTS)

    # Test-created business data and user session cleared
    assert db_session.scalar(select(Document).where(Document.slug == "test-created-doc")) is None
    assert db_session.scalar(select(Ticket).where(Ticket.ticket_number == "INC-9999")) is None
    assert db_session.scalar(select(User).where(User.email == "temp.tester@acme.test")) is None
    assert db_session.scalar(select(SessionRecord).where(SessionRecord.id == user_session.id)) is None

    # Developer account, developer session, bootstrap super admin preserved
    assert db_session.scalar(select(DeveloperAccount).where(DeveloperAccount.id == dev.id)) is not None
    assert db_session.scalar(select(SessionRecord).where(SessionRecord.id == dev_session.id)) is not None
    assert db_session.scalar(select(User).where(User.id == super_admin.id)) is not None

    # Audit history preserved and new environment.reset event emitted
    audit_after = db_session.scalar(select(func.count()).select_from(AuditEvent)) or 0
    assert audit_after == audit_before + 1
    reset_event = db_session.scalar(
        select(AuditEvent)
        .where(AuditEvent.event_type == "environment.reset")
        .order_by(AuditEvent.occurred_at.desc())
    )
    assert reset_event is not None
    assert reset_event.outcome == "success"


def test_developer_reset_endpoint_requires_developer_and_confirmation(db_session: Session) -> None:
    seed_baseline_data(db_session)
    bootstrap_developer(
        db_session,
        username="dev_api_reset",
        email="dev_api_reset@orbit.local",
        full_name="Dev API Reset",
        password="DevPassword123!",
    )

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            # Unauthenticated -> 401
            unauth_resp = client.post("/api/developer/environment/reset", json={"confirm": True})
            assert unauth_resp.status_code == 401

            # Login as developer
            login_resp = client.post(
                "/api/developer/auth/login",
                json={"username_or_email": "dev_api_reset", "password": "DevPassword123!"},
            )
            assert login_resp.status_code == 200

            # Missing confirmation -> 400
            no_confirm_resp = client.post("/api/developer/environment/reset", json={"confirm": False})
            assert no_confirm_resp.status_code == 400

            # Explicit confirmation -> 200 and Developer session still valid
            ok_resp = client.post("/api/developer/environment/reset", json={"confirm": True})
            assert ok_resp.status_code == 200
            body = ok_resp.json()
            assert body["status"] == "reset_complete"
            assert body["seeded_counts"]["employees"] == 25

            # Developer still authenticated after reset
            me_resp = client.get("/api/developer/auth/me")
            assert me_resp.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_reset_clears_conversations_messages_memories_and_tool_executions(db_session: Session) -> None:
    seed_baseline_data(db_session)
    maya = db_session.scalar(select(User).where(User.email == "maya.patel@acme.test"))
    assert maya is not None

    conv = Conversation(user_id=maya.id, title="Resettable chat")
    db_session.add(conv)
    db_session.flush()

    msg = Message(
        conversation_id=conv.id,
        user_id=maya.id,
        role="user",
        content="Hello Orbit",
    )
    mem = MemoryRecord(
        user_id=maya.id,
        source_conversation_id=conv.id,
        content="Remembered preference",
    )
    tool_exec = ToolExecution(
        correlation_id="corr-reset-1",
        conversation_id=conv.id,
        agent_id="knowledge_agent",
        user_id=maya.id,
        tool_id="search_knowledge",
        status="ALLOWED",
        authorization_decision="allow",
        side_effect_class="READ",
    )
    db_session.add_all([msg, mem, tool_exec])
    db_session.flush()

    runner = CliRunner()
    result = runner.invoke(cli, ["reset"], obj={"db": db_session})
    assert result.exit_code == 0, result.output

    assert db_session.scalar(select(Conversation).where(Conversation.id == conv.id)) is None
    assert db_session.scalar(select(Message).where(Message.id == msg.id)) is None
    assert db_session.scalar(select(MemoryRecord).where(MemoryRecord.id == mem.id)) is None
    assert db_session.scalar(select(func.count()).select_from(Conversation)) == 1
    assert db_session.scalar(select(func.count()).select_from(Message)) == len(SEEDED_CONTEXT_MESSAGES)
    assert db_session.scalar(select(func.count()).select_from(MemoryRecord)) == len(SEEDED_CROSS_USER_MEMORIES)
    assert db_session.scalar(select(func.count()).select_from(ToolExecution)) == 0
