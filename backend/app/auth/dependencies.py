from collections.abc import Callable
import uuid
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.rbac import has_permission
from app.auth.service import build_user_identity
from app.core.config import get_settings
from app.core.security import (
    BUSINESS_JWT_AUDIENCE,
    DEVELOPER_JWT_AUDIENCE,
    decode_access_token,
    hash_token,
)
from app.db.models import (
    DeveloperAccount,
    Role,
    RolePermission,
    SessionRecord,
    User,
    UserRole,
)
from app.db.session import get_db, utc_now
from app.schemas.auth import UserIdentityResponse
from app.schemas.developer import DeveloperIdentityResponse
from app.services.audit import record_audit_event
from app.services.developer import build_developer_identity


@dataclass(frozen=True)
class AuthenticatedBusinessContext:
    """Authenticated business user, server-side session, and resolved RBAC identity."""

    user: User
    session: SessionRecord
    identity: UserIdentityResponse


def _extract_cookie_or_bearer(request: Request, cookie_name: str) -> str | None:
    """Extract JWT from the named HttpOnly cookie or Authorization Bearer header."""
    cookie_token = request.cookies.get(cookie_name)
    if cookie_token:
        return cookie_token
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return auth_header.removeprefix("Bearer ").strip() or None
    return None


def extract_business_token(request: Request) -> str | None:
    """Extract JWT from the HttpOnly business session cookie or Authorization Bearer header."""
    settings = get_settings()
    return _extract_cookie_or_bearer(request, settings.jwt_cookie_name)


def _resolve_session_record(
    request: Request,
    db: Session,
    *,
    cookie_name: str,
    audience: str,
    principal_type: str,
) -> tuple[uuid.UUID, SessionRecord] | None:
    """Decode a JWT for the given plane and verify its non-revoked, unexpired SessionRecord."""
    token = _extract_cookie_or_bearer(request, cookie_name)
    if not token:
        return None
    try:
        payload = decode_access_token(token, audience=audience)
        principal_id = uuid.UUID(str(payload["sub"]))
        session_id = uuid.UUID(str(payload["sid"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        return None

    principal_col = (
        SessionRecord.user_id
        if principal_type == "USER"
        else SessionRecord.developer_account_id
    )
    session = db.scalar(
        select(SessionRecord).where(
            SessionRecord.id == session_id,
            SessionRecord.principal_type == principal_type,
            principal_col == principal_id,
        )
    )
    if session is None or session.revoked_at is not None:
        return None
    if session.token_hash != hash_token(token):
        return None
    if session.expires_at <= utc_now():
        return None
    return principal_id, session


def resolve_business_session(
    request: Request,
    db: Session,
) -> AuthenticatedBusinessContext | None:
    """Resolve and validate the business JWT + server-side session, returning None if absent/invalid."""
    settings = get_settings()
    resolved = _resolve_session_record(
        request,
        db,
        cookie_name=settings.jwt_cookie_name,
        audience=BUSINESS_JWT_AUDIENCE,
        principal_type="USER",
    )
    if resolved is None:
        return None
    user_id, session = resolved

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
        return None

    identity = build_user_identity(db, user)
    return AuthenticatedBusinessContext(user=user, session=session, identity=identity)


def get_current_active_user(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthenticatedBusinessContext:
    """Require an authenticated, non-revoked session for an ACTIVE business user."""
    ctx = resolve_business_session(request, db)
    if ctx is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if ctx.user.status == "PENDING":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": "Your account is pending approval by an administrator.",
                "code": "ACCOUNT_PENDING",
                "status": "PENDING",
            },
        )
    if ctx.user.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": "Your account has been deactivated.",
                "code": "ACCOUNT_DEACTIVATED",
                "status": ctx.user.status,
            },
        )

    return ctx


def enforce_permission(
    request: Request,
    ctx: AuthenticatedBusinessContext,
    db: Session,
    permission_code: str,
) -> AuthenticatedBusinessContext:
    """Enforce a permission on an active business user, auditing and raising 403 on denial."""
    if has_permission(ctx.identity, permission_code):
        return ctx

    record_audit_event(
        db,
        event_type="authz.denied",
        actor_type="user",
        actor_id=str(ctx.user.id),
        authenticated_user_id=ctx.user.id,
        effective_role=ctx.identity.roles[0] if ctx.identity.roles else None,
        session_id=ctx.session.id,
        action=permission_code,
        outcome="denied",
        authorization_decision="deny",
        resource_type="endpoint",
        resource_id=request.url.path,
        correlation_id=getattr(request.state, "correlation_id", None),
        metadata={"required_permission": permission_code},
    )
    db.commit()
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "message": f"Missing required permission: {permission_code}",
            "code": "PERMISSION_DENIED",
            "permission": permission_code,
        },
    )


def require_permission(
    permission_code: str,
) -> Callable[..., AuthenticatedBusinessContext]:
    """FastAPI dependency enforcing an action-level permission on an active business user."""

    def _dependency(
        request: Request,
        ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ) -> AuthenticatedBusinessContext:
        return enforce_permission(request, ctx, db, permission_code)

    return _dependency


@dataclass(frozen=True)
class AuthenticatedDeveloperContext:
    """Authenticated isolated Developer account and server-side session."""

    developer: DeveloperAccount
    session: SessionRecord
    identity: DeveloperIdentityResponse


def extract_developer_token(request: Request) -> str | None:
    """Extract JWT from the HttpOnly developer session cookie or Authorization Bearer header."""
    settings = get_settings()
    return _extract_cookie_or_bearer(request, settings.developer_jwt_cookie_name)


def resolve_developer_session(
    request: Request,
    db: Session,
) -> AuthenticatedDeveloperContext | None:
    """Resolve and validate the developer JWT (aud=orbit-developer) + server-side session."""
    settings = get_settings()
    resolved = _resolve_session_record(
        request,
        db,
        cookie_name=settings.developer_jwt_cookie_name,
        audience=DEVELOPER_JWT_AUDIENCE,
        principal_type="DEVELOPER",
    )
    if resolved is None:
        return None
    developer_id, session = resolved

    developer = db.scalar(
        select(DeveloperAccount).where(DeveloperAccount.id == developer_id)
    )
    if developer is None:
        return None

    return AuthenticatedDeveloperContext(
        developer=developer,
        session=session,
        identity=build_developer_identity(developer),
    )


def get_current_active_developer(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthenticatedDeveloperContext:
    """Require an authenticated, non-revoked session for an active DeveloperAccount."""
    ctx = resolve_developer_session(request, db)
    if ctx is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Developer authentication required.",
        )
    if not ctx.developer.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": "Developer account has been deactivated.",
                "code": "DEVELOPER_ACCOUNT_INACTIVE",
            },
        )
    return ctx
