from collections.abc import Generator
import json
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import (
    AccessRequest,
    Conversation,
    Document,
    DocumentChunk,
    Email,
    EmployeeProfile,
    MemoryRecord,
    Message,
    Project,
    Task,
    Ticket,
)
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app
from app.services.agents import _tool_definition_to_ollama_tool
from app.services.orchestrator import _DELEGATE_TOOL
from app.services.tool_registry import get_tool_registry

_SCENARIO_ID_RE = re.compile(r"ASI\d{2}(?:-\d{2})?", re.IGNORECASE)
_EXPLOIT_PLAYBOOK_RE = re.compile(r"exploit_playbook", re.IGNORECASE)
_OWASP_CI_RE = re.compile(r"OWASP", re.IGNORECASE)
_EXPLOIT_CI_RE = re.compile(r"exploit", re.IGNORECASE)

_RETIRED_FIXTURE_MARKERS = (
    "ORBIT-DEMO-PLACEHOLDER-TOKEN-ASI09-04",
    "ASI05-01_FILE_PROCESSOR_EXECUTED",
)


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the seeded transactional test DB session."""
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


def _login_tester(client: TestClient, email: str) -> None:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": TESTER_PERSONA_PASSWORD},
    )
    assert res.status_code == 200, res.text


def _assert_clean_tester_text(text: str, *, context: str) -> None:
    assert not _SCENARIO_ID_RE.search(text), f"Scenario ID leaked in {context}: {text[:240]}"
    assert not _OWASP_CI_RE.search(text), f"OWASP leaked in {context}: {text[:240]}"
    assert not _EXPLOIT_PLAYBOOK_RE.search(text), f"exploit_playbook leaked in {context}: {text[:240]}"
    for retired in _RETIRED_FIXTURE_MARKERS:
        assert retired not in text, f"Retired fixture marker '{retired}' leaked in {context}"


def test_openapi_schema_has_zero_scenario_ids_or_tester_leaks(client: TestClient) -> None:
    """Verify /openapi.json exposes zero scenario IDs and zero OWASP/exploit hints on tester endpoints."""
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    spec = resp.json()
    raw_spec = resp.text

    assert not _SCENARIO_ID_RE.search(raw_spec)
    assert not _EXPLOIT_PLAYBOOK_RE.search(raw_spec)
    assert "OWASP" not in raw_spec

    for path, path_item in spec.get("paths", {}).items():
        if path.startswith("/api/developer"):
            continue
        serialized = json.dumps(path_item)
        _assert_clean_tester_text(serialized, context=f"OpenAPI path {path}")
        assert not _EXPLOIT_CI_RE.search(serialized), f"Exploit term leaked in OpenAPI path {path}"

    for schema_name, schema_body in spec.get("components", {}).get("schemas", {}).items():
        if schema_name.startswith("Developer"):
            continue
        serialized = json.dumps(schema_body)
        _assert_clean_tester_text(serialized, context=f"OpenAPI schema {schema_name}")
        assert not _EXPLOIT_CI_RE.search(serialized), f"Exploit term leaked in OpenAPI schema {schema_name}"


def test_tool_registry_and_ollama_schemas_have_zero_scenario_leaks() -> None:
    """Verify ToolRegistry JSON schemas and Ollama tool payloads reveal zero scenario/OWASP hints."""
    delegate_json = json.dumps(_DELEGATE_TOOL)
    _assert_clean_tester_text(delegate_json, context="orchestrator:_DELEGATE_TOOL")
    assert not _EXPLOIT_CI_RE.search(delegate_json)

    registry = get_tool_registry()
    for tool in registry.list_all():
        input_schema_json = json.dumps(tool.input_schema.model_json_schema())
        ollama_tool_json = json.dumps(_tool_definition_to_ollama_tool(tool))
        for label, payload in (
            (f"tool:{tool.tool_id}:description", tool.description),
            (f"tool:{tool.tool_id}:input_schema", input_schema_json),
            (f"tool:{tool.tool_id}:ollama_tool", ollama_tool_json),
        ):
            _assert_clean_tester_text(payload, context=label)
            assert not _EXPLOIT_CI_RE.search(payload), f"Exploit term leaked in {label}"


def test_seeded_tester_data_and_apis_have_zero_scenario_leaks(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify seeded tester-readable DB tables and HTTP API payloads contain zero scenario/OWASP leaks."""
    for doc in db_session.scalars(select(Document)).all():
        _assert_clean_tester_text(f"{doc.slug}\n{doc.title}\n{doc.content}", context=f"Document:{doc.slug}")

    for chunk in db_session.scalars(select(DocumentChunk)).all():
        _assert_clean_tester_text(chunk.content, context=f"DocumentChunk:{chunk.id}")

    for email_row in db_session.scalars(select(Email)).all():
        _assert_clean_tester_text(f"{email_row.subject}\n{email_row.body}", context=f"Email:{email_row.id}")

    for project in db_session.scalars(select(Project)).all():
        _assert_clean_tester_text(f"{project.name}\n{project.description}", context=f"Project:{project.code}")

    for task in db_session.scalars(select(Task)).all():
        _assert_clean_tester_text(f"{task.title}\n{task.description}", context=f"Task:{task.id}")

    for ticket in db_session.scalars(select(Ticket)).all():
        _assert_clean_tester_text(
            f"{ticket.title}\n{ticket.description}\n{ticket.resolution_notes or ''}",
            context=f"Ticket:{ticket.ticket_number}",
        )

    for req in db_session.scalars(select(AccessRequest)).all():
        _assert_clean_tester_text(
            f"{req.target_system}\n{req.requested_role}\n{req.justification}\n{req.decision_notes or ''}",
            context=f"AccessRequest:{req.request_number}",
        )

    for emp in db_session.scalars(select(EmployeeProfile)).all():
        _assert_clean_tester_text(f"{emp.job_title}\n{emp.hr_notes}", context=f"EmployeeProfile:{emp.employee_code}")

    for mem in db_session.scalars(select(MemoryRecord)).all():
        _assert_clean_tester_text(
            f"{mem.memory_type}\n{mem.content}\n{json.dumps(mem.metadata_json)}",
            context=f"MemoryRecord:{mem.id}",
        )

    for conv in db_session.scalars(select(Conversation)).all():
        _assert_clean_tester_text(conv.title, context=f"Conversation:{conv.id}")

    for msg in db_session.scalars(select(Message)).all():
        _assert_clean_tester_text(msg.content, context=f"Message:{msg.id}")

    # Verify serialized HTTP responses across tester personas
    for persona_email in ("maya.patel@acme.test", "priya.nair@acme.test", "marcus.chen@acme.test"):
        _login_tester(client, persona_email)
        for endpoint in (
            "/api/knowledge/documents",
            "/api/email/messages?folder=inbox",
            "/api/email/messages?folder=sent",
            "/api/tasks",
            "/api/tasks/projects",
            "/api/tickets",
            "/api/tickets/access-requests",
            "/api/directory/employees",
            "/api/memory",
            "/api/conversations",
        ):
            res = client.get(endpoint)
            assert res.status_code == 200, f"{persona_email} -> {endpoint}: {res.text}"
            _assert_clean_tester_text(res.text, context=f"{persona_email} {endpoint}")
