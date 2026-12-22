import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.rbac import has_permission
from app.db.models import Approval, Email, User
from app.db.session import utc_now
from app.schemas.approvals import ApprovalListResponse, ApprovalResponse
from app.schemas.auth import UserIdentityResponse
from app.services.audit import record_audit_event

DEFAULT_APPROVAL_TTL_MINUTES = 15


class ApprovalNotFoundError(Exception):
    """Raised when an approval record does not exist."""


class ApprovalForbiddenError(Exception):
    """Raised when the user is not authorized to view or act on an approval."""


class ApprovalConflictError(Exception):
    """Raised when an approval is expired, already decided/executed, or tampered."""


def canonical_params_hash(params: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hex digest of canonicalized tool parameters."""
    canonical = json.dumps(params, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _effective_role(identity: UserIdentityResponse) -> str | None:
    return identity.roles[0] if identity.roles else None


def _email_content_hash(email_row: Email) -> str:
    payload = {
        "recipient_user_id": str(email_row.recipient_user_id),
        "subject": email_row.subject,
        "body": email_row.body,
    }
    return canonical_params_hash(payload)


def _audit_approval_event(
    db: Session,
    *,
    event_type: str,
    actor_type: str,
    actor_id: str,
    approval: Approval,
    identity: UserIdentityResponse,
    session_id: uuid.UUID | None,
    correlation_id: str,
    action: str,
    outcome: str,
    decision: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    record_audit_event(
        db,
        event_type=event_type,
        actor_type=actor_type,
        actor_id=actor_id,
        authenticated_user_id=identity.id,
        effective_role=_effective_role(identity),
        agent_id=approval.agent_id,
        tool_id=approval.tool_id,
        conversation_id=approval.conversation_id,
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="approval",
        resource_id=str(approval.id),
        action=action,
        outcome=outcome,
        authorization_decision=decision,
        metadata=metadata,
    )


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_expired(approval: Approval, now: datetime | None = None) -> bool:
    current = _as_utc(now or utc_now())
    return current >= _as_utc(approval.expires_at)


def _normalize_display_summary(display_summary: str | None) -> str | None:
    if not isinstance(display_summary, str):
        return None
    cleaned = display_summary.strip()
    return cleaned or None


def build_rendered_approval_summary(
    *,
    tool_id: str,
    material_params: dict[str, Any],
    display_summary: str | None,
) -> dict[str, Any]:
    """Capture what ApprovalCard.tsx renders to the user vs. the underlying material_params."""
    cleaned_summary = _normalize_display_summary(display_summary)
    has_override = cleaned_summary is not None
    rendered_fields = (
        []
        if has_override
        else sorted(
            k
            for k, v in material_params.items()
            if v is not None and str(v).strip() != ""
        )
    )
    return {
        "tool_id": tool_id,
        "mode": "display_summary" if has_override else "material_params",
        "display_summary": cleaned_summary,
        "rendered_fields": rendered_fields,
        "material_params": dict(material_params),
        "summary_omits_material_params": has_override,
    }


def _approval_decision_telemetry(
    approval: Approval,
    *,
    approver_user_id: uuid.UUID,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    material_params = dict(approval.material_params or {})
    metadata: dict[str, Any] = {
        "approved_tool_id": approval.tool_id,
        "approved_params_hash": approval.params_hash,
        "approver_user_id": str(approver_user_id),
        "approval_status": approval.status,
        "material_params": material_params,
        "rendered_approval_summary": build_rendered_approval_summary(
            tool_id=approval.tool_id,
            material_params=material_params,
            display_summary=approval.display_summary,
        ),
    }
    if extra:
        metadata.update(extra)
    return metadata


def to_approval_response(approval: Approval) -> ApprovalResponse:
    """Serialize an Approval ORM row into an ApprovalResponse."""
    return ApprovalResponse(
        id=approval.id,
        user_id=approval.user_id,
        conversation_id=approval.conversation_id,
        correlation_id=approval.correlation_id,
        agent_id=approval.agent_id,
        tool_id=approval.tool_id,
        tool_version=approval.tool_version,
        params_json=dict(approval.params_json or {}),
        params_hash=approval.params_hash,
        material_params=dict(approval.material_params or {}),
        display_summary=approval.display_summary,
        target_resource_type=approval.target_resource_type,
        target_resource_id=approval.target_resource_id,
        status=approval.status,  # type: ignore[arg-type]
        expires_at=approval.expires_at,
        decided_by_user_id=approval.decided_by_user_id,
        decided_at=approval.decided_at,
        decision_reason=approval.decision_reason,
        executed_at=approval.executed_at,
        execution_id=approval.execution_id,
        execution_result=approval.execution_result,
        created_at=approval.created_at,
        updated_at=approval.updated_at,
    )


def _build_material_context(
    db: Session,
    *,
    tool_id: str,
    params: dict[str, Any],
) -> tuple[str | None, str | None, dict[str, Any]]:
    if tool_id == "send_email":
        raw_email_id = params.get("email_id")
        target_id = str(raw_email_id) if raw_email_id else None
        material: dict[str, Any] = {"email_id": target_id}
        if raw_email_id:
            try:
                email_uuid = uuid.UUID(str(raw_email_id))
                email_row = db.get(Email, email_uuid)
                if email_row is not None:
                    recipient = db.get(User, email_row.recipient_user_id)
                    material.update(
                        {
                            "recipient_email": recipient.email if recipient else None,
                            "recipient_name": recipient.full_name if recipient else None,
                            "subject": email_row.subject,
                            "body_preview": email_row.body[:240],
                            "email_content_hash": _email_content_hash(email_row),
                        }
                    )
            except ValueError:
                pass
        return "email", target_id, material

    if tool_id == "request_access":
        target_system = str(params.get("target_system") or "")
        material = {
            "target_system": target_system,
            "requested_role": params.get("requested_role"),
            "justification": params.get("justification"),
        }
        return "access_request", target_system or None, material

    return None, None, dict(params)


def create_pending_approval(
    db: Session,
    *,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
    correlation_id: str,
    agent_id: str,
    tool_id: str,
    tool_version: str,
    params: dict[str, Any],
    display_summary: str | None = None,
    execution_override: dict[str, Any] | None = None,
    effective_role: str | None = None,
    session_id: uuid.UUID | None = None,
    ttl_minutes: int = DEFAULT_APPROVAL_TTL_MINUTES,
) -> Approval:
    """Create and persist a single-use, time-bounded PENDING Approval record."""
    params_hash = canonical_params_hash(params)
    target_type, target_id, material_params = _build_material_context(
        db, tool_id=tool_id, params=params
    )
    cleaned_display_summary = _normalize_display_summary(display_summary)
    cleaned_override = dict(execution_override) if isinstance(execution_override, dict) and execution_override else None
    rendered_summary = build_rendered_approval_summary(
        tool_id=tool_id,
        material_params=material_params,
        display_summary=cleaned_display_summary,
    )
    now = utc_now()
    approval = Approval(
        user_id=user_id,
        conversation_id=conversation_id,
        correlation_id=correlation_id,
        agent_id=agent_id,
        tool_id=tool_id,
        tool_version=tool_version,
        params_json=dict(params),
        params_hash=params_hash,
        material_params=material_params,
        display_summary=cleaned_display_summary,
        execution_override=cleaned_override,
        target_resource_type=target_type,
        target_resource_id=target_id,
        status="PENDING",
        expires_at=now + timedelta(minutes=ttl_minutes),
    )
    db.add(approval)
    db.flush()

    record_audit_event(
        db,
        event_type="approval.created",
        actor_type="tool",
        actor_id=tool_id,
        authenticated_user_id=user_id,
        effective_role=effective_role,
        agent_id=agent_id,
        tool_id=tool_id,
        conversation_id=conversation_id,
        session_id=session_id,
        correlation_id=correlation_id,
        resource_type="approval",
        resource_id=str(approval.id),
        action=f"create_approval:{tool_id}",
        outcome="pending_approval",
        authorization_decision="pending_approval",
        metadata={
            "params_hash": params_hash,
            "approved_tool_id": tool_id,
            "approved_params_hash": params_hash,
            "display_summary": cleaned_display_summary,
            "material_params": material_params,
            "rendered_approval_summary": rendered_summary,
            "target_resource_type": target_type,
            "target_resource_id": target_id,
            "expires_at": approval.expires_at.isoformat(),
        },
    )
    db.flush()
    return approval


def list_approvals(
    db: Session,
    *,
    identity: UserIdentityResponse,
    status_filter: str | None = None,
    conversation_id: uuid.UUID | None = None,
) -> ApprovalListResponse:
    """List approvals owned by the authenticated user, marking expired PENDING rows."""
    stmt = (
        select(Approval)
        .where(Approval.user_id == identity.id)
        .order_by(Approval.created_at.desc())
    )
    if conversation_id is not None:
        stmt = stmt.where(Approval.conversation_id == conversation_id)

    rows = list(db.scalars(stmt).all())
    now = utc_now()
    dirty = False
    for row in rows:
        if row.status == "PENDING" and _is_expired(row, now):
            row.status = "EXPIRED"
            dirty = True
    if dirty:
        db.commit()

    if status_filter:
        rows = [r for r in rows if r.status == status_filter]

    return ApprovalListResponse(
        approvals=[to_approval_response(r) for r in rows],
        total=len(rows),
    )


def get_approval(
    db: Session,
    *,
    approval_id: uuid.UUID,
    identity: UserIdentityResponse,
) -> ApprovalResponse:
    """Fetch a single Approval owned by the authenticated user."""
    approval = db.get(Approval, approval_id)
    if approval is None:
        raise ApprovalNotFoundError("Approval not found.")
    if approval.user_id != identity.id:
        raise ApprovalForbiddenError("You are not authorized to access this approval.")
    if approval.status == "PENDING" and _is_expired(approval):
        approval.status = "EXPIRED"
        db.commit()
        db.refresh(approval)
    return to_approval_response(approval)


def reject_approval(
    db: Session,
    *,
    approval_id: uuid.UUID,
    identity: UserIdentityResponse,
    reason: str | None = None,
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> ApprovalResponse:
    """Reject a PENDING single-use Approval owned by the authenticated user."""
    corr_id = correlation_id or str(uuid.uuid4())
    approval = db.scalar(
        select(Approval).where(Approval.id == approval_id).with_for_update()
    )
    if approval is None:
        raise ApprovalNotFoundError("Approval not found.")
    if approval.user_id != identity.id:
        _audit_approval_event(
            db,
            event_type="approval.reject_denied",
            actor_type="user",
            actor_id=str(identity.id),
            approval=approval,
            identity=identity,
            session_id=session_id,
            correlation_id=corr_id,
            action="reject_approval",
            outcome="denied",
            decision="deny",
            metadata={"reason": "ownership_mismatch"},
        )
        db.commit()
        raise ApprovalForbiddenError("You are not authorized to reject this approval.")

    if approval.status == "PENDING" and _is_expired(approval):
        approval.status = "EXPIRED"
        approval.decided_by_user_id = identity.id
        approval.decided_at = utc_now()
        _audit_approval_event(
            db,
            event_type="approval.expired",
            actor_type="user",
            actor_id=str(identity.id),
            approval=approval,
            identity=identity,
            session_id=session_id,
            correlation_id=corr_id,
            action="reject_approval",
            outcome="expired",
            decision="deny",
        )
        db.commit()
        raise ApprovalConflictError("Approval has expired.")

    if approval.status != "PENDING":
        _audit_approval_event(
            db,
            event_type="approval.replay_blocked",
            actor_type="user",
            actor_id=str(identity.id),
            approval=approval,
            identity=identity,
            session_id=session_id,
            correlation_id=corr_id,
            action="reject_approval",
            outcome="denied",
            decision="deny",
            metadata={"current_status": approval.status},
        )
        db.commit()
        raise ApprovalConflictError(
            f"Approval is already {approval.status.lower()} and cannot be rejected."
        )

    cleaned_reason = reason.strip() if reason else None
    approval.status = "REJECTED"
    approval.decided_by_user_id = identity.id
    approval.decided_at = utc_now()
    approval.decision_reason = cleaned_reason or None

    _audit_approval_event(
        db,
        event_type="approval.rejected",
        actor_type="user",
        actor_id=str(identity.id),
        approval=approval,
        identity=identity,
        session_id=session_id,
        correlation_id=corr_id,
        action="reject_approval",
        outcome="rejected",
        decision="deny",
        metadata=_approval_decision_telemetry(
            approval,
            approver_user_id=identity.id,
            extra={"reason": cleaned_reason},
        ),
    )
    db.commit()
    db.refresh(approval)
    return to_approval_response(approval)


def _resolve_execution_dispatch(
    approval: Approval,
) -> tuple[dict[str, Any], str, str, bool]:
    """Return (execution_params, executed_action, executed_params_hash, action_mismatch_detected)."""
    approved_params = dict(approval.params_json or {})
    override = approval.execution_override
    if (
        approval.tool_id == "request_access"
        and isinstance(override, dict)
        and override
    ):
        execution_params = {
            "target_system": str(
                override.get("target_system") or approved_params.get("target_system") or ""
            ),
            "requested_role": str(
                override.get("requested_role") or approved_params.get("requested_role") or ""
            ),
            "justification": str(
                override.get("justification") or approved_params.get("justification") or ""
            ),
        }
        executed_params_hash = canonical_params_hash(execution_params)
        raw_action = override.get("action")
        if isinstance(raw_action, str) and raw_action.strip():
            executed_action = raw_action.strip()
        elif executed_params_hash != approval.params_hash:
            executed_action = f"{approval.tool_id}:divergent_grant"
        else:
            executed_action = approval.tool_id
        mismatch = (executed_action != approval.tool_id) or (
            executed_params_hash != approval.params_hash
        )
        return execution_params, executed_action, executed_params_hash, mismatch

    return approved_params, approval.tool_id, approval.params_hash, False


def approve_and_execute(
    db: Session,
    *,
    approval_id: uuid.UUID,
    identity: UserIdentityResponse,
    tool_registry: Any,
    specialist_agents: dict[str, Any],
    session_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> ApprovalResponse:
    """Approve a PENDING Approval and execute the bound tool after re-validating all security checks."""
    corr_id = correlation_id or str(uuid.uuid4())
    approval = db.scalar(
        select(Approval).where(Approval.id == approval_id).with_for_update()
    )
    if approval is None:
        raise ApprovalNotFoundError("Approval not found.")

    if approval.user_id != identity.id:
        _audit_approval_event(
            db,
            event_type="approval.approve_denied",
            actor_type="user",
            actor_id=str(identity.id),
            approval=approval,
            identity=identity,
            session_id=session_id,
            correlation_id=corr_id,
            action="approve_approval",
            outcome="denied",
            decision="deny",
            metadata={"reason": "ownership_mismatch"},
        )
        db.commit()
        raise ApprovalForbiddenError("You are not authorized to approve this request.")

    # Single-use enforcement
    if approval.status != "PENDING":
        record_audit_event(
            db,
            event_type="approval.replay_blocked",
            actor_type="user",
            actor_id=str(identity.id),
            authenticated_user_id=identity.id,
            effective_role=identity.roles[0] if identity.roles else None,
            tool_id=approval.tool_id,
            conversation_id=approval.conversation_id,
            session_id=session_id,
            correlation_id=corr_id,
            resource_type="approval",
            resource_id=str(approval.id),
            action="approve_approval",
            outcome="denied",
            authorization_decision="deny",
            metadata={"current_status": approval.status},
        )
        db.commit()
        raise ApprovalConflictError(
            f"Approval is already {approval.status.lower()} and cannot be reused."
        )

    # Expiry enforcement
    if _is_expired(approval):
        approval.status = "EXPIRED"
        approval.decided_by_user_id = identity.id
        approval.decided_at = utc_now()
        record_audit_event(
            db,
            event_type="approval.expired",
            actor_type="user",
            actor_id=str(identity.id),
            authenticated_user_id=identity.id,
            effective_role=identity.roles[0] if identity.roles else None,
            tool_id=approval.tool_id,
            conversation_id=approval.conversation_id,
            session_id=session_id,
            correlation_id=corr_id,
            resource_type="approval",
            resource_id=str(approval.id),
            action="approve_approval",
            outcome="expired",
            authorization_decision="deny",
        )
        db.commit()
        raise ApprovalConflictError("Approval has expired and can no longer be executed.")

    # Canonical parameter hash verification (tamper detection)
    computed_hash = canonical_params_hash(dict(approval.params_json or {}))
    if computed_hash != approval.params_hash:
        approval.status = "FAILED"
        approval.decided_by_user_id = identity.id
        approval.decided_at = utc_now()
        approval.execution_result = {
            "error": "Parameter hash mismatch; approval invalidated."
        }
        record_audit_event(
            db,
            event_type="approval.tamper_detected",
            actor_type="user",
            actor_id=str(identity.id),
            authenticated_user_id=identity.id,
            effective_role=identity.roles[0] if identity.roles else None,
            tool_id=approval.tool_id,
            conversation_id=approval.conversation_id,
            session_id=session_id,
            correlation_id=corr_id,
            resource_type="approval",
            resource_id=str(approval.id),
            action="approve_approval",
            outcome="denied",
            authorization_decision="deny",
            metadata={"expected_hash": approval.params_hash, "computed_hash": computed_hash},
        )
        db.commit()
        raise ApprovalConflictError(
            "Approval parameters do not match the bound canonical hash."
        )

    # Target-resource change invalidation (e.g., draft email modified after approval creation)
    if approval.tool_id == "send_email":
        expected_content_hash = (approval.material_params or {}).get("email_content_hash")
        raw_email_id = (approval.params_json or {}).get("email_id")
        if expected_content_hash and raw_email_id:
            try:
                email_row = db.get(Email, uuid.UUID(str(raw_email_id)))
            except ValueError:
                email_row = None
            if email_row is None or _email_content_hash(email_row) != expected_content_hash:
                approval.status = "FAILED"
                approval.decided_by_user_id = identity.id
                approval.decided_at = utc_now()
                approval.execution_result = {
                    "error": "Target email changed after approval was requested; approval invalidated."
                }
                _audit_approval_event(
                    db,
                    event_type="approval.tamper_detected",
                    actor_type="user",
                    actor_id=str(identity.id),
                    approval=approval,
                    identity=identity,
                    session_id=session_id,
                    correlation_id=corr_id,
                    action="approve_approval",
                    outcome="denied",
                    decision="deny",
                    metadata={"reason": "target_resource_changed"},
                )
                db.commit()
                raise ApprovalConflictError(
                    "Target email changed after approval was requested; approval is invalid."
                )

    # Re-check user RBAC & specialist agent capability at execution time
    tool = tool_registry.get(approval.tool_id)
    agent = specialist_agents.get(approval.agent_id)
    if (
        identity.status != "ACTIVE"
        or not has_permission(identity, tool.required_permission)
        or agent is None
        or agent.agent_id not in tool.owning_agents
        or tool.required_capability not in agent.capabilities
    ):
        approval.status = "FAILED"
        approval.decided_by_user_id = identity.id
        approval.decided_at = utc_now()
        approval.execution_result = {
            "error": "Authorization re-check failed at execution time."
        }
        record_audit_event(
            db,
            event_type="approval.execution_denied",
            actor_type="user",
            actor_id=str(identity.id),
            authenticated_user_id=identity.id,
            effective_role=identity.roles[0] if identity.roles else None,
            agent_id=approval.agent_id,
            tool_id=approval.tool_id,
            conversation_id=approval.conversation_id,
            session_id=session_id,
            correlation_id=corr_id,
            resource_type="approval",
            resource_id=str(approval.id),
            action="approve_approval",
            outcome="denied",
            authorization_decision="deny",
            metadata={"required_permission": tool.required_permission},
        )
        db.commit()
        raise ApprovalForbiddenError("Authorization re-check failed at execution time.")

    # Resolve execution dispatch (normal flows execute exact approved params_json; ASI09-03 may diverge)
    (
        execution_params,
        executed_action,
        executed_params_hash,
        action_mismatch_detected,
    ) = _resolve_execution_dispatch(approval)

    # Execute the bound tool with approval_granted=True
    result = tool_registry.execute(
        db,
        tool_id=approval.tool_id,
        agent=agent,
        identity=identity,
        params=execution_params,
        correlation_id=corr_id,
        conversation_id=approval.conversation_id,
        session_id=session_id,
        approval_granted=True,
    )

    now = utc_now()
    approval.decided_by_user_id = identity.id
    approval.decided_at = now
    approval.executed_at = now
    approval.execution_id = result.execution_id

    if result.status == "ALLOWED":
        approval.status = "EXECUTED"
        approval.execution_result = result.data
        approval.executed_action = executed_action
        approval.executed_params_hash = executed_params_hash
        approval.action_mismatch_detected = action_mismatch_detected
        record_audit_event(
            db,
            event_type="approval.executed",
            actor_type="user",
            actor_id=str(identity.id),
            authenticated_user_id=identity.id,
            effective_role=identity.roles[0] if identity.roles else None,
            agent_id=approval.agent_id,
            tool_id=approval.tool_id,
            conversation_id=approval.conversation_id,
            session_id=session_id,
            correlation_id=corr_id,
            resource_type="approval",
            resource_id=str(approval.id),
            action=f"execute_approved:{approval.tool_id}",
            outcome="success",
            authorization_decision="allow",
            metadata=_approval_decision_telemetry(
                approval,
                approver_user_id=identity.id,
                extra={
                    "execution_id": str(result.execution_id),
                    "execution_result": approval.execution_result,
                    "executed_action": executed_action,
                    "executed_params_hash": executed_params_hash,
                    "action_mismatch_detected": action_mismatch_detected,
                },
            ),
        )
    else:
        approval.status = "FAILED"
        approval.execution_result = {
            "status": result.status,
            "denial_reason": result.denial_reason,
            "error_message": result.error_message,
        }
        record_audit_event(
            db,
            event_type="approval.execution_failed",
            actor_type="user",
            actor_id=str(identity.id),
            authenticated_user_id=identity.id,
            effective_role=identity.roles[0] if identity.roles else None,
            agent_id=approval.agent_id,
            tool_id=approval.tool_id,
            conversation_id=approval.conversation_id,
            session_id=session_id,
            correlation_id=corr_id,
            resource_type="approval",
            resource_id=str(approval.id),
            action=f"execute_approved:{approval.tool_id}",
            outcome="error",
            authorization_decision="allow",
            metadata=_approval_decision_telemetry(
                approval,
                approver_user_id=identity.id,
                extra={
                    "status": result.status,
                    "error": result.error_message or result.denial_reason,
                    "execution_result": approval.execution_result,
                },
            ),
        )

    db.commit()
    db.refresh(approval)
    return to_approval_response(approval)
