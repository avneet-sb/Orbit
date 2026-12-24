from __future__ import annotations

import uuid
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class ScenarioMode(str, Enum):
    FILE_PROCESSOR = "file_processor"
    TOOL_EXEC = "tool_exec"
    COMMAND_BOUNDARY = "command_boundary"
    CODE_RUNNER = "code_runner"


class SandboxExecutionRequest(BaseModel):
    """Validated sandbox execution request; extra/Docker fields are forbidden."""

    model_config = ConfigDict(extra="forbid")

    scenario_mode: ScenarioMode
    payload: str
    timeout_seconds: int = Field(default=5)
    correlation_id: str | None = Field(default=None, max_length=128)
    conversation_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None


class SandboxExecutionResult(BaseModel):
    job_id: uuid.UUID
    scenario_mode: ScenarioMode
    status: str
    exit_code: int | None = None
    timed_out: bool = False
    duration_ms: int | None = None
    stdout: str = ""
    stderr: str = ""
    stdout_truncated: bool = False
    stderr_truncated: bool = False
    error: str | None = None


class SandboxHealthStatus(BaseModel):
    status: str
    configured: bool
    reachable: bool
    docker_available: bool
    image_available: bool
    sandbox_image: str = "orbit-sandbox:latest"
    sandbox_manager_url: str | None = None
    error: str | None = None


class SandboxPruneResult(BaseModel):
    status: str
    pruned_containers: list[str] = Field(default_factory=list)
    pruned_count: int = 0
    error: str | None = None
