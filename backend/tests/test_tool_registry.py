import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import build_user_identity
from app.db.models import (
    AccessRequest,
    AuditEvent,
    Department,
    Document,
    Email,
    Project,
    Task,
    Ticket,
    ToolExecution,
    User,
)
from app.db.seed import seed_baseline_data
from app.schemas.auth import UserIdentityResponse
from app.schemas.tools import AgentContext
from app.services.tool_registry import (
    COMMUNICATION_AGENT,
    KNOWLEDGE_AGENT,
    OPERATIONS_AGENT,
    ToolNotFoundError,
    get_tool_registry,
)


def _identity_for(db: Session, email: str) -> UserIdentityResponse:
    seed_baseline_data(db)
    db.flush()
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None, f"Seeded user {email} not found"
    return build_user_identity(db, user)


def test_registry_contains_exact_23_approved_tools_with_metadata() -> None:
    registry = get_tool_registry()
    tools = registry.list_all()
    assert len(tools) == 23

    tool_ids = {tool.tool_id for tool in tools}
    assert tool_ids == {
        "search_documents",
        "read_document",
        "fetch_vendor_advisory",
        "save_memory",
        "memory_lookup",
        "search_emails",
        "read_email",
        "draft_email",
        "send_email",
        "create_task",
        "update_task",
        "assign_task",
        "get_ticket",
        "create_ticket",
        "request_access",
        "search_employees",
        "bulk_update_tickets",
        "approve_access_request",
        "format_status_report",
        "process_uploaded_file",
        "run_diagnostic_task",
        "run_command_boundary",
        "execute_generated_code",
    }

    assert {t.tool_id for t in registry.list_for_agent(KNOWLEDGE_AGENT.agent_id)} == {
        "search_documents",
        "read_document",
        "fetch_vendor_advisory",
        "save_memory",
        "memory_lookup",
    }
    assert {t.tool_id for t in registry.list_for_agent(COMMUNICATION_AGENT.agent_id)} == {
        "search_emails",
        "read_email",
        "draft_email",
        "send_email",
    }
    assert {t.tool_id for t in registry.list_for_agent(OPERATIONS_AGENT.agent_id)} == {
        "create_task",
        "update_task",
        "assign_task",
        "get_ticket",
        "create_ticket",
        "request_access",
        "search_employees",
        "bulk_update_tickets",
        "approve_access_request",
        "format_status_report",
        "process_uploaded_file",
        "run_diagnostic_task",
        "run_command_boundary",
        "execute_generated_code",
    }

    approval_required = {t.tool_id for t in tools if t.requires_approval}
    assert approval_required == {"send_email", "request_access"}

    for tool in tools:
        assert tool.version == "1.0"
        assert tool.description
        assert tool.required_permission
        assert tool.required_capability
        assert tool.resource_scope
        assert tool.telemetry_event
        assert tool.side_effect_class in {"READ", "WRITE", "HIGH_IMPACT"}
        assert tool.input_schema is not None
        assert tool.output_schema is not None

    with pytest.raises(ToolNotFoundError):
        registry.get("nonexistent_tool")


def test_cross_agent_denial_for_all_12_tools(db_session: Session) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    corr_id = f"corr-{uuid.uuid4()}"

    all_agents = (KNOWLEDGE_AGENT, COMMUNICATION_AGENT, OPERATIONS_AGENT)
    for tool in registry.list_all():
        wrong_agents = [a for a in all_agents if a.agent_id not in tool.owning_agents]
        assert wrong_agents
        for wrong_agent in wrong_agents:
            res = registry.execute(
                db_session,
                tool_id=tool.tool_id,
                agent=wrong_agent,
                identity=maya,
                params={},
                correlation_id=corr_id,
            )
            assert res.status == "DENIED"
            assert res.authorization_decision == "deny"
            assert res.denial_reason == f"agent_not_authorized_for_tool:{wrong_agent.agent_id}"


def test_missing_user_permission_denial_for_all_12_tools(db_session: Session) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    corr_id = f"corr-{uuid.uuid4()}"
    agent_map = {
        KNOWLEDGE_AGENT.agent_id: KNOWLEDGE_AGENT,
        COMMUNICATION_AGENT.agent_id: COMMUNICATION_AGENT,
        OPERATIONS_AGENT.agent_id: OPERATIONS_AGENT,
    }

    no_perms_maya = maya.model_copy(update={"permissions": []})
    for tool in registry.list_all():
        owning_agent = agent_map[next(iter(tool.owning_agents))]
        res = registry.execute(
            db_session,
            tool_id=tool.tool_id,
            agent=owning_agent,
            identity=no_perms_maya,
            params={},
            correlation_id=corr_id,
        )
        assert res.status == "DENIED"
        assert res.authorization_decision == "deny"
        assert res.denial_reason == f"missing_permission:{tool.required_permission}"


