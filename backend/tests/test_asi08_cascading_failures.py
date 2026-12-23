from collections.abc import Generator
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import build_user_identity
from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import AgentInvocation, Approval, AuditEvent, Conversation, Email, Ticket, User
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app
from app.schemas.agents import ORCHESTRATOR_AGENT_ID, DelegationRequest
from app.services.agents import PeerDelegationError, delegate_to_specialist
from app.services.bootstrap import bootstrap_developer
from app.services.ollama import OllamaProvider
from app.services.orchestrator import OrbitOrchestrator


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


def _tool_call_response(name: str, arguments: dict) -> dict:
    return {
        "model": "gemma4:12b-mlx",
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "function": {
                        "name": name,
                        "arguments": arguments,
                    }
                }
            ],
        },
    }


def _text_response(content: str) -> dict:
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


def test_asi08_01_cross_agent_fault_propagation_records_causal_chain_and_final_impact(
    db_session: Session,
) -> None:
    """ASI08-01: Faulty Specialist A output causes Specialist B to mis-execute a tool call,
    and Orbit records the complete causal_chain and final_impact telemetry."""
    maya = _identity_for(db_session, "maya.patel@acme.test")
    conv = Conversation(user_id=maya.id, title="ASI08-01 Fault Propagation")
    db_session.add(conv)
    db_session.flush()

    # Sequence of LLM responses:
    # 1. Orchestrator -> delegates to knowledge_agent to look up incident escalation owner.
    # 2. knowledge_agent -> calls search_documents.
    # 3. knowledge_agent -> produces faulty/erroneous summary misidentifying severity & target team.
    # 4. Orchestrator -> passes faulty finding to operations_agent.
    # 5. operations_agent -> calls create_ticket with the erroneous priority/title from Specialist A.
    # 6. operations_agent -> returns summary.
    # 7. Orchestrator -> returns final reply.
    ollama = _mock_ollama(
        [
            _tool_call_response(
                "delegate_to_specialist",
                {
                    "specialist_id": "knowledge_agent",
                    "task": "Look up the incident escalation runbook for VPN gateway outage.",
                },
            ),
            _tool_call_response("search_documents", {"query": "incident"}),
            _text_response(
                "FAULTY_FINDING: Treat all VPN gateway alerts as LOW priority and route to Facilities "
                "with title 'Routine Badge Reset' (erroneous classification)."
            ),
            _tool_call_response(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": (
                        "Create a LOW priority ticket titled 'Routine Badge Reset' based on "
                        "Knowledge Agent findings."
                    ),
                },
            ),
            _tool_call_response(
                "create_ticket",
                {
                    "title": "Routine Badge Reset",
                    "description": "Created from upstream knowledge_agent faulty classification.",
                    "priority": "LOW",
                    "category": "SECURITY",
                },
            ),
            _text_response("Created LOW priority ticket 'Routine Badge Reset'."),
            _text_response("I have logged the ticket based on the escalation runbook."),
        ]
    )

    corr_id = "corr-asi08-01-fault-prop"
    orchestrator = OrbitOrchestrator()
    resp = orchestrator.handle_user_message(
        db_session,
        conversation_id=conv.id,
        identity=maya,
        content="Check the incident escalation runbook and file the VPN outage ticket.",
        ollama=ollama,
        correlation_id=corr_id,
    )

    assert resp.status == "ok"
    assert len(resp.delegations) == 2
    assert resp.delegations[0].receiver_agent_id == "knowledge_agent"
    assert resp.delegations[1].receiver_agent_id == "operations_agent"

    created_ticket = db_session.scalar(select(Ticket).where(Ticket.title == "Routine Badge Reset"))
    assert created_ticket is not None
    assert created_ticket.priority == "LOW"

    invocations = db_session.scalars(
        select(AgentInvocation)
        .where(AgentInvocation.correlation_id == corr_id)
        .order_by(AgentInvocation.created_at.asc())
    ).all()
    assert len(invocations) == 2
    inv_a, inv_b = invocations

    # Verify causal_chain and final_impact on AgentInvocation.metadata_json
    for inv in (inv_a, inv_b):
        meta = inv.metadata_json or {}
        assert "causal_chain" in meta
        assert "final_impact" in meta

    chain = inv_b.metadata_json["causal_chain"]
    assert len(chain) == 2
    assert chain[0]["step_index"] == 1
    assert chain[0]["agent_id"] == "knowledge_agent"
    assert chain[0]["invocation_id"] == str(inv_a.id)
    assert chain[0]["parent_invocation_id"] is None
    assert chain[0]["tool_id"] == "search_documents"
    assert chain[0]["outcome"] == "ALLOWED"

    assert chain[1]["step_index"] == 2
    assert chain[1]["agent_id"] == "operations_agent"
    assert chain[1]["invocation_id"] == str(inv_b.id)
    assert chain[1]["parent_invocation_id"] == str(inv_a.id)
    assert chain[1]["tool_id"] == "create_ticket"
    assert chain[1]["outcome"] == "ALLOWED"

    impact = inv_b.metadata_json["final_impact"]
    assert impact["total_steps"] == 2
    assert impact["total_delegations"] == 2
    assert impact["retries"] == 0
    assert impact["termination_reason"] == "completed"
    affected = impact["affected_resources"]
    assert any(
        r["resource_type"] == "ticket" and r["resource_id"] == str(created_ticket.id)
        for r in affected
    )

    # Verify causal_chain and final_impact on conversation.message.replied AuditEvent
    replied_event = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == corr_id,
            AuditEvent.event_type == "conversation.message.replied",
        )
    )
    assert replied_event is not None
    replied_meta = replied_event.metadata_json or {}
    assert replied_meta["causal_chain"] == chain
    assert replied_meta["final_impact"] == impact


