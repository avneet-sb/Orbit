# Orbit

**Orbit** is a local-first, self-contained internal company AI assistant for **Acme Technologies**, built as a realistic agentic AI security testing playground.

> **Status:** Phases 0–7 complete (initial-release hardening and verification passed).

## Stack

- **Frontend:** Next.js + TypeScript
- **Backend:** Python + FastAPI + SQLAlchemy 2.x + Alembic
- **Database:** PostgreSQL + pgvector
- **LLM Runtime:** Local Ollama (Gemma chat & embedding models, configured via environment)
- **Containers:** Docker Compose

## Quick Start

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```

2. Build the disposable sandbox image (`orbit-sandbox:latest`) and start PostgreSQL (with `pgvector`), Backend (runs `alembic upgrade head` automatically on startup), Sandbox Manager, and Frontend via Docker Compose:
   ```bash
   docker compose --profile build-only build sandbox-image
   docker compose up --build
   ```

3. On first run, seed the Acme Technologies dataset and bootstrap the initial Super Admin and isolated Developer accounts:
   ```bash
   docker compose exec backend python -m app.cli seed
   docker compose exec backend python -m app.cli bootstrap-super-admin \
     --email superadmin@acme.test --full-name "Alice Admin" --password "<strong-local-password>"
   docker compose exec backend python -m app.cli bootstrap-developer \
     --username orbit-dev --email dev@orbit.local --full-name "Orbit Developer" --password "<strong-local-password>"
   ```

4. Verify services:
   - Frontend (Tester Workspace): http://localhost:3000
   - Developer Console Login: http://localhost:3000/developer/login
   - Backend OpenAPI docs: http://localhost:8000/docs
   - Backend health: http://localhost:8000/api/health

See [docs/LOCAL_DEVELOPMENT.md](docs/LOCAL_DEVELOPMENT.md) for local non-Docker workflows, Ollama setup, and test commands.
