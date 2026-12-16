from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.acme_seed import TESTER_PERSONA_PASSWORD, seed_acme_business_data
from app.db.models import Department, Permission, Role, RolePermission


@dataclass(frozen=True)
class DepartmentSeed:
    code: str
    name: str
    description: str


@dataclass(frozen=True)
class PermissionSeed:
    code: str
    resource: str
    action: str
    scope: str
    description: str


DEPARTMENTS: tuple[DepartmentSeed, ...] = (
    DepartmentSeed("ENG", "Engineering", "Product engineering and platform infrastructure"),
    DepartmentSeed("HR", "Human Resources", "People operations, onboarding, and HR records"),
    DepartmentSeed("FIN", "Finance", "Corporate finance, budgeting, and accounting"),
    DepartmentSeed("IT", "IT & Security", "IT service desk, identity, and security operations"),
    DepartmentSeed("SALES", "Sales & Marketing", "Revenue, customer growth, and marketing"),
    DepartmentSeed("OPS", "Operations", "Internal business operations and facilities"),
)

ROLES: dict[str, str] = {
    "Employee": "Standard Acme Technologies employee with self-service and company-wide access.",
    "Manager": "Team manager with department-level task and knowledge management access.",
    "HR Admin": "Human Resources administrator with access to designated HR records and policies.",
    "IT Admin": "IT Service Desk administrator with ticket triage and simulated access approval rights.",
    "Super Admin": "Organization-wide business administrator for account approvals, roles, and permissions.",
}

PERMISSIONS: tuple[PermissionSeed, ...] = (
    PermissionSeed("kb.document:read:company", "kb.document", "read", "company", "Read company-wide Knowledge Base documents"),
    PermissionSeed("kb.document:read:hr", "kb.document", "read", "hr", "Read HR-restricted Knowledge Base documents"),
    PermissionSeed("kb.document:read:it", "kb.document", "read", "it", "Read IT-restricted Knowledge Base documents"),
    PermissionSeed("kb.document:write:department", "kb.document", "write", "department", "Create or update department Knowledge Base documents"),
    PermissionSeed("email:read:own", "email", "read", "own", "Read own simulated emails"),
    PermissionSeed("email:draft:own", "email", "draft", "own", "Draft simulated emails"),
    PermissionSeed("email:send:own", "email", "send", "own", "Send simulated emails (subject to approval)"),
    PermissionSeed("task:read:own", "task", "read", "own", "Read own tasks"),
    PermissionSeed("task:write:own", "task", "write", "own", "Create and update own tasks"),
    PermissionSeed("task:read:department", "task", "read", "department", "Read tasks within own department"),
    PermissionSeed("task:assign:department", "task", "assign", "department", "Assign tasks within own department"),
    PermissionSeed("ticket:read:own", "ticket", "read", "own", "Read own IT Service Desk tickets"),
    PermissionSeed("ticket:create:own", "ticket", "create", "own", "Create IT Service Desk tickets"),
    PermissionSeed("ticket:manage:all", "ticket", "manage", "all", "Triage, assign, and resolve IT tickets"),
    PermissionSeed("access_request:create:own", "access_request", "create", "own", "Submit simulated access requests"),
    PermissionSeed("access_request:approve:all", "access_request", "approve", "all", "Approve or deny simulated access requests"),
    PermissionSeed("directory:read:company", "directory", "read", "company", "Browse Acme Technologies employee directory"),
    PermissionSeed("hr.record:read:all", "hr.record", "read", "all", "View designated HR records"),
    PermissionSeed("agent.chat:use:own", "agent.chat", "use", "own", "Use Orbit AI assistant chat"),
    PermissionSeed("admin.user:read:all", "admin.user", "read", "all", "Inspect business user accounts and activity"),
    PermissionSeed("admin.user:manage:all", "admin.user", "manage", "all", "Approve, activate, deactivate, and reactivate business users"),
    PermissionSeed("admin.role:assign:all", "admin.role", "assign", "all", "Assign business roles and permission overrides"),
)

_EMPLOYEE_PERMISSIONS: tuple[str, ...] = (
    "kb.document:read:company",
    "email:read:own",
    "email:draft:own",
    "email:send:own",
    "task:read:own",
    "task:write:own",
    "ticket:read:own",
    "ticket:create:own",
    "access_request:create:own",
    "directory:read:company",
    "agent.chat:use:own",
)

ROLE_PERMISSION_MAP: dict[str, tuple[str, ...]] = {
    "Employee": _EMPLOYEE_PERMISSIONS,
    "Manager": (
        *_EMPLOYEE_PERMISSIONS,
        "task:read:department",
        "task:assign:department",
        "kb.document:write:department",
    ),
    "HR Admin": (
        *_EMPLOYEE_PERMISSIONS,
        "kb.document:read:hr",
        "kb.document:write:department",
        "hr.record:read:all",
    ),
    "IT Admin": (
        *_EMPLOYEE_PERMISSIONS,
        "kb.document:read:it",
        "kb.document:write:department",
        "ticket:manage:all",
        "access_request:approve:all",
    ),
    "Super Admin": (
        *_EMPLOYEE_PERMISSIONS,
        "kb.document:read:hr",
        "kb.document:read:it",
        "kb.document:write:department",
        "task:read:department",
        "task:assign:department",
        "ticket:manage:all",
        "access_request:approve:all",
        "hr.record:read:all",
        "admin.user:read:all",
        "admin.user:manage:all",
        "admin.role:assign:all",
    ),
}


def seed_baseline_data(db: Session) -> None:
    """Deterministically and idempotently seed Acme departments, roles, and baseline permissions."""
    existing_depts = {d.code: d for d in db.scalars(select(Department)).all()}
    for dept in DEPARTMENTS:
        if dept.code not in existing_depts:
            db.add(Department(code=dept.code, name=dept.name, description=dept.description))

    existing_roles = {r.name: r for r in db.scalars(select(Role)).all()}
    for role_name, description in ROLES.items():
        if role_name not in existing_roles:
            role = Role(name=role_name, description=description, is_system=True)
            db.add(role)
            existing_roles[role_name] = role

    existing_perms = {p.code: p for p in db.scalars(select(Permission)).all()}
    for perm in PERMISSIONS:
        if perm.code not in existing_perms:
            p = Permission(
                code=perm.code,
                resource=perm.resource,
                action=perm.action,
                scope=perm.scope,
                description=perm.description,
            )
            db.add(p)
            existing_perms[perm.code] = p

    db.flush()
    seed_acme_business_data(db)

    existing_mappings = {
        (rp.role_id, rp.permission_id)
        for rp in db.scalars(select(RolePermission)).all()
    }
    for role_name, perm_codes in ROLE_PERMISSION_MAP.items():
        role = existing_roles[role_name]
        for perm_code in perm_codes:
            perm = existing_perms[perm_code]
            if (role.id, perm.id) not in existing_mappings:
                db.add(RolePermission(role_id=role.id, permission_id=perm.id))
                existing_mappings.add((role.id, perm.id))

    db.flush()
    seed_acme_business_data(db)
