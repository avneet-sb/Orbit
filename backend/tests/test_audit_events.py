import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.services.audit import record_audit_event


def test_record_audit_event_persists_section_12_2_fields(db_session: Session) -> None:
    event = record_audit_event(
        db_session,
        event_type="auth.bootstrap",
        actor_type="system",
        actor_id="cli:bootstrap",
        action="bootstrap_super_admin",
        outcome="success",
        authorization_decision="allow",
        resource_type="user",
        resource_id="admin@acme.test",
        metadata={"source": "cli"},
    )
    db_session.flush()

    assert event.event_id is not None
    assert event.schema_version == "1.0"
    assert event.actor_type == "system"
    assert event.outcome == "success"
    assert event.authorization_decision == "allow"
    assert event.metadata_json == {"source": "cli"}


def test_audit_events_are_append_only_at_database_level(db_session: Session) -> None:
    event = record_audit_event(
        db_session,
        event_type="auth.bootstrap",
        actor_type="system",
        actor_id="cli:bootstrap",
        action="test_immutability",
        outcome="success",
        authorization_decision="allow",
    )
    db_session.flush()

    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(
            text("UPDATE audit_events SET outcome = 'tampered' WHERE event_id = :eid"),
            {"eid": event.event_id},
        )
    db_session.rollback()

    # Re-insert in fresh savepoint and verify DELETE is also blocked
    event2 = record_audit_event(
        db_session,
        event_type="auth.bootstrap",
        actor_type="system",
        actor_id="cli:bootstrap",
        action="test_immutability_delete",
        outcome="success",
        authorization_decision="allow",
    )
    db_session.flush()

    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(
            text("DELETE FROM audit_events WHERE event_id = :eid"),
            {"eid": event2.event_id},
        )
