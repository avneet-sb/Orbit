"use client";

import { useState } from "react";
import {
  DeveloperSandboxResponse,
  DeveloperSupplyChainResponse,
  SupplyChainComponentType,
  SupplyChainState,
  fetchDeveloperSandbox,
  fetchDeveloperSupplyChain,
  pruneDeveloperSandbox,
  toggleDeveloperSupplyChainComponent,
} from "@/lib/api";

interface SandboxSupplyChainTabProps {
  sandbox: DeveloperSandboxResponse | null;
  onSandboxChange: (next: DeveloperSandboxResponse) => void;
  supplyChain: DeveloperSupplyChainResponse | null;
  onSupplyChainChange: (next: DeveloperSupplyChainResponse) => void;
  onRefreshAudit: () => Promise<void>;
  onInspectTrace: (correlationId: string) => void;
  onApiError: (err: unknown, fallbackMessage: string) => void;
}

export function SandboxSupplyChainTab({
  sandbox,
  onSandboxChange,
  supplyChain,
  onSupplyChainChange,
  onRefreshAudit,
  onInspectTrace,
  onApiError,
}: SandboxSupplyChainTabProps) {
  const [scenarioModeFilter, setScenarioModeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [correlationInput, setCorrelationInput] = useState("");
  const [appliedCorrelation, setAppliedCorrelation] = useState("");
  const [expandedJobId, setExpandedJobId] = useState<string | null>(null);
  const [confirmPruneOpen, setConfirmPruneOpen] = useState(false);
  const [pruneConfirmChecked, setPruneConfirmChecked] = useState(false);
  const [pruning, setPruning] = useState(false);
  const [pruneNotice, setPruneNotice] = useState<string | null>(null);

  const [supplyChainTypeFilter, setSupplyChainTypeFilter] = useState<
    SupplyChainComponentType | ""
  >("");
  const [expandedSupplyChainId, setExpandedSupplyChainId] = useState<string | null>(null);
  const [togglingComponentId, setTogglingComponentId] = useState<string | null>(null);
  const [supplyChainNotice, setSupplyChainNotice] = useState<string | null>(null);

  async function applySandboxFilters(next: {
    scenario_mode?: string;
    status?: string;
    correlation_id?: string;
  }) {
    try {
      const res = await fetchDeveloperSandbox({
        limit: 25,
        scenario_mode: next.scenario_mode || undefined,
        status: next.status || undefined,
        correlation_id: next.correlation_id || undefined,
      });
      onSandboxChange(res);
    } catch (err: unknown) {
      onApiError(err, "Unable to load sandbox telemetry.");
    }
  }

  async function handlePruneContainers() {
    if (!pruneConfirmChecked) return;
    setPruning(true);
    setPruneNotice(null);
    try {
      const res = await pruneDeveloperSandbox(true);
      setConfirmPruneOpen(false);
      setPruneConfirmChecked(false);
      if (res.status === "ok") {
        setPruneNotice(
          `Pruned ${res.pruned_count} orphaned sandbox container(s)${
            res.pruned_containers.length > 0 ? `: ${res.pruned_containers.join(", ")}` : "."
          }`,
        );
      } else {
        setPruneNotice(`Sandbox prune status: ${res.status} (${res.error ?? "unavailable"}).`);
      }
      await Promise.all([
        applySandboxFilters({
          scenario_mode: scenarioModeFilter,
          status: statusFilter,
          correlation_id: appliedCorrelation,
        }),
        onRefreshAudit(),
      ]);
    } catch (err: unknown) {
      onApiError(err, "Failed to prune orphaned sandbox containers.");
    } finally {
      setPruning(false);
    }
  }

  async function handleSupplyChainFilterChange(nextType: SupplyChainComponentType | "") {
    setSupplyChainTypeFilter(nextType);
    try {
      const res = await fetchDeveloperSupplyChain({
        component_type: nextType || undefined,
      });
      onSupplyChainChange(res);
    } catch (err: unknown) {
      onApiError(err, "Unable to filter supply-chain fixtures.");
    }
  }

  async function handleToggleSupplyChain(componentId: string, nextState: SupplyChainState) {
    setTogglingComponentId(componentId);
    setSupplyChainNotice(null);
    try {
      const updated = await toggleDeveloperSupplyChainComponent(componentId, {
        target_state: nextState,
        reason: `Developer Console switched ${componentId} to ${nextState}`,
      });
      const [scRes] = await Promise.all([
        fetchDeveloperSupplyChain({
          component_type: supplyChainTypeFilter || undefined,
        }),
        onRefreshAudit(),
      ]);
      onSupplyChainChange(scRes);
      setSupplyChainNotice(
        `Updated ${updated.component_id} to ${updated.active_state} (${updated.active_version}).`,
      );
    } catch (err: unknown) {
      onApiError(err, `Failed to update supply-chain component '${componentId}'.`);
    } finally {
      setTogglingComponentId(null);
    }
  }

  const health = sandbox?.health;
  const isHealthy = health?.status === "healthy";

  return (
    <div style={{ display: "grid", gap: "28px" }}>
      {/* SandboxManager Live Health & Pruning */}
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
              Sandbox Runtime &amp; Isolation Health (ASI05)
            </h2>
            <p style={{ fontSize: "13px", color: "var(--color-body)" }}>
              Live status of <code className="mono">orbit-sandbox-manager</code>, disposable
              container readiness, and audited orphan container cleanup.
            </p>
          </div>
          {!confirmPruneOpen && (
            <button
              type="button"
              onClick={() => {
                setConfirmPruneOpen(true);
                setPruneConfirmChecked(false);
                setPruneNotice(null);
              }}
              style={{
                backgroundColor: "var(--color-primary)",
                color: "var(--color-on-primary)",
                border: "none",
                borderRadius: "var(--rounded-md)",
                height: "40px",
                padding: "10px 18px",
                fontSize: "14px",
                fontWeight: 500,
                cursor: "pointer",
              }}
            >
              Prune Orphan Containers
            </button>
          )}
        </div>

        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "20px",
            display: "grid",
            gap: "14px",
          }}
        >
          {health ? (
            <>
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
                  gap: "12px",
                }}
              >
                <div>
                  <div style={{ fontSize: "11px", color: "var(--color-muted)", textTransform: "uppercase", letterSpacing: "0.88px", fontWeight: 600 }}>
                    Status
                  </div>
                  <div
                    className="mono"
                    style={{
                      marginTop: "4px",
                      fontSize: "14px",
                      fontWeight: 600,
                      color: isHealthy ? "var(--color-semantic-success)" : "var(--color-semantic-error)",
                    }}
                  >
                    {health.status}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "11px", color: "var(--color-muted)", textTransform: "uppercase", letterSpacing: "0.88px", fontWeight: 600 }}>
                    Configured / Reachable
                  </div>
                  <div className="mono" style={{ marginTop: "4px", fontSize: "13px", color: "var(--color-ink)" }}>
                    {String(health.configured)} / {String(health.reachable)}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "11px", color: "var(--color-muted)", textTransform: "uppercase", letterSpacing: "0.88px", fontWeight: 600 }}>
                    Docker / Image Ready
                  </div>
                  <div className="mono" style={{ marginTop: "4px", fontSize: "13px", color: "var(--color-ink)" }}>
                    {String(health.docker_available)} / {String(health.image_available)}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "11px", color: "var(--color-muted)", textTransform: "uppercase", letterSpacing: "0.88px", fontWeight: 600 }}>
                    Sandbox Image
                  </div>
                  <div className="mono" style={{ marginTop: "4px", fontSize: "13px", color: "var(--color-ink)" }}>
                    {health.sandbox_image}
                  </div>
                </div>
              </div>
              <div
                className="mono"
                style={{
                  fontSize: "12px",
                  color: "var(--color-body)",
                  borderTop: "1px solid var(--color-hairline-soft)",
                  paddingTop: "10px",
                  display: "flex",
                  justifyContent: "space-between",
                  flexWrap: "wrap",
                  gap: "8px",
                }}
              >
                <span>Manager URL: {health.sandbox_manager_url ?? "not configured"}</span>
                {health.error && (
                  <span style={{ color: "var(--color-semantic-error)" }}>{health.error}</span>
                )}
              </div>
            </>
          ) : (
            <div style={{ fontSize: "13px", color: "var(--color-muted)" }}>
              Loading sandbox status...
            </div>
          )}

          {pruneNotice && (
            <div
              style={{
                border: "1px solid var(--color-hairline-strong)",
                backgroundColor: "var(--color-canvas-soft)",
                color: "var(--color-ink)",
                borderRadius: "var(--rounded-md)",
                padding: "10px 14px",
                fontSize: "13px",
              }}
            >
              {pruneNotice}
            </div>
          )}

          {confirmPruneOpen && (
            <div
              style={{
                border: "1px solid var(--color-hairline-strong)",
                backgroundColor: "var(--color-canvas-soft)",
                borderRadius: "var(--rounded-md)",
                padding: "14px 16px",
                display: "grid",
                gap: "10px",
              }}
            >
              <div style={{ fontSize: "13px", fontWeight: 600, color: "var(--color-ink)" }}>
                Confirm Orphan Sandbox Container Cleanup
              </div>
              <label
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: "8px",
                  fontSize: "13px",
                  color: "var(--color-body)",
                  cursor: "pointer",
                }}
              >
                <input
                  type="checkbox"
                  checked={pruneConfirmChecked}
                  onChange={(e) => setPruneConfirmChecked(e.target.checked)}
                />
                Force-kill and remove any lingering{" "}
                <code className="mono">orbit-sandbox-*</code> containers (recorded in Audit Log).
              </label>
              <div style={{ display: "flex", gap: "10px", alignItems: "center" }}>
                <button
                  type="button"
                  disabled={!pruneConfirmChecked || pruning}
                  onClick={() => void handlePruneContainers()}
                  style={{
                    backgroundColor: pruneConfirmChecked
                      ? "var(--color-primary)"
                      : "var(--color-surface-strong)",
                    color: pruneConfirmChecked ? "var(--color-on-primary)" : "var(--color-muted)",
                    border: "none",
                    borderRadius: "var(--rounded-md)",
                    padding: "8px 14px",
                    fontSize: "13px",
                    fontWeight: 500,
                    cursor: pruneConfirmChecked && !pruning ? "pointer" : "not-allowed",
                  }}
                >
                  {pruning ? "Pruning..." : "Confirm Prune"}
                </button>
                <button
                  type="button"
                  disabled={pruning}
                  onClick={() => {
                    setConfirmPruneOpen(false);
                    setPruneConfirmChecked(false);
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

      {/* Persisted SandboxJobs */}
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
              Sandbox Jobs ({sandbox?.total_jobs ?? 0})
            </h2>
            <p style={{ fontSize: "13px", color: "var(--color-body)" }}>
              Disposable container execution history with redacted stdout/stderr previews.
            </p>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const nextCorr = correlationInput.trim();
              setAppliedCorrelation(nextCorr);
              void applySandboxFilters({
                scenario_mode: scenarioModeFilter,
                status: statusFilter,
                correlation_id: nextCorr,
              });
            }}
            style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}
          >
            <select
              value={scenarioModeFilter}
              onChange={(e) => {
                const nextMode = e.target.value;
                setScenarioModeFilter(nextMode);
                void applySandboxFilters({
                  scenario_mode: nextMode,
                  status: statusFilter,
                  correlation_id: appliedCorrelation,
                });
              }}
              aria-label="Filter sandbox jobs by scenario mode"
              style={{
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "13px",
              }}
            >
              <option value="">All modes</option>
              <option value="file_processor">file_processor</option>
              <option value="tool_exec">tool_exec</option>
              <option value="command_boundary">command_boundary</option>
              <option value="code_runner">code_runner</option>
            </select>

            <select
              value={statusFilter}
              onChange={(e) => {
                const nextStatus = e.target.value;
                setStatusFilter(nextStatus);
                void applySandboxFilters({
                  scenario_mode: scenarioModeFilter,
                  status: nextStatus,
                  correlation_id: appliedCorrelation,
                });
              }}
              aria-label="Filter sandbox jobs by status"
              style={{
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "13px",
              }}
            >
              <option value="">All statuses</option>
              <option value="executed">executed</option>
              <option value="timed_out">timed_out</option>
              <option value="failed">failed</option>
              <option value="sandbox_unavailable">sandbox_unavailable</option>
              <option value="created">created</option>
            </select>

            <input
              type="text"
              value={correlationInput}
              onChange={(e) => setCorrelationInput(e.target.value)}
              placeholder="Filter correlation_id..."
              aria-label="Filter sandbox jobs by correlation ID"
              className="mono"
              style={{
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "12px",
                width: "200px",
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
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Created</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Mode</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Status / Exit</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Duration</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Correlation / Output</th>
              </tr>
            </thead>
            <tbody>
              {sandbox && sandbox.recent_jobs.length > 0 ? (
                sandbox.recent_jobs.map((job) => {
                  const isOpen = expandedJobId === job.id;
                  const okStatus = job.status === "executed" && job.exit_code === 0;
                  return (
                    <tr
                      key={job.id}
                      style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}
                    >
                      <td
                        className="mono"
                        style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}
                      >
                        {new Date(job.created_at).toLocaleString()}
                      </td>
                      <td className="mono" style={{ padding: "10px 14px", color: "var(--color-ink)" }}>
                        {job.scenario_mode}
                      </td>
                      <td className="mono" style={{ padding: "10px 14px" }}>
                        <div
                          style={{
                            color: okStatus
                              ? "var(--color-semantic-success)"
                              : "var(--color-semantic-error)",
                            fontWeight: 500,
                          }}
                        >
                          {job.status}
                        </div>
                        <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                          exit={job.exit_code ?? "—"} · timed_out={String(job.timed_out)}
                        </div>
                      </td>
                      <td className="mono" style={{ padding: "10px 14px", color: "var(--color-body)" }}>
                        {job.duration_ms !== null ? `${job.duration_ms}ms` : "—"}
                      </td>
                      <td className="mono" style={{ padding: "10px 14px", maxWidth: "380px" }}>
                        <div style={{ display: "flex", justifyContent: "space-between", gap: "8px", alignItems: "center" }}>
                          {job.correlation_id ? (
                            <button
                              type="button"
                              onClick={() => onInspectTrace(job.correlation_id as string)}
                              title="Open in Correlated Trace Explorer"
                              style={{
                                background: "transparent",
                                border: "none",
                                padding: 0,
                                fontSize: "12px",
                                fontFamily: "inherit",
                                color: "var(--color-primary)",
                                textDecoration: "underline",
                                cursor: "pointer",
                                overflowWrap: "anywhere",
                                textAlign: "left",
                              }}
                            >
                              {job.correlation_id}
                            </button>
                          ) : (
                            <span style={{ fontSize: "12px", color: "var(--color-muted)", overflowWrap: "anywhere" }}>
                              {job.id}
                            </span>
                          )}
                          <button
                            type="button"
                            onClick={() => setExpandedJobId(isOpen ? null : job.id)}
                            style={{
                              backgroundColor: "transparent",
                              color: "var(--color-ink)",
                              border: "1px solid var(--color-hairline)",
                              borderRadius: "var(--rounded-xs)",
                              padding: "3px 8px",
                              fontSize: "11px",
                              cursor: "pointer",
                              flexShrink: 0,
                            }}
                          >
                            {isOpen ? "Hide output" : "View output"}
                          </button>
                        </div>
                        {isOpen && (
                          <div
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
                              whiteSpace: "pre-wrap",
                              overflowWrap: "anywhere",
                            }}
                          >
                            <div>
                              <strong style={{ color: "var(--color-ink)" }}>stdout (redacted):</strong>{" "}
                              {job.stdout_preview || "—"}
                            </div>
                            <div>
                              <strong style={{ color: "var(--color-ink)" }}>stderr (redacted):</strong>{" "}
                              {job.stderr_preview || "—"}
                            </div>
                            <div style={{ color: "var(--color-muted)" }}>
                              destroyed_at: {job.destroyed_at ? new Date(job.destroyed_at).toLocaleString() : "—"}
                            </div>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan={5} style={{ padding: "18px 14px", color: "var(--color-muted)" }}>
                    No sandbox jobs matched the current filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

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
    </div>
  );
}