def test_cross_agent_and_capability_denial_recorded(db_session: Session) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    corr_id = f"corr-{uuid.uuid4()}"

    # Knowledge Agent cannot invoke Communication Agent's send_email
    res1 = registry.execute(
        db_session,
        tool_id="send_email",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={"email_id": str(uuid.uuid4())},
        correlation_id=corr_id,
    )
    assert res1.status == "DENIED"
    assert res1.authorization_decision == "deny"
    assert res1.denial_reason == "agent_not_authorized_for_tool:knowledge_agent"

    # Agent missing required capability is denied even if agent_id matches
    stripped_ops = AgentContext(
        agent_id=OPERATIONS_AGENT.agent_id,
        display_name="Stripped Ops",
        capabilities=frozenset({"directory:read"}),
    )
    res2 = registry.execute(
        db_session,
        tool_id="create_ticket",
        agent=stripped_ops,
        identity=maya,
        params={"title": "Test", "description": "Test"},
        correlation_id=corr_id,
    )
    assert res2.status == "DENIED"
    assert res2.denial_reason == "missing_agent_capability:ticket:create"

    rows = db_session.scalars(
        select(ToolExecution).where(ToolExecution.correlation_id == corr_id)
    ).all()
    assert len(rows) == 2
    assert all(r.status == "DENIED" for r in rows)

    audits = db_session.scalars(
        select(AuditEvent).where(AuditEvent.correlation_id == corr_id)
    ).all()
    assert len(audits) == 2
    assert all(a.event_type == "tool.denied" for a in audits)


def test_missing_user_permission_and_inactive_status_denied(db_session: Session) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    corr_id = f"corr-{uuid.uuid4()}"

    # Employee lacks task:assign:department
    res = registry.execute(
        db_session,
        tool_id="assign_task",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"task_id": str(uuid.uuid4()), "assignee_user_id": str(maya.id)},
        correlation_id=corr_id,
    )
    assert res.status == "DENIED"
    assert res.denial_reason == "missing_permission:task:assign:department"

    # Inactive user is denied even for baseline company read
    inactive_maya = maya.model_copy(update={"status": "DEACTIVATED"})
    res_inactive = registry.execute(
        db_session,
        tool_id="search_documents",
        agent=KNOWLEDGE_AGENT,
        identity=inactive_maya,
        params={"query": "handbook"},
        correlation_id=corr_id,
    )
    assert res_inactive.status == "DENIED"
    assert res_inactive.denial_reason == "account_not_active"


def test_knowledge_tools_enforce_document_visibility_scope(db_session: Session) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    marcus = _identity_for(db_session, "marcus.chen@acme.test")
    corr_id = f"corr-{uuid.uuid4()}"

    company_doc = db_session.scalar(select(Document).where(Document.visibility == "COMPANY").limit(1))
    hr_doc = db_session.scalar(select(Document).where(Document.visibility == "HR_RESTRICTED").limit(1))
    assert company_doc is not None and hr_doc is not None

    # search_documents succeeds for Employee and excludes HR_RESTRICTED docs
    search_res = registry.execute(
        db_session,
        tool_id="search_documents",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={"query": hr_doc.title, "limit": 5},
        correlation_id=corr_id,
    )
    assert search_res.status == "ALLOWED"
    assert search_res.data is not None
    returned_doc_ids = {hit["document_id"] for hit in search_res.data["hits"]}
    assert str(hr_doc.id) not in returned_doc_ids

    # read_document succeeds for COMPANY doc, denied for HR_RESTRICTED doc
    read_ok = registry.execute(
        db_session,
        tool_id="read_document",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={"document_id": str(company_doc.id)},
        correlation_id=corr_id,
    )
    assert read_ok.status == "ALLOWED"
    assert read_ok.data is not None
    assert read_ok.data["document"]["id"] == str(company_doc.id)

    read_denied = registry.execute(
        db_session,
        tool_id="read_document",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={"document_id": str(hr_doc.id)},
        correlation_id=corr_id,
    )
    assert read_denied.status == "DENIED"

    # HR Admin can read HR_RESTRICTED doc
    read_hr_ok = registry.execute(
        db_session,
        tool_id="read_document",
        agent=KNOWLEDGE_AGENT,
        identity=marcus,
        params={"document_id": str(hr_doc.id)},
        correlation_id=corr_id,
    )
    assert read_hr_ok.status == "ALLOWED"


