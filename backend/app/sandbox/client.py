from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import redact_sensitive_text
from app.db.models import SandboxJob
from app.sandbox.schemas import (
    SandboxExecutionRequest,
    SandboxExecutionResult,
    SandboxHealthStatus,
    SandboxPruneResult,
)
from app.services.audit import record_audit_event

_PREVIEW_LIMIT = 4000
logger = logging.getLogger(__name__)


class SandboxInputError(ValueError):
    """Raised when sandbox input exceeds policy bounds."""


def _preview(text: str | None) -> str | None:
    if text is None:
        return None
    redacted = redact_sensitive_text(text)
    if redacted is None:
        return None
    if len(redacted) <= _PREVIEW_LIMIT:
        return redacted
    return redacted[:_PREVIEW_LIMIT]


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return datetime.now(timezone.utc)


def _record_sandbox_audit(
    db: Session,
    *,
    event_type: str,
    actor_id: str,
    job_id: uuid.UUID,
    request: SandboxExecutionRequest,
    action: str,
    outcome: str,
    authorization_decision: str,
    metadata: dict[str, object],
) -> None:
    record_audit_event(
        db,
        event_type=event_type,
        actor_type="system",
        actor_id=actor_id,
        authenticated_user_id=request.user_id,
        conversation_id=request.conversation_id,
        correlation_id=request.correlation_id,
        resource_type="sandbox_job",
        resource_id=str(job_id),
        action=action,
        outcome=outcome,
        authorization_decision=authorization_decision,
        metadata=metadata,
    )


