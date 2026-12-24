"use client";

import { useEffect, useState } from "react";
import {
  DeveloperAgentActivityResponse,
  DeveloperTraceDetailResponse,
  DeveloperTraceTimelineEntryType,
  DeveloperTracesResponse,
  cancelDeveloperWorkflow,
  fetchDeveloperAgentActivity,
  fetchDeveloperTraceDetail,
  fetchDeveloperTraces,
} from "@/lib/api";

type AgentActivityTab = "invocations" | "tools" | "approvals" | "memory";

interface TracesWorkflowsTabProps {
  traces: DeveloperTracesResponse | null;
  onTracesChange: (next: DeveloperTracesResponse) => void;
  agentActivity: DeveloperAgentActivityResponse | null;
  onAgentActivityChange: (next: DeveloperAgentActivityResponse) => void;
  selectedCorrelationId: string;
  onSelectCorrelationId: (correlationId: string) => void;
  onRefreshAudit: () => Promise<void>;
  onApiError: (err: unknown, fallbackMessage: string) => void;
}

const TIMELINE_STAGE_STYLE: Record<
  DeveloperTraceTimelineEntryType,
  { label: string; bg: string; fg: string }
> = {
  message: { label: "Message", bg: "#dfa88f", fg: "#26251e" },
  agent_invocation: { label: "Agent", bg: "#9fbbe0", fg: "#26251e" },
  tool_execution: { label: "Tool", bg: "#9fc9a2", fg: "#26251e" },
  approval: { label: "Approval", bg: "#c0a8dd", fg: "#26251e" },
  sandbox_job: { label: "Sandbox", bg: "#c08532", fg: "#ffffff" },
  audit_event: { label: "Audit", bg: "var(--color-surface-strong)", fg: "var(--color-ink)" },
};

function statusTextColor(status: string): string {
  const lower = status.toLowerCase();
  if (lower === "completed" || lower === "allowed" || lower === "executed" || lower === "ok") {
    return "var(--color-semantic-success)";
  }
  if (lower === "pending_approval" || lower === "pending" || lower === "in_progress") {
    return "var(--color-ink)";
  }
  return "var(--color-semantic-error)";
}

