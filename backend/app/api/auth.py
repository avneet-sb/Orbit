from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    AuthenticatedBusinessContext,
    get_current_active_user,
    resolve_business_session,
)
from app.auth.service import (
    AccountStatusBlockedError,
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidDepartmentError,
    login_business_user,
    logout_business_session,
    register_business_user,
)
from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.auth import (
    AuthSessionResponse,
    LoginRequest,
    LogoutResponse,
    RegisterRequest,
    UserIdentityResponse,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _get_correlation_id(request: Request) -> str | None:
    return getattr(request.state, "correlation_id", None)


@router.post("/register", response_model=UserIdentityResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> UserIdentityResponse:
    """Register a new Acme Technologies user in PENDING status."""
    try:
        return register_business_user(
            db,
            email=payload.email,
            full_name=payload.full_name,
            password=payload.password,
            department_code=payload.department_code,
            correlation_id=_get_correlation_id(request),
        )
    except InvalidDepartmentError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except EmailAlreadyRegisteredError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/login", response_model=AuthSessionResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Authenticate an ACTIVE user and issue a sessions-backed HttpOnly JWT cookie."""
    try:
        result = login_business_user(
            db,
            email=payload.email,
            password=payload.password,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            correlation_id=_get_correlation_id(request),
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except AccountStatusBlockedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": exc.detail,
                "code": exc.code,
                "status": exc.status,
            },
        ) from exc

    settings = get_settings()
    response.set_cookie(
        key=settings.jwt_cookie_name,
        value=result.token,
        httponly=True,
        samesite="lax",
        secure=settings.jwt_cookie_secure,
        path="/",
        max_age=settings.jwt_access_token_expire_minutes * 60,
    )
    return AuthSessionResponse(user=result.identity, session_id=result.session.id)


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke the active server-side session and clear the session cookie."""
    ctx = resolve_business_session(request, db)
    if ctx is not None:
        effective_role = ctx.identity.roles[0] if ctx.identity.roles else None
        logout_business_session(
            db,
            session=ctx.session,
            user=ctx.user,
            effective_role=effective_role,
            correlation_id=_get_correlation_id(request),
        )

    settings = get_settings()
    response.delete_cookie(key=settings.jwt_cookie_name, path="/")
    return LogoutResponse()


@router.get("/me", response_model=UserIdentityResponse)
def me(
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
) -> UserIdentityResponse:
    """Return the authenticated active user's identity, status, and RBAC context."""
    return ctx.identity
