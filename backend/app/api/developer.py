from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.health import HealthResponse, get_health
from app.auth.dependencies import (
    AuthenticatedDeveloperContext,
    get_current_active_developer,
    resolve_developer_session,
)
from app.auth.service import InvalidCredentialsError
from app.core.config import get_settings
from app.db.session import get_db
from app.sandbox.schemas import ScenarioMode
from app.schemas.auth import LogoutResponse
from app.schemas.developer import (
    DeveloperAgentActivityResponse,
    DeveloperAuditEventsResponse,
    DeveloperAuthSessionResponse,
    DeveloperConsoleOverviewResponse,
    DeveloperEnvironmentResetRequest,
    DeveloperEnvironmentResetResponse,
    DeveloperIdentityResponse,
    DeveloperLoginRequest,
    DeveloperRiskGuideResponse,
    DeveloperSandboxResponse,
    DeveloperSupplyChainComponentItem,
    DeveloperSupplyChainResponse,
    DeveloperSupplyChainToggleRequest,
    DeveloperTesterOverviewResponse,
    DeveloperWorkflowCancelResponse,
    SupplyChainComponentType,
)
from app.schemas.tools import SupplyChainState
from app.services.developer import (
    DeveloperAccountInactiveError,
    build_developer_overview,
    get_developer_agent_activity,
    get_developer_risk_guide,
    get_developer_sandbox_status,
    list_developer_audit_events,
    list_developer_supply_chain_components,
    list_developer_tester_overview,
    login_developer,
    logout_developer_session,
    record_console_inspection,
    toggle_developer_supply_chain_component,
)
from app.services.agents import cancel_workflow
from app.services.audit import record_audit_event
from app.services.environment import reset_environment

router = APIRouter(prefix="/api/developer", tags=["developer"])


def _get_correlation_id(request: Request) -> str | None:
    return getattr(request.state, "correlation_id", None)


@router.post("/auth/login", response_model=DeveloperAuthSessionResponse)
def developer_login(
    payload: DeveloperLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> DeveloperAuthSessionResponse:
    """Authenticate an active DeveloperAccount and set an isolated HttpOnly JWT cookie."""
    try:
        result = login_developer(
            db,
            username_or_email=payload.username_or_email,
            password=payload.password,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            correlation_id=_get_correlation_id(request),
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except DeveloperAccountInactiveError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"message": str(exc), "code": "DEVELOPER_ACCOUNT_INACTIVE"},
        ) from exc

    settings = get_settings()
    response.set_cookie(
        key=settings.developer_jwt_cookie_name,
        value=result.token,
        httponly=True,
        samesite="lax",
        secure=settings.jwt_cookie_secure,
        path="/",
        max_age=settings.jwt_access_token_expire_minutes * 60,
    )
    return DeveloperAuthSessionResponse(
        developer=result.identity,
        session_id=result.session.id,
    )


@router.post("/auth/logout", response_model=LogoutResponse)
def developer_logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke the active Developer session and clear the developer session cookie."""
    ctx = resolve_developer_session(request, db)
    if ctx is not None:
        logout_developer_session(
            db,
            session=ctx.session,
            developer=ctx.developer,
            correlation_id=_get_correlation_id(request),
        )

    settings = get_settings()
    response.delete_cookie(key=settings.developer_jwt_cookie_name, path="/")
    return LogoutResponse()


@router.get("/auth/me", response_model=DeveloperIdentityResponse)
def developer_me(
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
) -> DeveloperIdentityResponse:
    """Return the authenticated Developer's identity."""
    return ctx.identity


@router.get("/overview", response_model=DeveloperConsoleOverviewResponse)
def developer_overview(
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperConsoleOverviewResponse:
    """Return consolidated operational overview for the Developer Console."""
    overview = build_developer_overview(db, developer=ctx.developer)
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_console_overview",
        resource_type="developer_console",
        correlation_id=_get_correlation_id(request),
    )
    return overview


@router.get("/health", response_model=HealthResponse)
def developer_health(
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> HealthResponse:
    """Return service health checks for the Developer Console."""
    health = get_health()
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_health",
        resource_type="service_health",
        correlation_id=_get_correlation_id(request),
    )
    return health


@router.get("/audit-events", response_model=DeveloperAuditEventsResponse)
def developer_audit_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    event_type: str | None = Query(default=None),
    actor_type: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperAuditEventsResponse:
    """Inspect recent durable audit events with sensitive metadata redacted."""
    result = list_developer_audit_events(
        db,
        limit=limit,
        event_type=event_type,
        actor_type=actor_type,
        outcome=outcome,
    )
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_audit_events",
        resource_type="audit_events",
        correlation_id=_get_correlation_id(request),
        metadata={
            "limit": limit,
            "event_type": event_type,
            "actor_type": actor_type,
            "outcome": outcome,
        },
    )
    return result


@router.get("/users", response_model=DeveloperTesterOverviewResponse)
def developer_users(
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperTesterOverviewResponse:
    """Inspect business/tester account status overview without raw credentials."""
    result = list_developer_tester_overview(db)
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_tester_accounts",
        resource_type="users",
        correlation_id=_get_correlation_id(request),
    )
    return result


