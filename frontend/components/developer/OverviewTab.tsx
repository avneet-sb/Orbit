"use client";

import { useState } from "react";
import {
  DeveloperAgentActivityResponse,
  DeveloperConsoleOverview,
  DeveloperEnvironmentResetResponse,
  resetDeveloperEnvironment,
} from "@/lib/api";

interface OverviewTabProps {
  overview: DeveloperConsoleOverview;
  agentActivity: DeveloperAgentActivityResponse | null;
  onRefreshAll: () => Promise<void>;
  onApiError: (err: unknown, fallbackMessage: string) => void;
}

export function OverviewTab({
  overview,
  agentActivity,
  onRefreshAll,
  onApiError,
}: OverviewTabProps) {
  const [confirmResetOpen, setConfirmResetOpen] = useState(false);
  const [resetConfirmChecked, setResetConfirmChecked] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [resetNotice, setResetNotice] = useState<string | null>(null);

  async function handleEnvironmentReset() {
    if (!resetConfirmChecked) return;
    setResetting(true);
    setResetNotice(null);
    try {
      const res: DeveloperEnvironmentResetResponse = await resetDeveloperEnvironment(true);
      setConfirmResetOpen(false);
      setResetConfirmChecked(false);
      setResetNotice(
        `Environment reset complete: restored ${res.seeded_counts.employees ?? 0} employees, ${res.seeded_counts.documents ?? 0} documents, ${res.seeded_counts.emails ?? 0} emails, ${res.seeded_counts.tasks ?? 0} tasks, and ${res.seeded_counts.tickets ?? 0} tickets.`,
      );
      await onRefreshAll();
    } catch (err: unknown) {
      onApiError(err, "Failed to reset environment.");
    } finally {
      setResetting(false);
    }
  }

  const checks = Object.entries(overview.health.checks);
  const healthyCount = checks.filter(([, c]) => c.status === "ok").length;

  return (
    <div style={{ display: "grid", gap: "24px" }}>
      {/* Operational Summary Row */}
      <section
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
          gap: "12px",
        }}
      >
        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "18px 20px",
            display: "grid",
            gap: "6px",
          }}
        >
          <span
            style={{
              fontSize: "11px",
              fontWeight: 600,
              letterSpacing: "0.88px",
              textTransform: "uppercase",
              color: "var(--color-muted)",
            }}
          >
            Active Testing Sessions
          </span>
          <div style={{ fontSize: "26px", fontWeight: 400, color: "var(--color-ink)" }}>
            {overview.active_testing_sessions}
          </div>
          <div className="mono" style={{ fontSize: "12px", color: "var(--color-body)" }}>
            Active testers: {overview.user_counts.active} / {overview.user_counts.total}
          </div>
        </div>

        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "18px 20px",
            display: "grid",
            gap: "6px",
          }}
        >
          <span
            style={{
              fontSize: "11px",
              fontWeight: 600,
              letterSpacing: "0.88px",
              textTransform: "uppercase",
              color: "var(--color-muted)",
            }}
          >
            Service Checks
          </span>
          <div style={{ fontSize: "26px", fontWeight: 400, color: "var(--color-ink)" }}>
            {healthyCount} / {checks.length} ok
          </div>
          <div className="mono" style={{ fontSize: "12px", color: "var(--color-body)" }}>
            Overall: {overview.health.status}
          </div>
        </div>

        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "18px 20px",
            display: "grid",
            gap: "6px",
          }}
        >
          <span
            style={{
              fontSize: "11px",
              fontWeight: 600,
              letterSpacing: "0.88px",
              textTransform: "uppercase",
              color: "var(--color-muted)",
            }}
          >
            Agent &amp; Tool Telemetry
          </span>
          <div style={{ fontSize: "26px", fontWeight: 400, color: "var(--color-ink)" }}>
            {agentActivity?.counts.agent_invocations ?? 0} runs
          </div>
          <div className="mono" style={{ fontSize: "12px", color: "var(--color-body)" }}>
            {agentActivity?.counts.tool_executions ?? 0} tools ·{" "}
            {agentActivity?.counts.approvals ?? 0} approvals
          </div>
        </div>

        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "18px 20px",
            display: "grid",
            gap: "6px",
          }}
        >
          <span
            style={{
              fontSize: "11px",
              fontWeight: 600,
              letterSpacing: "0.88px",
              textTransform: "uppercase",
              color: "var(--color-muted)",
            }}
          >
            Durable Audit Events
          </span>
          <div style={{ fontSize: "26px", fontWeight: 400, color: "var(--color-ink)" }}>
            {overview.recent_audit_count}
          </div>
          <div className="mono" style={{ fontSize: "12px", color: "var(--color-body)" }}>
            Env: {overview.environment}
          </div>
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
          {checks.map(([name, check]) => {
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
                      color: isOk ? "var(--color-semantic-success)" : "var(--color-semantic-error)",
                    }}
                  >
                    {check.status}
                  </span>
                </div>
                <div
                  className="mono"
                  style={{ fontSize: "13px", color: "var(--color-body)", overflowWrap: "anywhere" }}
                >
                  {check.detail ?? "—"}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Ollama Runtime Card */}
      {agentActivity && (
        <section style={{ display: "grid", gap: "12px" }}>
          <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
            Local LLM Runtime (Ollama)
          </h2>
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
            <div
              style={{ display: "flex", gap: "16px", flexWrap: "wrap", fontSize: "12px" }}
              className="mono"
            >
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
        </section>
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
    </div>
  );
}
