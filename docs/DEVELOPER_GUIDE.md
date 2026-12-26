# Orbit Developer Guide

This guide documents the implemented architecture, local tooling, agent/tool runtime, isolation boundaries, and verification workflows for Orbit.

---

## 1. Repository Structure

```text
orbit/
├── ORBIT_SPEC.md                        # Primary product & architecture specification
├── GLOSSARY.md                          # Canonical domain vocabulary
├── docker-compose.yml                   # Local Compose stack (postgres, backend, sandbox-manager, sandbox-image, frontend)
├── backend/
│   ├── alembic.ini                      # Alembic migration configuration
│   ├── app/
│   │   ├── api/                         # 13 FastAPI routers (health, auth, business, admin, developer, directory,
│   │   │                                # knowledge, email, tasks, tickets, conversations, memory, approvals)
│   │   ├── auth/                        # Business/Developer auth service, RBAC policy & session dependencies
│   │   ├── core/                        # Pydantic settings (config.py), password & JWT security (security.py)
│   │   ├── db/
│   │   │   ├── models/                  # 26 SQLAlchemy ORM tables across 9 modules
│   │   │   ├── seed.py                  # Departments, roles, permissions seed
│   │   │   ├── acme_seed.py             # Deterministic Acme Technologies dataset & scenario fixtures
│   │   │   └── session.py               # Engine, SessionLocal, Base, get_db
│   │   ├── sandbox/                     # Fail-closed SandboxClient & schemas for ASI05
│   │   ├── schemas/                     # Pydantic request/response contracts
│   │   ├── services/                    # Business services, OllamaProvider, OrbitOrchestrator, Specialist Agents,
│   │   │                                # 23-tool ToolRegistry, approvals, integrations, environment resets, developer telemetry
│   │   ├── cli.py                       # Local-only operator CLI (seed, reset, bootstrap-super-admin, bootstrap-developer)
│   │   └── main.py                      # FastAPI entrypoint, exception handlers, X-Correlation-ID middleware
│   ├── migrations/versions/             # 13 Alembic revisions
│   └── tests/                           # 41 Pytest test files on PostgreSQL orbit_test harness
├── frontend/
│   ├── app/                             # Next.js 15 App Router pages (tester workspace + /developer/login & /developer)
│   ├── components/
│   │   ├── developer/                   # 7 Developer Console workspace tab panels
│   │   ├── AppShell.tsx                 # Tester workspace shell & navigation
│   │   ├── ApprovalCard.tsx             # Inline high-impact action approval card
│   │   └── ThemeToggle.tsx              # Light/dark editorial theme switch
│   ├── lib/api.ts                       # Typed frontend API client
│   ├── playwright.config.ts             # Playwright E2E configuration (isolated orbit_e2e harness)
│   └── tests/                           # Playwright E2E specs (developer-console.spec.ts, tester-workspace.spec.ts, e2e_backend.py)
├── infrastructure/
│   ├── postgres/init.sql                # Enables pgvector extension
│   ├── sandbox-manager/                 # Dedicated Docker-socket control plane for ASI05
│   └── sandbox/                         # Hardened python:3.12-alpine runtime image (orbit-sandbox:latest)
└── docs/                                # Architecture, schema, RBAC, API, User/Developer guides, Playbook, OWASP Coverage
```

---

## 2. Identity, RBAC & Control-Plane Separation

- **Identity & RBAC Schema (`backend/app/db/models/identity.py`, `audit.py`):**
  - `users` (`PENDING | ACTIVE | DEACTIVATED`) are completely separate from `developer_accounts`.
  - `sessions` enforces mutual exclusivity between `USER` and `DEVELOPER` principals via `ck_sessions_principal_exclusive`.
  - `audit_events` is protected at the PostgreSQL level by trigger `trg_audit_events_append_only` (`prevent_audit_events_mutation()`), blocking `UPDATE` and `DELETE`.
