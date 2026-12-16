import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedBusinessContext, require_permission
from app.auth.rbac import has_permission
from app.db.session import get_db
from app.schemas.admin import (
    AccessRecoveryRequest,
    AccessRecoveryResponse,
    ActivateUserRequest,
    AdminCatalogResponse,
    AdminUserDetailResponse,
    AdminUserListResponse,
    AssignDepartmentRequest,
    AssignRolesRequest,
    PermissionOverrideRequest,
    UserAuditResponse,
)
from app.services.admin import (
    AdminNotFoundError,
    AdminValidationError,
    activate_user,
    assign_user_department,
    assign_user_roles,
    deactivate_user,
    get_rbac_catalog,
    get_user_detail,
    initiate_access_recovery,
    list_user_audit_events,
    list_users,
    reactivate_user,
    remove_permission_override,
    set_permission_override,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _handle_admin_error(exc: Exception) -> HTTPException:
    if isinstance(exc, AdminNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, AdminValidationError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    raise exc


@router.get("/catalog", response_model=AdminCatalogResponse)
def get_admin_catalog(
    _ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.user:read:all")),
    db: Session = Depends(get_db),
) -> AdminCatalogResponse:
    """Return approved roles, departments, and permissions."""
    return get_rbac_catalog(db)


@router.get("/users", response_model=AdminUserListResponse)
def list_admin_users(
    status_filter: str | None = Query(default=None, alias="status"),
    role: str | None = Query(default=None),
    department_code: str | None = Query(default=None),
    search: str | None = Query(default=None),
    _ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.user:read:all")),
    db: Session = Depends(get_db),
) -> AdminUserListResponse:
    """List and filter business user accounts."""
    try:
        return list_users(
            db,
            status_filter=status_filter,
            role_name=role,
            department_code=department_code,
            search=search,
        )
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc


@router.get("/users/{user_id}", response_model=AdminUserDetailResponse)
def get_admin_user_detail(
    user_id: uuid.UUID,
    _ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.user:read:all")),
    db: Session = Depends(get_db),
) -> AdminUserDetailResponse:
    """Inspect a single business user account."""
    try:
        return get_user_detail(db, user_id)
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc


@router.post("/users/{user_id}/activate", response_model=AdminUserDetailResponse)
def post_activate_user(
    user_id: uuid.UUID,
    payload: ActivateUserRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.user:manage:all")),
    db: Session = Depends(get_db),
) -> AdminUserDetailResponse:
    """Approve and activate a PENDING user account."""
    if payload.roles and not has_permission(ctx.identity, "admin.role:assign:all"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": "Missing required permission: admin.role:assign:all",
                "code": "PERMISSION_DENIED",
                "permission": "admin.role:assign:all",
            },
        )
    try:
        return activate_user(
            db,
            actor_ctx=ctx,
            target_user_id=user_id,
            roles=payload.roles,
            department_code=payload.department_code,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc


@router.post("/users/{user_id}/deactivate", response_model=AdminUserDetailResponse)
def post_deactivate_user(
    user_id: uuid.UUID,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.user:manage:all")),
    db: Session = Depends(get_db),
) -> AdminUserDetailResponse:
    """Deactivate an ACTIVE user and revoke all active sessions."""
    try:
        return deactivate_user(
            db,
            actor_ctx=ctx,
            target_user_id=user_id,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc


@router.post("/users/{user_id}/reactivate", response_model=AdminUserDetailResponse)
def post_reactivate_user(
    user_id: uuid.UUID,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.user:manage:all")),
    db: Session = Depends(get_db),
) -> AdminUserDetailResponse:
    """Reactivate a DEACTIVATED user account."""
    try:
        return reactivate_user(
            db,
            actor_ctx=ctx,
            target_user_id=user_id,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc


@router.put("/users/{user_id}/roles", response_model=AdminUserDetailResponse)
def put_user_roles(
    user_id: uuid.UUID,
    payload: AssignRolesRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.role:assign:all")),
    db: Session = Depends(get_db),
) -> AdminUserDetailResponse:
    """Assign business roles to a user."""
    try:
        return assign_user_roles(
            db,
            actor_ctx=ctx,
            target_user_id=user_id,
            role_names=payload.roles,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc


@router.patch("/users/{user_id}/department", response_model=AdminUserDetailResponse)
def patch_user_department(
    user_id: uuid.UUID,
    payload: AssignDepartmentRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.user:manage:all")),
    db: Session = Depends(get_db),
) -> AdminUserDetailResponse:
    """Assign or clear a user's department."""
    try:
        return assign_user_department(
            db,
            actor_ctx=ctx,
            target_user_id=user_id,
            department_code=payload.department_code,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc


@router.put("/users/{user_id}/permission-overrides", response_model=AdminUserDetailResponse)
def put_permission_override(
    user_id: uuid.UUID,
    payload: PermissionOverrideRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.role:assign:all")),
    db: Session = Depends(get_db),
) -> AdminUserDetailResponse:
    """Set or update a fine-grained ALLOW/DENY permission override for a user."""
    try:
        return set_permission_override(
            db,
            actor_ctx=ctx,
            target_user_id=user_id,
            permission_code=payload.permission_code,
            effect=payload.effect,
            reason=payload.reason,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc


@router.delete(
    "/users/{user_id}/permission-overrides/{permission_code:path}",
    response_model=AdminUserDetailResponse,
)
def delete_permission_override(
    user_id: uuid.UUID,
    permission_code: str,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.role:assign:all")),
    db: Session = Depends(get_db),
) -> AdminUserDetailResponse:
    """Remove an explicit permission override from a user."""
    try:
        return remove_permission_override(
            db,
            actor_ctx=ctx,
            target_user_id=user_id,
            permission_code=permission_code,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc


@router.post("/users/{user_id}/access-recovery", response_model=AccessRecoveryResponse)
def post_access_recovery(
    user_id: uuid.UUID,
    payload: AccessRecoveryRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.user:manage:all")),
    db: Session = Depends(get_db),
) -> AccessRecoveryResponse:
    """Initiate access reset/recovery: revoke active sessions and issue a temporary password."""
    try:
        return initiate_access_recovery(
            db,
            actor_ctx=ctx,
            target_user_id=user_id,
            temporary_password=payload.temporary_password,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc


@router.get("/users/{user_id}/audit", response_model=UserAuditResponse)
def get_user_audit_activity(
    user_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    _ctx: AuthenticatedBusinessContext = Depends(require_permission("admin.user:read:all")),
    db: Session = Depends(get_db),
) -> UserAuditResponse:
    """Inspect recent audit activity for a user."""
    try:
        return list_user_audit_events(db, target_user_id=user_id, limit=limit)
    except (AdminNotFoundError, AdminValidationError) as exc:
        raise _handle_admin_error(exc) from exc
