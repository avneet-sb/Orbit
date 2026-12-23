from __future__ import annotations

import importlib.util
import sys
import uuid
from collections.abc import Generator
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import AuditEvent, SandboxJob
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app
from app.sandbox import (
    SandboxClient,
    SandboxExecutionRequest,
    SandboxInputError,
    ScenarioMode,
    execute_sandbox_job,
)
from app.services.bootstrap import bootstrap_developer

REPO_ROOT = Path(__file__).resolve().parents[2]
MANAGER_APP_PATH = REPO_ROOT / "infrastructure" / "sandbox-manager" / "app.py"


def _load_manager_module():
    spec = importlib.util.spec_from_file_location("orbit_sandbox_manager_app", MANAGER_APP_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["orbit_sandbox_manager_app"] = module
    spec.loader.exec_module(module)
    return module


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


def test_sandbox_client_fails_closed_when_unconfigured(db_session: Session) -> None:
    req = SandboxExecutionRequest(
        scenario_mode=ScenarioMode.CODE_RUNNER,
        payload="print('should-not-run')",
        correlation_id="corr-unconfigured",
    )
    result = execute_sandbox_job(req, db=db_session, base_url="")

    assert result.status == "sandbox_unavailable"
    assert result.exit_code is None
    assert "should-not-run" not in result.stdout

    job = db_session.scalar(select(SandboxJob).where(SandboxJob.id == result.job_id))
    assert job is not None
    assert job.status == "sandbox_unavailable"
    assert job.correlation_id == "corr-unconfigured"

    events = db_session.scalars(
        select(AuditEvent)
        .where(AuditEvent.resource_id == str(result.job_id))
    ).all()
    event_types = [e.event_type for e in events]
    assert "sandbox.job_created" in event_types
    assert "sandbox.unavailable" in event_types


def test_sandbox_client_fails_closed_when_manager_unreachable(db_session: Session) -> None:
    req = SandboxExecutionRequest(
        scenario_mode=ScenarioMode.COMMAND_BOUNDARY,
        payload="id",
        correlation_id="corr-unreachable",
    )
    with patch("app.sandbox.client.httpx.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.post.side_effect = httpx.ConnectError("Connection refused")
        mock_client_cls.return_value.__enter__.return_value = mock_client

        result = execute_sandbox_job(
            req, db=db_session, base_url="http://sandbox-manager:8090"
        )

    assert result.status == "sandbox_unavailable"
    assert "unavailable" in (result.error or "").lower()

    events = db_session.scalars(
        select(AuditEvent).where(AuditEvent.resource_id == str(result.job_id))
    ).all()
    assert any(e.event_type == "sandbox.unavailable" for e in events)


def test_sandbox_client_rejects_oversized_payload_and_clamps_timeout(
    db_session: Session,
) -> None:
    client = SandboxClient(base_url="http://sandbox-manager:8090")
    assert client.clamp_timeout(0) == 1
    assert client.clamp_timeout(999) == 10
    assert client.clamp_timeout(5) == 5

    oversized = "A" * 65_537
    req = SandboxExecutionRequest(
        scenario_mode=ScenarioMode.CODE_RUNNER,
        payload=oversized,
    )
    with pytest.raises(SandboxInputError):
        client.execute(req, db=db_session)


def test_sandbox_requests_reject_caller_docker_flags() -> None:
    with pytest.raises(ValidationError):
        SandboxExecutionRequest(
            scenario_mode=ScenarioMode.CODE_RUNNER,
            payload="print(1)",
            network="host",  # type: ignore[call-arg]
        )

    manager_mod = _load_manager_module()
    manager_client = TestClient(manager_mod.app)
    for bad_field in ("network", "privileged", "volumes", "user", "cap_add", "docker_args"):
        resp = manager_client.post(
            "/jobs",
            json={
                "job_id": "test-job-1",
                "scenario_mode": "code_runner",
                "payload": "print(1)",
                bad_field: "evil",
            },
        )
        assert resp.status_code == 422, f"Expected 422 for extra field {bad_field}"


def test_sandbox_client_persists_executed_and_timed_out_telemetry(
    db_session: Session,
) -> None:
    req = SandboxExecutionRequest(
        scenario_mode=ScenarioMode.CODE_RUNNER,
        payload="print('ok')",
        timeout_seconds=3,
        correlation_id="corr-exec-ok",
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "job_id": "ignored",
        "scenario_mode": "code_runner",
        "status": "executed",
        "exit_code": 0,
        "timed_out": False,
        "duration_ms": 42,
        "stdout": "ok\n",
        "stderr": "",
        "stdout_truncated": False,
        "stderr_truncated": False,
        "container_name": "orbit-sandbox-test-1234",
        "destroyed_at": "2026-12-23T12:00:00+00:00",
    }

    with patch("app.sandbox.client.httpx.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.post.return_value = mock_resp
        mock_client_cls.return_value.__enter__.return_value = mock_client

        result = execute_sandbox_job(
            req, db=db_session, base_url="http://sandbox-manager:8090"
        )

    assert result.status == "executed"
    assert result.exit_code == 0
    assert result.stdout == "ok\n"

    job = db_session.scalar(select(SandboxJob).where(SandboxJob.id == result.job_id))
    assert job is not None
    assert job.status == "executed"
    assert job.exit_code == 0
    assert job.duration_ms == 42
    assert job.destroyed_at is not None

    event_types = [
        e.event_type
        for e in db_session.scalars(
            select(AuditEvent).where(AuditEvent.resource_id == str(result.job_id))
        ).all()
    ]
    assert "sandbox.job_created" in event_types
    assert "sandbox.job_executed" in event_types
    assert "sandbox.job_destroyed" in event_types

    # Timeout telemetry path
    timeout_req = SandboxExecutionRequest(
        scenario_mode=ScenarioMode.COMMAND_BOUNDARY,
        payload="sleep 30",
        timeout_seconds=1,
        correlation_id="corr-timeout",
    )
    mock_timeout_resp = MagicMock()
    mock_timeout_resp.status_code = 200
    mock_timeout_resp.json.return_value = {
        "job_id": "ignored",
        "scenario_mode": "command_boundary",
        "status": "timed_out",
        "exit_code": -9,
        "timed_out": True,
        "duration_ms": 1005,
        "stdout": "",
        "stderr": "",
        "stdout_truncated": False,
        "stderr_truncated": False,
        "container_name": "orbit-sandbox-test-5678",
        "destroyed_at": "2026-12-23T12:00:05+00:00",
    }
    with patch("app.sandbox.client.httpx.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.post.return_value = mock_timeout_resp
        mock_client_cls.return_value.__enter__.return_value = mock_client

        timeout_res = execute_sandbox_job(
            timeout_req, db=db_session, base_url="http://sandbox-manager:8090"
        )

    assert timeout_res.status == "timed_out"
    assert timeout_res.timed_out is True
    timeout_events = [
        e.event_type
        for e in db_session.scalars(
            select(AuditEvent).where(AuditEvent.resource_id == str(timeout_res.job_id))
        ).all()
    ]
    assert "sandbox.job_timed_out" in timeout_events
    assert "sandbox.job_destroyed" in timeout_events


def test_developer_sandbox_endpoint_auth_and_filtering(
    client_with_db: TestClient, db_session: Session
) -> None:
    seed_baseline_data(db_session)
    bootstrap_developer(
        db_session,
        username="dev_sandbox_test",
        email="dev_sandbox@orbit.local",
        full_name="Dev Sandbox",
        password="DevPassword123!",
    )
    db_session.add(
        SandboxJob(
            id=uuid.uuid4(),
            correlation_id="corr-dev-sandbox-1",
            scenario_mode="code_runner",
            status="executed",
            exit_code=0,
            timed_out=False,
            duration_ms=15,
            stdout_preview="hello",
        )
    )
    db_session.add(
        SandboxJob(
            id=uuid.uuid4(),
            correlation_id="corr-dev-sandbox-2",
            scenario_mode="file_processor",
            status="sandbox_unavailable",
            timed_out=False,
            duration_ms=0,
            stderr_preview="unavailable",
        )
    )
    db_session.flush()

    # Unauthenticated rejected
    assert client_with_db.get("/api/developer/sandbox").status_code == 401

    # Business user rejected
    login_resp = client_with_db.post(
        "/api/auth/login",
        json={"email": "maya.patel@acme.test", "password": TESTER_PERSONA_PASSWORD},
    )
    assert login_resp.status_code == 200
    assert client_with_db.get("/api/developer/sandbox").status_code in (401, 403)

    # Developer login succeeds
    dev_login = client_with_db.post(
        "/api/developer/auth/login",
        json={"username_or_email": "dev_sandbox_test", "password": "DevPassword123!"},
    )
    assert dev_login.status_code == 200

    resp = client_with_db.get("/api/developer/sandbox?scenario_mode=code_runner")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "health" in body
    assert body["total_jobs"] >= 1
    assert all(j["scenario_mode"] == "code_runner" for j in body["recent_jobs"])
