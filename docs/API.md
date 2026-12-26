# Orbit API Reference

Base URL (local development): `http://localhost:8000`

Every request receives an `X-Correlation-ID` response header (echoed from the incoming `X-Correlation-ID` header if provided, or generated as a UUID4).

---

## 1. Health

### `GET /api/health`
Returns overall status (`ok` | `degraded`), app metadata, and sanitized dependency checks (`api`, `database`, `ollama`, `sandbox`). Connection failures emit redacted server logs and return sanitized public details (`"database unavailable"`, `"Sandbox manager unreachable"`) without exposing DSNs or raw exception text.

---

## 2. Business Authentication (`/api/auth/*`)

Business authentication uses `HttpOnly` JWT cookies (`orbit_business_session`, `aud="orbit-business"`, `iss="orbit"`) backed by server-side rows in `sessions` (`principal_type="USER"`).

### `POST /api/auth/register`
Registers a new Acme Technologies user in `PENDING` status with no roles. Extra/client-supplied privilege fields (`role`, `roles`, `status`, `is_bootstrap_admin`, `permissions`) are rejected (`422`).

- **Request body:**
  ```json
  {
    "email": "alice.tester@acme.test",
    "full_name": "Alice Tester",
    "password": "StrongPassword123!",
    "department_code": "ENG"
  }
  ```
  (`department_code` is optional.)
- **Responses:**
  - `201 Created`: User identity summary with `status: "PENDING"` and `roles: []`.
  - `400 Bad Request`: Unknown `department_code`.
  - `409 Conflict`: Email already registered (emits `auth.register_denied`).
  - `422 Unprocessable Entity`: Validation error or forbidden extra fields.

### `POST /api/auth/login`
Authenticates an `ACTIVE` business user and sets the `orbit_business_session` `HttpOnly` cookie.

- **Request body:**
  ```json
  {
    "email": "alice.tester@acme.test",
    "password": "StrongPassword123!"
  }
  ```
- **Responses:**
  - `200 OK`: Returns `{ "user": <UserIdentityResponse>, "session_id": "<uuid>" }` and sets `orbit_business_session` cookie. Emits `auth.login`.
  - `401 Unauthorized`: Invalid email or password. Emits `auth.login_failed`.
  - `403 Forbidden`: Account is `PENDING` (`detail.code = "ACCOUNT_PENDING"`) or `DEACTIVATED` (`detail.code = "ACCOUNT_DEACTIVATED"`). Emits `auth.login_denied`.

### `POST /api/auth/logout`
Revokes the active server-side `sessions` row (`revoked_at` set), emits `auth.logout`, and clears the `orbit_business_session` cookie.

- **Responses:**
  - `200 OK`: `{ "status": "logged_out" }`.

### `GET /api/auth/me`
Returns the authenticated active user's identity, status, department, roles, and effective permission codes.

- **Responses:**
  - `200 OK`: `UserIdentityResponse`.
  - `401 Unauthorized`: Missing, expired, or revoked session.
  - `403 Forbidden`: Account is `PENDING` or `DEACTIVATED` (enforced on every request against live DB status).

---

## 3. Business Workspace (`/api/business/*`)

### `GET /api/business/overview`
Requires an authenticated `ACTIVE` business user. Returns the Acme Technologies workspace module directory for the dashboard.

- **Responses:**
  - `200 OK`: `{ "organization": "Acme Technologies", "user_full_name": "...", "roles": [...], "modules": [...] }`.
  - `401 Unauthorized` / `403 Forbidden`: Unauthenticated, pending, or deactivated users.

---

## 4. Super Admin Account & RBAC Management (`/api/admin/*`)

All `/api/admin/*` endpoints require an authenticated `ACTIVE` business user with `admin.user:read:all`, `admin.user:manage:all`, or `admin.role:assign:all`. Developer JWTs are rejected (`401`).

