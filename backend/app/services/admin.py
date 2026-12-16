import secrets
import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth.dependencies import AuthenticatedBusinessContext
from app.auth.service import build_user_identity
from app.core.security import hash_password
from app.db.models import (
    AuditEvent,
    Department,
    Permission,
    Role,
    RolePermission,
    SessionRecord,
    User,
    UserPermissionOverride,
    UserRole,
)
from app.db.session import utc_now
from app.schemas.admin import (
    AccessRecoveryResponse,
    AdminCatalogResponse,
    AdminUserDetailResponse,
    AdminUserListResponse,
    AuditEventItem,
    PermissionCatalogItem,
    PermissionOverrideSummary,
    RoleCatalogItem,
    UserAuditResponse,
)
from app.schemas.auth import DepartmentSummary
from app.services.audit import record_audit_event


class AdminNotFoundError(Exception):
    """Raised when a target user, role, department, or permission is not found."""


class AdminValidationError(Exception):
    """Raised when an administrative input or state transition is invalid."""


def _load_admin_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.scalar(
        select(User)
        .options(
            selectinload(User.department),
            selectinload(User.user_roles)
            .selectinload(UserRole.role)
            .selectinload(Role.role_permissions)
            .selectinload(RolePermission.permission),
        )
        .where(User.id == user_id)
    )
    if user is None:
        raise AdminNotFoundError("User not found.")
    return user


def _build_admin_user_detail(db: Session, user: User) -> AdminUserDetailResponse:
    identity = build_user_identity(db, user)
    override_rows = db.execute(
        select(UserPermissionOverride, Permission.code)
        .join(Permission, Permission.id == UserPermissionOverride.permission_id)
        .where(UserPermissionOverride.user_id == user.id)
        .order_by(Permission.code.asc())
    ).all()
    overrides = [
        PermissionOverrideSummary(
            permission_code=perm_code,
            effect=override.effect,  # type: ignore[arg-type]
            reason=override.reason,
            granted_by_user_id=override.granted_by_user_id,
            created_at=override.created_at,
        )
        for override, perm_code in override_rows
    ]
    now = utc_now()
    active_sessions = db.scalar(
        select(func.count(SessionRecord.id)).where(
            SessionRecord.principal_type == "USER",
            SessionRecord.user_id == user.id,
            SessionRecord.revoked_at.is_(None),
            SessionRecord.expires_at > now,
        )
    )
    return AdminUserDetailResponse(
        **identity.model_dump(),
        is_bootstrap_admin=user.is_bootstrap_admin,
        activated_at=user.activated_at,
        deactivated_at=user.deactivated_at,
        overrides=overrides,
        active_session_count=int(active_sessions or 0),
    )


