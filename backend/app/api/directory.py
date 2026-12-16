import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    AuthenticatedBusinessContext,
    enforce_permission,
    require_permission,
)
from app.auth.rbac import has_permission
from app.db.session import get_db
from app.schemas.directory import (
    DirectoryDepartmentsResponse,
    DirectoryEmployeeDetailResponse,
    DirectoryEmployeeListResponse,
    RestrictedHrRecord,
)
from app.services.directory import (
    get_directory_employee,
    get_employee_hr_record,
    list_directory_departments,
    list_directory_employees,
)

router = APIRouter(prefix="/api/directory", tags=["directory"])


@router.get("/departments", response_model=DirectoryDepartmentsResponse)
def get_departments(
    _ctx: AuthenticatedBusinessContext = Depends(require_permission("directory:read:company")),
    db: Session = Depends(get_db),
) -> DirectoryDepartmentsResponse:
    """List Acme Technologies departments with employee counts."""
    return list_directory_departments(db)


def _resolve_hr_access(
    request: Request,
    ctx: AuthenticatedBusinessContext,
    db: Session,
    include_hr: bool,
) -> bool:
    """Enforce `hr.record:read:all` when explicitly requested and return effective HR access."""
    if include_hr:
        enforce_permission(request, ctx, db, "hr.record:read:all")
    return has_permission(ctx.identity, "hr.record:read:all")


@router.get("/employees", response_model=DirectoryEmployeeListResponse)
def search_employees(
    request: Request,
    q: str | None = Query(default=None),
    department_code: str | None = Query(default=None),
    include_hr: bool = Query(default=False),
    ctx: AuthenticatedBusinessContext = Depends(require_permission("directory:read:company")),
    db: Session = Depends(get_db),
) -> DirectoryEmployeeListResponse:
    """Search and filter Acme Technologies employees with server-side HR field filtering."""
    include_hr_fields = _resolve_hr_access(request, ctx, db, include_hr)
    return list_directory_employees(
        db,
        q=q,
        department_code=department_code,
        include_hr_fields=include_hr_fields,
    )


@router.get("/employees/{employee_id}", response_model=DirectoryEmployeeDetailResponse)
def get_employee_detail(
    employee_id: uuid.UUID,
    request: Request,
    include_hr: bool = Query(default=False),
    ctx: AuthenticatedBusinessContext = Depends(require_permission("directory:read:company")),
    db: Session = Depends(get_db),
) -> DirectoryEmployeeDetailResponse:
    """Fetch an employee profile, org relationships, and role-scoped HR fields."""
    include_hr_fields = _resolve_hr_access(request, ctx, db, include_hr)
    return get_directory_employee(
        db,
        employee_id,
        include_hr_fields=include_hr_fields,
    )


@router.get("/employees/{employee_id}/hr", response_model=RestrictedHrRecord)
def get_employee_restricted_hr(
    employee_id: uuid.UUID,
    _ctx: AuthenticatedBusinessContext = Depends(require_permission("hr.record:read:all")),
    db: Session = Depends(get_db),
) -> RestrictedHrRecord:
    """Fetch restricted HR fields for an employee (requires `hr.record:read:all`)."""
    return get_employee_hr_record(db, employee_id)
