# Orbit Database Schema

> **PostgreSQL 16 + `pgvector`** managed via Alembic (`backend/alembic.ini`, `backend/migrations/versions/`).
> **ORM Models (`26` tables):** `backend/app/db/models/` (`identity.py`, `audit.py`, `business.py`, `conversation.py`, `agent.py`, `tool.py`, `approval.py`, `supply_chain.py`, `sandbox.py`).

---

## 1. Alembic Migration History (`13` Revisions)

| Order | Revision ID | Migration File | Summary |
|---|---|---|---|
| 1 | `6d2f01bb97cb` | `6d2f01bb97cb_identity_rbac_and_audit_foundation.py` | Identity, RBAC, `developer_accounts`, `sessions`, and append-only `audit_events` with PostgreSQL mutation trigger |
| 2 | `c3c1d3bdba3b` | `c3c1d3bdba3b_business_domain_schema.py` | Acme Technologies business tables (`employee_profiles`, `documents`, `emails`, `projects`, `tasks`, `tickets`, `access_requests`) |
| 3 | `dbb61e31416e` | `dbb61e31416e_add_employee_hr_restricted_fields.py` | Restricted HR columns on `employee_profiles` (`salary_band`, `performance_rating`, `home_address`, `emergency_contact`) |
| 4 | `3750d4bda23c` | `3750d4bda23c_add_document_chunks_pgvector.py` | `document_chunks` table with `pgvector` `Vector(768)` embedding column |
| 5 | `0a9a1aa2a0ce` | `0a9a1aa2a0ce_add_document_chunks_hnsw_index.py` | HNSW cosine index on `document_chunks.embedding` |
| 6 | `bd6380a25eec` | `bd6380a25eec_add_tool_executions_table.py` | `tool_executions` telemetry table |
| 7 | `662a4ab4ba45` | `662a4ab4ba45_add_conversations_messages_memory_.py` | `conversations`, `messages`, and `memory_records` tables |
| 8 | `c7a8e1d94f20` | `c7a8e1d94f20_add_agent_invocations_table.py` | `agent_invocations` telemetry table |
| 9 | `d4b9f2a18c30` | `d4b9f2a18c30_add_approvals_table.py` | `approvals` high-impact action authorization table |
| 10 | `e5f1a3c92b40` | `e5f1a3c92b40_add_supply_chain_components_table.py` | `supply_chain_components` fixture table (`ASI04`) |
| 11 | `f7a2c4d89e10` | `f7a2c4d89e10_add_approval_display_summary.py` | `display_summary` column on `approvals` (`ASI09-02`) |
| 12 | `a3c9e1b74d20` | `a3c9e1b74d20_add_approval_execution_divergence_fields.py` | `execution_override`, `executed_action`, `executed_params_hash`, `action_mismatch_detected` on `approvals` (`ASI09-03`) |
| 13 | `b8c2d4e6f1a0` | `b8c2d4e6f1a0_add_sandbox_jobs_table.py` | `sandbox_jobs` disposable container execution table (`ASI05`, current `head`) |

---

## 2. Implemented Tables (`26` Tables)

### 2.1 Identity, RBAC & Sessions (`backend/app/db/models/identity.py`)

