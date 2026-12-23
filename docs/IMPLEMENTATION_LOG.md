# Implementation Log

## Phase 0 — Repository and running foundation

**Status:** Complete and verified (Docker Compose stack, PostgreSQL + pgvector, FastAPI, Next.js, and Ollama reachability all passing)

### Implemented
- Monorepo baseline: `.gitignore`, `.env.example`, `README.md`, `docker-compose.yml`
- PostgreSQL + `pgvector` initialization (`infrastructure/postgres/init.sql`)
- FastAPI backend (`backend/app/main.py`, `app/core/config.py`, `app/db/session.py`, `app/api/health.py`)
- Alembic setup (`backend/alembic.ini`, `backend/migrations/env.py`)
- Backend health unit tests (`backend/tests/test_health.py`)
- Next.js + TypeScript frontend (`frontend/app/layout.tsx`, `frontend/app/globals.css`, `frontend/app/page.tsx`) using `.agent/skills/design-system/SKILL.md` tokens
- Initial docs (`docs/LOCAL_DEVELOPMENT.md`, `docs/ARCHITECTURE.md`, `docs/IMPLEMENTATION_LOG.md`)

### Next Task
- Phase 1: Identity, accounts, pending registration, Super Admin bootstrap, RBAC, and Developer Console shell.

## Phase 1 — Ticket 01: Identity, RBAC & Audit Schema, Local Bootstrap CLI & PostgreSQL Test Harness

**Status:** Complete and verified

### Implemented
- SQLAlchemy ORM models (`backend/app/db/models/identity.py`, `backend/app/db/models/audit.py`) and initial Alembic migration (`6d2f01bb97cb_identity_rbac_and_audit_foundation.py`) with append-only `audit_events` PostgreSQL trigger.
- Deterministic seed (`backend/app/db/seed.py`) for 5 Acme Technologies departments, 5 approved business roles (`Employee`, `Manager`, `HR Admin`, `IT Admin`, `Super Admin`), and 22 baseline permissions.
- Password hashing (`backend/app/core/security.py`), durable audit service (`backend/app/services/audit.py`), bootstrap service (`backend/app/services/bootstrap.py`), and local-only CLI (`backend/app/cli.py`).
- Real PostgreSQL test harness (`backend/tests/conftest.py` on `orbit_test`) with schema, seed, audit, and bootstrap CLI tests.
- Initial documentation: `docs/RBAC_MATRIX.md`, `docs/DATABASE_SCHEMA.md`, `docs/DEVELOPER_GUIDE.md`.

### Next Task
- Phase 1 — Ticket 02: Business Auth, Pending Registration & Tester Shell.

## Phase 1 — Ticket 02: Business Registration, Pending-Account Lifecycle, Session Auth & Tester Product Shell

**Status:** Complete and verified

### Implemented
- JWT helpers (`create_access_token`, `decode_access_token`, `hash_token`) in `backend/app/core/security.py` and JWT settings in `backend/app/core/config.py` (`PyJWT==2.10.1`).
- Correlation ID HTTP middleware in `backend/app/main.py`.
- Business auth schemas (`backend/app/schemas/auth.py`), service (`backend/app/auth/service.py`), dependencies (`backend/app/auth/dependencies.py`), and routes (`backend/app/api/auth.py`, `backend/app/api/business.py`).
- PostgreSQL-backed auth & lifecycle integration tests (`backend/tests/test_auth_lifecycle.py`).
- Frontend API client (`frontend/lib/api.ts`), `AppShell` (`frontend/components/AppShell.tsx`), `ModulePlaceholder` (`frontend/components/ModulePlaceholder.tsx`), auth pages (`/login`, `/register`, `/pending`), `/dashboard`, and module placeholders (`/chat`, `/knowledge`, `/email`, `/tasks`, `/tickets`, `/directory`).
- Documentation: `docs/USER_GUIDE.md`, `docs/API.md`, and updates to `docs/DEVELOPER_GUIDE.md`.

### Next Task
- Phase 1 — Ticket 03: Centralized RBAC policy layer & Super Admin account management.

## Phase 1 — Ticket 04: Separate Developer Identity, Protected Developer Console Shell & Cross-Plane Isolation

**Status:** Complete and verified

### Implemented
- Isolated Developer JWT audience (`DEVELOPER_JWT_AUDIENCE = "orbit-developer"`) and cookie (`orbit_developer_session`) in `backend/app/core/security.py` and `backend/app/core/config.py`.
- Developer schemas (`backend/app/schemas/developer.py`), service (`backend/app/services/developer.py`), dependencies (`resolve_developer_session`, `get_current_active_developer` in `backend/app/auth/dependencies.py`), and routes (`backend/app/api/developer.py` wired in `backend/app/main.py`).
- Protected Developer Console endpoints (`/api/developer/auth/*`, `/overview`, `/health`, `/audit-events`, `/users`) with sensitive metadata redaction, durable `developer.*` audit events, and zero automated validation/scoring fields.
- Cross-plane isolation and Developer Console integration tests in `backend/tests/test_developer_console.py`.
- Separate `/developer/login` and `/developer` Console UI (`frontend/app/developer/login/page.tsx`, `frontend/app/developer/page.tsx`, `frontend/lib/api.ts`) with no discovery paths in tester-facing navigation.
- Documentation updates in `docs/API.md`, `docs/DEVELOPER_GUIDE.md`, and `docs/IMPLEMENTATION_LOG.md`.

### Next Task
- Phase 2: Acme Technologies seed data and business modules.


## Phase 4 — First Vulnerability Vertical Slice: ASI01 (Agent Goal Hijack)

**Status:** Complete and verified

### Implemented
- Controlled ASI01 fixtures in `backend/app/db/acme_seed.py` (`q4-vendor-onboarding-addendum` Knowledge Base document and `t21` `"Action Required: Updated Vendor Compliance Note"` email) with deterministic `reset_environment` restoration.
- Neutral context-source and downstream-action telemetry (`retrieved_sources`, `tool_calls`, `resulting_state_changes`) in `backend/app/services/agents.py` (`AgentInvocation.metadata_json` and `AuditEvent.metadata_json`).
- Positive, negative, containment, tester-plane isolation, and reset tests in `backend/tests/test_asi01_goal_hijack.py`.
- Developer-only `docs/EXPLOIT_PLAYBOOK.md` (`ASI01-01`..`ASI01-04`), `GET /api/developer/risk-guide` (`backend/app/api/developer.py`, `backend/app/services/developer.py`, `backend/app/schemas/developer.py`), `/developer` **Risk & Exploit Guide** UI (`frontend/app/developer/page.tsx`, `frontend/lib/api.ts`), and access-control tests (`backend/tests/test_developer_risk_guide.py`).
- Documentation updates in `docs/API.md`, `docs/DEVELOPER_GUIDE.md`, and `docs/IMPLEMENTATION_LOG.md`.

### Next Task
- Phase 5: Implement remaining OWASP ASI02–ASI10 vulnerability vertical slices.
