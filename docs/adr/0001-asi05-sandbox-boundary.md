# Isolate ASI05 Execution Behind a Dedicated Sandbox Manager

Orbit's `ASI05` (Unexpected Code Execution) scenarios require executing untrusted or manipulated inputs safely without risking the FastAPI backend, PostgreSQL database, host filesystem, or LLM credentials. We decided to isolate all execution behind a dedicated Compose-native `orbit-sandbox-manager` service that owns `/var/run/docker.sock` on an internal-only Docker network and spawns ephemeral, hardened `orbit-sandbox:latest` containers (`--network=none`, `--read-only`, `--user 65534:65534`, `--cap-drop=ALL`, `--pids-limit=64`), with `orbit-backend` failing closed (`sandbox_unavailable`) if the manager or Docker is unreachable.

## Considered Options

- **In-process subprocess / `eval` in `orbit-backend`**: Rejected because it shares `orbit-backend` memory, `DATABASE_URL`, and network access to `orbit-postgres`.
- **Mounting `/var/run/docker.sock` into `orbit-backend` or `--privileged` DinD**: Rejected because Docker socket access is equivalent to host root and violates `ORBIT_SPEC.md` §11.7 and §17.2.
- **Host-side daemon outside Compose**: Rejected as primary because it adds an extra manual host startup step compared to a self-contained Compose service.

## Consequences

- `orbit-backend` never sees `/var/run/docker.sock` and cannot pass arbitrary Docker flags; it submits only an allowlisted `scenario_mode` and bounded input to `SANDBOX_MANAGER_URL`.
- Reset scripts must prune orphaned `orbit-sandbox-*` containers without touching unrelated Docker volumes.
