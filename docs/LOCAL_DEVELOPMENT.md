# Local Development Guide

## Prerequisites

- Docker Desktop (with Docker Compose v2)
- Python 3.12+ (for local backend development and tests)
- Node.js 22 LTS + npm (for local frontend development)
- Ollama (local LLM runtime, optional for Phase 0 health checks; required starting in Phase 3)

## 1. Environment Configuration

```bash
cp .env.example .env
```

All services bind to `127.0.0.1` by default.

## 2. Running with Docker Compose

```bash
docker compose up --build
```

Verify:
- Frontend: http://localhost:3000
- Backend OpenAPI docs: http://localhost:8000/docs
- Backend health: http://localhost:8000/api/health

Stop and remove containers (preserving database volume):
```bash
docker compose down
```

To also remove the local database volume (`orbit_postgres_data`):
```bash
docker compose down -v
```

## 3. Running Backend Tests Locally

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest
```

## 4. Ollama Setup (for Phase 3+)

Install and start Ollama locally, then pull the configured models:

```bash
ollama pull gemma3:4b
ollama pull embeddinggemma
```
