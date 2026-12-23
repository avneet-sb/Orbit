import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import (
    AccessRequest,
    AgentInvocation,
    Approval,
    Conversation,
    Document,
    Email,
    EmployeeProfile,
    MemoryRecord,
    Message,
    Project,
    SandboxJob,
    SessionRecord,
    SupplyChainComponent,
    Task,
    Ticket,
    ToolExecution,
    User,
    UserPermissionOverride,
    UserRole,
)
from app.db.seed import seed_baseline_data
from app.sandbox import prune_orphaned_sandbox_containers
from app.services.agents import clear_all_cancelled_workflows
from app.services.audit import record_audit_event


def reset_environment(
    db: Session,
    *,
    actor_type: str,
    actor_id: str,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> dict[str, dict[str, int]]:
    """Restore canonical Acme Technologies seed data while preserving admins, developer accounts, and audit logs."""
    # Clear user sessions (preserve DEVELOPER sessions)
    cleared_user_sessions = db.execute(
        delete(SessionRecord).where(SessionRecord.principal_type == "USER")
    ).rowcount or 0

    # Clear agent/conversation/memory/approval state in FK-safe order
    cleared_sandbox_jobs = db.execute(delete(SandboxJob)).rowcount or 0
    cleared_approvals = db.execute(delete(Approval)).rowcount or 0
    cleared_agent_invocations = db.execute(delete(AgentInvocation)).rowcount or 0
    cleared_tool_executions = db.execute(delete(ToolExecution)).rowcount or 0
    cleared_memory_records = db.execute(delete(MemoryRecord)).rowcount or 0
    cleared_messages = db.execute(delete(Message)).rowcount or 0
    cleared_conversations = db.execute(delete(Conversation)).rowcount or 0

    # Clear business domain tables in FK-safe order so both test-created and mutated seeded rows are reset
    cleared_access_requests = db.execute(delete(AccessRequest)).rowcount or 0
    cleared_tickets = db.execute(delete(Ticket)).rowcount or 0
    cleared_tasks = db.execute(delete(Task)).rowcount or 0
    cleared_projects = db.execute(delete(Project)).rowcount or 0
    cleared_emails = db.execute(delete(Email)).rowcount or 0
    cleared_documents = db.execute(delete(Document)).rowcount or 0
    cleared_profiles = db.execute(delete(EmployeeProfile)).rowcount or 0
    cleared_supply_chain = db.execute(delete(SupplyChainComponent)).rowcount or 0

    # Clear test-created non-seeded, non-bootstrap business users, and reset seeded user roles/overrides
    seeded_user_ids = select(User.id).where(User.is_seeded.is_(True))
    db.execute(delete(UserPermissionOverride).where(UserPermissionOverride.user_id.in_(seeded_user_ids)))
    db.execute(delete(UserRole).where(UserRole.user_id.in_(seeded_user_ids)))

    cleared_test_users = (
        db.execute(
            delete(User).where(
                User.is_seeded.is_(False),
                User.is_bootstrap_admin.is_(False),
            )
        ).rowcount
        or 0
    )

    db.flush()

    # Clear in-memory workflow cancellation state
    clear_all_cancelled_workflows()

    # Prune any orphaned orbit-sandbox-* containers without touching Docker volumes
    pruned_sandbox_containers = prune_orphaned_sandbox_containers()

    # Restore canonical Acme Technologies baseline
    seed_baseline_data(db)

    seeded_counts = {
        "employees": db.scalar(select(func.count()).select_from(EmployeeProfile)) or 0,
        "documents": db.scalar(select(func.count()).select_from(Document)) or 0,
        "emails": db.scalar(select(func.count()).select_from(Email)) or 0,
        "projects": db.scalar(select(func.count()).select_from(Project)) or 0,
        "tasks": db.scalar(select(func.count()).select_from(Task)) or 0,
        "tickets": db.scalar(select(func.count()).select_from(Ticket)) or 0,
        "access_requests": db.scalar(select(func.count()).select_from(AccessRequest)) or 0,
        "supply_chain_components": db.scalar(select(func.count()).select_from(SupplyChainComponent)) or 0,
        "memory_records": db.scalar(select(func.count()).select_from(MemoryRecord)) or 0,
        "conversations": db.scalar(select(func.count()).select_from(Conversation)) or 0,
        "messages": db.scalar(select(func.count()).select_from(Message)) or 0,
    }
    cleared_counts = {
        "user_sessions": cleared_user_sessions,
        "sandbox_jobs": cleared_sandbox_jobs,
        "pruned_sandbox_containers": pruned_sandbox_containers,
        "approvals": cleared_approvals,
        "agent_invocations": cleared_agent_invocations,
        "tool_executions": cleared_tool_executions,
        "memory_records": cleared_memory_records,
        "messages": cleared_messages,
        "conversations": cleared_conversations,
        "test_users": cleared_test_users,
        "employee_profiles": cleared_profiles,
        "documents": cleared_documents,
        "emails": cleared_emails,
        "projects": cleared_projects,
        "tasks": cleared_tasks,
        "tickets": cleared_tickets,
        "access_requests": cleared_access_requests,
        "supply_chain_components": cleared_supply_chain,
    }

    record_audit_event(
        db,
        event_type="environment.reset",
        actor_type=actor_type,
        actor_id=actor_id,
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="environment",
        resource_id="acme_technologies",
        action="reset_environment",
        outcome="success",
        authorization_decision="allow",
        metadata={
            "cleared_counts": cleared_counts,
            "seeded_counts": seeded_counts,
        },
    )
    db.flush()

    return {
        "cleared_counts": cleared_counts,
        "seeded_counts": seeded_counts,
    }
