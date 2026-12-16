"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  createKnowledgeDocument,
  DirectoryDepartmentSummary,
  fetchDirectoryDepartments,
  fetchKnowledgeDocumentDetail,
  fetchKnowledgeDocuments,
  KnowledgeDocumentDetail,
  KnowledgeDocumentSummary,
  uploadKnowledgeDocument,
  UserIdentity,
} from "@/lib/api";

const VISIBILITY_LABELS: Record<string, string> = {
  COMPANY: "Company",
  DEPARTMENT: "Department",
  HR_RESTRICTED: "HR Restricted",
  IT_RESTRICTED: "IT Restricted",
  ROLE_RESTRICTED: "Role Restricted",
};

function formatDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString("en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return iso;
  }
}

function VisibilityBadge({ visibility }: { visibility: string }) {
  const isRestricted = visibility === "HR_RESTRICTED" || visibility === "IT_RESTRICTED";
  return (
    <span
      className="mono"
      style={{
        fontSize: "11px",
        padding: "2px 8px",
        borderRadius: "var(--rounded-pill)",
        border: `1px solid ${
          isRestricted ? "var(--color-primary)" : "var(--color-hairline-strong)"
        }`,
        backgroundColor: isRestricted ? "rgba(245, 78, 0, 0.08)" : "var(--color-canvas-soft)",
        color: isRestricted ? "var(--color-primary)" : "var(--color-body)",
        whiteSpace: "nowrap",
      }}
    >
      {VISIBILITY_LABELS[visibility] ?? visibility}
    </span>
  );
}

function MetadataCell({
  label,
  value,
  mono = false,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "2px" }}>
      <span
        style={{
          fontSize: "11px",
          fontWeight: 600,
          letterSpacing: "0.88px",
          textTransform: "uppercase",
          color: "var(--color-muted)",
        }}
      >
        {label}
      </span>
      <span
        className={mono ? "mono" : undefined}
        style={{ fontSize: "13px", color: "var(--color-ink)" }}
      >
        {value}
      </span>
    </div>
  );
}

