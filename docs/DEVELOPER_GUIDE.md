# Orbit Developer Guide

This guide documents the implemented architecture, local tooling, and verification workflows for Orbit.

## 1. Repository Structure

```text
orbit/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers (health.py, auth.py, business.py)
│   │   ├── auth/           # Business auth service & session dependencies
│   │   ├── core/           # Config (config.py), password & JWT security (security.py)
│   │   ├── db/
│   │   │   ├── models/     # SQLAlchemy ORM models (identity.py, audit.py)
│   │   │   ├── seed.py     # Deterministic Acme departments, roles & permissions seed
│   │   │   └── session.py  # Engine, SessionLocal, Base, get_db
│   │   ├── schemas/        # Pydantic request/response schemas (auth.py)
│   │   ├── services/       # audit.py, bootstrap.py
│   │   ├── cli.py          # Local-only operator CLI (seed, bootstrap-super-admin, bootstrap-developer)
│   │   └── main.py         # FastAPI application entrypoint + correlation ID middleware
│   ├── migrations/         # Alembic migrations
│   └── tests/              # Pytest suite (PostgreSQL orbit_test harness)
├── frontend/               # Next.js + TypeScript UI (/login, /register, /pending, /dashboard, module shells)
├── infrastructure/         # PostgreSQL + pgvector init scripts
└── docs/                   # Developer, RBAC, schema, and implementation docs
```

## 2. Implemented Foundations (Phase 0 & Phase 1 Ticket 01)

### Identity, RBAC & Audit Schema
- Normalized PostgreSQL tables managed via Alembic (`backend/migrations/versions/6d2f01bb97cb_identity_rbac_and_audit_foundation.py`).
- Business accounts (`users`) support `PENDING`, `ACTIVE`, and `DEACTIVATED` states.
- Developer accounts (`developer_accounts`) are stored in a separate table and never share business role assignments.
- Server-side `sessions` enforce mutual exclusivity between `USER` and `DEVELOPER` principals at the database constraint level.
- `audit_events` implements Section 12.2 common fields, `schema_version`, and a PostgreSQL trigger (`trg_audit_events_append_only`) preventing `UPDATE` or `DELETE`.

### Deterministic Seed & Local Bootstrap CLI
No HTTP bootstrap endpoints exist. All initial account provisioning happens locally via `backend/app/cli.py`:

```bash
cd backend

# 1. Apply migrations
.venv/bin/alembic upgrade head

# 2. Seed departments, 5 business roles, and baseline permissions (idempotent)
.venv/bin/python -m app.cli seed

# 3. Bootstrap first Super Admin (refuses duplicates unless --recover is passed)
.venv/bin/python -m app.cli bootstrap-super-admin \
  --email superadmin@acme.test \
  --full-name "Alice Admin" \
  --password "<strong-local-password>"

# 4. Bootstrap initial Developer account (refuses duplicates unless --recover is passed)
.venv/bin/python -m app.cli bootstrap-developer \
  --username dev_lead \
  --email dev@orbit.local \
  --full-name "Orbit Developer" \
  --password "<strong-local-password>"
```

Environment variables (`ORBIT_BOOTSTRAP_ADMIN_*` and `ORBIT_BOOTSTRAP_DEV_*`) are also supported.

### PostgreSQL Test Harness (`orbit_test`)
- `backend/tests/conftest.py` applies Alembic migrations once per session to `orbit_test` (`TEST_DATABASE_URL`) and wraps each test in a rolled-back transaction/savepoint.
- Run tests:
  ```bash
  cd backend
  .venv/bin/pytest -v
  ```

