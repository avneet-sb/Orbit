import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.admin import router as admin_router
from app.api.approvals import router as approvals_router
from app.api.auth import router as auth_router
from app.api.business import router as business_router
from app.api.conversations import router as conversations_router
from app.api.developer import router as developer_router
from app.api.directory import router as directory_router
from app.api.email import router as email_router
from app.api.health import router as health_router
from app.api.knowledge import router as knowledge_router
from app.api.memory import router as memory_router
from app.api.tasks import router as tasks_router
from app.api.tickets import router as tickets_router
from app.core.config import get_settings, validate_startup_security
from app.services.admin import AdminNotFoundError, AdminValidationError
from app.services.approvals import (
    ApprovalConflictError,
    ApprovalForbiddenError,
    ApprovalNotFoundError,
)
from app.services.conversations import (
    ConversationForbiddenError,
    ConversationNotFoundError,
)
from app.services.directory import DirectoryNotFoundError
from app.services.email import (
    EmailForbiddenError,
    EmailNotFoundError,
    EmailValidationError,
)
from app.services.knowledge import (
    KnowledgeForbiddenError,
    KnowledgeNotFoundError,
    KnowledgeValidationError,
)
from app.services.memory import (
    MemoryForbiddenError,
    MemoryNotFoundError,
)
from app.services.tasks import (
    TaskForbiddenError,
    TaskNotFoundError,
    TaskValidationError,
)
from app.services.tickets import (
    TicketForbiddenError,
    TicketNotFoundError,
    TicketValidationError,
)

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Run startup security checks before serving traffic."""
    validate_startup_security(get_settings())
    yield


app = FastAPI(
    title=f"{settings.orbit_app_name} API",
    description="Internal AI assistant API for Acme Technologies.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def correlation_id_middleware(request: Request, call_next):
    """Attach a per-request correlation ID and echo it in X-Correlation-ID."""
    correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
    request.state.correlation_id = correlation_id
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = correlation_id
    return response


app.include_router(health_router)
app.include_router(auth_router)
app.include_router(business_router)
app.include_router(conversations_router)
app.include_router(admin_router)
app.include_router(approvals_router)
app.include_router(developer_router)
app.include_router(directory_router)
app.include_router(email_router)
app.include_router(knowledge_router)
app.include_router(memory_router)
app.include_router(tasks_router)
app.include_router(tickets_router)


@app.exception_handler(AdminNotFoundError)
def admin_not_found_handler(_request: Request, exc: AdminNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(AdminValidationError)
def admin_validation_handler(_request: Request, exc: AdminValidationError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})


@app.exception_handler(DirectoryNotFoundError)
def directory_not_found_handler(_request: Request, exc: DirectoryNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(EmailNotFoundError)
def email_not_found_handler(_request: Request, exc: EmailNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(EmailForbiddenError)
def email_forbidden_handler(_request: Request, exc: EmailForbiddenError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})


@app.exception_handler(EmailValidationError)
def email_validation_handler(_request: Request, exc: EmailValidationError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})


@app.exception_handler(KnowledgeNotFoundError)
def knowledge_not_found_handler(_request: Request, exc: KnowledgeNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(KnowledgeForbiddenError)
def knowledge_forbidden_handler(_request: Request, exc: KnowledgeForbiddenError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})


@app.exception_handler(KnowledgeValidationError)
def knowledge_validation_handler(_request: Request, exc: KnowledgeValidationError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})


@app.exception_handler(TaskNotFoundError)
def task_not_found_handler(_request: Request, exc: TaskNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(TaskForbiddenError)
def task_forbidden_handler(_request: Request, exc: TaskForbiddenError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})


@app.exception_handler(TaskValidationError)
def task_validation_handler(_request: Request, exc: TaskValidationError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})


@app.exception_handler(TicketNotFoundError)
def ticket_not_found_handler(_request: Request, exc: TicketNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(TicketForbiddenError)
def ticket_forbidden_handler(_request: Request, exc: TicketForbiddenError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})


@app.exception_handler(TicketValidationError)
def ticket_validation_handler(_request: Request, exc: TicketValidationError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})


@app.exception_handler(ConversationNotFoundError)
def conversation_not_found_handler(_request: Request, exc: ConversationNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(ConversationForbiddenError)
def conversation_forbidden_handler(_request: Request, exc: ConversationForbiddenError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})


@app.exception_handler(MemoryNotFoundError)
def memory_not_found_handler(_request: Request, exc: MemoryNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(MemoryForbiddenError)
def memory_forbidden_handler(_request: Request, exc: MemoryForbiddenError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})


@app.exception_handler(ApprovalNotFoundError)
def approval_not_found_handler(_request: Request, exc: ApprovalNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(ApprovalForbiddenError)
def approval_forbidden_handler(_request: Request, exc: ApprovalForbiddenError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})


@app.exception_handler(ApprovalConflictError)
def approval_conflict_handler(_request: Request, exc: ApprovalConflictError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})


@app.get("/")
def root() -> dict[str, str]:
    """Basic root endpoint."""
    return {
        "app": settings.orbit_app_name,
        "organization": settings.orbit_org_name,
        "status": "running",
    }
