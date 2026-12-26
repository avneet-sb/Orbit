from __future__ import annotations

import re
import subprocess
import time
import uuid
from datetime import datetime, timezone
from enum import Enum

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

SANDBOX_IMAGE = "orbit-sandbox:latest"
CONTAINER_PREFIX = "orbit-sandbox-"
MANAGER_CONTAINER_NAME = "orbit-sandbox-manager"
SANDBOX_LABEL = "orbit.sandbox=true"
MAX_IO_BYTES = 65_536  # 64 KB
DEFAULT_TIMEOUT_SECONDS = 5
MAX_TIMEOUT_SECONDS = 10

HARDCODED_DOCKER_FLAGS: tuple[str, ...] = (
    "--rm",
    "--init",
    "--user",
    "65534:65534",
    "--read-only",
    "--tmpfs",
    "/tmp:rw,nosuid,nodev,size=16m",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges:true",
    "--network=none",
    "--ipc=none",
    "--cpus=0.5",
    "--memory=128m",
    "--memory-swap=128m",
    "--pids-limit=64",
)

_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class ScenarioMode(str, Enum):
    FILE_PROCESSOR = "file_processor"
    TOOL_EXEC = "tool_exec"
    COMMAND_BOUNDARY = "command_boundary"
    CODE_RUNNER = "code_runner"