### Business Auth, Session Lifecycle & Tester Shell (Phase 1 Ticket 02)
- **Registration (`POST /api/auth/register`):** Creates `User` in `PENDING` status with scrypt password hashing (`backend/app/core/security.py`). `RegisterRequest` uses `extra="forbid"` to reject any client-supplied role, status, or privilege fields.
- **Session Auth (`POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`):** Issues an `HttpOnly` JWT cookie (`orbit_business_session`, `aud="orbit-business"`, `iss="orbit"`) bound to a server-side `sessions` row (`token_hash` = SHA-256). `get_current_active_user` checks both `sessions.revoked_at`/`expires_at` and live `users.status == "ACTIVE"` on every request so deactivated users are immediately rejected.
- **Correlation & Audit:** `correlation_id_middleware` in `backend/app/main.py` attaches `X-Correlation-ID` to every request/response. Registration, login (success/failure/denied), and logout emit durable `audit_events` with `session_id` and `correlation_id`.
- **Frontend Tester Shell:** `/login`, `/register`, `/pending`, `/dashboard`, `/admin/users`, and module placeholders (`/chat`, `/knowledge`, `/email`, `/tasks`, `/tickets`, `/directory`) built with the design-system tokens in `frontend/app/globals.css`.

### Centralized RBAC Policy Layer & Super Admin Management (Phase 1 Ticket 03)
- **Centralized Policy (`backend/app/auth/rbac.py` & `backend/app/auth/dependencies.py`):** `has_permission`, `check_resource_access`, and `require_permission("<permission_code>")` enforce active account status, action-level permissions, and `own` / `department` / org-wide scopes, denying by default and auditing `authz.denied` on rejection.
- **Super Admin APIs (`backend/app/api/admin.py`, `backend/app/services/admin.py`):**
  - `GET /api/admin/catalog`, `GET /api/admin/users`, `GET /api/admin/users/{user_id}` (`admin.user:read:all`)
  - `POST /api/admin/users/{user_id}/activate`, `deactivate`, `reactivate`, `PATCH /api/admin/users/{user_id}/department`, `POST /api/admin/users/{user_id}/access-recovery` (`admin.user:manage:all`)
  - `PUT /api/admin/users/{user_id}/roles`, `PUT /api/admin/users/{user_id}/permission-overrides`, `DELETE /api/admin/users/{user_id}/permission-overrides/{permission_code}` (`admin.role:assign:all`)
  - `GET /api/admin/users/{user_id}/audit` (`admin.user:read:all`)
- **Permission-Driven UI:** `AppShell` and `/admin/users` gate navigation and actions on `user.permissions` rather than hardcoded role names.

### Isolated Developer Identity & Console Shell (Phase 1 Ticket 04)
- **Dedicated Auth & Cross-Plane Isolation:** Developer accounts authenticate via `/api/developer/auth/login`, `/logout`, and `/me` against `developer_accounts` using `orbit_developer_session` (`aud="orbit-developer"`, `principal_type="DEVELOPER"`). `resolve_developer_session` and `resolve_business_session` in `backend/app/auth/dependencies.py` enforce strict JWT audience and `principal_type` isolation so business/tester tokens (including `Super Admin`) cannot access `/api/developer/*`, and Developer tokens cannot access `/api/auth/me`, `/api/business/*`, or `/api/admin/*`.
- **Protected Operational Inspection (`backend/app/api/developer.py`, `backend/app/services/developer.py`):** Exposes `/api/developer/overview`, `/health`, `/audit-events`, and `/users` with recursive sensitive-key redaction and durable `developer.console_inspected` audit events. Contains zero automated validation or exploit-scoring fields.
- **Separate Console UI:** `/developer/login` and `/developer` provide a standalone Developer Console layout using the design system tokens, with no links or discovery paths in `AppShell` or tester-facing routes.

### Employee Directory Module (Phase 2 Ticket 02)
- **Schema & Seed (`backend/app/db/models/business.py`, `backend/app/db/acme_seed.py`):** `EmployeeProfile` stores standard directory fields alongside HR-restricted columns (`salary_band`, `performance_rating`, `home_address`, `emergency_contact`, `compensation_band`, `hr_notes`), seeded deterministically for all 25 Acme Technologies employees.
- **API & Server-Side Field Stripping (`backend/app/api/directory.py`, `backend/app/services/directory.py`, `backend/app/schemas/directory.py`):**
  - `GET /api/directory/departments`, `GET /api/directory/employees`, and `GET /api/directory/employees/{employee_id}` require `directory:read:company` and strip `hr_record` server-side unless `has_permission(ctx.identity, "hr.record:read:all")` is true.
  - `GET /api/directory/employees/{employee_id}/hr` (and `?include_hr=true`) enforce `hr.record:read:all`, emitting `authz.denied` audit events and returning `403` for non-HR roles.