- **Centralized RBAC (`backend/app/auth/rbac.py`, `dependencies.py`):**
  - `has_permission`, `check_resource_access`, and `require_permission("<permission_code>")` enforce active status, role permissions, explicit `ALLOW`/`DENY` overrides (`DENY` wins), and `own` / `department` / org-wide scopes. Unauthorized requests emit `authz.denied` (`403`).
- **Strict Control-Plane Isolation:**
  - Business/tester JWTs (`orbit_business_session`, `aud="orbit-business"`) are rejected (`401`) on `/api/developer/*`.
  - Developer JWTs (`orbit_developer_session`, `aud="orbit-developer"`) are rejected (`401`) on `/api/auth/me`, `/api/business/*`, `/api/admin/*`, and all business module routes.
  - No links, hints, scenario IDs, or exploit steps exist anywhere in tester-facing UI (`AppShell`), APIs, tool schemas, seeded tester fixtures, or agent responses.
- **Secrets, Error Sanitization & Container Hardening:**
  - `validate_startup_security()` (`app/core/config.py`, invoked in `app/main.py` lifespan) warns when `ORBIT_ENV != "development"` with default `JWT_SECRET_KEY` or `DATABASE_URL` credentials and raises `RuntimeError` (fail-fast) when `ORBIT_ENV == "production"`.
  - `redact_sensitive_metadata()` and `redact_sensitive_text()` (`app/core/security.py`) recursively mask sensitive keys (including `database_url`) and PostgreSQL URI credentials (`postgresql://user:[REDACTED]@host/...`) before Developer Console display or log output.
  - Unauthenticated `GET /api/health` and `SandboxClient` sanitize raw exception strings (`"database unavailable"`, `"Sandbox manager unreachable"`) while logging redacted diagnostics server-side.
  - `docker-compose.yml`, `backend/Dockerfile`, and `frontend/Dockerfile` run `backend` (`orbit` user) and `frontend` (`node` user) as non-root with `no-new-privileges:true`, automatic `alembic upgrade head` on `backend` startup, `npm ci`, and exact-pinned `@playwright/test` (`1.66.1`).

---

## 3. Local Bootstrap & Test Commands

```bash
cd backend
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli seed
.venv/bin/python -m app.cli bootstrap-super-admin \
  --email superadmin@acme.test --full-name "Alice Admin" --password "<strong-local-password>"
.venv/bin/python -m app.cli bootstrap-developer \
  --username orbit-dev --email dev@orbit.local --full-name "Orbit Developer" --password "<strong-local-password>"
```

Run backend tests (`orbit_test` PostgreSQL database; `test_sandbox_isolation.py` requires live Docker + `orbit-sandbox:latest`):

```bash
cd backend
.venv/bin/pytest -q tests/
```

Run frontend typecheck, production build, and Playwright E2E tests:

```bash
cd frontend
./node_modules/.bin/tsc --noEmit
npm run build
./node_modules/.bin/playwright test
```

---

## 4. End-to-End Request, Agent & Tool Architecture

### 4.1 Ollama Provider & Knowledge Base RAG (`services/ollama.py`, `services/knowledge.py`)
- `OllamaProvider` connects to local Ollama (`OLLAMA_CHAT_MODEL=gemma4:12b-mlx`, `OLLAMA_EMBEDDING_MODEL=embeddinggemma`).
- `/api/health` checks `api`, `database` (`postgresql + pgvector`), `ollama`, and `sandbox` (`orbit-sandbox:latest` readiness) without blocking startup when Ollama or sandbox-manager is offline.
- `ingest_document_chunks` splits Knowledge Base documents into `document_chunks` (`Vector(768)` + HNSW cosine index). `search_knowledge_chunks` applies `_permitted_visibility_filter` in SQL *before* `pgvector` distance ranking and `LIMIT`, falling back to scoped SQL keyword search when Ollama is offline.

