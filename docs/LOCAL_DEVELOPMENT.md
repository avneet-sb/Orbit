# Local Development Guide

## Prerequisites

- Docker Desktop (with Docker Compose v2)
- Python 3.12+ (for local backend development and tests)
- Node.js 22 LTS + npm (for local frontend development and Playwright E2E tests)
- Ollama (local LLM runtime for chat completions and `pgvector` document embeddings)

## 1. Environment Configuration

```bash
cp .env.example .env
```

Key defaults in `.env.example` (all services bind to `127.0.0.1`):
- `ORBIT_ENV=development` (when `ORBIT_ENV != "development"`, `validate_startup_security()` logs a warning if default `JWT_SECRET_KEY` or `DATABASE_URL` passwords remain active, and fails fast at startup when `ORBIT_ENV=production`)
- `OLLAMA_CHAT_MODEL=gemma4:12b-mlx`
- `OLLAMA_EMBEDDING_MODEL=embeddinggemma`
- `SANDBOX_MANAGER_URL=http://sandbox-manager:8090` (set in `docker-compose.yml` for `backend`; leave unset locally if running `uvicorn` outside Docker without `orbit-sandbox-manager`, which causes fail-closed `sandbox_unavailable`)

Replace `JWT_SECRET_KEY` and `POSTGRES_PASSWORD`/`DATABASE_URL` in `.env` with explicit non-default credentials whenever running outside local `development` mode.

## 2. Ollama Setup

Install and start Ollama locally, then pull the configured models:

```bash
ollama pull gemma4:12b-mlx
ollama pull embeddinggemma
```

## 3. Running with Docker Compose

Build the disposable `ASI05` sandbox image first (required for live `ASI05` container execution), then start the stack:

```bash
docker compose --profile build-only build sandbox-image
docker compose up --build
```

The `backend` container automatically runs `alembic upgrade head` on startup before launching `uvicorn`. To apply new migrations manually against a running stack:

```bash
docker compose exec backend alembic upgrade head
```

Verify:
- Frontend (Tester Workspace): http://localhost:3000
- Developer Console Login: http://localhost:3000/developer/login
- Backend OpenAPI docs: http://localhost:8000/docs
- Backend health (`api`, `database`, `ollama`, `sandbox`): http://localhost:8000/api/health

Bootstrap initial accounts (first run):

```bash
docker compose exec backend python -m app.cli seed
docker compose exec backend python -m app.cli bootstrap-super-admin \
  --email superadmin@acme.test --full-name "Alice Admin" --password "<strong-local-password>"
docker compose exec backend python -m app.cli bootstrap-developer \
  --username orbit-dev --email dev@orbit.local --full-name "Orbit Developer" --password "<strong-local-password>"
```

Stop and remove containers (preserving database volume):
```bash
docker compose down
```

To also remove the local database volume (`orbit_postgres_data`):
```bash
docker compose down -v
```

## 4. Running Backend Tests Locally

Backend integration tests run against the `orbit_test` PostgreSQL database (configured via `TEST_DATABASE_URL` or derived from `DATABASE_URL` / `POSTGRES_PORT` in `.env`):

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
.venv/bin/pytest -q tests/
```

Note: `tests/test_sandbox_isolation.py` exercises live `orbit-sandbox-manager` + Docker container isolation (`--network=none`, `--read-only`, `--pids-limit=64`) and requires the Docker daemon and `orbit-sandbox:latest` image.

## 5. Running Frontend Checks & Playwright E2E Tests

```bash
cd frontend
npm ci
./node_modules/.bin/tsc --noEmit
npm run build
./node_modules/.bin/playwright test
```

By default (when `PLAYWRIGHT_BASE_URL` is unset), `frontend/playwright.config.ts` starts an isolated E2E backend (`frontend/tests/e2e_backend.py` on `127.0.0.1:18000` using the dedicated `orbit_e2e` PostgreSQL database) and Next.js server (`127.0.0.1:13000`), automatically seeding and bootstrapping the E2E Super Admin (`admin@acme.test`) and Developer (`orbit-dev`) accounts. Set `PLAYWRIGHT_BASE_URL` (and optionally `PLAYWRIGHT_DEV_USERNAME` / `PLAYWRIGHT_DEV_PASSWORD` or `PLAYWRIGHT_ADMIN_EMAIL` / `PLAYWRIGHT_ADMIN_PASSWORD`) to run Playwright against an already-running stack instead.
