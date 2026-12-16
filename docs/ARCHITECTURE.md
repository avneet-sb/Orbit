# Orbit Architecture

> **Current Stage:** Phase 0 — Repository and running foundation.

## Implemented Components

- **Frontend (`frontend/`)**: Next.js 15 + TypeScript application using the design tokens from `.agent/skills/design-system/SKILL.md`. Displays the Acme Technologies Orbit shell and queries `/api/health`.
- **Backend (`backend/`)**: FastAPI application with Pydantic settings (`app/core/config.py`), SQLAlchemy 2.x database session (`app/db/session.py`), Alembic migration configuration (`alembic.ini`, `migrations/`), and `/api/health` endpoint (`app/api/health.py`).
- **Database (`infrastructure/postgres/init.sql`)**: PostgreSQL 16 with `pgvector` extension enabled at initialization.
- **Orchestration (`docker-compose.yml`)**: Local-only Compose stack binding `postgres`, `backend`, and `frontend` to `127.0.0.1`.

## Planned Phases

See `ORBIT_SPEC.md` Section 20 for Phases 1–7 (Identity & RBAC, Business Modules, Agent & Tool Foundation, ASI01–ASI10 Vertical Slices, Developer Console, and Hardening).
