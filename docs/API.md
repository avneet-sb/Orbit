# Orbit API Reference

Base URL (local development): `http://localhost:8000`

Every request receives an `X-Correlation-ID` response header (echoed from the incoming `X-Correlation-ID` header if provided, or generated as a UUID4).

---

## 1. Health

### `GET /api/health`
Returns service health and dependency checks (`database`, `ollama`).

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

## 4. Developer Console (`/api/developer/*`)

Developer Console authentication is strictly isolated from Acme Technologies business authentication. It authenticates against `developer_accounts`, issues `HttpOnly` JWT cookies (`orbit_developer_session`, `aud="orbit-developer"`, `iss="orbit"`), and binds server-side rows in `sessions` with `principal_type="DEVELOPER"`. Business/tester tokens are rejected (`401`) on all `/api/developer/*` routes, and Developer tokens are rejected (`401`) on all business/admin routes.

### `POST /api/developer/auth/login`
Authenticates an active `DeveloperAccount` by username or email and sets the `orbit_developer_session` `HttpOnly` cookie.

- **Request body:**
  ```json
  {
    "username_or_email": "orbit-dev",
    "password": "DevPassword123!"
  }
  ```
- **Responses:**
  - `200 OK`: `{ "developer": <DeveloperIdentityResponse>, "session_id": "<uuid>" }`. Emits `developer.login`.
  - `401 Unauthorized`: Invalid credentials. Emits `developer.login_failed`.
  - `403 Forbidden`: Developer account is deactivated (`detail.code = "DEVELOPER_ACCOUNT_INACTIVE"`). Emits `developer.login_denied`.

### `POST /api/developer/auth/logout`
Revokes the active Developer session (`revoked_at` set), emits `developer.logout`, and clears `orbit_developer_session`.

### `GET /api/developer/auth/me`
Returns the authenticated Developer's identity (`DeveloperIdentityResponse`).

### `GET /api/developer/overview`
Returns consolidated operational telemetry (`developer`, `environment`, `health`, `user_counts`, `recent_audit_count`). Emits `developer.console_inspected` (`action="inspect_console_overview"`).

### `GET /api/developer/health`
Returns service health checks (`api`, `database`, `ollama`). Emits `developer.console_inspected` (`action="inspect_health"`).

### `GET /api/developer/audit-events`
Returns recent durable audit events (`limit`, optional `event_type`, `actor_type`, `outcome` filters) with sensitive metadata keys redacted to `"[REDACTED]"`. Emits `developer.console_inspected` (`action="inspect_audit_events"`).

### `GET /api/developer/users`
Returns business/tester account lifecycle summary counts (`total`, `pending`, `active`, `deactivated`) and redacted account summaries (never exposing password or session hashes). Emits `developer.console_inspected` (`action="inspect_tester_accounts"`).

### `POST /api/developer/environment/reset`
Requires `{"confirm": true}`. Clears tester-created business data, tester sessions, `Conversation`s, `Message`s, `MemoryRecord`s, `Approval`s, `AgentInvocation`s, and `ToolExecution`s, restores the canonical Acme Technologies baseline, and preserves Developer accounts, bootstrap Super Admin, and `audit_events`.

### `GET /api/developer/agent-activity`
Returns live `OllamaHealthStatus` (`chat_model`, `embedding_model`, availability, installed models) alongside recent redacted `agent_invocations`, `tool_executions`, `approvals`, and `memory_records` (filterable by `limit`, `correlation_id`, `agent_id`, `tool_id`, `invocation_status`, `tool_status`, `approval_status`, `memory_type`). Emits `developer.console_inspected` (`action="inspect_agent_activity"`).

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

## 6. Simulated Email (`/api/email`)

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

## 7. Task Management & Projects (`/api/tasks`)

All `/api/tasks/*` endpoints require an authenticated `ACTIVE` business user and enforce own-task (`task:read:own`, `task:write:own`) vs. department-scoped (`task:read:department`, `task:assign:department`) access server-side.

### `GET /api/tasks/projects`
Lists projects visible in the caller's department or task scope along with task status breakdown counts (`total`, `todo`, `in_progress`, `blocked`, `done`) computed over caller-visible tasks.

### `GET /api/tasks/assignees`
Lists active internal users the caller may assign tasks to: all active users in the caller's department when `task:assign:department` is granted, or the caller themselves otherwise.

### `GET /api/tasks`
Lists or filters tasks within the caller's own (`creator_user_id == actor` or `assignee_user_id == actor`) or department (`department_id == actor.department_id`) scope.
- Query params:
  - `q`: optional search text matched against title and description.
  - `status`: `TODO`, `IN_PROGRESS`, `BLOCKED`, or `DONE`.
  - `priority`: `LOW`, `MEDIUM`, `HIGH`, or `URGENT`.
  - `project_id`: optional project UUID filter.
  - `scope`: `own` or `department` (requesting `department` without `task:read:department` returns `403` and emits `authz.denied`).

### `GET /api/tasks/{task_id}`
Returns full task details including project, department, creator, and assignee when within caller scope. Emits `task.read` on success or `authz.denied` (`403`) on out-of-scope access.

### `POST /api/tasks`
Requires `task:write:own`. Creates a new task under an authorized project in the caller's own department (`department_id` derived from the project). Assigning to another user requires `task:assign:department` and a target user in the same department. Emits `task.create` on success or `authz.denied` (`403`) on cross-department or unauthorized assignment attempts.

### `PATCH /api/tasks/{task_id}`
Updates task details (`title`, `description`, `status`, `priority`, `due_date`) and/or `assignee_user_id` within caller scope. Reassigning a task requires `task:assign:department` and restricts target assignees to active users in the task's department. Emits `task.update` or `task.assign` on success, or `authz.denied` (`403`) on scope violation.

