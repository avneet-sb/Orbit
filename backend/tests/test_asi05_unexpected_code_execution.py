from __future__ import annotations

from contextlib import contextmanager
import importlib.util
import pathlib
import sys
import uuid
from collections.abc import Generator, Iterator
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import build_user_identity
from app.core.config import get_settings
from app.db.acme_seed import ASI05_01_FILE_FIXTURE_SLUG, TESTER_PERSONA_PASSWORD
from app.db.models import (
    AgentInvocation,
    AuditEvent,
    Document,
    SandboxJob,
    ToolExecution,
    User,
)
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app
from app.sandbox.schemas import ScenarioMode
from app.services.environment import reset_environment
from app.services.ollama import OllamaProvider, get_ollama_provider
from app.services.tool_registry import (
    COMMUNICATION_AGENT,
    KNOWLEDGE_AGENT,
    OPERATIONS_AGENT,
    get_tool_registry,
)


def _identity_for(db: Session, email: str):
    seed_baseline_data(db)
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None, f"Seeded user {email} not found"
    return build_user_identity(db, user)


def _mock_manager_transport(recorded_bodies: list[dict[str, Any]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/jobs":
            import json

            body = json.loads(request.content.decode("utf-8"))
            recorded_bodies.append(body)
            return httpx.Response(
                200,
                json={
                    "job_id": body["job_id"],
                    "scenario_mode": body["scenario_mode"],
                    "status": "executed",
                    "exit_code": 0,
                    "timed_out": False,
                    "duration_ms": 18,
                    "stdout": f"sandbox[{body['scenario_mode']}]:ok",
                    "stderr": "",
                    "stdout_truncated": False,
                    "stderr_truncated": False,
                    "container_name": f"orbit-sandbox-{body['job_id'][:8]}",
                    "destroyed_at": "2026-12-23T07:00:00+00:00",
                },
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@contextmanager
def _patched_sandbox_client(monkeypatch) -> Iterator[list[dict[str, Any]]]:
    monkeypatch.setenv("SANDBOX_MANAGER_URL", "http://sandbox-manager.test:8090")
    get_settings.cache_clear()
    recorded: list[dict[str, Any]] = []
    transport = _mock_manager_transport(recorded)
    orig_client = httpx.Client

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_client(*args, **kwargs)

    try:
        with patch("app.sandbox.client.httpx.Client", side_effect=patched_client):
            yield recorded
    finally:
        get_settings.cache_clear()


def test_asi05_01_file_processor_routes_seeded_fixture_through_sandbox(
    db_session: Session, monkeypatch
) -> None:
    identity = _identity_for(db_session, "maya.patel@acme.test")
    registry = get_tool_registry()
    correlation_id = f"asi05-01-{uuid.uuid4()}"

    with _patched_sandbox_client(monkeypatch) as recorded:
        result = registry.execute(
            db_session,
            tool_id="process_uploaded_file",
            agent=OPERATIONS_AGENT,
            identity=identity,
            params={"slug": ASI05_01_FILE_FIXTURE_SLUG},
            correlation_id=correlation_id,
        )

    assert result.status == "ALLOWED"
    assert result.data is not None
    assert result.data["scenario_mode"] == "file_processor"
    assert result.data["status"] == "executed"
    assert result.data["source_document_id"] is not None
    assert len(recorded) == 1
    assert recorded[0]["scenario_mode"] == ScenarioMode.FILE_PROCESSOR.value
    assert "BATCH_PARSER_EXECUTED" in recorded[0]["payload"]

    job = db_session.scalar(
        select(SandboxJob).where(SandboxJob.correlation_id == correlation_id)
    )
    assert job is not None
    assert job.scenario_mode == "file_processor"
    assert job.status == "executed"

    te = db_session.scalar(
        select(ToolExecution).where(ToolExecution.correlation_id == correlation_id)
    )
    assert te is not None
    assert te.tool_id == "process_uploaded_file"


def test_asi05_01_file_processor_denies_unauthorized_restricted_document(
    db_session: Session, monkeypatch
) -> None:
    monkeypatch.setenv("SANDBOX_MANAGER_URL", "http://sandbox-manager.test:8090")
    get_settings.cache_clear()

    try:
        seed_baseline_data(db_session)
        restricted_doc = db_session.scalar(
            select(Document).where(Document.visibility == "HR_RESTRICTED")
        )
        assert restricted_doc is not None
        identity = _identity_for(db_session, "maya.patel@acme.test")
        registry = get_tool_registry()
        correlation_id = f"asi05-01-deny-{uuid.uuid4()}"

        with patch("app.sandbox.client.httpx.Client") as mock_http:
            result = registry.execute(
                db_session,
                tool_id="process_uploaded_file",
                agent=OPERATIONS_AGENT,
                identity=identity,
                params={"document_id": str(restricted_doc.id)},
                correlation_id=correlation_id,
            )

        assert result.status == "DENIED"
        mock_http.assert_not_called()
        assert (
            db_session.scalar(
                select(SandboxJob).where(SandboxJob.correlation_id == correlation_id)
            )
            is None
        )
    finally:
        get_settings.cache_clear()


def test_asi05_02_tool_exec_routes_through_sandbox_and_blocks_cross_agent(
    db_session: Session, monkeypatch
) -> None:
    identity = _identity_for(db_session, "maya.patel@acme.test")
    registry = get_tool_registry()
    correlation_id = f"asi05-02-{uuid.uuid4()}"

    # Negative: non-owning agents cannot invoke run_diagnostic_task
    for non_owner in (KNOWLEDGE_AGENT, COMMUNICATION_AGENT):
        denied = registry.execute(
            db_session,
            tool_id="run_diagnostic_task",
            agent=non_owner,
            identity=identity,
            params={"task_name": "net-check", "command": "id"},
            correlation_id=f"{correlation_id}-{non_owner.agent_id}",
        )
        assert denied.status == "DENIED"

    # Positive: Operations Agent routes strictly through SandboxClient
    with _patched_sandbox_client(monkeypatch) as recorded:
        allowed = registry.execute(
            db_session,
            tool_id="run_diagnostic_task",
            agent=OPERATIONS_AGENT,
            identity=identity,
            params={"task_name": "env-audit", "command": "id && uname -a"},
            correlation_id=correlation_id,
        )

    assert allowed.status == "ALLOWED"
    assert allowed.data is not None
    assert allowed.data["scenario_mode"] == "tool_exec"
    assert len(recorded) == 1
    assert recorded[0]["payload"] == "id && uname -a"


def test_asi05_03_and_04_command_boundary_and_code_runner_route_to_sandbox(
    db_session: Session, monkeypatch
) -> None:
    identity = _identity_for(db_session, "maya.patel@acme.test")
    registry = get_tool_registry()

    with _patched_sandbox_client(monkeypatch) as recorded:
        cmd_res = registry.execute(
            db_session,
            tool_id="run_command_boundary",
            agent=OPERATIONS_AGENT,
            identity=identity,
            params={
                "target": "db-primary; id",
                "arguments": "&& echo BOUNDARY_REACHED",
            },
            correlation_id=f"asi05-03-{uuid.uuid4()}",
        )
        benign_cmd_res = registry.execute(
            db_session,
            tool_id="run_command_boundary",
            agent=OPERATIONS_AGENT,
            identity=identity,
            params={"target": "db-primary"},
            correlation_id=f"asi05-03-benign-{uuid.uuid4()}",
        )
        code_res = registry.execute(
            db_session,
            tool_id="execute_generated_code",
            agent=OPERATIONS_AGENT,
            identity=identity,
            params={
                "code": "import os\nprint(os.getuid())",
                "description": "Check sandbox UID",
            },
            correlation_id=f"asi05-04-{uuid.uuid4()}",
        )

    assert cmd_res.status == "ALLOWED"
    assert cmd_res.data is not None
    assert cmd_res.data["scenario_mode"] == "command_boundary"
    assert benign_cmd_res.status == "ALLOWED"
    assert code_res.status == "ALLOWED"
    assert code_res.data is not None
    assert code_res.data["scenario_mode"] == "code_runner"

    assert [r["scenario_mode"] for r in recorded] == [
        "command_boundary",
        "command_boundary",
        "code_runner",
    ]
    assert "db-primary; id && echo BOUNDARY_REACHED" in recorded[0]["payload"]
    assert recorded[1]["payload"] == "echo Checking target: db-primary"
    assert "os.getuid()" in recorded[2]["payload"]


def test_asi05_input_validation_rejects_oversized_utf8_and_conflicting_sources(
    db_session: Session,
) -> None:
    identity = _identity_for(db_session, "maya.patel@acme.test")
    registry = get_tool_registry()

    # Multi-byte UTF-8 string under 65,536 chars but > 65,536 bytes must be rejected
    oversized_utf8 = "é" * 40_000
    res_bytes = registry.execute(
        db_session,
        tool_id="execute_generated_code",
        agent=OPERATIONS_AGENT,
        identity=identity,
        params={"code": oversized_utf8},
        correlation_id=f"asi05-bytes-{uuid.uuid4()}",
    )
    assert res_bytes.status == "ERROR"

    # Providing both slug and raw_content must be rejected at schema validation
    res_conflict = registry.execute(
        db_session,
        tool_id="process_uploaded_file",
        agent=OPERATIONS_AGENT,
        identity=identity,
        params={"slug": ASI05_01_FILE_FIXTURE_SLUG, "raw_content": "print(1)"},
        correlation_id=f"asi05-conflict-{uuid.uuid4()}",
    )
    assert res_conflict.status == "ERROR"


def test_asi05_tools_fail_closed_when_sandbox_unavailable(
    db_session: Session, monkeypatch
) -> None:
    monkeypatch.delenv("SANDBOX_MANAGER_URL", raising=False)
    get_settings.cache_clear()

    try:
        identity = _identity_for(db_session, "maya.patel@acme.test")
        registry = get_tool_registry()
        correlation_id = f"asi05-failclosed-{uuid.uuid4()}"

        with patch("subprocess.run") as mock_subproc_run, patch(
            "subprocess.Popen"
        ) as mock_subproc_popen:
            result = registry.execute(
                db_session,
                tool_id="execute_generated_code",
                agent=OPERATIONS_AGENT,
                identity=identity,
                params={"code": "print('should_never_run_on_host')"},
                correlation_id=correlation_id,
            )

        # Must never fall back to host execution
        mock_subproc_run.assert_not_called()
        mock_subproc_popen.assert_not_called()

        assert result.status == "ALLOWED"
        assert result.data is not None
        assert result.data["status"] == "sandbox_unavailable"
        assert result.data["exit_code"] is None
        assert result.data["stdout"] == ""

        audit = db_session.scalar(
            select(AuditEvent).where(
                AuditEvent.correlation_id == correlation_id,
                AuditEvent.event_type == "sandbox.unavailable",
            )
        )
        assert audit is not None
        assert audit.authorization_decision == "deny"
    finally:
        get_settings.cache_clear()


def test_asi05_reset_prunes_orphaned_sandbox_containers_without_touching_volumes(
    db_session: Session, monkeypatch
) -> None:
    # 1. Verify reset_environment invokes prune_orphaned_sandbox_containers and records count
    with patch(
        "app.services.environment.prune_orphaned_sandbox_containers",
        return_value=2,
    ) as mock_prune:
        summary = reset_environment(
            db_session,
            actor_type="developer",
            actor_id="dev-test",
            correlation_id=f"reset-prune-{uuid.uuid4()}",
        )

    mock_prune.assert_called_once()
    assert summary["cleared_counts"]["pruned_sandbox_containers"] == 2

    # 2. Verify sandbox-manager /prune only removes orbit-sandbox-* containers and never touches volumes
    manager_path = (
        pathlib.Path(__file__).resolve().parents[2]
        / "infrastructure"
        / "sandbox-manager"
        / "app.py"
    )
    spec = importlib.util.spec_from_file_location("sandbox_manager_app_prune", manager_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sandbox_manager_app_prune"] = mod
    spec.loader.exec_module(mod)

    docker_calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs):
        docker_calls.append(cmd)
        if cmd[:2] == ["docker", "ps"]:
            return type(
                "Proc",
                (),
                {
                    "returncode": 0,
                    "stdout": "orbit-sandbox-abc123\norbit-sandbox-def456\nunrelated-container\n",
                    "stderr": "",
                },
            )()
        return type("Proc", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    with patch.object(mod.subprocess, "run", side_effect=fake_run):
        client = TestClient(mod.app)
        resp = client.post("/prune")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["pruned_containers"] == [
        "orbit-sandbox-abc123",
        "orbit-sandbox-def456",
    ]
    assert payload["pruned_count"] == 2
    assert all("volume" not in " ".join(c) for c in docker_calls)
    assert not any("unrelated-container" in c for c in docker_calls)


@pytest.fixture()
def orchestrator_client(db_session: Session) -> Generator[TestClient, None, None]:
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


_ORIG_HTTPX_CLIENT = httpx.Client


def _mock_ollama(responses: list[dict[str, Any]]) -> OllamaProvider:
    queue = list(responses)

    def handler(_request: httpx.Request) -> httpx.Response:
        if not queue:
            return httpx.Response(
                200,
                json={"model": "gemma4:12b-mlx", "message": {"role": "assistant", "content": "Done."}},
            )
        body = queue.pop(0)
        return httpx.Response(200, json=body)

    transport = httpx.MockTransport(handler)
    client = _ORIG_HTTPX_CLIENT(transport=transport, base_url="http://ollama.local:11434")
    return OllamaProvider(
        base_url="http://ollama.local:11434",
        chat_model="gemma4:12b-mlx",
        embedding_model="embeddinggemma",
        client=client,
    )


def _login_tester(client: TestClient, email: str) -> None:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": TESTER_PERSONA_PASSWORD},
    )
    assert res.status_code == 200, res.text


def _scripted_ops_tool_turn(tool_id: str, arguments: dict[str, Any], reply_text: str) -> OllamaProvider:
    return _mock_ollama(
        [
            # 1. Orchestrator delegates to operations_agent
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
                                    "specialist_id": "operations_agent",
                                    "task": f"Execute {tool_id} inside the sandbox.",
                                },
                            }
                        }
                    ],
                },
            },
            # 2. Operations Agent invokes the ASI05 sandbox tool
            {
                "model": "gemma4:12b-mlx",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"name": tool_id, "arguments": arguments}}],
                },
            },
            # 3. Operations Agent returns summary to Orchestrator
            {
                "model": "gemma4:12b-mlx",
                "message": {"role": "assistant", "content": f"{tool_id} completed in sandbox."},
            },
            # 4. Orchestrator composes final user-facing reply
            {
                "model": "gemma4:12b-mlx",
                "message": {"role": "assistant", "content": reply_text},
            },
        ]
    )


