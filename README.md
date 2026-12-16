# Orbit

**Orbit** is a local-first, self-contained internal company AI assistant for **Acme Technologies**, built as a realistic agentic AI security testing playground.

> **Status:** Phase 0 — Repository and running foundation.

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

2. Start PostgreSQL (with `pgvector`), Backend, and Frontend via Docker Compose:
   ```bash
   docker compose up --build
   ```

3. Verify services:
   - Frontend: http://localhost:3000
   - Backend OpenAPI docs: http://localhost:8000/docs
   - Backend health: http://localhost:8000/api/health

See [docs/LOCAL_DEVELOPMENT.md](docs/LOCAL_DEVELOPMENT.md) for local non-Docker workflows, Ollama setup, and test commands.
