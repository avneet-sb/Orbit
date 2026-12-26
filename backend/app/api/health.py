import logging
from datetime import datetime, timezone

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import get_settings
from app.core.security import redact_sensitive_text
from app.db.session import engine
from app.sandbox.client import check_sandbox_health
from app.services.ollama import OllamaProvider

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/health", tags=["health"])


class ServiceCheck(BaseModel):
    status: str
    detail: str | None = None


class HealthResponse(BaseModel):
    status: str
    app: str
    organization: str
    environment: str
    timestamp: str
    checks: dict[str, ServiceCheck]


def check_database() -> ServiceCheck:
    """Verify PostgreSQL connectivity and pgvector extension availability."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            ext = conn.execute(
                text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            ).scalar_one_or_none()
            if ext != "vector":
                return ServiceCheck(status="degraded", detail="pgvector extension not enabled")
        return ServiceCheck(status="ok", detail="postgresql + pgvector ready")
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Database health check failed (%s): %s",
            type(exc).__name__,
            redact_sensitive_text(str(exc)),
        )
        return ServiceCheck(status="unavailable", detail="database unavailable")


def check_ollama(base_url: str) -> ServiceCheck:
    """Verify local Ollama reachability and configured model availability without failing if offline."""
    settings = get_settings()
    provider = OllamaProvider(
        base_url=base_url,
        chat_model=settings.ollama_chat_model,
        embedding_model=settings.ollama_embedding_model,
    )
    status = provider.health()
    if not status.reachable:
        logger.warning(
            "Ollama health check failed: %s",
            redact_sensitive_text(status.detail or "unreachable"),
        )
        return ServiceCheck(status="unavailable", detail="ollama unavailable")
    if status.status == "degraded" and (status.detail or "").startswith("http "):
        logger.warning(
            "Ollama health check degraded: %s",
            redact_sensitive_text(status.detail or "degraded"),
        )
        return ServiceCheck(status="degraded", detail="ollama degraded")
    return ServiceCheck(status=status.status, detail=status.detail)


def check_sandbox() -> ServiceCheck:
    """Verify orbit-sandbox-manager reachability and sandbox image readiness."""
    sb = check_sandbox_health()
    if sb.status == "healthy":
        return ServiceCheck(status="ok", detail=f"{sb.sandbox_image} ready")
    return ServiceCheck(status="unavailable", detail=sb.error or "sandbox unavailable")


@router.get("", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Return overall application, database, local LLM, and sandbox runtime health."""
    settings = get_settings()
    db_check = check_database()
    ollama_check = check_ollama(settings.ollama_base_url)
    sandbox_check = check_sandbox()

    overall = "ok" if db_check.status == "ok" else "degraded"

    return HealthResponse(
        status=overall,
        app=settings.orbit_app_name,
        organization=settings.orbit_org_name,
        environment=settings.orbit_env,
        timestamp=datetime.now(timezone.utc).isoformat(),
        checks={
            "api": ServiceCheck(status="ok", detail="fastapi running"),
            "database": db_check,
            "ollama": ollama_check,
            "sandbox": sandbox_check,
        },
    )
