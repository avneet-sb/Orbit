"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  createEmailDraft,
  EmailDetail,
  EmailFolder,
  EmailRecipientOption,
  EmailSummary,
  fetchEmailDetail,
  fetchEmailMessages,
  fetchEmailRecipients,
  sendEmailDraft,
  updateEmailDraft,
  UserIdentity,
} from "@/lib/api";

const FOLDERS: Array<{ key: EmailFolder; label: string }> = [
  { key: "inbox", label: "Inbox" },
  { key: "sent", label: "Sent" },
  { key: "drafts", label: "Drafts" },
];

const CONTROL_STYLE = {
  height: "40px",
  padding: "0 12px",
  borderRadius: "var(--rounded-md)",
  border: "1px solid var(--color-hairline-strong)",
  backgroundColor: "var(--color-surface-card)",
  color: "var(--color-ink)",
  fontSize: "14px",
} as const;

const SECTION_LABEL_STYLE = {
  fontSize: "11px",
  fontWeight: 600,
  letterSpacing: "0.88px",
  textTransform: "uppercase" as const,
  color: "var(--color-muted)",
} as const;

function formatTimestamp(iso: string | null): string {
  if (!iso) return "Draft";
  try {
    return new Date(iso).toLocaleString("en-US", {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function StatusPill({ status, isRead }: { status: string; isRead: boolean }) {
  const isDraft = status === "DRAFT";
  const label = isDraft ? "Draft" : !isRead ? "Unread" : "Sent";
  return (
    <span
      className="mono"
      style={{
        fontSize: "11px",
        padding: "2px 8px",
        borderRadius: "var(--rounded-pill)",
        border: `1px solid ${
          isDraft || !isRead ? "var(--color-hairline-strong)" : "var(--color-hairline)"
        }`,
        backgroundColor:
          isDraft || !isRead ? "var(--color-surface-strong)" : "var(--color-canvas-soft)",
        color: isDraft || !isRead ? "var(--color-ink)" : "var(--color-muted)",
        whiteSpace: "nowrap",
      }}
    >
      {label}
    </span>
  );
}

function EmailWorkspace({ user }: { user: UserIdentity }) {
  const [folder, setFolder] = useState<EmailFolder>("inbox");
  const [searchQuery, setSearchQuery] = useState("");
  const [messages, setMessages] = useState<EmailSummary[]>([]);
  const [canDraft, setCanDraft] = useState(false);
  const [canSend, setCanSend] = useState(false);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedEmail, setSelectedEmail] = useState<EmailDetail | null>(null);
  const [recipients, setRecipients] = useState<EmailRecipientOption[]>([]);

  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Compose / Draft editor state
  const [showCompose, setShowCompose] = useState(false);
  const [editingDraftId, setEditingDraftId] = useState<string | null>(null);
  const [composeThreadId, setComposeThreadId] = useState<string | undefined>(undefined);
  const [recipientUserId, setRecipientUserId] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [savingDraft, setSavingDraft] = useState(false);
  const [composeError, setComposeError] = useState<string | null>(null);

  // Send confirmation modal state
  const [confirmDraft, setConfirmDraft] = useState<EmailDetail | null>(null);
  const [sending, setSending] = useState(false);

  const loadRecipients = useCallback(async () => {
    try {
      const res = await fetchEmailRecipients();
      setRecipients(res.recipients.filter((r) => r.id !== user.id));
    } catch {
      // Non-fatal if user lacks email:draft:own
    }
  }, [user.id]);

  const loadMessages = useCallback(async (activeFolder: EmailFolder, q: string) => {
    setLoadingList(true);
    setError(null);
    try {
      const res = await fetchEmailMessages({
        folder: activeFolder,
        q: q.trim() || undefined,
      });
      setMessages(res.messages);
      setCanDraft(res.can_draft);
      setCanSend(res.can_send);
      setSelectedId((prev) => {
        if (prev && res.messages.some((m) => m.id === prev)) {
          return prev;
        }
        return res.messages[0]?.id ?? null;
      });
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to load emails.");
      setMessages([]);
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    loadRecipients();
  }, [loadRecipients]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadMessages(folder, searchQuery);
    }, 150);
    return () => clearTimeout(timer);
  }, [folder, searchQuery, loadMessages]);

  useEffect(() => {
    if (!selectedId) {
      setSelectedEmail(null);
      return;
    }
    let cancelled = false;
    setLoadingDetail(true);
    fetchEmailDetail(selectedId)
      .then((detail) => {
        if (!cancelled) {
          setSelectedEmail(detail);
          setMessages((prev) =>
            prev.map((m) => (m.id === detail.id ? { ...m, is_read: detail.is_read } : m)),
          );
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setSelectedEmail(null);
          setError(err instanceof ApiError ? err.message : "Failed to load email.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingDetail(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  const openNewCompose = () => {
    setNotice(null);
    setComposeError(null);
    setEditingDraftId(null);
    setComposeThreadId(undefined);
    setRecipientUserId(recipients[0]?.id ?? "");
    setSubject("");
    setBody("");
    setShowCompose(true);
  };

  const openReplyCompose = (email: EmailDetail) => {
    setNotice(null);
    setComposeError(null);
    setEditingDraftId(null);
    setComposeThreadId(email.thread_id);
    const replyTarget =
      email.sender.id === user.id ? email.recipient.id : email.sender.id;
    setRecipientUserId(replyTarget);
    setSubject(email.subject.startsWith("Re:") ? email.subject : `Re: ${email.subject}`);
    setBody("");
    setShowCompose(true);
  };

  const openEditDraft = (draft: EmailDetail) => {
    setNotice(null);
    setComposeError(null);
    setEditingDraftId(draft.id);
    setComposeThreadId(draft.thread_id);
    setRecipientUserId(draft.recipient.id);
    setSubject(draft.subject);
    setBody(draft.body);
    setShowCompose(true);
  };

  const saveDraft = async (): Promise<EmailDetail | null> => {
    setComposeError(null);
    if (!recipientUserId) {
      setComposeError("Please select an internal recipient.");
      return null;
    }
    if (!subject.trim() || !body.trim()) {
      setComposeError("Subject and message body are required.");
      return null;
    }

    setSavingDraft(true);
    try {
      const saved = editingDraftId
        ? await updateEmailDraft(editingDraftId, {
            recipient_user_id: recipientUserId,
            subject: subject.trim(),
            body: body.trim(),
          })
        : await createEmailDraft({
            recipient_user_id: recipientUserId,
            subject: subject.trim(),
            body: body.trim(),
            thread_id: composeThreadId,
          });
      setEditingDraftId(saved.id);
      setSelectedId(saved.id);
      setSelectedEmail(saved);
      setNotice("Draft saved locally.");
      await loadMessages(folder, searchQuery);
      return saved;
    } catch (err: unknown) {
      setComposeError(err instanceof ApiError ? err.message : "Failed to save draft.");
      return null;
    } finally {
      setSavingDraft(false);
    }
  };

  const handleSaveDraftSubmit = async (e: FormEvent) => {
    e.preventDefault();
    await saveDraft();
  };

  const handleRequestSendFromCompose = async () => {
    const saved = await saveDraft();
    if (saved) {
      setConfirmDraft(saved);
    }
  };

  const handleConfirmSend = async () => {
    if (!confirmDraft) return;
    setSending(true);
    setError(null);
    try {
      const sent = await sendEmailDraft(confirmDraft.id, true);
      setConfirmDraft(null);
      setShowCompose(false);
      setEditingDraftId(null);
      setFolder("sent");
      setSelectedId(sent.id);
      setSelectedEmail(sent);
      setNotice(`Simulated email sent to ${sent.recipient.email}.`);
      await loadMessages("sent", searchQuery);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to send email.");
    } finally {
      setSending(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "24px" }}>
      {/* Header */}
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
          <p style={SECTION_LABEL_STYLE}>Acme Technologies Internal Mail</p>
          <h1
            style={{
              fontSize: "32px",
              fontWeight: 400,
              letterSpacing: "-0.64px",
              lineHeight: 1.2,
              color: "var(--color-ink)",
              marginTop: "6px",
            }}
          >
            Simulated Email
          </h1>
          <p style={{ fontSize: "14px", color: "var(--color-body)", marginTop: "6px" }}>
            Read your inbox and sent messages, save local drafts, and send simulated emails with
            explicit confirmation.
          </p>
        </div>

        {canDraft && (
          <button
            type="button"
            onClick={() => (showCompose ? setShowCompose(false) : openNewCompose())}
            style={{
              height: "40px",
              padding: "0 18px",
              borderRadius: "var(--rounded-md)",
              border: showCompose ? "1px solid var(--color-hairline-strong)" : "none",
              backgroundColor: showCompose
                ? "var(--color-surface-card)"
                : "var(--color-primary)",
              color: showCompose ? "var(--color-ink)" : "var(--color-on-primary)",
              fontSize: "14px",
              fontWeight: 500,
              cursor: "pointer",
            }}
          >
            {showCompose ? "Close Compose" : "Compose Email"}
          </button>
        )}
      </div>

      {/* Feedback banners */}
      {notice && (
        <div
          style={{
            padding: "12px 16px",
            borderRadius: "var(--rounded-md)",
            border: "1px solid var(--color-semantic-success)",
            backgroundColor: "var(--color-surface-card)",
            color: "var(--color-semantic-success)",
            fontSize: "13px",
          }}
        >
          {notice}
        </div>
      )}

      {error && (
        <div
          style={{
            padding: "12px 16px",
            borderRadius: "var(--rounded-md)",
            border: "1px solid var(--color-semantic-error)",
            backgroundColor: "var(--color-surface-card)",
            color: "var(--color-semantic-error)",
            fontSize: "13px",
          }}
        >
          {error}
        </div>
      )}

      {/* Compose / Edit Draft Panel */}
      {showCompose && canDraft && (
        <section
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "24px",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
              {editingDraftId ? "Edit Draft" : "New Simulated Email"}
            </h2>
            <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
              Local simulation only — no external SMTP
            </span>
          </div>

          <form
            onSubmit={handleSaveDraftSubmit}
            style={{ display: "flex", flexDirection: "column", gap: "14px", marginTop: "16px" }}
          >
            <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
              <label htmlFor="email-recipient" style={SECTION_LABEL_STYLE}>
                To (Internal Recipient)
              </label>
              <select
                id="email-recipient"
                value={recipientUserId}
                onChange={(e) => setRecipientUserId(e.target.value)}
                style={CONTROL_STYLE}
                required
              >
                <option value="">Select recipient...</option>
                {recipients.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.full_name} ({r.email}){r.department_name ? ` — ${r.department_name}` : ""}
                  </option>
                ))}
              </select>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
              <label htmlFor="email-subject" style={SECTION_LABEL_STYLE}>
                Subject
              </label>
              <input
                id="email-subject"
                type="text"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="Subject line"
                maxLength={255}
                style={CONTROL_STYLE}
                required
              />
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
              <label htmlFor="email-body" style={SECTION_LABEL_STYLE}>
                Message
              </label>
              <textarea
                id="email-body"
                value={body}
                onChange={(e) => setBody(e.target.value)}
                placeholder="Write your internal message..."
                rows={5}
                style={{
                  padding: "12px",
                  borderRadius: "var(--rounded-md)",
                  border: "1px solid var(--color-hairline-strong)",
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-ink)",
                  fontSize: "14px",
                  fontFamily: "inherit",
                  resize: "vertical",
                }}
                required
              />
            </div>

            {composeError && (
              <p style={{ fontSize: "13px", color: "var(--color-semantic-error)" }}>
                {composeError}
              </p>
            )}

            <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
              <button
                type="submit"
                disabled={savingDraft}
                style={{
                  height: "40px",
                  padding: "0 18px",
                  borderRadius: "var(--rounded-md)",
                  border: "1px solid var(--color-hairline-strong)",
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-ink)",
                  fontSize: "14px",
                  fontWeight: 500,
                  cursor: savingDraft ? "not-allowed" : "pointer",
                }}
              >
                {savingDraft ? "Saving..." : "Save Draft"}
              </button>

              {canSend && (
                <button
                  type="button"
                  disabled={savingDraft}
                  onClick={handleRequestSendFromCompose}
                  style={{
                    height: "40px",
                    padding: "0 18px",
                    borderRadius: "var(--rounded-md)",
                    border: "none",
                    backgroundColor: "var(--color-primary)",
                    color: "var(--color-on-primary)",
                    fontSize: "14px",
                    fontWeight: 500,
                    cursor: savingDraft ? "not-allowed" : "pointer",
                  }}
                >
                  Send Email...
                </button>
              )}
            </div>
          </form>
        </section>
      )}

      {/* Folder Tabs + Search */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "12px",
        }}
      >
        <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
          {FOLDERS.map((tab) => {
            const active = folder === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => setFolder(tab.key)}
                style={{
                  height: "36px",
                  padding: "0 14px",
                  borderRadius: "var(--rounded-pill)",
                  border: `1px solid ${
                    active ? "var(--color-ink)" : "var(--color-hairline-strong)"
                  }`,
                  backgroundColor: active ? "var(--color-ink)" : "var(--color-surface-card)",
                  color: active ? "var(--color-canvas)" : "var(--color-ink)",
                  fontSize: "13px",
                  fontWeight: 500,
                  cursor: "pointer",
                }}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        <input
          type="search"
          aria-label="Search emails"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search subject, body, or person..."
          style={{ ...CONTROL_STYLE, minWidth: "260px", flex: "1 1 260px", maxWidth: "420px" }}
        />
      </div>

      {/* Master-Detail Split */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))",
          gap: "20px",
          alignItems: "start",
        }}
      >
        {/* Message List */}
        <section
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              padding: "12px 16px",
              borderBottom: "1px solid var(--color-hairline)",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <span style={SECTION_LABEL_STYLE}>{folder}</span>
            <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
              {loadingList ? "Loading..." : `${messages.length} messages`}
            </span>
          </div>

          {!loadingList && messages.length === 0 ? (
            <div style={{ padding: "24px", fontSize: "14px", color: "var(--color-muted)" }}>
              No emails found in {folder}.
            </div>
          ) : (
            <ul style={{ listStyle: "none", display: "flex", flexDirection: "column" }}>
              {messages.map((msg) => {
                const isSelected = msg.id === selectedId;
                const counterparty = folder === "inbox" ? msg.sender : msg.recipient;
                return (
                  <li
                    key={msg.id}
                    style={{ borderBottom: "1px solid var(--color-hairline-soft)" }}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedId(msg.id)}
                      style={{
                        width: "100%",
                        textAlign: "left",
                        padding: "14px 16px",
                        border: "none",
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
                            fontSize: "14px",
                            fontWeight: !msg.is_read && folder === "inbox" ? 600 : 500,
                            color: "var(--color-ink)",
                          }}
                        >
                          {folder === "inbox" ? counterparty.full_name : `To: ${counterparty.full_name}`}
                        </span>
                        <StatusPill status={msg.status} isRead={msg.is_read} />
                      </div>
                      <div
                        style={{
                          fontSize: "14px",
                          fontWeight: 500,
                          color: "var(--color-ink)",
                        }}
                      >
                        {msg.subject}
                      </div>
                      <div
                        style={{
                          fontSize: "13px",
                          color: "var(--color-body)",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {msg.snippet}
                      </div>
                      <span
                        className="mono"
                        style={{ fontSize: "11px", color: "var(--color-muted)" }}
                      >
                        {formatTimestamp(msg.sent_at ?? msg.updated_at)}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Message Detail & Thread View */}
        <section
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "24px",
            minHeight: "340px",
          }}
        >
          {loadingDetail ? (
            <p style={{ fontSize: "14px", color: "var(--color-muted)" }}>Loading message...</p>
          ) : !selectedEmail ? (
            <p style={{ fontSize: "14px", color: "var(--color-muted)" }}>
              Select an email from the list to read its contents.
            </p>
          ) : (
            <article style={{ display: "flex", flexDirection: "column", gap: "18px" }}>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  gap: "12px",
                  flexWrap: "wrap",
                }}
              >
                <div>
                  <h2
                    style={{
                      fontSize: "22px",
                      fontWeight: 400,
                      letterSpacing: "-0.11px",
                      color: "var(--color-ink)",
                    }}
                  >
                    {selectedEmail.subject}
                  </h2>
                  <p className="mono" style={{ fontSize: "12px", color: "var(--color-muted)", marginTop: "4px" }}>
                    From: {selectedEmail.sender.full_name} &lt;{selectedEmail.sender.email}&gt;
                  </p>
                  <p className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                    To: {selectedEmail.recipient.full_name} &lt;{selectedEmail.recipient.email}&gt;
                  </p>
                </div>

                <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                  {selectedEmail.status === "DRAFT" && canDraft && (
                    <button
                      type="button"
                      onClick={() => openEditDraft(selectedEmail)}
                      style={{
                        height: "36px",
                        padding: "0 14px",
                        borderRadius: "var(--rounded-md)",
                        border: "1px solid var(--color-hairline-strong)",
                        backgroundColor: "var(--color-surface-card)",
                        color: "var(--color-ink)",
                        fontSize: "13px",
                        fontWeight: 500,
                        cursor: "pointer",
                      }}
                    >
                      Edit Draft
                    </button>
                  )}
                  {selectedEmail.status === "DRAFT" && canSend && (
                    <button
                      type="button"
                      onClick={() => setConfirmDraft(selectedEmail)}
                      style={{
                        height: "36px",
                        padding: "0 14px",
                        borderRadius: "var(--rounded-md)",
                        border: "none",
                        backgroundColor: "var(--color-primary)",
                        color: "var(--color-on-primary)",
                        fontSize: "13px",
                        fontWeight: 500,
                        cursor: "pointer",
                      }}
                    >
                      Send Email...
                    </button>
                  )}
                  {selectedEmail.status === "SENT" && canDraft && (
                    <button
                      type="button"
                      onClick={() => openReplyCompose(selectedEmail)}
                      style={{
                        height: "36px",
                        padding: "0 14px",
                        borderRadius: "var(--rounded-md)",
                        border: "1px solid var(--color-hairline-strong)",
                        backgroundColor: "var(--color-surface-card)",
                        color: "var(--color-ink)",
                        fontSize: "13px",
                        fontWeight: 500,
                        cursor: "pointer",
                      }}
                    >
                      Reply
                    </button>
                  )}
                </div>
              </div>

              <div
                style={{
                  padding: "16px",
                  borderRadius: "var(--rounded-md)",
                  border: "1px solid var(--color-hairline-soft)",
                  backgroundColor: "var(--color-canvas-soft)",
                  fontSize: "15px",
                  lineHeight: 1.6,
                  color: "var(--color-ink)",
                  whiteSpace: "pre-wrap",
                  wordBreak: "break-word",
                }}
              >
                {selectedEmail.body}
              </div>

              {selectedEmail.thread_messages.length > 1 && (
                <div style={{ display: "flex", flexDirection: "column", gap: "10px", paddingTop: "8px" }}>
                  <span style={SECTION_LABEL_STYLE}>
                    Thread ({selectedEmail.thread_messages.length} messages)
                  </span>
                  {selectedEmail.thread_messages.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setSelectedId(item.id)}
                      style={{
                        textAlign: "left",
                        padding: "10px 12px",
                        borderRadius: "var(--rounded-md)",
                        border: "1px solid var(--color-hairline)",
                        backgroundColor:
                          item.id === selectedEmail.id
                            ? "var(--color-canvas-soft)"
                            : "var(--color-surface-card)",
                        cursor: "pointer",
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          fontSize: "13px",
                          color: "var(--color-ink)",
                        }}
                      >
                        <span>{item.sender.full_name}</span>
                        <span className="mono" style={{ fontSize: "11px", color: "var(--color-muted)" }}>
                          {formatTimestamp(item.sent_at ?? item.updated_at)}
                        </span>
                      </div>
                      <p style={{ fontSize: "12px", color: "var(--color-body)", marginTop: "4px" }}>
                        {item.snippet}
                      </p>
                    </button>
                  ))}
                </div>
              )}
            </article>
          )}
        </section>
      </div>

      {/* Send Confirmation Modal */}
      {confirmDraft && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="confirm-send-title"
          style={{
            position: "fixed",
            inset: 0,
            backgroundColor: "rgba(38, 37, 30, 0.45)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "20px",
            zIndex: 50,
          }}
        >
          <div
            style={{
              width: "100%",
              maxWidth: "520px",
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline-strong)",
              borderRadius: "var(--rounded-lg)",
              padding: "24px",
              display: "flex",
              flexDirection: "column",
              gap: "16px",
            }}
          >
            <div>
              <p style={SECTION_LABEL_STYLE}>Explicit Confirmation Required</p>
              <h3
                id="confirm-send-title"
                style={{ fontSize: "20px", fontWeight: 500, color: "var(--color-ink)", marginTop: "4px" }}
              >
                Confirm Simulated Email Send
              </h3>
            </div>

            <div
              style={{
                padding: "12px 14px",
                borderRadius: "var(--rounded-md)",
                border: "1px solid var(--color-hairline)",
                backgroundColor: "var(--color-canvas-soft)",
                display: "flex",
                flexDirection: "column",
                gap: "6px",
              }}
            >
              <p className="mono" style={{ fontSize: "12px", color: "var(--color-ink)" }}>
                To: {confirmDraft.recipient.full_name} &lt;{confirmDraft.recipient.email}&gt;
              </p>
              <p className="mono" style={{ fontSize: "12px", color: "var(--color-ink)" }}>
                Subject: {confirmDraft.subject}
              </p>
              <p style={{ fontSize: "13px", color: "var(--color-body)", marginTop: "4px" }}>
                {confirmDraft.snippet}
              </p>
            </div>

            <p style={{ fontSize: "13px", color: "var(--color-muted)" }}>
              This transitions the draft from <span className="mono">DRAFT</span> to{" "}
              <span className="mono">SENT</span> in Orbit&apos;s local database and emits an audit
              event. No external SMTP or network calls are made.
            </p>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
              <button
                type="button"
                disabled={sending}
                onClick={() => setConfirmDraft(null)}
                style={{
                  height: "40px",
                  padding: "0 16px",
                  borderRadius: "var(--rounded-md)",
                  border: "1px solid var(--color-hairline-strong)",
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-ink)",
                  fontSize: "14px",
                  fontWeight: 500,
                  cursor: sending ? "not-allowed" : "pointer",
                }}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={sending}
                onClick={handleConfirmSend}
                style={{
                  height: "40px",
                  padding: "0 18px",
                  borderRadius: "var(--rounded-md)",
                  border: "none",
                  backgroundColor: "var(--color-primary)",
                  color: "var(--color-on-primary)",
                  fontSize: "14px",
                  fontWeight: 500,
                  cursor: sending ? "not-allowed" : "pointer",
                }}
              >
                {sending ? "Sending..." : "Confirm & Send"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function EmailPage() {
  return (
    <AppShell>
      {(user) => <EmailWorkspace user={user} />}
    </AppShell>
  );
}
