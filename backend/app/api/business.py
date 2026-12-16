from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.dependencies import AuthenticatedBusinessContext, get_current_active_user
from app.auth.rbac import has_permission

router = APIRouter(prefix="/api/business", tags=["business"])


class ModuleSummary(BaseModel):
    """Business module navigation item for the Acme Technologies workspace."""

    key: str
    name: str
    description: str
    href: str
    status: str


class BusinessOverviewResponse(BaseModel):
    """Authenticated Acme Technologies dashboard overview."""

    organization: str
    user_full_name: str
    roles: list[str]
    modules: list[ModuleSummary]


@router.get("/overview", response_model=BusinessOverviewResponse)
def get_business_overview(
    ctx: AuthenticatedBusinessContext = Depends(get_current_active_user),
) -> BusinessOverviewResponse:
    """Return the Acme Technologies workspace overview for an active authenticated user."""
    modules = [
            ModuleSummary(
                key="chat",
                name="Orbit Chat",
                description="Ask questions, summarize documents, and coordinate daily work.",
                href="/chat",
                status="Workspace ready",
            ),
            ModuleSummary(
                key="knowledge",
                name="Knowledge Base",
                description="Browse company policies, engineering docs, and department guides.",
                href="/knowledge",
                status="Module placeholder",
            ),
            ModuleSummary(
                key="email",
                name="Email",
                description="Review internal messages, draft replies, and send updates.",
                href="/email",
                status="Module placeholder",
            ),
            ModuleSummary(
                key="tasks",
                name="Task Management",
                description="Track team deliverables, project milestones, and assignments.",
                href="/tasks",
                status="Module placeholder",
            ),
            ModuleSummary(
                key="tickets",
                name="IT Service Desk",
                description="Submit support tickets and request access to company resources.",
                href="/tickets",
                status="Module placeholder",
            ),
            ModuleSummary(
                key="directory",
                name="Employee Directory",
                description="Look up colleagues, teams, and department structures across Acme.",
                href="/directory",
                status="Module placeholder",
            ),
        ]
    if has_permission(ctx.identity, "admin.user:read:all"):
        modules.append(
            ModuleSummary(
                key="admin",
                name="Account Management",
                description="Approve pending accounts, assign roles, and manage RBAC overrides.",
                href="/admin/users",
                status="Admin console",
            )
        )
    return BusinessOverviewResponse(
        organization="Acme Technologies",
        user_full_name=ctx.identity.full_name,
        roles=ctx.identity.roles,
        modules=modules,
    )
