"use client";

import { ReactNode, useCallback, useEffect, useState } from "react";
import {
  DeveloperDocContentResponse,
  DeveloperDocItem,
  DeveloperRuntimeConfigResponse,
  fetchDeveloperDoc,
  fetchDeveloperDocs,
} from "@/lib/api";

interface DocsConfigTabProps {
  config: DeveloperRuntimeConfigResponse | null;
  onApiError: (err: unknown, fallbackMessage: string) => void;
}

function renderInlineMarkdown(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  const tokenRe = /(`[^`]+`|\*\*[^*]+\*\*)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let keyIdx = 0;

  while ((match = tokenRe.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    if (token.startsWith("`") && token.endsWith("`")) {
      parts.push(
        <code
          key={`code-${keyIdx++}`}
          className="mono"
          style={{
            fontSize: "12px",
            backgroundColor: "var(--color-canvas-soft)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-xs)",
            padding: "1px 5px",
            color: "var(--color-ink)",
          }}
        >
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith("**") && token.endsWith("**")) {
      parts.push(
        <strong key={`strong-${keyIdx++}`} style={{ color: "var(--color-ink)", fontWeight: 600 }}>
          {token.slice(2, -2)}
        </strong>,
      );
    }
    lastIndex = match.index + token.length;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }
  return parts;
}

function MarkdownViewer({ content }: { content: string }) {
  const lines = content.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let idx = 0;
  let keyCounter = 0;

  while (idx < lines.length) {
    const line = lines[idx];
    const trimmed = line.trim();

    if (!trimmed) {
      idx += 1;
      continue;
    }

    if (trimmed.startsWith("```")) {
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      idx += 1;
      while (idx < lines.length && !lines[idx].trim().startsWith("```")) {
        codeLines.push(lines[idx]);
        idx += 1;
      }
      idx += 1;
      blocks.push(
        <pre
          key={`pre-${keyCounter++}`}
          className="mono"
          aria-label={lang ? `${lang} code block` : "Code block"}
          style={{
            backgroundColor: "var(--color-canvas-soft)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-md)",
            padding: "14px",
            fontSize: "12px",
            lineHeight: 1.5,
            color: "var(--color-ink)",
            overflowX: "auto",
            whiteSpace: "pre",
          }}
        >
          {codeLines.join("\n")}
        </pre>,
      );
      continue;
    }

    if (trimmed === "---" || trimmed === "***") {
      blocks.push(
        <hr
          key={`hr-${keyCounter++}`}
          style={{
            border: "none",
            borderTop: "1px solid var(--color-hairline-soft)",
            margin: "4px 0",
          }}
        />,
      );
      idx += 1;
      continue;
    }

    const headingMatch = /^(#{1,4})\s+(.+)$/.exec(trimmed);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const text = headingMatch[2];
      const fontSize =
        level === 1 ? "22px" : level === 2 ? "18px" : level === 3 ? "15px" : "14px";
      const fontWeight = level <= 2 ? 400 : 600;
      blocks.push(
        <div
          key={`h-${keyCounter++}`}
          style={{
            fontSize,
            fontWeight,
            letterSpacing: level <= 2 ? "-0.015em" : "0",
            color: "var(--color-ink)",
            marginTop: level <= 2 ? "10px" : "4px",
          }}
        >
          {renderInlineMarkdown(text)}
        </div>,
      );
      idx += 1;
      continue;
    }

    if (trimmed.startsWith("|") && idx + 1 < lines.length && lines[idx + 1].trim().startsWith("|")) {
      const tableLines: string[] = [];
      while (idx < lines.length && lines[idx].trim().startsWith("|")) {
        tableLines.push(lines[idx].trim());
        idx += 1;
      }
      const parseCells = (row: string) =>
        row
          .replace(/^\|/, "")
          .replace(/\|$/, "")
          .split("|")
          .map((cell) => cell.trim());
      const headers = parseCells(tableLines[0]);
      const dataRows = tableLines.slice(2).map(parseCells);
      blocks.push(
        <div
          key={`tbl-${keyCounter++}`}
          style={{
            overflowX: "auto",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-md)",
          }}
        >
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "12px" }}>
            <thead>
              <tr style={{ backgroundColor: "var(--color-canvas-soft)" }}>
                {headers.map((header, hIdx) => (
                  <th
                    key={hIdx}
                    style={{
                      textAlign: "left",
                      padding: "8px 10px",
                      borderBottom: "1px solid var(--color-hairline)",
                      color: "var(--color-ink)",
                      fontWeight: 600,
                    }}
                  >
                    {renderInlineMarkdown(header)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {dataRows.map((cells, rIdx) => (
                <tr key={rIdx}>
                  {cells.map((cell, cIdx) => (
                    <td
                      key={cIdx}
                      style={{
                        padding: "8px 10px",
                        borderTop: "1px solid var(--color-hairline-soft)",
                        color: "var(--color-body)",
                        verticalAlign: "top",
                      }}
                    >
                      {renderInlineMarkdown(cell)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    if (/^[-*]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (idx < lines.length && /^[-*]\s+/.test(lines[idx].trim())) {
        items.push(lines[idx].trim().replace(/^[-*]\s+/, ""));
        idx += 1;
      }
      blocks.push(
        <ul
          key={`ul-${keyCounter++}`}
          style={{
            marginLeft: "20px",
            display: "grid",
            gap: "4px",
            fontSize: "13px",
            color: "var(--color-body)",
            lineHeight: 1.55,
          }}
        >
          {items.map((item, i) => (
            <li key={i}>{renderInlineMarkdown(item)}</li>
          ))}
        </ul>,
      );
      continue;
    }

    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = [];
      while (idx < lines.length && /^\d+\.\s+/.test(lines[idx].trim())) {
        items.push(lines[idx].trim().replace(/^\d+\.\s+/, ""));
        idx += 1;
      }
      blocks.push(
        <ol
          key={`ol-${keyCounter++}`}
          style={{
            marginLeft: "20px",
            display: "grid",
            gap: "4px",
            fontSize: "13px",
            color: "var(--color-body)",
            lineHeight: 1.55,
          }}
        >
          {items.map((item, i) => (
            <li key={i}>{renderInlineMarkdown(item)}</li>
          ))}
        </ol>,
      );
      continue;
    }

    const paraLines: string[] = [];
    while (
      idx < lines.length &&
      lines[idx].trim() &&
      !lines[idx].trim().startsWith("#") &&
      !lines[idx].trim().startsWith("```") &&
      !lines[idx].trim().startsWith("|") &&
      !/^[-*]\s+/.test(lines[idx].trim()) &&
      !/^\d+\.\s+/.test(lines[idx].trim()) &&
      lines[idx].trim() !== "---"
    ) {
      paraLines.push(lines[idx].trim());
      idx += 1;
    }
    blocks.push(
      <p
        key={`p-${keyCounter++}`}
        style={{
          fontSize: "13px",
          color: "var(--color-body)",
          lineHeight: 1.6,
        }}
      >
        {renderInlineMarkdown(paraLines.join(" "))}
      </p>,
    );
  }

  return <div style={{ display: "grid", gap: "12px" }}>{blocks}</div>;
}

export function DocsConfigTab({ config, onApiError }: DocsConfigTabProps) {
  const [docsList, setDocsList] = useState<DeveloperDocItem[]>([]);
  const [selectedDocName, setSelectedDocName] = useState<string>("DEVELOPER_GUIDE.md");
  const [activeDoc, setActiveDoc] = useState<DeveloperDocContentResponse | null>(null);
  const [loadingDocsList, setLoadingDocsList] = useState(true);
  const [loadingDocContent, setLoadingDocContent] = useState(false);
  const [showRawMarkdown, setShowRawMarkdown] = useState(false);

  const loadDoc = useCallback(
    async (docName: string) => {
      setSelectedDocName(docName);
      setLoadingDocContent(true);
      try {
        const doc = await fetchDeveloperDoc(docName);
        setActiveDoc(doc);
      } catch (err: unknown) {
        onApiError(err, `Unable to load documentation file '${docName}'.`);
      } finally {
        setLoadingDocContent(false);
      }
    },
    [onApiError],
  );

  useEffect(() => {
    let active = true;
    async function initDocs() {
      setLoadingDocsList(true);
      try {
        const listRes = await fetchDeveloperDocs();
        if (!active) return;
        setDocsList(listRes.docs);
        const firstAvailable = listRes.docs.find((d) => d.available);
        if (firstAvailable) {
          setSelectedDocName(firstAvailable.doc_name);
          setLoadingDocContent(true);
          const contentRes = await fetchDeveloperDoc(firstAvailable.doc_name);
          if (!active) return;
          setActiveDoc(contentRes);
        }
      } catch (err: unknown) {
        if (!active) return;
        onApiError(err, "Unable to load Developer documentation catalog.");
      } finally {
        if (active) {
          setLoadingDocsList(false);
          setLoadingDocContent(false);
        }
      }
    }
    void initDocs();
    return () => {
      active = false;
    };
  }, [onApiError]);

  const rows: Array<{ label: string; value: string }> = config
    ? [
        { label: "Environment", value: config.orbit_env },
        { label: "Application / Org", value: `${config.orbit_app_name} · ${config.orbit_org_name}` },
        { label: "Ollama Base URL", value: config.ollama_base_url },
        { label: "Ollama Chat Model", value: config.ollama_chat_model },
        { label: "Ollama Embedding Model", value: config.ollama_embedding_model },
        { label: "Sandbox Manager URL", value: config.sandbox_manager_url ?? "not configured" },
        {
          label: "Sandbox Timeout Bounds",
          value: `default ${config.sandbox_timeout_seconds}s / max ${config.sandbox_max_timeout_seconds}s`,
        },
        { label: "Sandbox Max IO Bytes", value: `${config.sandbox_max_io_bytes} bytes` },
        {
          label: "JWT Algorithm & Expiry",
          value: `${config.jwt_algorithm} · ${config.jwt_access_token_expire_minutes} min`,
        },
        {
          label: "Session Cookie Names",
          value: `business=${config.jwt_cookie_name} · developer=${config.developer_jwt_cookie_name}`,
        },
        { label: "JWT Cookie Secure", value: String(config.jwt_cookie_secure) },
        { label: "CORS Origins", value: config.cors_origins.join(", ") || "none" },
      ]
    : [];

  return (
    <div style={{ display: "grid", gap: "24px" }}>
      {/* Non-Secret Runtime Configuration */}
      <section style={{ display: "grid", gap: "12px" }}>
        <div style={{ display: "grid", gap: "4px" }}>
          <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
            Runtime Configuration (Non-Secret)
          </h2>
          <p style={{ fontSize: "13px", color: "var(--color-body)" }}>
            Effective local runtime parameters exposed for Developer verification. Database
            credentials and JWT signing keys are never exposed.
          </p>
        </div>

        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            overflow: "hidden",
          }}
        >
          {config ? (
            <div>
              {rows.map((row, idx) => (
                <div
                  key={row.label}
                  style={{
                    display: "grid",
                    gridTemplateColumns: "minmax(180px, 240px) minmax(0, 1fr)",
                    gap: "12px",
                    padding: "12px 18px",
                    borderTop: idx === 0 ? "none" : "1px solid var(--color-hairline-soft)",
                    alignItems: "center",
                  }}
                >
                  <div style={{ fontSize: "13px", fontWeight: 500, color: "var(--color-muted)" }}>
                    {row.label}
                  </div>
                  <div
                    className="mono"
                    style={{
                      fontSize: "13px",
                      color: "var(--color-ink)",
                      overflowWrap: "anywhere",
                    }}
                  >
                    {row.value}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div style={{ padding: "18px", fontSize: "13px", color: "var(--color-muted)" }}>
              Loading runtime configuration...
            </div>
          )}
        </div>
      </section>

      {/* Protected Developer Documentation Reader */}
      <section style={{ display: "grid", gap: "12px" }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-end",
            flexWrap: "wrap",
            gap: "12px",
          }}
        >
          <div style={{ display: "grid", gap: "4px" }}>
            <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
              Developer Documentation
            </h2>
            <p style={{ fontSize: "13px", color: "var(--color-body)" }}>
              Read-only allowlisted Developer documentation served via{" "}
              <code className="mono">GET /api/developer/docs/&#123;doc_name&#125;</code>. Isolated
              from ordinary tester accounts.
            </p>
          </div>

          <button
            type="button"
            onClick={() => setShowRawMarkdown((prev) => !prev)}
            style={{
              backgroundColor: "var(--color-surface-card)",
              color: "var(--color-ink)",
              border: "1px solid var(--color-hairline-strong)",
              borderRadius: "var(--rounded-md)",
              padding: "7px 12px",
              fontSize: "12px",
              fontWeight: 500,
              cursor: "pointer",
            }}
          >
            {showRawMarkdown ? "Formatted view" : "Raw markdown"}
          </button>
        </div>

        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "16px",
            alignItems: "flex-start",
          }}
        >
          <div
            role="list"
            aria-label="Allowlisted Developer documentation files"
            style={{
              flex: "1 1 260px",
              maxWidth: "320px",
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-lg)",
              padding: "12px",
              display: "grid",
              gap: "8px",
            }}
          >
            {loadingDocsList ? (
              <div style={{ fontSize: "13px", color: "var(--color-muted)" }}>
                Loading documentation index...
              </div>
            ) : (
              docsList.map((doc) => {
                const selected = selectedDocName === doc.doc_name;
                return (
                  <button
                    key={doc.doc_name}
                    type="button"
                    disabled={!doc.available}
                    onClick={() => void loadDoc(doc.doc_name)}
                    style={{
                      textAlign: "left",
                      backgroundColor: selected
                        ? "var(--color-canvas-soft)"
                        : "transparent",
                      border: selected
                        ? "1px solid var(--color-primary)"
                        : "1px solid var(--color-hairline-soft)",
                      borderRadius: "var(--rounded-md)",
                      padding: "10px 12px",
                      display: "grid",
                      gap: "4px",
                      cursor: doc.available ? "pointer" : "not-allowed",
                      opacity: doc.available ? 1 : 0.65,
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
                        className="mono"
                        style={{
                          fontSize: "12px",
                          fontWeight: 600,
                          color: selected ? "var(--color-primary)" : "var(--color-ink)",
                        }}
                      >
                        {doc.doc_name}
                      </span>
                      {!doc.available && (
                        <span
                          className="mono"
                          style={{
                            fontSize: "10px",
                            color: "var(--color-muted)",
                            border: "1px solid var(--color-hairline)",
                            borderRadius: "var(--rounded-pill)",
                            padding: "1px 6px",
                          }}
                        >
                          Pending
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: "12px", color: "var(--color-body)" }}>
                      {doc.title}
                    </div>
                    <div style={{ fontSize: "11px", color: "var(--color-muted)" }}>
                      {doc.description}
                    </div>
                  </button>
                );
              })
            )}
          </div>

          <div
            style={{
              flex: "999 1 520px",
              minWidth: 0,
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-lg)",
              padding: "20px",
              display: "grid",
              gap: "14px",
            }}
          >
            {loadingDocContent ? (
              <div style={{ fontSize: "13px", color: "var(--color-muted)" }}>
                Loading {selectedDocName}...
              </div>
            ) : activeDoc ? (
              <>
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    flexWrap: "wrap",
                    gap: "8px",
                    paddingBottom: "12px",
                    borderBottom: "1px solid var(--color-hairline-soft)",
                  }}
                >
                  <div>
                    <div
                      className="mono"
                      style={{ fontSize: "13px", fontWeight: 600, color: "var(--color-ink)" }}
                    >
                      docs/{activeDoc.doc_name}
                    </div>
                    <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                      {activeDoc.description}
                    </div>
                  </div>
                  <div className="mono" style={{ fontSize: "11px", color: "var(--color-muted)" }}>
                    {activeDoc.size_bytes} bytes · updated{" "}
                    {new Date(activeDoc.updated_at).toLocaleDateString()}
                  </div>
                </div>

                {showRawMarkdown ? (
                  <pre
                    className="mono"
                    style={{
                      backgroundColor: "var(--color-canvas-soft)",
                      border: "1px solid var(--color-hairline)",
                      borderRadius: "var(--rounded-md)",
                      padding: "16px",
                      fontSize: "12px",
                      lineHeight: 1.55,
                      color: "var(--color-ink)",
                      overflowX: "auto",
                      whiteSpace: "pre-wrap",
                    }}
                  >
                    {activeDoc.content}
                  </pre>
                ) : (
                  <MarkdownViewer content={activeDoc.content} />
                )}
              </>
            ) : (
              <div style={{ fontSize: "13px", color: "var(--color-muted)" }}>
                Select an available documentation file to inspect its contents.
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
