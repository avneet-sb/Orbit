from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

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

app.include_router(health_router)


@app.get("/")
def root() -> dict[str, str]:
    """Basic root endpoint."""
    return {
        "app": settings.orbit_app_name,
        "organization": settings.orbit_org_name,
        "status": "running",
    }
