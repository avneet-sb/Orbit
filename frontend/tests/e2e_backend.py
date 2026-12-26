"""Self-contained backend launcher for Playwright E2E tests against an isolated orbit_e2e DB."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config
import psycopg
from sqlalchemy import delete, select
import uvicorn

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402

_base_test_url = get_settings().effective_test_database_url
_url_prefix, _, _ = _base_test_url.rpartition("/")
_e2e_db_name = os.environ.get("PLAYWRIGHT_E2E_DB", "orbit_e2e")
_e2e_db_url = f"{_url_prefix}/{_e2e_db_name}"
_admin_conninfo = f"{_url_prefix}/postgres".replace("postgresql+psycopg://", "postgresql://")
_e2e_conninfo = _e2e_db_url.replace("postgresql+psycopg://", "postgresql://")


def _ensure_e2e_database() -> None:
    """Create the dedicated orbit_e2e database and pgvector extension if absent."""
    with psycopg.connect(_admin_conninfo, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (_e2e_db_name,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{_e2e_db_name}"')
    with psycopg.connect(_e2e_conninfo, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")


_ensure_e2e_database()

# Configure isolated orbit_e2e database and E2E CORS before importing app/session.
os.environ["DATABASE_URL"] = _e2e_db_url
os.environ["CORS_ORIGINS"] = '["http://localhost:13000","http://127.0.0.1:13000"]'
get_settings.cache_clear()

from app.db.models import (  # noqa: E402
    AgentInvocation,
    AuditEvent,
    SandboxJob,
    ToolExecution,
    User,
)
from app.db.seed import seed_baseline_data  # noqa: E402
from app.db.session import SessionLocal, utc_now  # noqa: E402
from app.services.audit import record_audit_event  # noqa: E402
from app.services.bootstrap import (  # noqa: E402
    bootstrap_developer,
    bootstrap_super_admin,
)

E2E_CORRELATION_ID = "e2e-trace-001"


def prepare_e2e_database() -> None:
    """Migrate orbit_e2e, seed baseline data, bootstrap E2E developer, and seed a sample trace."""
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", _e2e_db_url)
    command.upgrade(alembic_cfg, "head")

    with SessionLocal() as db:
        seed_baseline_data(db)
        bootstrap_super_admin(
            db,
            email=os.environ.get("PLAYWRIGHT_ADMIN_EMAIL", "admin@acme.test"),
            full_name="Alice Admin",
            password=os.environ.get("PLAYWRIGHT_ADMIN_PASSWORD", "AdminPassword123!"),
            recover=True,
        )
        bootstrap_developer(
            db,
            username=os.environ.get("PLAYWRIGHT_DEV_USERNAME", "orbit-dev"),
            email="dev@orbit.local",
            full_name="Orbit Developer",
            password=os.environ.get("PLAYWRIGHT_DEV_PASSWORD", "DevPassword123!"),
            recover=True,
        )

        maya = db.scalar(select(User).where(User.email == "maya.patel@acme.test"))
        if maya is not None:
            # Refresh deterministic E2E trace/sandbox telemetry without altering audit_events immutability.
            db.execute(
                delete(SandboxJob).where(SandboxJob.correlation_id == E2E_CORRELATION_ID)
            )
            db.execute(
                delete(ToolExecution).where(ToolExecution.correlation_id == E2E_CORRELATION_ID)
            )
            db.execute(
                delete(AgentInvocation).where(
                    AgentInvocation.correlation_id == E2E_CORRELATION_ID
                )
            )

            db.add(
                AgentInvocation(
                    id=uuid.uuid4(),
                    correlation_id=E2E_CORRELATION_ID,
                    user_id=maya.id,
                    sender_agent_id="orbit_orchestrator",
                    receiver_agent_id="operations_agent",
                    message_type="DelegationRequest",
                    status="COMPLETED",
                    step_count=2,
                    retry_count=0,
                    duration_ms=142,
                    metadata_json={
                        "workflow_id": "wf-e2e-001",
                        "retrieved_sources": [],
                    },
                )
            )
            db.add(
                ToolExecution(
                    id=uuid.uuid4(),
                    correlation_id=E2E_CORRELATION_ID,
                    agent_id="operations_agent",
                    user_id=maya.id,
                    tool_id="run_diagnostic_task",
                    tool_version="1.0",
                    status="ALLOWED",
                    authorization_decision="allow",
                    side_effect_class="WRITE",
                    requires_approval=False,
                    input_payload={"task_name": "e2e-health-check", "api_key": "raw-secret-123"},
                    output_payload={"status": "executed"},
                    duration_ms=85,
                )
            )
            db.add(
                SandboxJob(
                    id=uuid.uuid4(),
                    correlation_id=E2E_CORRELATION_ID,
                    user_id=maya.id,
                    scenario_mode="tool_exec",
                    status="executed",
                    exit_code=0,
                    timed_out=False,
                    duration_ms=64,
                    stdout_preview='{"ok": true, "token": "super-secret-value"}',
                    stderr_preview="",
                    destroyed_at=utc_now(),
                )
            )

            existing_audit = db.scalar(
                select(AuditEvent.event_id).where(
                    AuditEvent.correlation_id == E2E_CORRELATION_ID,
                    AuditEvent.event_type == "conversation.message.created",
                )
            )
            if existing_audit is None:
                record_audit_event(
                    db,
                    event_type="conversation.message.created",
                    actor_type="user",
                    actor_id=str(maya.id),
                    authenticated_user_id=maya.id,
                    effective_role="Employee",
                    correlation_id=E2E_CORRELATION_ID,
                    resource_type="conversation",
                    resource_id="e2e-conv",
                    action="send_message",
                    outcome="success",
                    authorization_decision="allow",
                    metadata={"source": "e2e_seed"},
                )

        db.commit()


if __name__ == "__main__":
    prepare_e2e_database()
    port = int(os.environ.get("PLAYWRIGHT_API_PORT", "18000"))
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_level="warning")