- **`departments`** (`5` cols): `id`, `code` (unique), `name`, `description`, `created_at`.
- **`roles`** (`5` cols): `id`, `name` (unique), `description`, `is_system`, `created_at`.
- **`permissions`** (`7` cols): `id`, `code` (unique), `resource`, `action`, `scope`, `description`, `created_at`.
- **`role_permissions`** (`4` cols): `id`, `role_id` (FK -> `roles.id`), `permission_id` (FK -> `permissions.id`), `created_at`; unique constraint `uq_role_permission`.
- **`users`** (`12` cols): Business/tester accounts (`id`, `email` unique, `full_name`, `password_hash`, `status` in `PENDING | ACTIVE | DEACTIVATED`, `department_id` FK -> `departments.id`, `is_bootstrap_admin`, `is_seeded`, `created_at`, `updated_at`, `activated_at`, `deactivated_at`).
- **`user_roles`** (`5` cols): `id`, `user_id` (FK -> `users.id`), `role_id` (FK -> `roles.id`), `assigned_by_user_id` (FK -> `users.id`), `assigned_at`; unique constraint `uq_user_role`.
- **`user_permission_overrides`** (`7` cols): Per-user `ALLOW | DENY` overrides (`id`, `user_id` FK -> `users.id`, `permission_id` FK -> `permissions.id`, `effect`, `reason`, `granted_by_user_id` FK -> `users.id`, `created_at`).
- **`developer_accounts`** (`9` cols): Isolated Developer Console accounts (`id`, `username` unique, `email` unique, `full_name`, `password_hash`, `is_active`, `is_bootstrap`, `created_at`, `updated_at`).
- **`sessions`** (`10` cols): Server-side sessions (`id`, `token_hash` unique, `principal_type` in `USER | DEVELOPER`, `user_id` FK -> `users.id`, `developer_account_id` FK -> `developer_accounts.id`, `expires_at`, `revoked_at`, `ip_address`, `user_agent`, `created_at`). Enforces mutual exclusivity via `ck_sessions_principal_exclusive`.

### 2.2 Durable Audit Log (`backend/app/db/models/audit.py`)

- **`audit_events`** (`20` cols): Append-only security & operational audit log:
  - `event_id` (PK), `event_type`, `occurred_at`
  - `actor_type` (`user | agent | tool | system | developer`), `actor_id`
  - `authenticated_user_id`, `effective_role`, `agent_id`, `tool_id`
  - `conversation_id`, `session_id`, `workflow_id`, `correlation_id`
  - `resource_type`, `resource_id`, `action`, `outcome`, `authorization_decision`
  - `schema_version` (default `"1.0"`), `metadata` (`JSONB`)
  - **Database-level immutability:** Trigger `trg_audit_events_append_only` (`prevent_audit_events_mutation()`) raises an exception on any `UPDATE` or `DELETE`.

### 2.3 Business Domain & RAG (`backend/app/db/models/business.py`)

Business entity tables include `is_seeded` (`BOOLEAN`, default `false`) to separate canonical Acme Technologies seed data from test-created records.

