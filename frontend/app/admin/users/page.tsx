"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AppShell } from "@/components/AppShell";
import {
  AccessRecoveryResponse,
  activateAdminUser,
  AdminCatalog,
  AdminUserDetail,
  ApiError,
  assignUserDepartment,
  assignUserRoles,
  AuditEventItem,
  deactivateAdminUser,
  fetchAdminCatalog,
  fetchAdminUsers,
  fetchUserAudit,
  initiateAccessRecovery,
  reactivateAdminUser,
  removePermissionOverride,
  setPermissionOverride,
  UserIdentity,
} from "@/lib/api";

const STATUS_FILTERS = ["ALL", "PENDING", "ACTIVE", "DEACTIVATED"] as const;

function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, { bg: string; fg: string; border: string }> = {
    ACTIVE: {
      bg: "var(--color-canvas-soft)",
      fg: "var(--color-semantic-success)",
      border: "var(--color-semantic-success)",
    },
    PENDING: {
      bg: "var(--color-surface-strong)",
      fg: "var(--color-ink)",
      border: "var(--color-hairline-strong)",
    },
    DEACTIVATED: {
      bg: "var(--color-canvas-soft)",
      fg: "var(--color-semantic-error)",
      border: "var(--color-semantic-error)",
    },
  };
  const s = styles[status] ?? {
    bg: "var(--color-surface-strong)",
    fg: "var(--color-ink)",
    border: "var(--color-hairline)",
  };
  return (
    <span
      style={{
        fontSize: "11px",
        fontWeight: 600,
        letterSpacing: "0.88px",
        textTransform: "uppercase",
        padding: "4px 10px",
        borderRadius: "var(--rounded-pill)",
        backgroundColor: s.bg,
        color: s.fg,
        border: `1px solid ${s.border}`,
      }}
    >
      {status}
    </span>
  );
}

