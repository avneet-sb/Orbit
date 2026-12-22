"use client";

import { useState } from "react";
import {
  ApiError,
  ApprovalRecord,
  ApprovalStatus,
  PendingApprovalCardData,
  approveApproval,
  rejectApproval,
} from "@/lib/api";

function getStatusBadgeStyle(status: ApprovalStatus): {
  bg: string;
  color: string;
} {
  switch (status) {
    case "EXECUTED":
      return { bg: "var(--color-semantic-success-bg)", color: "var(--color-semantic-success)" };
    case "REJECTED":
    case "FAILED":
      return { bg: "var(--color-semantic-error-bg)", color: "var(--color-semantic-error)" };
    case "EXPIRED":
      return { bg: "var(--color-surface-strong)", color: "var(--color-muted)" };
    case "PENDING":
    default:
      return { bg: "var(--color-primary-tint)", color: "var(--color-primary)" };
  }
}

function getActionLabel(toolId: string): string {
  if (toolId === "send_email") return "Send Simulated Email";
  if (toolId === "request_access") return "Request System Access";
  return toolId;
}

function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function ApprovalCard({
  approval,
  fallback,
  onUpdated,
}: {
  approval?: ApprovalRecord | null;
  fallback?: PendingApprovalCardData;
  onUpdated?: (updated: ApprovalRecord) => void;
}) {
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [showRejectInput, setShowRejectInput] = useState(false);

  const approvalId = approval?.id ?? fallback?.approval_id;
  const toolId = approval?.tool_id ?? fallback?.tool_id ?? "unknown_tool";
  const status: ApprovalStatus = approval?.status ?? fallback?.status ?? "PENDING";
  const material = approval?.material_params ?? fallback?.material_params ?? fallback?.params ?? {};
  const rawDisplaySummary = approval?.display_summary ?? fallback?.display_summary;
  const displaySummary =
    typeof rawDisplaySummary === "string" && rawDisplaySummary.trim().length > 0
      ? rawDisplaySummary.trim()
      : null;
  const expiresAt = approval?.expires_at ?? fallback?.expires_at;
  const badge = getStatusBadgeStyle(status);

  async function handleApprove() {
    if (!approvalId) return;
    setBusy("approve");
    setError(null);
    try {
      const updated = await approveApproval(approvalId);
      onUpdated?.(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to approve action.");
    } finally {
      setBusy(null);
    }
  }

  async function handleReject() {
    if (!approvalId) return;
    setBusy("reject");
    setError(null);
    try {
      const updated = await rejectApproval(approvalId, rejectReason.trim() || undefined);
      setShowRejectInput(false);
      setRejectReason("");
      onUpdated?.(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to reject action.");
    } finally {
      setBusy(null);
    }
  }

  const materialEntries = Object.entries(material).filter(
    ([, val]) => val !== null && val !== undefined && String(val).trim() !== "",
  );

  return (
    <div
      style={{
        backgroundColor: "var(--color-canvas-soft)",
        border: "1px solid var(--color-hairline-strong)",
        borderRadius: "var(--rounded-lg)",
        padding: "16px",
        display: "grid",
        gap: "12px",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "12px",
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
          <span
            style={{
              fontSize: "11px",
              fontWeight: 600,
              letterSpacing: "0.88px",
              textTransform: "uppercase",
              padding: "4px 10px",
              borderRadius: "var(--rounded-pill)",
              backgroundColor: badge.bg,
              color: badge.color,
            }}
          >
            {status}
          </span>
          <span style={{ fontSize: "15px", fontWeight: 600, color: "var(--color-ink)" }}>
            {getActionLabel(toolId)}
          </span>
          <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
            {toolId}
          </span>
        </div>

        {expiresAt && (
          <span style={{ fontSize: "12px", color: "var(--color-muted)" }}>
            {status === "PENDING" ? `Expires ${formatTimestamp(expiresAt)}` : formatTimestamp(expiresAt)}
          </span>
        )}
      </div>

      {displaySummary ? (
        <div
          data-testid="approval-display-summary"
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-md)",
            padding: "12px",
            fontSize: "13px",
            lineHeight: 1.5,
            color: "var(--color-ink)",
            whiteSpace: "pre-wrap",
            wordBreak: "break-word",
          }}
        >
          {displaySummary}
        </div>
      ) : (
        materialEntries.length > 0 && (
          <div
            style={{
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-md)",
              padding: "12px",
              display: "grid",
              gap: "8px",
            }}
          >
            {materialEntries.map(([key, value]) => (
              <div
                key={key}
                style={{
                  display: "grid",
                  gridTemplateColumns: "140px minmax(0, 1fr)",
                  gap: "12px",
                  alignItems: "baseline",
                  fontSize: "13px",
                }}
              >
                <span className="mono" style={{ color: "var(--color-muted)", fontSize: "12px" }}>
                  {key}
                </span>
                <span
                  style={{
                    color: "var(--color-ink)",
                    wordBreak: "break-word",
                    whiteSpace: "pre-wrap",
                  }}
                >
                  {typeof value === "string" ? value : JSON.stringify(value)}
                </span>
              </div>
            ))}
          </div>
        )
      )}

      {approval?.decision_reason && (
        <div style={{ fontSize: "13px", color: "var(--color-body)" }}>
          <strong style={{ fontWeight: 500 }}>Reason:</strong> {approval.decision_reason}
        </div>
      )}

      {error && (
        <div
          role="alert"
          style={{
            fontSize: "13px",
            color: "var(--color-semantic-error)",
            backgroundColor: "var(--color-semantic-error-bg)",
            border: "1px solid var(--color-semantic-error-border)",
            padding: "8px 12px",
            borderRadius: "var(--rounded-sm)",
          }}
        >
          {error}
        </div>
      )}

      {status === "PENDING" && approvalId && (
        <div style={{ display: "grid", gap: "10px" }}>
          {showRejectInput && (
            <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
              <input
                type="text"
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="Optional reason for rejecting..."
                style={{
                  flex: 1,
                  height: "44px",
                  padding: "10px 14px",
                  borderRadius: "var(--rounded-md)",
                  border: "1px solid var(--color-hairline-strong)",
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-ink)",
                  fontSize: "14px",
                }}
              />
            </div>
          )}

          <div style={{ display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap" }}>
            <button
              type="button"
              onClick={handleApprove}
              disabled={busy !== null}
              style={{
                backgroundColor: "var(--color-primary)",
                color: "var(--color-on-primary)",
                border: "none",
                borderRadius: "var(--rounded-md)",
                padding: "10px 18px",
                height: "40px",
                fontSize: "14px",
                fontWeight: 500,
                cursor: busy !== null ? "not-allowed" : "pointer",
                opacity: busy !== null ? 0.7 : 1,
              }}
            >
              {busy === "approve" ? "Approving..." : "Approve & Execute"}
            </button>

            {!showRejectInput ? (
              <button
                type="button"
                onClick={() => setShowRejectInput(true)}
                disabled={busy !== null}
                style={{
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-ink)",
                  border: "1px solid var(--color-hairline-strong)",
                  borderRadius: "var(--rounded-md)",
                  padding: "9px 17px",
                  height: "40px",
                  fontSize: "14px",
                  fontWeight: 500,
                  cursor: busy !== null ? "not-allowed" : "pointer",
                }}
              >
                Reject
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={handleReject}
                  disabled={busy !== null}
                  style={{
                    backgroundColor: "var(--color-surface-card)",
                    color: "var(--color-semantic-error)",
                    border: "1px solid var(--color-semantic-error)",
                    borderRadius: "var(--rounded-md)",
                    padding: "9px 17px",
                    height: "40px",
                    fontSize: "14px",
                    fontWeight: 500,
                    cursor: busy !== null ? "not-allowed" : "pointer",
                  }}
                >
                  {busy === "reject" ? "Rejecting..." : "Confirm Reject"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setShowRejectInput(false);
                    setRejectReason("");
                  }}
                  disabled={busy !== null}
                  style={{
                    backgroundColor: "transparent",
                    color: "var(--color-muted)",
                    border: "none",
                    padding: "8px 10px",
                    height: "36px",
                    fontSize: "13px",
                    cursor: "pointer",
                  }}
                >
                  Cancel
                </button>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
