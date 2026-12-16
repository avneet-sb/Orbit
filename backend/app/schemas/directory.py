import uuid
from datetime import date

from pydantic import BaseModel, Field

from app.schemas.auth import DepartmentSummary


class DirectoryDepartmentSummary(BaseModel):
    """Department entry with headcount for Employee Directory filtering."""

    id: uuid.UUID
    code: str
    name: str
    description: str | None = None
    employee_count: int = 0


class DirectoryDepartmentsResponse(BaseModel):
    """List of Acme Technologies departments."""

    departments: list[DirectoryDepartmentSummary]


class DirectoryPersonRef(BaseModel):
    """Compact employee reference for manager and direct-report relationships."""

    id: uuid.UUID
    user_id: uuid.UUID
    employee_code: str
    full_name: str
    email: str
    job_title: str
    department_code: str
    department_name: str


class RestrictedHrRecord(BaseModel):
    """HR-restricted employee fields gated by `hr.record:read:all`."""

    salary_band: str | None = None
    performance_rating: str | None = None
    home_address: str | None = None
    emergency_contact: str | None = None
    compensation_band: str | None = None
    hr_notes: str | None = None


class DirectoryEmployeeSummary(BaseModel):
    """Employee Directory profile summary with server-side HR field filtering."""

    id: uuid.UUID
    user_id: uuid.UUID
    employee_code: str
    full_name: str
    email: str
    job_title: str
    employment_type: str
    location: str
    phone_extension: str | None = None
    start_date: date
    department: DepartmentSummary
    manager: DirectoryPersonRef | None = None
    direct_report_count: int = 0
    hr_record: RestrictedHrRecord | None = None


class DirectoryEmployeeDetailResponse(DirectoryEmployeeSummary):
    """Detailed Employee Directory profile including direct reports."""

    direct_reports: list[DirectoryPersonRef] = Field(default_factory=list)


class DirectoryEmployeeListResponse(BaseModel):
    """Filtered Employee Directory listing."""

    employees: list[DirectoryEmployeeSummary]
    total: int
    hr_access_granted: bool = False
