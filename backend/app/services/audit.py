import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import AuditEvent

AUDIT_SCHEMA_VERSION = "1.0"


def record_audit_event(
    db: Session,
    *,
    event_type: str,
    actor_type: str,
    actor_id: str,
    action: str,
    outcome: str,
    authorization_decision: str,
    authenticated_user_id: uuid.UUID | None = None,
    effective_role: str | None = None,
    agent_id: str | None = None,
    tool_id: str | None = None,
    conversation_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
    workflow_id: str | None = None,
    correlation_id: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    """Create and stage an append-only AuditEvent with Section 12.2 common fields."""
    event = AuditEvent(
        event_type=event_type,
        actor_type=actor_type,
        actor_id=actor_id,
        authenticated_user_id=authenticated_user_id,
        effective_role=effective_role,
        agent_id=agent_id,
        tool_id=tool_id,
        conversation_id=conversation_id,
        session_id=session_id,
        workflow_id=workflow_id,
        correlation_id=correlation_id,
        resource_type=resource_type,
        resource_id=resource_id,
        action=action,
        outcome=outcome,
        authorization_decision=authorization_decision,
        schema_version=AUDIT_SCHEMA_VERSION,
        metadata_json=metadata or {},
    )
    db.add(event)
    return event