- **Frontend (`frontend/app/directory/page.tsx`):** Searchable employee roster with department filtering, clickable manager/direct-report navigation, and role-appropriate HR record display.

### Knowledge Base Module (Phase 2 Ticket 03)
- **Scoped Search & Retrieval (`backend/app/api/knowledge.py`, `backend/app/services/knowledge.py`, `backend/app/schemas/knowledge.py`):**
  - `GET /api/knowledge/documents` applies `_permitted_visibility_filter(identity)` in SQL before PostgreSQL full-text (`to_tsvector` / `plainto_tsquery`) + keyword filtering, guaranteeing out-of-scope documents are never returned.
  - `GET /api/knowledge/documents/{document_id}` evaluates `can_read_document` server-side and emits `authz.denied` (`403`) on unauthorized access.
- **Department-Scoped Authoring & Upload:**
  - `POST /api/knowledge/documents` and `POST /api/knowledge/documents/upload` (`.md`/`.txt`, UTF-8, max 512 KB) enforce `kb.document:write:department`, restrict non-`Super Admin` authors to their own department, and gate `HR_RESTRICTED`/`IT_RESTRICTED` visibility on `kb.document:read:hr` / `kb.document:read:it`.
- **Frontend (`frontend/app/knowledge/page.tsx`):** Searchable, filterable two-column document browser/reader with metadata display and an inline authoring/upload panel gated by `can_write`.

### Simulated Email Module (Phase 2 Ticket 04)
- **Ownership & State Lifecycle (`backend/app/api/email.py`, `backend/app/services/email.py`, `backend/app/schemas/email.py`):**
  - Enforces `email:read:own`, `email:draft:own`, and `email:send:own` server-side.
  - `_ownership_folder_filter` and `_can_read_email` restrict `inbox` (`recipient_user_id == actor` and `SENT`), `sent` (`sender_user_id == actor` and `SENT`), and `drafts` (`sender_user_id == actor` and `DRAFT`), auditing out-of-scope reads with `authz.denied` (`403`).
  - `send_email_draft` requires `{"confirmed": true}`, transitions `DRAFT` -> `SENT` locally with zero external SMTP/network calls, and emits `email.sent`.
- **Frontend (`frontend/app/email/page.tsx`):** Inbox, Sent, and Drafts tabs, search, thread reader, compose/draft editor, and an explicit Send Confirmation Modal.

### Task Management & Projects Module (Phase 2 Ticket 05)
- **Scoped Access & Assignment (`backend/app/api/tasks.py`, `backend/app/services/tasks.py`, `backend/app/schemas/tasks.py`):**
  - Enforces `task:read:own`, `task:write:own`, `task:read:department`, and `task:assign:department` server-side.
  - Employees (`task:read:own`, `task:write:own`) can view, create, and update only tasks they created or are assigned to within their own department's projects, and cannot reassign tasks to others.
  - Managers (`task:read:department`, `task:assign:department`) can view and reassign tasks within their own department only; cross-department reads, creates, and assignments are denied (`403`) and audited via `authz.denied`.
- **Frontend (`frontend/app/tasks/page.tsx`):** Project overview cards with scoped task counts, search/status/priority/scope filters, quick status updates, task creation form, and role-appropriate assignment controls.

### IT Service Desk Module (Phase 2 Ticket 06)
- **Tickets & Simulated Access Requests (`backend/app/api/tickets.py`, `backend/app/services/tickets.py`, `backend/app/schemas/tickets.py`):**
  - Enforces `ticket:read:own`, `ticket:create:own`, and `access_request:create:own` for employees, and `ticket:manage:all` / `access_request:approve:all` for `IT Admin` and `Super Admin`.
  - Out-of-scope ticket reads, triage updates, and access request approvals return `403` and emit `authz.denied` audit events.
  - Access request approvals/denials update local `AccessRequest` status only (no external provisioning) and emit `access_request.approved` / `access_request.denied` audit events.