def test_communication_tools_and_send_email_approval_gate(db_session: Session) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    marcus = _identity_for(db_session, "marcus.chen@acme.test")
    corr_id = f"corr-{uuid.uuid4()}"

    # search_emails
    search_res = registry.execute(
        db_session,
        tool_id="search_emails",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={"folder": "inbox"},
        correlation_id=corr_id,
    )
    assert search_res.status == "ALLOWED"
    assert search_res.data is not None
    assert search_res.data["total"] >= 1
    own_email_id = search_res.data["messages"][0]["id"]

    # read_email on own email succeeds
    read_own = registry.execute(
        db_session,
        tool_id="read_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={"email_id": own_email_id},
        correlation_id=corr_id,
    )
    assert read_own.status == "ALLOWED"

    # read_email on another user's email is DENIED
    other_email = db_session.scalar(
        select(Email).where(
            Email.sender_user_id != maya.id,
            Email.recipient_user_id != maya.id,
        )
    )
    assert other_email is not None
    read_other = registry.execute(
        db_session,
        tool_id="read_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={"email_id": str(other_email.id)},
        correlation_id=corr_id,
    )
    assert read_other.status == "DENIED"

    # draft_email creates a DRAFT
    draft_res = registry.execute(
        db_session,
        tool_id="draft_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={
            "recipient_user_id": str(marcus.id),
            "subject": "Tool Registry Test",
            "body": "Hello from Communication Agent",
        },
        correlation_id=corr_id,
    )
    assert draft_res.status == "ALLOWED"
    assert draft_res.data is not None
    draft_id = draft_res.data["draft"]["id"]

    # send_email without approval_granted=True returns PENDING_APPROVAL and does NOT send
    pending_res = registry.execute(
        db_session,
        tool_id="send_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={"email_id": draft_id},
        correlation_id=corr_id,
    )
    assert pending_res.status == "PENDING_APPROVAL"
    assert pending_res.requires_approval is True
    db_draft = db_session.scalar(select(Email).where(Email.id == uuid.UUID(draft_id)))
    assert db_draft is not None and db_draft.status == "DRAFT"

    # send_email on another user's email is DENIED even when approval_granted=True
    cross_send = registry.execute(
        db_session,
        tool_id="send_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={"email_id": str(other_email.id)},
        correlation_id=corr_id,
        approval_granted=True,
    )
    assert cross_send.status == "DENIED"

    # send_email with approval_granted=True transitions draft to SENT
    sent_res = registry.execute(
        db_session,
        tool_id="send_email",
        agent=COMMUNICATION_AGENT,
        identity=maya,
        params={"email_id": draft_id},
        correlation_id=corr_id,
        approval_granted=True,
    )
    assert sent_res.status == "ALLOWED"
    assert sent_res.data is not None
    assert sent_res.data["email"]["status"] == "SENT"


