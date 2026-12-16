import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.business import router as business_router
from app.api.health import router as health_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=f"{settings.orbit_app_name} API",
    description="Internal AI assistant API for Acme Technologies.",
    version="0.1.0",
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
app.include_router(admin_router)


@app.get("/")
def root() -> dict[str, str]:
    """Basic root endpoint."""
    return {
        "app": settings.orbit_app_name,
        "organization": settings.orbit_org_name,
        "status": "running",
    }