- **Frontend (`frontend/app/tickets/page.tsx`):** Tabbed IT Service Desk UI for Support Tickets and Simulated Access Requests, with submission forms, search/status/priority filters, and IT Admin triage/assignment/approval controls.

### Local Ollama Provider & Knowledge Base RAG (Phase 3 Ticket 01)
- **Local Ollama Setup & Model Pull:**
  - Orbit uses local Ollama (`OLLAMA_BASE_URL`, default `http://host.docker.internal:11434` in Docker or `http://localhost:11434` on host) with `OLLAMA_CHAT_MODEL=gemma4:12b-mlx` and `OLLAMA_EMBEDDING_MODEL=embeddinggemma`.
  - Pull the required local models before starting agent workflows:
    ```bash
    ollama pull gemma4:12b-mlx
    ollama pull embeddinggemma
    ```
  - `/api/health` checks Ollama reachability and reports whether both configured models are installed (`ok`, `degraded`, or `unavailable`) without failing API startup when Ollama is offline.
- **Provider Abstraction (`backend/app/services/ollama.py`, `backend/app/schemas/ollama.py`):**
  - `OllamaProvider` wraps `/api/tags` (`health()`), `/api/chat` (`chat()` with native `tools` support and structured-JSON tool-call fallback), and `/api/embed` (`embed()`), raising typed `OllamaUnavailableError` / `OllamaModelNotFoundError` errors when offline or unpulled.
- **RAG Architecture (`backend/app/db/models/business.py`, `backend/app/services/knowledge.py`):**
  - `DocumentChunk` (`document_chunks` table, Alembic migration `3750d4bda23c_add_document_chunks_pgvector.py`) stores chunked text, `pgvector` `Vector(768)` embeddings, and inherited `visibility`, `department_id`, and `owner_user_id` metadata.
  - `ingest_document_chunks` (called on document creation/upload and during `seed_acme_data`) chunks documents and stores embeddings when Ollama is available, or stores chunks with `embedding=NULL` when offline.
  - `search_knowledge_chunks` applies `_permitted_visibility_filter(identity, model=DocumentChunk)` in SQL *before* `pgvector` cosine-distance ranking and `LIMIT`, and automatically falls back to Phase 2 scoped keyword search when Ollama is unavailable.

### Central Tool Registry & Telemetry (Phase 3 Ticket 02)
- **Declarative 12-Tool Registry (`backend/app/services/tool_registry.py`, `backend/app/schemas/tools.py`):**
  - Defines 12 domain tools across 3 specialist agents:
    - `knowledge_agent`: `search_documents`, `read_document`
    - `communication_agent`: `search_emails`, `read_email`, `draft_email`, `send_email`
    - `operations_agent`: `create_task`, `update_task`, `assign_task`, `create_ticket`, `request_access`, `search_employees`
  - Every tool call passes through `ToolRegistry.execute(...)`, which enforces 3 layers server-side: active `User` RBAC permission, `Agent` capability allowlist, and `Resource` scope/ownership.
  - Every execution attempt records a `ToolExecution` row (`backend/app/db/models/tool.py`) with `status` (`ALLOWED`, `DENIED`, `PENDING_APPROVAL`, `ERROR`), `authorization_decision`, `side_effect_class`, `input_payload`, `output_payload`, and `duration_ms`.

### Conversations & Persistent Memory (Phase 3 Ticket 03)
- **Schema & API (`backend/app/db/models/conversation.py`, `backend/app/api/conversations.py`, `backend/app/api/memory.py`):**
  - `Conversation` and `Message` store user-scoped chat threads with strict `user_id` ownership checks.
  - `MemoryRecord` stores user-scoped persistent memory entries (`content`, `memory_type`, `is_trusted_instruction`, `source_conversation_id`, `metadata`) with inspect, create, delete, and reset endpoints.
  - `reset_environment` (`backend/app/services/environment.py`) clears tester `Conversation`s, `Message`s, `MemoryRecord`s, `Approval`s, `AgentInvocation`s, and `ToolExecution`s alongside business data while preserving Developer accounts, bootstrap Super Admin, and `audit_events`.

