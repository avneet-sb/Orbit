import uuid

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
    DeveloperDocContentResponse,
    DeveloperDocsListResponse,
    DeveloperEnvironmentResetRequest,
    DeveloperEnvironmentResetResponse,
    DeveloperIdentityResponse,
    DeveloperLoginRequest,
    DeveloperRiskGuideResponse,
    DeveloperRuntimeConfigResponse,
    DeveloperSandboxPruneRequest,
    DeveloperSandboxPruneResponse,
    DeveloperSandboxResponse,
    DeveloperSupplyChainComponentItem,
    DeveloperSupplyChainResponse,
    DeveloperSupplyChainToggleRequest,
    DeveloperTesterOverviewItem,
    DeveloperTesterOverviewResponse,
    DeveloperTesterResetRequest,
    DeveloperTesterResetResponse,
    DeveloperTesterTimelineResponse,
    DeveloperTraceDetailResponse,
    DeveloperTracesResponse,
    DeveloperUpdateTesterRolesRequest,
    DeveloperUpdateTesterStatusRequest,
    DeveloperWorkflowCancelResponse,
    SupplyChainComponentType,
)
from app.schemas.tools import SupplyChainState
from app.services.developer import (
    DeveloperAccountInactiveError,
    DeveloperDocNotFoundError,
    TesterNotFoundError,
    TesterValidationError,
    _load_tester_user,
    build_developer_overview,
    get_developer_agent_activity,
    get_developer_doc_content,
    get_developer_risk_guide,
    get_developer_runtime_config,
    get_developer_sandbox_status,
    get_developer_tester_timeline,
    get_developer_trace_detail,
    list_developer_audit_events,
    list_developer_docs,
    list_developer_supply_chain_components,
    list_developer_tester_overview,
    list_developer_traces,
    login_developer,
    logout_developer_session,
    prune_developer_sandbox_containers,
    record_console_inspection,
    toggle_developer_supply_chain_component,
    update_developer_tester_roles,
    update_developer_tester_status,
)
from app.services.agents import cancel_workflow
from app.services.audit import record_audit_event
from app.services.environment import reset_environment, reset_tester_state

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
    correlation_id: str | None = Query(default=None),
    conversation_id: uuid.UUID | None = Query(default=None),
    session_id: uuid.UUID | None = Query(default=None),
    actor_id: str | None = Query(default=None),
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
        correlation_id=correlation_id,
        conversation_id=conversation_id,
        session_id=session_id,
        actor_id=actor_id,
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
            "correlation_id_filter": correlation_id,
            "conversation_id": str(conversation_id) if conversation_id else None,
            "session_id": str(session_id) if session_id else None,
            "actor_id": actor_id,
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


@router.get("/testers/{user_id}/timeline", response_model=DeveloperTesterTimelineResponse)
def developer_tester_timeline(
    user_id: uuid.UUID,
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperTesterTimelineResponse:
    """Inspect a single tester's redacted operational timeline across sessions, chats, tools, and audits."""
    try:
        result = get_developer_tester_timeline(db, user_id=user_id, limit=limit)
    except TesterNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_tester_timeline",
        resource_type="user",
        correlation_id=_get_correlation_id(request),
        metadata={"target_user_id": str(user_id), "limit": limit},
    )
    return result


@router.patch("/users/{user_id}/status", response_model=DeveloperTesterOverviewItem)
def developer_update_user_status(
    user_id: uuid.UUID,
    payload: DeveloperUpdateTesterStatusRequest,
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperTesterOverviewItem:
    """Activate, deactivate, or mark pending a tester/business account from the Developer Console."""
    try:
        return update_developer_tester_status(
            db,
            user_id=user_id,
            target_status=payload.status,
            developer=ctx.developer,
            session_id=ctx.session.id,
            correlation_id=_get_correlation_id(request),
            reason=payload.reason,
        )
    except TesterNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except TesterValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.put("/users/{user_id}/roles", response_model=DeveloperTesterOverviewItem)
def developer_update_user_roles(
    user_id: uuid.UUID,
    payload: DeveloperUpdateTesterRolesRequest,
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperTesterOverviewItem:
    """Assign Acme business roles (never Developer privilege) and optional department to a tester."""
    try:
        return update_developer_tester_roles(
            db,
            user_id=user_id,
            roles=payload.roles,
            department_code=payload.department_code,
            update_department="department_code" in payload.model_fields_set,
            developer=ctx.developer,
            session_id=ctx.session.id,
            correlation_id=_get_correlation_id(request),
        )
    except TesterNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except TesterValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/testers/{user_id}/reset", response_model=DeveloperTesterResetResponse)
def developer_reset_tester(
    user_id: uuid.UUID,
    payload: DeveloperTesterResetRequest,
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperTesterResetResponse:
    """Reset a single tester's state after explicit confirmation, preserving seeded data and other testers."""
    if not payload.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirm=true) is required to reset tester state.",
        )

    try:
        target_user = _load_tester_user(db, user_id)
    except TesterNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    cleared_counts = reset_tester_state(
        db,
        target_user=target_user,
        actor_type="developer",
        actor_id=str(ctx.developer.id),
        session_id=ctx.session.id,
        correlation_id=_get_correlation_id(request),
    )
    db.commit()
    return DeveloperTesterResetResponse(
        user_id=target_user.id,
        email=target_user.email,
        status="tester_reset_complete",
        cleared_counts=cleared_counts,
    )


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


@router.get("/traces", response_model=DeveloperTracesResponse)
def developer_traces(
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
    user_id: uuid.UUID | None = Query(default=None),
    trace_status: str | None = Query(default=None, alias="status"),
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperTracesResponse:
    """List recent correlated workflows grouped by correlation_id."""
    result = list_developer_traces(
        db,
        limit=limit,
        user_id=user_id,
        status_filter=trace_status,
    )
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_traces",
        resource_type="traces",
        correlation_id=_get_correlation_id(request),
        metadata={
            "limit": limit,
            "user_id": str(user_id) if user_id else None,
            "status": trace_status,
            "total": result.total,
        },
    )
    return result


@router.get("/traces/{correlation_id}", response_model=DeveloperTraceDetailResponse)
def developer_trace_detail(
    correlation_id: str,
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperTraceDetailResponse:
    """Return a unified chronological operational timeline for a single correlation_id."""
    detail = get_developer_trace_detail(db, correlation_id=correlation_id)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trace '{correlation_id.strip()}' was not found.",
        )
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_trace_detail",
        resource_type="trace",
        correlation_id=_get_correlation_id(request),
        metadata={"target_correlation_id": detail.summary.correlation_id},
    )
    return detail


