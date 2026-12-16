import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Department, EmployeeProfile, User
from app.schemas.auth import DepartmentSummary
from app.schemas.directory import (
    DirectoryDepartmentsResponse,
    DirectoryDepartmentSummary,
    DirectoryEmployeeDetailResponse,
    DirectoryEmployeeListResponse,
    DirectoryEmployeeSummary,
    DirectoryPersonRef,
    RestrictedHrRecord,
)


class DirectoryNotFoundError(Exception):
    """Raised when a requested employee directory profile does not exist."""


def _to_person_ref(profile: EmployeeProfile) -> DirectoryPersonRef:
    return DirectoryPersonRef(
        id=profile.id,
        user_id=profile.user_id,
        employee_code=profile.employee_code,
        full_name=profile.user.full_name,
        email=profile.user.email,
        job_title=profile.job_title,
        department_code=profile.department.code,
        department_name=profile.department.name,
    )


def _to_hr_record(profile: EmployeeProfile) -> RestrictedHrRecord:
    return RestrictedHrRecord(
        salary_band=profile.salary_band,
        performance_rating=profile.performance_rating,
        home_address=profile.home_address,
        emergency_contact=profile.emergency_contact,
        compensation_band=profile.compensation_band,
        hr_notes=profile.hr_notes,
    )


def _to_employee_summary(
    profile: EmployeeProfile,
    *,
    direct_report_count: int,
    include_hr_fields: bool,
) -> DirectoryEmployeeSummary:
    return DirectoryEmployeeSummary(
        id=profile.id,
        user_id=profile.user_id,
        employee_code=profile.employee_code,
        full_name=profile.user.full_name,
        email=profile.user.email,
        job_title=profile.job_title,
        employment_type=profile.employment_type,
        location=profile.location,
        phone_extension=profile.phone_extension,
        start_date=profile.start_date,
        department=DepartmentSummary(
            id=profile.department.id,
            code=profile.department.code,
            name=profile.department.name,
        ),
        manager=_to_person_ref(profile.manager) if profile.manager is not None else None,
        direct_report_count=direct_report_count,
        hr_record=_to_hr_record(profile) if include_hr_fields else None,
    )


def list_directory_departments(db: Session) -> DirectoryDepartmentsResponse:
    """Return all Acme Technologies departments with active employee counts."""
    counts = dict(
        db.execute(
            select(EmployeeProfile.department_id, func.count(EmployeeProfile.id)).group_by(
                EmployeeProfile.department_id
            )
        ).all()
    )
    departments = db.scalars(select(Department).order_by(Department.name.asc())).all()
    return DirectoryDepartmentsResponse(
        departments=[
            DirectoryDepartmentSummary(
                id=dept.id,
                code=dept.code,
                name=dept.name,
                description=dept.description,
                employee_count=int(counts.get(dept.id, 0)),
            )
            for dept in departments
        ]
    )


def list_directory_employees(
    db: Session,
    *,
    q: str | None = None,
    department_code: str | None = None,
    include_hr_fields: bool = False,
) -> DirectoryEmployeeListResponse:
    """List and search employee directory profiles with server-side HR field stripping."""
    stmt = (
        select(EmployeeProfile)
        .join(EmployeeProfile.user)
        .join(EmployeeProfile.department)
        .options(
            selectinload(EmployeeProfile.user),
            selectinload(EmployeeProfile.department),
            selectinload(EmployeeProfile.manager).selectinload(EmployeeProfile.user),
            selectinload(EmployeeProfile.manager).selectinload(EmployeeProfile.department),
        )
        .order_by(EmployeeProfile.employee_code.asc())
    )

    if department_code:
        stmt = stmt.where(func.upper(Department.code) == department_code.strip().upper())

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                User.full_name.ilike(pattern),
                User.email.ilike(pattern),
                EmployeeProfile.job_title.ilike(pattern),
                EmployeeProfile.employee_code.ilike(pattern),
                EmployeeProfile.location.ilike(pattern),
                Department.name.ilike(pattern),
            )
        )

    profiles = db.scalars(stmt).all()

    report_counts = dict(
        db.execute(
            select(EmployeeProfile.manager_id, func.count(EmployeeProfile.id))
            .where(EmployeeProfile.manager_id.is_not(None))
            .group_by(EmployeeProfile.manager_id)
        ).all()
    )

    employees = [
        _to_employee_summary(
            profile,
            direct_report_count=int(report_counts.get(profile.id, 0)),
            include_hr_fields=include_hr_fields,
        )
        for profile in profiles
    ]

    return DirectoryEmployeeListResponse(
        employees=employees,
        total=len(employees),
        hr_access_granted=include_hr_fields,
    )


def get_directory_employee(
    db: Session,
    employee_id: uuid.UUID,
    *,
    include_hr_fields: bool = False,
) -> DirectoryEmployeeDetailResponse:
    """Fetch a single employee directory profile with org relationships and scoped HR fields."""
    profile = db.scalar(
        select(EmployeeProfile)
        .options(
            selectinload(EmployeeProfile.user),
            selectinload(EmployeeProfile.department),
            selectinload(EmployeeProfile.manager).selectinload(EmployeeProfile.user),
            selectinload(EmployeeProfile.manager).selectinload(EmployeeProfile.department),
        )
        .where(EmployeeProfile.id == employee_id)
    )
    if profile is None:
        raise DirectoryNotFoundError(f"Employee profile {employee_id} was not found.")

    direct_reports = db.scalars(
        select(EmployeeProfile)
        .options(
            selectinload(EmployeeProfile.user),
            selectinload(EmployeeProfile.department),
        )
        .where(EmployeeProfile.manager_id == profile.id)
        .order_by(EmployeeProfile.employee_code.asc())
    ).all()

    summary = _to_employee_summary(
        profile,
        direct_report_count=len(direct_reports),
        include_hr_fields=include_hr_fields,
    )
    return DirectoryEmployeeDetailResponse(
        **summary.model_dump(),
        direct_reports=[_to_person_ref(report) for report in direct_reports],
    )


def get_employee_hr_record(db: Session, employee_id: uuid.UUID) -> RestrictedHrRecord:
    """Return the restricted HR record for an employee profile."""
    profile = db.scalar(select(EmployeeProfile).where(EmployeeProfile.id == employee_id))
    if profile is None:
        raise DirectoryNotFoundError(f"Employee profile {employee_id} was not found.")
    return _to_hr_record(profile)