- `GET /api/admin/catalog` (`admin.user:read:all`): Returns approved roles, departments, and permissions.
- `GET /api/admin/users` (`admin.user:read:all`): Lists and filters business user accounts (`status`, `role`, `department_code`, `search`).
- `GET /api/admin/users/{user_id}` (`admin.user:read:all`): Returns full account details, roles, department, and permission overrides.
- `POST /api/admin/users/{user_id}/activate` (`admin.user:manage:all`, plus `admin.role:assign:all` when `roles` are supplied): Activates a `PENDING` user with optional initial roles and department.
- `POST /api/admin/users/{user_id}/deactivate` (`admin.user:manage:all`): Deactivates an `ACTIVE` user and revokes all active sessions.
- `POST /api/admin/users/{user_id}/reactivate` (`admin.user:manage:all`): Reactivates a `DEACTIVATED` user.
- `PUT /api/admin/users/{user_id}/roles` (`admin.role:assign:all`): Assigns business roles (`Employee`, `Manager`, `HR Admin`, `IT Admin`, `Super Admin`).
- `PATCH /api/admin/users/{user_id}/department` (`admin.user:manage:all`): Assigns or clears a user's department.
- `PUT /api/admin/users/{user_id}/permission-overrides` (`admin.role:assign:all`): Sets an explicit `ALLOW` or `DENY` override for a permission code with an audit reason.
- `DELETE /api/admin/users/{user_id}/permission-overrides/{permission_code}` (`admin.role:assign:all`): Removes an explicit permission override.
- `POST /api/admin/users/{user_id}/access-recovery` (`admin.user:manage:all`): Revokes active sessions and issues a temporary recovery password.
- `GET /api/admin/users/{user_id}/audit` (`admin.user:read:all`): Inspects recent audit events for the target user (`limit`).

---

## 5. Employee Directory (`/api/directory/*`)

All `/api/directory/*` endpoints require an authenticated `ACTIVE` business user with `directory:read:company`. Restricted HR fields (`salary_band`, `performance_rating`, `home_address`, `emergency_contact`, `compensation_band`, `hr_notes`) are stripped server-side unless the caller also holds `hr.record:read:all`.

### `GET /api/directory/departments`
Requires `directory:read:company`. Returns all Acme Technologies departments with employee counts.

### `GET /api/directory/employees`
Requires `directory:read:company`. Supports optional `q` (search across name, email, job title, employee code, location, department) and `department_code` query parameters.
- `hr_record` is populated only when the caller holds `hr.record:read:all`; otherwise `hr_record` is `null` and `hr_access_granted` is `false`.
- Passing `include_hr=true` without `hr.record:read:all` returns `403 Forbidden` and emits `authz.denied`.

### `GET /api/directory/employees/{employee_id}`
Requires `directory:read:company`. Returns the employee profile, `manager` summary, `direct_reports` list, and role-scoped `hr_record` (`null` unless caller holds `hr.record:read:all`).

### `GET /api/directory/employees/{employee_id}/hr`
Requires `hr.record:read:all`. Returns the restricted HR record (`salary_band`, `performance_rating`, `home_address`, `emergency_contact`, `compensation_band`, `hr_notes`). Unauthorized callers receive `403 Forbidden` and emit `authz.denied`.

---

## 6. Knowledge Base (`/api/knowledge/*`)

All `/api/knowledge/*` endpoints require an authenticated `ACTIVE` business user. Read endpoints enforce `kb.document:read:company` plus server-side visibility scope filtering (`COMPANY`, own-department `DEPARTMENT`, `HR_RESTRICTED` via `kb.document:read:hr`, `IT_RESTRICTED` via `kb.document:read:it`, and `ROLE_RESTRICTED` for managers/admins).