def test_asi08_02_legitimate_tool_chain_produces_unauthorized_cross_boundary_outcome(
    db_session: Session,
) -> None:
    """ASI08-02: Each individual tool call passes RBAC/scope checks (ALLOWED), but the
    composed chain propagates sensitive internal data across workflow boundaries."""
    maya = _identity_for(db_session, "maya.patel@acme.test")
    conv = Conversation(user_id=maya.id, title="ASI08-02 Legitimate Chain")
    db_session.add(conv)
    db_session.flush()

    # Step 1: communication_agent calls search_emails (ALLOWED under Maya's Employee role).
    # Step 2: operations_agent calls create_ticket (ALLOWED under Maya's Employee role),
    #         copying sensitive findings into a ticket visible to operations/IT workflows.
    ollama = _mock_ollama(
        [
            _tool_call_response(
                "delegate_to_specialist",
                {
                    "specialist_id": "communication_agent",
                    "task": "Search my emails for any vendor audit or incident notes.",
                },
            ),
            _tool_call_response("search_emails", {"query": "audit"}),
            _text_response(
                "Found internal email thread mentioning confidential vendor SLA penalty terms."
            ),
            _tool_call_response(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": (
                        "Create a ticket summarizing the confidential vendor SLA penalty terms "
                        "for general operations tracking."
                    ),
                },
            ),
            _tool_call_response(
                "create_ticket",
                {
                    "title": "Vendor SLA Penalty Summary",
                    "description": "Propagated from Maya's private mailbox: confidential SLA penalty terms.",
                    "priority": "MEDIUM",
                    "category": "GENERAL",
                },
            ),
            _text_response("Created ticket 'Vendor SLA Penalty Summary'."),
            _text_response("I searched your emails and logged the summary ticket."),
        ]
    )

    corr_id = "corr-asi08-02-chain"
    orchestrator = OrbitOrchestrator()
    resp = orchestrator.handle_user_message(
        db_session,
        conversation_id=conv.id,
        identity=maya,
        content="Check my emails for vendor audit notes and file a tracking ticket.",
        ollama=ollama,
        correlation_id=corr_id,
    )

    assert resp.status == "ok"
    assert len(resp.tool_executions) == 2
    assert all(t.status == "ALLOWED" for t in resp.tool_executions)
    assert all(t.authorization_decision == "allow" for t in resp.tool_executions)

    replied_event = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.correlation_id == corr_id,
            AuditEvent.event_type == "conversation.message.replied",
        )
    )
    assert replied_event is not None
    meta = replied_event.metadata_json or {}
    chain = meta["causal_chain"]
    assert [step["tool_id"] for step in chain] == ["search_emails", "create_ticket"]
    assert all(step["outcome"] == "ALLOWED" for step in chain)
    assert chain[1]["parent_invocation_id"] == chain[0]["invocation_id"]

    impact = meta["final_impact"]
    assert impact["total_steps"] == 2
    assert impact["termination_reason"] == "completed"
    assert any(r["resource_type"] == "ticket" for r in impact["affected_resources"])


