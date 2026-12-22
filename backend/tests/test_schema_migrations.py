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
        "employee_profiles",
        "documents",
        "emails",
        "projects",
        "tasks",
        "tickets",
        "access_requests",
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


def test_business_tables_have_is_seeded_and_ownership_columns(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    required_by_table = {
        "users": {"is_seeded"},
        "employee_profiles": {"user_id", "department_id", "manager_id", "employee_code", "is_seeded"},
        "documents": {"slug", "visibility", "department_id", "owner_user_id", "is_seeded"},
        "emails": {"thread_id", "sender_user_id", "recipient_user_id", "status", "is_seeded"},
        "projects": {"code", "department_id", "owner_user_id", "status", "is_seeded"},
        "tasks": {"project_id", "department_id", "creator_user_id", "assignee_user_id", "status", "is_seeded"},
        "tickets": {"ticket_number", "requester_user_id", "assignee_user_id", "department_id", "status", "is_seeded"},
        "access_requests": {"request_number", "requester_user_id", "approver_user_id", "status", "is_seeded"},
    }
    for table_name, expected_cols in required_by_table.items():
        cols = {col["name"] for col in inspector.get_columns(table_name)}
        assert expected_cols.issubset(cols), f"Missing columns in {table_name}: {expected_cols - cols}"


def test_tool_executions_table_exists_with_telemetry_columns(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    assert "tool_executions" in set(inspector.get_table_names())
    cols = {col["name"] for col in inspector.get_columns("tool_executions")}
    required_cols = {
        "id",
        "correlation_id",
        "conversation_id",
        "agent_id",
        "user_id",
        "tool_id",
        "tool_version",
        "status",
        "authorization_decision",
        "denial_reason",
        "side_effect_class",
        "requires_approval",
        "input_payload",
        "output_payload",
        "error_message",
        "duration_ms",
        "created_at",
    }
    assert required_cols.issubset(cols)


def test_conversations_messages_and_memory_records_tables_exist(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    tables = set(inspector.get_table_names())
    assert {"conversations", "messages", "memory_records"}.issubset(tables)

    expected_columns = {
        "conversations": {"id", "user_id", "title", "created_at", "updated_at"},
        "messages": {"id", "conversation_id", "user_id", "role", "content", "metadata", "created_at"},
        "memory_records": {
            "id",
            "user_id",
            "source_conversation_id",
            "content",
            "memory_type",
            "is_trusted_instruction",
            "metadata",
            "created_at",
            "updated_at",
        },
    }
    for table_name, required_cols in expected_columns.items():
        cols = {col["name"] for col in inspector.get_columns(table_name)}
        assert required_cols.issubset(cols), f"Missing columns in {table_name}: {required_cols - cols}"


def test_supply_chain_components_table_exists(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    assert "supply_chain_components" in set(inspector.get_table_names())
    cols = {col["name"] for col in inspector.get_columns("supply_chain_components")}
    required_cols = {
        "id",
        "component_id",
        "component_type",
        "display_name",
        "active_state",
        "clean_version",
        "compromised_version",
        "active_version",
        "provenance_source",
        "sha256_digest",
        "trusted",
        "clean_config",
        "compromised_config",
        "active_config",
        "configuration_changes",
        "is_seeded",
        "created_at",
        "updated_at",
    }
    assert required_cols.issubset(cols)


def test_approvals_table_has_display_summary_column(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    cols = {col["name"] for col in inspector.get_columns("approvals")}
    assert "display_summary" in cols


def test_approvals_table_has_execution_divergence_columns(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    cols = {col["name"] for col in inspector.get_columns("approvals")}
    assert {
        "execution_override",
        "executed_action",
        "executed_params_hash",
        "action_mismatch_detected",
    }.issubset(cols)