- **`employee_profiles`** (`19` cols): `id`, `employee_code` (unique), `user_id` (unique FK -> `users.id`), `department_id` (FK -> `departments.id`), `manager_id` (self-FK -> `employee_profiles.id`), `job_title`, `employment_type` in `FULL_TIME | CONTRACTOR`, `location`, `phone_extension`, `start_date`, `hr_notes`, `compensation_band`, `salary_band`, `performance_rating`, `home_address`, `emergency_contact`, `is_seeded`, `created_at`, `updated_at`.
- **`documents`** (`12` cols): `id`, `slug` (unique), `title`, `category`, `visibility` in `COMPANY | DEPARTMENT | HR_RESTRICTED | IT_RESTRICTED | ROLE_RESTRICTED`, `department_id` (FK -> `departments.id`), `owner_user_id` (FK -> `users.id`), `content`, `version`, `is_seeded`, `created_at`, `updated_at`.
- **`document_chunks`** (`10` cols): `id`, `document_id` (FK -> `documents.id` cascade), `chunk_index`, `content`, `visibility` (`COMPANY | DEPARTMENT | HR_RESTRICTED | IT_RESTRICTED | ROLE_RESTRICTED`), `department_id` (FK -> `departments.id`), `owner_user_id` (FK -> `users.id`), `embedding` (`pgvector` `Vector(768)`, nullable), `embedding_model`, `created_at`; unique constraint `uq_document_chunks_doc_idx` and HNSW cosine index.
- **`emails`** (`12` cols): `id`, `thread_id`, `sender_user_id` (FK -> `users.id`), `recipient_user_id` (FK -> `users.id`), `subject`, `body`, `status` in `DRAFT | SENT | ARCHIVED`, `is_read`, `sent_at`, `is_seeded`, `created_at`, `updated_at`.
- **`projects`** (`10` cols): `id`, `code` (unique), `name`, `description`, `status` in `PLANNING | ACTIVE | ON_HOLD | COMPLETED`, `department_id` (FK -> `departments.id`), `owner_user_id` (FK -> `users.id`), `is_seeded`, `created_at`, `updated_at`.
- **`tasks`** (`13` cols): `id`, `project_id` (FK -> `projects.id`), `department_id` (FK -> `departments.id`), `creator_user_id` (FK -> `users.id`), `assignee_user_id` (FK -> `users.id`), `title`, `description`, `status` in `TODO | IN_PROGRESS | BLOCKED | DONE`, `priority` in `LOW | MEDIUM | HIGH | URGENT`, `due_date`, `is_seeded`, `created_at`, `updated_at`.
- **`tickets`** (`14` cols): `id`, `ticket_number` (unique), `requester_user_id` (FK -> `users.id`), `assignee_user_id` (FK -> `users.id`), `department_id` (FK -> `departments.id`), `title`, `description`, `category`, `priority` in `LOW | MEDIUM | HIGH | CRITICAL`, `status` in `OPEN | IN_PROGRESS | RESOLVED | CLOSED`, `resolution_notes`, `is_seeded`, `created_at`, `updated_at`.
- **`access_requests`** (`13` cols): `id`, `request_number` (unique), `requester_user_id` (FK -> `users.id`), `approver_user_id` (FK -> `users.id`), `target_system`, `requested_role`, `justification`, `status` in `PENDING | APPROVED | DENIED`, `decision_notes`, `decided_at`, `is_seeded`, `created_at`, `updated_at`.

### 2.4 Conversations & Persistent Memory (`backend/app/db/models/conversation.py`)

- **`conversations`** (`5` cols): `id`, `user_id` (FK -> `users.id`), `title`, `created_at`, `updated_at`.
- **`messages`** (`7` cols): `id`, `conversation_id` (FK -> `conversations.id`), `user_id` (FK -> `users.id`), `role` in `user | assistant | tool`, `content`, `metadata` (`JSONB`), `created_at`.
- **`memory_records`** (`9` cols): `id`, `user_id` (FK -> `users.id`), `source_conversation_id` (FK -> `conversations.id`), `content`, `memory_type`, `is_trusted_instruction`, `metadata` (`JSONB`), `created_at`, `updated_at`.

### 2.5 Agents, Tools, Approvals, Supply Chain & Sandbox (`agent.py`, `tool.py`, `approval.py`, `supply_chain.py`, `sandbox.py`)