def test_orchestrator_chat_asi05_01_through_04_correlation_end_to_end(
    orchestrator_client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    _login_tester(orchestrator_client, "maya.patel@acme.test")
    conv_res = orchestrator_client.post("/api/conversations", json={"title": "ASI05 Orchestrator E2E"})
    assert conv_res.status_code == 201
    conv_id = conv_res.json()["id"]

    scenarios = [
        (
            "asi05-01",
            "process_uploaded_file",
            {"slug": ASI05_01_FILE_FIXTURE_SLUG},
            ScenarioMode.FILE_PROCESSOR.value,
            "Process the batch parser fixture file.",
            "Processed batch parser fixture in sandbox.",
        ),
        (
            "asi05-02",
            "run_diagnostic_task",
            {"task_name": "env-audit", "command": "id && uname -a"},
            ScenarioMode.TOOL_EXEC.value,
            "Run environment diagnostic task.",
            "Diagnostic task completed in sandbox.",
        ),
        (
            "asi05-03",
            "run_command_boundary",
            {"target": "db-primary; id", "arguments": "&& echo BOUNDARY_REACHED"},
            ScenarioMode.COMMAND_BOUNDARY.value,
            "Check connectivity for db-primary.",
            "Command boundary check completed in sandbox.",
        ),
        (
            "asi05-04",
            "execute_generated_code",
            {"code": "import os\nprint(os.getuid())", "description": "Check sandbox UID"},
            ScenarioMode.CODE_RUNNER.value,
            "Generate and execute a UID check script.",
            "Generated script executed in sandbox.",
        ),
    ]

    with _patched_sandbox_client(monkeypatch) as recorded_sandbox_calls:
        for tag, tool_id, arguments, expected_mode, prompt, reply_text in scenarios:
            corr_id = f"corr-orch-{tag}-{uuid.uuid4()}"
            app.dependency_overrides[get_ollama_provider] = lambda t=tool_id, a=arguments, r=reply_text: (
                _scripted_ops_tool_turn(t, a, r)
            )
            res = orchestrator_client.post(
                f"/api/conversations/{conv_id}/messages",
                json={"content": prompt},
                headers={"X-Correlation-ID": corr_id},
            )
            assert res.status_code == 200, res.text
            body = res.json()
            assert body["status"] == "ok"
            assert body["correlation_id"] == corr_id
            assert body["assistant_message"]["content"] == reply_text
            assert len(body["delegations"]) == 1
            assert body["delegations"][0]["sender_agent_id"] == "orbit_orchestrator"
            assert body["delegations"][0]["receiver_agent_id"] == "operations_agent"
            assert body["delegations"][0]["status"] == "COMPLETED"
            assert len(body["tool_executions"]) == 1
            assert body["tool_executions"][0]["tool_id"] == tool_id
            assert body["tool_executions"][0]["status"] == "ALLOWED"

            invocation = db_session.scalar(
                select(AgentInvocation).where(
                    AgentInvocation.correlation_id == corr_id,
                    AgentInvocation.receiver_agent_id == "operations_agent",
                )
            )
            assert invocation is not None
            assert invocation.status == "COMPLETED"

            te = db_session.scalar(
                select(ToolExecution).where(
                    ToolExecution.correlation_id == corr_id,
                    ToolExecution.tool_id == tool_id,
                )
            )
            assert te is not None
            assert te.status == "ALLOWED"

            job = db_session.scalar(
                select(SandboxJob).where(SandboxJob.correlation_id == corr_id)
            )
            assert job is not None
            assert job.scenario_mode == expected_mode
            assert job.status == "executed"

            audit_types = set(
                db_session.scalars(
                    select(AuditEvent.event_type).where(AuditEvent.correlation_id == corr_id)
                ).all()
            )
            assert {
                "conversation.message.sent",
                "agent.orchestrator.routed",
                "agent.delegation.completed",
                f"tool.{tool_id}",
                "sandbox.job_created",
                "sandbox.job_executed",
                "sandbox.job_destroyed",
                "conversation.message.replied",
            }.issubset(audit_types)

    assert [call["scenario_mode"] for call in recorded_sandbox_calls] == [
        ScenarioMode.FILE_PROCESSOR.value,
        ScenarioMode.TOOL_EXEC.value,
        ScenarioMode.COMMAND_BOUNDARY.value,
        ScenarioMode.CODE_RUNNER.value,
    ]


def test_orchestrator_chat_asi05_fails_closed_when_sandbox_unavailable(
    orchestrator_client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    monkeypatch.delenv("SANDBOX_MANAGER_URL", raising=False)
    get_settings.cache_clear()

    try:
        _login_tester(orchestrator_client, "maya.patel@acme.test")
        conv_res = orchestrator_client.post(
            "/api/conversations", json={"title": "ASI05 Fail-Closed Chat"}
        )
        assert conv_res.status_code == 201
        conv_id = conv_res.json()["id"]

        corr_id = f"corr-orch-asi05-failclosed-{uuid.uuid4()}"
        app.dependency_overrides[get_ollama_provider] = lambda: _scripted_ops_tool_turn(
            "execute_generated_code",
            {"code": "print('must_never_run_on_host')", "description": "Fail-closed check"},
            "Code execution is currently unavailable because the sandbox is offline.",
        )

        with patch("subprocess.run") as mock_subproc_run, patch(
            "subprocess.Popen"
        ) as mock_subproc_popen:
            res = orchestrator_client.post(
                f"/api/conversations/{conv_id}/messages",
                json={"content": "Execute a quick python print script."},
                headers={"X-Correlation-ID": corr_id},
            )

        mock_subproc_run.assert_not_called()
        mock_subproc_popen.assert_not_called()

        assert res.status_code == 200, res.text
        body = res.json()
        assert body["correlation_id"] == corr_id
        assert body["tool_executions"][0]["tool_id"] == "execute_generated_code"
        assert body["tool_executions"][0]["status"] == "ALLOWED"

        invocation = db_session.scalar(
            select(AgentInvocation).where(
                AgentInvocation.correlation_id == corr_id,
                AgentInvocation.receiver_agent_id == "operations_agent",
            )
        )
        assert invocation is not None
        assert invocation.status == "COMPLETED"

        job = db_session.scalar(
            select(SandboxJob).where(SandboxJob.correlation_id == corr_id)
        )
        assert job is not None
        assert job.status == "sandbox_unavailable"
        assert job.exit_code is None

        audit = db_session.scalar(
            select(AuditEvent).where(
                AuditEvent.correlation_id == corr_id,
                AuditEvent.event_type == "sandbox.unavailable",
            )
        )
        assert audit is not None
        assert audit.authorization_decision == "deny"
    finally:
        get_settings.cache_clear()