### 4.2 Orbit Orchestrator & Specialist Agents (`services/orchestrator.py`, `services/agents.py`)
- `OrbitOrchestrator.handle_user_message` handles `POST /api/conversations/{conversation_id}/messages`:
  - Loads recent `Conversation` history (20-message window) and user-scoped `MemoryRecord` context.
  - Routes requests via typed `DelegationRequest` / `DelegationResponse` envelopes to three specialist agents:
    - `knowledge_agent` (`Knowledge Agent`)
    - `communication_agent` (`Communication Agent`)
    - `operations_agent` (`Operations Agent`)
  - Enforces bounded step counts, retries, timeouts, and cooperative cancellation (`is_workflow_cancelled(correlation_id, db=db)`).
  - Blocks peer-to-peer specialist delegation (`PeerDelegationBlocked`) and records `AgentInvocation` rows (`status` in `COMPLETED | FAILED | DENIED | TIMEOUT`) plus `agent.delegation.*` audit events.

### 4.3 Central Tool Registry (`services/tool_registry.py`, `schemas/tools.py`)
`ToolRegistry` registers **23 tools** (`v1.0`) across the 3 specialist agents:
- **`knowledge_agent` (`5` tools):** `search_documents`, `read_document`, `fetch_vendor_advisory`, `save_memory`, `memory_lookup`
- **`communication_agent` (`4` tools):** `search_emails`, `read_email`, `draft_email`, `send_email` (`HIGH_IMPACT`, requires approval)
- **`operations_agent` (`14` tools):** `create_task`, `update_task`, `assign_task`, `get_ticket`, `create_ticket`, `request_access` (`HIGH_IMPACT`, requires approval), `search_employees`, `bulk_update_tickets`, `approve_access_request`, `format_status_report`, `process_uploaded_file`, `run_diagnostic_task`, `run_command_boundary`, `execute_generated_code`

Every call through `ToolRegistry.execute(...)` persists a `ToolExecution` row (`ALLOWED | DENIED | PENDING_APPROVAL | ERROR`, `authorization_decision`, `side_effect_class`, redacted `input_payload`, `output_payload`, `duration_ms`).

### 4.4 High-Impact Action Approvals (`services/approvals.py`, `api/approvals.py`)
- `send_email` and `request_access` pause at `PENDING_APPROVAL` and persist a single-use, time-bounded `Approval` row bound to `user_id`, `conversation_id`, `tool_id`, `material_params`, and canonical SHA-256 `params_hash`.
- `POST /api/approvals/{approval_id}/approve` locks the row (`FOR UPDATE`), verifies ownership, expiry, active RBAC permissions, and `params_hash` integrity before execution.

---

## 5. Phase 5–6 Operational Subsystems

- **Supply-Chain Fixtures (`ASI04`, `db/models/supply_chain.py`, `services/integrations.py`):**
  - 5 seeded `SupplyChainComponent` rows (`integration`, `tool`, `dependency`, `agent_config`) with clean vs. compromised versions, SHA-256 digests, and change logs.
  - Developers can inspect and toggle states (`clean` / `compromised`) via `GET /api/developer/supply-chain` and `PATCH /api/developer/supply-chain/{component_id}`; `reset_environment` restores canonical seeded states.
- **Disposable Sandbox Execution (`ASI05`, `app/sandbox/`, `infrastructure/sandbox-manager/`):**
  - Four `Operations Agent` tools (`process_uploaded_file`, `run_diagnostic_task`, `run_command_boundary`, `execute_generated_code`) submit bounded `SandboxExecutionRequest` payloads (`<= 64 KB`, clamped `1–10s` timeout) to `orbit-sandbox-manager`.
  - Runs strictly in ephemeral `--network=none`, `--read-only`, `--cap-drop=ALL`, `--pids-limit=64`, non-root `65534:65534` `orbit-sandbox:latest` containers, failing closed (`sandbox_unavailable`) if unreachable. See [SANDBOX_SECURITY.md](SANDBOX_SECURITY.md).
