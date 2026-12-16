# Orbit Developer Guide

This guide documents the implemented architecture, local tooling, and verification workflows for Orbit.

## 1. Repository Structure

```text
orbit/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers (health.py implemented; auth/admin/dev planned)
│   │   ├── core/           # Config (config.py), password hashing (security.py)
│   │   ├── db/
│   │   │   ├── models/     # SQLAlchemy ORM models (identity.py, audit.py)
│   │   │   ├── seed.py     # Deterministic Acme departments, roles & permissions seed
│   │   │   └── session.py  # Engine, SessionLocal, Base, get_db
│   │   ├── services/       # audit.py, bootstrap.py
│   │   ├── cli.py          # Local-only operator CLI (seed, bootstrap-super-admin, bootstrap-developer)
│   │   └── main.py         # FastAPI application entrypoint
│   ├── migrations/         # Alembic migrations
│   └── tests/              # Pytest suite (PostgreSQL orbit_test harness)
├── frontend/               # Next.js + TypeScript UI (Phase 0 shell)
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

## 3. Planned & Deferred Functionality

- **Planned (Phase 1 Tickets 02–04):** Business registration/login/session APIs, tester UI shell, centralized RBAC policy enforcement, Super Admin user management UI/API, and isolated Developer Console auth/shell.
- **Planned (Phase 2–3):** Company seed data, Knowledge Base/Email/Tasks/IT Service Desk/Directory modules, Ollama provider, Orchestrator, specialist agents, tool registry, and approval workflows.
- **Deferred (Post-Initial-Release):** Automated risk validation engine (`Scenario`, `ScenarioEvaluation`, `EvidenceRecord`).