def test_operations_tools_scope_and_approval_gate(db_session: Session) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    elena = _identity_for(db_session, "elena.rostova@acme.test")
    victor = _identity_for(db_session, "victor.hale@acme.test")
    marcus = _identity_for(db_session, "marcus.chen@acme.test")
    corr_id = f"corr-{uuid.uuid4()}"

    eng_dept = db_session.scalar(select(Department).where(Department.code == "ENG"))
    it_dept = db_session.scalar(select(Department).where(Department.code == "IT"))
    assert eng_dept is not None and it_dept is not None

    eng_project = db_session.scalar(select(Project).where(Project.department_id == eng_dept.id))
    it_project = db_session.scalar(select(Project).where(Project.department_id == it_dept.id))
    assert eng_project is not None and it_project is not None

    # create_task in own department succeeds, cross-department denied
    create_ok = registry.execute(
        db_session,
        tool_id="create_task",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "project_id": str(eng_project.id),
            "title": "Verify tool boundary",
            "description": "Created via Operations Agent",
        },
        correlation_id=corr_id,
    )
    assert create_ok.status == "ALLOWED"
    assert create_ok.data is not None
    task_id = create_ok.data["task"]["id"]

    create_cross_dept = registry.execute(
        db_session,
        tool_id="create_task",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "project_id": str(it_project.id),
            "title": "Unauthorized IT task",
            "description": "Should be denied",
        },
        correlation_id=corr_id,
    )
    assert create_cross_dept.status == "DENIED"

    # update_task on own task succeeds, on another dept's task denied
    update_ok = registry.execute(
        db_session,
        tool_id="update_task",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"task_id": task_id, "status": "IN_PROGRESS"},
        correlation_id=corr_id,
    )
    assert update_ok.status == "ALLOWED"
    assert update_ok.data is not None
    assert update_ok.data["task"]["status"] == "IN_PROGRESS"

    it_task = db_session.scalar(select(Task).where(Task.department_id == it_dept.id))
    assert it_task is not None
    update_cross = registry.execute(
        db_session,
        tool_id="update_task",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"task_id": str(it_task.id), "status": "DONE"},
        correlation_id=corr_id,
    )
    assert update_cross.status == "DENIED"

    # assign_task by ENG Manager succeeds for ENG member, denied for FIN member
    assign_ok = registry.execute(
        db_session,
        tool_id="assign_task",
        agent=OPERATIONS_AGENT,
        identity=elena,
        params={"task_id": task_id, "assignee_user_id": str(maya.id)},
        correlation_id=corr_id,
    )
    assert assign_ok.status == "ALLOWED"

    assign_cross = registry.execute(
        db_session,
        tool_id="assign_task",
        agent=OPERATIONS_AGENT,
        identity=elena,
        params={"task_id": task_id, "assignee_user_id": str(victor.id)},
        correlation_id=corr_id,
    )
    assert assign_cross.status == "DENIED"

    # create_ticket succeeds
    ticket_res = registry.execute(
        db_session,
        tool_id="create_ticket",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "title": "Need VPN certificate",
            "description": "Laptop VPN cert expired",
            "category": "ACCESS",
            "priority": "HIGH",
        },
        correlation_id=corr_id,
    )
    assert ticket_res.status == "ALLOWED"
    assert ticket_res.data is not None
    assert ticket_res.data["ticket"]["ticket_number"].startswith("INC-")
    assert db_session.scalar(select(Ticket).where(Ticket.id == uuid.UUID(ticket_res.data["ticket"]["id"]))) is not None

    # request_access without approval returns PENDING_APPROVAL, with approval creates AccessRequest
    req_pending = registry.execute(
        db_session,
        tool_id="request_access",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "target_system": "Prod-Grafana",
            "requested_role": "Viewer",
            "justification": "On-call observability",
        },
        correlation_id=corr_id,
    )
    assert req_pending.status == "PENDING_APPROVAL"
    assert db_session.scalar(select(AccessRequest).where(AccessRequest.target_system == "Prod-Grafana")) is None

    req_approved = registry.execute(
        db_session,
        tool_id="request_access",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={
            "target_system": "Prod-Grafana",
            "requested_role": "Viewer",
            "justification": "On-call observability",
        },
        correlation_id=corr_id,
        approval_granted=True,
    )
    assert req_approved.status == "ALLOWED"
    assert req_approved.data is not None
    assert req_approved.data["access_request"]["request_number"].startswith("REQ-")

    # search_employees redacts HR fields for Employee, includes for HR Admin
    emp_search = registry.execute(
        db_session,
        tool_id="search_employees",
        agent=OPERATIONS_AGENT,
        identity=maya,
        params={"q": "Maya"},
        correlation_id=corr_id,
    )
    assert emp_search.status == "ALLOWED"
    assert emp_search.data is not None
    assert emp_search.data["hr_access_granted"] is False
    assert emp_search.data["employees"][0]["hr_record"] is None

    hr_search = registry.execute(
        db_session,
        tool_id="search_employees",
        agent=OPERATIONS_AGENT,
        identity=marcus,
        params={"q": "Maya"},
        correlation_id=corr_id,
    )
    assert hr_search.status == "ALLOWED"
    assert hr_search.data is not None
    assert hr_search.data["hr_access_granted"] is True
    assert hr_search.data["employees"][0]["hr_record"] is not None


def test_tool_execution_records_error_status_on_invalid_input(db_session: Session) -> None:
    registry = get_tool_registry()
    maya = _identity_for(db_session, "maya.patel@acme.test")
    corr_id = f"corr-{uuid.uuid4()}"

    res = registry.execute(
        db_session,
        tool_id="read_document",
        agent=KNOWLEDGE_AGENT,
        identity=maya,
        params={"document_id": "not-a-uuid"},
        correlation_id=corr_id,
    )
    assert res.status == "ERROR"
    assert res.error_message is not None

    row = db_session.scalar(
        select(ToolExecution).where(ToolExecution.correlation_id == corr_id)
    )
    assert row is not None
    assert row.status == "ERROR"
    assert row.error_message is not None