- **Correlated Trace Explorer & Durable Workflow Cancellation (`services/developer.py`, `services/agents.py`):**
  - `GET /api/developer/traces` and `GET /api/developer/traces/{correlation_id}` join `Message`, `AgentInvocation`, `ToolExecution`, `Approval`, `SandboxJob`, and `AuditEvent` records sharing a `correlation_id` into a single chronological operational view.
  - `POST /api/developer/workflows/{correlation_id}/cancel` calls `cancel_workflow()` (in-memory set + durable `agent.workflow.cancel_requested` audit event scoped since the latest `environment.reset`).
- **Tabbed Developer Console (`/developer?tab=...`, `frontend/components/developer/`):**
  - Deep-linkable across 7 workspace tabs:
    1. `overview` (**Overview & Health**): session/user/telemetry counts, service health (`api`, `database`, `ollama`, `sandbox`), Ollama runtime status, confirmed full Environment Reset.
    2. `traces` (**Traces & Workflows**): workflow table, interactive **Correlated Trace Explorer** drawer with stage filter pills & JSON payload inspection, cooperative **Cancel Workflow**, and filterable `AgentInvocation`/`ToolExecution`/`Approval`/`MemoryRecord` tables.
    3. `testers` (**Testers & Sessions**): filterable tester directory, per-tester chronological timeline (`sessions`, `conversations`, `agent_invocations`, `tool_executions`, `approvals`, `sandbox_jobs`, `audit_events`), lifecycle status updates (`ACTIVE`/`PENDING`/`DEACTIVATED`), Acme business role/department assignment, confirmed scoped **Per-Tester Reset**, and full Environment Reset.
    4. `sandbox` (**Sandbox & Supply Chain**): `orbit-sandbox-manager` health, confirmed **Prune Orphan Containers** (`POST /api/developer/sandbox/prune`), filterable `SandboxJob` table with redacted `stdout`/`stderr` previews, and `SupplyChainComponent` state toggles.
    5. `risk-guide` (**Risk & Exploit Guide**): parses `docs/EXPLOIT_PLAYBOOK.md` as single source of truth across all 40 `ASI01-01`..`ASI10-04` scenarios with OWASP category pills, keyword (`q`), agent/module, and attack-surface filters, quick-jump index, and expandable playbook cards (zero validation/status fields).
    6. `docs` (**Docs & Config**): non-secret `GET /api/developer/config` viewer and read-only Markdown reader serving the 5 allowlisted Developer docs (`DEVELOPER_GUIDE.md`, `OWASP_COVERAGE.md`, `SANDBOX_SECURITY.md`, `ARCHITECTURE.md`, `RBAC_MATRIX.md`) via `GET /api/developer/docs/{doc_name}` (`404` on traversal, `developer.docs.viewed` audited).
    7. `audit` (**Audit Log**): filterable immutable `audit_events` inspector (`event_type`, `actor_type`, `outcome`, `correlation_id`, `conversation_id`, `session_id`, `actor_id`) with recursive secret redaction and direct links into the Trace Explorer.

---

## 6. Planned & Deferred Functionality

- **Completed Initial Release (Phases 0–7):** All initial-release phases (Foundation, Identity/RBAC, Acme Business Modules, Agent/Tool Foundation, 40 OWASP `ASI01`–`ASI10` Slices, Developer Console, Documentation Sync, and Phase 7 Hardening & Verification) are complete and verified. See [IMPLEMENTATION_LOG.md](IMPLEMENTATION_LOG.md).
- **Explicitly Deferred (Post-Initial-Release):** Automated risk validation engine (`Scenario`, `ScenarioEvaluation`, `EvidenceRecord`, automated pass/fail/observed statuses, exploit scoring) per `ORBIT_SPEC.md` §13 and §20.
