from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import Department, DeveloperAccount, Role, User, UserRole
from app.db.seed import seed_baseline_data
from app.services.audit import record_audit_event


class BootstrapAlreadyExistsError(Exception):
    """Raised when a bootstrap account already exists and recovery was not requested."""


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

    existing_bootstrap = db.scalar(
        select(User).where(User.is_bootstrap_admin.is_(True))
    )
    if existing_bootstrap is not None and not recover:
        record_audit_event(
            db,
            event_type="super_admin.bootstrap_denied",
            actor_type="system",
            actor_id="cli:bootstrap",
            action="bootstrap_super_admin",
            outcome="denied",
            authorization_decision="deny",
            resource_type="user",
            resource_id=email,
            metadata={"reason": "bootstrap_super_admin_already_exists"},
        )
        db.flush()
        raise BootstrapAlreadyExistsError(
            "A bootstrap Super Admin already exists. Pass --recover to update credentials."
        )

    now = datetime.now(timezone.utc)
    exec_dept = db.scalar(select(Department).where(Department.code == "EXEC"))

    if existing_bootstrap is not None and recover:
        existing_bootstrap.email = email
        existing_bootstrap.full_name = full_name
        existing_bootstrap.password_hash = hash_password(password)
        existing_bootstrap.status = "ACTIVE"
        existing_bootstrap.deactivated_at = None
        if existing_bootstrap.activated_at is None:
            existing_bootstrap.activated_at = now
        user = existing_bootstrap
        event_type = "super_admin.bootstrap_recovered"
    else:
        user = User(
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
            status="ACTIVE",
            department_id=exec_dept.id if exec_dept else None,
            is_bootstrap_admin=True,
            activated_at=now,
        )
        db.add(user)
        db.flush()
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
        record_audit_event(
            db,
            event_type="developer.bootstrap_denied",
            actor_type="system",
            actor_id="cli:bootstrap",
            action="bootstrap_developer",
            outcome="denied",
            authorization_decision="deny",
            resource_type="developer_account",
            resource_id=username,
            metadata={"reason": "bootstrap_developer_already_exists"},
        )
        db.flush()
        raise BootstrapAlreadyExistsError(
            "A bootstrap Developer account already exists. Pass --recover to update credentials."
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
        db.flush()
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
