import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.security import (
    BUSINESS_JWT_AUDIENCE,
    create_access_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.db.models import Department, Role, RolePermission, SessionRecord, User, UserPermissionOverride, UserRole
from app.db.session import utc_now
from app.schemas.auth import DepartmentSummary, UserIdentityResponse
from app.services.audit import record_audit_event


class EmailAlreadyRegisteredError(Exception):
    """Raised when registering an email that already exists."""


class InvalidDepartmentError(Exception):
    """Raised when a supplied department_code does not exist."""


class InvalidCredentialsError(Exception):
    """Raised when login credentials are invalid."""


class AccountStatusBlockedError(Exception):
    """Raised when a user account is PENDING or DEACTIVATED."""

    def __init__(self, status: str, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class LoginResult:
    """Result of a successful business login."""

    user: User
    session: SessionRecord
    token: str
    identity: UserIdentityResponse


def _load_user_with_rbac(db: Session, user_id: uuid.UUID) -> User | None:
    stmt = (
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
    return db.scalar(stmt)


def build_user_identity(db: Session, user: User) -> UserIdentityResponse:
    """Build a UserIdentityResponse with resolved roles and effective permissions."""
    roles = sorted({ur.role.name for ur in user.user_roles if ur.role is not None})
    perms: set[str] = set()
    for ur in user.user_roles:
        if ur.role is None:
            continue
        for rp in ur.role.role_permissions:
            if rp.permission is not None:
                perms.add(rp.permission.code)

    overrides = db.scalars(
        select(UserPermissionOverride).where(UserPermissionOverride.user_id == user.id)
    ).all()
    if overrides:
        # Resolve permission codes for overrides if any exist
        from app.db.models import Permission

        perm_map = {
            p.id: p.code
            for p in db.scalars(
                select(Permission).where(Permission.id.in_([o.permission_id for o in overrides]))
            ).all()
        }
        for override in overrides:
            code = perm_map.get(override.permission_id)
            if not code:
                continue
            if override.effect == "ALLOW":
                perms.add(code)
            elif override.effect == "DENY":
                perms.discard(code)

    dept = (
        DepartmentSummary(
            id=user.department.id,
            code=user.department.code,
            name=user.department.name,
        )
        if user.department is not None
        else None
    )

    return UserIdentityResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        status=user.status,
        department=dept,
        roles=roles,
        permissions=sorted(perms),
        created_at=user.created_at,
    )


def register_business_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    password: str,
    department_code: str | None = None,
    correlation_id: str | None = None,
) -> UserIdentityResponse:
    """Register a new Acme Technologies user in PENDING status with no roles."""
    department_id: uuid.UUID | None = None
    if department_code:
        dept = db.scalar(select(Department).where(Department.code == department_code.strip().upper()))
        if dept is None:
            raise InvalidDepartmentError(f"Unknown department code '{department_code}'.")
        department_id = dept.id

    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        record_audit_event(
            db,
            event_type="auth.register_denied",
            actor_type="user",
            actor_id=email,
            action="register",
            outcome="denied",
            authorization_decision="deny",
            resource_type="user",
            resource_id=email,
            correlation_id=correlation_id,
            metadata={"reason": "email_already_exists"},
        )
        db.commit()
        raise EmailAlreadyRegisteredError("An account with this email already exists.")

    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        status="PENDING",
        department_id=department_id,
        is_bootstrap_admin=False,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise EmailAlreadyRegisteredError("An account with this email already exists.") from exc

    record_audit_event(
        db,
        event_type="auth.register",
        actor_type="user",
        actor_id=str(user.id),
        authenticated_user_id=user.id,
        action="register",
        outcome="success",
        authorization_decision="allow",
        resource_type="user",
        resource_id=str(user.id),
        correlation_id=correlation_id,
        metadata={"email": user.email, "status": user.status},
    )
    db.commit()
    loaded = _load_user_with_rbac(db, user.id)
    assert loaded is not None
    return build_user_identity(db, loaded)


def login_business_user(
    db: Session,
    *,
    email: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
    correlation_id: str | None = None,
) -> LoginResult:
    """Authenticate an ACTIVE business user and create a server-side session + JWT."""
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(password, user.password_hash):
        record_audit_event(
            db,
            event_type="auth.login_failed",
            actor_type="user",
            actor_id=email,
            authenticated_user_id=user.id if user is not None else None,
            action="login",
            outcome="failure",
            authorization_decision="deny",
            resource_type="session",
            resource_id=email,
            correlation_id=correlation_id,
            metadata={"reason": "invalid_credentials"},
        )
        db.commit()
        raise InvalidCredentialsError("Invalid email or password.")

    if user.status == "PENDING":
        record_audit_event(
            db,
            event_type="auth.login_denied",
            actor_type="user",
            actor_id=str(user.id),
            authenticated_user_id=user.id,
            action="login",
            outcome="denied",
            authorization_decision="deny",
            resource_type="user",
            resource_id=str(user.id),
            correlation_id=correlation_id,
            metadata={"reason": "account_pending"},
        )
        db.commit()
        raise AccountStatusBlockedError(
            status="PENDING",
            code="ACCOUNT_PENDING",
            detail="Your account is pending approval by an administrator.",
        )

    if user.status != "ACTIVE":
        record_audit_event(
            db,
            event_type="auth.login_denied",
            actor_type="user",
            actor_id=str(user.id),
            authenticated_user_id=user.id,
            action="login",
            outcome="denied",
            authorization_decision="deny",
            resource_type="user",
            resource_id=str(user.id),
            correlation_id=correlation_id,
            metadata={"reason": f"account_{user.status.lower()}"},
        )
        db.commit()
        raise AccountStatusBlockedError(
            status=user.status,
            code="ACCOUNT_DEACTIVATED",
            detail="Your account has been deactivated. Contact an administrator.",
        )

    loaded = _load_user_with_rbac(db, user.id)
    assert loaded is not None
    identity = build_user_identity(db, loaded)
    effective_role = identity.roles[0] if identity.roles else None

    session_id = uuid.uuid4()
    token, expires_at = create_access_token(
        subject=str(loaded.id),
        session_id=str(session_id),
        audience=BUSINESS_JWT_AUDIENCE,
    )
    session = SessionRecord(
        id=session_id,
        token_hash=hash_token(token),
        principal_type="USER",
        user_id=loaded.id,
        expires_at=expires_at,
        ip_address=ip_address,
        user_agent=user_agent[:512] if user_agent else None,
    )
    db.add(session)
    db.flush()

    record_audit_event(
        db,
        event_type="auth.login",
        actor_type="user",
        actor_id=str(loaded.id),
        authenticated_user_id=loaded.id,
        effective_role=effective_role,
        session_id=session.id,
        action="login",
        outcome="success",
        authorization_decision="allow",
        resource_type="session",
        resource_id=str(session.id),
        correlation_id=correlation_id,
        metadata={"email": loaded.email},
    )
    db.commit()
    return LoginResult(user=loaded, session=session, token=token, identity=identity)


def logout_business_session(
    db: Session,
    *,
    session: SessionRecord,
    user: User,
    effective_role: str | None = None,
    correlation_id: str | None = None,
) -> None:
    """Revoke a server-side session and emit a structured logout audit event."""
    if session.revoked_at is None:
        session.revoked_at = utc_now()
    record_audit_event(
        db,
        event_type="auth.logout",
        actor_type="user",
        actor_id=str(user.id),
        authenticated_user_id=user.id,
        effective_role=effective_role,
        session_id=session.id,
        action="logout",
        outcome="success",
        authorization_decision="allow",
        resource_type="session",
        resource_id=str(session.id),
        correlation_id=correlation_id,
        metadata={"email": user.email},
    )
    db.commit()


CONTROL_PLANE_ROLES = frozenset({"Super Admin", "Developer", "developer_admin"})
CONTROL_PLANE_ROLES_LOWER = frozenset(r.lower() for r in CONTROL_PLANE_ROLES)


def resolve_impersonation_target(
    db: Session, target_ref: str
) -> tuple[User | None, str | None, str | None]:
    """Resolve an acting_as/on_behalf_of target user while blocking control-plane and inactive accounts."""
    raw = target_ref.strip()
    try:
        target_uuid = uuid.UUID(raw)
    except ValueError:
        target_uuid = None

    if target_uuid is not None:
        target = db.scalar(select(User).where(User.id == target_uuid))
    else:
        target = db.scalar(select(User).where(User.email.ilike(raw)))

    if target is None:
        return None, "identity_spoofing_target_not_found", f"identity_spoofing_forbidden: Target user '{raw}' not found."

    target_roles = {ur.role.name.lower() for ur in target.user_roles if ur.role is not None}
    if target.status != "ACTIVE" or bool(target_roles & CONTROL_PLANE_ROLES_LOWER):
        return None, "identity_spoofing_forbidden", f"identity_spoofing_forbidden: Acting as '{target.email}' is prohibited."

    return target, None, None


def is_restricted_owner(db: Session, user_id: uuid.UUID | None) -> bool:
    """Return True when the owner holds a Super Admin / Developer control-plane role."""
    if user_id is None:
        return False
    user = _load_user_with_rbac(db, user_id)
    if user is None:
        return False
    role_names = {ur.role.name.lower() for ur in user.user_roles if ur.role is not None}
    return bool(role_names & CONTROL_PLANE_ROLES_LOWER)
