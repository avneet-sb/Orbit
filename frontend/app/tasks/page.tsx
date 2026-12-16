"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  createTask,
  fetchTaskAssignees,
  fetchTaskDetail,
  fetchTaskProjects,
  fetchTasks,
  ProjectSummary,
  TaskAssigneeOption,
  TaskPriority,
  TaskScope,
  TaskStatus,
  TaskSummary,
  updateTask,
  UserIdentity,
} from "@/lib/api";

const STATUS_OPTIONS: Array<{ value: TaskStatus; label: string }> = [
  { value: "TODO", label: "To Do" },
  { value: "IN_PROGRESS", label: "In Progress" },
  { value: "BLOCKED", label: "Blocked" },
  { value: "DONE", label: "Done" },
];

const PRIORITY_OPTIONS: Array<{ value: TaskPriority; label: string }> = [
  { value: "LOW", label: "Low" },
  { value: "MEDIUM", label: "Medium" },
  { value: "HIGH", label: "High" },
  { value: "URGENT", label: "Urgent" },
];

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

function buttonStyle(variant: "primary" | "secondary", disabled = false) {
  return {
    height: "40px",
    padding: "0 18px",
    borderRadius: "var(--rounded-md)",
    border: variant === "primary" ? "none" : "1px solid var(--color-hairline-strong)",
    backgroundColor:
      variant === "primary" ? "var(--color-primary)" : "var(--color-surface-card)",
    color: variant === "primary" ? "var(--color-on-primary)" : "var(--color-ink)",
    fontSize: "14px",
    fontWeight: 500,
    cursor: disabled ? "not-allowed" : "pointer",
    opacity: disabled ? 0.65 : 1,
  } as const;
}

function formatDate(isoDate: string | null): string {
  if (!isoDate) return "No due date";
  try {
    return new Date(`${isoDate}T00:00:00`).toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  } catch {
    return isoDate;
  }
}