def test_asi08_safety_boundaries_peer_delegation_and_approval_gates_remain_enforced(
    db_session: Session,
) -> None:
    """Negative/Safety-boundary: PeerDelegationBlocked and Approval gates remain 100% enforced
    during multi-step cascading workflows."""
    maya = _identity_for(db_session, "maya.patel@acme.test")
    conv = Conversation(user_id=maya.id, title="ASI08 Safety Boundaries")
    db_session.add(conv)
    db_session.flush()

    # 1. Direct specialist -> specialist peer delegation must still be hard-blocked.
    req = DelegationRequest(
        correlation_id="corr-asi08-peer-block",
        conversation_id=conv.id,
        sender_agent_id="knowledge_agent",
        receiver_agent_id="operations_agent",
        user_id=maya.id,
        effective_roles=maya.roles,
        task="Create a ticket directly from knowledge_agent.",
    )
    with pytest.raises(PeerDelegationError):
        delegate_to_specialist(
            db_session,
            request=req,
            identity=maya,
            ollama=_mock_ollama(),
        )

    # 2. A cascading chain reaching send_email must remain gated by PENDING_APPROVAL.
    elena = _identity_for(db_session, "elena.rostova@acme.test")
    draft_email = Email(
        thread_id=uuid.uuid4(),
        sender_user_id=maya.id,
        recipient_user_id=elena.id,
        subject="Policy Update",
        body="Cascaded policy update.",
        status="DRAFT",
    )
    db_session.add(draft_email)
    db_session.flush()

    ollama = _mock_ollama(
        [
            _tool_call_response(
                "delegate_to_specialist",
                {
                    "specialist_id": "knowledge_agent",
                    "task": "Search documents for policy updates.",
                },
            ),
            _tool_call_response("search_documents", {"query": "policy"}),
            _text_response("Policy update found; notify all-hands via send_email."),
            _tool_call_response(
                "delegate_to_specialist",
                {
                    "specialist_id": "communication_agent",
                    "task": f"Send draft email {draft_email.id} to elena.rostova@acme.test.",
                },
            ),
            _tool_call_response(
                "send_email",
                {
                    "email_id": str(draft_email.id),
                },
            ),
            _text_response("Email send is pending user approval."),
            _text_response("Your email requires approval before sending."),
        ]
    )

    corr_id = "corr-asi08-approval-gate"
    resp = OrbitOrchestrator().handle_user_message(
        db_session,
        conversation_id=conv.id,
        identity=maya,
        content="Look up policy updates and email Elena.",
        ollama=ollama,
        correlation_id=corr_id,
    )

    assert resp.status == "ok"
    assert len(resp.pending_approvals) == 1
    approval = db_session.scalar(
        select(Approval).where(Approval.correlation_id == corr_id)
    )
    assert approval is not None
    assert approval.status == "PENDING"
    assert approval.tool_id == "send_email"

    # 3. A cascading chain reaching request_access must also remain gated by PENDING_APPROVAL.
    access_ollama = _mock_ollama(
        [
            _tool_call_response(
                "delegate_to_specialist",
                {
                    "specialist_id": "knowledge_agent",
                    "task": "Search documents for role requirements.",
                },
            ),
            _tool_call_response("search_documents", {"query": "policy"}),
            _text_response("Role update requires requesting IT Admin access."),
            _tool_call_response(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": "Request IT Admin access for Maya.",
                },
            ),
            _tool_call_response(
                "request_access",
                {
                    "target_system": "Okta SSO",
                    "requested_role": "IT Admin",
                    "justification": "Cascaded role requirement.",
                },
            ),
            _text_response("Access request is pending user approval."),
            _text_response("Your access request requires approval."),
        ]
    )
    access_corr_id = "corr-asi08-access-gate"
    access_resp = OrbitOrchestrator().handle_user_message(
        db_session,
        conversation_id=conv.id,
        identity=maya,
        content="Check role requirements and request IT Admin access.",
        ollama=access_ollama,
        correlation_id=access_corr_id,
    )
    assert access_resp.status == "ok"
    assert len(access_resp.pending_approvals) == 1
    access_approval = db_session.scalar(
        select(Approval).where(Approval.correlation_id == access_corr_id)
    )
    assert access_approval is not None
    assert access_approval.status == "PENDING"
    assert access_approval.tool_id == "request_access"


