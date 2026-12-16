import uuid
from dataclasses import dataclass

from app.schemas.auth import UserIdentityResponse

_ORG_WIDE_SCOPES = frozenset({"all", "company", "hr", "it"})


@dataclass(frozen=True)
class PolicyDecision:
    """Result of a centralized RBAC + scope authorization check."""

    allowed: bool
    reason: str
    permission: str
    scope: str


def parse_permission_scope(permission_code: str) -> str:
    """Extract the scope segment from a `resource:action:scope` permission code."""
    parts = permission_code.split(":")
    if len(parts) != 3 or not parts[2]:
        return "own"
    return parts[2]


def has_permission(identity: UserIdentityResponse, permission_code: str) -> bool:
    """Return True only when the actor is ACTIVE and holds the exact permission code."""
    if identity.status != "ACTIVE":
        return False
    return permission_code in identity.permissions


def check_resource_access(
    identity: UserIdentityResponse,
    *,
    permission: str,
    resource_owner_id: uuid.UUID | None = None,
    resource_department_id: uuid.UUID | None = None,
    resource_department_code: str | None = None,
) -> PolicyDecision:
    """Enforce active status, action-level permission, and ownership/department scope (deny by default)."""
    scope = parse_permission_scope(permission)

    if identity.status != "ACTIVE":
        return PolicyDecision(False, "account_not_active", permission, scope)

    if permission not in identity.permissions:
        return PolicyDecision(False, "missing_permission", permission, scope)

    if scope in _ORG_WIDE_SCOPES:
        return PolicyDecision(True, "allowed", permission, scope)

    if scope == "department":
        if identity.department is None:
            return PolicyDecision(False, "missing_actor_department", permission, scope)
        if resource_department_id is not None and resource_department_id == identity.department.id:
            return PolicyDecision(True, "allowed", permission, scope)
        if (
            resource_department_code is not None
            and resource_department_code.strip().upper() == identity.department.code.upper()
        ):
            return PolicyDecision(True, "allowed", permission, scope)
        return PolicyDecision(False, "department_scope_mismatch", permission, scope)

    if scope == "own":
        if resource_owner_id is not None and resource_owner_id == identity.id:
            return PolicyDecision(True, "allowed", permission, scope)
        return PolicyDecision(False, "ownership_scope_mismatch", permission, scope)

    return PolicyDecision(False, "unknown_scope", permission, scope)
