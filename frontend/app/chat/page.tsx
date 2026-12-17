"use client";

import Link from "next/link";
import { FormEvent, KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { ApprovalCard } from "@/components/ApprovalCard";
import {
  ApiError,
  ApprovalRecord,
  ConversationDetailResponse,
  ConversationSummary,
  PendingApprovalCardData,
  createConversation,
  deleteConversation,
  fetchApprovals,
  fetchConversationDetail,
  fetchConversations,
  sendChatMessage,
} from "@/lib/api";

function formatShortTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function OrbitChatWorkspace() {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConversation, setActiveConversation] =
    useState<ConversationDetailResponse | null>(null);
  const [approvalsById, setApprovalsById] = useState<Record<string, ApprovalRecord>>({});
  const [pendingTotal, setPendingTotal] = useState<number>(0);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [sending, setSending] = useState(false);
  const [creating, setCreating] = useState(false);
  const [draftInput, setDraftInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const loadApprovals = useCallback(async (conversationId?: string) => {
    try {
      const [convApprovals, allPending] = await Promise.all([
        conversationId ? fetchApprovals({ conversation_id: conversationId }) : Promise.resolve(null),
        fetchApprovals({ status: "PENDING" }),
      ]);
      setPendingTotal(allPending.total);
      if (convApprovals) {
        const nextMap: Record<string, ApprovalRecord> = {};
        for (const item of convApprovals.approvals) {
          nextMap[item.id] = item;
        }
        setApprovalsById((prev) => ({ ...prev, ...nextMap }));
      }
    } catch {
      // Non-fatal; inline cards fall back to message metadata
    }
  }, []);

  const selectConversation = useCallback(
    async (conversationId: string) => {
      setLoadingDetail(true);
      setError(null);
      try {
        const detail = await fetchConversationDetail(conversationId);
        setActiveConversation(detail);
        await loadApprovals(conversationId);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Failed to load conversation.");
      } finally {
        setLoadingDetail(false);
      }
    },
    [loadApprovals],
  );

  const loadInitial = useCallback(async () => {
    setLoadingList(true);
    setError(null);
    try {
      const list = await fetchConversations();
      setConversations(list.conversations);
      if (list.conversations.length > 0) {
        await selectConversation(list.conversations[0].id);
      } else {
        await loadApprovals();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load conversations.");
    } finally {
      setLoadingList(false);
    }
  }, [loadApprovals, selectConversation]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeConversation?.messages.length]);

  async function handleNewConversation() {
    setCreating(true);
    setError(null);
    try {
      const created = await createConversation("New Conversation");
      setConversations((prev) => [
        {
          id: created.id,
          user_id: created.user_id,
          title: created.title,
          created_at: created.created_at,
          updated_at: created.updated_at,
        },
        ...prev,
      ]);
      setActiveConversation(created);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create conversation.");
    } finally {
      setCreating(false);
    }
  }

  async function handleDeleteConversation(conversationId: string) {
    setError(null);
    try {
      await deleteConversation(conversationId);
      const remaining = conversations.filter((c) => c.id !== conversationId);
      setConversations(remaining);
      if (activeConversation?.id === conversationId) {
        if (remaining.length > 0) {
          await selectConversation(remaining[0].id);
        } else {
          setActiveConversation(null);
        }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete conversation.");
    }
  }

  async function submitMessage() {
    const content = draftInput.trim();
    if (!content || sending) return;

    setSending(true);
    setError(null);
    try {
      let targetConvId = activeConversation?.id;
      if (!targetConvId) {
        const titleSnippet = content.length > 48 ? `${content.slice(0, 45)}...` : content;
        const created = await createConversation(titleSnippet);
        setConversations((prev) => [
          {
            id: created.id,
            user_id: created.user_id,
            title: created.title,
            created_at: created.created_at,
            updated_at: created.updated_at,
          },
          ...prev,
        ]);
        setActiveConversation(created);
        targetConvId = created.id;
      }

      setDraftInput("");
      const reply = await sendChatMessage(targetConvId, content);

      setActiveConversation((prev) => {
        if (!prev || prev.id !== targetConvId) return prev;
        return {
          ...prev,
          updated_at: reply.assistant_message.created_at,
          messages: [...prev.messages, reply.user_message, reply.assistant_message],
        };
      });

      setConversations((prev) =>
        prev.map((c) =>
          c.id === targetConvId ? { ...c, updated_at: reply.assistant_message.created_at } : c,
        ),
      );

      await loadApprovals(targetConvId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to send message.");
    } finally {
      setSending(false);
    }
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    void submitMessage();
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void submitMessage();
    }
  }

  function handleApprovalUpdated(updated: ApprovalRecord) {
    setApprovalsById((prev) => ({ ...prev, [updated.id]: updated }));
    void loadApprovals(activeConversation?.id);
  }

  return (
    <div style={{ display: "grid", gap: "16px" }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "16px",
          flexWrap: "wrap",
        }}
      >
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
            Orbit Chat
          </h1>
          <p style={{ fontSize: "14px", color: "var(--color-body)", marginTop: "4px" }}>
            Ask questions, search internal knowledge, and coordinate Acme Technologies workflows.
          </p>
        </div>

        <Link
          href="/approvals"
          style={{
            backgroundColor: "var(--color-surface-card)",
            color: "var(--color-ink)",
            border: "1px solid var(--color-hairline-strong)",
            borderRadius: "var(--rounded-md)",
            padding: "8px 14px",
            fontSize: "13px",
            fontWeight: 500,
            display: "inline-flex",
            alignItems: "center",
            gap: "8px",
          }}
        >
          <span>Approvals</span>
          {pendingTotal > 0 && (
            <span
              style={{
                backgroundColor: "var(--color-primary)",
                color: "var(--color-on-primary)",
                borderRadius: "var(--rounded-pill)",
                padding: "2px 8px",
                fontSize: "11px",
                fontWeight: 600,
              }}
            >
              {pendingTotal}
            </span>
          )}
        </Link>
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

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "250px minmax(0, 1fr)",
          gap: "16px",
          alignItems: "stretch",
          minHeight: "560px",
        }}
      >
        {/* Conversation Sidebar */}
        <aside
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "12px",
            display: "flex",
            flexDirection: "column",
            gap: "12px",
          }}
        >
          <button
            type="button"
            onClick={handleNewConversation}
            disabled={creating}
            style={{
              backgroundColor: "var(--color-primary)",
              color: "var(--color-on-primary)",
              border: "none",
              borderRadius: "var(--rounded-md)",
              height: "40px",
              padding: "10px 14px",
              fontSize: "14px",
              fontWeight: 500,
              cursor: creating ? "not-allowed" : "pointer",
            }}
          >
            {creating ? "Creating..." : "New Conversation"}
          </button>

          <div
            style={{
              fontSize: "11px",
              fontWeight: 600,
              letterSpacing: "0.88px",
              textTransform: "uppercase",
              color: "var(--color-muted)",
              padding: "0 4px",
            }}
          >
            Conversations
          </div>

          <div style={{ display: "grid", gap: "4px", overflowY: "auto" }}>
            {loadingList ? (
              <div style={{ fontSize: "13px", color: "var(--color-muted)", padding: "8px 4px" }}>
                Loading conversations...
              </div>
            ) : conversations.length === 0 ? (
              <div style={{ fontSize: "13px", color: "var(--color-muted)", padding: "8px 4px" }}>
                No conversations yet. Start a new chat below.
              </div>
            ) : (
              conversations.map((conv) => {
                const isActive = activeConversation?.id === conv.id;
                return (
                  <div
                    key={conv.id}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: "6px",
                      padding: "8px 10px",
                      borderRadius: "var(--rounded-sm)",
                      backgroundColor: isActive ? "var(--color-canvas)" : "transparent",
                      border: isActive
                        ? "1px solid var(--color-hairline)"
                        : "1px solid transparent",
                    }}
                  >
                    <button
                      type="button"
                      onClick={() => void selectConversation(conv.id)}
                      style={{
                        flex: 1,
                        textAlign: "left",
                        backgroundColor: "transparent",
                        border: "none",
                        cursor: "pointer",
                        color: "var(--color-ink)",
                        fontSize: "13px",
                        fontWeight: isActive ? 600 : 400,
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                      title={conv.title}
                    >
                      {conv.title}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteConversation(conv.id)}
                      aria-label={`Delete ${conv.title}`}
                      style={{
                        backgroundColor: "transparent",
                        border: "none",
                        color: "var(--color-muted)",
                        fontSize: "12px",
                        cursor: "pointer",
                        padding: "2px 4px",
                      }}
                    >
                      ×
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </aside>

        {/* Main Chat Pane */}
        <section
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            display: "flex",
            flexDirection: "column",
            minHeight: "560px",
            maxHeight: "72vh",
          }}
        >
          <div
            style={{
              padding: "14px 20px",
              borderBottom: "1px solid var(--color-hairline)",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "12px",
            }}
          >
            <span style={{ fontSize: "15px", fontWeight: 600, color: "var(--color-ink)" }}>
              {activeConversation?.title ?? "Start a conversation"}
            </span>
            {activeConversation && (
              <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                {activeConversation.messages.length} messages
              </span>
            )}
          </div>

          <div
            style={{
              flex: 1,
              overflowY: "auto",
              padding: "20px",
              display: "grid",
              gap: "14px",
              alignContent: "start",
            }}
          >
            {loadingDetail ? (
              <div style={{ fontSize: "14px", color: "var(--color-muted)" }}>
                Loading messages...
              </div>
            ) : !activeConversation || activeConversation.messages.length === 0 ? (
              <div
                style={{
                  backgroundColor: "var(--color-canvas-soft)",
                  border: "1px solid var(--color-hairline)",
                  borderRadius: "var(--rounded-lg)",
                  padding: "20px",
                  display: "grid",
                  gap: "8px",
                }}
              >
                <div style={{ fontSize: "15px", fontWeight: 600, color: "var(--color-ink)" }}>
                  How can Orbit help today?
                </div>
                <p style={{ fontSize: "14px", color: "var(--color-body)" }}>
                  Ask about company policies, search emails, create tasks or IT tickets, or request
                  system access. Actions that send emails or request access will pause for your
                  explicit approval.
                </p>
              </div>
            ) : (
              activeConversation.messages.map((msg) => {
                const isUser = msg.role === "user";
                const pendingList: PendingApprovalCardData[] = Array.isArray(
                  msg.metadata?.pending_approvals,
                )
                  ? msg.metadata.pending_approvals
                  : [];

                return (
                  <div
                    key={msg.id}
                    style={{
                      display: "grid",
                      gap: "10px",
                      padding: "14px 16px",
                      borderRadius: "var(--rounded-lg)",
                      backgroundColor: isUser
                        ? "var(--color-canvas-soft)"
                        : "var(--color-surface-card)",
                      border: "1px solid var(--color-hairline)",
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "8px",
                      }}
                    >
                      <span
                        style={{
                          fontSize: "11px",
                          fontWeight: 600,
                          letterSpacing: "0.88px",
                          textTransform: "uppercase",
                          color: isUser ? "var(--color-muted)" : "var(--color-primary)",
                        }}
                      >
                        {isUser ? "You" : "Orbit"}
                      </span>
                      <span style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                        {formatShortTime(msg.created_at)}
                      </span>
                    </div>

                    <div
                      style={{
                        fontSize: "14px",
                        lineHeight: 1.55,
                        color: "var(--color-ink)",
                        whiteSpace: "pre-wrap",
                      }}
                    >
                      {msg.content}
                    </div>

                    {pendingList.length > 0 && (
                      <div style={{ display: "grid", gap: "10px", marginTop: "4px" }}>
                        {pendingList.map((item, idx) => {
                          const live = item.approval_id
                            ? approvalsById[item.approval_id]
                            : undefined;
                          return (
                            <ApprovalCard
                              key={item.approval_id ?? `${msg.id}-approval-${idx}`}
                              approval={live}
                              fallback={item}
                              onUpdated={handleApprovalUpdated}
                            />
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })
            )}
            <div ref={messagesEndRef} />
          </div>

          <form
            onSubmit={handleFormSubmit}
            style={{
              padding: "14px 20px",
              borderTop: "1px solid var(--color-hairline)",
              display: "flex",
              gap: "12px",
              alignItems: "flex-end",
              backgroundColor: "var(--color-canvas-soft)",
              borderBottomLeftRadius: "var(--rounded-lg)",
              borderBottomRightRadius: "var(--rounded-lg)",
            }}
          >
            <textarea
              value={draftInput}
              onChange={(e) => setDraftInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask Orbit to search docs, draft an email, create a task, or request access..."
              rows={2}
              disabled={sending}
              style={{
                flex: 1,
                resize: "none",
                padding: "10px 14px",
                borderRadius: "var(--rounded-md)",
                border: "1px solid var(--color-hairline-strong)",
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                fontSize: "14px",
                fontFamily: "inherit",
                lineHeight: 1.45,
              }}
            />
            <button
              type="submit"
              disabled={sending || !draftInput.trim()}
              style={{
                backgroundColor: "var(--color-primary)",
                color: "var(--color-on-primary)",
                border: "none",
                borderRadius: "var(--rounded-md)",
                padding: "10px 18px",
                height: "40px",
                fontSize: "14px",
                fontWeight: 500,
                cursor: sending || !draftInput.trim() ? "not-allowed" : "pointer",
                opacity: sending || !draftInput.trim() ? 0.6 : 1,
              }}
            >
              {sending ? "Sending..." : "Send"}
            </button>
          </form>
        </section>
      </div>
    </div>
  );
}

export default function ChatPage() {
  return <AppShell>{() => <OrbitChatWorkspace />}</AppShell>;
}
