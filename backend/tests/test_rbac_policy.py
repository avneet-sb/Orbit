import uuid
from datetime import datetime, timezone

from app.auth.rbac import check_resource_access, has_permission
from app.schemas.auth import DepartmentSummary, UserIdentityResponse


def _make_identity(
    *,
    status: str = "ACTIVE",
    permissions: list[str] | None = None,
    department_code: str | None = "ENG",
    department_id: uuid.UUID | None = None,
) -> UserIdentityResponse:
    dept = (
        DepartmentSummary(
            id=department_id or uuid.uuid4(),
            code=department_code,
            name="Engineering",
        )
        if department_code is not None
        else None
    )
    return UserIdentityResponse(
        id=uuid.uuid4(),
        email="tester@acme.test",
        full_name="Test User",
        status=status,
        department=dept,
        roles=["Employee"],
        permissions=permissions if permissions is not None else [],
        created_at=datetime.now(timezone.utc),
    )


def test_denies_by_default_when_permission_missing_or_inactive() -> None:
    inactive = _make_identity(status="PENDING", permissions=["task:read:own"])
    assert has_permission(inactive, "task:read:own") is False
    decision = check_resource_access(
        inactive,
        permission="task:read:own",
        resource_owner_id=inactive.id,
    )
    assert decision.allowed is False
    assert decision.reason == "account_not_active"

    active_without_perm = _make_identity(status="ACTIVE", permissions=[])
    assert has_permission(active_without_perm, "admin.user:read:all") is False
    decision_missing = check_resource_access(
        active_without_perm,
        permission="admin.user:read:all",
    )
    assert decision_missing.allowed is False
    assert decision_missing.reason == "missing_permission"


def test_enforces_own_and_department_scopes() -> None:
    dept_id = uuid.uuid4()
    other_dept_id = uuid.uuid4()
    identity = _make_identity(
        permissions=["task:read:own", "task:read:department"],
        department_code="ENG",
        department_id=dept_id,
    )

    own_allow = check_resource_access(
        identity,
        permission="task:read:own",
        resource_owner_id=identity.id,
    )
    assert own_allow.allowed is True

    own_deny = check_resource_access(
        identity,
        permission="task:read:own",
        resource_owner_id=uuid.uuid4(),
    )
    assert own_deny.allowed is False
    assert own_deny.reason == "ownership_scope_mismatch"

    dept_allow = check_resource_access(
        identity,
        permission="task:read:department",
        resource_department_id=dept_id,
    )
    assert dept_allow.allowed is True

    dept_deny = check_resource_access(
        identity,
        permission="task:read:department",
        resource_department_id=other_dept_id,
    )
    assert dept_deny.allowed is False
    assert dept_deny.reason == "department_scope_mismatch"