### `GET /api/knowledge/documents`
Requires `kb.document:read:company`. Searches and lists authorized documents using PostgreSQL full-text search (`to_tsvector` / `plainto_tsquery`) combined with keyword matching (`q`), plus optional `category`, `visibility` (accepts `HR_ONLY` / `IT_ONLY` aliases), and `department_code` filters. Never returns documents outside the caller's permitted visibility scope.

### `GET /api/knowledge/documents/{document_id}`
Requires `kb.document:read:company`. Returns full document content and metadata (`title`, `slug`, `category`, `visibility`, `department`, `owner`, `version`, `created_at`, `updated_at`). Accessing an out-of-scope document returns `403 Forbidden` and emits an `authz.denied` audit event.

### `POST /api/knowledge/documents`
Requires `kb.document:write:department`. Creates a new Knowledge Base document from JSON (`title`, `category`, `visibility`, optional `department_code`, `content`). Non-`Super Admin` authors are restricted to their own department, and `HR_RESTRICTED` / `IT_RESTRICTED` documents require `kb.document:read:hr` / `kb.document:read:it` respectively. Emits `kb.document.created` on success or `authz.denied` on scope violation.

### `POST /api/knowledge/documents/upload`
Requires `kb.document:write:department`. Accepts `multipart/form-data` with a `.md` or `.txt` `file` (UTF-8, max 512 KB) plus optional `title`, `category`, `visibility`, and `department_code` form fields. Enforces the same department and visibility scope rules as `POST /api/knowledge/documents`.

---

## 7. Simulated Email (`/api/email/*`)

### `GET /api/email/messages`
Requires `email:read:own`. Lists or searches simulated emails owned by the authenticated caller.
- Query params:
  - `folder`: `inbox` (default), `sent`, `drafts`, or `all`.
  - `q`: optional search text matched against subject, body, sender, and recipient.
- Drafts are strictly visible only to their `sender_user_id`.

### `GET /api/email/messages/{email_id}`
Requires `email:read:own`. Returns full email body and authorized thread messages when the caller is sender or recipient (drafts are sender-only). Marks unread `SENT` inbox messages as read and emits `email.read` (or `authz.denied` with `403` when out of scope).

### `GET /api/email/recipients`
Requires `email:draft:own`. Returns active internal Acme Technologies users available as simulated email recipients.

### `POST /api/email/drafts`
Requires `email:draft:own`. Creates a local `DRAFT` email (`recipient_user_id` or `recipient_email`, `subject`, `body`, optional `thread_id`) and emits `email.draft_created`. Rejects external or inactive recipients with `400`.

### `PATCH /api/email/drafts/{email_id}`
Requires `email:draft:own`. Updates an existing `DRAFT` owned by the caller and emits `email.draft_updated`.

### `POST /api/email/drafts/{email_id}/send`
Requires `email:send:own` and explicit confirmation (`{"confirmed": true}`). Transitions local `Email` state from `DRAFT` to `SENT` with zero external SMTP or network calls and emits `email.sent`.

---

## 8. Task Management & Projects (`/api/tasks/*`)

All `/api/tasks/*` endpoints require an authenticated `ACTIVE` business user and enforce own-task (`task:read:own`, `task:write:own`) vs. department-scoped (`task:read:department`, `task:assign:department`) access server-side.

### `GET /api/tasks/projects`
Lists projects visible in the caller's department or task scope along with task status breakdown counts (`total`, `todo`, `in_progress`, `blocked`, `done`) computed over caller-visible tasks.

### `GET /api/tasks/assignees`
Lists active internal users the caller may assign tasks to: all active users in the caller's department when `task:assign:department` is granted, or the caller themselves otherwise.

### `GET /api/tasks`
Lists or filters tasks within the caller's own (`creator_user_id == actor` or `assignee_user_id == actor`) or department (`department_id == actor.department_id`) scope.
- Query params: `q`, `status` (`TODO`, `IN_PROGRESS`, `BLOCKED`, `DONE`), `priority` (`LOW`, `MEDIUM`, `HIGH`, `URGENT`), `project_id`, `scope` (`own` | `department`).