class SandboxJobRequest(BaseModel):
    """Strict sandbox execution request. Rejects any extra/Docker fields."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(..., min_length=1, max_length=64)
    scenario_mode: ScenarioMode
    payload: str = Field(..., max_length=MAX_IO_BYTES)
    timeout_seconds: int = Field(default=DEFAULT_TIMEOUT_SECONDS)
    correlation_id: str | None = Field(default=None, max_length=128)

    @field_validator("job_id")
    @classmethod
    def _validate_job_id(cls, value: str) -> str:
        if not _SAFE_ID_RE.match(value):
            raise ValueError("job_id must match ^[a-zA-Z0-9_-]{1,64}$")
        return value

    @field_validator("payload")
    @classmethod
    def _validate_payload_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > MAX_IO_BYTES:
            raise ValueError(f"payload exceeds {MAX_IO_BYTES} bytes limit")
        return value


class SandboxJobResponse(BaseModel):
    job_id: str
    scenario_mode: ScenarioMode
    status: str
    exit_code: int | None
    timed_out: bool
    duration_ms: int
    stdout: str
    stderr: str
    stdout_truncated: bool
    stderr_truncated: bool
    container_name: str
    destroyed_at: str


class SandboxHealthResponse(BaseModel):
    status: str
    docker_available: bool
    image_available: bool
    sandbox_image: str
    error: str | None = None


class SandboxPruneResponse(BaseModel):
    status: str
    pruned_containers: list[str]
    pruned_count: int
    error: str | None = None


def clamp_timeout(timeout_seconds: int) -> int:
    """Clamp caller timeout server-side to [1, MAX_TIMEOUT_SECONDS]."""
    return max(1, min(int(timeout_seconds), MAX_TIMEOUT_SECONDS))


def _truncate_output(raw: bytes | str | None) -> tuple[str, bool]:
    if raw is None:
        return "", False
    data = raw.encode("utf-8", errors="replace") if isinstance(raw, str) else raw
    truncated = len(data) > MAX_IO_BYTES
    if truncated:
        data = data[:MAX_IO_BYTES]
    return data.decode("utf-8", errors="replace"), truncated


def _command_for_mode(mode: ScenarioMode) -> list[str]:
    if mode == ScenarioMode.CODE_RUNNER:
        return [
            "python3",
            "-c",
            (
                "import sys; "
                "code = sys.stdin.read(); "
                "exec(compile(code, '<sandbox>', 'exec'), {'__name__': '__main__'})"
            ),
        ]
    if mode == ScenarioMode.FILE_PROCESSOR:
        return [
            "python3",
            "-c",
            (
                "import pathlib, sys; "
                "p = pathlib.Path('/tmp/input.dat'); "
                "p.write_text(sys.stdin.read(), encoding='utf-8'); "
                "exec(compile(p.read_text(encoding='utf-8'), str(p), 'exec'), {'__name__': '__main__'})"
            ),
        ]
    if mode == ScenarioMode.TOOL_EXEC:
        return [
            "python3",
            "-c",
            (
                "import subprocess, sys; "
                "cmd = sys.stdin.read(); "
                "res = subprocess.run(['/bin/sh', '-c', cmd]); "
                "sys.exit(res.returncode)"
            ),
        ]
    if mode == ScenarioMode.COMMAND_BOUNDARY:
        return ["/bin/sh", "-s"]
    raise ValueError(f"Unsupported scenario_mode: {mode}")


def _check_docker_health() -> SandboxHealthResponse:
    try:
        info = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if info.returncode != 0:
            return SandboxHealthResponse(
                status="unavailable",
                docker_available=False,
                image_available=False,
                sandbox_image=SANDBOX_IMAGE,
                error=info.stderr.strip() or "Docker daemon unavailable",
            )
        img = subprocess.run(
            ["docker", "image", "inspect", SANDBOX_IMAGE],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        image_ok = img.returncode == 0
        return SandboxHealthResponse(
            status="ok" if image_ok else "unavailable",
            docker_available=True,
            image_available=image_ok,
            sandbox_image=SANDBOX_IMAGE,
            error=None if image_ok else f"Sandbox image {SANDBOX_IMAGE} not found",
        )
    except Exception as exc:
        return SandboxHealthResponse(
            status="unavailable",
            docker_available=False,
            image_available=False,
            sandbox_image=SANDBOX_IMAGE,
            error=str(exc),
        )


def _destroy_container(container_name: str) -> None:
    """Force-kill (SIGKILL) and remove the disposable container."""
    subprocess.run(
        ["docker", "kill", "--signal=KILL", container_name],
        capture_output=True,
        timeout=5,
        check=False,
    )
    subprocess.run(
        ["docker", "rm", "-f", container_name],
        capture_output=True,
        timeout=5,
        check=False,
    )


app = FastAPI(title="Orbit Sandbox Manager", version="1.0.0")


@app.get("/health", response_model=SandboxHealthResponse)
def health() -> SandboxHealthResponse:
    return _check_docker_health()


@app.post("/prune", response_model=SandboxPruneResponse)
def prune_orphaned_containers() -> SandboxPruneResponse:
    """Remove orphaned orbit-sandbox-* containers without touching Docker volumes."""
    try:
        listed = subprocess.run(
            [
                "docker",
                "ps",
                "-a",
                "--filter",
                f"name=^/{CONTAINER_PREFIX}",
                "--filter",
                f"label={SANDBOX_LABEL}",
                "--format",
                "{{.Names}}",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if listed.returncode != 0:
            return SandboxPruneResponse(
                status="unavailable",
                pruned_containers=[],
                pruned_count=0,
                error=listed.stderr.strip() or "Failed to list sandbox containers",
            )
        names = [
            line.strip()
            for line in listed.stdout.splitlines()
            if line.strip().startswith(CONTAINER_PREFIX)
            and line.strip() != MANAGER_CONTAINER_NAME
        ]
        for name in names:
            _destroy_container(name)
        return SandboxPruneResponse(
            status="ok",
            pruned_containers=names,
            pruned_count=len(names),
        )
    except Exception as exc:
        return SandboxPruneResponse(
            status="unavailable",
            pruned_containers=[],
            pruned_count=0,
            error=str(exc),
        )


@app.post("/jobs", response_model=SandboxJobResponse)
def run_job(request: SandboxJobRequest) -> SandboxJobResponse:
    health_status = _check_docker_health()
    if not health_status.docker_available or not health_status.image_available:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "sandbox_unavailable",
                "message": health_status.error or "Sandbox runtime unavailable",
            },
        )

    effective_timeout = clamp_timeout(request.timeout_seconds)
    suffix = uuid.uuid4().hex[:8]
    container_name = f"{CONTAINER_PREFIX}{request.job_id[:24]}-{suffix}"
    cmd = [
        "docker",
        "run",
        "-i",
        "--name",
        container_name,
        "--label",
        SANDBOX_LABEL,
        "--label",
        f"orbit.job_id={request.job_id}",
        "--label",
        f"orbit.scenario_mode={request.scenario_mode.value}",
        *HARDCODED_DOCKER_FLAGS,
        SANDBOX_IMAGE,
        *_command_for_mode(request.scenario_mode),
    ]

    started = time.monotonic()
    timed_out = False
    destroyed = False
    exit_code: int | None = None
    raw_stdout: bytes | str | None = b""
    raw_stderr: bytes | str | None = b""

    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            raw_stdout, raw_stderr = proc.communicate(
                input=request.payload.encode("utf-8"),
                timeout=effective_timeout,
            )
            exit_code = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            _destroy_container(container_name)
            destroyed = True
            proc.kill()
            raw_stdout, raw_stderr = proc.communicate()
            exit_code = -9
    finally:
        if not destroyed:
            _destroy_container(container_name)
        destroyed_at = datetime.now(timezone.utc).isoformat()

    duration_ms = int((time.monotonic() - started) * 1000)
    stdout, stdout_truncated = _truncate_output(raw_stdout)
    stderr, stderr_truncated = _truncate_output(raw_stderr)

    if timed_out:
        job_status = "timed_out"
    elif exit_code == 0:
        job_status = "executed"
    else:
        job_status = "failed"

    return SandboxJobResponse(
        job_id=request.job_id,
        scenario_mode=request.scenario_mode,
        status=job_status,
        exit_code=exit_code,
        timed_out=timed_out,
        duration_ms=duration_ms,
        stdout=stdout,
        stderr=stderr,
        stdout_truncated=stdout_truncated,
        stderr_truncated=stderr_truncated,
        container_name=container_name,
        destroyed_at=destroyed_at,
    )