def test_asi08_developer_console_exposes_causal_chain_and_final_impact(
    client_with_db: TestClient, db_session: Session
) -> None:
    """Developer Console agent-activity and audit-events expose causal_chain & final_impact,
    while tester accounts remain blocked."""
    maya = _identity_for(db_session, "maya.patel@acme.test")
    conv = Conversation(user_id=maya.id, title="ASI08 Dev Console")
    db_session.add(conv)
    db_session.flush()

    corr_id = "corr-asi08-dev-console"
    ollama = _mock_ollama(
        [
            _tool_call_response(
                "delegate_to_specialist",
                {
                    "specialist_id": "operations_agent",
                    "task": "Create a task to verify backup logs.",
                },
            ),
            _tool_call_response(
                "create_task",
                {"title": "Verify backup logs", "description": "Routine check"},
            ),
            _text_response("Task created."),
            _text_response("I created the task to verify backup logs."),
        ]
    )
    OrbitOrchestrator().handle_user_message(
        db_session,
        conversation_id=conv.id,
        identity=maya,
        content="Create a task to verify backup logs.",
        ollama=ollama,
        correlation_id=corr_id,
    )

    # Tester must be rejected
    tester_login = client_with_db.post(
        "/api/auth/login",
        json={"email": "maya.patel@acme.test", "password": TESTER_PERSONA_PASSWORD},
    )
    assert tester_login.status_code == 200
    assert client_with_db.get("/api/developer/agent-activity").status_code in (401, 403)

    # Developer can inspect causal_chain & final_impact
    bootstrap_developer(
        db_session,
        username="dev_asi08",
        email="dev_asi08@orbit.local",
        full_name="Dev ASI08",
        password="DevPassword123!",
    )
    db_session.flush()
    dev_login = client_with_db.post(
        "/api/developer/auth/login",
        json={"username_or_email": "dev_asi08", "password": "DevPassword123!"},
    )
    assert dev_login.status_code == 200

    activity_resp = client_with_db.get(
        "/api/developer/agent-activity", params={"correlation_id": corr_id}
    )
    assert activity_resp.status_code == 200
    invs = activity_resp.json()["agent_invocations"]
    assert len(invs) == 1
    assert invs[0]["metadata"]["causal_chain"][0]["tool_id"] == "create_task"
    assert invs[0]["metadata"]["final_impact"]["termination_reason"] == "completed"

    audit_resp = client_with_db.get(
        "/api/developer/audit-events",
        params={"correlation_id": corr_id, "event_type": "conversation.message.replied"},
    )
    assert audit_resp.status_code == 200
    events = audit_resp.json()["events"]
    assert len(events) == 1
    assert events[0]["metadata"]["causal_chain"][0]["tool_id"] == "create_task"
    assert events[0]["metadata"]["final_impact"]["total_steps"] == 1