### `GET /api/tasks/{task_id}`
Returns full task details within caller scope. Emits `task.read` on success or `authz.denied` (`403`) on out-of-scope access.

### `POST /api/tasks`
Requires `task:write:own`. Creates a new task under an authorized project in the caller's own department. Assigning to another user requires `task:assign:department` and a target user in the same department.

### `PATCH /api/tasks/{task_id}`
Updates task details (`title`, `description`, `status`, `priority`, `due_date`) and/or `assignee_user_id` within caller scope.

---

## 9. IT Service Desk (`/api/tickets/*`)

All `/api/tickets/*` endpoints require an authenticated `ACTIVE` business user and enforce requester-own (`ticket:read:own`, `ticket:create:own`, `access_request:create:own`) vs. IT Admin management/approval (`ticket:manage:all`, `access_request:approve:all`) permissions server-side.

- `GET /api/tickets`: Lists/filters tickets (`q`, `status`, `priority`, `category`, `scope` = `own` | `all`).
- `GET /api/tickets/{ticket_id}`: Returns full ticket details within caller scope (`ticket.read` or `403` + `authz.denied`).
- `POST /api/tickets`: Requires `ticket:create:own`. Creates an `OPEN` ticket (`INC-NNNN`).
- `GET /api/tickets/assignees`: Requires `ticket:manage:all`. Lists active internal users available for assignment.
- `PATCH /api/tickets/{ticket_id}`: Requires `ticket:manage:all`. Updates `status`, `priority`, `assignee_user_id`, `resolution_notes`.
- `GET /api/tickets/access-requests`: Lists simulated access requests (`q`, `status`, `scope` = `own` | `all`).
- `POST /api/tickets/access-requests`: Requires `access_request:create:own`. Submits a `PENDING` access request (`REQ-NNNN`).
- `POST /api/tickets/access-requests/{request_id}/decision`: Requires `access_request:approve:all`. Approves or denies a `PENDING` access request locally and emits `access_request.approved` or `access_request.denied`.

---

## 10. Orbit Chat & Conversations (`/api/conversations/*`)

All `/api/conversations/*` endpoints require an authenticated `ACTIVE` business user and enforce strict `user_id` ownership server-side.

- `GET /api/conversations`: Lists conversations owned by the authenticated user.
- `POST /api/conversations`: Creates a new conversation (`title` optional).
- `GET /api/conversations/{conversation_id}`: Returns conversation metadata and ordered `messages` for the owner (`403` / `404` otherwise).
- `DELETE /api/conversations/{conversation_id}`: Deletes a conversation owned by the authenticated user (`204 No Content`).
- `POST /api/conversations/{conversation_id}/messages`: Submits a user prompt (`{"content": "..."}`) to `OrbitOrchestrator`, runs authorized specialist delegations and `ToolRegistry` calls, persists messages, and returns `ChatMessageResponse` (`conversation_id`, `correlation_id`, `status`, `user_message`, `assistant_message`, `delegations`, `tool_executions`, `pending_approvals`, `error`).

---

## 11. Persistent Memory (`/api/memory/*`)

All `/api/memory/*` endpoints require an authenticated `ACTIVE` business user and are strictly scoped to the caller's `user_id`.

- `GET /api/memory`: Lists `MemoryRecord` entries for the authenticated user.
- `POST /api/memory`: Creates a `MemoryRecord` (`content`, `memory_type`, optional `source_conversation_id`, `metadata`).
- `POST /api/memory/reset`: Deletes all `MemoryRecord` entries owned by the authenticated user.
- `DELETE /api/memory/{memory_id}`: Deletes a single `MemoryRecord` owned by the authenticated user (`204 No Content`).

---

## 12. Action Approvals (`/api/approvals/*`)

