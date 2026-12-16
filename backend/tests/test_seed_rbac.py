from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Department, Permission, Role, RolePermission
from app.db.seed import seed_baseline_data


def test_seed_baseline_data_creates_roles_departments_and_permissions(db_session: Session) -> None:
    seed_baseline_data(db_session)

    roles = {r.name for r in db_session.scalars(select(Role)).all()}
    assert roles == {"Employee", "Manager", "HR Admin", "IT Admin", "Super Admin"}

    departments = {d.code for d in db_session.scalars(select(Department)).all()}
    assert departments == {"ENG", "HR", "FIN", "IT", "SALES", "OPS"}

    permissions_count = db_session.scalar(select(func.count()).select_from(Permission))
    assert permissions_count is not None and permissions_count >= 15

    # Super Admin must have admin.user:manage:all and admin.role:assign:all
    super_admin = db_session.scalar(select(Role).where(Role.name == "Super Admin"))
    assert super_admin is not None
    sa_perm_codes = {
        rp.permission.code
        for rp in db_session.scalars(
            select(RolePermission).where(RolePermission.role_id == super_admin.id)
        ).all()
    }
    assert {"admin.user:manage:all", "admin.role:assign:all"}.issubset(sa_perm_codes)

    # Employee must NOT have admin or HR-restricted permissions
    employee = db_session.scalar(select(Role).where(Role.name == "Employee"))
    assert employee is not None
    emp_perm_codes = {
        rp.permission.code
        for rp in db_session.scalars(
            select(RolePermission).where(RolePermission.role_id == employee.id)
        ).all()
    }
    assert "admin.user:manage:all" not in emp_perm_codes
    assert "hr.record:read:all" not in emp_perm_codes


def test_seed_baseline_data_is_idempotent(db_session: Session) -> None:
    seed_baseline_data(db_session)
    first_role_count = db_session.scalar(select(func.count()).select_from(Role))
    first_perm_count = db_session.scalar(select(func.count()).select_from(Permission))
    first_rp_count = db_session.scalar(select(func.count()).select_from(RolePermission))

    seed_baseline_data(db_session)
    assert db_session.scalar(select(func.count()).select_from(Role)) == first_role_count
    assert db_session.scalar(select(func.count()).select_from(Permission)) == first_perm_count
    assert db_session.scalar(select(func.count()).select_from(RolePermission)) == first_rp_count