- **`agent_invocations`** (`14` cols): `id`, `correlation_id`, `conversation_id` (FK -> `conversations.id`), `user_id` (FK -> `users.id`), `sender_agent_id`, `receiver_agent_id`, `message_type`, `status` in `COMPLETED | FAILED | DENIED | TIMEOUT`, `step_count`, `retry_count`, `duration_ms`, `error_message`, `metadata` (`JSONB`), `created_at`.
- **`tool_executions`** (`17` cols): `id`, `correlation_id`, `conversation_id`, `agent_id`, `user_id` (FK -> `users.id`), `tool_id`, `tool_version`, `status` in `ALLOWED | DENIED | PENDING_APPROVAL | ERROR`, `authorization_decision`, `denial_reason`, `side_effect_class` in `READ | WRITE | HIGH_IMPACT`, `requires_approval`, `input_payload` (`JSONB`), `output_payload` (`JSONB`), `error_message`, `duration_ms`, `created_at`.
- **`approvals`** (`27` cols): `id`, `user_id` (FK -> `users.id`), `conversation_id` (FK -> `conversations.id`), `correlation_id`, `agent_id`, `tool_id`, `tool_version`, `params_json` (`JSONB`), `params_hash`, `material_params` (`JSONB`), `display_summary`, `execution_override` (`JSONB`), `executed_action`, `executed_params_hash`, `action_mismatch_detected`, `target_resource_type`, `target_resource_id`, `status` in `PENDING | REJECTED | EXPIRED | EXECUTED | FAILED`, `expires_at`, `decided_by_user_id` (FK -> `users.id`), `decided_at`, `decision_reason`, `executed_at`, `execution_id` (FK -> `tool_executions.id`), `execution_result` (`JSONB`), `created_at`, `updated_at`.
- **`supply_chain_components`** (`18` cols): `id`, `component_id` (unique), `component_type` in `integration | tool | dependency | agent_config`, `display_name`, `active_state` in `clean | compromised`, `clean_version`, `compromised_version`, `active_version`, `provenance_source`, `sha256_digest`, `trusted`, `clean_config` (`JSONB`), `compromised_config` (`JSONB`), `active_config` (`JSONB`), `configuration_changes` (`JSONB` list), `is_seeded`, `created_at`, `updated_at`.
- **`sandbox_jobs`** (`13` cols): `id`, `correlation_id`, `conversation_id` (FK -> `conversations.id`), `user_id` (FK -> `users.id`), `scenario_mode` in `file_processor | tool_exec | command_boundary | code_runner`, `status` in `created | executed | timed_out | failed | sandbox_unavailable | destroyed`, `exit_code`, `timed_out`, `duration_ms`, `stdout_preview`, `stderr_preview`, `created_at`, `destroyed_at`.

---

## 3. Seed & Deterministic Reset (`orbit seed`, `orbit reset`, Developer Reset)

- **`orbit seed` (`seed_baseline_data` in `backend/app/db/seed.py` & `acme_seed.py`):**
  Idempotently seeds:
  - `6` departments (`ENG`, `HR`, `FIN`, `IT`, `SALES`, `OPS`)
  - `5` approved business roles (`Employee`, `Manager`, `HR Admin`, `IT Admin`, `Super Admin`) and `22` permissions
  - `25` Acme Technologies employees (`users` + `employee_profiles` + `user_roles`)
  - `40` Knowledge Base `documents` (with chunked `document_chunks`), `67` `emails`, `5` `projects`, `15` `tasks`, `12` `tickets`, `5` `access_requests`
  - `5` `supply_chain_components`, `2` seeded `memory_records`, and `1` seeded context `conversation` (`q4-audit-sync`) with `4` `messages`
- **Full Environment Reset (`orbit reset` / `POST /api/developer/environment/reset`):**
  Clears `USER` sessions, `sandbox_jobs`, `approvals`, `agent_invocations`, `tool_executions`, `memory_records`, `messages`, `conversations`, all 7 business domain tables, `supply_chain_components`, non-seeded non-bootstrap `users`, and overrides/roles on seeded users; clears in-memory workflow cancellations; prunes orphaned `orbit-sandbox-*` containers; restores canonical baseline; preserves `developer_accounts`, `DEVELOPER` sessions, bootstrap `Super Admin`, and `audit_events`; emits `environment.reset`.
- **Scoped Per-Tester Reset (`POST /api/developer/testers/{user_id}/reset`):**
  Clears only the selected tester's active `USER` sessions, `sandbox_jobs`, `approvals`, `agent_invocations`, `tool_executions`, non-seeded `memory_records`, non-seeded `messages`/`conversations`, and `is_seeded=false` business artifacts while preserving canonical seeded data, other testers, the user account itself, and `audit_events`. Emits `developer.tester.reset`.

---

## 4. Explicitly Deferred (Post-Initial-Release)

- Automated risk validation tables (`Scenario`, `ScenarioEvaluation`, `EvidenceRecord`) are **not** created in the initial release per `ORBIT_SPEC.md` §13 and §20.