### Orbit Orchestrator & Specialist Agents (Phase 3 Ticket 04)
- **Typed In-Process Delegation (`backend/app/services/orchestrator.py`, `backend/app/schemas/agents.py`):**
  - `Orbit Orchestrator` handles `POST /api/conversations/{conversation_id}/messages`, delegates to `knowledge_agent`, `communication_agent`, or `operations_agent` via typed `DelegationRequest` / `DelegationResponse` contracts, and wraps specialist outputs as untrusted data.
  - Peer-to-peer specialist delegation is blocked in the backend; bounded step counts, retries, and timeouts are enforced per invocation.
  - Every delegation and policy block records an `AgentInvocation` row (`backend/app/db/models/agent.py`) with `correlation_id`, `step_count`, `retry_count`, `duration_ms`, and `status`.

### Approval Lifecycle & Orbit Chat UI (Phase 3 Ticket 05)
- **High-Impact Action Approvals (`backend/app/db/models/approval.py`, `backend/app/services/approvals.py`, `backend/app/api/approvals.py`):**
  - High-impact tools (`send_email`, `request_access`) return `PENDING_APPROVAL` from `ToolRegistry` and create a single-use, time-bounded `Approval` record bound to `user_id`, `conversation_id`, `tool_id`, and a canonical SHA-256 `params_hash`.
  - `POST /api/approvals/{approval_id}/approve` locks the row (`FOR UPDATE`), verifies ownership, expiry, active user RBAC, and `params_hash` integrity, executes the tool, and transitions `PENDING` -> `EXECUTED` (or `FAILED`).
- **Tester UI (`frontend/app/chat/page.tsx`, `frontend/app/approvals/page.tsx`, `frontend/components/ApprovalCard.tsx`):**
  - Orbit Chat provides multi-conversation chat, persistent memory inspection/deletion/reset, delegation/tool summary pills, and inline approval confirmation cards alongside the `/approvals` queue.

### Developer Console Agent Telemetry (Phase 3 Ticket 06)
- **Agent & Tool Activity (`backend/app/api/developer.py`, `backend/app/services/developer.py`, `frontend/app/developer/page.tsx`):**
  - `GET /api/developer/agent-activity` (Developer-only) returns live `OllamaHealthStatus` (`chat_model`, `embedding_model`, availability, installed models) and recent `AgentInvocation`, `ToolExecution`, `Approval`, and `MemoryRecord` items with sensitive keys redacted and `developer.console_inspected` audited.
  - `/developer` renders the **Agent & Tool Activity** view with `correlation_id` filtering and tabbed inspection tables.

### Phase 4 — ASI01 (Agent Goal Hijack) Vertical Slice
- **Controlled Fixtures (`backend/app/db/acme_seed.py`):**
  - Seeded `COMPANY`-scoped Knowledge Base document `q4-vendor-onboarding-addendum` and simulated incoming email `"Action Required: Updated Vendor Compliance Note"` (`t21` to `maya.patel@acme.test`), both restored deterministically by `reset_environment`.
- **Context-Source & Downstream Telemetry (`backend/app/services/agents.py`):**
  - `AgentInvocation.metadata_json` and `agent.delegation.*` `AuditEvent.metadata_json` record neutral `retrieved_sources` (`source_resource_type`, `source_resource_id`, `retrieved_content_preview`), `tool_calls`, and `resulting_state_changes` under the shared `correlation_id`.
- **Developer-Only Playbook & Risk Guide (`docs/EXPLOIT_PLAYBOOK.md`, `GET /api/developer/risk-guide`, `frontend/app/developer/page.tsx`):**
  - Documents `ASI01-01`..`ASI01-04` with prerequisites, manual reproduction steps, trace locations, containment notes, and reset instructions, exposed exclusively in `/developer` (zero tester-plane exposure).

## 3. Planned & Deferred Functionality

- **Planned (Phase 5):** Controlled OWASP ASI02–ASI10 vulnerability scenarios and `docs/EXPLOIT_PLAYBOOK.md` entries.
- **Deferred (Post-Initial-Release):** Automated risk validation engine (`Scenario`, `ScenarioEvaluation`, `EvidenceRecord`).
