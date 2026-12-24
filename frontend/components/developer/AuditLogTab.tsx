"use client";

import { useState } from "react";
import {
  DeveloperAuditEventsResponse,
  DeveloperConsoleOverview,
  fetchDeveloperAuditEvents,
} from "@/lib/api";

interface AuditLogTabProps {
  overview: DeveloperConsoleOverview;
  auditData: DeveloperAuditEventsResponse | null;
  onAuditDataChange: (next: DeveloperAuditEventsResponse) => void;
  onInspectTrace: (correlationId: string) => void;
  onApiError: (err: unknown, fallbackMessage: string) => void;
}

export function AuditLogTab({
  overview,
  auditData,
  onAuditDataChange,
  onInspectTrace,
  onApiError,
}: AuditLogTabProps) {
  const [actorTypeFilter, setActorTypeFilter] = useState("");
  const [outcomeFilter, setOutcomeFilter] = useState("");
  const [eventTypeInput, setEventTypeInput] = useState("");
  const [correlationInput, setCorrelationInput] = useState("");

  async function applyFilters(next: {
    actorType: string;
    outcome: string;
    eventType: string;
    correlationId: string;
  }) {
    try {
      const res = await fetchDeveloperAuditEvents({
        limit: 40,
        actor_type: next.actorType || undefined,
        outcome: next.outcome || undefined,
        event_type: next.eventType.trim() || undefined,
        correlation_id: next.correlationId.trim() || undefined,
      });
      onAuditDataChange(res);
    } catch (err: unknown) {
      onApiError(err, "Unable to filter audit events.");
    }
  }

  return (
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

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void applyFilters({
              actorType: actorTypeFilter,
              outcome: outcomeFilter,
              eventType: eventTypeInput,
              correlationId: correlationInput,
            });
          }}
          style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}
        >
          <input
            type="text"
            value={eventTypeInput}
            onChange={(e) => setEventTypeInput(e.target.value)}
            placeholder="Filter event_type..."
            aria-label="Filter by event type"
            className="mono"
            style={{
              backgroundColor: "var(--color-surface-card)",
              color: "var(--color-ink)",
              border: "1px solid var(--color-hairline-strong)",
              borderRadius: "var(--rounded-md)",
              padding: "6px 10px",
              fontSize: "12px",
              width: "180px",
            }}
          />

          <input
            type="text"
            value={correlationInput}
            onChange={(e) => setCorrelationInput(e.target.value)}
            placeholder="Filter correlation_id..."
            aria-label="Filter by correlation ID"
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

          <select
            value={actorTypeFilter}
            onChange={(e) => {
              const nextActor = e.target.value;
              setActorTypeFilter(nextActor);
              void applyFilters({
                actorType: nextActor,
                outcome: outcomeFilter,
                eventType: eventTypeInput,
                correlationId: correlationInput,
              });
            }}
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
            onChange={(e) => {
              const nextOutcome = e.target.value;
              setOutcomeFilter(nextOutcome);
              void applyFilters({
                actorType: actorTypeFilter,
                outcome: nextOutcome,
                eventType: eventTypeInput,
                correlationId: correlationInput,
              });
            }}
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
            <option value="cancelled">cancelled</option>
            <option value="degraded">degraded</option>
          </select>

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
                <tr key={ev.event_id} style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}>
                  <td
                    style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--color-muted)" }}
                    className="mono"
                  >
                    {new Date(ev.occurred_at).toLocaleString()}
                  </td>
                  <td style={{ padding: "10px 14px" }} className="mono">
                    <div style={{ color: "var(--color-ink)", fontWeight: 500 }}>{ev.event_type}</div>
                    <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>{ev.action}</div>
                    {ev.correlation_id && (
                      <button
                        type="button"
                        onClick={() => onInspectTrace(ev.correlation_id as string)}
                        title="Open in Correlated Trace Explorer"
                        style={{
                          marginTop: "4px",
                          background: "transparent",
                          border: "none",
                          padding: 0,
                          color: "var(--color-primary)",
                          fontSize: "11px",
                          fontFamily: "inherit",
                          cursor: "pointer",
                          textDecoration: "underline",
                        }}
                      >
                        {ev.correlation_id}
                      </button>
                    )}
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
                <td colSpan={5} style={{ padding: "18px 14px", color: "var(--color-muted)" }}>
                  No audit events matched the current filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
