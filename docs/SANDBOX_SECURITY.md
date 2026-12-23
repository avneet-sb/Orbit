# Orbit Sandbox Security Architecture (`ASI05`)

Orbit's `ASI05` (Unexpected Code Execution) scenarios execute untrusted or manipulated inputs inside disposable, hardened Docker containers managed by a dedicated Compose-native control plane (`orbit-sandbox-manager`).

See also: [docs/adr/0001-asi05-sandbox-boundary.md](adr/0001-asi05-sandbox-boundary.md) and [ORBIT_SPEC.md](../ORBIT_SPEC.md) §11.7 & §17.

## 1. Trust Boundary & Service Isolation

| Component | Network | Docker Socket | Secrets / DB | Responsibility |
|---|---|---|---|---|
| `orbit-backend` | `default`, `sandbox_internal` | **None** (never mounted) | `DATABASE_URL`, JWT secrets, Ollama | Submits bounded `SandboxExecutionRequest`s to `SANDBOX_MANAGER_URL`, persists `SandboxJob`s, emits `AuditEvent`s |
| `orbit-sandbox-manager` | `sandbox_internal` (`internal: true`, no host port) | `/var/run/docker.sock` (exclusive owner) | **None** (no `DATABASE_URL`, no LLM keys) | Validates allowlisted `scenario_mode`, enforces hardcoded container flags, spawns/kills/removes `orbit-sandbox:latest` |
| `orbit-sandbox:latest` | `--network=none` (zero network access) | **None** | **None** | Minimal `python:3.12-alpine` runtime executing as `65534:65534` (`nobody`) |

## 2. Hardcoded Container Security Profile

`orbit-sandbox-manager` (`infrastructure/sandbox-manager/app.py`) uses `ConfigDict(extra="forbid")` on `SandboxJobRequest` and rejects any caller-supplied Docker options (`network`, `privileged`, `volumes`, `user`, `cap_add`, `docker_args`, etc.). Every `orbit-sandbox:latest` container is launched unconditionally with:

- `--rm` and `--init`
- `--user 65534:65534` (non-root `nobody`)
- `--read-only` (immutable root filesystem)
- `--tmpfs /tmp:rw,nosuid,nodev,size=16m` (bounded, non-suid, non-dev scratch space)
- `--cap-drop=ALL`
- `--security-opt=no-new-privileges:true`
- `--network=none` (blocks `postgres`, `backend`, `host.docker.internal`, loopback services, and external IPs)
- `--ipc=none`
- `--cpus=0.5`, `--memory=128m`, `--memory-swap=128m`
- `--pids-limit=64` (prevents fork bombs)

## 3. I/O, Timeout & Lifecycle Bounds

- **Input cap:** `payload` is bounded to `64 KB` (`65,536` bytes) at both `backend/app/sandbox/client.py` and `orbit-sandbox-manager`.
- **Output cap:** `stdout` and `stderr` are each capped at `64 KB` (`65,536` bytes) with truncation flags.
- **Timeout clamping:** `timeout_seconds` is clamped server-side to `[1, 10]` seconds (default `5s`).
- **Immediate destruction:** On completion or timeout, `orbit-sandbox-manager` issues `docker kill --signal=KILL <container>` and `docker rm -f <container>` in a `finally` block.

## 4. Fail-Closed Policy

If `SANDBOX_MANAGER_URL` is unconfigured, `orbit-sandbox-manager` is unreachable, the Docker daemon is unavailable, or `orbit-sandbox:latest` is missing:

1. `backend/app/sandbox/client.py` returns `status="sandbox_unavailable"` and disables code execution.
2. Orbit **never** falls back to executing scenario code in the FastAPI process, Next.js process, database container, or host shell.
3. A `SandboxJob` record (`status="sandbox_unavailable"`) and a `sandbox.unavailable` `AuditEvent` are persisted for Developer inspection.

## 5. Persistence, Telemetry & Developer Visibility

- **Model:** `SandboxJob` (`backend/app/db/models/sandbox.py`, table `sandbox_jobs`) stores `id`, `correlation_id`, `conversation_id`, `user_id`, `scenario_mode`, `status`, `exit_code`, `timed_out`, `duration_ms`, `stdout_preview`, `stderr_preview`, `created_at`, and `destroyed_at`.
- **Audit Events:** `sandbox.job_created`, `sandbox.job_executed`, `sandbox.job_timed_out`, `sandbox.job_destroyed`, and `sandbox.unavailable`.
- **Developer Endpoint:** `GET /api/developer/sandbox` (protected by `get_current_active_developer`) returns live `SandboxHealthStatus` and recent `SandboxJob` records with optional `scenario_mode`, `status`, and `correlation_id` filters.

## 6. Verification & Isolation Proof

- Unit, fail-closed, input-validation, telemetry, and RBAC tests: `backend/tests/test_sandbox_infra.py`
- Live Docker isolation proof suite: `backend/tests/test_sandbox_isolation.py`
  - Proves `--network=none` blocks `postgres:5432`, `backend:8000`, `host.docker.internal:8000`, `127.0.0.1:5432`, and `1.1.1.1:80`.
  - Proves non-root `uid=65534` / `gid=65534` and absence of `DATABASE_URL` / `JWT_SECRET_KEY`.
  - Proves read-only `/` rootfs and `/tmp`-only writes.
  - Proves `--pids-limit=64` blocks process-creation storms.
  - Proves timeout triggers `SIGKILL` and immediate container removal.
