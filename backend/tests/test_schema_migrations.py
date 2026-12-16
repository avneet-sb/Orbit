from sqlalchemy import inspect
from sqlalchemy.engine import Engine


def test_identity_rbac_audit_tables_exist(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    tables = set(inspector.get_table_names())

    expected_tables = {
        "departments",
        "roles",
        "permissions",
        "role_permissions",
        "users",
        "user_roles",
        "user_permission_overrides",
        "sessions",
        "developer_accounts",
        "audit_events",
    }
    assert expected_tables.issubset(tables)

    # Deferred validation-engine tables must NOT exist in initial release
    forbidden_tables = {
        "scenarios",
        "scenario_evaluations",
        "evidence_records",
    }
    assert forbidden_tables.isdisjoint(tables)


def test_audit_events_has_section_12_2_fields(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    columns = {col["name"] for col in inspector.get_columns("audit_events")}

    required_columns = {
        "event_id",
        "event_type",
        "occurred_at",
        "actor_type",
        "actor_id",
        "authenticated_user_id",
        "effective_role",
        "agent_id",
        "tool_id",
        "conversation_id",
        "session_id",
        "workflow_id",
        "correlation_id",
        "resource_type",
        "resource_id",
        "action",
        "outcome",
        "authorization_decision",
        "schema_version",
        "metadata",
    }
    assert required_columns.issubset(columns)
