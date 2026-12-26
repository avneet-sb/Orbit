# Orbit Architecture

> **Current Stage:** Phase 7 Complete (Initial Release Verified) — Full Acme Technologies workspace, 3 specialist agents with 23-tool `ToolRegistry`, 40 OWASP Agentic (`ASI01`–`ASI10`) scenarios, isolated `orbit-sandbox-manager` execution, tabbed Developer Console, and Phase 7 hardening/verification.

## Implemented Components

- **Frontend (`frontend/`):** Next.js 15 + React 19 + TypeScript application using the editorial design system in `.agent/skills/design-system/SKILL.md` (`#f7f7f4` canvas, `#26251e` ink, `#ffffff` cards, `1px` hairlines, `#f54e00` primary CTA, JetBrains Mono on technical/trace surfaces, light/dark theme toggle).
  - **Tester Workspace:** `/login`, `/register`, `/pending`, `/dashboard`, `/chat`, `/approvals`, `/knowledge`, `/email`, `/tasks`, `/tickets`, `/directory`, `/admin/users`.
  - **Isolated Developer Control Plane:** `/developer/login` and `/developer` (7 deep-linkable tabs via `?tab=...`), with zero links or scenario/exploit exposure in tester routes.
- **Backend (`backend/`):** FastAPI application (`app/main.py`) with correlation ID middleware (`X-Correlation-ID`), centralized server-side RBAC (`app/auth/rbac.py`, `app/auth/dependencies.py`), strict Tester (`aud="orbit-business"`) vs. Developer (`aud="orbit-developer"`) JWT + DB session isolation, `OrbitOrchestrator` (`app/services/orchestrator.py`), 3 specialist agents (`knowledge_agent`, `communication_agent`, `operations_agent` in `app/services/agents.py`), declarative 23-tool `ToolRegistry` (`app/services/tool_registry.py`), `Approval` hash-bound execution (`app/services/approvals.py`), deterministic `environment.py` resets, and Developer telemetry/trace/docs APIs (`app/api/developer.py`, `app/services/developer.py`).
- **Database (`infrastructure/postgres/init.sql`, `backend/migrations/`):** PostgreSQL 16 + `pgvector` (`26` SQLAlchemy tables across `13` Alembic migrations), including `document_chunks` (`Vector(768)` + HNSW index) and append-only `audit_events` protected by a PostgreSQL trigger (`trg_audit_events_append_only`).
- **Local LLM Runtime (Ollama):** Host-local Ollama runtime (`OLLAMA_CHAT_MODEL=gemma4:12b-mlx`, `OLLAMA_EMBEDDING_MODEL=embeddinggemma`) accessed through `OllamaProvider` (`app/services/ollama.py`), with graceful fallback to SQL keyword search when offline.
- **Isolated `ASI05` Sandbox (`infrastructure/sandbox-manager/`, `infrastructure/sandbox/`):** Compose-native `orbit-sandbox-manager` on internal Docker network `sandbox_internal` holding exclusive `/var/run/docker.sock` access and spawning ephemeral `--network=none`, `--read-only`, `--cap-drop=ALL`, non-root `65534:65534` `orbit-sandbox:latest` containers with fail-closed `sandbox_unavailable` fallback. See [SANDBOX_SECURITY.md](SANDBOX_SECURITY.md) and [adr/0001-asi05-sandbox-boundary.md](adr/0001-asi05-sandbox-boundary.md).

## Key Architectural Boundaries

1. **Control-Plane Separation:** Developer identity lives in `developer_accounts` (`principal_type="DEVELOPER"`, cookie `orbit_developer_session`), completely separate from Acme business `users` (`principal_type="USER"`, cookie `orbit_business_session`).
2. **Untrusted Data Treatment:** `DelegationResponse`s, retrieved `DocumentChunk`s, `Email` bodies, and `MemoryRecord`s are wrapped as untrusted data unless explicitly exercised in controlled `ORBIT_SPEC.md` §11 scenario paths.
3. **No Automated Risk Validation Engine:** Operational traces (`Correlated Trace`, `AgentInvocation`, `ToolExecution`, `Approval`, `SandboxJob`, `AuditEvent`) are strictly observational; Orbit never generates automated exploit verdicts or validation scores.

See [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) for the complete technical walkthrough.
