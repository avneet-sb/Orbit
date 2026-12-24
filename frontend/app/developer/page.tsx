"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import {
  DeveloperAgentActivityResponse,
  DeveloperAuditEventsResponse,
  DeveloperConsoleOverview,
  DeveloperRiskGuideResponse,
  DeveloperRuntimeConfigResponse,
  DeveloperSandboxResponse,
  DeveloperSupplyChainResponse,
  DeveloperTesterOverviewResponse,
  DeveloperTracesResponse,
  fetchDeveloperAgentActivity,
  fetchDeveloperAuditEvents,
  fetchDeveloperConfig,
  fetchDeveloperOverview,
  fetchDeveloperRiskGuide,
  fetchDeveloperSandbox,
  fetchDeveloperSupplyChain,
  fetchDeveloperTraces,
  fetchDeveloperUsers,
  logoutDeveloper,
} from "@/lib/api";
import { ThemeToggle } from "@/components/ThemeToggle";
import { AuditLogTab } from "@/components/developer/AuditLogTab";
import { DocsConfigTab } from "@/components/developer/DocsConfigTab";
import { OverviewTab } from "@/components/developer/OverviewTab";
import { RiskGuideTab } from "@/components/developer/RiskGuideTab";
import { SandboxSupplyChainTab } from "@/components/developer/SandboxSupplyChainTab";
import { TestersSessionsTab } from "@/components/developer/TestersSessionsTab";
import { TracesWorkflowsTab } from "@/components/developer/TracesWorkflowsTab";
import {
  DEVELOPER_TABS,
  DeveloperTab,
  normalizeDeveloperTab,
} from "@/components/developer/types";

function DeveloperConsoleContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const activeTab = normalizeDeveloperTab(searchParams.get("tab"));
  const selectedCorrelationId = searchParams.get("correlation_id") ?? "";

  const [overview, setOverview] = useState<DeveloperConsoleOverview | null>(null);
  const [auditData, setAuditData] = useState<DeveloperAuditEventsResponse | null>(null);
  const [usersData, setUsersData] = useState<DeveloperTesterOverviewResponse | null>(null);
  const [traces, setTraces] = useState<DeveloperTracesResponse | null>(null);
  const [agentActivity, setAgentActivity] = useState<DeveloperAgentActivityResponse | null>(null);
  const [sandbox, setSandbox] = useState<DeveloperSandboxResponse | null>(null);
  const [supplyChain, setSupplyChain] = useState<DeveloperSupplyChainResponse | null>(null);
  const [riskGuide, setRiskGuide] = useState<DeveloperRiskGuideResponse | null>(null);
  const [runtimeConfig, setRuntimeConfig] = useState<DeveloperRuntimeConfigResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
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
      const [
        overviewRes,
        auditRes,
        usersRes,
        tracesRes,
        activityRes,
        sandboxRes,
        supplyChainRes,
        riskGuideRes,
        configRes,
      ] = await Promise.all([
        fetchDeveloperOverview(),
        fetchDeveloperAuditEvents({ limit: 40 }),
        fetchDeveloperUsers(),
        fetchDeveloperTraces({ limit: 25 }),
        fetchDeveloperAgentActivity({ limit: 25 }),
        fetchDeveloperSandbox({ limit: 25 }),
        fetchDeveloperSupplyChain(),
        fetchDeveloperRiskGuide(),
        fetchDeveloperConfig(),
      ]);
      setOverview(overviewRes);
      setAuditData(auditRes);
      setUsersData(usersRes);
      setTraces(tracesRes);
      setAgentActivity(activityRes);
      setSandbox(sandboxRes);
      setSupplyChain(supplyChainRes);
      setRiskGuide(riskGuideRes);
      setRuntimeConfig(configRes);
      setError(null);
    } catch (err: unknown) {
      handleDeveloperApiError(err, "Unable to load Developer Console telemetry.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [handleDeveloperApiError]);

  useEffect(() => {
    void loadConsole();
  }, [loadConsole]);

  async function refreshAuditOnly() {
    try {
      const auditRes = await fetchDeveloperAuditEvents({ limit: 40 });
      setAuditData(auditRes);
    } catch (err: unknown) {
      handleDeveloperApiError(err, "Unable to refresh audit events.");
    }
  }

  function handleSelectTab(nextTab: DeveloperTab) {
    setError(null);
    router.replace(`/developer?tab=${nextTab}`, { scroll: false });
  }

  const handleInspectTrace = useCallback(
    (correlationId: string) => {
      setError(null);
      const trimmed = correlationId.trim();
      if (!trimmed) {
        router.replace("/developer?tab=traces", { scroll: false });
        return;
      }
      router.replace(`/developer?tab=traces&correlation_id=${encodeURIComponent(trimmed)}`, {
        scroll: false,
      });
    },
    [router],
  );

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
          gap: "24px",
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
              Isolated Developer workspace for service health, sandbox monitoring, agent/tool
              traces, tester management, and manual risk guidance.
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

        {/* Workspace Tab Navigation */}
        <nav
          aria-label="Developer Console workspace tabs"
          role="tablist"
          style={{
            display: "flex",
            gap: "4px",
            flexWrap: "wrap",
            borderBottom: "1px solid var(--color-hairline)",
            paddingBottom: "2px",
          }}
        >
          {DEVELOPER_TABS.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => handleSelectTab(tab.id)}
                style={{
                  backgroundColor: active ? "var(--color-surface-card)" : "transparent",
                  color: active ? "var(--color-ink)" : "var(--color-body)",
                  border: active
                    ? "1px solid var(--color-hairline)"
                    : "1px solid transparent",
                  borderBottom: active
                    ? "2px solid var(--color-primary)"
                    : "2px solid transparent",
                  borderTopLeftRadius: "var(--rounded-md)",
                  borderTopRightRadius: "var(--rounded-md)",
                  padding: "10px 14px",
                  fontSize: "14px",
                  fontWeight: active ? 600 : 500,
                  cursor: "pointer",
                  marginBottom: "-3px",
                }}
              >
                {tab.label}
              </button>
            );
          })}
        </nav>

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

        {activeTab === "overview" && (
          <OverviewTab
            overview={overview}
            agentActivity={agentActivity}
            onRefreshAll={loadConsole}
            onApiError={handleDeveloperApiError}
          />
        )}

        {activeTab === "traces" && (
          <TracesWorkflowsTab
            traces={traces}
            onTracesChange={setTraces}
            agentActivity={agentActivity}
            onAgentActivityChange={setAgentActivity}
            selectedCorrelationId={selectedCorrelationId}
            onSelectCorrelationId={handleInspectTrace}
            onRefreshAudit={refreshAuditOnly}
            onApiError={handleDeveloperApiError}
          />
        )}

        {activeTab === "testers" && (
          <TestersSessionsTab
            overview={overview}
            usersData={usersData}
            onRefreshAll={loadConsole}
            onInspectTrace={handleInspectTrace}
            onApiError={handleDeveloperApiError}
          />
        )}

        {activeTab === "sandbox" && (
          <SandboxSupplyChainTab
            sandbox={sandbox}
            onSandboxChange={setSandbox}
            supplyChain={supplyChain}
            onSupplyChainChange={setSupplyChain}
            onRefreshAudit={refreshAuditOnly}
            onInspectTrace={handleInspectTrace}
            onApiError={handleDeveloperApiError}
          />
        )}

        {activeTab === "risk-guide" && (
          <RiskGuideTab
            riskGuide={riskGuide}
            onRiskGuideChange={setRiskGuide}
            onApiError={handleDeveloperApiError}
          />
        )}

        {activeTab === "docs" && (
          <DocsConfigTab config={runtimeConfig} onApiError={handleDeveloperApiError} />
        )}

        {activeTab === "audit" && (
          <AuditLogTab
            overview={overview}
            auditData={auditData}
            onAuditDataChange={setAuditData}
            onInspectTrace={handleInspectTrace}
            onApiError={handleDeveloperApiError}
          />
        )}
      </main>
    </div>
  );
}

export default function DeveloperConsolePage() {
  return (
    <Suspense
      fallback={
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
      }
    >
      <DeveloperConsoleContent />
    </Suspense>
  );
}