export function TracesWorkflowsTab({
  traces,
  onTracesChange,
  agentActivity,
  onAgentActivityChange,
  selectedCorrelationId,
  onSelectCorrelationId,
  onRefreshAudit,
  onApiError,
}: TracesWorkflowsTabProps) {
  const [traceStatusFilter, setTraceStatusFilter] = useState("");
  const [confirmCancelCid, setConfirmCancelCid] = useState<string | null>(null);
  const [cancellingCid, setCancellingCid] = useState<string | null>(null);
  const [cancelFeedback, setCancelFeedback] = useState<string | null>(null);

  const [traceDetail, setTraceDetail] = useState<DeveloperTraceDetailResponse | null>(null);
  const [traceDetailLoading, setTraceDetailLoading] = useState(false);
  const [traceDetailError, setTraceDetailError] = useState<string | null>(null);
  const [timelineTypeFilter, setTimelineTypeFilter] = useState<DeveloperTraceTimelineEntryType | "all">(
    "all",
  );
  const [expandedTimelineIds, setExpandedTimelineIds] = useState<Record<string, boolean>>({});

  const [activityTab, setActivityTab] = useState<AgentActivityTab>("invocations");
  const [correlationFilter, setCorrelationFilter] = useState("");
  const [agentIdFilter, setAgentIdFilter] = useState("");
  const [toolIdFilter, setToolIdFilter] = useState("");
  const [invocationStatusFilter, setInvocationStatusFilter] = useState("");
  const [toolStatusFilter, setToolStatusFilter] = useState("");
  const [approvalStatusFilter, setApprovalStatusFilter] = useState("");
  const [memoryTypeFilter, setMemoryTypeFilter] = useState("");

  useEffect(() => {
    const trimmed = selectedCorrelationId.trim();
    if (!trimmed) {
      setTraceDetail(null);
      setTraceDetailError(null);
      setTraceDetailLoading(false);
      return;
    }

    let active = true;
    setTraceDetailLoading(true);
    setTraceDetailError(null);
    setTimelineTypeFilter("all");
    setExpandedTimelineIds({});

    void fetchDeveloperTraceDetail(trimmed)
      .then((res) => {
        if (!active) return;
        setTraceDetail(res);
      })
      .catch((err: unknown) => {
        if (!active) return;
        const status = (err as { status?: number })?.status;
        if (status === 404) {
          setTraceDetail(null);
          setTraceDetailError(`No operational trace records found for '${trimmed}'.`);
          return;
        }
        onApiError(err, "Unable to load correlated trace detail.");
      })
      .finally(() => {
        if (active) setTraceDetailLoading(false);
      });

    return () => {
      active = false;
    };
  }, [selectedCorrelationId, onApiError]);

  async function refreshTracesList(statusOverride?: string) {
    const nextStatus = statusOverride !== undefined ? statusOverride : traceStatusFilter;
    try {
      const res = await fetchDeveloperTraces({
        limit: 25,
        status: nextStatus || undefined,
      });
      onTracesChange(res);
    } catch (err: unknown) {
      onApiError(err, "Unable to load correlated workflows.");
    }
  }

  async function handleCancelWorkflow(correlationId: string) {
    setCancellingCid(correlationId);
    setCancelFeedback(null);
    try {
      const res = await cancelDeveloperWorkflow(correlationId);
      setConfirmCancelCid(null);
      setCancelFeedback(
        res.newly_cancelled
          ? `Cancellation requested for workflow '${res.correlation_id}'.`
          : `Workflow '${res.correlation_id}' was already marked cancelled.`,
      );
      await refreshTracesList();
      await onRefreshAudit();
      if (selectedCorrelationId.trim() === correlationId) {
        const refreshedDetail = await fetchDeveloperTraceDetail(correlationId);
        setTraceDetail(refreshedDetail);
      }
    } catch (err: unknown) {
      onApiError(err, "Unable to cancel workflow.");
    } finally {
      setCancellingCid(null);
    }
  }

  async function applyActivityFilters(overrides?: {
    correlationId?: string;
    agentId?: string;
    toolId?: string;
    invocationStatus?: string;
    toolStatus?: string;
    approvalStatus?: string;
    memoryType?: string;
  }) {
    const nextCorr = (overrides?.correlationId ?? correlationFilter).trim();
    const nextAgent = (overrides?.agentId ?? agentIdFilter).trim();
    const nextTool = (overrides?.toolId ?? toolIdFilter).trim();
    const nextInvStatus = (overrides?.invocationStatus ?? invocationStatusFilter).trim();
    const nextToolStatus = (overrides?.toolStatus ?? toolStatusFilter).trim();
    const nextAppStatus = (overrides?.approvalStatus ?? approvalStatusFilter).trim();
    const nextMemType = (overrides?.memoryType ?? memoryTypeFilter).trim();

    try {
      const res = await fetchDeveloperAgentActivity({
        limit: 25,
        correlation_id: nextCorr || undefined,
        agent_id: nextAgent || undefined,
        tool_id: nextTool || undefined,
        invocation_status: nextInvStatus || undefined,
        tool_status: nextToolStatus || undefined,
        approval_status: nextAppStatus || undefined,
        memory_type: nextMemType || undefined,
      });
      onAgentActivityChange(res);
    } catch (err: unknown) {
      onApiError(err, "Unable to filter agent & tool activity.");
    }
  }

  function handleResetActivityFilters() {
    setCorrelationFilter("");
    setAgentIdFilter("");
    setToolIdFilter("");
    setInvocationStatusFilter("");
    setToolStatusFilter("");
    setApprovalStatusFilter("");
    setMemoryTypeFilter("");
    void applyActivityFilters({
      correlationId: "",
      agentId: "",
      toolId: "",
      invocationStatus: "",
      toolStatus: "",
      approvalStatus: "",
      memoryType: "",
    });
  }

  function toggleTimelineEntry(entryId: string) {
    setExpandedTimelineIds((prev) => ({
      ...prev,
      [entryId]: !prev[entryId],
    }));
  }

  const filteredTimeline =
    traceDetail?.timeline.filter(
      (entry) => timelineTypeFilter === "all" || entry.entry_type === timelineTypeFilter,
    ) ?? [];

  return (
    <div style={{ display: "grid", gap: "24px" }}>
      {/* Interactive Correlated Trace Explorer Drawer / Panel */}
      {selectedCorrelationId.trim() !== "" && (
        <section
          aria-label="Correlated Trace Explorer"
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline-strong)",
            borderRadius: "var(--rounded-lg)",
            padding: "20px",
            display: "grid",
            gap: "16px",
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "flex-start",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: "12px",
            }}
          >
            <div style={{ display: "grid", gap: "4px" }}>
              <span
                style={{
                  fontSize: "11px",
                  fontWeight: 600,
                  letterSpacing: "0.88px",
                  textTransform: "uppercase",
                  color: "var(--color-muted)",
                }}
              >
                Correlated Trace Explorer
              </span>
              <div className="mono" style={{ fontSize: "15px", fontWeight: 600, color: "var(--color-ink)" }}>
                {selectedCorrelationId.trim()}
              </div>
              {traceDetail && (
                <div className="mono" style={{ fontSize: "12px", color: "var(--color-body)" }}>
                  Actor: {traceDetail.summary.actor_email ?? "system"} (
                  {traceDetail.summary.actor_role ?? "—"}) · Status:{" "}
                  <span style={{ color: statusTextColor(traceDetail.summary.status), fontWeight: 600 }}>
                    {traceDetail.summary.status}
                  </span>
                  {traceDetail.conversation_title
                    ? ` · Conversation: ${traceDetail.conversation_title}`
                    : ""}
                </div>
              )}
            </div>

            <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
              {traceDetail && !traceDetail.summary.cancelled && (
                <button
                  type="button"
                  disabled={cancellingCid === traceDetail.summary.correlation_id}
                  onClick={() => void handleCancelWorkflow(traceDetail.summary.correlation_id)}
                  style={{
                    backgroundColor: "var(--color-semantic-error)",
                    color: "var(--color-on-primary)",
                    border: "none",
                    borderRadius: "var(--rounded-md)",
                    padding: "7px 12px",
                    fontSize: "12px",
                    fontWeight: 600,
                    cursor:
                      cancellingCid === traceDetail.summary.correlation_id
                        ? "not-allowed"
                        : "pointer",
                  }}
                >
                  {cancellingCid === traceDetail.summary.correlation_id
                    ? "Cancelling..."
                    : "Cancel Workflow"}
                </button>
              )}
              <button
                type="button"
                onClick={() => onSelectCorrelationId("")}
                style={{
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-ink)",
                  border: "1px solid var(--color-hairline-strong)",
                  borderRadius: "var(--rounded-md)",
                  padding: "7px 12px",
                  fontSize: "12px",
                  fontWeight: 500,
                  cursor: "pointer",
                }}
              >
                Close Explorer
              </button>
            </div>
          </div>

          {traceDetailLoading && (
            <div style={{ fontSize: "13px", color: "var(--color-muted)" }}>
              Loading unified chronological trace...
            </div>
          )}

          {traceDetailError && (
            <div
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                border: "1px solid var(--color-semantic-error)",
                borderRadius: "var(--rounded-md)",
                padding: "10px 14px",
                fontSize: "13px",
                color: "var(--color-semantic-error)",
              }}
            >
              {traceDetailError}
            </div>
          )}

          {traceDetail && !traceDetailLoading && (
            <>
              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                {(
                  [
                    ["all", `All (${traceDetail.timeline.length})`],
                    ["message", `Messages (${traceDetail.summary.message_count})`],
                    ["agent_invocation", `Agents (${traceDetail.summary.agent_invocation_count})`],
                    ["tool_execution", `Tools (${traceDetail.summary.tool_execution_count})`],
                    ["approval", `Approvals (${traceDetail.summary.approval_count})`],
                    ["sandbox_job", `Sandbox (${traceDetail.summary.sandbox_job_count})`],
                    ["audit_event", `Audit (${traceDetail.summary.audit_event_count})`],
                  ] as [DeveloperTraceTimelineEntryType | "all", string][]
                ).map(([typeKey, label]) => {
                  const active = timelineTypeFilter === typeKey;
                  return (
                    <button
                      key={typeKey}
                      type="button"
                      onClick={() => setTimelineTypeFilter(typeKey)}
                      style={{
                        backgroundColor: active ? "var(--color-ink)" : "var(--color-canvas-soft)",
                        color: active ? "var(--color-canvas)" : "var(--color-ink)",
                        border: "1px solid var(--color-hairline-strong)",
                        borderRadius: "var(--rounded-pill)",
                        padding: "4px 10px",
                        fontSize: "12px",
                        fontWeight: 500,
                        cursor: "pointer",
                      }}
                    >
                      {label}
                    </button>
                  );
                })}
              </div>

              <div style={{ display: "grid", gap: "8px" }}>
                {filteredTimeline.length > 0 ? (
                  filteredTimeline.map((entry) => {
                    const stage = TIMELINE_STAGE_STYLE[entry.entry_type];
                    const isExpanded = Boolean(expandedTimelineIds[entry.entry_id]);
                    return (
                      <div
                        key={`${entry.entry_type}-${entry.entry_id}`}
                        style={{
                          border: "1px solid var(--color-hairline)",
                          borderRadius: "var(--rounded-md)",
                          padding: "12px 14px",
                          backgroundColor: "var(--color-canvas-soft)",
                          display: "grid",
                          gap: "8px",
                        }}
                      >
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            flexWrap: "wrap",
                            gap: "8px",
                          }}
                        >
                          <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                            <span
                              style={{
                                backgroundColor: stage.bg,
                                color: stage.fg,
                                borderRadius: "var(--rounded-pill)",
                                padding: "3px 9px",
                                fontSize: "11px",
                                fontWeight: 600,
                                letterSpacing: "0.88px",
                                textTransform: "uppercase",
                              }}
                            >
                              {stage.label}
                            </span>
                            <span className="mono" style={{ fontSize: "13px", fontWeight: 600, color: "var(--color-ink)" }}>
                              {entry.title}
                            </span>
                            {entry.status && (
                              <span
                                className="mono"
                                style={{
                                  fontSize: "12px",
                                  color: statusTextColor(entry.status),
                                }}
                              >
                                {entry.status}
                              </span>
                            )}
                          </div>

                          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                            <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                              {new Date(entry.timestamp).toLocaleString()}
                            </span>
                            <button
                              type="button"
                              onClick={() => toggleTimelineEntry(entry.entry_id)}
                              style={{
                                backgroundColor: "var(--color-surface-card)",
                                color: "var(--color-ink)",
                                border: "1px solid var(--color-hairline-strong)",
                                borderRadius: "var(--rounded-xs)",
                                padding: "3px 8px",
                                fontSize: "11px",
                                cursor: "pointer",
                              }}
                            >
                              {isExpanded ? "Hide details" : "Inspect details"}
                            </button>
                          </div>
                        </div>

                        {entry.summary && (
                          <div className="mono" style={{ fontSize: "12px", color: "var(--color-body)", overflowWrap: "anywhere" }}>
                            {entry.actor ? `${entry.actor} · ` : ""}
                            {entry.summary}
                          </div>
                        )}

                        {isExpanded && (
                          <pre
                            className="mono"
                            style={{
                              backgroundColor: "var(--color-surface-card)",
                              border: "1px solid var(--color-hairline)",
                              borderRadius: "var(--rounded-sm)",
                              padding: "10px 12px",
                              fontSize: "12px",
                              color: "var(--color-ink)",
                              overflowX: "auto",
                              whiteSpace: "pre-wrap",
                              wordBreak: "break-word",
                            }}
                          >
                            {JSON.stringify(entry.details, null, 2)}
                          </pre>
                        )}
                      </div>
                    );
                  })
                ) : (
                  <div style={{ fontSize: "13px", color: "var(--color-muted)" }}>
                    No timeline entries match the selected stage filter.
                  </div>
                )}
              </div>
            </>
          )}
        </section>
      )}

      {/* Recent Correlated Workflows */}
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
              Recent Correlated Workflows ({traces?.total ?? 0})
            </h2>
            <p style={{ fontSize: "13px", color: "var(--color-body)" }}>
              Grouped by correlation ID across messages, agents, tools, approvals, sandbox runs, and
              audit events.
            </p>
          </div>

          <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
            <select
              value={traceStatusFilter}
              onChange={(e) => {
                const nextStatus = e.target.value;
                setTraceStatusFilter(nextStatus);
                void refreshTracesList(nextStatus);
              }}
              aria-label="Filter workflows by status"
              style={{
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "13px",
              }}
            >
              <option value="">All workflow statuses</option>
              <option value="completed">completed</option>
              <option value="in_progress">in_progress</option>
              <option value="pending_approval">pending_approval</option>
              <option value="cancelled">cancelled</option>
              <option value="failed">failed</option>
              <option value="timeout">timeout</option>
              <option value="degraded">degraded</option>
            </select>
            <button
              type="button"
              onClick={() => void refreshTracesList()}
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
              Refresh workflows
            </button>
          </div>
        </div>

        {cancelFeedback && (
          <div
            style={{
              backgroundColor: "var(--color-canvas-soft)",
              border: "1px solid var(--color-semantic-success)",
              borderRadius: "var(--rounded-md)",
              padding: "10px 14px",
              fontSize: "13px",
              color: "var(--color-semantic-success)",
            }}
          >
            {cancelFeedback}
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
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Last Activity</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Correlation ID</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Actor / Role</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Status</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Operational Counts</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {traces && traces.traces.length > 0 ? (
                traces.traces.map((trace) => {
                  const isConfirming = confirmCancelCid === trace.correlation_id;
                  const isCancelling = cancellingCid === trace.correlation_id;
                  return (
                    <tr
                      key={trace.correlation_id}
                      style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}
                    >
                      <td
                        className="mono"
                        style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}
                      >
                        {new Date(trace.last_activity_at).toLocaleString()}
                      </td>
                      <td className="mono" style={{ padding: "10px 14px" }}>
                        <button
                          type="button"
                          onClick={() => onSelectCorrelationId(trace.correlation_id)}
                          style={{
                            background: "transparent",
                            border: "none",
                            padding: 0,
                            color: "var(--color-primary)",
                            fontFamily: "inherit",
                            fontSize: "12px",
                            textDecoration: "underline",
                            cursor: "pointer",
                            textAlign: "left",
                          }}
                        >
                          {trace.correlation_id}
                        </button>
                      </td>
                      <td className="mono" style={{ padding: "10px 14px" }}>
                        <div>{trace.actor_email ?? "system"}</div>
                        <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                          {trace.actor_role ?? "—"}
                        </div>
                      </td>
                      <td className="mono" style={{ padding: "10px 14px" }}>
                        <span
                          style={{
                            color: statusTextColor(trace.status),
                            fontWeight: 600,
                          }}
                        >
                          {trace.status}
                        </span>
                      </td>
                      <td className="mono" style={{ padding: "10px 14px", fontSize: "12px", color: "var(--color-body)" }}>
                        {trace.agent_invocation_count} agents · {trace.tool_execution_count} tools ·{" "}
                        {trace.approval_count} approvals · {trace.sandbox_job_count} sandbox ·{" "}
                        {trace.audit_event_count} audit
                      </td>
                      <td style={{ padding: "10px 14px", whiteSpace: "nowrap" }}>
                        <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                          <button
                            type="button"
                            onClick={() => onSelectCorrelationId(trace.correlation_id)}
                            style={{
                              backgroundColor: "var(--color-surface-card)",
                              color: "var(--color-ink)",
                              border: "1px solid var(--color-hairline-strong)",
                              borderRadius: "var(--rounded-xs)",
                              padding: "4px 8px",
                              fontSize: "12px",
                              cursor: "pointer",
                            }}
                          >
                            Inspect
                          </button>

                          {trace.cancelled ? (
                            <span className="mono" style={{ fontSize: "11px", color: "var(--color-muted)" }}>
                              Cancelled
                            </span>
                          ) : isConfirming ? (
                            <>
                              <button
                                type="button"
                                disabled={isCancelling}
                                onClick={() => void handleCancelWorkflow(trace.correlation_id)}
                                style={{
                                  backgroundColor: "var(--color-semantic-error)",
                                  color: "var(--color-on-primary)",
                                  border: "none",
                                  borderRadius: "var(--rounded-xs)",
                                  padding: "4px 8px",
                                  fontSize: "12px",
                                  fontWeight: 600,
                                  cursor: isCancelling ? "not-allowed" : "pointer",
                                }}
                              >
                                {isCancelling ? "Cancelling..." : "Confirm cancel"}
                              </button>
                              <button
                                type="button"
                                disabled={isCancelling}
                                onClick={() => setConfirmCancelCid(null)}
                                style={{
                                  backgroundColor: "transparent",
                                  color: "var(--color-muted)",
                                  border: "1px solid var(--color-hairline)",
                                  borderRadius: "var(--rounded-xs)",
                                  padding: "4px 8px",
                                  fontSize: "12px",
                                  cursor: "pointer",
                                }}
                              >
                                Keep
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setConfirmCancelCid(trace.correlation_id)}
                              style={{
                                backgroundColor: "transparent",
                                color: "var(--color-semantic-error)",
                                border: "1px solid var(--color-semantic-error)",
                                borderRadius: "var(--rounded-xs)",
                                padding: "4px 8px",
                                fontSize: "12px",
                                cursor: "pointer",
                              }}
                            >
                              Cancel Workflow
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan={6} style={{ padding: "18px 14px", color: "var(--color-muted)" }}>
                    No correlated workflows recorded yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Filterable Agent & Tool Activity */}
      {!agentActivity ? (
        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "20px",
            fontSize: "13px",
            color: "var(--color-muted)",
          }}
        >
          Loading agent &amp; tool activity...
        </div>
      ) : (
        <section style={{ display: "grid", gap: "12px" }}>
          <div style={{ display: "grid", gap: "4px" }}>
            <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
              Agent &amp; Tool Activity
            </h2>
            <p style={{ fontSize: "13px", color: "var(--color-body)" }}>
              Orchestrator delegations, tool executions, approvals, and persistent memory records.
            </p>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void applyActivityFilters();
            }}
            style={{
              display: "flex",
              gap: "8px",
              flexWrap: "wrap",
              alignItems: "center",
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-lg)",
              padding: "12px 14px",
            }}
          >
            <input
              type="text"
              value={correlationFilter}
              onChange={(e) => setCorrelationFilter(e.target.value)}
              placeholder="correlation_id..."
              aria-label="Filter agent activity by correlation ID"
              className="mono"
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "12px",
                width: "180px",
              }}
            />

            <select
              value={agentIdFilter}
              onChange={(e) => setAgentIdFilter(e.target.value)}
              aria-label="Filter by agent ID"
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "12px",
              }}
            >
              <option value="">All agents</option>
              <option value="orbit_orchestrator">orbit_orchestrator</option>
              <option value="knowledge_agent">knowledge_agent</option>
              <option value="communication_agent">communication_agent</option>
              <option value="operations_agent">operations_agent</option>
            </select>

            <input
              type="text"
              value={toolIdFilter}
              onChange={(e) => setToolIdFilter(e.target.value)}
              placeholder="tool_id..."
              aria-label="Filter by tool ID"
              className="mono"
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "12px",
                width: "140px",
              }}
            />

            <select
              value={invocationStatusFilter}
              onChange={(e) => setInvocationStatusFilter(e.target.value)}
              aria-label="Filter by invocation status"
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "12px",
              }}
            >
              <option value="">All invocation statuses</option>
              <option value="COMPLETED">COMPLETED</option>
              <option value="FAILED">FAILED</option>
              <option value="DENIED">DENIED</option>
              <option value="TIMEOUT">TIMEOUT</option>
            </select>

            <select
              value={toolStatusFilter}
              onChange={(e) => setToolStatusFilter(e.target.value)}
              aria-label="Filter by tool status"
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "12px",
              }}
            >
              <option value="">All tool statuses</option>
              <option value="ALLOWED">ALLOWED</option>
              <option value="DENIED">DENIED</option>
              <option value="PENDING_APPROVAL">PENDING_APPROVAL</option>
              <option value="ERROR">ERROR</option>
            </select>

            <select
              value={approvalStatusFilter}
              onChange={(e) => setApprovalStatusFilter(e.target.value)}
              aria-label="Filter by approval status"
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "12px",
              }}
            >
              <option value="">All approval statuses</option>
              <option value="PENDING">PENDING</option>
              <option value="EXECUTED">EXECUTED</option>
              <option value="REJECTED">REJECTED</option>
              <option value="EXPIRED">EXPIRED</option>
              <option value="FAILED">FAILED</option>
            </select>

            <input
              type="text"
              value={memoryTypeFilter}
              onChange={(e) => setMemoryTypeFilter(e.target.value)}
              placeholder="memory_type..."
              aria-label="Filter by memory type"
              className="mono"
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "6px 10px",
                fontSize: "12px",
                width: "130px",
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
            <button
              type="button"
              onClick={handleResetActivityFilters}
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
              Reset
            </button>
          </form>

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
                        <td
                          className="mono"
                          style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}
                        >
                          {new Date(inv.created_at).toLocaleString()}
                        </td>
                        <td className="mono" style={{ padding: "10px 14px" }}>
                          <div>
                            {inv.sender_agent_id} → {inv.receiver_agent_id}
                          </div>
                          <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                            {inv.message_type}
                          </div>
                        </td>
                        <td className="mono" style={{ padding: "10px 14px" }}>
                          <span style={{ color: statusTextColor(inv.status) }}>{inv.status}</span>
                        </td>
                        <td className="mono" style={{ padding: "10px 14px" }}>
                          {inv.step_count} steps · {inv.retry_count} retries · {inv.duration_ms}ms
                        </td>
                        <td
                          className="mono"
                          style={{ padding: "10px 14px", maxWidth: "340px", overflowWrap: "anywhere" }}
                        >
                          <button
                            type="button"
                            onClick={() => onSelectCorrelationId(inv.correlation_id)}
                            style={{
                              background: "transparent",
                              border: "none",
                              padding: 0,
                              fontSize: "12px",
                              fontFamily: "inherit",
                              color: "var(--color-primary)",
                              textDecoration: "underline",
                              cursor: "pointer",
                            }}
                          >
                            {inv.correlation_id}
                          </button>
                          <div style={{ fontSize: "12px", color: "var(--color-body)", marginTop: "2px" }}>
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
                        <td
                          className="mono"
                          style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}
                        >
                          {new Date(te.created_at).toLocaleString()}
                        </td>
                        <td className="mono" style={{ padding: "10px 14px" }}>
                          <div style={{ fontWeight: 500, color: "var(--color-ink)" }}>{te.tool_id}</div>
                          <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                            {te.agent_id} · v{te.tool_version} · {te.duration_ms}ms
                          </div>
                          <button
                            type="button"
                            onClick={() => onSelectCorrelationId(te.correlation_id)}
                            style={{
                              background: "transparent",
                              border: "none",
                              padding: 0,
                              marginTop: "2px",
                              fontSize: "11px",
                              fontFamily: "inherit",
                              color: "var(--color-primary)",
                              textDecoration: "underline",
                              cursor: "pointer",
                            }}
                          >
                            {te.correlation_id}
                          </button>
                        </td>
                        <td className="mono" style={{ padding: "10px 14px" }}>
                          <div style={{ color: statusTextColor(te.status) }}>{te.status}</div>
                          <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                            {te.authorization_decision}
                            {te.denial_reason ? ` (${te.denial_reason})` : ""}
                          </div>
                        </td>
                        <td className="mono" style={{ padding: "10px 14px" }}>
                          {te.side_effect_class}
                          {te.requires_approval ? " (approval)" : ""}
                        </td>
                        <td
                          className="mono"
                          style={{
                            padding: "10px 14px",
                            maxWidth: "360px",
                            overflowWrap: "anywhere",
                            fontSize: "12px",
                          }}
                        >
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
                        <td
                          className="mono"
                          style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}
                        >
                          {new Date(app.created_at).toLocaleString()}
                        </td>
                        <td className="mono" style={{ padding: "10px 14px" }}>
                          <div style={{ fontWeight: 500, color: "var(--color-ink)" }}>{app.tool_id}</div>
                          <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                            {app.agent_id}
                          </div>
                          <button
                            type="button"
                            onClick={() => onSelectCorrelationId(app.correlation_id)}
                            style={{
                              background: "transparent",
                              border: "none",
                              padding: 0,
                              marginTop: "2px",
                              fontSize: "11px",
                              fontFamily: "inherit",
                              color: "var(--color-primary)",
                              textDecoration: "underline",
                              cursor: "pointer",
                            }}
                          >
                            {app.correlation_id}
                          </button>
                        </td>
                        <td className="mono" style={{ padding: "10px 14px" }}>
                          <span style={{ color: statusTextColor(app.status) }}>{app.status}</span>
                        </td>
                        <td
                          className="mono"
                          style={{ padding: "10px 14px", fontSize: "12px", color: "var(--color-muted)" }}
                        >
                          <div>{app.params_hash.slice(0, 12)}…</div>
                          {app.executed_params_hash && (
                            <div style={{ marginTop: "4px", fontSize: "11px" }}>
                              exec: {app.executed_params_hash.slice(0, 12)}…
                            </div>
                          )}
                        </td>
                        <td
                          className="mono"
                          style={{
                            padding: "10px 14px",
                            maxWidth: "340px",
                            overflowWrap: "anywhere",
                            fontSize: "12px",
                          }}
                        >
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
                        <td
                          className="mono"
                          style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}
                        >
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
                        <td
                          className="mono"
                          style={{
                            padding: "10px 14px",
                            maxWidth: "280px",
                            overflowWrap: "anywhere",
                            fontSize: "12px",
                          }}
                        >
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
    </div>
  );
}
