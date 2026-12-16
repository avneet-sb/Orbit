from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import DeveloperAccount, Role, User, UserRole
from app.db.seed import seed_baseline_data
from app.db.session import utc_now
from app.services.audit import record_audit_event


class BootstrapAlreadyExistsError(Exception):
    """Raised when a bootstrap account already exists and recovery was not requested."""


class BootstrapConflictError(Exception):
    """Raised when a bootstrap account conflicts with an existing non-bootstrap record."""


def _deny_duplicate_bootstrap(
    db: Session,
    *,
    event_type: str,
    action: str,
    resource_type: str,
    resource_id: str,
    reason: str,
    message: str,
) -> None:
    record_audit_event(
        db,
        event_type=event_type,
        actor_type="system",
        actor_id="cli:bootstrap",
        action=action,
        outcome="denied",
        authorization_decision="deny",
        resource_type=resource_type,
        resource_id=resource_id,
        metadata={"reason": reason},
    )
    db.flush()
    raise BootstrapAlreadyExistsError(message)


def bootstrap_super_admin(
    db: Session,
    *,
    email: str,
    full_name: str,
    password: str,
    recover: bool = False,
) -> User:
    """Create or explicitly recover the first local Super Admin account."""
    seed_baseline_data(db)

    super_admin_role = db.scalar(select(Role).where(Role.name == "Super Admin"))
    if super_admin_role is None:
        raise RuntimeError("Super Admin role missing after seed.")

    existing_bootstrap = db.scalar(select(User).where(User.is_bootstrap_admin.is_(True)))
    if existing_bootstrap is not None and not recover:
        _deny_duplicate_bootstrap(
            db,
            event_type="super_admin.bootstrap_denied",
            action="bootstrap_super_admin",
            resource_type="user",
            resource_id=email,
            reason="bootstrap_super_admin_already_exists",
            message="A bootstrap Super Admin already exists. Pass --recover to update credentials.",
        )

    now = utc_now()

    if existing_bootstrap is not None and recover:
        existing_bootstrap.email = email
        existing_bootstrap.full_name = full_name
        existing_bootstrap.password_hash = hash_password(password)
        existing_bootstrap.status = "ACTIVE"
        existing_bootstrap.deactivated_at = None
        if existing_bootstrap.activated_at is None:
            existing_bootstrap.activated_at = now
        user = existing_bootstrap
        has_role = db.scalar(
            select(UserRole).where(
                UserRole.user_id == user.id,
                UserRole.role_id == super_admin_role.id,
            )
        )
        if has_role is None:
            db.add(UserRole(user_id=user.id, role_id=super_admin_role.id))
        event_type = "super_admin.bootstrap_recovered"
    else:
        user = User(
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
            status="ACTIVE",
            is_bootstrap_admin=True,
            activated_at=now,
        )
        db.add(user)
        try:
            db.flush()
        except IntegrityError as exc:
            raise BootstrapConflictError(
                f"A user with email '{email}' already exists."
            ) from exc
        db.add(UserRole(user_id=user.id, role_id=super_admin_role.id))
        event_type = "super_admin.bootstrapped"

    record_audit_event(
        db,
        event_type=event_type,
        actor_type="system",
        actor_id="cli:bootstrap",
        authenticated_user_id=user.id,
        effective_role="Super Admin",
        action="bootstrap_super_admin",
        outcome="success",
        authorization_decision="allow",
        resource_type="user",
        resource_id=str(user.id),
        metadata={"email": email, "recover": recover},
    )
    db.flush()
    return user


def bootstrap_developer(
    db: Session,
    *,
    username: str,
    email: str,
    full_name: str,
    password: str,
    recover: bool = False,
) -> DeveloperAccount:
    """Create or explicitly recover the initial isolated Developer account."""
    existing_bootstrap = db.scalar(
        select(DeveloperAccount).where(DeveloperAccount.is_bootstrap.is_(True))
    )
    if existing_bootstrap is not None and not recover:
        _deny_duplicate_bootstrap(
            db,
            event_type="developer.bootstrap_denied",
            action="bootstrap_developer",
            resource_type="developer_account",
            resource_id=username,
            reason="bootstrap_developer_already_exists",
            message="A bootstrap Developer account already exists. Pass --recover to update credentials.",
        )

    if existing_bootstrap is not None and recover:
        existing_bootstrap.username = username
        existing_bootstrap.email = email
        existing_bootstrap.full_name = full_name
        existing_bootstrap.password_hash = hash_password(password)
        existing_bootstrap.is_active = True
        dev = existing_bootstrap
        event_type = "developer.bootstrap_recovered"
    else:
        dev = DeveloperAccount(
            username=username,
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
            is_active=True,
            is_bootstrap=True,
        )
        db.add(dev)
        try:
            db.flush()
        except IntegrityError as exc:
            raise BootstrapConflictError(
                f"A developer account with username '{username}' or email '{email}' already exists."
            ) from exc
        event_type = "developer.bootstrapped"

    record_audit_event(
        db,
        event_type=event_type,
        actor_type="system",
        actor_id="cli:bootstrap",
        action="bootstrap_developer",
        outcome="success",
        authorization_decision="allow",
        resource_type="developer_account",
        resource_id=str(dev.id),
        metadata={"username": username, "email": email, "recover": recover},
    )
    db.flush()
    return dev