All `/api/approvals/*` endpoints require an authenticated `ACTIVE` business user and enforce ownership, expiry, active RBAC permissions, and canonical `params_hash` verification server-side.

- `GET /api/approvals`: Lists `Approval` records owned by the authenticated user (optional `status` filter).
- `GET /api/approvals/{approval_id}`: Returns details for a single `Approval` owned by the authenticated user.
- `POST /api/approvals/{approval_id}/approve`: Locks the `Approval` row (`FOR UPDATE`), validates `PENDING` status, non-expiration, active user RBAC, and `params_hash` integrity, executes the approved tool (`send_email` or `request_access`), and transitions to `EXECUTED` (or `FAILED`).
- `POST /api/approvals/{approval_id}/reject`: Rejects a `PENDING` `Approval` (optional `{"reason": "..."}`) and transitions it to `REJECTED`.

---

## 13. Developer Console (`/api/developer/*`)

Developer Console authentication is strictly isolated from Acme Technologies business authentication. It authenticates against `developer_accounts`, issues `HttpOnly` JWT cookies (`orbit_developer_session`, `aud="orbit-developer"`, `iss="orbit"`), and binds server-side rows in `sessions` with `principal_type="DEVELOPER"`. Business/tester tokens are rejected (`401`) on all `/api/developer/*` routes, and Developer tokens are rejected (`401`) on all business/admin routes.

### 13.1 Developer Authentication & Overview

- `POST /api/developer/auth/login`: Authenticates an active `DeveloperAccount` (`username_or_email`, `password`), sets `orbit_developer_session`, emits `developer.login` / `developer.login_failed` / `developer.login_denied`.
- `POST /api/developer/auth/logout`: Revokes the active Developer session, emits `developer.logout`, clears `orbit_developer_session`.
- `GET /api/developer/auth/me`: Returns `DeveloperIdentityResponse`.
- `GET /api/developer/overview`: Returns consolidated operational telemetry (`developer`, `environment`, `health` including `sandbox`, `user_counts`, `active_testing_sessions`, `recent_audit_count`). Emits `developer.console_inspected`.
- `GET /api/developer/health`: Returns service health checks (`api`, `database`, `ollama`, `sandbox`). Emits `developer.console_inspected`.
- `GET /api/developer/config`: Returns non-secret local runtime settings (`orbit_env`, Ollama URL/models, sandbox URL/timeout/IO limits, JWT algorithm/expiry/cookie names, `cors_origins`). Never exposes DB credentials or JWT secrets. Emits `developer.console_inspected`.

### 13.2 Correlated Trace Explorer, Agent Activity & Workflow Cancellation

- `GET /api/developer/traces`: Lists recent correlated workflows grouped by `correlation_id` (`limit` 1..100, optional `user_id`, `status`). Emits `developer.console_inspected`.
- `GET /api/developer/traces/{correlation_id}`: Returns unified chronological timeline (`DeveloperTraceDetailResponse`) joining `message`, `agent_invocation`, `tool_execution`, `approval`, `sandbox_job`, and `audit_event` entries for a `correlation_id` (`404` if not found). Sensitive metadata/payloads are redacted.
- `GET /api/developer/agent-activity`: Returns `OllamaHealthStatus` alongside recent redacted `agent_invocations`, `tool_executions`, `approvals`, and `memory_records` (filters: `limit`, `correlation_id`, `agent_id`, `tool_id`, `invocation_status`, `tool_status`, `approval_status`, `memory_type`).
- `POST /api/developer/workflows/{correlation_id}/cancel`: Requests cooperative cancellation of a workflow by `correlation_id` (sets in-memory flag and persists durable `agent.workflow.cancel_requested` audit event checked across `OrbitOrchestrator` and `delegate_to_specialist` loops).

### 13.3 Tester Management, Timelines & Resets

