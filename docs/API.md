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
