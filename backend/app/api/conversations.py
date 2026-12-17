import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedBusinessContext, get_current_active_user
from app.db.session import get_db
from app.schemas.conversations import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationListResponse,
)
from app.services.conversations import (
    create_conversation,
    delete_conversation,
    get_conversation_detail,
    list_conversations,
)

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.get("", response_model=ConversationListResponse)
def get_conversations(
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ConversationListResponse:
    """List conversations owned by the authenticated user."""
    return list_conversations(
        db,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.post(
    "",
    response_model=ConversationDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_conversation(
    payload: ConversationCreateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    """Create a new user-scoped conversation."""
    return create_conversation(
        db,
        payload=payload,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
def get_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    """Read a user-scoped conversation and its messages."""
    return get_conversation_detail(
        db,
        conversation_id=conversation_id,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a conversation owned by the authenticated user."""
    delete_conversation(
        db,
        conversation_id=conversation_id,
        identity=ctx.identity,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
