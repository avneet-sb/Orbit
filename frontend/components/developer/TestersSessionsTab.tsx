"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  DeveloperConsoleOverview,
  DeveloperTesterOverviewItem,
  DeveloperTesterOverviewResponse,
  DeveloperTesterTimelineEntryType,
  DeveloperTesterTimelineResponse,
  fetchTesterTimeline,
  resetDeveloperEnvironment,
  resetDeveloperTester,
  updateDeveloperTesterRoles,
  updateDeveloperTesterStatus,
} from "@/lib/api";

interface TestersSessionsTabProps {
  overview: DeveloperConsoleOverview;
  usersData: DeveloperTesterOverviewResponse | null;
  onRefreshAll: () => Promise<void>;
  onInspectTrace: (correlationId: string) => void;
  onApiError: (err: unknown, fallbackMessage: string) => void;
}

type TimelineViewMode = "timeline" | "sessions" | "conversations";

const DEFAULT_BUSINESS_ROLES = [
  "Employee",
  "Manager",
  "HR Admin",
  "IT Admin",
  "Super Admin",
];

const TIMELINE_STAGE_STYLE: Record<
  DeveloperTesterTimelineEntryType,
  { label: string; bg: string; fg: string }
> = {
  session: { label: "Session", bg: "#dfa88f", fg: "#26251e" },
  conversation: { label: "Chat", bg: "#9fbbe0", fg: "#26251e" },
  agent_invocation: { label: "Agent", bg: "#9fbbe0", fg: "#26251e" },
  tool_execution: { label: "Tool", bg: "#9fc9a2", fg: "#26251e" },
  approval: { label: "Approval", bg: "#c0a8dd", fg: "#26251e" },
  sandbox_job: { label: "Sandbox", bg: "#c08532", fg: "#ffffff" },
  audit_event: {
    label: "Audit",
    bg: "var(--color-surface-strong)",
    fg: "var(--color-ink)",
  },
};

function statusBadgeStyle(status: string): { color: string; borderColor: string } {
  const upper = status.toUpperCase();
  if (upper === "ACTIVE" || upper === "COMPLETED" || upper === "ALLOWED" || upper === "EXECUTED") {
    return { color: "var(--color-semantic-success)", borderColor: "var(--color-semantic-success)" };
  }
  if (upper === "DEACTIVATED" || upper === "DENIED" || upper === "FAILED" || upper === "ERROR") {
    return { color: "var(--color-semantic-error)", borderColor: "var(--color-semantic-error)" };
  }
  return { color: "var(--color-body)", borderColor: "var(--color-hairline-strong)" };
}