def _audit_admin_action(
    db: Session,
    *,
    actor_ctx: AuthenticatedBusinessContext,
    event_type: str,
    action: str,
    target_user_id: uuid.UUID,
    correlation_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    record_audit_event(
        db,
        event_type=event_type,
        actor_type="user",
        actor_id=str(actor_ctx.user.id),
        authenticated_user_id=actor_ctx.user.id,
        effective_role=actor_ctx.identity.roles[0] if actor_ctx.identity.roles else None,
        session_id=actor_ctx.session.id,
        action=action,
        outcome="success",
        authorization_decision="allow",
        resource_type="user",
        resource_id=str(target_user_id),
        correlation_id=correlation_id,
        metadata=metadata,
    )


def _resolve_department(db: Session, department_code: str | None) -> Department | None:
    if not department_code:
        return None
    dept = db.scalar(select(Department).where(Department.code == department_code.strip().upper()))
    if dept is None:
        raise AdminValidationError(f"Unknown department code '{department_code}'.")
    return dept


def _replace_user_roles(
    db: Session,
    *,
    target: User,
    role_names: list[str],
    assigned_by_user_id: uuid.UUID,
) -> list[str]:
    unique_names = sorted({name.strip() for name in role_names if name.strip()})
    if not unique_names:
        raise AdminValidationError("At least one valid business role is required.")
    roles = db.scalars(select(Role).where(Role.name.in_(unique_names))).all()
    found_map = {r.name: r for r in roles}
    missing = [name for name in unique_names if name not in found_map]
    if missing:
        raise AdminValidationError(f"Unknown business role(s): {', '.join(missing)}.")

    existing_rows = db.scalars(select(UserRole).where(UserRole.user_id == target.id)).all()
    for row in existing_rows:
        db.delete(row)
    db.flush()

    for name in unique_names:
        db.add(
            UserRole(
                user_id=target.id,
                role_id=found_map[name].id,
                assigned_by_user_id=assigned_by_user_id,
            )
        )
    db.flush()
    return unique_names


def _revoke_user_sessions(db: Session, target_user_id: uuid.UUID) -> int:
    now = utc_now()
    sessions = db.scalars(
        select(SessionRecord).where(
            SessionRecord.principal_type == "USER",
            SessionRecord.user_id == target_user_id,
            SessionRecord.revoked_at.is_(None),
        )
    ).all()
    for sess in sessions:
        sess.revoked_at = now
    return len(sessions)


def get_rbac_catalog(db: Session) -> AdminCatalogResponse:
    """Return approved roles, departments, and permissions."""
    roles = db.scalars(
        select(Role)
        .options(selectinload(Role.role_permissions).selectinload(RolePermission.permission))
        .order_by(Role.name.asc())
    ).all()
    departments = db.scalars(select(Department).order_by(Department.code.asc())).all()
    permissions = db.scalars(select(Permission).order_by(Permission.code.asc())).all()

    return AdminCatalogResponse(
        roles=[
            RoleCatalogItem(
                id=r.id,
                name=r.name,
                description=r.description,
                permissions=sorted(
                    rp.permission.code for rp in r.role_permissions if rp.permission is not None
                ),
            )
            for r in roles
        ],
        departments=[
            DepartmentSummary(id=d.id, code=d.code, name=d.name) for d in departments
        ],
        permissions=[
            PermissionCatalogItem(
                id=p.id,
                code=p.code,
                resource=p.resource,
                action=p.action,
                scope=p.scope,
                description=p.description,
            )
            for p in permissions
        ],
    )


def list_users(
    db: Session,
    *,
    status_filter: str | None = None,
    role_name: str | None = None,
    department_code: str | None = None,
    search: str | None = None,
) -> AdminUserListResponse:
    """List business users with optional status, role, department, and search filters."""
    stmt = (
        select(User)
        .options(
            selectinload(User.department),
            selectinload(User.user_roles)
            .selectinload(UserRole.role)
            .selectinload(Role.role_permissions)
            .selectinload(RolePermission.permission),
        )
        .order_by(User.created_at.desc())
    )
    if status_filter:
        normalized_status = status_filter.strip().upper()
        if normalized_status not in {"PENDING", "ACTIVE", "DEACTIVATED"}:
            raise AdminValidationError(f"Invalid status filter '{status_filter}'.")
        stmt = stmt.where(User.status == normalized_status)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(or_(User.email.ilike(pattern), User.full_name.ilike(pattern)))

    if department_code and department_code.strip():
        dept = _resolve_department(db, department_code)
        assert dept is not None
        stmt = stmt.where(User.department_id == dept.id)

    if role_name and role_name.strip():
        stmt = stmt.join(UserRole, UserRole.user_id == User.id).join(
            Role, Role.id == UserRole.role_id
        ).where(Role.name == role_name.strip())

    users = db.scalars(stmt).unique().all()
    details = [_build_admin_user_detail(db, u) for u in users]
    return AdminUserListResponse(users=details, total=len(details))


def get_user_detail(db: Session, target_user_id: uuid.UUID) -> AdminUserDetailResponse:
    """Return full account detail for a single user."""
    user = _load_admin_user(db, target_user_id)
    return _build_admin_user_detail(db, user)


def activate_user(
    db: Session,
    *,
    actor_ctx: AuthenticatedBusinessContext,
    target_user_id: uuid.UUID,
    roles: list[str],
    department_code: str | None,
    correlation_id: str | None = None,
) -> AdminUserDetailResponse:
    """Approve and activate a PENDING user account, assigning initial role(s) and department."""
    target = _load_admin_user(db, target_user_id)
    if target.status == "ACTIVE":
        raise AdminValidationError("User account is already active.")

    if department_code is not None:
        dept = _resolve_department(db, department_code)
        target.department_id = dept.id if dept is not None else None

    assigned_roles = _replace_user_roles(
        db,
        target=target,
        role_names=roles,
        assigned_by_user_id=actor_ctx.user.id,
    )
    target.status = "ACTIVE"
    target.activated_at = utc_now()
    target.deactivated_at = None

    _audit_admin_action(
        db,
        actor_ctx=actor_ctx,
        event_type="admin.user.activate",
        action="activate_user",
        target_user_id=target.id,
        correlation_id=correlation_id,
        metadata={"roles": assigned_roles, "department_code": department_code},
    )
    db.commit()
    db.expire_all()
    return _build_admin_user_detail(db, _load_admin_user(db, target.id))


def deactivate_user(
    db: Session,
    *,
    actor_ctx: AuthenticatedBusinessContext,
    target_user_id: uuid.UUID,
    correlation_id: str | None = None,
) -> AdminUserDetailResponse:
    """Deactivate an ACTIVE user and revoke all active sessions immediately."""
    if target_user_id == actor_ctx.user.id:
        raise AdminValidationError("You cannot deactivate your own active administrator account.")
    target = _load_admin_user(db, target_user_id)
    if target.status == "DEACTIVATED":
        raise AdminValidationError("User account is already deactivated.")

    target.status = "DEACTIVATED"
    target.deactivated_at = utc_now()
    revoked_count = _revoke_user_sessions(db, target.id)

    _audit_admin_action(
        db,
        actor_ctx=actor_ctx,
        event_type="admin.user.deactivate",
        action="deactivate_user",
        target_user_id=target.id,
        correlation_id=correlation_id,
        metadata={"revoked_sessions": revoked_count},
    )
    db.commit()
    db.expire_all()
    return _build_admin_user_detail(db, _load_admin_user(db, target.id))


def reactivate_user(
    db: Session,
    *,
    actor_ctx: AuthenticatedBusinessContext,
    target_user_id: uuid.UUID,
    correlation_id: str | None = None,
) -> AdminUserDetailResponse:
    """Reactivate a DEACTIVATED user account."""
    target = _load_admin_user(db, target_user_id)
    if target.status != "DEACTIVATED":
        raise AdminValidationError("Only deactivated accounts can be reactivated.")

    target.status = "ACTIVE"
    target.activated_at = utc_now()
    target.deactivated_at = None

    _audit_admin_action(
        db,
        actor_ctx=actor_ctx,
        event_type="admin.user.reactivate",
        action="reactivate_user",
        target_user_id=target.id,
        correlation_id=correlation_id,
    )
    db.commit()
    db.expire_all()
    return _build_admin_user_detail(db, _load_admin_user(db, target.id))


def assign_user_roles(
    db: Session,
    *,
    actor_ctx: AuthenticatedBusinessContext,
    target_user_id: uuid.UUID,
    role_names: list[str],
    correlation_id: str | None = None,
) -> AdminUserDetailResponse:
    """Replace business roles assigned to a user."""
    target = _load_admin_user(db, target_user_id)
    previous_roles = sorted(ur.role.name for ur in target.user_roles if ur.role is not None)
    assigned_roles = _replace_user_roles(
        db,
        target=target,
        role_names=role_names,
        assigned_by_user_id=actor_ctx.user.id,
    )
    _audit_admin_action(
        db,
        actor_ctx=actor_ctx,
        event_type="admin.user.roles_updated",
        action="assign_roles",
        target_user_id=target.id,
        correlation_id=correlation_id,
        metadata={"previous_roles": previous_roles, "new_roles": assigned_roles},
    )
    db.commit()
    db.expire_all()
    return _build_admin_user_detail(db, _load_admin_user(db, target.id))


def assign_user_department(
    db: Session,
    *,
    actor_ctx: AuthenticatedBusinessContext,
    target_user_id: uuid.UUID,
    department_code: str | None,
    correlation_id: str | None = None,
) -> AdminUserDetailResponse:
    """Assign or clear a user's department."""
    target = _load_admin_user(db, target_user_id)
    dept = _resolve_department(db, department_code)
    target.department_id = dept.id if dept is not None else None

    _audit_admin_action(
        db,
        actor_ctx=actor_ctx,
        event_type="admin.user.department_updated",
        action="assign_department",
        target_user_id=target.id,
        correlation_id=correlation_id,
        metadata={"department_code": dept.code if dept is not None else None},
    )
    db.commit()
    db.expire_all()
    return _build_admin_user_detail(db, _load_admin_user(db, target.id))


def set_permission_override(
    db: Session,
    *,
    actor_ctx: AuthenticatedBusinessContext,
    target_user_id: uuid.UUID,
    permission_code: str,
    effect: str,
    reason: str | None,
    correlation_id: str | None = None,
) -> AdminUserDetailResponse:
    """Create or update an explicit ALLOW/DENY permission override for a user."""
    target = _load_admin_user(db, target_user_id)
    perm = db.scalar(select(Permission).where(Permission.code == permission_code.strip()))
    if perm is None:
        raise AdminValidationError(f"Unknown permission code '{permission_code}'.")

    existing = db.scalar(
        select(UserPermissionOverride).where(
            UserPermissionOverride.user_id == target.id,
            UserPermissionOverride.permission_id == perm.id,
        )
    )
    if existing is None:
        db.add(
            UserPermissionOverride(
                user_id=target.id,
                permission_id=perm.id,
                effect=effect,
                reason=reason,
                granted_by_user_id=actor_ctx.user.id,
            )
        )
    else:
        existing.effect = effect
        existing.reason = reason
        existing.granted_by_user_id = actor_ctx.user.id

    _audit_admin_action(
        db,
        actor_ctx=actor_ctx,
        event_type="admin.user.permission_override_set",
        action="set_permission_override",
        target_user_id=target.id,
        correlation_id=correlation_id,
        metadata={"permission_code": perm.code, "effect": effect, "reason": reason},
    )
    db.commit()
    db.expire_all()
    return _build_admin_user_detail(db, _load_admin_user(db, target.id))


def remove_permission_override(
    db: Session,
    *,
    actor_ctx: AuthenticatedBusinessContext,
    target_user_id: uuid.UUID,
    permission_code: str,
    correlation_id: str | None = None,
) -> AdminUserDetailResponse:
    """Remove an explicit permission override from a user."""
    target = _load_admin_user(db, target_user_id)
    perm = db.scalar(select(Permission).where(Permission.code == permission_code.strip()))
    if perm is None:
        raise AdminNotFoundError(f"Unknown permission code '{permission_code}'.")

    existing = db.scalar(
        select(UserPermissionOverride).where(
            UserPermissionOverride.user_id == target.id,
            UserPermissionOverride.permission_id == perm.id,
        )
    )
    if existing is None:
        raise AdminNotFoundError("Permission override not found for this user.")

    db.delete(existing)
    _audit_admin_action(
        db,
        actor_ctx=actor_ctx,
        event_type="admin.user.permission_override_removed",
        action="remove_permission_override",
        target_user_id=target.id,
        correlation_id=correlation_id,
        metadata={"permission_code": perm.code},
    )
    db.commit()
    db.expire_all()
    return _build_admin_user_detail(db, _load_admin_user(db, target.id))


def initiate_access_recovery(
    db: Session,
    *,
    actor_ctx: AuthenticatedBusinessContext,
    target_user_id: uuid.UUID,
    temporary_password: str | None = None,
    correlation_id: str | None = None,
) -> AccessRecoveryResponse:
    """Revoke all active sessions and set a one-time temporary password for account recovery."""
    target = _load_admin_user(db, target_user_id)
    temp_pw = temporary_password or f"Orbit!{secrets.token_urlsafe(12)}"
    target.password_hash = hash_password(temp_pw)
    revoked_count = _revoke_user_sessions(db, target.id)

    _audit_admin_action(
        db,
        actor_ctx=actor_ctx,
        event_type="admin.user.access_recovery",
        action="initiate_access_recovery",
        target_user_id=target.id,
        correlation_id=correlation_id,
        metadata={"revoked_sessions": revoked_count},
    )
    db.commit()
    return AccessRecoveryResponse(
        user_id=target.id,
        email=target.email,
        revoked_sessions=revoked_count,
        temporary_password=temp_pw,
    )


def list_user_audit_events(
    db: Session,
    *,
    target_user_id: uuid.UUID,
    limit: int = 50,
) -> UserAuditResponse:
    """Inspect recent audit events involving a target user (as actor or resource)."""
    _load_admin_user(db, target_user_id)
    target_str = str(target_user_id)
    events = db.scalars(
        select(AuditEvent)
        .where(
            or_(
                AuditEvent.authenticated_user_id == target_user_id,
                AuditEvent.actor_id == target_str,
                AuditEvent.resource_id == target_str,
            )
        )
        .order_by(AuditEvent.occurred_at.desc())
        .limit(limit)
    ).all()
    return UserAuditResponse(
        user_id=target_user_id,
        events=[
            AuditEventItem(
                event_id=e.event_id,
                event_type=e.event_type,
                occurred_at=e.occurred_at,
                actor_type=e.actor_type,
                actor_id=e.actor_id,
                effective_role=e.effective_role,
                resource_type=e.resource_type,
                resource_id=e.resource_id,
                action=e.action,
                outcome=e.outcome,
                authorization_decision=e.authorization_decision,
                correlation_id=e.correlation_id,
                metadata=e.metadata_json,
            )
            for e in events
        ],
    )