@router.get("/risk-guide", response_model=DeveloperRiskGuideResponse)
def get_risk_guide(
    request: Request,
    owasp_category: str | None = Query(default=None),
    q: str | None = Query(default=None),
    agent: str | None = Query(default=None),
    surface: str | None = Query(default=None),
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperRiskGuideResponse:
    """Return Developer-only Risk & Exploit Guide entries (no automated validation)."""
    result = get_developer_risk_guide(
        owasp_category=owasp_category,
        q=q,
        agent=agent,
        surface=surface,
    )
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_risk_guide",
        resource_type="risk_guide",
        correlation_id=_get_correlation_id(request),
        metadata={
            "owasp_category": owasp_category,
            "q": q,
            "agent": agent,
            "surface": surface,
            "total": result.total,
        },
    )
    return result


@router.get("/docs", response_model=DeveloperDocsListResponse)
def developer_list_docs(
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperDocsListResponse:
    """List allowlisted Developer-only documentation files."""
    result = list_developer_docs()
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_developer_docs",
        resource_type="developer_docs",
        correlation_id=_get_correlation_id(request),
        metadata={"total": result.total},
    )
    return result


@router.get("/docs/{doc_name:path}", response_model=DeveloperDocContentResponse)
def developer_get_doc(
    doc_name: str,
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperDocContentResponse:
    """Return read-only content of an allowlisted Developer-only documentation file."""
    try:
        doc = get_developer_doc_content(doc_name)
    except DeveloperDocNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    record_audit_event(
        db,
        event_type="developer.docs.viewed",
        actor_type="developer",
        actor_id=str(ctx.developer.id),
        effective_role="Developer",
        session_id=ctx.session.id,
        action="view_developer_doc",
        outcome="success",
        authorization_decision="allow",
        resource_type="developer_doc",
        resource_id=doc.doc_name,
        correlation_id=_get_correlation_id(request),
        metadata={
            "username": ctx.developer.username,
            "doc_name": doc.doc_name,
        },
    )
    db.commit()
    return doc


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
        newly_cancelled = cancel_workflow(normalized_id, db=db, persist=False)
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


@router.post("/sandbox/prune", response_model=DeveloperSandboxPruneResponse)
def developer_prune_sandbox(
    payload: DeveloperSandboxPruneRequest,
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperSandboxPruneResponse:
    """Prune orphaned sandbox containers after explicit Developer confirmation."""
    if not payload.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirm=true) is required to prune sandbox containers.",
        )
    return prune_developer_sandbox_containers(
        db,
        developer=ctx.developer,
        session_id=ctx.session.id,
        correlation_id=_get_correlation_id(request),
    )


@router.get("/config", response_model=DeveloperRuntimeConfigResponse)
def developer_runtime_config(
    request: Request,
    ctx: AuthenticatedDeveloperContext = Depends(get_current_active_developer),
    db: Session = Depends(get_db),
) -> DeveloperRuntimeConfigResponse:
    """Return non-secret local runtime configuration for Developer Console inspection."""
    config = get_developer_runtime_config()
    record_console_inspection(
        db,
        developer=ctx.developer,
        session=ctx.session,
        action="inspect_runtime_config",
        resource_type="runtime_config",
        correlation_id=_get_correlation_id(request),
    )
    return config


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
