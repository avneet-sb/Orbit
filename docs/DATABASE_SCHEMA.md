# Orbit Database Schema

> **Migration:** `backend/migrations/versions/6d2f01bb97cb_identity_rbac_and_audit_foundation.py`
> **Models:** `backend/app/db/models/identity.py`, `backend/app/db/models/audit.py`

## Implemented Tables (Phase 1 — Ticket 01)

### Identity & RBAC
- **`departments`**: Organizational departments (`id`, `code`, `name`, `description`, `created_at`).
- **`roles`**: Approved business roles (`id`, `name`, `description`, `is_system`, `created_at`).
- **`permissions`**: Fine-grained permissions (`id`, `code`, `resource`, `action`, `scope`, `description`, `created_at`).
- **`role_permissions`**: Normalized mapping (`role_id`, `permission_id`) with unique constraint `uq_role_permission`.
- **`users`**: Business/tester accounts (`id`, `email`, `full_name`, `password_hash`, `status` in `PENDING | ACTIVE | DEACTIVATED`, `department_id`, `is_bootstrap_admin`, `created_at`, `updated_at`, `activated_at`, `deactivated_at`).
- **`user_roles`**: Role assignments (`user_id`, `role_id`, `assigned_by_user_id`, `assigned_at`) with unique constraint `uq_user_role`.
- **`user_permission_overrides`**: Per-user `ALLOW | DENY` overrides (`user_id`, `permission_id`, `effect`, `reason`, `granted_by_user_id`, `created_at`).
- **`developer_accounts`**: Isolated platform administrator accounts (`id`, `username`, `email`, `full_name`, `password_hash`, `is_active`, `is_bootstrap`, `created_at`, `updated_at`).
- **`sessions`**: Server-side sessions (`id`, `token_hash`, `principal_type` in `USER | DEVELOPER`, `user_id`, `developer_account_id`, `expires_at`, `revoked_at`, `ip_address`, `user_agent`, `created_at`). Enforces mutual exclusivity between `user_id` and `developer_account_id` via `ck_sessions_principal_exclusive`.

### Durable Audit Log
- **`audit_events`**: Append-only security audit log aligned with `ORBIT_SPEC.md` Section 12.2:
  - `event_id`, `event_type`, `occurred_at`, `actor_type` (`user | agent | tool | system | developer`), `actor_id`
  - `authenticated_user_id`, `effective_role`, `agent_id`, `tool_id`
  - `conversation_id`, `session_id`, `workflow_id`, `correlation_id`
  - `resource_type`, `resource_id`, `action`, `outcome`, `authorization_decision`
  - `schema_version` (default `"1.0"`), `metadata` (`JSONB`)
  - **Database-level immutability:** Trigger `trg_audit_events_append_only` (`prevent_audit_events_mutation()`) raises an exception on any `UPDATE` or `DELETE`.

## Planned & Deferred Tables

- **Planned (Phase 2–3):** Business domain tables (`employee_profiles`, `projects`, `tasks`, `documents`, `document_chunks`, `emails`, `tickets`, `access_requests`), agent/tool tables (`conversations`, `messages`, `persistent_memories`, `agents`, `tool_definitions`, `tool_invocations`, `approvals`, `telemetry_events`, `sandbox_jobs`).
- **Explicitly Deferred (Post-Initial-Release):** Automated risk validation tables (`Scenario`, `ScenarioEvaluation`, `EvidenceRecord`) are **not** created in the initial release per `ORBIT_SPEC.md` Section 13.