export function TestersSessionsTab({
  overview,
  usersData,
  onRefreshAll,
  onInspectTrace,
  onApiError,
}: TestersSessionsTabProps) {
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);

  const [timelineData, setTimelineData] = useState<DeveloperTesterTimelineResponse | null>(null);
  const [timelineLoading, setTimelineLoading] = useState(false);
  const [viewMode, setViewMode] = useState<TimelineViewMode>("timeline");
  const [stageFilter, setStageFilter] = useState<DeveloperTesterTimelineEntryType | "all">("all");
  const [expandedEntryIds, setExpandedEntryIds] = useState<Record<string, boolean>>({});

  // Status editing state
  const [draftStatus, setDraftStatus] = useState<"ACTIVE" | "DEACTIVATED" | "PENDING">("ACTIVE");
  const [statusReason, setStatusReason] = useState("");
  const [confirmStatusOpen, setConfirmStatusOpen] = useState(false);
  const [savingStatus, setSavingStatus] = useState(false);

  // Roles & department editing state
  const [draftRoles, setDraftRoles] = useState<string[]>([]);
  const [draftDepartment, setDraftDepartment] = useState<string>("");
  const [confirmRolesOpen, setConfirmRolesOpen] = useState(false);
  const [savingRoles, setSavingRoles] = useState(false);

  // Scoped per-tester reset state
  const [confirmTesterResetOpen, setConfirmTesterResetOpen] = useState(false);
  const [testerResetChecked, setTesterResetChecked] = useState(false);
  const [resettingTester, setResettingTester] = useState(false);

  // Full environment reset state (alongside scoped reset)
  const [confirmEnvResetOpen, setConfirmEnvResetOpen] = useState(false);
  const [envResetChecked, setEnvResetChecked] = useState(false);
  const [resettingEnv, setResettingEnv] = useState(false);

  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const availableRoles = useMemo(
    () =>
      usersData?.available_roles && usersData.available_roles.length > 0
        ? usersData.available_roles
        : DEFAULT_BUSINESS_ROLES,
    [usersData],
  );
  const availableDepartments = useMemo(
    () => usersData?.available_departments ?? [],
    [usersData],
  );

  const filteredUsers = useMemo(() => {
    const users = usersData?.users ?? [];
    const q = searchQuery.trim().toLowerCase();
    return users.filter((u) => {
      if (statusFilter && u.status !== statusFilter) return false;
      if (
        q &&
        !u.email.toLowerCase().includes(q) &&
        !u.full_name.toLowerCase().includes(q) &&
        !(u.department_code ?? "").toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [usersData, searchQuery, statusFilter]);

  const selectedUser: DeveloperTesterOverviewItem | null = useMemo(() => {
    if (!selectedUserId || !usersData) return null;
    return usersData.users.find((u) => u.id === selectedUserId) ?? null;
  }, [selectedUserId, usersData]);

  const loadTimeline = useCallback(
    async (userId: string) => {
      setTimelineLoading(true);
      setActionError(null);
      try {
        const res = await fetchTesterTimeline(userId, 50);
        setTimelineData(res);
      } catch (err: unknown) {
        onApiError(err, "Unable to load tester operational timeline.");
      } finally {
        setTimelineLoading(false);
      }
    },
    [onApiError],
  );

  useEffect(() => {
    if (!selectedUserId) {
      setTimelineData(null);
      return;
    }
    setStageFilter("all");
    setExpandedEntryIds({});
    setConfirmStatusOpen(false);
    setConfirmRolesOpen(false);
    setConfirmTesterResetOpen(false);
    setTesterResetChecked(false);
    void loadTimeline(selectedUserId);
  }, [selectedUserId, loadTimeline]);

  useEffect(() => {
    if (!selectedUser) return;
    const normalized = selectedUser.status.toUpperCase();
    if (normalized === "ACTIVE" || normalized === "DEACTIVATED" || normalized === "PENDING") {
      setDraftStatus(normalized);
    }
    setDraftRoles(selectedUser.roles);
    setDraftDepartment(selectedUser.department_code ?? "");
  }, [selectedUser]);

  async function handleSaveStatus() {
    if (!selectedUser) return;
    setSavingStatus(true);
    setActionNotice(null);
    setActionError(null);
    try {
      const updated = await updateDeveloperTesterStatus(selectedUser.id, {
        status: draftStatus,
        reason: statusReason.trim() || undefined,
      });
      setConfirmStatusOpen(false);
      setStatusReason("");
      setActionNotice(
        `Updated ${updated.email} lifecycle status to ${updated.status}.`,
      );
      await Promise.all([onRefreshAll(), loadTimeline(selectedUser.id)]);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Unable to update tester status.";
      setActionError(msg);
    } finally {
      setSavingStatus(false);
    }
  }

  function toggleDraftRole(roleName: string) {
    setDraftRoles((prev) =>
      prev.includes(roleName) ? prev.filter((r) => r !== roleName) : [...prev, roleName],
    );
  }

  async function handleSaveRoles() {
    if (!selectedUser) return;
    if (draftRoles.length === 0) {
      setActionError("Select at least one Acme business role.");
      return;
    }
    setSavingRoles(true);
    setActionNotice(null);
    setActionError(null);
    try {
      const updated = await updateDeveloperTesterRoles(selectedUser.id, {
        roles: draftRoles,
        department_code: draftDepartment || null,
      });
      setConfirmRolesOpen(false);
      setActionNotice(
        `Updated ${updated.email} business roles (${updated.roles.join(", ")}) and department (${updated.department_code ?? "None"}).`,
      );
      await Promise.all([onRefreshAll(), loadTimeline(selectedUser.id)]);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Unable to update tester roles.";
      setActionError(msg);
    } finally {
      setSavingRoles(false);
    }
  }

  async function handleResetTester() {
    if (!selectedUser || !testerResetChecked) return;
    setResettingTester(true);
    setActionNotice(null);
    setActionError(null);
    try {
      const res = await resetDeveloperTester(selectedUser.id, true);
      setConfirmTesterResetOpen(false);
      setTesterResetChecked(false);
      const clearedSummary = Object.entries(res.cleared_counts)
        .filter(([, count]) => count > 0)
        .map(([key, count]) => `${count} ${key}`)
        .join(", ");
      setActionNotice(
        `Scoped tester reset complete for ${res.email}${clearedSummary ? `: cleared ${clearedSummary}` : " (no non-seed records to clear)"}. Audit logs and seeded data preserved.`,
      );
      await Promise.all([onRefreshAll(), loadTimeline(selectedUser.id)]);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Unable to reset tester state.";
      setActionError(msg);
    } finally {
      setResettingTester(false);
    }
  }

  async function handleResetEnvironment() {
    if (!envResetChecked) return;
    setResettingEnv(true);
    setActionNotice(null);
    setActionError(null);
    try {
      const res = await resetDeveloperEnvironment(true);
      setConfirmEnvResetOpen(false);
      setEnvResetChecked(false);
      setActionNotice(
        `Full environment reset complete: restored ${res.seeded_counts.employees ?? 0} employees, ${res.seeded_counts.documents ?? 0} documents, and ${res.seeded_counts.tickets ?? 0} tickets.`,
      );
      await onRefreshAll();
      if (selectedUserId) {
        await loadTimeline(selectedUserId);
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Unable to reset environment.";
      setActionError(msg);
    } finally {
      setResettingEnv(false);
    }
  }

  const filteredTimeline = useMemo(() => {
    const entries = timelineData?.timeline ?? [];
    if (stageFilter === "all") return entries;
    return entries.filter((item) => item.entry_type === stageFilter);
  }, [timelineData, stageFilter]);

  return (
    <div style={{ display: "grid", gap: "24px" }}>
      {/* Tester Accounts Overview & Filter Bar */}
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
              Testers &amp; Sessions
            </h2>
            <p style={{ fontSize: "13px", color: "var(--color-body)" }}>
              Select a tester account to inspect session history, operational timeline, manage Acme
              business roles/status, or run a scoped per-tester reset.
            </p>
          </div>
          <div style={{ display: "flex", gap: "12px", fontSize: "13px", flexWrap: "wrap" }} className="mono">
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

        <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", alignItems: "center" }}>
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Filter by name, email, or department..."
            aria-label="Filter testers"
            style={{
              backgroundColor: "var(--color-surface-card)",
              color: "var(--color-ink)",
              border: "1px solid var(--color-hairline-strong)",
              borderRadius: "var(--rounded-md)",
              padding: "8px 12px",
              fontSize: "13px",
              minWidth: "250px",
            }}
          />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter testers by status"
            style={{
              backgroundColor: "var(--color-surface-card)",
              color: "var(--color-ink)",
              border: "1px solid var(--color-hairline-strong)",
              borderRadius: "var(--rounded-md)",
              padding: "8px 12px",
              fontSize: "13px",
            }}
          >
            <option value="">All account statuses</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="PENDING">PENDING</option>
            <option value="DEACTIVATED">DEACTIVATED</option>
          </select>
        </div>

        {actionNotice && (
          <div
            role="status"
            style={{
              backgroundColor: "var(--color-canvas-soft)",
              border: "1px solid var(--color-semantic-success)",
              borderRadius: "var(--rounded-md)",
              padding: "10px 14px",
              fontSize: "13px",
              color: "var(--color-semantic-success)",
            }}
          >
            {actionNotice}
          </div>
        )}

        {actionError && (
          <div
            role="alert"
            style={{
              backgroundColor: "var(--color-canvas-soft)",
              border: "1px solid var(--color-semantic-error)",
              borderRadius: "var(--rounded-md)",
              padding: "10px 14px",
              fontSize: "13px",
              color: "var(--color-semantic-error)",
            }}
          >
            {actionError}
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
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Account</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Status</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Department</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Business Roles</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Active Sessions</th>
                <th style={{ padding: "10px 14px", fontWeight: 600 }}>Inspect</th>
              </tr>
            </thead>
            <tbody>
              {filteredUsers.length > 0 ? (
                filteredUsers.map((u) => {
                  const isSelected = selectedUserId === u.id;
                  const badgeStyle = statusBadgeStyle(u.status);
                  return (
                    <tr
                      key={u.id}
                      onClick={() => setSelectedUserId(u.id)}
                      style={{
                        borderBottom: "1px solid var(--color-hairline-soft)",
                        backgroundColor: isSelected ? "var(--color-canvas-soft)" : "transparent",
                        cursor: "pointer",
                      }}
                    >
                      <td style={{ padding: "10px 14px" }}>
                        <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                          <span style={{ fontWeight: 500, color: "var(--color-ink)" }}>
                            {u.full_name}
                          </span>
                          {u.is_bootstrap_admin && (
                            <span
                              className="mono"
                              style={{
                                fontSize: "11px",
                                padding: "2px 6px",
                                borderRadius: "var(--rounded-pill)",
                                backgroundColor: "var(--color-surface-strong)",
                                color: "var(--color-ink)",
                              }}
                            >
                              bootstrap
                            </span>
                          )}
                        </div>
                        <div className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                          {u.email}
                        </div>
                      </td>
                      <td style={{ padding: "10px 14px" }}>
                        <span
                          className="mono"
                          style={{
                            fontSize: "11px",
                            fontWeight: 600,
                            padding: "3px 8px",
                            borderRadius: "var(--rounded-pill)",
                            border: `1px solid ${badgeStyle.borderColor}`,
                            color: badgeStyle.color,
                          }}
                        >
                          {u.status}
                        </span>
                      </td>
                      <td style={{ padding: "10px 14px", color: "var(--color-body)" }}>
                        {u.department_name ? `${u.department_name} (${u.department_code})` : "—"}
                      </td>
                      <td style={{ padding: "10px 14px" }} className="mono">
                        {u.roles.join(", ") || "None"}
                      </td>
                      <td style={{ padding: "10px 14px" }} className="mono">
                        {u.active_session_count}
                      </td>
                      <td style={{ padding: "10px 14px" }}>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelectedUserId(u.id);
                          }}
                          style={{
                            backgroundColor: isSelected
                              ? "var(--color-ink)"
                              : "var(--color-surface-card)",
                            color: isSelected
                              ? "var(--color-canvas)"
                              : "var(--color-ink)",
                            border: "1px solid var(--color-hairline-strong)",
                            borderRadius: "var(--rounded-md)",
                            padding: "5px 10px",
                            fontSize: "12px",
                            fontWeight: 500,
                            cursor: "pointer",
                          }}
                        >
                          {isSelected ? "Inspecting" : "View Timeline"}
                        </button>
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan={6} style={{ padding: "18px 14px", color: "var(--color-muted)" }}>
                    No tester accounts match the current filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Selected Tester Management & Activity Timeline Panel */}
      {selectedUser && (
        <section
          aria-label="Selected tester management and activity timeline"
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline-strong)",
            borderRadius: "var(--rounded-lg)",
            padding: "20px",
            display: "grid",
            gap: "20px",
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "flex-start",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: "12px",
              borderBottom: "1px solid var(--color-hairline)",
              paddingBottom: "14px",
            }}
          >
            <div style={{ display: "grid", gap: "4px" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
                <h3 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
                  {selectedUser.full_name}
                </h3>
                <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                  {selectedUser.email}
                </span>
              </div>
              <div className="mono" style={{ fontSize: "12px", color: "var(--color-body)" }}>
                User ID: {selectedUser.id} · Status: {selectedUser.status} · Roles:{" "}
                {selectedUser.roles.join(", ") || "None"} · Active Sessions:{" "}
                {selectedUser.active_session_count}
              </div>
            </div>
            <div style={{ display: "flex", gap: "8px" }}>
              <button
                type="button"
                onClick={() => void loadTimeline(selectedUser.id)}
                disabled={timelineLoading}
                style={{
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-ink)",
                  border: "1px solid var(--color-hairline-strong)",
                  borderRadius: "var(--rounded-md)",
                  padding: "6px 12px",
                  fontSize: "12px",
                  fontWeight: 500,
                  cursor: timelineLoading ? "not-allowed" : "pointer",
                }}
              >
                {timelineLoading ? "Loading..." : "Refresh timeline"}
              </button>
              <button
                type="button"
                onClick={() => setSelectedUserId(null)}
                style={{
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-body)",
                  border: "1px solid var(--color-hairline-strong)",
                  borderRadius: "var(--rounded-md)",
                  padding: "6px 12px",
                  fontSize: "12px",
                  cursor: "pointer",
                }}
              >
                Close
              </button>
            </div>
          </div>

          {/* Account Status & Business Role Controls */}
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))",
              gap: "16px",
            }}
          >
            {/* Status Control Card */}
            <div
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-md)",
                padding: "16px",
                display: "grid",
                gap: "12px",
                alignContent: "start",
              }}
            >
              <div style={{ display: "grid", gap: "2px" }}>
                <div style={{ fontSize: "14px", fontWeight: 600, color: "var(--color-ink)" }}>
                  Account Lifecycle Status
                </div>
                <div style={{ fontSize: "12px", color: "var(--color-body)" }}>
                  Moving a tester to PENDING or DEACTIVATED revokes active business sessions
                  immediately.
                </div>
              </div>

              <div style={{ display: "grid", gap: "8px" }}>
                <label style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                  Target Status
                  <select
                    value={draftStatus}
                    onChange={(e) => {
                      setDraftStatus(e.target.value as "ACTIVE" | "DEACTIVATED" | "PENDING");
                      setConfirmStatusOpen(false);
                    }}
                    aria-label="Tester target status"
                    style={{
                      display: "block",
                      width: "100%",
                      marginTop: "4px",
                      backgroundColor: "var(--color-surface-card)",
                      color: "var(--color-ink)",
                      border: "1px solid var(--color-hairline-strong)",
                      borderRadius: "var(--rounded-md)",
                      padding: "8px 10px",
                      fontSize: "13px",
                    }}
                  >
                    <option value="ACTIVE">ACTIVE</option>
                    <option value="PENDING">PENDING</option>
                    <option value="DEACTIVATED">DEACTIVATED</option>
                  </select>
                </label>

                <label style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                  Reason (optional, recorded in audit log)
                  <input
                    type="text"
                    value={statusReason}
                    onChange={(e) => setStatusReason(e.target.value)}
                    placeholder="e.g., Suspended after scenario test"
                    style={{
                      display: "block",
                      width: "100%",
                      marginTop: "4px",
                      backgroundColor: "var(--color-surface-card)",
                      color: "var(--color-ink)",
                      border: "1px solid var(--color-hairline-strong)",
                      borderRadius: "var(--rounded-md)",
                      padding: "8px 10px",
                      fontSize: "13px",
                    }}
                  />
                </label>
              </div>

              {!confirmStatusOpen ? (
                <button
                  type="button"
                  onClick={() => setConfirmStatusOpen(true)}
                  style={{
                    backgroundColor: "var(--color-surface-card)",
                    color: "var(--color-ink)",
                    border: "1px solid var(--color-hairline-strong)",
                    borderRadius: "var(--rounded-md)",
                    padding: "8px 14px",
                    fontSize: "13px",
                    fontWeight: 500,
                    cursor: "pointer",
                    justifySelf: "start",
                  }}
                >
                  Update Status
                </button>
              ) : (
                <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
                  <button
                    type="button"
                    disabled={savingStatus}
                    onClick={() => void handleSaveStatus()}
                    style={{
                      backgroundColor: "var(--color-primary)",
                      color: "var(--color-on-primary)",
                      border: "none",
                      borderRadius: "var(--rounded-md)",
                      padding: "8px 14px",
                      fontSize: "13px",
                      fontWeight: 500,
                      cursor: savingStatus ? "not-allowed" : "pointer",
                    }}
                  >
                    {savingStatus ? "Saving..." : `Confirm ${draftStatus}`}
                  </button>
                  <button
                    type="button"
                    disabled={savingStatus}
                    onClick={() => setConfirmStatusOpen(false)}
                    style={{
                      backgroundColor: "var(--color-surface-card)",
                      color: "var(--color-body)",
                      border: "1px solid var(--color-hairline-strong)",
                      borderRadius: "var(--rounded-md)",
                      padding: "8px 12px",
                      fontSize: "13px",
                      cursor: "pointer",
                    }}
                  >
                    Cancel
                  </button>
                </div>
              )}
            </div>

            {/* Roles & Department Control Card */}
            <div
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-md)",
                padding: "16px",
                display: "grid",
                gap: "12px",
                alignContent: "start",
              }}
            >
              <div style={{ display: "grid", gap: "2px" }}>
                <div style={{ fontSize: "14px", fontWeight: 600, color: "var(--color-ink)" }}>
                  Acme Business Roles &amp; Department
                </div>
                <div style={{ fontSize: "12px", color: "var(--color-body)" }}>
                  Assigns Acme business roles only — Developer access remains strictly isolated.
                </div>
              </div>

              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                {availableRoles.map((roleName) => {
                  const checked = draftRoles.includes(roleName);
                  return (
                    <label
                      key={roleName}
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: "6px",
                        padding: "5px 10px",
                        borderRadius: "var(--rounded-md)",
                        border: "1px solid var(--color-hairline-strong)",
                        backgroundColor: checked
                          ? "var(--color-surface-card)"
                          : "transparent",
                        fontSize: "12px",
                        color: "var(--color-ink)",
                        cursor: "pointer",
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => {
                          toggleDraftRole(roleName);
                          setConfirmRolesOpen(false);
                        }}
                      />
                      {roleName}
                    </label>
                  );
                })}
              </div>

              <label style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                Department
                <select
                  value={draftDepartment}
                  onChange={(e) => {
                    setDraftDepartment(e.target.value);
                    setConfirmRolesOpen(false);
                  }}
                  aria-label="Tester department"
                  style={{
                    display: "block",
                    width: "100%",
                    marginTop: "4px",
                    backgroundColor: "var(--color-surface-card)",
                    color: "var(--color-ink)",
                    border: "1px solid var(--color-hairline-strong)",
                    borderRadius: "var(--rounded-md)",
                    padding: "8px 10px",
                    fontSize: "13px",
                  }}
                >
                  <option value="">Unassigned</option>
                  {availableDepartments.map((dept) => (
                    <option key={dept.code} value={dept.code}>
                      {dept.name} ({dept.code})
                    </option>
                  ))}
                </select>
              </label>

              {!confirmRolesOpen ? (
                <button
                  type="button"
                  onClick={() => setConfirmRolesOpen(true)}
                  style={{
                    backgroundColor: "var(--color-surface-card)",
                    color: "var(--color-ink)",
                    border: "1px solid var(--color-hairline-strong)",
                    borderRadius: "var(--rounded-md)",
                    padding: "8px 14px",
                    fontSize: "13px",
                    fontWeight: 500,
                    cursor: "pointer",
                    justifySelf: "start",
                  }}
                >
                  Save Roles &amp; Department
                </button>
              ) : (
                <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
                  <button
                    type="button"
                    disabled={savingRoles}
                    onClick={() => void handleSaveRoles()}
                    style={{
                      backgroundColor: "var(--color-primary)",
                      color: "var(--color-on-primary)",
                      border: "none",
                      borderRadius: "var(--rounded-md)",
                      padding: "8px 14px",
                      fontSize: "13px",
                      fontWeight: 500,
                      cursor: savingRoles ? "not-allowed" : "pointer",
                    }}
                  >
                    {savingRoles ? "Saving..." : "Confirm Role Assignment"}
                  </button>
                  <button
                    type="button"
                    disabled={savingRoles}
                    onClick={() => setConfirmRolesOpen(false)}
                    style={{
                      backgroundColor: "var(--color-surface-card)",
                      color: "var(--color-body)",
                      border: "1px solid var(--color-hairline-strong)",
                      borderRadius: "var(--rounded-md)",
                      padding: "8px 12px",
                      fontSize: "13px",
                      cursor: "pointer",
                    }}
                  >
                    Cancel
                  </button>
                </div>
              )}
            </div>
          </div>

          {/* Scoped Per-Tester Reset & Full Environment Reset */}
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))",
              gap: "16px",
            }}
          >
            {/* Scoped Tester Reset */}
            <div
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-md)",
                padding: "16px",
                display: "grid",
                gap: "10px",
                alignContent: "start",
              }}
            >
              <div style={{ fontSize: "14px", fontWeight: 600, color: "var(--color-ink)" }}>
                Reset Tester State ({selectedUser.email})
              </div>
              <div style={{ fontSize: "12px", color: "var(--color-body)", lineHeight: 1.5 }}>
                Scoped reset: clears only this tester&apos;s conversations, messages, memories,
                approvals, active sessions, non-seed agent/tool/sandbox rows, and tester-created
                business records. Preserves canonical seeded data, other testers, and audit logs.
              </div>

              {!confirmTesterResetOpen ? (
                <button
                  type="button"
                  onClick={() => {
                    setConfirmTesterResetOpen(true);
                    setTesterResetChecked(false);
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
                    justifySelf: "start",
                  }}
                >
                  Reset Tester State
                </button>
              ) : (
                <div
                  style={{
                    border: "1px solid var(--color-semantic-error)",
                    borderRadius: "var(--rounded-md)",
                    padding: "12px",
                    display: "grid",
                    gap: "10px",
                    backgroundColor: "var(--color-surface-card)",
                  }}
                >
                  <label
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: "8px",
                      fontSize: "12px",
                      color: "var(--color-ink)",
                      cursor: "pointer",
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={testerResetChecked}
                      onChange={(e) => setTesterResetChecked(e.target.checked)}
                    />
                    Confirm resetting test-created state and active sessions for {selectedUser.email}.
                  </label>
                  <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      disabled={!testerResetChecked || resettingTester}
                      onClick={() => void handleResetTester()}
                      style={{
                        backgroundColor: testerResetChecked
                          ? "var(--color-semantic-error)"
                          : "var(--color-surface-strong)",
                        color: testerResetChecked ? "var(--color-on-primary)" : "var(--color-muted)",
                        border: "none",
                        borderRadius: "var(--rounded-md)",
                        padding: "7px 12px",
                        fontSize: "12px",
                        fontWeight: 600,
                        cursor: testerResetChecked && !resettingTester ? "pointer" : "not-allowed",
                      }}
                    >
                      {resettingTester ? "Resetting..." : "Confirm Tester Reset"}
                    </button>
                    <button
                      type="button"
                      disabled={resettingTester}
                      onClick={() => {
                        setConfirmTesterResetOpen(false);
                        setTesterResetChecked(false);
                      }}
                      style={{
                        backgroundColor: "var(--color-surface-card)",
                        color: "var(--color-ink)",
                        border: "1px solid var(--color-hairline-strong)",
                        borderRadius: "var(--rounded-md)",
                        padding: "7px 12px",
                        fontSize: "12px",
                        cursor: "pointer",
                      }}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Full Environment Reset */}
            <div
              style={{
                backgroundColor: "var(--color-canvas-soft)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-md)",
                padding: "16px",
                display: "grid",
                gap: "10px",
                alignContent: "start",
              }}
            >
              <div style={{ fontSize: "14px", fontWeight: 600, color: "var(--color-ink)" }}>
                Reset Environment (All Testers)
              </div>
              <div style={{ fontSize: "12px", color: "var(--color-body)", lineHeight: 1.5 }}>
                Global reset: restores all seeded Acme Technologies records and clears all testers&apos;
                conversations, memories, approvals, active sessions, and non-seed accounts.
                Preserves Developer accounts, bootstrap Super Admin, and audit logs.
              </div>

              {!confirmEnvResetOpen ? (
                <button
                  type="button"
                  onClick={() => {
                    setConfirmEnvResetOpen(true);
                    setEnvResetChecked(false);
                  }}
                  style={{
                    backgroundColor: "var(--color-surface-card)",
                    color: "var(--color-semantic-error)",
                    border: "1px solid var(--color-semantic-error)",
                    borderRadius: "var(--rounded-md)",
                    padding: "8px 14px",
                    fontSize: "13px",
                    fontWeight: 600,
                    cursor: "pointer",
                    justifySelf: "start",
                  }}
                >
                  Reset Environment
                </button>
              ) : (
                <div
                  style={{
                    border: "1px solid var(--color-semantic-error)",
                    borderRadius: "var(--rounded-md)",
                    padding: "12px",
                    display: "grid",
                    gap: "10px",
                    backgroundColor: "var(--color-surface-card)",
                  }}
                >
                  <label
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: "8px",
                      fontSize: "12px",
                      color: "var(--color-ink)",
                      cursor: "pointer",
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={envResetChecked}
                      onChange={(e) => setEnvResetChecked(e.target.checked)}
                    />
                    Confirm full environment reset across all tester accounts and baseline data.
                  </label>
                  <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      disabled={!envResetChecked || resettingEnv}
                      onClick={() => void handleResetEnvironment()}
                      style={{
                        backgroundColor: envResetChecked
                          ? "var(--color-semantic-error)"
                          : "var(--color-surface-strong)",
                        color: envResetChecked ? "var(--color-on-primary)" : "var(--color-muted)",
                        border: "none",
                        borderRadius: "var(--rounded-md)",
                        padding: "7px 12px",
                        fontSize: "12px",
                        fontWeight: 600,
                        cursor: envResetChecked && !resettingEnv ? "pointer" : "not-allowed",
                      }}
                    >
                      {resettingEnv ? "Resetting..." : "Confirm Environment Reset"}
                    </button>
                    <button
                      type="button"
                      disabled={resettingEnv}
                      onClick={() => {
                        setConfirmEnvResetOpen(false);
                        setEnvResetChecked(false);
                      }}
                      style={{
                        backgroundColor: "var(--color-surface-card)",
                        color: "var(--color-ink)",
                        border: "1px solid var(--color-hairline-strong)",
                        borderRadius: "var(--rounded-md)",
                        padding: "7px 12px",
                        fontSize: "12px",
                        cursor: "pointer",
                      }}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Operational Activity Timeline */}
          <div style={{ display: "grid", gap: "12px" }}>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: "12px",
              }}
            >
              <div style={{ display: "grid", gap: "2px" }}>
                <h4 style={{ fontSize: "15px", fontWeight: 600, color: "var(--color-ink)" }}>
                  Tester Activity Timeline
                </h4>
                {timelineData && (
                  <div className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                    {timelineData.sessions.length} sessions · {timelineData.conversations.length}{" "}
                    conversations · {timelineData.agent_invocations.length} agent runs ·{" "}
                    {timelineData.tool_executions.length} tool calls · {timelineData.approvals.length}{" "}
                    approvals · {timelineData.sandbox_jobs.length} sandbox jobs ·{" "}
                    {timelineData.audit_events.length} audit events
                  </div>
                )}
              </div>

              <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                {(
                  [
                    { id: "timeline", label: "Unified Timeline" },
                    { id: "sessions", label: "Sessions" },
                    { id: "conversations", label: "Conversations" },
                  ] as const
                ).map((mode) => {
                  const active = viewMode === mode.id;
                  return (
                    <button
                      key={mode.id}
                      type="button"
                      onClick={() => setViewMode(mode.id)}
                      style={{
                        backgroundColor: active
                          ? "var(--color-ink)"
                          : "var(--color-surface-card)",
                        color: active ? "var(--color-canvas)" : "var(--color-ink)",
                        border: "1px solid var(--color-hairline-strong)",
                        borderRadius: "var(--rounded-md)",
                        padding: "5px 10px",
                        fontSize: "12px",
                        fontWeight: 500,
                        cursor: "pointer",
                      }}
                    >
                      {mode.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {timelineLoading && !timelineData ? (
              <div style={{ fontSize: "13px", color: "var(--color-muted)", padding: "12px 0" }}>
                Loading tester operational timeline...
              </div>
            ) : timelineData ? (
              viewMode === "timeline" ? (
                <div style={{ display: "grid", gap: "10px" }}>
                  <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      onClick={() => setStageFilter("all")}
                      style={{
                        backgroundColor:
                          stageFilter === "all"
                            ? "var(--color-ink)"
                            : "var(--color-surface-card)",
                        color:
                          stageFilter === "all" ? "var(--color-canvas)" : "var(--color-ink)",
                        border: "1px solid var(--color-hairline-strong)",
                        borderRadius: "var(--rounded-pill)",
                        padding: "4px 10px",
                        fontSize: "11px",
                        fontWeight: 600,
                        letterSpacing: "0.06em",
                        textTransform: "uppercase",
                        cursor: "pointer",
                      }}
                    >
                      All ({timelineData.timeline.length})
                    </button>
                    {(Object.keys(TIMELINE_STAGE_STYLE) as DeveloperTesterTimelineEntryType[]).map(
                      (stage) => {
                        const styleToken = TIMELINE_STAGE_STYLE[stage];
                        const count = timelineData.timeline.filter(
                          (item) => item.entry_type === stage,
                        ).length;
                        const active = stageFilter === stage;
                        return (
                          <button
                            key={stage}
                            type="button"
                            onClick={() => setStageFilter(stage)}
                            style={{
                              backgroundColor: active ? styleToken.bg : "var(--color-surface-card)",
                              color: active ? styleToken.fg : "var(--color-body)",
                              border: "1px solid var(--color-hairline-strong)",
                              borderRadius: "var(--rounded-pill)",
                              padding: "4px 10px",
                              fontSize: "11px",
                              fontWeight: 600,
                              letterSpacing: "0.06em",
                              textTransform: "uppercase",
                              cursor: "pointer",
                            }}
                          >
                            {styleToken.label} ({count})
                          </button>
                        );
                      },
                    )}
                  </div>

                  {filteredTimeline.length > 0 ? (
                    <div style={{ display: "grid", gap: "8px" }}>
                      {filteredTimeline.map((entry) => {
                        const pill = TIMELINE_STAGE_STYLE[entry.entry_type];
                        const expanded = Boolean(expandedEntryIds[entry.entry_id]);
                        return (
                          <div
                            key={entry.entry_id}
                            style={{
                              backgroundColor: "var(--color-canvas-soft)",
                              border: "1px solid var(--color-hairline)",
                              borderRadius: "var(--rounded-md)",
                              padding: "12px 14px",
                              display: "grid",
                              gap: "8px",
                            }}
                          >
                            <div
                              style={{
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "space-between",
                                gap: "10px",
                                flexWrap: "wrap",
                              }}
                            >
                              <div
                                style={{
                                  display: "flex",
                                  alignItems: "center",
                                  gap: "8px",
                                  flexWrap: "wrap",
                                }}
                              >
                                <span
                                  style={{
                                    backgroundColor: pill.bg,
                                    color: pill.fg,
                                    borderRadius: "var(--rounded-pill)",
                                    padding: "3px 9px",
                                    fontSize: "11px",
                                    fontWeight: 600,
                                    letterSpacing: "0.06em",
                                    textTransform: "uppercase",
                                  }}
                                >
                                  {pill.label}
                                </span>
                                <span style={{ fontSize: "13px", fontWeight: 600, color: "var(--color-ink)" }}>
                                  {entry.title}
                                </span>
                                {entry.status && (
                                  <span
                                    className="mono"
                                    style={{ fontSize: "12px", color: "var(--color-body)" }}
                                  >
                                    {entry.status}
                                  </span>
                                )}
                              </div>
                              <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                                {entry.correlation_id && (
                                  <button
                                    type="button"
                                    className="mono"
                                    onClick={() => onInspectTrace(entry.correlation_id!)}
                                    style={{
                                      backgroundColor: "var(--color-surface-card)",
                                      color: "var(--color-ink)",
                                      border: "1px solid var(--color-hairline-strong)",
                                      borderRadius: "var(--rounded-sm)",
                                      padding: "2px 8px",
                                      fontSize: "11px",
                                      cursor: "pointer",
                                    }}
                                  >
                                    trace:{entry.correlation_id.slice(0, 12)}
                                  </button>
                                )}
                                <span
                                  className="mono"
                                  style={{ fontSize: "11px", color: "var(--color-muted)" }}
                                >
                                  {new Date(entry.timestamp).toLocaleString()}
                                </span>
                                <button
                                  type="button"
                                  onClick={() =>
                                    setExpandedEntryIds((prev) => ({
                                      ...prev,
                                      [entry.entry_id]: !prev[entry.entry_id],
                                    }))
                                  }
                                  style={{
                                    backgroundColor: "transparent",
                                    color: "var(--color-body)",
                                    border: "1px solid var(--color-hairline-strong)",
                                    borderRadius: "var(--rounded-sm)",
                                    padding: "2px 8px",
                                    fontSize: "11px",
                                    cursor: "pointer",
                                  }}
                                >
                                  {expanded ? "Hide" : "Details"}
                                </button>
                              </div>
                            </div>

                            {entry.summary && (
                              <div style={{ fontSize: "13px", color: "var(--color-body)" }}>
                                {entry.summary}
                              </div>
                            )}

                            {expanded && (
                              <pre
                                className="mono"
                                style={{
                                  margin: 0,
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
                      })}
                    </div>
                  ) : (
                    <div style={{ fontSize: "13px", color: "var(--color-muted)" }}>
                      No operational timeline entries recorded for this tester yet.
                    </div>
                  )}
                </div>
              ) : viewMode === "sessions" ? (
                <div
                  style={{
                    border: "1px solid var(--color-hairline)",
                    borderRadius: "var(--rounded-md)",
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
                        <th style={{ padding: "8px 12px", fontWeight: 600 }}>Session ID</th>
                        <th style={{ padding: "8px 12px", fontWeight: 600 }}>State</th>
                        <th style={{ padding: "8px 12px", fontWeight: 600 }}>IP / User-Agent</th>
                        <th style={{ padding: "8px 12px", fontWeight: 600 }}>Created</th>
                        <th style={{ padding: "8px 12px", fontWeight: 600 }}>Expires</th>
                      </tr>
                    </thead>
                    <tbody>
                      {timelineData.sessions.length > 0 ? (
                        timelineData.sessions.map((s) => (
                          <tr
                            key={s.id}
                            style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}
                          >
                            <td className="mono" style={{ padding: "8px 12px", fontSize: "12px" }}>
                              {s.id}
                            </td>
                            <td className="mono" style={{ padding: "8px 12px", fontSize: "12px" }}>
                              {s.is_active
                                ? "ACTIVE"
                                : s.revoked_at
                                  ? "REVOKED"
                                  : "EXPIRED"}
                            </td>
                            <td style={{ padding: "8px 12px", fontSize: "12px", color: "var(--color-body)" }}>
                              <div>{s.ip_address ?? "—"}</div>
                              <div className="mono" style={{ fontSize: "11px", color: "var(--color-muted)" }}>
                                {s.user_agent ?? "—"}
                              </div>
                            </td>
                            <td className="mono" style={{ padding: "8px 12px", fontSize: "12px" }}>
                              {new Date(s.created_at).toLocaleString()}
                            </td>
                            <td className="mono" style={{ padding: "8px 12px", fontSize: "12px" }}>
                              {new Date(s.expires_at).toLocaleString()}
                            </td>
                          </tr>
                        ))
                      ) : (
                        <tr>
                          <td colSpan={5} style={{ padding: "14px 12px", color: "var(--color-muted)" }}>
                            No session history recorded for this tester.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div
                  style={{
                    border: "1px solid var(--color-hairline)",
                    borderRadius: "var(--rounded-md)",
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
                        <th style={{ padding: "8px 12px", fontWeight: 600 }}>Conversation</th>
                        <th style={{ padding: "8px 12px", fontWeight: 600 }}>Messages</th>
                        <th style={{ padding: "8px 12px", fontWeight: 600 }}>Updated</th>
                      </tr>
                    </thead>
                    <tbody>
                      {timelineData.conversations.length > 0 ? (
                        timelineData.conversations.map((c) => (
                          <tr
                            key={c.id}
                            style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}
                          >
                            <td style={{ padding: "8px 12px" }}>
                              <div style={{ fontWeight: 500, color: "var(--color-ink)" }}>
                                {c.title}
                              </div>
                              <div className="mono" style={{ fontSize: "11px", color: "var(--color-muted)" }}>
                                {c.id}
                              </div>
                            </td>
                            <td className="mono" style={{ padding: "8px 12px" }}>
                              {c.message_count}
                            </td>
                            <td className="mono" style={{ padding: "8px 12px", fontSize: "12px" }}>
                              {new Date(c.updated_at).toLocaleString()}
                            </td>
                          </tr>
                        ))
                      ) : (
                        <tr>
                          <td colSpan={3} style={{ padding: "14px 12px", color: "var(--color-muted)" }}>
                            No conversations recorded for this tester.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )
            ) : null}
          </div>
        </section>
      )}
    </div>
  );
}