function KnowledgeWorkspace({ user }: { user: UserIdentity }) {
  const [departments, setDepartments] = useState<DirectoryDepartmentSummary[]>([]);
  const [documents, setDocuments] = useState<KnowledgeDocumentSummary[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [canWrite, setCanWrite] = useState(false);
  const [writableVisibilities, setWritableVisibilities] = useState<string[]>([]);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedDoc, setSelectedDoc] = useState<KnowledgeDocumentDetail | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [visibilityFilter, setVisibilityFilter] = useState("");
  const [departmentFilter, setDepartmentFilter] = useState("");

  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Authoring / Upload panel state
  const [showAuthorPanel, setShowAuthorPanel] = useState(false);
  const [authorMode, setAuthorMode] = useState<"write" | "upload">("write");
  const [formTitle, setFormTitle] = useState("");
  const [formCategory, setFormCategory] = useState("general");
  const [formVisibility, setFormVisibility] = useState("DEPARTMENT");
  const [formDeptCode, setFormDeptCode] = useState(user.department?.code ?? "");
  const [formContent, setFormContent] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [authorError, setAuthorError] = useState<string | null>(null);

  const isSuperAdmin = user.roles.includes("Super Admin");

  const loadDepartments = useCallback(async () => {
    try {
      const res = await fetchDirectoryDepartments();
      setDepartments(res.departments);
    } catch {
      // Non-fatal; department filter will remain empty if unavailable
    }
  }, []);

  const loadDocuments = useCallback(
    async (q: string, cat: string, vis: string, dept: string) => {
      setLoadingList(true);
      setError(null);
      try {
        const res = await fetchKnowledgeDocuments({
          q: q.trim() || undefined,
          category: cat || undefined,
          visibility: vis || undefined,
          department_code: dept || undefined,
        });
        setDocuments(res.documents);
        setCategories(res.categories);
        setCanWrite(res.can_write);
        setWritableVisibilities(res.writable_visibilities);
        setSelectedId((prev) => {
          if (prev && res.documents.some((d) => d.id === prev)) {
            return prev;
          }
          return res.documents[0]?.id ?? null;
        });
      } catch (err: unknown) {
        setError(err instanceof ApiError ? err.message : "Failed to load Knowledge Base.");
        setDocuments([]);
      } finally {
        setLoadingList(false);
      }
    },
    [],
  );

  useEffect(() => {
    loadDepartments();
  }, [loadDepartments]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadDocuments(searchQuery, categoryFilter, visibilityFilter, departmentFilter);
    }, 150);
    return () => clearTimeout(timer);
  }, [searchQuery, categoryFilter, visibilityFilter, departmentFilter, loadDocuments]);

  useEffect(() => {
    if (!selectedId) {
      setSelectedDoc(null);
      return;
    }
    let cancelled = false;
    setLoadingDetail(true);
    fetchKnowledgeDocumentDetail(selectedId)
      .then((doc) => {
        if (!cancelled) {
          setSelectedDoc(doc);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : "Failed to load document.");
          setSelectedDoc(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingDetail(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  async function handleAuthorSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setAuthorError(null);
    try {
      let created: KnowledgeDocumentDetail;
      if (authorMode === "write") {
        created = await createKnowledgeDocument({
          title: formTitle.trim(),
          category: formCategory.trim() || "general",
          visibility: formVisibility,
          department_code: formDeptCode || undefined,
          content: formContent,
        });
      } else {
        if (!uploadFile) {
          setAuthorError("Please select a .md or .txt file to upload.");
          setSubmitting(false);
          return;
        }
        const fd = new FormData();
        fd.append("file", uploadFile);
        if (formTitle.trim()) fd.append("title", formTitle.trim());
        fd.append("category", formCategory.trim() || "general");
        fd.append("visibility", formVisibility);
        if (formDeptCode) fd.append("department_code", formDeptCode);
        created = await uploadKnowledgeDocument(fd);
      }

      setShowAuthorPanel(false);
      setFormTitle("");
      setFormContent("");
      setUploadFile(null);
      await loadDocuments(searchQuery, categoryFilter, visibilityFilter, departmentFilter);
      setSelectedId(created.id);
    } catch (err: unknown) {
      setAuthorError(err instanceof ApiError ? err.message : "Failed to save document.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "var(--spacing-lg)" }}>
      {/* Page Header */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "flex-end",
          gap: "var(--spacing-base)",
        }}
      >
        <div>
          <p
            style={{
              fontSize: "11px",
              fontWeight: 600,
              letterSpacing: "0.88px",
              textTransform: "uppercase",
              color: "var(--color-muted)",
              marginBottom: "6px",
            }}
          >
            Acme Technologies · Internal Knowledge
          </p>
          <h1
            style={{
              fontSize: "36px",
              fontWeight: 400,
              lineHeight: 1.2,
              letterSpacing: "-0.72px",
              color: "var(--color-ink)",
            }}
          >
            Knowledge Base
          </h1>
          <p style={{ fontSize: "14px", color: "var(--color-body)", marginTop: "6px" }}>
            Search company policies, engineering guides, and department documentation within your
            authorized scope.
          </p>
        </div>

        {canWrite && (
          <button
            type="button"
            onClick={() => {
              setAuthorError(null);
              setShowAuthorPanel((prev) => !prev);
            }}
            style={{
              height: "40px",
              padding: "0 18px",
              borderRadius: "var(--rounded-md)",
              border: showAuthorPanel ? "1px solid var(--color-hairline-strong)" : "none",
              backgroundColor: showAuthorPanel
                ? "var(--color-surface-card)"
                : "var(--color-primary)",
              color: showAuthorPanel ? "var(--color-ink)" : "var(--color-on-primary)",
              fontSize: "14px",
              fontWeight: 500,
              cursor: "pointer",
            }}
          >
            {showAuthorPanel ? "Close Editor" : "+ New Document"}
          </button>
        )}
      </div>

      {/* Author / Upload Panel */}
      {canWrite && showAuthorPanel && (
        <section
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "var(--spacing-lg)",
          }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: "12px",
              marginBottom: "16px",
              paddingBottom: "12px",
              borderBottom: "1px solid var(--color-hairline-soft)",
            }}
          >
            <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
              Publish Knowledge Document
            </h2>
            <div style={{ display: "flex", gap: "8px" }}>
              {(["write", "upload"] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => {
                    setAuthorMode(mode);
                    setAuthorError(null);
                  }}
                  style={{
                    padding: "6px 14px",
                    borderRadius: "var(--rounded-md)",
                    border: "1px solid var(--color-hairline)",
                    backgroundColor:
                      authorMode === mode ? "var(--color-ink)" : "var(--color-canvas-soft)",
                    color: authorMode === mode ? "var(--color-on-primary)" : "var(--color-body)",
                    fontSize: "13px",
                    fontWeight: 500,
                    cursor: "pointer",
                  }}
                >
                  {mode === "write" ? "Write Content" : "Upload .md / .txt"}
                </button>
              ))}
            </div>
          </div>

          <form
            onSubmit={handleAuthorSubmit}
            style={{ display: "flex", flexDirection: "column", gap: "14px" }}
          >
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
                gap: "12px",
              }}
            >
              <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                <span style={{ color: "var(--color-body)", fontWeight: 500 }}>
                  Title {authorMode === "upload" ? "(optional)" : "*"}
                </span>
                <input
                  type="text"
                  value={formTitle}
                  onChange={(e) => setFormTitle(e.target.value)}
                  required={authorMode === "write"}
                  placeholder={
                    authorMode === "upload"
                      ? "Defaults to filename"
                      : "e.g. ENG Release Checklist"
                  }
                  style={{
                    height: "38px",
                    padding: "0 12px",
                    borderRadius: "var(--rounded-md)",
                    border: "1px solid var(--color-hairline-strong)",
                    backgroundColor: "var(--color-canvas-soft)",
                    color: "var(--color-ink)",
                    fontSize: "14px",
                  }}
                />
              </label>

              <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                <span style={{ color: "var(--color-body)", fontWeight: 500 }}>Category *</span>
                <input
                  type="text"
                  value={formCategory}
                  onChange={(e) => setFormCategory(e.target.value)}
                  required
                  placeholder="engineering, policy, hr..."
                  style={{
                    height: "38px",
                    padding: "0 12px",
                    borderRadius: "var(--rounded-md)",
                    border: "1px solid var(--color-hairline-strong)",
                    backgroundColor: "var(--color-canvas-soft)",
                    color: "var(--color-ink)",
                    fontSize: "14px",
                  }}
                />
              </label>

              <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                <span style={{ color: "var(--color-body)", fontWeight: 500 }}>Visibility *</span>
                <select
                  value={formVisibility}
                  onChange={(e) => setFormVisibility(e.target.value)}
                  style={{
                    height: "38px",
                    padding: "0 10px",
                    borderRadius: "var(--rounded-md)",
                    border: "1px solid var(--color-hairline-strong)",
                    backgroundColor: "var(--color-canvas-soft)",
                    color: "var(--color-ink)",
                    fontSize: "14px",
                  }}
                >
                  {writableVisibilities.map((v) => (
                    <option key={v} value={v}>
                      {VISIBILITY_LABELS[v] ?? v}
                    </option>
                  ))}
                </select>
              </label>

              <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                <span style={{ color: "var(--color-body)", fontWeight: 500 }}>Department</span>
                {isSuperAdmin ? (
                  <select
                    value={formDeptCode}
                    onChange={(e) => setFormDeptCode(e.target.value)}
                    style={{
                      height: "38px",
                      padding: "0 10px",
                      borderRadius: "var(--rounded-md)",
                      border: "1px solid var(--color-hairline-strong)",
                      backgroundColor: "var(--color-canvas-soft)",
                      color: "var(--color-ink)",
                      fontSize: "14px",
                    }}
                  >
                    <option value="">Company-wide (No Dept)</option>
                    {departments.map((d) => (
                      <option key={d.id} value={d.code}>
                        {d.name} ({d.code})
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    type="text"
                    value={user.department ? `${user.department.name} (${user.department.code})` : "None"}
                    disabled
                    style={{
                      height: "38px",
                      padding: "0 12px",
                      borderRadius: "var(--rounded-md)",
                      border: "1px solid var(--color-hairline)",
                      backgroundColor: "var(--color-canvas)",
                      color: "var(--color-muted)",
                      fontSize: "14px",
                    }}
                  />
                )}
              </label>
            </div>

            {authorMode === "write" ? (
              <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                <span style={{ color: "var(--color-body)", fontWeight: 500 }}>
                  Document Content (Markdown / Plain Text) *
                </span>
                <textarea
                  value={formContent}
                  onChange={(e) => setFormContent(e.target.value)}
                  required
                  rows={7}
                  placeholder="# Overview&#10;&#10;Write your internal documentation here..."
                  className="mono"
                  style={{
                    padding: "12px",
                    borderRadius: "var(--rounded-md)",
                    border: "1px solid var(--color-hairline-strong)",
                    backgroundColor: "var(--color-canvas-soft)",
                    color: "var(--color-ink)",
                    fontSize: "13px",
                    lineHeight: 1.5,
                    resize: "vertical",
                  }}
                />
              </label>
            ) : (
              <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                <span style={{ color: "var(--color-body)", fontWeight: 500 }}>
                  Select File (.md or .txt, max 512 KB) *
                </span>
                <input
                  type="file"
                  accept=".md,.txt,text/markdown,text/plain"
                  onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                  style={{
                    padding: "10px",
                    borderRadius: "var(--rounded-md)",
                    border: "1px dashed var(--color-hairline-strong)",
                    backgroundColor: "var(--color-canvas-soft)",
                    fontSize: "13px",
                  }}
                />
              </label>
            )}

            {authorError && (
              <div
                style={{
                  padding: "10px 12px",
                  borderRadius: "var(--rounded-md)",
                  border: "1px solid var(--color-semantic-error)",
                  color: "var(--color-semantic-error)",
                  fontSize: "13px",
                }}
              >
                {authorError}
              </div>
            )}

            <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
              <button
                type="button"
                onClick={() => setShowAuthorPanel(false)}
                style={{
                  height: "38px",
                  padding: "0 16px",
                  borderRadius: "var(--rounded-md)",
                  border: "1px solid var(--color-hairline-strong)",
                  backgroundColor: "var(--color-surface-card)",
                  color: "var(--color-ink)",
                  fontSize: "14px",
                  cursor: "pointer",
                }}
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                style={{
                  height: "38px",
                  padding: "0 18px",
                  borderRadius: "var(--rounded-md)",
                  border: "none",
                  backgroundColor: "var(--color-primary)",
                  color: "var(--color-on-primary)",
                  fontSize: "14px",
                  fontWeight: 500,
                  cursor: submitting ? "wait" : "pointer",
                  opacity: submitting ? 0.7 : 1,
                }}
              >
                {submitting ? "Saving..." : authorMode === "write" ? "Publish Document" : "Upload Document"}
              </button>
            </div>
          </form>
        </section>
      )}

      {/* Search & Filters */}
      <section
        style={{
          backgroundColor: "var(--color-surface-card)",
          border: "1px solid var(--color-hairline)",
          borderRadius: "var(--rounded-lg)",
          padding: "var(--spacing-base)",
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
          gap: "12px",
          alignItems: "center",
        }}
      >
        <input
          type="search"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search policies, runbooks, keywords..."
          aria-label="Search Knowledge Base"
          style={{
            height: "38px",
            padding: "0 12px",
            borderRadius: "var(--rounded-md)",
            border: "1px solid var(--color-hairline-strong)",
            backgroundColor: "var(--color-canvas-soft)",
            color: "var(--color-ink)",
            fontSize: "14px",
          }}
        />

        <select
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          aria-label="Filter by category"
          style={{
            height: "38px",
            padding: "0 10px",
            borderRadius: "var(--rounded-md)",
            border: "1px solid var(--color-hairline-strong)",
            backgroundColor: "var(--color-canvas-soft)",
            color: "var(--color-ink)",
            fontSize: "14px",
          }}
        >
          <option value="">All categories</option>
          {categories.map((cat) => (
            <option key={cat} value={cat}>
              {cat}
            </option>
          ))}
        </select>

        <select
          value={visibilityFilter}
          onChange={(e) => setVisibilityFilter(e.target.value)}
          aria-label="Filter by visibility"
          style={{
            height: "38px",
            padding: "0 10px",
            borderRadius: "var(--rounded-md)",
            border: "1px solid var(--color-hairline-strong)",
            backgroundColor: "var(--color-canvas-soft)",
            color: "var(--color-ink)",
            fontSize: "14px",
          }}
        >
          <option value="">All permitted scopes</option>
          {Object.entries(VISIBILITY_LABELS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>

        <select
          value={departmentFilter}
          onChange={(e) => setDepartmentFilter(e.target.value)}
          aria-label="Filter by department"
          style={{
            height: "38px",
            padding: "0 10px",
            borderRadius: "var(--rounded-md)",
            border: "1px solid var(--color-hairline-strong)",
            backgroundColor: "var(--color-canvas-soft)",
            color: "var(--color-ink)",
            fontSize: "14px",
          }}
        >
          <option value="">All departments</option>
          {departments.map((dept) => (
            <option key={dept.id} value={dept.code}>
              {dept.name} ({dept.code})
            </option>
          ))}
        </select>
      </section>

      {error && (
        <div
          style={{
            padding: "12px 16px",
            borderRadius: "var(--rounded-md)",
            border: "1px solid var(--color-semantic-error)",
            backgroundColor: "var(--color-surface-card)",
            color: "var(--color-semantic-error)",
            fontSize: "14px",
          }}
        >
          {error}
        </div>
      )}

      {/* Two-Column Document Browser & Reader */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))",
          gap: "var(--spacing-lg)",
          alignItems: "start",
        }}
      >
        {/* Left: Document List */}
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
              backgroundColor: "var(--color-canvas-soft)",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <span
              style={{
                fontSize: "11px",
                fontWeight: 600,
                letterSpacing: "0.88px",
                textTransform: "uppercase",
                color: "var(--color-muted)",
              }}
            >
              Documents
            </span>
            <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
              {loadingList ? "..." : `${documents.length} results`}
            </span>
          </div>

          {loadingList ? (
            <div style={{ padding: "24px", fontSize: "14px", color: "var(--color-muted)" }}>
              Searching Knowledge Base...
            </div>
          ) : documents.length === 0 ? (
            <div style={{ padding: "24px", fontSize: "14px", color: "var(--color-muted)" }}>
              No authorized documents match your current search or filters.
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column" }}>
              {documents.map((doc) => {
                const isSelected = doc.id === selectedId;
                return (
                  <button
                    key={doc.id}
                    type="button"
                    onClick={() => setSelectedId(doc.id)}
                    style={{
                      textAlign: "left",
                      padding: "14px 16px",
                      border: "none",
                      borderBottom: "1px solid var(--color-hairline-soft)",
                      borderLeft: isSelected
                        ? "3px solid var(--color-primary)"
                        : "3px solid transparent",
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
                        alignItems: "flex-start",
                        gap: "8px",
                      }}
                    >
                      <span
                        style={{
                          fontSize: "15px",
                          fontWeight: 600,
                          color: "var(--color-ink)",
                          lineHeight: 1.35,
                        }}
                      >
                        {doc.title}
                      </span>
                      <VisibilityBadge visibility={doc.visibility} />
                    </div>

                    <p
                      style={{
                        fontSize: "13px",
                        color: "var(--color-body)",
                        lineHeight: 1.45,
                      }}
                    >
                      {doc.excerpt}
                    </p>

                    <div
                      className="mono"
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        gap: "10px",
                        fontSize: "11px",
                        color: "var(--color-muted)",
                      }}
                    >
                      <span>{doc.department ? doc.department.code : "COMPANY"}</span>
                      <span>·</span>
                      <span>{doc.category}</span>
                      <span>·</span>
                      <span>{doc.owner.full_name}</span>
                      <span>·</span>
                      <span>{formatDate(doc.updated_at)}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </section>

        {/* Right: Document Reader */}
        <section
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "var(--spacing-lg)",
            minHeight: "360px",
          }}
        >
          {loadingDetail ? (
            <div style={{ fontSize: "14px", color: "var(--color-muted)" }}>
              Loading document...
            </div>
          ) : !selectedDoc ? (
            <div style={{ fontSize: "14px", color: "var(--color-muted)" }}>
              Select a document from the list to read its contents and metadata.
            </div>
          ) : (
            <article style={{ display: "flex", flexDirection: "column", gap: "var(--spacing-base)" }}>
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
                  <span
                    className="mono"
                    style={{ fontSize: "12px", color: "var(--color-muted)" }}
                  >
                    /{selectedDoc.slug}
                  </span>
                  <h2
                    style={{
                      fontSize: "24px",
                      fontWeight: 400,
                      letterSpacing: "-0.3px",
                      color: "var(--color-ink)",
                      marginTop: "4px",
                    }}
                  >
                    {selectedDoc.title}
                  </h2>
                </div>
                <VisibilityBadge visibility={selectedDoc.visibility} />
              </div>

              {/* Metadata Grid */}
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))",
                  gap: "12px",
                  padding: "14px",
                  backgroundColor: "var(--color-canvas-soft)",
                  border: "1px solid var(--color-hairline-soft)",
                  borderRadius: "var(--rounded-md)",
                }}
              >
                <MetadataCell
                  label="Department"
                  value={
                    selectedDoc.department
                      ? `${selectedDoc.department.name} (${selectedDoc.department.code})`
                      : "Company-wide"
                  }
                />
                <MetadataCell label="Owner" value={selectedDoc.owner.full_name} />
                <MetadataCell label="Category" value={selectedDoc.category} mono />
                <MetadataCell
                  label="Updated"
                  value={`${formatDate(selectedDoc.updated_at)} (v${selectedDoc.version})`}
                  mono
                />
              </div>

              {/* Document Body */}
              <div
                style={{
                  paddingTop: "8px",
                  fontSize: "15px",
                  lineHeight: 1.65,
                  color: "var(--color-ink)",
                  whiteSpace: "pre-wrap",
                  wordBreak: "break-word",
                }}
              >
                {selectedDoc.content}
              </div>
            </article>
          )}
        </section>
      </div>
    </div>
  );
}

export default function KnowledgePage() {
  return (
    <AppShell>
      {(user) => <KnowledgeWorkspace user={user} />}
    </AppShell>
  );
}