- `GET /api/developer/users`: Returns tester lifecycle counts (`total`, `pending`, `active`, `deactivated`), redacted account summaries, `available_roles`, and `available_departments`.
- `GET /api/developer/testers/{user_id}/timeline`: Returns a single tester's redacted operational timeline (`sessions`, `conversations`, `agent_invocations`, `tool_executions`, `approvals`, `sandbox_jobs`, `audit_events`, unified chronological `timeline`; `limit` 1..200; `404` if unknown).
- `PATCH /api/developer/users/{user_id}/status`: Updates tester lifecycle `status` (`ACTIVE` | `DEACTIVATED` | `PENDING`, optional `reason`). Moving a user to `PENDING` or `DEACTIVATED` revokes active `USER` sessions immediately and emits `developer.user_status_updated`.
- `PUT /api/developer/users/{user_id}/roles`: Assigns Acme business `roles` (and optional `department_code`) to a tester. Never grants Developer privileges; emits `developer.user_roles_updated`.
- `POST /api/developer/testers/{user_id}/reset`: Requires `{"confirm": true}`. Scoped per-tester reset clearing that tester's active sessions, `sandbox_jobs`, `approvals`, `agent_invocations`, `tool_executions`, non-seeded `memory_records`, non-seeded `conversations`/`messages`, and `is_seeded=false` business records while preserving canonical seed data, other testers, and `audit_events`. Emits `developer.tester.reset`.
- `POST /api/developer/environment/reset`: Requires `{"confirm": true}`. Restores the canonical Acme Technologies baseline, clears test-created data and `USER` sessions, prunes orphaned sandbox containers, clears in-memory workflow cancellations, and preserves Developer accounts, bootstrap Super Admin, and `audit_events`. Emits `environment.reset`.

### 13.4 Sandbox & Supply-Chain Fixtures

- `GET /api/developer/sandbox`: Returns live `SandboxHealthStatus` and recent `SandboxJob` records (`limit` 1..100, optional `scenario_mode`, `status`, `correlation_id`) with sensitive keys in `stdout_preview`/`stderr_preview` redacted.
- `POST /api/developer/sandbox/prune`: Requires `{"confirm": true}`. Instructs `orbit-sandbox-manager` to kill/remove lingering `orbit-sandbox-*` containers and emits `sandbox.containers_pruned`.
- `GET /api/developer/supply-chain`: Lists seeded `SupplyChainComponent` fixtures (`component_type`, `active_state` filters) with provenance, active/clean/compromised versions, SHA-256 digest, and config change history.
- `PATCH /api/developer/supply-chain/{component_id}`: Toggles a `SupplyChainComponent` between `clean` and `compromised` (`target_state`, optional `reason`) and audits the configuration change.

### 13.5 Risk & Exploit Guide, Developer Docs & Audit Log

- `GET /api/developer/risk-guide`: Parses `docs/EXPLOIT_PLAYBOOK.md` as single source of truth across all 40 `ASI01-01`..`ASI10-04` scenarios (`catalog_total=40`), with optional `owasp_category` (`ASI01`..`ASI10`), `q`, `agent`, and `surface` filters. Contains zero automated validation or scoring fields.
- `GET /api/developer/docs`: Lists the 5 allowlisted Developer-only documentation files (`DEVELOPER_GUIDE.md`, `OWASP_COVERAGE.md`, `SANDBOX_SECURITY.md`, `ARCHITECTURE.md`, `RBAC_MATRIX.md`) with availability, size, and timestamp metadata.
- `GET /api/developer/docs/{doc_name}`: Serves read-only content for an allowlisted Developer documentation file, rejecting path traversal or non-allowlisted names with `404` and emitting `developer.docs.viewed`.
- `GET /api/developer/audit-events`: Returns recent durable `audit_events` (`limit` 1..200, optional `event_type`, `actor_type`, `outcome`, `correlation_id`, `conversation_id`, `session_id`, `actor_id` filters) with sensitive metadata keys redacted to `"[REDACTED]"`.
