"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import {
  AccessRequestStatus,
  AccessRequestSummary,
  ApiError,
  createAccessRequest,
  createTicket,
  decideAccessRequest,
  fetchAccessRequests,
  fetchTicketAssignees,
  fetchTicketDetail,
  fetchTickets,
  ServiceDeskScope,
  TicketAssigneeOption,
  TicketPriority,
  TicketStatus,
  TicketSummary,
  updateTicket,
} from "@/lib/api";

type ActiveTab = "tickets" | "access_requests";

const TICKET_STATUS_OPTIONS: Array<{ value: TicketStatus; label: string }> = [
  { value: "OPEN", label: "Open" },
  { value: "IN_PROGRESS", label: "In Progress" },
  { value: "RESOLVED", label: "Resolved" },
  { value: "CLOSED", label: "Closed" },
];

const TICKET_PRIORITY_OPTIONS: Array<{ value: TicketPriority; label: string }> = [
  { value: "LOW", label: "Low" },
  { value: "MEDIUM", label: "Medium" },
  { value: "HIGH", label: "High" },
  { value: "CRITICAL", label: "Critical" },
];

const TICKET_CATEGORIES = ["HARDWARE", "SOFTWARE", "NETWORK", "ACCESS", "SECURITY", "OTHER"];

const CONTROL_STYLE = {
  height: "44px",
  padding: "0 14px",
  borderRadius: "var(--rounded-md)",
  border: "1px solid var(--color-hairline-strong)",
  backgroundColor: "var(--color-surface-card)",
  color: "var(--color-ink)",
  fontSize: "14px",
} as const;

const TEXTAREA_STYLE = {
  padding: "10px 14px",
  borderRadius: "var(--rounded-md)",
  border: "1px solid var(--color-hairline-strong)",
  backgroundColor: "var(--color-surface-card)",
  color: "var(--color-ink)",
  fontSize: "14px",
  fontFamily: "inherit",
} as const;

const FIELD_LABEL_STYLE = {
  display: "flex",
  flexDirection: "column" as const,
  gap: "6px",
  fontSize: "13px",
} as const;

const SECTION_LABEL_STYLE = {
  fontSize: "11px",
  fontWeight: 600,
  letterSpacing: "0.88px",
  textTransform: "uppercase" as const,
  color: "var(--color-muted)",
} as const;

function buttonStyle(variant: "primary" | "secondary" | "activeTab", disabled = false) {
  const bg =
    variant === "primary"
      ? "var(--color-primary)"
      : variant === "activeTab"
        ? "var(--color-ink)"
        : "var(--color-surface-card)";
  const color = variant === "secondary" ? "var(--color-ink)" : "var(--color-on-primary)";
  return {
    height: "40px",
    padding: "0 18px",
    borderRadius: "var(--rounded-md)",
    border: variant === "secondary" ? "1px solid var(--color-hairline-strong)" : "none",
    backgroundColor: bg,
    color,
    fontSize: "14px",
    fontWeight: 500,
    cursor: disabled ? "not-allowed" : "pointer",
    opacity: disabled ? 0.65 : 1,
  } as const;
}