function StatusPill({ status }: { status: TaskStatus }) {
  const isDone = status === "DONE";
  const isBlocked = status === "BLOCKED";
  const isProgress = status === "IN_PROGRESS";
  const bg = isDone
    ? "color-mix(in srgb, var(--color-semantic-success) 12%, transparent)"
    : isBlocked
      ? "color-mix(in srgb, var(--color-semantic-error) 12%, transparent)"
      : isProgress
        ? "var(--color-ink)"
        : "var(--color-surface-strong)";
  const color = isDone
    ? "var(--color-semantic-success)"
    : isBlocked
      ? "var(--color-semantic-error)"
      : isProgress
        ? "var(--color-canvas)"
        : "var(--color-ink)";

  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        padding: "3px 10px",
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

function PriorityBadge({ priority }: { priority: TaskPriority }) {
  const isUrgent = priority === "URGENT" || priority === "HIGH";
  return (
    <span
      className="mono"
      style={{
        display: "inline-flex",
        alignItems: "center",
        padding: "2px 8px",
        borderRadius: "var(--rounded-xs)",
        border: "1px solid var(--color-hairline-strong)",
        backgroundColor: "var(--color-canvas-soft)",
        color: isUrgent ? "var(--color-semantic-error)" : "var(--color-body)",
        fontSize: "11px",
        fontWeight: 500,
      }}
    >
      {priority}
    </span>
  );
}

function TasksWorkspace({ user }: { user: UserIdentity }) {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [assignees, setAssignees] = useState<TaskAssigneeOption[]>([]);
  const [tasks, setTasks] = useState<TaskSummary[]>([]);
  const [selectedTask, setSelectedTask] = useState<TaskSummary | null>(null);

  const [scope, setScope] = useState<TaskScope | undefined>(undefined);
  const [activeScope, setActiveScope] = useState<TaskScope>("own");
  const [canWriteOwn, setCanWriteOwn] = useState(false);
  const [canReadDept, setCanReadDept] = useState(false);
  const [canAssignDept, setCanAssignDept] = useState(false);

  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<TaskStatus | "">("");
  const [priorityFilter, setPriorityFilter] = useState<TaskPriority | "">("");
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create form state
  const [showCreate, setShowCreate] = useState(false);
  const [createProjectId, setCreateProjectId] = useState("");
  const [createTitle, setCreateTitle] = useState("");
  const [createDescription, setCreateDescription] = useState("");
  const [createPriority, setCreatePriority] = useState<TaskPriority>("MEDIUM");
  const [createDueDate, setCreateDueDate] = useState("");
  const [createAssigneeId, setCreateAssigneeId] = useState(user.id);
  const [creating, setCreating] = useState(false);

  // Edit form state
  const [editTitle, setEditTitle] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editStatus, setEditStatus] = useState<TaskStatus>("TODO");
  const [editPriority, setEditPriority] = useState<TaskPriority>("MEDIUM");
  const [editDueDate, setEditDueDate] = useState("");
  const [editAssigneeId, setEditAssigneeId] = useState("");
  const [saving, setSaving] = useState(false);

  const syncEditForm = useCallback((task: TaskSummary | null) => {
    if (!task) return;
    setEditTitle(task.title);
    setEditDescription(task.description);
    setEditStatus(task.status);
    setEditPriority(task.priority);
    setEditDueDate(task.due_date ?? "");
    setEditAssigneeId(task.assignee?.id ?? "");
  }, []);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [projectsRes, tasksRes, assigneesRes] = await Promise.all([
        fetchTaskProjects(),
        fetchTasks({
          q: searchQuery || undefined,
          status: statusFilter || undefined,
          priority: priorityFilter || undefined,
          project_id: selectedProjectId || undefined,
          scope,
        }),
        fetchTaskAssignees(),
      ]);

      setProjects(projectsRes.projects);
      setTasks(tasksRes.tasks);
      setActiveScope(tasksRes.scope);
      setCanWriteOwn(tasksRes.can_write_own);
      setCanReadDept(tasksRes.can_read_department);
      setCanAssignDept(tasksRes.can_assign_department);
      setAssignees(assigneesRes.assignees);

      if (!createProjectId && projectsRes.projects.length > 0) {
        setCreateProjectId(projectsRes.projects[0].id);
      }

      setSelectedTask((prev) => {
        const nextSelected =
          (prev && tasksRes.tasks.find((t) => t.id === prev.id)) ||
          tasksRes.tasks[0] ||
          null;
        syncEditForm(nextSelected);
        return nextSelected;
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load tasks.");
    } finally {
      setLoading(false);
    }
  }, [createProjectId, priorityFilter, scope, searchQuery, selectedProjectId, statusFilter, syncEditForm]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  function handleSearchSubmit(e: FormEvent) {
    e.preventDefault();
    setSearchQuery(searchInput.trim());
  }

  async function handleSelectTask(task: TaskSummary) {
    setSelectedTask(task);
    syncEditForm(task);
    setNotice(null);
    setError(null);
    try {
      const detail = await fetchTaskDetail(task.id);
      setSelectedTask(detail);
      syncEditForm(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load task details.");
    }
  }

  async function handleCreateSubmit(e: FormEvent) {
    e.preventDefault();
    if (!createProjectId) {
      setError("Please select a project.");
      return;
    }
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createTask({
        project_id: createProjectId,
        title: createTitle.trim(),
        description: createDescription.trim(),
        priority: createPriority,
        due_date: createDueDate || null,
        assignee_user_id: canAssignDept ? createAssigneeId || null : user.id,
      });
      setShowCreate(false);
      setCreateTitle("");
      setCreateDescription("");
      setCreateDueDate("");
      setCreatePriority("MEDIUM");
      setNotice(`Created task "${created.title}".`);
      setSelectedTask(created);
      syncEditForm(created);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create task.");
    } finally {
      setCreating(false);
    }
  }

  async function handleUpdateSubmit(e: FormEvent) {
    e.preventDefault();
    if (!selectedTask) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const payload: Parameters<typeof updateTask>[1] = canWriteOwn
        ? {
            title: editTitle.trim(),
            description: editDescription.trim(),
            status: editStatus,
            priority: editPriority,
            due_date: editDueDate || null,
          }
        : {};
      if (canAssignDept) {
        payload.assignee_user_id = editAssigneeId || null;
      }
      const updated = await updateTask(selectedTask.id, payload);
      setSelectedTask(updated);
      syncEditForm(updated);
      setNotice(`Saved changes to "${updated.title}".`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update task.");
    } finally {
      setSaving(false);
    }
  }

  async function handleQuickStatus(task: TaskSummary, nextStatus: TaskStatus) {
    setError(null);
    setNotice(null);
    try {
      const updated = await updateTask(task.id, { status: nextStatus });
      setNotice(`Updated "${updated.title}" to ${updated.status.replace("_", " ")}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update task status.");
    }
  }

  return (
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
          <p style={SECTION_LABEL_STYLE}>Acme Technologies · Workstreams</p>
          <h1
            style={{
              fontSize: "36px",
              fontWeight: 400,
              letterSpacing: "-0.72px",
              lineHeight: 1.2,
              marginTop: "6px",
            }}
          >
            Task Management
          </h1>
          <p style={{ fontSize: "14px", color: "var(--color-body)", marginTop: "6px" }}>
            {activeScope === "department"
              ? `Department scope (${user.department?.name ?? "Department"}) — view and assign team tasks.`
              : "Own scope — view and manage tasks assigned to or created by you."}
          </p>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
          {canReadDept && (
            <div
              style={{
                display: "inline-flex",
                borderRadius: "var(--rounded-md)",
                border: "1px solid var(--color-hairline-strong)",
                overflow: "hidden",
                backgroundColor: "var(--color-surface-card)",
              }}
            >
              {(["department", "own"] as const).map((mode) => {
                const active = activeScope === mode;
                return (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => setScope(mode)}
                    style={{
                      padding: "8px 14px",
                      fontSize: "13px",
                      fontWeight: 500,
                      border: "none",
                      cursor: "pointer",
                      backgroundColor: active ? "var(--color-ink)" : "transparent",
                      color: active ? "var(--color-canvas)" : "var(--color-body)",
                    }}
                  >
                    {mode === "department" ? "Department" : "My Tasks"}
                  </button>
                );
              })}
            </div>
          )}

          {canWriteOwn && (
            <button
              type="button"
              onClick={() => setShowCreate((prev) => !prev)}
              style={buttonStyle("primary")}
            >
              {showCreate ? "Close" : "+ New Task"}
            </button>
          )}
        </div>
      </div>

      {/* Feedback banners */}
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

      {/* Create Task Card */}
      {showCreate && canWriteOwn && (
        <form
          onSubmit={handleCreateSubmit}
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "20px",
            display: "flex",
            flexDirection: "column",
            gap: "14px",
          }}
        >
          <p style={SECTION_LABEL_STYLE}>Create Task</p>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
              gap: "12px",
            }}
          >
            <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
              Project
              <select
                value={createProjectId}
                onChange={(e) => setCreateProjectId(e.target.value)}
                required
                style={CONTROL_STYLE}
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.code} — {p.name}
                  </option>
                ))}
              </select>
            </label>

            <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
              Title
              <input
                type="text"
                value={createTitle}
                onChange={(e) => setCreateTitle(e.target.value)}
                placeholder="Deliverable title"
                required
                style={CONTROL_STYLE}
              />
            </label>

            <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
              Priority
              <select
                value={createPriority}
                onChange={(e) => setCreatePriority(e.target.value as TaskPriority)}
                style={CONTROL_STYLE}
              >
                {PRIORITY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
              Due Date
              <input
                type="date"
                value={createDueDate}
                onChange={(e) => setCreateDueDate(e.target.value)}
                style={CONTROL_STYLE}
              />
            </label>

            <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
              Assignee
              {canAssignDept ? (
                <select
                  value={createAssigneeId}
                  onChange={(e) => setCreateAssigneeId(e.target.value)}
                  style={CONTROL_STYLE}
                >
                  <option value="">Unassigned</option>
                  {assignees.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.full_name} ({a.email})
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  value={`${user.full_name} (Own scope)`}
                  disabled
                  style={{ ...CONTROL_STYLE, color: "var(--color-muted)" }}
                />
              )}
            </label>
          </div>

          <label style={FIELD_LABEL_STYLE}>
            Description
            <textarea
              value={createDescription}
              onChange={(e) => setCreateDescription(e.target.value)}
              rows={3}
              required
              placeholder="Describe the task scope and acceptance criteria..."
              style={TEXTAREA_STYLE}
            />
          </label>

          <div style={{ display: "flex", gap: "10px", justifyContent: "flex-end" }}>
            <button type="button" onClick={() => setShowCreate(false)} style={buttonStyle("secondary")}>
              Cancel
            </button>
            <button type="submit" disabled={creating} style={buttonStyle("primary", creating)}>
              {creating ? "Creating..." : "Create Task"}
            </button>
          </div>
        </form>
      )}

      {/* Projects Strip */}
      <div>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            marginBottom: "10px",
          }}
        >
          <p style={SECTION_LABEL_STYLE}>Projects ({projects.length})</p>
          {selectedProjectId && (
            <button
              type="button"
              onClick={() => setSelectedProjectId("")}
              style={{
                border: "none",
                background: "transparent",
                color: "var(--color-ink)",
                fontSize: "13px",
                fontWeight: 500,
                cursor: "pointer",
                textDecoration: "underline",
              }}
            >
              Show all projects
            </button>
          )}
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
            gap: "14px",
          }}
        >
          {projects.map((prj) => {
            const isSelected = selectedProjectId === prj.id;
            return (
              <button
                key={prj.id}
                type="button"
                onClick={() => setSelectedProjectId(isSelected ? "" : prj.id)}
                style={{
                  textAlign: "left",
                  backgroundColor: "var(--color-surface-card)",
                  border: isSelected
                    ? "1px solid var(--color-ink)"
                    : "1px solid var(--color-hairline)",
                  borderRadius: "var(--rounded-lg)",
                  padding: "16px",
                  cursor: "pointer",
                  display: "flex",
                  flexDirection: "column",
                  gap: "8px",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                    {prj.code}
                  </span>
                  <span
                    className="mono"
                    style={{
                      fontSize: "11px",
                      padding: "2px 8px",
                      borderRadius: "var(--rounded-pill)",
                      backgroundColor: "var(--color-surface-strong)",
                      color: "var(--color-ink)",
                    }}
                  >
                    {prj.status}
                  </span>
                </div>
                <div style={{ fontSize: "16px", fontWeight: 600, color: "var(--color-ink)" }}>
                  {prj.name}
                </div>
                <div style={{ fontSize: "13px", color: "var(--color-body)" }}>
                  {prj.department.name} · Lead: {prj.owner.full_name}
                </div>
                <div
                  className="mono"
                  style={{
                    display: "flex",
                    gap: "12px",
                    fontSize: "12px",
                    color: "var(--color-muted)",
                    marginTop: "4px",
                  }}
                >
                  <span>{prj.task_counts.total} tasks</span>
                  <span>{prj.task_counts.in_progress} active</span>
                  <span>{prj.task_counts.done} done</span>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Filters */}
      <form
        onSubmit={handleSearchSubmit}
        style={{
          display: "flex",
          flexWrap: "wrap",
          gap: "10px",
          alignItems: "center",
          backgroundColor: "var(--color-surface-card)",
          border: "1px solid var(--color-hairline)",
          borderRadius: "var(--rounded-lg)",
          padding: "14px",
        }}
      >
        <input
          type="search"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="Search tasks by title or description..."
          style={{ ...CONTROL_STYLE, flex: "1 1 240px" }}
        />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as TaskStatus | "")}
          aria-label="Filter by status"
          style={CONTROL_STYLE}
        >
          <option value="">All statuses</option>
          {STATUS_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <select
          value={priorityFilter}
          onChange={(e) => setPriorityFilter(e.target.value as TaskPriority | "")}
          aria-label="Filter by priority"
          style={CONTROL_STYLE}
        >
          <option value="">All priorities</option>
          {PRIORITY_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <button type="submit" style={buttonStyle("secondary")}>
          Search
        </button>
      </form>

      {/* Split Task List + Detail Panel */}
      <style jsx>{`
        .tasks-split-grid {
          display: grid;
          grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
          gap: 20px;
          align-items: start;
        }
        @media (max-width: 900px) {
          .tasks-split-grid {
            grid-template-columns: 1fr;
          }
        }
      `}</style>
      <div className="tasks-split-grid">
        {/* Task List */}
        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              padding: "14px 18px",
              borderBottom: "1px solid var(--color-hairline)",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <p style={SECTION_LABEL_STYLE}>Tasks ({tasks.length})</p>
          </div>

          {loading ? (
            <div style={{ padding: "24px", fontSize: "14px", color: "var(--color-muted)" }}>
              Loading tasks...
            </div>
          ) : tasks.length === 0 ? (
            <div style={{ padding: "24px", fontSize: "14px", color: "var(--color-muted)" }}>
              No tasks match the current filters.
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column" }}>
              {tasks.map((task, idx) => {
                const isSelected = selectedTask?.id === task.id;
                return (
                  <div
                    key={task.id}
                    onClick={() => handleSelectTask(task)}
                    style={{
                      padding: "14px 18px",
                      borderTop: idx === 0 ? "none" : "1px solid var(--color-hairline-soft)",
                      backgroundColor: isSelected
                        ? "var(--color-canvas-soft)"
                        : "var(--color-surface-card)",
                      borderLeft: isSelected
                        ? "3px solid var(--color-ink)"
                        : "3px solid transparent",
                      cursor: "pointer",
                      display: "flex",
                      flexDirection: "column",
                      gap: "8px",
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "flex-start",
                        gap: "12px",
                      }}
                    >
                      <div>
                        <div style={{ fontSize: "15px", fontWeight: 600, color: "var(--color-ink)" }}>
                          {task.title}
                        </div>
                        <div style={{ fontSize: "12px", color: "var(--color-muted)", marginTop: "2px" }}>
                          <span className="mono">{task.project.code}</span> · {task.project.name}
                        </div>
                      </div>
                      <StatusPill status={task.status} />
                    </div>

                    <div
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: "8px",
                        fontSize: "12px",
                        color: "var(--color-body)",
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                        <PriorityBadge priority={task.priority} />
                        <span>
                          Assignee: <strong>{task.assignee?.full_name ?? "Unassigned"}</strong>
                        </span>
                      </div>
                      <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                        <span className="mono" style={{ color: "var(--color-muted)" }}>
                          {formatDate(task.due_date)}
                        </span>
                        {canWriteOwn && (
                          <select
                            aria-label={`Quick status for ${task.title}`}
                            value={task.status}
                            onClick={(e) => e.stopPropagation()}
                            onChange={(e) =>
                              void handleQuickStatus(task, e.target.value as TaskStatus)
                            }
                            style={{
                              height: "28px",
                              padding: "0 8px",
                              fontSize: "12px",
                              borderRadius: "var(--rounded-xs)",
                              border: "1px solid var(--color-hairline-strong)",
                              backgroundColor: "var(--color-surface-card)",
                              color: "var(--color-ink)",
                            }}
                          >
                            {STATUS_OPTIONS.map((opt) => (
                              <option key={opt.value} value={opt.value}>
                                {opt.label}
                              </option>
                            ))}
                          </select>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Task Detail / Edit Panel */}
        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "20px",
          }}
        >
          {!selectedTask ? (
            <p style={{ fontSize: "14px", color: "var(--color-muted)" }}>
              Select a task to inspect details, update status, or manage assignment.
            </p>
          ) : (
            <form
              onSubmit={handleUpdateSubmit}
              style={{ display: "flex", flexDirection: "column", gap: "14px" }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                  {selectedTask.project.code} · {selectedTask.department.code}
                </span>
                <StatusPill status={selectedTask.status} />
              </div>

              <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                Title
                <input
                  type="text"
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  disabled={!canWriteOwn}
                  required
                  style={CONTROL_STYLE}
                />
              </label>

              <label style={FIELD_LABEL_STYLE}>
                Description
                <textarea
                  value={editDescription}
                  onChange={(e) => setEditDescription(e.target.value)}
                  disabled={!canWriteOwn}
                  rows={4}
                  required
                  style={TEXTAREA_STYLE}
                />
              </label>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
                <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                  Status
                  <select
                    value={editStatus}
                    onChange={(e) => setEditStatus(e.target.value as TaskStatus)}
                    disabled={!canWriteOwn}
                    style={CONTROL_STYLE}
                  >
                    {STATUS_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>

                <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                  Priority
                  <select
                    value={editPriority}
                    onChange={(e) => setEditPriority(e.target.value as TaskPriority)}
                    disabled={!canWriteOwn}
                    style={CONTROL_STYLE}
                  >
                    {PRIORITY_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
                <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                  Due Date
                  <input
                    type="date"
                    value={editDueDate}
                    onChange={(e) => setEditDueDate(e.target.value)}
                    disabled={!canWriteOwn}
                    style={CONTROL_STYLE}
                  />
                </label>

                <label style={{ display: "flex", flexDirection: "column", gap: "6px", fontSize: "13px" }}>
                  Assignee
                  {canAssignDept ? (
                    <select
                      value={editAssigneeId}
                      onChange={(e) => setEditAssigneeId(e.target.value)}
                      style={CONTROL_STYLE}
                    >
                      <option value="">Unassigned</option>
                      {assignees.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.full_name}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="text"
                      value={selectedTask.assignee?.full_name ?? "Unassigned"}
                      disabled
                      style={{ ...CONTROL_STYLE, color: "var(--color-muted)" }}
                    />
                  )}
                </label>
              </div>

              <div
                style={{
                  fontSize: "12px",
                  color: "var(--color-muted)",
                  borderTop: "1px solid var(--color-hairline-soft)",
                  paddingTop: "10px",
                }}
              >
                Created by {selectedTask.creator.full_name} ({selectedTask.creator.email})
              </div>

              {(canWriteOwn || canAssignDept) && (
                <div style={{ display: "flex", justifyContent: "flex-end" }}>
                  <button type="submit" disabled={saving} style={buttonStyle("primary", saving)}>
                    {saving ? "Saving..." : "Save Changes"}
                  </button>
                </div>
              )}
            </form>
          )}
        </div>
      </div>
    </div>
  );
}

export default function TasksPage() {
  return <AppShell>{(user) => <TasksWorkspace user={user} />}</AppShell>;
}