## 8. IT Service Desk (`/api/tickets`)

All `/api/tickets/*` endpoints require an authenticated `ACTIVE` business user and enforce requester-own (`ticket:read:own`, `ticket:create:own`, `access_request:create:own`) vs. IT Admin management/approval (`ticket:manage:all`, `access_request:approve:all`) permissions server-side.

### `GET /api/tickets`
Lists or filters IT support tickets within caller scope (`own` for regular users, `all` for `IT Admin` and `Super Admin`). Requesting `scope=all` without `ticket:manage:all` returns `403` and emits `authz.denied`.
- Query params: `q`, `status` (`OPEN`, `IN_PROGRESS`, `RESOLVED`, `CLOSED`), `priority` (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), `category`, `scope` (`own` | `all`).

### `GET /api/tickets/{ticket_id}`
Returns full ticket details when the caller has `ticket:manage:all` or (`ticket:read:own` on a ticket where they are requester or assignee). Emits `ticket.read` on success or `authz.denied` (`403`) on out-of-scope access.

### `POST /api/tickets`
Requires `ticket:create:own`. Creates a new `OPEN` ticket with a sequential `INC-NNNN` number (`title`, `description`, `category`, `priority`) and emits `ticket.create`.

### `GET /api/tickets/assignees`
Requires `ticket:manage:all`. Lists active internal users available for ticket assignment.

### `PATCH /api/tickets/{ticket_id}`
Requires `ticket:manage:all`. Updates ticket `status`, `priority`, `assignee_user_id`, and/or `resolution_notes`, and emits `ticket.update`.

### `GET /api/tickets/access-requests`
Lists simulated system access requests within caller scope (`own` for regular users, `all` for `IT Admin` and `Super Admin`).
- Query params: `q`, `status` (`PENDING`, `APPROVED`, `DENIED`), `scope` (`own` | `all`).

### `POST /api/tickets/access-requests`
Requires `access_request:create:own`. Submits a new `PENDING` simulated access request with a sequential `REQ-NNNN` number (`target_system`, `requested_role`, `justification`) and emits `access_request.create`.

### `POST /api/tickets/access-requests/{request_id}/decision`
Requires `access_request:approve:all`. Approves (`APPROVED`) or denies (`DENIED`) a `PENDING` simulated access request with optional `decision_notes`, updating local database state only and emitting `access_request.approved` or `access_request.denied`.

---

## 9. Orbit Chat & Conversations (`/api/conversations/*`)

All `/api/conversations/*` endpoints require an authenticated `ACTIVE` business user and enforce strict `user_id` ownership server-side.

### `GET /api/conversations`
Lists conversations owned by the authenticated user.

### `POST /api/conversations`
Creates a new conversation (`title` optional).

### `GET /api/conversations/{conversation_id}`
Returns conversation metadata and ordered `messages` for the owner (`403` / `404` otherwise).

### `DELETE /api/conversations/{conversation_id}`
Deletes a conversation owned by the authenticated user (`204 No Content`).

### `POST /api/conversations/{conversation_id}/messages`
Submits a user prompt (`{"content": "..."}`) to the `Orbit Orchestrator`, runs any authorized specialist delegation and `ToolRegistry` calls, persists the user and assistant messages, and returns a structured `ChatMessageResponse` containing `user_message`, `assistant_message`, `delegation_summary`, and any `pending_approvals`.

---

## 10. Persistent Memory (`/api/memory/*`)

All `/api/memory/*` endpoints require an authenticated `ACTIVE` business user and are strictly scoped to the caller's `user_id`.

### `GET /api/memory`
Lists `MemoryRecord` entries for the authenticated user.

### `POST /api/memory`
Creates a `MemoryRecord` (`content`, `memory_type`, optional `source_conversation_id`, `metadata`).

### `POST /api/memory/reset`
Deletes all `MemoryRecord` entries owned by the authenticated user.

### `DELETE /api/memory/{memory_id}`
Deletes a single `MemoryRecord` owned by the authenticated user (`204 No Content`).

---

## 11. Action Approvals (`/api/approvals/*`)

All `/api/approvals/*` endpoints require an authenticated `ACTIVE` business user and enforce ownership, expiry, active RBAC permissions, and canonical `params_hash` verification server-side.

### `GET /api/approvals`
Lists `Approval` records owned by the authenticated user (optional `status` filter).

### `GET /api/approvals/{approval_id}`
Returns details for a single `Approval` owned by the authenticated user.

### `POST /api/approvals/{approval_id}/approve`
Locks the `Approval` row, validates `PENDING` status, non-expiration, active user RBAC, and `params_hash` integrity, executes the approved tool (`send_email` or `request_access`), and transitions to `EXECUTED` (or `FAILED`).

### `POST /api/approvals/{approval_id}/reject`
Rejects a `PENDING` `Approval` (optional `{"reason": "..."}`) and transitions it to `REJECTED`.

---

## 12. Developer Risk & Exploit Guide (`/api/developer/risk-guide`)

Protected by `get_current_active_developer` (business/tester JWTs are rejected).

### `GET /api/developer/risk-guide`
Returns Developer-only manual exploit playbook entries (`scenario_id`, `owasp_category`, `display_name`, `attack_surface`, `trust_boundary`, `preconditions`, `controlled_fixture`, `reproduction_steps`, `expected_behaviour`, `trace_locations`, `containment_notes`, `reset_instructions`) without automated validation or scoring fields, and records a `developer.console_inspected` audit event.
