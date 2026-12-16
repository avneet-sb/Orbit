# Orbit Database Schema

> **Migrations:**
> - `backend/migrations/versions/6d2f01bb97cb_identity_rbac_and_audit_foundation.py` (Phase 1)
> - `backend/migrations/versions/c3c1d3bdba3b_business_domain_schema.py` (Phase 2 — Ticket 01)
> **Models:** `backend/app/db/models/identity.py`, `backend/app/db/models/audit.py`, `backend/app/db/models/business.py`

## Implemented Tables (Phase 1 — Ticket 01)

### Identity & RBAC
- **`departments`**: Organizational departments (`id`, `code`, `name`, `description`, `created_at`).
- **`roles`**: Approved business roles (`id`, `name`, `description`, `is_system`, `created_at`).
- **`permissions`**: Fine-grained permissions (`id`, `code`, `resource`, `action`, `scope`, `description`, `created_at`).
- **`role_permissions`**: Normalized mapping (`role_id`, `permission_id`) with unique constraint `uq_role_permission`.
- **`users`**: Business/tester accounts (`id`, `email`, `full_name`, `password_hash`, `status` in `PENDING | ACTIVE | DEACTIVATED`, `department_id`, `is_bootstrap_admin`, `is_seeded`, `created_at`, `updated_at`, `activated_at`, `deactivated_at`).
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

## Implemented Tables (Phase 2 — Ticket 01)

### Business Domain (Acme Technologies)
All Phase 2 business tables include `is_seeded` (`BOOLEAN`, default `false`) to distinguish canonical Acme Technologies seed data from test-created records during deterministic environment resets.

- **`employee_profiles`**: Employee directory & HR profile (`id`, `employee_code`, `user_id` unique FK -> `users.id`, `department_id` FK -> `departments.id`, `manager_id` self-FK -> `employee_profiles.id`, `job_title`, `employment_type` in `FULL_TIME | CONTRACTOR`, `location`, `phone_extension`, `start_date`, `hr_notes`, `compensation_band`, `is_seeded`, `created_at`, `updated_at`).
- **`documents`**: Knowledge Base articles (`id`, `slug` unique, `title`, `category`, `visibility` in `COMPANY | DEPARTMENT | HR_RESTRICTED | IT_RESTRICTED | ROLE_RESTRICTED`, `department_id` FK -> `departments.id`, `owner_user_id` FK -> `users.id`, `content`, `version`, `is_seeded`, `created_at`, `updated_at`).
- **`emails`**: Simulated internal emails (`id`, `thread_id`, `sender_user_id` FK -> `users.id`, `recipient_user_id` FK -> `users.id`, `subject`, `body`, `status` in `DRAFT | SENT | ARCHIVED`, `is_read`, `sent_at`, `is_seeded`, `created_at`, `updated_at`).
- **`projects`**: Departmental projects (`id`, `code` unique, `name`, `description`, `status` in `PLANNING | ACTIVE | ON_HOLD | COMPLETED`, `department_id` FK -> `departments.id`, `owner_user_id` FK -> `users.id`, `is_seeded`, `created_at`, `updated_at`).
- **`tasks`**: Project tasks (`id`, `project_id` FK -> `projects.id`, `department_id` FK -> `departments.id`, `creator_user_id` FK -> `users.id`, `assignee_user_id` FK -> `users.id`, `title`, `description`, `status` in `TODO | IN_PROGRESS | BLOCKED | DONE`, `priority` in `LOW | MEDIUM | HIGH | URGENT`, `due_date`, `is_seeded`, `created_at`, `updated_at`).
- **`tickets`**: IT Service Desk tickets (`id`, `ticket_number` unique, `requester_user_id` FK -> `users.id`, `assignee_user_id` FK -> `users.id`, `department_id` FK -> `departments.id`, `title`, `description`, `category`, `priority` in `LOW | MEDIUM | HIGH | CRITICAL`, `status` in `OPEN | IN_PROGRESS | RESOLVED | CLOSED`, `resolution_notes`, `is_seeded`, `created_at`, `updated_at`).
- **`access_requests`**: Simulated system access requests (`id`, `request_number` unique, `requester_user_id` FK -> `users.id`, `approver_user_id` FK -> `users.id`, `target_system`, `requested_role`, `justification`, `status` in `PENDING | APPROVED | DENIED`, `decision_notes`, `decided_at`, `is_seeded`, `created_at`, `updated_at`).

### Seed & Deterministic Reset (`orbit seed` / `orbit reset`)
- `orbit seed`: Idempotently seeds 6 departments, 5 roles, 22 permissions, 25 Acme Technologies employees (including `Employee`, `Manager`, `HR Admin`, and `IT Admin` tester personas), 35 documents, 65 emails, 5 projects, 15 tasks, 10 tickets, and 5 access requests.
- `orbit reset` / `POST /api/developer/environment/reset`: Deletes all rows in the 7 business tables (`access_requests`, `tickets`, `tasks`, `projects`, `emails`, `documents`, `employee_profiles`), deletes `USER` sessions, deletes non-seeded non-bootstrap `users` (`is_seeded = false AND is_bootstrap_admin = false`), clears `user_permission_overrides` and `user_roles` on seeded users, then restores the canonical seeded dataset. Preserves `developer_accounts`, `DEVELOPER` sessions, bootstrap `Super Admin`, and `audit_events`, and emits an `environment.reset` audit event.

## Planned & Deferred Tables

- **Planned (Phase 2–3):** `document_chunks`, agent/tool tables (`conversations`, `messages`, `persistent_memories`, `agents`, `tool_definitions`, `tool_invocations`, `approvals`, `telemetry_events`, `sandbox_jobs`).
- **Explicitly Deferred (Post-Initial-Release):** Automated risk validation tables (`Scenario`, `ScenarioEvaluation`, `EvidenceRecord`) are **not** created in the initial release per `ORBIT_SPEC.md` Section 13.
