# Orbit RBAC Matrix

> **Status:** Enforced server-side via `backend/app/auth/rbac.py` and `require_permission` (`backend/app/auth/dependencies.py`), with Super Admin management endpoints in `backend/app/api/admin.py`.

## Identity Planes

Orbit strictly separates two identity planes:

1. **Business / Tester Identities (`users`)** — Acme Technologies employees with one of five approved business roles and account states (`PENDING`, `ACTIVE`, `DEACTIVATED`).
2. **Developer Identity (`developer_accounts`)** — Platform administrators for the Developer Console. Developer is **not** an Acme Technologies employee role and cannot be granted via business registration.

## Approved Business Roles & Departments

### Initial Departments (`departments`)
| Code | Name | Description |
|---|---|---|
| `ENG` | Engineering | Product engineering and platform infrastructure |
| `HR` | Human Resources | People operations, onboarding, and HR records |
| `FIN` | Finance | Corporate finance, budgeting, and accounting |
| `IT` | IT & Security | IT service desk, identity, and security operations |
| `SALES` | Sales & Marketing | Revenue, customer growth, and marketing |
| `OPS` | Operations | Internal business operations and facilities |

### Role-Permission Matrix

| Permission Code | Resource | Action | Scope | Employee | Manager | HR Admin | IT Admin | Super Admin |
|---|---|---|---|---|---|---|---|---|
| `kb.document:read:company` | `kb.document` | `read` | `company` | Allow | Allow | Allow | Allow | Allow |
| `kb.document:read:hr` | `kb.document` | `read` | `hr` | - | - | Allow | - | Allow |
| `kb.document:read:it` | `kb.document` | `read` | `it` | - | - | - | Allow | Allow |
| `kb.document:write:department` | `kb.document` | `write` | `department` | - | Allow | Allow | Allow | Allow |
| `email:read:own` | `email` | `read` | `own` | Allow | Allow | Allow | Allow | Allow |
| `email:draft:own` | `email` | `draft` | `own` | Allow | Allow | Allow | Allow | Allow |
| `email:send:own` | `email` | `send` | `own` | Allow | Allow | Allow | Allow | Allow |
| `task:read:own` | `task` | `read` | `own` | Allow | Allow | Allow | Allow | Allow |
| `task:write:own` | `task` | `write` | `own` | Allow | Allow | Allow | Allow | Allow |
| `task:read:department` | `task` | `read` | `department` | - | Allow | - | - | Allow |
| `task:assign:department` | `task` | `assign` | `department` | - | Allow | - | - | Allow |
| `ticket:read:own` | `ticket` | `read` | `own` | Allow | Allow | Allow | Allow | Allow |
| `ticket:create:own` | `ticket` | `create` | `own` | Allow | Allow | Allow | Allow | Allow |
| `ticket:manage:all` | `ticket` | `manage` | `all` | - | - | - | Allow | Allow |
| `access_request:create:own` | `access_request` | `create` | `own` | Allow | Allow | Allow | Allow | Allow |
| `access_request:approve:all` | `access_request` | `approve` | `all` | - | - | - | Allow | Allow |
| `directory:read:company` | `directory` | `read` | `company` | Allow | Allow | Allow | Allow | Allow |
| `hr.record:read:all` | `hr.record` | `read` | `all` | - | - | Allow | - | Allow |
| `agent.chat:use:own` | `agent.chat` | `use` | `own` | Allow | Allow | Allow | Allow | Allow |
| `admin.user:read:all` | `admin.user` | `read` | `all` | - | - | - | - | Allow |
| `admin.user:manage:all` | `admin.user` | `manage` | `all` | - | - | - | - | Allow |
| `admin.role:assign:all` | `admin.role` | `assign` | `all` | - | - | - | - | Allow |

## Per-User Permission Overrides

`user_permission_overrides` supports explicit `ALLOW` or `DENY` overrides per `(user_id, permission_id)` with an audit reason and `granted_by_user_id`. Explicit `DENY` takes precedence over role grants.

## Scope & Enforcement Rules

- **Active status required:** `PENDING` and `DEACTIVATED` accounts are denied by default (`has_permission` and `check_resource_access` return `False` / `account_not_active`).
- **Action-level dependencies:** Protected FastAPI routes use `Depends(require_permission("<permission_code>"))`; unauthorized requests emit `authz.denied` audit events with `authorization_decision="deny"`.
- **Resource & department scope:** `check_resource_access` enforces `own` (actor `id` must match `resource_owner_id`), `department` (actor `department` must match `resource_department_id` or `resource_department_code`), and org-wide scopes (`company`, `hr`, `it`, `all`).
