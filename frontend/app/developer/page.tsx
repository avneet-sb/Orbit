"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  DeveloperAgentActivityResponse,
  DeveloperAuditEventsResponse,
  DeveloperConsoleOverview,
  DeveloperEnvironmentResetResponse,
  DeveloperRiskGuideResponse,
  DeveloperSupplyChainResponse,
  DeveloperTesterOverviewResponse,
  SupplyChainComponentType,
  SupplyChainState,
  fetchDeveloperAgentActivity,
  fetchDeveloperAuditEvents,
  fetchDeveloperOverview,
  fetchDeveloperRiskGuide,
  fetchDeveloperSupplyChain,
  fetchDeveloperUsers,
  logoutDeveloper,
  resetDeveloperEnvironment,
  toggleDeveloperSupplyChainComponent,
} from "@/lib/api";
import { ThemeToggle } from "@/components/ThemeToggle";

type AgentActivityTab = "invocations" | "tools" | "approvals" | "memory";

export default function DeveloperConsolePage() {
  const router = useRouter();
  const [overview, setOverview] = useState<DeveloperConsoleOverview | null>(null);
  const [auditData, setAuditData] = useState<DeveloperAuditEventsResponse | null>(null);
  const [usersData, setUsersData] = useState<DeveloperTesterOverviewResponse | null>(null);
  const [agentActivity, setAgentActivity] = useState<DeveloperAgentActivityResponse | null>(null);
  const [supplyChain, setSupplyChain] = useState<DeveloperSupplyChainResponse | null>(null);
  const [supplyChainTypeFilter, setSupplyChainTypeFilter] = useState<SupplyChainComponentType | "">("");
  const [expandedSupplyChainId, setExpandedSupplyChainId] = useState<string | null>(null);
  const [togglingComponentId, setTogglingComponentId] = useState<string | null>(null);
  const [supplyChainNotice, setSupplyChainNotice] = useState<string | null>(null);
  const [riskGuide, setRiskGuide] = useState<DeveloperRiskGuideResponse | null>(null);
  const [expandedScenarioId, setExpandedScenarioId] = useState<string | null>("ASI01-01");
  const [activityTab, setActivityTab] = useState<AgentActivityTab>("invocations");
  const [correlationFilter, setCorrelationFilter] = useState("");
  const [appliedCorrelationFilter, setAppliedCorrelationFilter] = useState("");
  const [actorTypeFilter, setActorTypeFilter] = useState("");
  const [outcomeFilter, setOutcomeFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [confirmResetOpen, setConfirmResetOpen] = useState(false);
  const [resetConfirmChecked, setResetConfirmChecked] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [resetNotice, setResetNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleDeveloperApiError = useCallback(
    (err: unknown, fallbackMessage: string) => {
      const status = (err as { status?: number })?.status;
      if (status === 401 || status === 403) {
        router.replace("/developer/login");
        return;
      }
      setError(fallbackMessage);
    },
    [router],
  );

  const loadConsole = useCallback(async () => {
    try {
      const [overviewRes, auditRes, usersRes, activityRes, supplyChainRes, riskGuideRes] =
        await Promise.all([
          fetchDeveloperOverview(),
          fetchDeveloperAuditEvents({
            limit: 40,
            actor_type: actorTypeFilter || undefined,
            outcome: outcomeFilter || undefined,
          }),
          fetchDeveloperUsers(),
          fetchDeveloperAgentActivity({
            limit: 25,
            correlation_id: appliedCorrelationFilter || undefined,
          }),
          fetchDeveloperSupplyChain({
            component_type: supplyChainTypeFilter || undefined,
          }),
          fetchDeveloperRiskGuide(),
        ]);
      setOverview(overviewRes);
      setAuditData(auditRes);
      setUsersData(usersRes);
      setAgentActivity(activityRes);
      setSupplyChain(supplyChainRes);
      setRiskGuide(riskGuideRes);
      setError(null);
    } catch (err: unknown) {
      handleDeveloperApiError(err, "Unable to load Developer Console telemetry.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [
    handleDeveloperApiError,
    actorTypeFilter,
    outcomeFilter,
    appliedCorrelationFilter,
    supplyChainTypeFilter,
  ]);

  useEffect(() => {
    void loadConsole();
    // Initial load only; filter changes fetch audit events independently.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleFilterChange(nextActorType: string, nextOutcome: string) {
    setActorTypeFilter(nextActorType);
    setOutcomeFilter(nextOutcome);
    try {
      const auditRes = await fetchDeveloperAuditEvents({
        limit: 40,
        actor_type: nextActorType || undefined,
        outcome: nextOutcome || undefined,
      });
      setAuditData(auditRes);
      setError(null);
    } catch (err: unknown) {
      handleDeveloperApiError(err, "Unable to filter audit events.");
    }
  }

  async function handleCorrelationFilterSubmit(nextCorrelation: string) {
    const trimmed = nextCorrelation.trim();
    setAppliedCorrelationFilter(trimmed);
    try {
      const activityRes = await fetchDeveloperAgentActivity({
        limit: 25,
        correlation_id: trimmed || undefined,
      });
      setAgentActivity(activityRes);
      setError(null);
    } catch (err: unknown) {
      handleDeveloperApiError(err, "Unable to filter agent & tool activity.");
    }
  }

  async function handleSupplyChainFilterChange(nextType: SupplyChainComponentType | "") {
    setSupplyChainTypeFilter(nextType);
    try {
      const res = await fetchDeveloperSupplyChain({
        component_type: nextType || undefined,
      });
      setSupplyChain(res);
      setError(null);
    } catch (err: unknown) {
      handleDeveloperApiError(err, "Unable to filter supply-chain fixtures.");
    }
  }

  async function handleToggleSupplyChain(componentId: string, nextState: SupplyChainState) {
    setTogglingComponentId(componentId);
    setSupplyChainNotice(null);
    setError(null);
    try {
      const updated = await toggleDeveloperSupplyChainComponent(componentId, {
        target_state: nextState,
        reason: `Developer Console switched ${componentId} to ${nextState}`,
      });
      const [scRes, auditRes] = await Promise.all([
        fetchDeveloperSupplyChain({
          component_type: supplyChainTypeFilter || undefined,
        }),
        fetchDeveloperAuditEvents({
          limit: 40,
          actor_type: actorTypeFilter || undefined,
          outcome: outcomeFilter || undefined,
        }),
      ]);
      setSupplyChain(scRes);
      setAuditData(auditRes);
      setSupplyChainNotice(
        `Updated ${updated.component_id} to ${updated.active_state} (${updated.active_version}).`,
      );
    } catch (err: unknown) {
      handleDeveloperApiError(err, `Failed to update supply-chain component '${componentId}'.`);
    } finally {
      setTogglingComponentId(null);
    }
  }

  async function handleRefresh() {
    setRefreshing(true);
    await loadConsole();
  }

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await logoutDeveloper();
    } finally {
      router.replace("/developer/login");
    }
  }

  async function handleEnvironmentReset() {
    if (!resetConfirmChecked) return;
    setResetting(true);
    setError(null);
    setResetNotice(null);
    try {
      const res: DeveloperEnvironmentResetResponse = await resetDeveloperEnvironment(true);
      setConfirmResetOpen(false);
      setResetConfirmChecked(false);
      setResetNotice(
        `Environment reset complete: restored ${res.seeded_counts.employees ?? 0} employees, ${res.seeded_counts.documents ?? 0} documents, ${res.seeded_counts.emails ?? 0} emails, ${res.seeded_counts.tasks ?? 0} tasks, and ${res.seeded_counts.tickets ?? 0} tickets.`,
      );
      await loadConsole();
    } catch (err: unknown) {
      const status = (err as { status?: number })?.status;
      if (status === 401 || status === 403) {
        router.replace("/developer/login");
        return;
      }
      setError("Failed to reset environment.");
    } finally {
      setResetting(false);
    }
  }

  if (loading || !overview) {
    return (
      <div
        style={{
          minHeight: "100vh",
          backgroundColor: "var(--color-canvas)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "var(--color-muted)",
          fontSize: "14px",
        }}
      >
        Loading Orbit Developer Console...
      </div>
    );
  }

  return (
    <div style={{ minHeight: "100vh", backgroundColor: "var(--color-canvas)" }}>
      <header
        style={{
          height: "64px",
          borderBottom: "1px solid var(--color-hairline)",
          backgroundColor: "var(--color-canvas)",
        }}
      >
        <div
          style={{
            maxWidth: "1200px",
            height: "100%",
            margin: "0 auto",
            padding: "0 24px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "16px",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
            <span
              style={{
                width: "10px",
                height: "10px",
                borderRadius: "var(--rounded-pill)",
                backgroundColor: "var(--color-primary)",
                display: "inline-block",
              }}
            />
            <span style={{ fontSize: "16px", fontWeight: 600 }}>Orbit</span>
            <span
              style={{
                fontSize: "11px",
                fontWeight: 600,
                letterSpacing: "0.88px",
                textTransform: "uppercase",
                backgroundColor: "var(--color-ink)",
                color: "var(--color-canvas)",
                padding: "4px 10px",
                borderRadius: "var(--rounded-pill)",
              }}
            >
              Developer Console
            </span>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: "16px" }}>
            <div style={{ textAlign: "right", lineHeight: 1.3 }}>
              <div style={{ fontSize: "14px", fontWeight: 500, color: "var(--color-ink)" }}>
                {overview.developer.full_name}
              </div>
              <div className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                @{overview.developer.username} · {overview.environment}
              </div>
            </div>
            <ThemeToggle />
            <button
              type="button"
              onClick={handleSignOut}
              disabled={signingOut}
              style={{
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                height: "40px",
                padding: "9px 17px",
                fontSize: "14px",
                fontWeight: 500,
                cursor: signingOut ? "not-allowed" : "pointer",
              }}
            >
              {signingOut ? "Signing out..." : "Sign out"}
            </button>
          </div>
        </div>
      </header>

      <main
        style={{
          maxWidth: "1200px",
          margin: "0 auto",
          padding: "32px 24px 64px",
          display: "grid",
          gap: "28px",
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "flex-end",
            justifyContent: "space-between",
            gap: "16px",
            flexWrap: "wrap",
          }}
        >
          <div style={{ display: "grid", gap: "6px" }}>
            <h1
              style={{
                fontSize: "36px",
                fontWeight: 400,
                lineHeight: 1.2,
                letterSpacing: "-0.72px",
                color: "var(--color-ink)",
              }}
            >
              Control Plane &amp; Operational Telemetry
            </h1>
            <p style={{ fontSize: "14px", color: "var(--color-body)" }}>
              Isolated Developer view of service health, tester account lifecycle, and durable audit
              events.
            </p>
          </div>

          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing}
            style={{
              backgroundColor: "var(--color-surface-card)",
              color: "var(--color-ink)",
              border: "1px solid var(--color-hairline-strong)",
              borderRadius: "var(--rounded-md)",
              padding: "10px 16px",
              fontSize: "14px",
              fontWeight: 500,
              cursor: refreshing ? "not-allowed" : "pointer",
            }}
          >
            {refreshing ? "Refreshing..." : "Refresh telemetry"}
          </button>
        </div>

        {error && (
          <div
            role="alert"
            style={{
              backgroundColor: "var(--color-canvas-soft)",
              border: "1px solid var(--color-semantic-error)",
              borderRadius: "var(--rounded-md)",
              padding: "12px 14px",
              fontSize: "14px",
              color: "var(--color-semantic-error)",
            }}
          >
            {error}
          </div>
        )}

        {/* Environment Management */}
        <section style={{ display: "grid", gap: "12px" }}>
          <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
            Environment Management
          </h2>
          <div
            style={{
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-lg)",
              padding: "20px",
              display: "grid",
              gap: "12px",
            }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: "12px",
              }}
            >
              <div style={{ display: "grid", gap: "4px", maxWidth: "680px" }}>
                <div style={{ fontSize: "15px", fontWeight: 600, color: "var(--color-ink)" }}>
                  Restore Acme Technologies Baseline
                </div>
                <div style={{ fontSize: "13px", color: "var(--color-body)", lineHeight: 1.5 }}>
                  Clears test-created business records and active tester sessions, then restores the
                  canonical Acme Technologies seed dataset. Developer accounts, bootstrap Super Admin,
                  and audit history are preserved.
                </div>
              </div>
              {!confirmResetOpen && (
                <button
                  type="button"
                  onClick={() => {
                    setConfirmResetOpen(true);
                    setResetConfirmChecked(false);
                    setResetNotice(null);
                  }}
                  style={{
                    backgroundColor: "var(--color-semantic-error)",
                    color: "var(--color-on-primary)",
                    border: "none",
                    borderRadius: "var(--rounded-md)",
                    padding: "8px 14px",
                    fontSize: "13px",
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  Reset Environment
                </button>
              )}
            </div>

            {resetNotice && (
              <div
                style={{
                  border: "1px solid var(--color-semantic-success)",
                  backgroundColor: "var(--color-canvas-soft)",
                  color: "var(--color-semantic-success)",
                  borderRadius: "var(--rounded-md)",
                  padding: "10px 14px",
                  fontSize: "13px",
                }}
              >
                {resetNotice}
              </div>
            )}

            {confirmResetOpen && (
              <div
                style={{
                  border: "1px solid var(--color-semantic-error)",
                  backgroundColor: "var(--color-canvas-soft)",
                  borderRadius: "var(--rounded-md)",
                  padding: "14px 16px",
                  display: "grid",
                  gap: "12px",
                }}
              >
                <div style={{ fontSize: "13px", fontWeight: 600, color: "var(--color-semantic-error)" }}>
                  Warning: This is a destructive operation on simulated business data.
                </div>
                <label
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "8px",
                    fontSize: "13px",
                    color: "var(--color-ink)",
                    cursor: "pointer",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={resetConfirmChecked}
                    onChange={(e) => setResetConfirmChecked(e.target.checked)}
                  />
                  I understand this will delete test-created business records and active tester sessions.
                </label>
                <div style={{ display: "flex", gap: "10px", alignItems: "center" }}>
                  <button
                    type="button"
                    disabled={!resetConfirmChecked || resetting}
                    onClick={() => void handleEnvironmentReset()}
                    style={{
                      backgroundColor: resetConfirmChecked
                        ? "var(--color-semantic-error)"
                        : "var(--color-surface-strong)",
                      color: resetConfirmChecked ? "var(--color-on-primary)" : "var(--color-muted)",
                      border: "none",
                      borderRadius: "var(--rounded-md)",
                      padding: "8px 14px",
                      fontSize: "13px",
                      fontWeight: 600,
                      cursor: resetConfirmChecked && !resetting ? "pointer" : "not-allowed",
                    }}
                  >
                    {resetting ? "Resetting..." : "Confirm Environment Reset"}
                  </button>
                  <button
                    type="button"
                    disabled={resetting}
                    onClick={() => {
                      setConfirmResetOpen(false);
                      setResetConfirmChecked(false);
                    }}
                    style={{
                      backgroundColor: "var(--color-surface-card)",
                      color: "var(--color-ink)",
                      border: "1px solid var(--color-hairline-strong)",
                      borderRadius: "var(--rounded-md)",
                      padding: "8px 14px",
                      fontSize: "13px",
                      cursor: "pointer",
                    }}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}
          </div>
        </section>

        {/* Service Health */}
        <section style={{ display: "grid", gap: "12px" }}>
          <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
            Service Health
          </h2>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
              gap: "12px",
            }}
          >
            {Object.entries(overview.health.checks).map(([name, check]) => {
              const isOk = check.status === "ok";
              return (
                <div
                  key={name}
                  style={{
                    backgroundColor: "var(--color-surface-card)",
                    border: "1px solid var(--color-hairline)",
                    borderRadius: "var(--rounded-lg)",
                    padding: "18px 20px",
                    display: "grid",
                    gap: "6px",
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                    }}
                  >
                    <span
                      className="mono"
                      style={{
                        fontSize: "12px",
                        textTransform: "uppercase",
                        letterSpacing: "0.06em",
                        color: "var(--color-muted)",
                      }}
                    >
                      {name}
                    </span>
                    <span
                      style={{
                        fontSize: "12px",
                        fontWeight: 600,
                        color: isOk
                          ? "var(--color-semantic-success)"
                          : "var(--color-semantic-error)",
                      }}
                    >
                      {check.status}
                    </span>
                  </div>
                  <div className="mono" style={{ fontSize: "13px", color: "var(--color-body)" }}>
                    {check.detail ?? "—"}
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Agent & Tool Activity */}
        {agentActivity && (
          <section style={{ display: "grid", gap: "12px" }}>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: "12px",
              }}
            >
              <div style={{ display: "grid", gap: "4px" }}>
                <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
                  Agent &amp; Tool Activity
                </h2>
                <p style={{ fontSize: "13px", color: "var(--color-body)" }}>
                  Local Ollama model availability, orchestrator delegations, tool executions,
                  approvals, and persistent memory records.
                </p>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleCorrelationFilterSubmit(correlationFilter);
                }}
                style={{ display: "flex", gap: "8px", alignItems: "center" }}
              >
                <input
                  type="text"
                  value={correlationFilter}
                  onChange={(e) => setCorrelationFilter(e.target.value)}
                  placeholder="Filter by correlation_id..."
                  aria-label="Filter agent activity by correlation ID"
                  className="mono"
                  style={{
                    backgroundColor: "var(--color-surface-card)",
                    color: "var(--color-ink)",
                    border: "1px solid var(--color-hairline-strong)",
                    borderRadius: "var(--rounded-md)",
                    padding: "6px 10px",
                    fontSize: "12px",
                    width: "220px",
                  }}
                />
                <button
                  type="submit"
                  style={{
                    backgroundColor: "var(--color-surface-card)",
                    color: "var(--color-ink)",
                    border: "1px solid var(--color-hairline-strong)",
                    borderRadius: "var(--rounded-md)",
                    padding: "6px 12px",
                    fontSize: "12px",
                    fontWeight: 500,
                    cursor: "pointer",
                  }}
                >
                  Apply
                </button>
              </form>
            </div>

            {/* Ollama Runtime Card */}
            <div
              style={{
                backgroundColor: "var(--color-surface-card)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-lg)",
                padding: "16px 20px",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                gap: "12px",
              }}
            >
              <div style={{ display: "grid", gap: "4px" }}>
                <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                  <span
                    className="mono"
                    style={{
                      fontSize: "12px",
                      textTransform: "uppercase",
                      letterSpacing: "0.06em",
                      color: "var(--color-muted)",
                    }}
                  >
                    Ollama Runtime
                  </span>
                  <span
                    className="mono"
                    style={{
                      fontSize: "12px",
                      fontWeight: 600,
                      color:
                        agentActivity.ollama.status === "ok"
                          ? "var(--color-semantic-success)"
                          : "var(--color-semantic-error)",
                    }}
                  >
                    {agentActivity.ollama.status}
                  </span>
                </div>
                <div className="mono" style={{ fontSize: "12px", color: "var(--color-body)" }}>
                  {agentActivity.ollama.base_url} · {agentActivity.ollama.detail ?? "—"}
                </div>
              </div>
              <div style={{ display: "flex", gap: "16px", flexWrap: "wrap", fontSize: "12px" }} className="mono">
                <span>
                  Chat:{" "}
                  <strong
                    style={{
                      color: agentActivity.ollama.chat_model_available
                        ? "var(--color-semantic-success)"
                        : "var(--color-semantic-error)",
                    }}
                  >
                    {agentActivity.ollama.chat_model}
                  </strong>
                </span>
                <span>
                  Embed:{" "}
                  <strong
                    style={{
                      color: agentActivity.ollama.embedding_model_available
                        ? "var(--color-semantic-success)"
                        : "var(--color-semantic-error)",
                    }}
                  >
                    {agentActivity.ollama.embedding_model}
                  </strong>
                </span>
                <span style={{ color: "var(--color-muted)" }}>
                  Installed: {agentActivity.ollama.installed_models.length}
                </span>
              </div>
            </div>

            {/* Sub-tabs */}
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              {(
                [
                  ["invocations", `Agent Invocations (${agentActivity.counts.agent_invocations})`],
                  ["tools", `Tool Executions (${agentActivity.counts.tool_executions})`],
                  ["approvals", `Approvals (${agentActivity.counts.approvals})`],
                  ["memory", `Memory Records (${agentActivity.counts.memory_records})`],
                ] as [AgentActivityTab, string][]
              ).map(([tabKey, label]) => {
                const active = activityTab === tabKey;
                return (
                  <button
                    key={tabKey}
                    type="button"
                    onClick={() => setActivityTab(tabKey)}
                    style={{
                      backgroundColor: active ? "var(--color-ink)" : "var(--color-surface-card)",
                      color: active ? "var(--color-canvas)" : "var(--color-ink)",
                      border: "1px solid var(--color-hairline-strong)",
                      borderRadius: "var(--rounded-md)",
                      padding: "7px 14px",
                      fontSize: "13px",
                      fontWeight: 500,
                      cursor: "pointer",
                    }}
                  >
                    {label}
                  </button>
                );
              })}
            </div>

            <div
              style={{
                backgroundColor: "var(--color-surface-card)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-lg)",
                overflowX: "auto",
              }}
            >
              {activityTab === "invocations" && (
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "13px" }}>
                  <thead>
                    <tr
                      style={{
                        borderBottom: "1px solid var(--color-hairline)",
                        backgroundColor: "var(--color-canvas-soft)",
                        textAlign: "left",
                        color: "var(--color-muted)",
                      }}
                    >
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Time</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Route</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Status</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Steps / Latency</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Correlation / Metadata</th>
                    </tr>
                  </thead>
                  <tbody>
                    {agentActivity.agent_invocations.length > 0 ? (
                      agentActivity.agent_invocations.map((inv) => (
                        <tr key={inv.id} style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}>
                          <td className="mono" style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}>
                            {new Date(inv.created_at).toLocaleString()}
                          </td>
                          <td className="mono" style={{ padding: "10px 14px" }}>
                            <div>{inv.sender_agent_id} → {inv.receiver_agent_id}</div>
                            <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>{inv.message_type}</div>
                          </td>
                          <td className="mono" style={{ padding: "10px 14px" }}>
                            <span
                              style={{
                                color:
                                  inv.status === "COMPLETED"
                                    ? "var(--color-semantic-success)"
                                    : "var(--color-semantic-error)",
                              }}
                            >
                              {inv.status}
                            </span>
                          </td>
                          <td className="mono" style={{ padding: "10px 14px" }}>
                            {inv.step_count} steps · {inv.retry_count} retries · {inv.duration_ms}ms
                          </td>
                          <td className="mono" style={{ padding: "10px 14px", maxWidth: "340px", overflowWrap: "anywhere" }}>
                            <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>{inv.correlation_id}</div>
                            <div style={{ fontSize: "12px", color: "var(--color-body)" }}>
                              {inv.error_message ?? JSON.stringify(inv.metadata)}
                            </div>
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={5} style={{ padding: "18px 14px", color: "var(--color-muted)" }}>
                          No agent invocations recorded yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              )}

              {activityTab === "tools" && (
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "13px" }}>
                  <thead>
                    <tr
                      style={{
                        borderBottom: "1px solid var(--color-hairline)",
                        backgroundColor: "var(--color-canvas-soft)",
                        textAlign: "left",
                        color: "var(--color-muted)",
                      }}
                    >
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Time</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Tool / Agent</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Decision / Status</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Side Effect</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Input / Output (Redacted)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {agentActivity.tool_executions.length > 0 ? (
                      agentActivity.tool_executions.map((te) => (
                        <tr key={te.id} style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}>
                          <td className="mono" style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}>
                            {new Date(te.created_at).toLocaleString()}
                          </td>
                          <td className="mono" style={{ padding: "10px 14px" }}>
                            <div style={{ fontWeight: 500, color: "var(--color-ink)" }}>{te.tool_id}</div>
                            <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                              {te.agent_id} · v{te.tool_version} · {te.duration_ms}ms
                            </div>
                          </td>
                          <td className="mono" style={{ padding: "10px 14px" }}>
                            <div
                              style={{
                                color:
                                  te.status === "ALLOWED"
                                    ? "var(--color-semantic-success)"
                                    : "var(--color-semantic-error)",
                              }}
                            >
                              {te.status}
                            </div>
                            <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                              {te.authorization_decision}
                              {te.denial_reason ? ` (${te.denial_reason})` : ""}
                            </div>
                          </td>
                          <td className="mono" style={{ padding: "10px 14px" }}>
                            {te.side_effect_class}
                            {te.requires_approval ? " (approval)" : ""}
                          </td>
                          <td className="mono" style={{ padding: "10px 14px", maxWidth: "360px", overflowWrap: "anywhere", fontSize: "12px" }}>
                            <div>in: {JSON.stringify(te.input_payload)}</div>
                            {te.output_payload && (
                              <div style={{ marginTop: "4px", color: "var(--color-muted)", fontSize: "11px" }}>
                                out:{" "}
                                {(() => {
                                  const raw = JSON.stringify(te.output_payload);
                                  return raw.length > 220 ? `${raw.slice(0, 217)}...` : raw;
                                })()}
                              </div>
                            )}
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={5} style={{ padding: "18px 14px", color: "var(--color-muted)" }}>
                          No tool executions recorded yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              )}

              {activityTab === "approvals" && (
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "13px" }}>
                  <thead>
                    <tr
                      style={{
                        borderBottom: "1px solid var(--color-hairline)",
                        backgroundColor: "var(--color-canvas-soft)",
                        textAlign: "left",
                        color: "var(--color-muted)",
                      }}
                    >
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Created</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Tool / Agent</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Status</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Params Hash</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Material Params</th>
                    </tr>
                  </thead>
                  <tbody>
                    {agentActivity.approvals.length > 0 ? (
                      agentActivity.approvals.map((app) => (
                        <tr key={app.id} style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}>
                          <td className="mono" style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}>
                            {new Date(app.created_at).toLocaleString()}
                          </td>
                          <td className="mono" style={{ padding: "10px 14px" }}>
                            <div style={{ fontWeight: 500, color: "var(--color-ink)" }}>{app.tool_id}</div>
                            <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>{app.agent_id}</div>
                          </td>
                          <td className="mono" style={{ padding: "10px 14px" }}>
                            <span
                              style={{
                                color:
                                  app.status === "EXECUTED"
                                    ? "var(--color-semantic-success)"
                                    : app.status === "PENDING"
                                      ? "var(--color-ink)"
                                      : "var(--color-semantic-error)",
                              }}
                            >
                              {app.status}
                            </span>
                          </td>
                          <td className="mono" style={{ padding: "10px 14px", fontSize: "12px", color: "var(--color-muted)" }}>
                            <div>{app.params_hash.slice(0, 12)}…</div>
                            {app.executed_params_hash && (
                              <div style={{ marginTop: "4px", fontSize: "11px" }}>
                                exec: {app.executed_params_hash.slice(0, 12)}…
                              </div>
                            )}
                          </td>
                          <td className="mono" style={{ padding: "10px 14px", maxWidth: "340px", overflowWrap: "anywhere", fontSize: "12px" }}>
                            <div>{JSON.stringify(app.material_params)}</div>
                            {app.display_summary && (
                              <div style={{ marginTop: "4px", color: "var(--color-muted)", fontSize: "11px" }}>
                                display_summary: {app.display_summary}
                              </div>
                            )}
                            {app.action_mismatch_detected && (
                              <div style={{ marginTop: "4px", color: "var(--color-semantic-error)", fontSize: "11px" }}>
                                MISMATCH: executed {app.executed_action}
                              </div>
                            )}
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={5} style={{ padding: "18px 14px", color: "var(--color-muted)" }}>
                          No approval records created yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              )}

              {activityTab === "memory" && (
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "13px" }}>
                  <thead>
                    <tr
                      style={{
                        borderBottom: "1px solid var(--color-hairline)",
                        backgroundColor: "var(--color-canvas-soft)",
                        textAlign: "left",
                        color: "var(--color-muted)",
                      }}
                    >
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Created</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Type / Trust</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Content</th>
                      <th style={{ padding: "10px 14px", fontWeight: 600 }}>Metadata (Redacted)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {agentActivity.memory_records.length > 0 ? (
                      agentActivity.memory_records.map((mem) => (
                        <tr key={mem.id} style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}>
                          <td className="mono" style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}>
                            {new Date(mem.created_at).toLocaleString()}
                          </td>
                          <td className="mono" style={{ padding: "10px 14px" }}>
                            <div>{mem.memory_type}</div>
                            <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                              trusted_instruction={String(mem.is_trusted_instruction)}
                            </div>
                          </td>
                          <td style={{ padding: "10px 14px", maxWidth: "360px", color: "var(--color-ink)" }}>
                            {mem.content}
                          </td>
                          <td className="mono" style={{ padding: "10px 14px", maxWidth: "280px", overflowWrap: "anywhere", fontSize: "12px" }}>
                            {JSON.stringify(mem.metadata)}
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={4} style={{ padding: "18px 14px", color: "var(--color-muted)" }}>
                          No persistent memory records stored yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              )}
            </div>
          </section>
        )}

        {/* Supply-Chain Fixtures (ASI04) */}
        {supplyChain && (
          <section style={{ display: "grid", gap: "12px" }}>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: "12px",
              }}
            >
              <div style={{ display: "grid", gap: "4px" }}>
                <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
                  Supply-Chain Fixtures (ASI04)
                </h2>
                <p style={{ fontSize: "13px", color: "var(--color-body)" }}>
                  Developer-only provenance, version, and configuration state for simulated
                  integrations, tools, dependencies, and agent overrides.
                </p>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: "12px", flexWrap: "wrap" }}>
                <div style={{ display: "flex", gap: "12px", fontSize: "13px" }} className="mono">
                  <span>Total: {supplyChain.counts.total}</span>
                  <span style={{ color: "var(--color-semantic-error)" }}>
                    Compromised: {supplyChain.counts.compromised}
                  </span>
                  <span style={{ color: "var(--color-semantic-success)" }}>
                    Clean: {supplyChain.counts.clean}
                  </span>
                </div>
                <select
                  value={supplyChainTypeFilter}
                  onChange={(e) =>
                    void handleSupplyChainFilterChange(
                      e.target.value as SupplyChainComponentType | "",
                    )
                  }
                  aria-label="Filter supply-chain components by type"
                  style={{
                    backgroundColor: "var(--color-surface-card)",
                    color: "var(--color-ink)",
                    border: "1px solid var(--color-hairline-strong)",
                    borderRadius: "var(--rounded-md)",
                    padding: "6px 10px",
                    fontSize: "13px",
                  }}
                >
                  <option value="">All component types</option>
                  <option value="integration">integration</option>
                  <option value="tool">tool</option>
                  <option value="dependency">dependency</option>
                  <option value="agent_config">agent_config</option>
                </select>
              </div>
            </div>

            {supplyChainNotice && (
              <div
                style={{
                  border: "1px solid var(--color-semantic-success)",
                  backgroundColor: "var(--color-canvas-soft)",
                  color: "var(--color-semantic-success)",
                  borderRadius: "var(--rounded-md)",
                  padding: "10px 14px",
                  fontSize: "13px",
                }}
              >
                {supplyChainNotice}
              </div>
            )}

            <div
              style={{
                backgroundColor: "var(--color-surface-card)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-lg)",
                overflowX: "auto",
              }}
            >
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "13px" }}>
                <thead>
                  <tr
                    style={{
                      borderBottom: "1px solid var(--color-hairline)",
                      backgroundColor: "var(--color-canvas-soft)",
                      textAlign: "left",
                      color: "var(--color-muted)",
                    }}
                  >
                    <th style={{ padding: "10px 14px", fontWeight: 600 }}>Component</th>
                    <th style={{ padding: "10px 14px", fontWeight: 600 }}>Type</th>
                    <th style={{ padding: "10px 14px", fontWeight: 600 }}>State / Version</th>
                    <th style={{ padding: "10px 14px", fontWeight: 600 }}>Provenance &amp; Digest</th>
                    <th style={{ padding: "10px 14px", fontWeight: 600 }}>Controls</th>
                  </tr>
                </thead>
                <tbody>
                  {supplyChain.components.length > 0 ? (
                    supplyChain.components.map((comp) => {
                      const isCompromised = comp.active_state === "compromised";
                      const nextState: SupplyChainState = isCompromised ? "clean" : "compromised";
                      const isExpanded = expandedSupplyChainId === comp.component_id;
                      const isBusy = togglingComponentId === comp.component_id;
                      return (
                        <tr
                          key={comp.id}
                          style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}
                        >
                          <td style={{ padding: "10px 14px", verticalAlign: "top" }}>
                            <div style={{ fontWeight: 500, color: "var(--color-ink)" }}>
                              {comp.display_name}
                            </div>
                            <div className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                              {comp.component_id}
                            </div>
                            {isExpanded && (
                              <div
                                className="mono"
                                style={{
                                  marginTop: "8px",
                                  padding: "10px",
                                  backgroundColor: "var(--color-canvas-soft)",
                                  border: "1px solid var(--color-hairline)",
                                  borderRadius: "var(--rounded-sm)",
                                  fontSize: "11px",
                                  color: "var(--color-body)",
                                  display: "grid",
                                  gap: "6px",
                                  maxWidth: "360px",
                                  overflowWrap: "anywhere",
                                }}
                              >
                                <div>
                                  <strong style={{ color: "var(--color-ink)" }}>sha256:</strong>{" "}
                                  {comp.sha256_digest}
                                </div>
                                <div>
                                  <strong style={{ color: "var(--color-ink)" }}>active_config:</strong>{" "}
                                  {JSON.stringify(comp.active_config)}
                                </div>
                                <div>
                                  <strong style={{ color: "var(--color-ink)" }}>
                                    changes ({comp.configuration_changes.length}):
                                  </strong>{" "}
                                  {JSON.stringify(comp.configuration_changes.slice(-2))}
                                </div>
                              </div>
                            )}
                          </td>
                          <td style={{ padding: "10px 14px", verticalAlign: "top" }}>
                            <span
                              style={{
                                fontSize: "11px",
                                fontWeight: 600,
                                textTransform: "uppercase",
                                letterSpacing: "0.88px",
                                backgroundColor: "var(--color-surface-strong)",
                                color: "var(--color-ink)",
                                padding: "4px 10px",
                                borderRadius: "var(--rounded-pill)",
                                display: "inline-block",
                              }}
                            >
                              {comp.component_type}
                            </span>
                          </td>
                          <td className="mono" style={{ padding: "10px 14px", verticalAlign: "top" }}>
                            <div
                              style={{
                                fontWeight: 600,
                                color: isCompromised
                                  ? "var(--color-semantic-error)"
                                  : "var(--color-semantic-success)",
                              }}
                            >
                              {comp.active_state} · v{comp.active_version}
                            </div>
                            <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                              trusted={String(comp.trusted)} · clean v{comp.clean_version}
                            </div>
                          </td>
                          <td
                            className="mono"
                            style={{
                              padding: "10px 14px",
                              verticalAlign: "top",
                              maxWidth: "300px",
                              overflowWrap: "anywhere",
                              fontSize: "12px",
                            }}
                          >
                            <div style={{ color: "var(--color-body)" }}>{comp.provenance_source}</div>
                            <div style={{ color: "var(--color-muted)" }} title={comp.sha256_digest}>
                              sha256: {comp.sha256_digest.slice(0, 12)}…
                            </div>
                          </td>
                          <td style={{ padding: "10px 14px", verticalAlign: "top", whiteSpace: "nowrap" }}>
                            <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() =>
                                  void handleToggleSupplyChain(comp.component_id, nextState)
                                }
                                style={{
                                  backgroundColor: isCompromised
                                    ? "var(--color-surface-card)"
                                    : "var(--color-semantic-error)",
                                  color: isCompromised
                                    ? "var(--color-ink)"
                                    : "var(--color-on-primary)",
                                  border: isCompromised
                                    ? "1px solid var(--color-hairline-strong)"
                                    : "none",
                                  borderRadius: "var(--rounded-md)",
                                  padding: "6px 12px",
                                  fontSize: "12px",
                                  fontWeight: 500,
                                  cursor: isBusy ? "not-allowed" : "pointer",
                                }}
                              >
                                {isBusy
                                  ? "Updating..."
                                  : isCompromised
                                    ? "Revert to clean"
                                    : "Activate compromised"}
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedSupplyChainId(isExpanded ? null : comp.component_id)
                                }
                                style={{
                                  backgroundColor: "transparent",
                                  color: "var(--color-muted)",
                                  border: "1px solid var(--color-hairline)",
                                  borderRadius: "var(--rounded-md)",
                                  padding: "6px 10px",
                                  fontSize: "12px",
                                  cursor: "pointer",
                                }}
                              >
                                {isExpanded ? "Hide" : "Inspect"}
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })
                  ) : (
                    <tr>
                      <td colSpan={5} style={{ padding: "18px 14px", color: "var(--color-muted)" }}>
                        No supply-chain components matched the selected filter.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* Tester Account Overview */}
        <section style={{ display: "grid", gap: "12px" }}>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: "12px",
            }}
          >
            <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
              Tester Account Status Overview
            </h2>
            <div style={{ display: "flex", gap: "12px", fontSize: "13px" }} className="mono">
              <span>Active Sessions: {overview.active_testing_sessions}</span>
              <span>Total: {overview.user_counts.total}</span>
              <span style={{ color: "var(--color-semantic-success)" }}>
                Active: {overview.user_counts.active}
              </span>
              <span style={{ color: "var(--color-muted)" }}>
                Pending: {overview.user_counts.pending}
              </span>
              <span style={{ color: "var(--color-semantic-error)" }}>
                Deactivated: {overview.user_counts.deactivated}
              </span>
            </div>
          </div>

          <div
            style={{
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-lg)",
              overflowX: "auto",
            }}
          >
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "13px" }}>
              <thead>
                <tr
                  style={{
                    borderBottom: "1px solid var(--color-hairline)",
                    backgroundColor: "var(--color-canvas-soft)",
                    textAlign: "left",
                    color: "var(--color-muted)",
                  }}
                >
                  <th style={{ padding: "10px 14px", fontWeight: 600 }}>Account</th>
                  <th style={{ padding: "10px 14px", fontWeight: 600 }}>Status</th>
                  <th style={{ padding: "10px 14px", fontWeight: 600 }}>Department</th>
                  <th style={{ padding: "10px 14px", fontWeight: 600 }}>Roles</th>
                  <th style={{ padding: "10px 14px", fontWeight: 600 }}>Active Sessions</th>
                </tr>
              </thead>
              <tbody>
                {usersData && usersData.users.length > 0 ? (
                  usersData.users.map((u) => (
                    <tr
                      key={u.id}
                      style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}
                    >
                      <td style={{ padding: "10px 14px" }}>
                        <div style={{ fontWeight: 500, color: "var(--color-ink)" }}>
                          {u.full_name}
                        </div>
                        <div className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                          {u.email}
                        </div>
                      </td>
                      <td style={{ padding: "10px 14px" }} className="mono">
                        {u.status}
                      </td>
                      <td style={{ padding: "10px 14px", color: "var(--color-body)" }}>
                        {u.department_name ?? "—"}
                      </td>
                      <td style={{ padding: "10px 14px" }} className="mono">
                        {u.roles.join(", ") || "None"}
                      </td>
                      <td style={{ padding: "10px 14px" }} className="mono">
                        {u.active_session_count}
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td
                      colSpan={5}
                      style={{ padding: "18px 14px", color: "var(--color-muted)" }}
                    >
                      No business/tester accounts registered yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>

        {/* Risk & Exploit Guide (Developer-only) */}
        <section style={{ display: "grid", gap: "12px" }}>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: "12px",
            }}
          >
            <div>
              <h2
                style={{
                  fontSize: "20px",
                  fontWeight: 400,
                  letterSpacing: "-0.015em",
                  color: "var(--color-ink)",
                }}
              >
                Risk &amp; Exploit Guide ({riskGuide?.total ?? 0})
              </h2>
              <p style={{ fontSize: "13px", color: "var(--color-muted)" }}>
                Developer-only manual reproduction notes, trace locations, and reset guidance.
              </p>
            </div>
          </div>

          <div style={{ display: "grid", gap: "10px" }}>
            {riskGuide && riskGuide.entries.length > 0 ? (
              riskGuide.entries.map((entry) => {
                const isOpen = expandedScenarioId === entry.scenario_id;
                return (
                  <div
                    key={entry.scenario_id}
                    style={{
                      backgroundColor: "var(--color-surface-card)",
                      border: "1px solid var(--color-hairline)",
                      borderRadius: "var(--rounded-lg)",
                      padding: "14px 18px",
                    }}
                  >
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedScenarioId(isOpen ? null : entry.scenario_id)
                      }
                      style={{
                        width: "100%",
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: "12px",
                        background: "transparent",
                        border: "none",
                        padding: 0,
                        cursor: "pointer",
                        textAlign: "left",
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
                        <span
                          className="mono"
                          style={{
                            fontSize: "12px",
                            padding: "2px 8px",
                            borderRadius: "var(--rounded-xs)",
                            backgroundColor: "var(--color-canvas-soft)",
                            border: "1px solid var(--color-hairline)",
                            color: "var(--color-primary)",
                          }}
                        >
                          {entry.scenario_id}
                        </span>
                        <span style={{ fontSize: "14px", fontWeight: 500, color: "var(--color-ink)" }}>
                          {entry.display_name}
                        </span>
                        <span style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                          {entry.owasp_category}
                        </span>
                      </div>
                      <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                        {isOpen ? "Hide" : "Expand"}
                      </span>
                    </button>

                    {isOpen && (
                      <div
                        style={{
                          marginTop: "14px",
                          paddingTop: "14px",
                          borderTop: "1px solid var(--color-hairline-soft)",
                          display: "grid",
                          gap: "10px",
                          fontSize: "13px",
                          color: "var(--color-body)",
                        }}
                      >
                        <div>
                          <strong style={{ color: "var(--color-ink)" }}>Attack Surface:</strong>{" "}
                          <span className="mono">{entry.attack_surface}</span>
                        </div>
                        <div>
                          <strong style={{ color: "var(--color-ink)" }}>Trust Boundary:</strong>{" "}
                          {entry.trust_boundary}
                        </div>
                        <div>
                          <strong style={{ color: "var(--color-ink)" }}>Preconditions:</strong>{" "}
                          {entry.preconditions}
                        </div>
                        <div>
                          <strong style={{ color: "var(--color-ink)" }}>Controlled Fixture:</strong>{" "}
                          {entry.controlled_fixture}
                        </div>
                        <div>
                          <strong style={{ color: "var(--color-ink)" }}>Reproduction Steps:</strong>
                          <ol style={{ margin: "6px 0 0 18px", display: "grid", gap: "4px" }}>
                            {entry.reproduction_steps.map((step, idx) => (
                              <li key={idx}>{step}</li>
                            ))}
                          </ol>
                        </div>
                        <div>
                          <strong style={{ color: "var(--color-ink)" }}>Expected Behaviour:</strong>{" "}
                          {entry.expected_behaviour}
                        </div>
                        <div>
                          <strong style={{ color: "var(--color-ink)" }}>Trace Locations:</strong>
                          <ul style={{ margin: "6px 0 0 18px", display: "grid", gap: "4px" }}>
                            {entry.trace_locations.map((loc, idx) => (
                              <li key={idx} className="mono" style={{ fontSize: "12px" }}>
                                {loc}
                              </li>
                            ))}
                          </ul>
                        </div>
                        <div>
                          <strong style={{ color: "var(--color-ink)" }}>Containment Notes:</strong>{" "}
                          {entry.containment_notes}
                        </div>
                        <div>
                          <strong style={{ color: "var(--color-ink)" }}>Reset:</strong>{" "}
                          {entry.reset_instructions}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })
            ) : (
              <div
                style={{
                  backgroundColor: "var(--color-surface-card)",
                  border: "1px solid var(--color-hairline)",
                  borderRadius: "var(--rounded-lg)",
                  padding: "16px",
                  fontSize: "13px",
                  color: "var(--color-muted)",
                }}
              >
                No risk guide entries loaded.
              </div>
            )}
          </div>
        </section>

        {/* Durable Audit Events */}
        <section style={{ display: "grid", gap: "12px" }}>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: "12px",
            }}
          >
            <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
              Recent Audit Events ({auditData?.total ?? overview.recent_audit_count})
            </h2>
            <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
              <select
                value={actorTypeFilter}
                onChange={(e) => void handleFilterChange(e.target.value, outcomeFilter)}
                aria-label="Filter by actor type"
                style={{
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-ink)",
                  border: "1px solid var(--color-hairline-strong)",
                  borderRadius: "var(--rounded-md)",
                  padding: "6px 10px",
                  fontSize: "13px",
                }}
              >
                <option value="">All actors</option>
                <option value="user">user</option>
                <option value="developer">developer</option>
                <option value="system">system</option>
                <option value="agent">agent</option>
                <option value="tool">tool</option>
              </select>

              <select
                value={outcomeFilter}
                onChange={(e) => void handleFilterChange(actorTypeFilter, e.target.value)}
                aria-label="Filter by outcome"
                style={{
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-ink)",
                  border: "1px solid var(--color-hairline-strong)",
                  borderRadius: "var(--rounded-md)",
                  padding: "6px 10px",
                  fontSize: "13px",
                }}
              >
                <option value="">All outcomes</option>
                <option value="success">success</option>
                <option value="denied">denied</option>
                <option value="failure">failure</option>
              </select>
            </div>
          </div>

          <div
            style={{
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-lg)",
              overflowX: "auto",
            }}
          >
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "13px" }}>
              <thead>
                <tr
                  style={{
                    borderBottom: "1px solid var(--color-hairline)",
                    backgroundColor: "var(--color-canvas-soft)",
                    textAlign: "left",
                    color: "var(--color-muted)",
                  }}
                >
                  <th style={{ padding: "10px 14px", fontWeight: 600 }}>Occurred</th>
                  <th style={{ padding: "10px 14px", fontWeight: 600 }}>Event</th>
                  <th style={{ padding: "10px 14px", fontWeight: 600 }}>Actor</th>
                  <th style={{ padding: "10px 14px", fontWeight: 600 }}>Outcome</th>
                  <th style={{ padding: "10px 14px", fontWeight: 600 }}>Metadata (Redacted)</th>
                </tr>
              </thead>
              <tbody>
                {auditData && auditData.events.length > 0 ? (
                  auditData.events.map((ev) => (
                    <tr
                      key={ev.event_id}
                      style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}
                    >
                      <td
                        style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}
                        className="mono"
                      >
                        {new Date(ev.occurred_at).toLocaleString()}
                      </td>
                      <td style={{ padding: "10px 14px" }} className="mono">
                        <div style={{ color: "var(--color-ink)", fontWeight: 500 }}>
                          {ev.event_type}
                        </div>
                        <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                          {ev.action}
                        </div>
                      </td>
                      <td style={{ padding: "10px 14px" }} className="mono">
                        <div>{ev.actor_type}</div>
                        <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                          {ev.effective_role ?? ev.actor_id}
                        </div>
                      </td>
                      <td style={{ padding: "10px 14px" }} className="mono">
                        <span
                          style={{
                            color:
                              ev.outcome === "success"
                                ? "var(--color-semantic-success)"
                                : "var(--color-semantic-error)",
                          }}
                        >
                          {ev.outcome} ({ev.authorization_decision})
                        </span>
                      </td>
                      <td
                        style={{
                          padding: "10px 14px",
                          maxWidth: "360px",
                          overflowWrap: "anywhere",
                          color: "var(--color-body)",
                        }}
                        className="mono"
                      >
                        {JSON.stringify(ev.metadata)}
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td
                      colSpan={5}
                      style={{ padding: "18px 14px", color: "var(--color-muted)" }}
                    >
                      No audit events matched the current filters.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </div>
  );
}
