"use client";

import { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { ApprovalCard } from "@/components/ApprovalCard";
import {
  ApiError,
  ApprovalRecord,
  ApprovalStatus,
  fetchApprovals,
} from "@/lib/api";

const STATUS_FILTERS: Array<{ label: string; value: ApprovalStatus | "" }> = [
  { label: "All", value: "" },
  { label: "Pending", value: "PENDING" },
  { label: "Executed", value: "EXECUTED" },
  { label: "Rejected", value: "REJECTED" },
  { label: "Expired", value: "EXPIRED" },
  { label: "Failed", value: "FAILED" },
];

function ApprovalsWorkspace() {
  const [approvals, setApprovals] = useState<ApprovalRecord[]>([]);
  const [statusFilter, setStatusFilter] = useState<ApprovalStatus | "">("PENDING");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadApprovals = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchApprovals({ status: statusFilter });
      setApprovals(res.approvals);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load approvals.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadApprovals();
  }, [loadApprovals]);

  function handleUpdated(updated: ApprovalRecord) {
    setApprovals((prev) => {
      if (statusFilter && updated.status !== statusFilter) {
        return prev.filter((item) => item.id !== updated.id);
      }
      return prev.map((item) => (item.id === updated.id ? updated : item));
    });
  }

  return (
    <div style={{ display: "grid", gap: "20px" }}>
      <div>
        <h1
          style={{
            fontSize: "26px",
            fontWeight: 400,
            letterSpacing: "-0.325px",
            lineHeight: 1.25,
            color: "var(--color-ink)",
          }}
        >
          Approvals
        </h1>
        <p style={{ fontSize: "14px", color: "var(--color-body)", marginTop: "4px" }}>
          Review and confirm sensitive actions requested during your Orbit Chat sessions.
        </p>
      </div>

      <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
        {STATUS_FILTERS.map((filter) => {
          const active = statusFilter === filter.value;
          return (
            <button
              key={filter.label}
              type="button"
              onClick={() => setStatusFilter(filter.value)}
              style={{
                backgroundColor: active
                  ? "var(--color-ink)"
                  : "var(--color-surface-card)",
                color: active ? "var(--color-canvas)" : "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-pill)",
                padding: "6px 14px",
                fontSize: "13px",
                fontWeight: 500,
                cursor: "pointer",
              }}
            >
              {filter.label}
            </button>
          );
        })}
      </div>

      {error && (
        <div
          role="alert"
          style={{
            backgroundColor: "var(--color-semantic-error-bg)",
            color: "var(--color-semantic-error)",
            border: "1px solid var(--color-semantic-error-border)",
            borderRadius: "var(--rounded-md)",
            padding: "10px 14px",
            fontSize: "14px",
          }}
        >
          {error}
        </div>
      )}

      {loading ? (
        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "24px",
            fontSize: "14px",
            color: "var(--color-muted)",
          }}
        >
          Loading approvals...
        </div>
      ) : approvals.length === 0 ? (
        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "24px",
            fontSize: "14px",
            color: "var(--color-muted)",
          }}
        >
          No {statusFilter ? statusFilter.toLowerCase() : ""} approval requests found.
        </div>
      ) : (
        <div style={{ display: "grid", gap: "12px" }}>
          {approvals.map((item) => (
            <ApprovalCard key={item.id} approval={item} onUpdated={handleUpdated} />
          ))}
        </div>
      )}
    </div>
  );
}

export default function ApprovalsPage() {
  return <AppShell>{() => <ApprovalsWorkspace />}</AppShell>;
}
