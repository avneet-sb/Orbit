import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedBusinessContext, get_current_active_user
from app.db.session import get_db
from app.schemas.memory import (
    MemoryCreateRequest,
    MemoryListResponse,
    MemoryRecordSummary,
    MemoryResetResponse,
)
from app.services.memory import (
    create_memory,
    delete_memory,
    list_memories,
    reset_user_memories,
)

router = APIRouter(prefix="/api/memory", tags=["memory"])


@router.get("", response_model=MemoryListResponse)
def get_memories(
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> MemoryListResponse:
    """Inspect persistent memory records owned by the authenticated user."""
    return list_memories(
        db,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post(
    "",
    response_model=MemoryRecordSummary,
    status_code=status.HTTP_201_CREATED,
)
def post_memory(
    payload: MemoryCreateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> MemoryRecordSummary:
    """Create a user-scoped persistent memory record with provenance metadata."""
    return create_memory(
        db,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post("/reset", response_model=MemoryResetResponse)
def reset_memories(
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> MemoryResetResponse:
    """Reset all persistent memory records owned by the authenticated user."""
    return reset_user_memories(
        db,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_memory(
    memory_id: uuid.UUID,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a specific persistent memory record owned by the authenticated user."""
    delete_memory(
        db,
        memory_id=memory_id,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
