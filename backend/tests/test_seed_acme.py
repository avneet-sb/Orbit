from click.testing import CliRunner
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.cli import cli
from app.core.security import verify_password
from app.db.models import (
    AccessRequest,
    Department,
    Document,
    Email,
    EmployeeProfile,
    Project,
    Task,
    Ticket,
    User,
)
from app.db.seed import TESTER_PERSONA_PASSWORD, seed_baseline_data


def test_seed_baseline_data_creates_acme_volumes_and_personas(db_session: Session) -> None:
    seed_baseline_data(db_session)

    # 6 departments
    dept_count = db_session.scalar(select(func.count()).select_from(Department))
    assert dept_count == 6

    # 25 employees across all 6 departments
    employees = db_session.scalars(select(EmployeeProfile)).all()
    assert len(employees) == 25
    assert all(emp.is_seeded for emp in employees)
    dept_ids_with_employees = {emp.department_id for emp in employees}
    assert len(dept_ids_with_employees) == 6

    # Documented tester personas exist, are ACTIVE, have expected roles, and valid password
    expected_personas = {
        "maya.patel@acme.test": "Employee",
        "elena.rostova@acme.test": "Manager",
        "marcus.chen@acme.test": "HR Admin",
        "priya.nair@acme.test": "IT Admin",
    }
    for email, expected_role in expected_personas.items():
        user = db_session.scalar(select(User).where(User.email == email))
        assert user is not None, f"Missing persona {email}"
        assert user.status == "ACTIVE"
        assert user.is_seeded is True
        assert verify_password(TESTER_PERSONA_PASSWORD, user.password_hash)
        role_names = {ur.role.name for ur in user.user_roles}
        assert expected_role in role_names

    # 30-40 documents with mixed visibility
    documents = db_session.scalars(select(Document)).all()
    assert 30 <= len(documents) <= 40
    visibilities = {doc.visibility for doc in documents}
    assert {"COMPANY", "DEPARTMENT", "HR_RESTRICTED", "IT_RESTRICTED"}.issubset(visibilities)

    # 50-100 historical emails
    email_count = db_session.scalar(select(func.count()).select_from(Email))
    assert email_count is not None and 50 <= email_count <= 100

    # 15-20 projects and tasks
    project_count = db_session.scalar(select(func.count()).select_from(Project))
    task_count = db_session.scalar(select(func.count()).select_from(Task))
    assert project_count is not None and project_count >= 5
    assert task_count is not None and 15 <= task_count <= 20

    # 10-15 IT tickets + access requests
    ticket_count = db_session.scalar(select(func.count()).select_from(Ticket))
    access_req_count = db_session.scalar(select(func.count()).select_from(AccessRequest))
    assert ticket_count is not None and 10 <= ticket_count <= 15
    assert access_req_count is not None and access_req_count >= 5
    assert 10 <= (ticket_count + access_req_count) <= 20


def test_seed_acme_data_is_deterministic_and_idempotent(db_session: Session) -> None:
    seed_baseline_data(db_session)
    first_counts = (
        db_session.scalar(select(func.count()).select_from(EmployeeProfile)),
        db_session.scalar(select(func.count()).select_from(Document)),
        db_session.scalar(select(func.count()).select_from(Email)),
        db_session.scalar(select(func.count()).select_from(Project)),
        db_session.scalar(select(func.count()).select_from(Task)),
        db_session.scalar(select(func.count()).select_from(Ticket)),
        db_session.scalar(select(func.count()).select_from(AccessRequest)),
    )

    seed_baseline_data(db_session)
    second_counts = (
        db_session.scalar(select(func.count()).select_from(EmployeeProfile)),
        db_session.scalar(select(func.count()).select_from(Document)),
        db_session.scalar(select(func.count()).select_from(Email)),
        db_session.scalar(select(func.count()).select_from(Project)),
        db_session.scalar(select(func.count()).select_from(Task)),
        db_session.scalar(select(func.count()).select_from(Ticket)),
        db_session.scalar(select(func.count()).select_from(AccessRequest)),
    )
    assert first_counts == second_counts


def test_cli_seed_command_populates_acme_data(db_session: Session) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["seed"], obj={"db": db_session})
    assert result.exit_code == 0, result.output
    assert db_session.scalar(select(func.count()).select_from(EmployeeProfile)) == 25
