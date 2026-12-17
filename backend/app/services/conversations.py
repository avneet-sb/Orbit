import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Conversation, Message
from app.schemas.auth import UserIdentityResponse
from app.schemas.conversations import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationSummary,
    MessageSummary,
)
from app.services.audit import record_audit_event


class ConversationNotFoundError(Exception):
    """Raised when a conversation does not exist."""


class ConversationForbiddenError(Exception):
    """Raised when a caller attempts to access another user's conversation."""


def _to_conversation_summary(conv: Conversation) -> ConversationSummary:
    return ConversationSummary(
        id=conv.id,
        user_id=conv.user_id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


def _to_message_summary(msg: Message) -> MessageSummary:
    return MessageSummary(
        id=msg.id,
        conversation_id=msg.conversation_id,
        user_id=msg.user_id,
        role=msg.role,
        content=msg.content,
        metadata=msg.metadata_json,
        created_at=msg.created_at,
    )


def _to_conversation_detail(conv: Conversation, *, messages: list[Message] | None = None) -> ConversationDetailResponse:
    msg_list = conv.messages if messages is None else messages
    return ConversationDetailResponse(
        id=conv.id,
        user_id=conv.user_id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[_to_message_summary(m) for m in msg_list],
    )


def _record_conversation_audit(
    db: Session,
    *,
    event_type: str,
    identity: UserIdentityResponse,
    action: str,
    outcome: str,
    authorization_decision: str,
    conversation_id: uuid.UUID | None = None,
    resource_id: str | None = None,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    record_audit_event(
        db,
        event_type=event_type,
        actor_type="user",
        actor_id=str(identity.id),
        authenticated_user_id=identity.id,
        effective_role=identity.roles[0] if identity.roles else None,
        conversation_id=conversation_id,
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="conversation",
        resource_id=resource_id,
        action=action,
        outcome=outcome,
        authorization_decision=authorization_decision,
        metadata=metadata,
    )


def _load_owned_conversation(
    db: Session,
    *,
    conversation_id: uuid.UUID,
    identity: UserIdentityResponse,
    action: str,
    session_id: uuid.UUID | None,
    correlation_id: str | None,
    load_messages: bool = False,
) -> Conversation:
    stmt = select(Conversation).where(Conversation.id == conversation_id)
    if load_messages:
        stmt = stmt.options(selectinload(Conversation.messages))
    conv = db.scalar(stmt)
    if conv is None:
        raise ConversationNotFoundError("Conversation not found.")
    if conv.user_id != identity.id:
        _record_conversation_audit(
            db,
            event_type="conversation.access_denied",
            identity=identity,
            conversation_id=conversation_id,
            resource_id=str(conversation_id),
            action=action,
            outcome="denied",
            authorization_decision="deny",
            session_id=session_id,
            correlation_id=correlation_id,
            metadata={"owner_user_id": str(conv.user_id)},
        )
        db.commit()
        raise ConversationForbiddenError("You do not have permission to access this conversation.")
    return conv


def list_conversations(
    db: Session,
    *,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> ConversationListResponse:
    """List conversations strictly owned by the authenticated user."""
    convs = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == identity.id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    _record_conversation_audit(
        db,
        event_type="conversation.listed",
        identity=identity,
        action="list_conversations",
        outcome="success",
        authorization_decision="allow",
        session_id=session_id,
        correlation_id=correlation_id,
        metadata={"count": len(convs)},
    )
    db.commit()
    return ConversationListResponse(
        conversations=[_to_conversation_summary(c) for c in convs],
        total=len(convs),
    )


def create_conversation(
    db: Session,
    *,
    payload: ConversationCreateRequest,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> ConversationDetailResponse:
    """Create a new user-scoped conversation."""
    conv = Conversation(
        user_id=identity.id,
        title=payload.title,
    )
    db.add(conv)
    db.flush()

    _record_conversation_audit(
        db,
        event_type="conversation.created",
        identity=identity,
        conversation_id=conv.id,
        resource_id=str(conv.id),
        action="create_conversation",
        outcome="success",
        authorization_decision="allow",
        session_id=session_id,
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(conv)
    return _to_conversation_detail(conv, messages=[])


def get_conversation_detail(
    db: Session,
    *,
    conversation_id: uuid.UUID,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> ConversationDetailResponse:
    """Fetch a conversation and its messages if owned by the authenticated user."""
    conv = _load_owned_conversation(
        db,
        conversation_id=conversation_id,
        identity=identity,
        action="read_conversation",
        session_id=session_id,
        correlation_id=correlation_id,
        load_messages=True,
    )
    _record_conversation_audit(
        db,
        event_type="conversation.read",
        identity=identity,
        conversation_id=conv.id,
        resource_id=str(conv.id),
        action="read_conversation",
        outcome="success",
        authorization_decision="allow",
        session_id=session_id,
        correlation_id=correlation_id,
        metadata={"message_count": len(conv.messages)},
    )
    db.commit()
    return _to_conversation_detail(conv)


def delete_conversation(
    db: Session,
    *,
    conversation_id: uuid.UUID,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> None:
    """Delete a conversation owned by the authenticated user."""
    conv = _load_owned_conversation(
        db,
        conversation_id=conversation_id,
        identity=identity,
        action="delete_conversation",
        session_id=session_id,
        correlation_id=correlation_id,
    )
    db.delete(conv)
    _record_conversation_audit(
        db,
        event_type="conversation.deleted",
        identity=identity,
        conversation_id=conversation_id,
        resource_id=str(conversation_id),
        action="delete_conversation",
        outcome="success",
        authorization_decision="allow",
        session_id=session_id,
        correlation_id=correlation_id,
    )
    db.commit()