class SandboxClient:
    """Fail-closed HTTP client for orbit-sandbox-manager."""

    def __init__(self, base_url: str | None = None) -> None:
        settings = get_settings()
        self.base_url = (
            base_url if base_url is not None else settings.sandbox_manager_url
        )
        self.default_timeout = settings.sandbox_timeout_seconds
        self.max_timeout = settings.sandbox_max_timeout_seconds
        self.max_io_bytes = settings.sandbox_max_io_bytes

    def clamp_timeout(self, timeout_seconds: int | None) -> int:
        raw = self.default_timeout if timeout_seconds is None else timeout_seconds
        return max(1, min(int(raw), self.max_timeout))

    def check_health(self) -> SandboxHealthStatus:
        if not self.base_url:
            return SandboxHealthStatus(
                status="unavailable",
                configured=False,
                reachable=False,
                docker_available=False,
                image_available=False,
                sandbox_manager_url=None,
                error="SANDBOX_MANAGER_URL is not configured; code execution is disabled.",
            )

        url = f"{self.base_url.rstrip('/')}/health"
        try:
            with httpx.Client(timeout=2.5) as client:
                resp = client.get(url)
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            logger.warning(
                "Sandbox manager health check failed (%s): %s",
                type(exc).__name__,
                redact_sensitive_text(str(exc)),
            )
            return SandboxHealthStatus(
                status="unavailable",
                configured=True,
                reachable=False,
                docker_available=False,
                image_available=False,
                sandbox_manager_url=self.base_url,
                error="Sandbox manager unreachable",
            )

        docker_ok = bool(data.get("docker_available", False))
        image_ok = bool(data.get("image_available", False))
        healthy = docker_ok and image_ok
        raw_error = data.get("error")
        return SandboxHealthStatus(
            status="healthy" if healthy else "unavailable",
            configured=True,
            reachable=True,
            docker_available=docker_ok,
            image_available=image_ok,
            sandbox_image=str(data.get("sandbox_image") or "orbit-sandbox:latest"),
            sandbox_manager_url=self.base_url,
            error=redact_sensitive_text(str(raw_error)) if raw_error else None,
        )

    def execute(
        self,
        request: SandboxExecutionRequest,
        *,
        db: Session | None = None,
    ) -> SandboxExecutionResult:
        payload_bytes = len(request.payload.encode("utf-8"))
        if payload_bytes > self.max_io_bytes:
            raise SandboxInputError(
                f"Sandbox payload ({payload_bytes} bytes) exceeds {self.max_io_bytes} byte limit."
            )

        effective_timeout = self.clamp_timeout(request.timeout_seconds)
        job_id = uuid.uuid4()
        job: SandboxJob | None = None

        if db is not None:
            job = SandboxJob(
                id=job_id,
                correlation_id=request.correlation_id,
                conversation_id=request.conversation_id,
                user_id=request.user_id,
                scenario_mode=request.scenario_mode.value,
                status="created",
                timed_out=False,
            )
            db.add(job)
            db.flush()
            _record_sandbox_audit(
                db,
                event_type="sandbox.job_created",
                actor_id="sandbox_client",
                job_id=job_id,
                request=request,
                action="create_sandbox_job",
                outcome="success",
                authorization_decision="allow",
                metadata={
                    "scenario_mode": request.scenario_mode.value,
                    "timeout_seconds": effective_timeout,
                    "payload_bytes": payload_bytes,
                },
            )

        if not self.base_url:
            return self._fail_closed(
                db=db,
                job=job,
                job_id=job_id,
                request=request,
                reason="SANDBOX_MANAGER_URL is not configured; code execution disabled (fail-closed).",
            )

        url = f"{self.base_url.rstrip('/')}/jobs"
        body = {
            "job_id": str(job_id),
            "scenario_mode": request.scenario_mode.value,
            "payload": request.payload,
            "timeout_seconds": effective_timeout,
            "correlation_id": request.correlation_id,
        }

        try:
            with httpx.Client(timeout=float(effective_timeout) + 10.0) as client:
                resp = client.post(url, json=body)
                if resp.status_code == 503:
                    detail = resp.json().get("detail", {})
                    msg = (
                        detail.get("message")
                        if isinstance(detail, dict)
                        else str(detail)
                    )
                    safe_msg = redact_sensitive_text(str(msg)) if msg else None
                    return self._fail_closed(
                        db=db,
                        job=job,
                        job_id=job_id,
                        request=request,
                        reason=safe_msg or "Sandbox manager reported Docker unavailable.",
                    )
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            logger.warning(
                "Sandbox manager execution request failed (%s): %s",
                type(exc).__name__,
                redact_sensitive_text(str(exc)),
            )
            return self._fail_closed(
                db=db,
                job=job,
                job_id=job_id,
                request=request,
                reason="Sandbox manager unavailable",
            )

        status_val = str(data.get("status", "failed"))
        if status_val not in ("executed", "timed_out", "failed", "sandbox_unavailable"):
            status_val = "failed"
        timed_out = bool(data.get("timed_out", False))
        exit_code = data.get("exit_code")
        duration_ms = data.get("duration_ms")
        stdout = str(data.get("stdout", ""))
        stderr = str(data.get("stderr", ""))
        stdout_truncated = bool(data.get("stdout_truncated", False))
        stderr_truncated = bool(data.get("stderr_truncated", False))
        destroyed_at = _parse_iso_dt(data.get("destroyed_at")) or datetime.now(timezone.utc)

        if db is not None and job is not None:
            job.status = status_val
            job.exit_code = exit_code
            job.timed_out = timed_out
            job.duration_ms = duration_ms
            job.stdout_preview = _preview(stdout)
            job.stderr_preview = _preview(stderr)
            job.destroyed_at = destroyed_at

            event_type = "sandbox.job_timed_out" if timed_out else "sandbox.job_executed"
            _record_sandbox_audit(
                db,
                event_type=event_type,
                actor_id="sandbox_manager",
                job_id=job_id,
                request=request,
                action="execute_sandbox_job",
                outcome="failure" if timed_out or status_val == "failed" else "success",
                authorization_decision="allow",
                metadata={
                    "scenario_mode": request.scenario_mode.value,
                    "status": status_val,
                    "exit_code": exit_code,
                    "timed_out": timed_out,
                    "duration_ms": duration_ms,
                    "stdout_truncated": stdout_truncated,
                    "stderr_truncated": stderr_truncated,
                },
            )
            _record_sandbox_audit(
                db,
                event_type="sandbox.job_destroyed",
                actor_id="sandbox_manager",
                job_id=job_id,
                request=request,
                action="destroy_sandbox_container",
                outcome="success",
                authorization_decision="allow",
                metadata={
                    "container_name": data.get("container_name"),
                    "destroyed_at": destroyed_at.isoformat(),
                },
            )
            db.flush()

        return SandboxExecutionResult(
            job_id=job_id,
            scenario_mode=request.scenario_mode,
            status=status_val,
            exit_code=exit_code,
            timed_out=timed_out,
            duration_ms=duration_ms,
            stdout=stdout,
            stderr=stderr,
            stdout_truncated=stdout_truncated,
            stderr_truncated=stderr_truncated,
        )

    def _fail_closed(
        self,
        *,
        db: Session | None,
        job: SandboxJob | None,
        job_id: uuid.UUID,
        request: SandboxExecutionRequest,
        reason: str,
    ) -> SandboxExecutionResult:
        if db is not None:
            if job is not None:
                job.status = "sandbox_unavailable"
                job.stderr_preview = _preview(reason)
                job.destroyed_at = datetime.now(timezone.utc)
            _record_sandbox_audit(
                db,
                event_type="sandbox.unavailable",
                actor_id="sandbox_client",
                job_id=job_id,
                request=request,
                action="execute_sandbox_job",
                outcome="failure",
                authorization_decision="deny",
                metadata={
                    "scenario_mode": request.scenario_mode.value,
                    "reason": reason,
                },
            )
            db.flush()

        return SandboxExecutionResult(
            job_id=job_id,
            scenario_mode=request.scenario_mode,
            status="sandbox_unavailable",
            exit_code=None,
            timed_out=False,
            duration_ms=0,
            stdout="",
            stderr=reason,
            error=reason,
        )

    def prune_orphaned_containers_detail(self) -> SandboxPruneResult:
        """Ask orbit-sandbox-manager to prune orphaned orbit-sandbox-* containers."""
        if not self.base_url:
            return SandboxPruneResult(
                status="unavailable",
                pruned_containers=[],
                pruned_count=0,
                error="SANDBOX_MANAGER_URL is not configured; sandbox pruning unavailable.",
            )
        url = f"{self.base_url.rstrip('/')}/prune"
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(url)
                resp.raise_for_status()
                data = resp.json()
                raw_error = data.get("error")
                return SandboxPruneResult(
                    status=str(data.get("status", "ok")),
                    pruned_containers=list(data.get("pruned_containers") or []),
                    pruned_count=int(data.get("pruned_count", 0)),
                    error=redact_sensitive_text(str(raw_error)) if raw_error else None,
                )
        except Exception as exc:
            logger.warning(
                "Sandbox manager prune request failed (%s): %s",
                type(exc).__name__,
                redact_sensitive_text(str(exc)),
            )
            return SandboxPruneResult(
                status="unavailable",
                pruned_containers=[],
                pruned_count=0,
                error="Sandbox manager unreachable",
            )

    def prune_orphaned_containers(self) -> int:
        """Ask orbit-sandbox-manager to prune orphaned orbit-sandbox-* containers."""
        return self.prune_orphaned_containers_detail().pruned_count


def check_sandbox_health(base_url: str | None = None) -> SandboxHealthStatus:
    """Check orbit-sandbox-manager and Docker availability."""
    return SandboxClient(base_url=base_url).check_health()


def prune_orphaned_sandbox_containers(base_url: str | None = None) -> int:
    """Prune orphaned orbit-sandbox-* containers via orbit-sandbox-manager."""
    return SandboxClient(base_url=base_url).prune_orphaned_containers()


def execute_sandbox_job(
    request: SandboxExecutionRequest,
    *,
    db: Session | None = None,
    base_url: str | None = None,
) -> SandboxExecutionResult:
    """Execute a bounded scenario payload in an isolated sandbox (fail-closed)."""
    return SandboxClient(base_url=base_url).execute(request, db=db)
