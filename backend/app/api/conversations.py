import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedBusinessContext, get_current_active_user
from app.db.session import get_db
from app.schemas.conversations import (
    ChatMessageCreateRequest,
    ChatMessageResponse,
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
from app.services.ollama import OllamaProvider, get_ollama_provider
from app.services.orchestrator import OrbitOrchestrator
from app.services.tool_registry import ToolRegistry, get_tool_registry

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


@router.post("/{conversation_id}/messages", response_model=ChatMessageResponse)
def post_conversation_message(
    conversation_id: uuid.UUID,
    payload: ChatMessageCreateRequest,
    request: Request,
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    ollama: OllamaProvider = Depends(get_ollama_provider),
    tool_registry: ToolRegistry = Depends(get_tool_registry),
) -> ChatMessageResponse:
    """Send a user message to Orbit Orchestrator and persist the synchronous turn."""
    orchestrator = OrbitOrchestrator()
    response = orchestrator.handle_user_message(
        db,
        conversation_id=conversation_id,
        identity=ctx.identity,
        content=payload.content,
        ollama=ollama,
        tool_registry=tool_registry,
        session_id=ctx.session.id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    db.commit()
    return response
