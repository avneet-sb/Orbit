"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  DeveloperAuditEventsResponse,
  DeveloperConsoleOverview,
  DeveloperEnvironmentResetResponse,
  DeveloperTesterOverviewResponse,
  fetchDeveloperAuditEvents,
  fetchDeveloperOverview,
  fetchDeveloperUsers,
  logoutDeveloper,
  resetDeveloperEnvironment,
} from "@/lib/api";

export default function DeveloperConsolePage() {
  const router = useRouter();
  const [overview, setOverview] = useState<DeveloperConsoleOverview | null>(null);
  const [auditData, setAuditData] = useState<DeveloperAuditEventsResponse | null>(null);
  const [usersData, setUsersData] = useState<DeveloperTesterOverviewResponse | null>(null);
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

  const loadConsole = useCallback(async () => {
    try {
      const [overviewRes, auditRes, usersRes] = await Promise.all([
        fetchDeveloperOverview(),
        fetchDeveloperAuditEvents({
          limit: 40,
          actor_type: actorTypeFilter || undefined,
          outcome: outcomeFilter || undefined,
        }),
        fetchDeveloperUsers(),
      ]);
      setOverview(overviewRes);
      setAuditData(auditRes);
      setUsersData(usersRes);
      setError(null);
    } catch (err: unknown) {
      const status = (err as { status?: number })?.status;
      if (status === 401 || status === 403) {
        router.replace("/developer/login");
        return;
      }
      setError("Unable to load Developer Console telemetry.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [router, actorTypeFilter, outcomeFilter]);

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
      const status = (err as { status?: number })?.status;
      if (status === 401 || status === 403) {
        router.replace("/developer/login");
        return;
      }
      setError("Unable to filter audit events.");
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