function AdminUsersWorkspace({ currentUser }: { currentUser: UserIdentity }) {
  const canRead = currentUser.permissions.includes("admin.user:read:all");
  const canManage = currentUser.permissions.includes("admin.user:manage:all");
  const canAssignRoles = currentUser.permissions.includes("admin.role:assign:all");

  const [catalog, setCatalog] = useState<AdminCatalog | null>(null);
  const [users, setUsers] = useState<AdminUserDetail[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [roleFilter, setRoleFilter] = useState<string>("");
  const [deptFilter, setDeptFilter] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [draftRoles, setDraftRoles] = useState<string[]>([]);
  const [draftDept, setDraftDept] = useState<string>("");
  const [overridePerm, setOverridePerm] = useState<string>("");
  const [overrideEffect, setOverrideEffect] = useState<"ALLOW" | "DENY">("ALLOW");
  const [overrideReason, setOverrideReason] = useState<string>("");
  const [recoveryInfo, setRecoveryInfo] = useState<AccessRecoveryResponse | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);

  const selectedUser = useMemo(
    () => users.find((u) => u.id === selectedId) ?? null,
    [users, selectedId],
  );

  const loadData = useCallback(async () => {
    if (!canRead) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [catRes, usersRes] = await Promise.all([
        fetchAdminCatalog(),
        fetchAdminUsers({
          status: statusFilter === "ALL" ? undefined : statusFilter,
          role: roleFilter || undefined,
          department_code: deptFilter || undefined,
          search: search.trim() || undefined,
        }),
      ]);
      setCatalog(catRes);
      setUsers(usersRes.users);
      if (catRes.permissions.length > 0 && !overridePerm) {
        setOverridePerm(catRes.permissions[0].code);
      }
      setSelectedId((prev) => {
        if (prev && usersRes.users.some((u) => u.id === prev)) return prev;
        return usersRes.users[0]?.id ?? null;
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load admin workspace.");
    } finally {
      setLoading(false);
    }
  }, [canRead, statusFilter, roleFilter, deptFilter, search, overridePerm]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    if (!selectedUser) {
      setAuditEvents([]);
      return;
    }
    setDraftRoles(selectedUser.roles.length > 0 ? selectedUser.roles : ["Employee"]);
    setDraftDept(selectedUser.department?.code ?? "");
    setRecoveryInfo(null);
    fetchUserAudit(selectedUser.id)
      .then((res) => setAuditEvents(res.events))
      .catch(() => setAuditEvents([]));
  }, [selectedUser]);

  if (!canRead) {
    return (
      <section
        style={{
          backgroundColor: "var(--color-surface-card)",
          border: "1px solid var(--color-hairline)",
          borderRadius: "var(--rounded-lg)",
          padding: "32px",
        }}
      >
        <h1 style={{ fontSize: "26px", fontWeight: 400, letterSpacing: "-0.325px", margin: 0 }}>
          Access restricted
        </h1>
        <p style={{ color: "var(--color-body)", fontSize: "14px", marginTop: "8px" }}>
          Your account does not hold the <code className="mono">admin.user:read:all</code>{" "}
          permission required for Super Admin account management.
        </p>
      </section>
    );
  }

  function applyUpdatedUser(updated: AdminUserDetail, message: string) {
    setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
    setNotice(message);
    setError(null);
    fetchUserAudit(updated.id)
      .then((res) => setAuditEvents(res.events))
      .catch(() => {});
  }

  async function runAction(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Action failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "grid", gap: "24px" }}>
      <section
        style={{
          backgroundColor: "var(--color-surface-card)",
          border: "1px solid var(--color-hairline)",
          borderRadius: "var(--rounded-lg)",
          padding: "24px",
        }}
      >
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-end",
            flexWrap: "wrap",
            gap: "16px",
          }}
        >
          <div>
            <div
              style={{
                fontSize: "11px",
                fontWeight: 600,
                letterSpacing: "0.88px",
                textTransform: "uppercase",
                color: "var(--color-muted)",
              }}
            >
              Super Admin · RBAC & Identity
            </div>
            <h1
              style={{
                fontSize: "36px",
                fontWeight: 400,
                letterSpacing: "-0.72px",
                margin: "6px 0 0",
              }}
            >
              Account &amp; Role Management
            </h1>
          </div>
          <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
            {STATUS_FILTERS.map((st) => {
              const active = statusFilter === st;
              return (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStatusFilter(st)}
                  style={{
                    height: "36px",
                    padding: "0 14px",
                    borderRadius: "var(--rounded-md)",
                    border: active
                      ? "1px solid var(--color-ink)"
                      : "1px solid var(--color-hairline-strong)",
                    backgroundColor: active ? "var(--color-ink)" : "var(--color-surface-card)",
                    color: active ? "var(--color-canvas)" : "var(--color-ink)",
                    fontSize: "13px",
                    fontWeight: 500,
                    cursor: "pointer",
                  }}
                >
                  {st}
                </button>
              );
            })}
          </div>
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "minmax(0, 1fr) 180px 180px",
            gap: "12px",
            marginTop: "16px",
          }}
        >
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name or email..."
            style={{
              height: "44px",
              padding: "12px 16px",
              borderRadius: "var(--rounded-md)",
              border: "1px solid var(--color-hairline-strong)",
              backgroundColor: "var(--color-surface-card)",
              fontSize: "14px",
            }}
          />
          <select
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            style={{
              height: "44px",
              padding: "0 12px",
              borderRadius: "var(--rounded-md)",
              border: "1px solid var(--color-hairline-strong)",
              backgroundColor: "var(--color-surface-card)",
              fontSize: "14px",
            }}
          >
            <option value="">All roles</option>
            {catalog?.roles.map((r) => (
              <option key={r.id} value={r.name}>
                {r.name}
              </option>
            ))}
          </select>
          <select
            value={deptFilter}
            onChange={(e) => setDeptFilter(e.target.value)}
            style={{
              height: "44px",
              padding: "0 12px",
              borderRadius: "var(--rounded-md)",
              border: "1px solid var(--color-hairline-strong)",
              backgroundColor: "var(--color-surface-card)",
              fontSize: "14px",
            }}
          >
            <option value="">All departments</option>
            {catalog?.departments.map((d) => (
              <option key={d.id} value={d.code}>
                {d.code} — {d.name}
              </option>
            ))}
          </select>
        </div>

        {error && (
          <div
            role="alert"
            style={{
              marginTop: "14px",
              padding: "10px 14px",
              borderRadius: "var(--rounded-md)",
              border: "1px solid var(--color-semantic-error)",
              color: "var(--color-semantic-error)",
              fontSize: "13px",
            }}
          >
            {error}
          </div>
        )}
        {notice && (
          <div
            style={{
              marginTop: "14px",
              padding: "10px 14px",
              borderRadius: "var(--rounded-md)",
              border: "1px solid var(--color-semantic-success)",
              color: "var(--color-semantic-success)",
              fontSize: "13px",
            }}
          >
            {notice}
          </div>
        )}
      </section>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "340px minmax(0, 1fr)",
          gap: "24px",
          alignItems: "start",
        }}
      >
        <section
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "12px",
            display: "grid",
            gap: "6px",
          }}
        >
          <div
            style={{
              padding: "6px 8px",
              fontSize: "11px",
              fontWeight: 600,
              letterSpacing: "0.88px",
              textTransform: "uppercase",
              color: "var(--color-muted)",
            }}
          >
            {loading ? "Loading accounts..." : `${users.length} account(s)`}
          </div>
          {users.map((u) => {
            const isSelected = u.id === selectedUser?.id;
            return (
              <button
                key={u.id}
                type="button"
                onClick={() => setSelectedId(u.id)}
                style={{
                  textAlign: "left",
                  padding: "12px",
                  borderRadius: "var(--rounded-md)",
                  border: isSelected
                    ? "1px solid var(--color-ink)"
                    : "1px solid var(--color-hairline-soft)",
                  backgroundColor: isSelected
                    ? "var(--color-canvas)"
                    : "var(--color-surface-card)",
                  cursor: "pointer",
                  display: "grid",
                  gap: "6px",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "8px",
                  }}
                >
                  <span style={{ fontSize: "14px", fontWeight: 600, color: "var(--color-ink)" }}>
                    {u.full_name}
                  </span>
                  <StatusBadge status={u.status} />
                </div>
                <div className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                  {u.email}
                </div>
                <div style={{ fontSize: "12px", color: "var(--color-body)" }}>
                  {u.roles.join(", ") || "No role assigned"}
                  {u.department ? ` · ${u.department.code}` : ""}
                </div>
              </button>
            );
          })}
          {!loading && users.length === 0 && (
            <div style={{ padding: "16px", fontSize: "13px", color: "var(--color-muted)" }}>
              No user accounts match the current filter.
            </div>
          )}
        </section>

        {selectedUser && (
          <section style={{ display: "grid", gap: "20px" }}>
            <div
              style={{
                backgroundColor: "var(--color-surface-card)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-lg)",
                padding: "24px",
                display: "grid",
                gap: "16px",
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  gap: "16px",
                  flexWrap: "wrap",
                }}
              >
                <div>
                  <h2 style={{ fontSize: "22px", fontWeight: 400, letterSpacing: "-0.11px", margin: 0 }}>
                    {selectedUser.full_name}
                  </h2>
                  <div
                    className="mono"
                    style={{ fontSize: "13px", color: "var(--color-muted)", marginTop: "4px" }}
                  >
                    {selectedUser.email} · active sessions: {selectedUser.active_session_count}
                  </div>
                </div>
                <StatusBadge status={selectedUser.status} />
              </div>

              {canManage && (
                <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
                  {selectedUser.status === "PENDING" && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        runAction(async () => {
                          const updated = await activateAdminUser(selectedUser.id, {
                            roles: draftRoles.length > 0 ? draftRoles : ["Employee"],
                            department_code: draftDept || null,
                          });
                          applyUpdatedUser(updated, `Activated ${updated.email}.`);
                        })
                      }
                      style={{
                        backgroundColor: "var(--color-primary)",
                        color: "var(--color-on-primary)",
                        border: "none",
                        borderRadius: "var(--rounded-md)",
                        padding: "10px 18px",
                        height: "40px",
                        fontSize: "14px",
                        fontWeight: 500,
                        cursor: busy ? "not-allowed" : "pointer",
                      }}
                    >
                      Approve &amp; Activate
                    </button>
                  )}

                  {selectedUser.status === "ACTIVE" && selectedUser.id !== currentUser.id && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        runAction(async () => {
                          const updated = await deactivateAdminUser(selectedUser.id);
                          applyUpdatedUser(
                            updated,
                            `Deactivated ${updated.email} and revoked active sessions.`,
                          );
                        })
                      }
                      style={{
                        backgroundColor: "var(--color-surface-card)",
                        color: "var(--color-semantic-error)",
                        border: "1px solid var(--color-semantic-error)",
                        borderRadius: "var(--rounded-md)",
                        padding: "9px 17px",
                        height: "40px",
                        fontSize: "14px",
                        fontWeight: 500,
                        cursor: busy ? "not-allowed" : "pointer",
                      }}
                    >
                      Deactivate Account
                    </button>
                  )}

                  {selectedUser.status === "DEACTIVATED" && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        runAction(async () => {
                          const updated = await reactivateAdminUser(selectedUser.id);
                          applyUpdatedUser(updated, `Reactivated ${updated.email}.`);
                        })
                      }
                      style={{
                        backgroundColor: "var(--color-primary)",
                        color: "var(--color-on-primary)",
                        border: "none",
                        borderRadius: "var(--rounded-md)",
                        padding: "10px 18px",
                        height: "40px",
                        fontSize: "14px",
                        fontWeight: 500,
                        cursor: busy ? "not-allowed" : "pointer",
                      }}
                    >
                      Reactivate Account
                    </button>
                  )}

                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      runAction(async () => {
                        const res = await initiateAccessRecovery(selectedUser.id);
                        setRecoveryInfo(res);
                        setNotice(
                          `Access recovery initiated for ${res.email} (${res.revoked_sessions} session(s) revoked).`,
                        );
                        loadData();
                      })
                    }
                    style={{
                      backgroundColor: "var(--color-surface-card)",
                      color: "var(--color-ink)",
                      border: "1px solid var(--color-hairline-strong)",
                      borderRadius: "var(--rounded-md)",
                      padding: "9px 17px",
                      height: "40px",
                      fontSize: "14px",
                      fontWeight: 500,
                      cursor: busy ? "not-allowed" : "pointer",
                    }}
                  >
                    Initiate Access Recovery
                  </button>
                </div>
              )}

              {recoveryInfo && (
                <div
                  style={{
                    backgroundColor: "var(--color-canvas-soft)",
                    border: "1px solid var(--color-hairline)",
                    borderRadius: "var(--rounded-md)",
                    padding: "14px",
                    fontSize: "13px",
                  }}
                >
                  <div>Temporary recovery password (shown once):</div>
                  <code className="mono" style={{ fontSize: "14px", fontWeight: 600 }}>
                    {recoveryInfo.temporary_password}
                  </code>
                </div>
              )}
            </div>

            <div
              style={{
                backgroundColor: "var(--color-surface-card)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-lg)",
                padding: "24px",
                display: "grid",
                gap: "16px",
              }}
            >
              <h3 style={{ fontSize: "18px", fontWeight: 600, margin: 0 }}>
                Roles &amp; Department
              </h3>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "10px" }}>
                {catalog?.roles.map((r) => {
                  const checked = draftRoles.includes(r.name);
                  return (
                    <label
                      key={r.id}
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: "8px",
                        padding: "8px 12px",
                        borderRadius: "var(--rounded-md)",
                        border: "1px solid var(--color-hairline)",
                        backgroundColor: "var(--color-canvas-soft)",
                        fontSize: "13px",
                        cursor: "pointer",
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={!canAssignRoles}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setDraftRoles((prev) => [...prev, r.name]);
                          } else {
                            setDraftRoles((prev) => prev.filter((name) => name !== r.name));
                          }
                        }}
                      />
                      {r.name}
                    </label>
                  );
                })}
              </div>

              <div style={{ display: "flex", gap: "12px", flexWrap: "wrap", alignItems: "center" }}>
                <select
                  value={draftDept}
                  disabled={!canManage}
                  onChange={(e) => setDraftDept(e.target.value)}
                  style={{
                    height: "40px",
                    padding: "0 12px",
                    borderRadius: "var(--rounded-md)",
                    border: "1px solid var(--color-hairline-strong)",
                    backgroundColor: "var(--color-canvas-soft)",
                    fontSize: "14px",
                  }}
                >
                  <option value="">No department</option>
                  {catalog?.departments.map((d) => (
                    <option key={d.id} value={d.code}>
                      {d.code} — {d.name}
                    </option>
                  ))}
                </select>

                {canAssignRoles && (
                  <button
                    type="button"
                    disabled={busy || draftRoles.length === 0}
                    onClick={() =>
                      runAction(async () => {
                        const updated = await assignUserRoles(selectedUser.id, draftRoles);
                        applyUpdatedUser(updated, `Updated roles for ${updated.email}.`);
                      })
                    }
                    style={{
                      backgroundColor: "var(--color-surface-card)",
                      color: "var(--color-ink)",
                      border: "1px solid var(--color-hairline-strong)",
                      borderRadius: "var(--rounded-md)",
                      padding: "9px 17px",
                      height: "40px",
                      fontSize: "14px",
                      fontWeight: 500,
                      cursor: busy ? "not-allowed" : "pointer",
                    }}
                  >
                    Save Roles
                  </button>
                )}

                {canManage && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      runAction(async () => {
                        const updated = await assignUserDepartment(
                          selectedUser.id,
                          draftDept || null,
                        );
                        applyUpdatedUser(updated, `Updated department for ${updated.email}.`);
                      })
                    }
                    style={{
                      backgroundColor: "var(--color-surface-card)",
                      color: "var(--color-ink)",
                      border: "1px solid var(--color-hairline-strong)",
                      borderRadius: "var(--rounded-md)",
                      padding: "9px 17px",
                      height: "40px",
                      fontSize: "14px",
                      fontWeight: 500,
                      cursor: busy ? "not-allowed" : "pointer",
                    }}
                  >
                    Save Department
                  </button>
                )}
              </div>
            </div>

            <div
              style={{
                backgroundColor: "var(--color-surface-card)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-lg)",
                padding: "24px",
                display: "grid",
                gap: "16px",
              }}
            >
              <h3 style={{ fontSize: "18px", fontWeight: 600, margin: 0 }}>
                Permission Overrides &amp; Effective Permissions
              </h3>

              {canAssignRoles && (
                <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                  <select
                    value={overridePerm}
                    onChange={(e) => setOverridePerm(e.target.value)}
                    className="mono"
                    style={{
                      height: "40px",
                      padding: "0 12px",
                      borderRadius: "var(--rounded-md)",
                      border: "1px solid var(--color-hairline-strong)",
                      backgroundColor: "var(--color-canvas-soft)",
                      fontSize: "13px",
                      flex: "1 1 220px",
                    }}
                  >
                    {catalog?.permissions.map((p) => (
                      <option key={p.id} value={p.code}>
                        {p.code}
                      </option>
                    ))}
                  </select>
                  <select
                    value={overrideEffect}
                    onChange={(e) => setOverrideEffect(e.target.value as "ALLOW" | "DENY")}
                    style={{
                      height: "40px",
                      padding: "0 12px",
                      borderRadius: "var(--rounded-md)",
                      border: "1px solid var(--color-hairline-strong)",
                      backgroundColor: "var(--color-canvas-soft)",
                      fontSize: "13px",
                    }}
                  >
                    <option value="ALLOW">ALLOW</option>
                    <option value="DENY">DENY</option>
                  </select>
                  <input
                    type="text"
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                    placeholder="Reason (optional)"
                    style={{
                      height: "40px",
                      padding: "0 12px",
                      borderRadius: "var(--rounded-md)",
                      border: "1px solid var(--color-hairline-strong)",
                      backgroundColor: "var(--color-canvas-soft)",
                      fontSize: "13px",
                      flex: "1 1 160px",
                    }}
                  />
                  <button
                    type="button"
                    disabled={busy || !overridePerm}
                    onClick={() =>
                      runAction(async () => {
                        const updated = await setPermissionOverride(selectedUser.id, {
                          permission_code: overridePerm,
                          effect: overrideEffect,
                          reason: overrideReason.trim() || null,
                        });
                        setOverrideReason("");
                        applyUpdatedUser(
                          updated,
                          `Applied ${overrideEffect} override for ${overridePerm}.`,
                        );
                      })
                    }
                    style={{
                      backgroundColor: "var(--color-surface-card)",
                      color: "var(--color-ink)",
                      border: "1px solid var(--color-hairline-strong)",
                      borderRadius: "var(--rounded-md)",
                      padding: "9px 17px",
                      height: "40px",
                      fontSize: "14px",
                      fontWeight: 500,
                      cursor: busy ? "not-allowed" : "pointer",
                    }}
                  >
                    Apply Override
                  </button>
                </div>
              )}

              {selectedUser.overrides.length > 0 && (
                <div style={{ display: "grid", gap: "8px" }}>
                  {selectedUser.overrides.map((ov) => (
                    <div
                      key={ov.permission_code}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        padding: "10px 12px",
                        borderRadius: "var(--rounded-sm)",
                        border: "1px solid var(--color-hairline-soft)",
                        backgroundColor: "var(--color-canvas-soft)",
                        fontSize: "13px",
                      }}
                    >
                      <div>
                        <span
                          style={{
                            fontWeight: 600,
                            marginRight: "8px",
                            color:
                              ov.effect === "ALLOW"
                                ? "var(--color-semantic-success)"
                                : "var(--color-semantic-error)",
                          }}
                        >
                          {ov.effect}
                        </span>
                        <code className="mono">{ov.permission_code}</code>
                        {ov.reason && (
                          <span style={{ color: "var(--color-muted)", marginLeft: "8px" }}>
                            — {ov.reason}
                          </span>
                        )}
                      </div>
                      {canAssignRoles && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            runAction(async () => {
                              const updated = await removePermissionOverride(
                                selectedUser.id,
                                ov.permission_code,
                              );
                              applyUpdatedUser(
                                updated,
                                `Removed override for ${ov.permission_code}.`,
                              );
                            })
                          }
                          style={{
                            backgroundColor: "transparent",
                            border: "none",
                            color: "var(--color-muted)",
                            fontSize: "13px",
                            cursor: "pointer",
                          }}
                        >
                          Remove
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}

              <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
                {selectedUser.permissions.map((perm) => (
                  <code
                    key={perm}
                    className="mono"
                    style={{
                      fontSize: "12px",
                      padding: "4px 8px",
                      borderRadius: "var(--rounded-xs)",
                      backgroundColor: "var(--color-canvas)",
                      border: "1px solid var(--color-hairline-soft)",
                    }}
                  >
                    {perm}
                  </code>
                ))}
              </div>
            </div>

            <div
              style={{
                backgroundColor: "var(--color-surface-card)",
                border: "1px solid var(--color-hairline)",
                borderRadius: "var(--rounded-lg)",
                padding: "24px",
                display: "grid",
                gap: "12px",
              }}
            >
              <h3 style={{ fontSize: "18px", fontWeight: 600, margin: 0 }}>
                Recent User Audit Activity
              </h3>
              {auditEvents.length === 0 ? (
                <div style={{ fontSize: "13px", color: "var(--color-muted)" }}>
                  No audit events recorded for this user yet.
                </div>
              ) : (
                <div style={{ display: "grid", gap: "8px" }}>
                  {auditEvents.slice(0, 15).map((ev) => (
                    <div
                      key={ev.event_id}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        gap: "12px",
                        padding: "10px 12px",
                        borderRadius: "var(--rounded-sm)",
                        border: "1px solid var(--color-hairline-soft)",
                        backgroundColor: "var(--color-canvas-soft)",
                        fontSize: "12px",
                      }}
                    >
                      <div style={{ display: "grid", gap: "2px" }}>
                        <code className="mono" style={{ fontWeight: 600 }}>
                          {ev.event_type}
                        </code>
                        <span style={{ color: "var(--color-muted)" }}>
                          decision: {ev.authorization_decision} · outcome: {ev.outcome}
                        </span>
                      </div>
                      <div className="mono" style={{ color: "var(--color-muted)", textAlign: "right" }}>
                        {new Date(ev.occurred_at).toLocaleString()}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}

export default function AdminUsersPage() {
  return (
    <AppShell>
      {(user) => <AdminUsersWorkspace currentUser={user} />}
    </AppShell>
  );
}
