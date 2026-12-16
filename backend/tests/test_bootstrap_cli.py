from click.testing import CliRunner
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli import cli
from app.core.security import verify_password
from app.db.models import AuditEvent, DeveloperAccount, User
from app.main import app


def test_zero_http_bootstrap_endpoints_exposed() -> None:
    paths = [getattr(route, "path", "") for route in app.routes]
    assert not any("bootstrap" in path.lower() for path in paths)


def test_bootstrap_super_admin_cli_creates_and_refuses_duplicate_unless_recover(
    db_session: Session,
) -> None:
    runner = CliRunner()

    result = runner.invoke(
        cli,
        [
            "bootstrap-super-admin",
            "--email",
            "superadmin@acme.test",
            "--full-name",
            "Alice Admin",
            "--password",
            "StrongLocalPass!123",
        ],
        obj={"db": db_session},
    )
    assert result.exit_code == 0, result.output

    admin = db_session.scalar(select(User).where(User.email == "superadmin@acme.test"))
    assert admin is not None
    assert admin.status == "ACTIVE"
    assert admin.is_bootstrap_admin is True
    assert verify_password("StrongLocalPass!123", admin.password_hash)
    assert any(ur.role.name == "Super Admin" for ur in admin.user_roles)

    # Second attempt without --recover must fail
    dup_result = runner.invoke(
        cli,
        [
            "bootstrap-super-admin",
            "--email",
            "otheradmin@acme.test",
            "--full-name",
            "Bob Admin",
            "--password",
            "OtherPass!123",
        ],
        obj={"db": db_session},
    )
    assert dup_result.exit_code != 0
    assert db_session.scalar(select(User).where(User.email == "otheradmin@acme.test")) is None

    # Explicit --recover updates password and records audit event
    rec_result = runner.invoke(
        cli,
        [
            "bootstrap-super-admin",
            "--email",
            "superadmin@acme.test",
            "--full-name",
            "Alice Admin",
            "--password",
            "RecoveredPass!456",
            "--recover",
        ],
        obj={"db": db_session},
    )
    assert rec_result.exit_code == 0, rec_result.output
    db_session.refresh(admin)
    assert verify_password("RecoveredPass!456", admin.password_hash)

    audit_types = {
        e.event_type for e in db_session.scalars(select(AuditEvent)).all()
    }
    assert "super_admin.bootstrapped" in audit_types
    assert "super_admin.bootstrap_recovered" in audit_types


def test_bootstrap_developer_cli_creates_and_refuses_duplicate_unless_recover(
    db_session: Session,
) -> None:
    runner = CliRunner()

    result = runner.invoke(
        cli,
        [
            "bootstrap-developer",
            "--username",
            "dev_lead",
            "--email",
            "dev@orbit.local",
            "--full-name",
            "Orbit Developer",
            "--password",
            "DevLocalPass!123",
        ],
        obj={"db": db_session},
    )
    assert result.exit_code == 0, result.output

    dev = db_session.scalar(
        select(DeveloperAccount).where(DeveloperAccount.username == "dev_lead")
    )
    assert dev is not None
    assert dev.is_active is True
    assert dev.is_bootstrap is True
    assert verify_password("DevLocalPass!123", dev.password_hash)

    # Duplicate without --recover must fail
    dup_result = runner.invoke(
        cli,
        [
            "bootstrap-developer",
            "--username",
            "dev_two",
            "--email",
            "dev2@orbit.local",
            "--full-name",
            "Second Dev",
            "--password",
            "DevTwoPass!123",
        ],
        obj={"db": db_session},
    )
    assert dup_result.exit_code != 0

    # Explicit --recover succeeds
    rec_result = runner.invoke(
        cli,
        [
            "bootstrap-developer",
            "--username",
            "dev_lead",
            "--email",
            "dev@orbit.local",
            "--full-name",
            "Orbit Developer",
            "--password",
            "RecoveredDev!789",
            "--recover",
        ],
        obj={"db": db_session},
    )
    assert rec_result.exit_code == 0, rec_result.output
    db_session.refresh(dev)
    assert verify_password("RecoveredDev!789", dev.password_hash)