function formatDateTime(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function StatusPill({ status }: { status: string }) {
  const isSuccess = status === "RESOLVED" || status === "CLOSED" || status === "APPROVED";
  const isError = status === "DENIED";
  const isProgress = status === "IN_PROGRESS";
  const bg = isSuccess
    ? "color-mix(in srgb, var(--color-semantic-success) 12%, transparent)"
    : isError
      ? "color-mix(in srgb, var(--color-semantic-error) 12%, transparent)"
      : isProgress
        ? "var(--color-ink)"
        : "var(--color-surface-strong)";
  const color = isSuccess
    ? "var(--color-semantic-success)"
    : isError
      ? "var(--color-semantic-error)"
      : isProgress
        ? "var(--color-canvas)"
        : "var(--color-ink)";

  return (
    <span
      style={{
        display: "inline-block",
        padding: "4px 10px",
        borderRadius: "var(--rounded-pill)",
        backgroundColor: bg,
        color,
        fontSize: "11px",
        fontWeight: 600,
        letterSpacing: "0.88px",
        textTransform: "uppercase",
        whiteSpace: "nowrap",
      }}
    >
      {status.replace("_", " ")}
    </span>
  );
}

function PriorityBadge({ priority }: { priority: TicketPriority }) {
  const isCritical = priority === "CRITICAL";
  const isHigh = priority === "HIGH";
  return (
    <span
      style={{
        fontSize: "11px",
        fontWeight: 600,
        color: isCritical
          ? "var(--color-semantic-error)"
          : isHigh
            ? "var(--color-primary)"
            : "var(--color-muted)",
        textTransform: "uppercase",
        letterSpacing: "0.4px",
      }}
    >
      {priority}
    </span>
  );
}

export default function TicketsPage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("tickets");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Tickets state
  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [selectedTicket, setSelectedTicket] = useState<TicketSummary | null>(null);
  const [ticketScope, setTicketScope] = useState<ServiceDeskScope>("own");
  const [canCreateTicket, setCanCreateTicket] = useState(false);
  const [canManageAll, setCanManageAll] = useState(false);
  const [assignees, setAssignees] = useState<TicketAssigneeOption[]>([]);
  const [ticketSearch, setTicketSearch] = useState("");
  const [ticketStatusFilter, setTicketStatusFilter] = useState<TicketStatus | "">("");
  const [ticketPriorityFilter, setTicketPriorityFilter] = useState<TicketPriority | "">("");
  const [ticketsLoading, setTicketsLoading] = useState(true);

  // New ticket form
  const [showNewTicket, setShowNewTicket] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newCategory, setNewCategory] = useState("SOFTWARE");
  const [newPriority, setNewPriority] = useState<TicketPriority>("MEDIUM");
  const [newDescription, setNewDescription] = useState("");
  const [creatingTicket, setCreatingTicket] = useState(false);

  // Triage form (IT Admin)
  const [triageStatus, setTriageStatus] = useState<TicketStatus>("OPEN");
  const [triagePriority, setTriagePriority] = useState<TicketPriority>("MEDIUM");
  const [triageAssigneeId, setTriageAssigneeId] = useState<string>("");
  const [triageNotes, setTriageNotes] = useState<string>("");
  const [savingTriage, setSavingTriage] = useState(false);

  // Access Requests state
  const [accessRequests, setAccessRequests] = useState<AccessRequestSummary[]>([]);
  const [selectedRequest, setSelectedRequest] = useState<AccessRequestSummary | null>(null);
  const [requestScope, setRequestScope] = useState<ServiceDeskScope>("own");
  const [canCreateRequest, setCanCreateRequest] = useState(false);
  const [canApproveRequests, setCanApproveRequests] = useState(false);
  const [requestSearch, setRequestSearch] = useState("");
  const [requestStatusFilter, setRequestStatusFilter] = useState<AccessRequestStatus | "">("");
  const [requestsLoading, setRequestsLoading] = useState(true);

  // New access request form
  const [showNewRequest, setShowNewRequest] = useState(false);
  const [reqSystem, setReqSystem] = useState("");
  const [reqRole, setReqRole] = useState("");
  const [reqJustification, setReqJustification] = useState("");
  const [creatingRequest, setCreatingRequest] = useState(false);

  // Decision form (IT Admin)
  const [decisionNotes, setDecisionNotes] = useState("");
  const [submittingDecision, setSubmittingDecision] = useState(false);

  const syncTriageForm = useCallback((t: TicketSummary | null) => {
    if (!t) return;
    setTriageStatus(t.status);
    setTriagePriority(t.priority);
    setTriageAssigneeId(t.assignee?.id ?? "");
    setTriageNotes(t.resolution_notes ?? "");
  }, []);

  const loadTickets = useCallback(
    async (opts?: { scopeOverride?: ServiceDeskScope; selectId?: string }) => {
      setTicketsLoading(true);
      setError(null);
      try {
        const res = await fetchTickets({
          q: ticketSearch.trim() || undefined,
          status: ticketStatusFilter,
          priority: ticketPriorityFilter,
          scope: opts?.scopeOverride,
        });
        setTickets(res.tickets);
        setTicketScope(res.scope);
        setCanCreateTicket(res.can_create_ticket);
        setCanManageAll(res.can_manage_all);

        if (res.can_manage_all) {
          try {
            const assignRes = await fetchTicketAssignees();
            setAssignees(assignRes.assignees);
          } catch {
            setAssignees([]);
          }
        } else {
          setAssignees([]);
        }

        const targetId = opts?.selectId ?? selectedTicket?.id;
        const nextSelected =
          (targetId ? res.tickets.find((t) => t.id === targetId) : null) ??
          res.tickets[0] ??
          null;
        setSelectedTicket(nextSelected);
        syncTriageForm(nextSelected);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Failed to load IT tickets.");
      } finally {
        setTicketsLoading(false);
      }
    },
    [ticketSearch, ticketStatusFilter, ticketPriorityFilter, selectedTicket?.id, syncTriageForm],
  );

  const loadAccessRequests = useCallback(
    async (opts?: { scopeOverride?: ServiceDeskScope; selectId?: string }) => {
      setRequestsLoading(true);
      setError(null);
      try {
        const res = await fetchAccessRequests({
          q: requestSearch.trim() || undefined,
          status: requestStatusFilter,
          scope: opts?.scopeOverride,
        });
        setAccessRequests(res.access_requests);
        setRequestScope(res.scope);
        setCanCreateRequest(res.can_create_access_request);
        setCanApproveRequests(res.can_approve_access_requests);

        const targetId = opts?.selectId ?? selectedRequest?.id;
        const nextSelected =
          (targetId ? res.access_requests.find((r) => r.id === targetId) : null) ??
          res.access_requests[0] ??
          null;
        setSelectedRequest(nextSelected);
        setDecisionNotes(nextSelected?.decision_notes ?? "");
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Failed to load access requests.");
      } finally {
        setRequestsLoading(false);
      }
    },
    [requestSearch, requestStatusFilter, selectedRequest?.id],
  );

  useEffect(() => {
    void loadTickets();
    void loadAccessRequests();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleSelectTicket(ticket: TicketSummary) {
    setError(null);
    setNotice(null);
    try {
      const detail = await fetchTicketDetail(ticket.id);
      setSelectedTicket(detail);
      syncTriageForm(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load ticket details.");
    }
  }

  async function handleCreateTicket(e: FormEvent) {
    e.preventDefault();
    setCreatingTicket(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createTicket({
        title: newTitle,
        description: newDescription,
        category: newCategory,
        priority: newPriority,
      });
      setNewTitle("");
      setNewDescription("");
      setNewCategory("SOFTWARE");
      setNewPriority("MEDIUM");
      setShowNewTicket(false);
      setNotice(`Submitted ${created.ticket_number}.`);
      await loadTickets({ scopeOverride: ticketScope, selectId: created.id });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to submit ticket.");
    } finally {
      setCreatingTicket(false);
    }
  }

  async function handleSaveTriage(e: FormEvent) {
    e.preventDefault();
    if (!selectedTicket) return;
    setSavingTriage(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateTicket(selectedTicket.id, {
        status: triageStatus,
        priority: triagePriority,
        assignee_user_id: triageAssigneeId || null,
        resolution_notes: triageNotes.trim() || null,
      });
      setSelectedTicket(updated);
      syncTriageForm(updated);
      setNotice(`Updated ${updated.ticket_number}.`);
      await loadTickets({ scopeOverride: ticketScope, selectId: updated.id });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update ticket.");
    } finally {
      setSavingTriage(false);
    }
  }

  async function handleCreateAccessRequest(e: FormEvent) {
    e.preventDefault();
    setCreatingRequest(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createAccessRequest({
        target_system: reqSystem,
        requested_role: reqRole,
        justification: reqJustification,
      });
      setReqSystem("");
      setReqRole("");
      setReqJustification("");
      setShowNewRequest(false);
      setNotice(`Submitted access request ${created.request_number}.`);
      await loadAccessRequests({ scopeOverride: requestScope, selectId: created.id });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to submit access request.");
    } finally {
      setCreatingRequest(false);
    }
  }

  async function handleDecision(decision: "APPROVED" | "DENIED") {
    if (!selectedRequest) return;
    setSubmittingDecision(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await decideAccessRequest(selectedRequest.id, {
        decision,
        decision_notes: decisionNotes.trim() || null,
      });
      setSelectedRequest(updated);
      setDecisionNotes(updated.decision_notes ?? "");
      setNotice(`Access request ${updated.request_number} marked ${updated.status}.`);
      await loadAccessRequests({ scopeOverride: requestScope, selectId: updated.id });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to record access decision.");
    } finally {
      setSubmittingDecision(false);
    }
  }

  return (
    <AppShell>
      {(_user) => (
      <div style={{ display: "flex", flexDirection: "column", gap: "24px" }}>
        {/* Header */}
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "flex-end",
            gap: "16px",
          }}
        >
          <div>
            <div style={SECTION_LABEL_STYLE}>Acme Technologies · Internal Support</div>
            <h1
              style={{
                fontSize: "28px",
                fontWeight: 400,
                letterSpacing: "-0.4px",
                marginTop: "6px",
                color: "var(--color-ink)",
              }}
            >
              IT Service Desk
            </h1>
            <p style={{ fontSize: "14px", color: "var(--color-body)", marginTop: "6px" }}>
              Submit IT support tickets, request system access, and track resolution status.
            </p>
          </div>

          <div style={{ display: "flex", gap: "10px", alignItems: "center" }}>
            <button
              type="button"
              onClick={() => setActiveTab("tickets")}
              style={{
                ...buttonStyle(activeTab === "tickets" ? "activeTab" : "secondary"),
              }}
            >
              Support Tickets ({tickets.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("access_requests")}
              style={{
                ...buttonStyle(activeTab === "access_requests" ? "activeTab" : "secondary"),
              }}
            >
              Access Requests ({accessRequests.length})
            </button>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            style={{
              padding: "12px 16px",
              borderRadius: "var(--rounded-md)",
              border: "1px solid var(--color-semantic-error)",
              backgroundColor: "color-mix(in srgb, var(--color-semantic-error) 8%, transparent)",
              color: "var(--color-semantic-error)",
              fontSize: "14px",
            }}
          >
            {error}
          </div>
        )}

        {notice && (
          <div
            style={{
              padding: "12px 16px",
              borderRadius: "var(--rounded-md)",
              border: "1px solid var(--color-semantic-success)",
              backgroundColor: "color-mix(in srgb, var(--color-semantic-success) 8%, transparent)",
              color: "var(--color-semantic-success)",
              fontSize: "14px",
            }}
          >
            {notice}
          </div>
        )}

        {activeTab === "tickets" ? (
          <div style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
            {/* Tickets Toolbar */}
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                gap: "12px",
                alignItems: "center",
                justifyContent: "space-between",
                padding: "16px",
                borderRadius: "var(--rounded-lg)",
                border: "1px solid var(--color-hairline)",
                backgroundColor: "var(--color-surface-card)",
              }}
            >
              <div style={{ display: "flex", flexWrap: "wrap", gap: "10px", alignItems: "center" }}>
                <input
                  type="search"
                  placeholder="Search INC-#, title, category..."
                  value={ticketSearch}
                  onChange={(e) => setTicketSearch(e.target.value)}
                  style={{ ...CONTROL_STYLE, width: "220px" }}
                />
                <select
                  value={ticketStatusFilter}
                  onChange={(e) => setTicketStatusFilter(e.target.value as TicketStatus | "")}
                  style={CONTROL_STYLE}
                >
                  <option value="">All Statuses</option>
                  {TICKET_STATUS_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                <select
                  value={ticketPriorityFilter}
                  onChange={(e) => setTicketPriorityFilter(e.target.value as TicketPriority | "")}
                  style={CONTROL_STYLE}
                >
                  <option value="">All Priorities</option>
                  {TICKET_PRIORITY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                {canManageAll && (
                  <select
                    value={ticketScope}
                    onChange={(e) => {
                      const next = e.target.value as ServiceDeskScope;
                      setTicketScope(next);
                      void loadTickets({ scopeOverride: next });
                    }}
                    style={CONTROL_STYLE}
                  >
                    <option value="all">All IT Tickets</option>
                    <option value="own">My Tickets</option>
                  </select>
                )}
                <button
                  type="button"
                  onClick={() => void loadTickets({ scopeOverride: ticketScope })}
                  style={buttonStyle("secondary")}
                >
                  Filter
                </button>
              </div>

              {canCreateTicket && (
                <button
                  type="button"
                  onClick={() => setShowNewTicket((v) => !v)}
                  style={buttonStyle("primary")}
                >
                  {showNewTicket ? "Cancel" : "+ New Ticket"}
                </button>
              )}
            </div>

            {/* New Ticket Form */}
            {showNewTicket && canCreateTicket && (
              <form
                onSubmit={handleCreateTicket}
                style={{
                  padding: "20px",
                  borderRadius: "var(--rounded-lg)",
                  border: "1px solid var(--color-hairline)",
                  backgroundColor: "var(--color-surface-card)",
                  display: "flex",
                  flexDirection: "column",
                  gap: "14px",
                }}
              >
                <div style={SECTION_LABEL_STYLE}>Submit IT Support Ticket</div>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
                    gap: "12px",
                  }}
                >
                  <label style={FIELD_LABEL_STYLE}>
                    <span>Title</span>
                    <input
                      type="text"
                      required
                      value={newTitle}
                      onChange={(e) => setNewTitle(e.target.value)}
                      placeholder="Short summary of the issue"
                      style={CONTROL_STYLE}
                    />
                  </label>
                  <label style={FIELD_LABEL_STYLE}>
                    <span>Category</span>
                    <select
                      value={newCategory}
                      onChange={(e) => setNewCategory(e.target.value)}
                      style={CONTROL_STYLE}
                    >
                      {TICKET_CATEGORIES.map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label style={FIELD_LABEL_STYLE}>
                    <span>Priority</span>
                    <select
                      value={newPriority}
                      onChange={(e) => setNewPriority(e.target.value as TicketPriority)}
                      style={CONTROL_STYLE}
                    >
                      {TICKET_PRIORITY_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <label style={FIELD_LABEL_STYLE}>
                  <span>Description</span>
                  <textarea
                    required
                    rows={3}
                    value={newDescription}
                    onChange={(e) => setNewDescription(e.target.value)}
                    placeholder="Provide steps to reproduce, device/system details, or urgency context."
                    style={TEXTAREA_STYLE}
                  />
                </label>
                <div style={{ display: "flex", justifyContent: "flex-end" }}>
                  <button type="submit" disabled={creatingTicket} style={buttonStyle("primary", creatingTicket)}>
                    {creatingTicket ? "Submitting..." : "Submit Ticket"}
                  </button>
                </div>
              </form>
            )}

            {/* Tickets Master-Detail */}
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "minmax(280px, 1fr) minmax(320px, 1.3fr)",
                gap: "16px",
                alignItems: "start",
              }}
            >
              {/* Ticket List */}
              <div
                style={{
                  borderRadius: "var(--rounded-lg)",
                  border: "1px solid var(--color-hairline)",
                  backgroundColor: "var(--color-surface-card)",
                  overflow: "hidden",
                }}
              >
                {ticketsLoading ? (
                  <div style={{ padding: "24px", fontSize: "14px", color: "var(--color-muted)" }}>
                    Loading tickets...
                  </div>
                ) : tickets.length === 0 ? (
                  <div style={{ padding: "24px", fontSize: "14px", color: "var(--color-muted)" }}>
                    No tickets match the current filter.
                  </div>
                ) : (
                  tickets.map((t) => {
                    const isSelected = selectedTicket?.id === t.id;
                    return (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => void handleSelectTicket(t)}
                        style={{
                          width: "100%",
                          textAlign: "left",
                          padding: "14px 16px",
                          border: "none",
                          borderBottom: "1px solid var(--color-hairline-soft)",
                          backgroundColor: isSelected
                            ? "var(--color-canvas-soft)"
                            : "var(--color-surface-card)",
                          cursor: "pointer",
                          display: "flex",
                          flexDirection: "column",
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
                          <span
                            style={{
                              fontFamily: "var(--font-mono)",
                              fontSize: "12px",
                              color: "var(--color-muted)",
                            }}
                          >
                            {t.ticket_number} · {t.category}
                          </span>
                          <StatusPill status={t.status} />
                        </div>
                        <div style={{ fontSize: "15px", fontWeight: 500, color: "var(--color-ink)" }}>
                          {t.title}
                        </div>
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            fontSize: "12px",
                            color: "var(--color-muted)",
                          }}
                        >
                          <span>By {t.requester.full_name}</span>
                          <PriorityBadge priority={t.priority} />
                        </div>
                      </button>
                    );
                  })
                )}
              </div>

              {/* Ticket Detail & Triage */}
              <div
                style={{
                  padding: "20px",
                  borderRadius: "var(--rounded-lg)",
                  border: "1px solid var(--color-hairline)",
                  backgroundColor: "var(--color-surface-card)",
                  display: "flex",
                  flexDirection: "column",
                  gap: "16px",
                }}
              >
                {!selectedTicket ? (
                  <div style={{ fontSize: "14px", color: "var(--color-muted)" }}>
                    Select a ticket to view details.
                  </div>
                ) : (
                  <>
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "flex-start",
                        gap: "12px",
                      }}
                    >
                      <div>
                        <div
                          style={{
                            fontFamily: "var(--font-mono)",
                            fontSize: "12px",
                            color: "var(--color-muted)",
                          }}
                        >
                          {selectedTicket.ticket_number} · {selectedTicket.category}
                        </div>
                        <h2
                          style={{
                            fontSize: "20px",
                            fontWeight: 500,
                            color: "var(--color-ink)",
                            marginTop: "4px",
                          }}
                        >
                          {selectedTicket.title}
                        </h2>
                      </div>
                      <StatusPill status={selectedTicket.status} />
                    </div>

                    <p style={{ fontSize: "14px", lineHeight: 1.6, color: "var(--color-body)" }}>
                      {selectedTicket.description}
                    </p>

                    <div
                      style={{
                        display: "grid",
                        gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                        gap: "12px",
                        padding: "12px",
                        borderRadius: "var(--rounded-md)",
                        backgroundColor: "var(--color-canvas-soft)",
                        border: "1px solid var(--color-hairline-soft)",
                        fontSize: "13px",
                      }}
                    >
                      <div>
                        <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>Requester</div>
                        <div style={{ color: "var(--color-ink)", fontWeight: 500 }}>
                          {selectedTicket.requester.full_name}
                        </div>
                      </div>
                      <div>
                        <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>Assignee</div>
                        <div style={{ color: "var(--color-ink)", fontWeight: 500 }}>
                          {selectedTicket.assignee?.full_name ?? "Unassigned"}
                        </div>
                      </div>
                      <div>
                        <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>Priority</div>
                        <PriorityBadge priority={selectedTicket.priority} />
                      </div>
                      <div>
                        <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>Created</div>
                        <div style={{ color: "var(--color-ink)" }}>
                          {formatDateTime(selectedTicket.created_at)}
                        </div>
                      </div>
                    </div>

                    {selectedTicket.resolution_notes && !canManageAll && (
                      <div
                        style={{
                          padding: "12px",
                          borderRadius: "var(--rounded-md)",
                          border: "1px solid var(--color-hairline)",
                          backgroundColor: "var(--color-canvas-soft)",
                        }}
                      >
                        <div style={SECTION_LABEL_STYLE}>Resolution Notes</div>
                        <p style={{ fontSize: "14px", color: "var(--color-ink)", marginTop: "6px" }}>
                          {selectedTicket.resolution_notes}
                        </p>
                      </div>
                    )}

                    {canManageAll && (
                      <form
                        onSubmit={handleSaveTriage}
                        style={{
                          borderTop: "1px solid var(--color-hairline)",
                          paddingTop: "16px",
                          display: "flex",
                          flexDirection: "column",
                          gap: "12px",
                        }}
                      >
                        <div style={SECTION_LABEL_STYLE}>IT Admin Triage & Resolution</div>
                        <div
                          style={{
                            display: "grid",
                            gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
                            gap: "10px",
                          }}
                        >
                          <label style={FIELD_LABEL_STYLE}>
                            <span>Status</span>
                            <select
                              value={triageStatus}
                              onChange={(e) => setTriageStatus(e.target.value as TicketStatus)}
                              style={CONTROL_STYLE}
                            >
                              {TICKET_STATUS_OPTIONS.map((opt) => (
                                <option key={opt.value} value={opt.value}>
                                  {opt.label}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label style={FIELD_LABEL_STYLE}>
                            <span>Priority</span>
                            <select
                              value={triagePriority}
                              onChange={(e) => setTriagePriority(e.target.value as TicketPriority)}
                              style={CONTROL_STYLE}
                            >
                              {TICKET_PRIORITY_OPTIONS.map((opt) => (
                                <option key={opt.value} value={opt.value}>
                                  {opt.label}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label style={FIELD_LABEL_STYLE}>
                            <span>Assignee</span>
                            <select
                              value={triageAssigneeId}
                              onChange={(e) => setTriageAssigneeId(e.target.value)}
                              style={CONTROL_STYLE}
                            >
                              <option value="">Unassigned</option>
                              {assignees.map((u) => (
                                <option key={u.id} value={u.id}>
                                  {u.full_name}
                                </option>
                              ))}
                            </select>
                          </label>
                        </div>
                        <label style={FIELD_LABEL_STYLE}>
                          <span>Resolution Notes</span>
                          <textarea
                            rows={2}
                            value={triageNotes}
                            onChange={(e) => setTriageNotes(e.target.value)}
                            placeholder="Document troubleshooting steps or resolution details..."
                            style={TEXTAREA_STYLE}
                          />
                        </label>
                        <div style={{ display: "flex", justifyContent: "flex-end" }}>
                          <button
                            type="submit"
                            disabled={savingTriage}
                            style={buttonStyle("primary", savingTriage)}
                          >
                            {savingTriage ? "Saving..." : "Save Triage Update"}
                          </button>
                        </div>
                      </form>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
            {/* Access Requests Toolbar */}
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                gap: "12px",
                alignItems: "center",
                justifyContent: "space-between",
                padding: "16px",
                borderRadius: "var(--rounded-lg)",
                border: "1px solid var(--color-hairline)",
                backgroundColor: "var(--color-surface-card)",
              }}
            >
              <div style={{ display: "flex", flexWrap: "wrap", gap: "10px", alignItems: "center" }}>
                <input
                  type="search"
                  placeholder="Search REQ-#, system, role..."
                  value={requestSearch}
                  onChange={(e) => setRequestSearch(e.target.value)}
                  style={{ ...CONTROL_STYLE, width: "220px" }}
                />
                <select
                  value={requestStatusFilter}
                  onChange={(e) =>
                    setRequestStatusFilter(e.target.value as AccessRequestStatus | "")
                  }
                  style={CONTROL_STYLE}
                >
                  <option value="">All Statuses</option>
                  <option value="PENDING">Pending</option>
                  <option value="APPROVED">Approved</option>
                  <option value="DENIED">Denied</option>
                </select>
                {canApproveRequests && (
                  <select
                    value={requestScope}
                    onChange={(e) => {
                      const next = e.target.value as ServiceDeskScope;
                      setRequestScope(next);
                      void loadAccessRequests({ scopeOverride: next });
                    }}
                    style={CONTROL_STYLE}
                  >
                    <option value="all">All Access Requests</option>
                    <option value="own">My Requests</option>
                  </select>
                )}
                <button
                  type="button"
                  onClick={() => void loadAccessRequests({ scopeOverride: requestScope })}
                  style={buttonStyle("secondary")}
                >
                  Filter
                </button>
              </div>

              {canCreateRequest && (
                <button
                  type="button"
                  onClick={() => setShowNewRequest((v) => !v)}
                  style={buttonStyle("primary")}
                >
                  {showNewRequest ? "Cancel" : "+ Request Access"}
                </button>
              )}
            </div>

            {/* New Access Request Form */}
            {showNewRequest && canCreateRequest && (
              <form
                onSubmit={handleCreateAccessRequest}
                style={{
                  padding: "20px",
                  borderRadius: "var(--rounded-lg)",
                  border: "1px solid var(--color-hairline)",
                  backgroundColor: "var(--color-surface-card)",
                  display: "flex",
                  flexDirection: "column",
                  gap: "14px",
                }}
              >
                <div style={SECTION_LABEL_STYLE}>Submit System Access Request</div>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
                    gap: "12px",
                  }}
                >
                  <label style={FIELD_LABEL_STYLE}>
                    <span>Target System</span>
                    <input
                      type="text"
                      required
                      value={reqSystem}
                      onChange={(e) => setReqSystem(e.target.value)}
                      placeholder="e.g. AWS Staging Sandbox"
                      style={CONTROL_STYLE}
                    />
                  </label>
                  <label style={FIELD_LABEL_STYLE}>
                    <span>Requested Role</span>
                    <input
                      type="text"
                      required
                      value={reqRole}
                      onChange={(e) => setReqRole(e.target.value)}
                      placeholder="e.g. Viewer, Developer, Analyst"
                      style={CONTROL_STYLE}
                    />
                  </label>
                </div>
                <label style={FIELD_LABEL_STYLE}>
                  <span>Business Justification</span>
                  <textarea
                    required
                    rows={3}
                    value={reqJustification}
                    onChange={(e) => setReqJustification(e.target.value)}
                    placeholder="Explain why this access is needed and the expected duration."
                    style={TEXTAREA_STYLE}
                  />
                </label>
                <div style={{ display: "flex", justifyContent: "flex-end" }}>
                  <button
                    type="submit"
                    disabled={creatingRequest}
                    style={buttonStyle("primary", creatingRequest)}
                  >
                    {creatingRequest ? "Submitting..." : "Submit Access Request"}
                  </button>
                </div>
              </form>
            )}

            {/* Access Requests Master-Detail */}
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "minmax(280px, 1fr) minmax(320px, 1.3fr)",
                gap: "16px",
                alignItems: "start",
              }}
            >
              {/* List */}
              <div
                style={{
                  borderRadius: "var(--rounded-lg)",
                  border: "1px solid var(--color-hairline)",
                  backgroundColor: "var(--color-surface-card)",
                  overflow: "hidden",
                }}
              >
                {requestsLoading ? (
                  <div style={{ padding: "24px", fontSize: "14px", color: "var(--color-muted)" }}>
                    Loading access requests...
                  </div>
                ) : accessRequests.length === 0 ? (
                  <div style={{ padding: "24px", fontSize: "14px", color: "var(--color-muted)" }}>
                    No access requests match the current filter.
                  </div>
                ) : (
                  accessRequests.map((req) => {
                    const isSelected = selectedRequest?.id === req.id;
                    return (
                      <button
                        key={req.id}
                        type="button"
                        onClick={() => {
                          setSelectedRequest(req);
                          setDecisionNotes(req.decision_notes ?? "");
                        }}
                        style={{
                          width: "100%",
                          textAlign: "left",
                          padding: "14px 16px",
                          border: "none",
                          borderBottom: "1px solid var(--color-hairline-soft)",
                          backgroundColor: isSelected
                            ? "var(--color-canvas-soft)"
                            : "var(--color-surface-card)",
                          cursor: "pointer",
                          display: "flex",
                          flexDirection: "column",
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
                          <span
                            style={{
                              fontFamily: "var(--font-mono)",
                              fontSize: "12px",
                              color: "var(--color-muted)",
                            }}
                          >
                            {req.request_number}
                          </span>
                          <StatusPill status={req.status} />
                        </div>
                        <div style={{ fontSize: "15px", fontWeight: 500, color: "var(--color-ink)" }}>
                          {req.target_system}
                        </div>
                        <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                          Role: {req.requested_role} · By {req.requester.full_name}
                        </div>
                      </button>
                    );
                  })
                )}
              </div>

              {/* Detail & Approval */}
              <div
                style={{
                  padding: "20px",
                  borderRadius: "var(--rounded-lg)",
                  border: "1px solid var(--color-hairline)",
                  backgroundColor: "var(--color-surface-card)",
                  display: "flex",
                  flexDirection: "column",
                  gap: "16px",
                }}
              >
                {!selectedRequest ? (
                  <div style={{ fontSize: "14px", color: "var(--color-muted)" }}>
                    Select an access request to view details.
                  </div>
                ) : (
                  <>
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "flex-start",
                        gap: "12px",
                      }}
                    >
                      <div>
                        <div
                          style={{
                            fontFamily: "var(--font-mono)",
                            fontSize: "12px",
                            color: "var(--color-muted)",
                          }}
                        >
                          {selectedRequest.request_number} · Access Request
                        </div>
                        <h2
                          style={{
                            fontSize: "20px",
                            fontWeight: 500,
                            color: "var(--color-ink)",
                            marginTop: "4px",
                          }}
                        >
                          {selectedRequest.target_system}
                        </h2>
                      </div>
                      <StatusPill status={selectedRequest.status} />
                    </div>

                    <div
                      style={{
                        display: "grid",
                        gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                        gap: "12px",
                        padding: "12px",
                        borderRadius: "var(--rounded-md)",
                        backgroundColor: "var(--color-canvas-soft)",
                        border: "1px solid var(--color-hairline-soft)",
                        fontSize: "13px",
                      }}
                    >
                      <div>
                        <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>Requester</div>
                        <div style={{ color: "var(--color-ink)", fontWeight: 500 }}>
                          {selectedRequest.requester.full_name}
                        </div>
                      </div>
                      <div>
                        <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>
                          Requested Role
                        </div>
                        <div style={{ color: "var(--color-ink)", fontWeight: 500 }}>
                          {selectedRequest.requested_role}
                        </div>
                      </div>
                      <div>
                        <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>Approver</div>
                        <div style={{ color: "var(--color-ink)" }}>
                          {selectedRequest.approver?.full_name ?? "Pending review"}
                        </div>
                      </div>
                      <div>
                        <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>Decided</div>
                        <div style={{ color: "var(--color-ink)" }}>
                          {formatDateTime(selectedRequest.decided_at)}
                        </div>
                      </div>
                    </div>

                    <div>
                      <div style={SECTION_LABEL_STYLE}>Justification</div>
                      <p style={{ fontSize: "14px", lineHeight: 1.6, color: "var(--color-body)", marginTop: "6px" }}>
                        {selectedRequest.justification}
                      </p>
                    </div>

                    {selectedRequest.decision_notes && selectedRequest.status !== "PENDING" && (
                      <div
                        style={{
                          padding: "12px",
                          borderRadius: "var(--rounded-md)",
                          border: "1px solid var(--color-hairline)",
                          backgroundColor: "var(--color-canvas-soft)",
                        }}
                      >
                        <div style={SECTION_LABEL_STYLE}>Decision Notes</div>
                        <p style={{ fontSize: "14px", color: "var(--color-ink)", marginTop: "6px" }}>
                          {selectedRequest.decision_notes}
                        </p>
                      </div>
                    )}

                    {canApproveRequests && selectedRequest.status === "PENDING" && (
                      <div
                        style={{
                          borderTop: "1px solid var(--color-hairline)",
                          paddingTop: "16px",
                          display: "flex",
                          flexDirection: "column",
                          gap: "12px",
                        }}
                      >
                        <div style={SECTION_LABEL_STYLE}>
                          IT Admin Access Decision
                        </div>
                        <label style={FIELD_LABEL_STYLE}>
                          <span>Decision Notes</span>
                          <textarea
                            rows={2}
                            value={decisionNotes}
                            onChange={(e) => setDecisionNotes(e.target.value)}
                            placeholder="Optional approval conditions or denial reason..."
                            style={TEXTAREA_STYLE}
                          />
                        </label>
                        <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
                          <button
                            type="button"
                            disabled={submittingDecision}
                            onClick={() => void handleDecision("DENIED")}
                            style={{
                              ...buttonStyle("secondary", submittingDecision),
                              borderColor: "var(--color-semantic-error)",
                              color: "var(--color-semantic-error)",
                            }}
                          >
                            Deny Request
                          </button>
                          <button
                            type="button"
                            disabled={submittingDecision}
                            onClick={() => void handleDecision("APPROVED")}
                            style={buttonStyle("primary", submittingDecision)}
                          >
                            Approve Request
                          </button>
                        </div>
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
      )}
    </AppShell>
  );
}