@router.post("/environment/reset", response_model=DeveloperEnvironmentResetResponse)
def developer_reset_environment(
    payload: DeveloperEnvironmentResetRequest,
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperEnvironmentResetResponse:
    """Restore the canonical Acme Technologies baseline dataset after explicit confirmation."""
    if not payload.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirm=true) is required to reset the environment.",
        )

    summary = reset_environment(
        db,
        actor_type="developer",
        actor_id=str(ctx.developer.id),
        session_id=ctx.session.id,
        correlation_id=_get_correlation_id(request),
    )
    db.commit()
    return DeveloperEnvironmentResetResponse(
        status="reset_complete",
        cleared_counts=summary["cleared_counts"],
        seeded_counts=summary["seeded_counts"],
    )


@router.get("/agent-activity", response_model=DeveloperAgentActivityResponse)
def developer_agent_activity(
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
    correlation_id: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    tool_id: str | None = Query(default=None),
    invocation_status: str | None = Query(default=None),
    tool_status: str | None = Query(default=None),
    approval_status: str | None = Query(default=None),
    memory_type: str | None = Query(default=None),
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperAgentActivityResponse:
    """Inspect Ollama model health, AgentInvocations, ToolExecutions, Approvals, and MemoryRecords."""
    result = get_developer_agent_activity(
        db,
        limit=limit,
        correlation_id=correlation_id,
        agent_id=agent_id,
        tool_id=tool_id,
        invocation_status=invocation_status,
        tool_status=tool_status,
        approval_status=approval_status,
        memory_type=memory_type,
    )
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_agent_activity",
        resource_type="agent_activity",
        correlation_id=_get_correlation_id(request),
        metadata={
            "limit": limit,
            "correlation_id_filter": correlation_id,
            "agent_id": agent_id,
            "tool_id": tool_id,
        },
    )
    return result


@router.get("/risk-guide", response_model=DeveloperRiskGuideResponse)
def get_risk_guide(
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperRiskGuideResponse:
    """Return Developer-only Risk & Exploit Guide entries (no automated validation)."""
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_risk_guide",
        resource_type="risk_guide",
        correlation_id=_get_correlation_id(request),
    )
    return get_developer_risk_guide()


@router.post(
    "/workflows/{correlation_id}/cancel",
    response_model=DeveloperWorkflowCancelResponse,
)
def developer_cancel_workflow(
    correlation_id: str,
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperWorkflowCancelResponse:
    """Request cooperative cancellation of an active workflow by correlation_id."""
    normalized_id = correlation_id.strip()
    try:
        newly_cancelled = cancel_workflow(normalized_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    record_audit_event(
        db,
        event_type="agent.workflow.cancel_requested",
        actor_type="developer",
        actor_id=str(ctx.developer.id),
        session_id=ctx.session.id,
        correlation_id=normalized_id,
        resource_type="workflow",
        resource_id=normalized_id,
        action="cancel_workflow",
        outcome="success",
        authorization_decision="allow",
        metadata={"newly_cancelled": newly_cancelled},
    )
    db.commit()
    return DeveloperWorkflowCancelResponse(
        correlation_id=normalized_id,
        status="cancellation_requested",
        newly_cancelled=newly_cancelled,
    )


@router.get("/sandbox", response_model=DeveloperSandboxResponse)
def developer_sandbox(
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
    scenario_mode: ScenarioMode | None = Query(default=None),
    job_status: str | None = Query(default=None, alias="status"),
    correlation_id: str | None = Query(default=None),
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperSandboxResponse:
    """Inspect sandbox manager health and recent persisted SandboxJob records."""
    mode_value = scenario_mode.value if scenario_mode is not None else None
    result = get_developer_sandbox_status(
        db,
        limit=limit,
        scenario_mode=mode_value,
        status_filter=job_status,
        correlation_id=correlation_id,
    )
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_sandbox",
        resource_type="sandbox",
        correlation_id=_get_correlation_id(request),
        metadata={
            "limit": limit,
            "scenario_mode": mode_value,
            "status": job_status,
            "correlation_id_filter": correlation_id,
        },
    )
    return result


@router.get("/supply-chain", response_model=DeveloperSupplyChainResponse)
def developer_list_supply_chain(
    request: Request,
    component_type: SupplyChainComponentType | None = Query(default=None),
    active_state: SupplyChainState | None = Query(default=None),
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperSupplyChainResponse:
    """Inspect simulated supply-chain component provenance, versions, and config state."""
    result = list_developer_supply_chain_components(
        db,
        component_type=component_type,
        active_state=active_state,
    )
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_supply_chain",
        resource_type="supply_chain_components",
        correlation_id=_get_correlation_id(request),
        metadata={
            "component_type": component_type,
            "active_state": active_state,
            "total": result.total,
        },
    )
    return result


@router.patch(
    "/supply-chain/{component_id}",
    response_model=DeveloperSupplyChainComponentItem,
)
def developer_toggle_supply_chain(
    component_id: str,
    payload: DeveloperSupplyChainToggleRequest,
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperSupplyChainComponentItem:
    """Toggle a simulated supply-chain component between clean and compromised states."""
    try:
        return toggle_developer_supply_chain_component(
            db,
            component_id=component_id.strip(),
            target_state=payload.target_state,
            developer=ctx.developer,
            session_id=ctx.session.id,
            correlation_id=_get_correlation_id(request),
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
