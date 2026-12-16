"use client";

import { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  DirectoryDepartmentSummary,
  DirectoryEmployeeDetail,
  DirectoryEmployeeSummary,
  fetchDirectoryDepartments,
  fetchDirectoryEmployeeDetail,
  fetchDirectoryEmployees,
  UserIdentity,
} from "@/lib/api";

function DirectoryWorkspace({ user }: { user: UserIdentity }) {
  const [departments, setDepartments] = useState<DirectoryDepartmentSummary[]>([]);
  const [employees, setEmployees] = useState<DirectoryEmployeeSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<DirectoryEmployeeDetail | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [departmentFilter, setDepartmentFilter] = useState("");
  const [hrAccessGranted, setHrAccessGranted] = useState(false);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDepartments = useCallback(async () => {
    try {
      const res = await fetchDirectoryDepartments();
      setDepartments(res.departments);
    } catch {
      // Handled by main list error state if needed
    }
  }, []);

  const loadEmployees = useCallback(async (q: string, dept: string) => {
    setLoadingList(true);
    setError(null);
    try {
      const res = await fetchDirectoryEmployees({
        q: q.trim() || undefined,
        department_code: dept || undefined,
      });
      setEmployees(res.employees);
      setHrAccessGranted(res.hr_access_granted);
      setSelectedId((prev) => {
        if (prev && res.employees.some((e) => e.id === prev)) {
          return prev;
        }
        return res.employees[0]?.id ?? null;
      });
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to load employee directory.");
      setEmployees([]);
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    loadDepartments();
  }, [loadDepartments]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadEmployees(searchQuery, departmentFilter);
    }, 150);
    return () => clearTimeout(timer);
  }, [searchQuery, departmentFilter, loadEmployees]);

  useEffect(() => {
    if (!selectedId) {
      setSelectedDetail(null);
      return;
    }
    let active = true;
    setLoadingDetail(true);
    fetchDirectoryEmployeeDetail(selectedId)
      .then((detail) => {
        if (active) {
          setSelectedDetail(detail);
        }
      })
      .catch(() => {
        if (active) {
          setSelectedDetail(null);
        }
      })
      .finally(() => {
        if (active) {
          setLoadingDetail(false);
        }
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const canReadHr = user.permissions.includes("hr.record:read:all") || hrAccessGranted;

  return (
    <div style={{ display: "grid", gap: "20px" }}>
      <section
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
            gap: "12px",
            flexWrap: "wrap",
          }}
        >
          <div style={{ display: "grid", gap: "6px" }}>
            <h1
              style={{
                fontSize: "26px",
                fontWeight: 400,
                lineHeight: 1.25,
                letterSpacing: "-0.325px",
                color: "var(--color-ink)",
              }}
            >
              Employee Directory
            </h1>
            <p style={{ fontSize: "14px", color: "var(--color-body)" }}>
              Search Acme Technologies colleagues, explore department teams, and inspect reporting lines.
            </p>
          </div>
          <span
            className="mono"
            style={{
              fontSize: "11px",
              fontWeight: 600,
              letterSpacing: "0.88px",
              textTransform: "uppercase",
              backgroundColor: canReadHr ? "#eef7f3" : "var(--color-surface-strong)",
              color: canReadHr ? "var(--color-semantic-success)" : "var(--color-ink)",
              padding: "4px 10px",
              borderRadius: "var(--rounded-pill)",
            }}
          >
            {canReadHr ? "HR Record Access" : "Standard Directory View"}
          </span>
        </div>

        <div
          style={{
            display: "flex",
            gap: "12px",
            flexWrap: "wrap",
            alignItems: "center",
          }}
        >
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search by name, email, title, location, or code..."
            aria-label="Search employees"
            style={{
              flex: "1 1 280px",
              height: "40px",
              padding: "8px 12px",
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-md)",
              fontSize: "14px",
              color: "var(--color-ink)",
            }}
          />
          <select
            value={departmentFilter}
            onChange={(e) => setDepartmentFilter(e.target.value)}
            aria-label="Filter by department"
            style={{
              minWidth: "220px",
              height: "40px",
              padding: "8px 12px",
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-md)",
              fontSize: "14px",
              color: "var(--color-ink)",
            }}
          >
            <option value="">All Departments ({departments.reduce((acc, d) => acc + d.employee_count, 0)})</option>
            {departments.map((dept) => (
              <option key={dept.id} value={dept.code}>
                {dept.name} ({dept.employee_count})
              </option>
            ))}
          </select>
        </div>

        {error && (
          <div
            role="alert"
            style={{
              padding: "12px 14px",
              borderRadius: "var(--rounded-md)",
              border: "1px solid var(--color-semantic-error)",
              backgroundColor: "#fdf3f5",
              color: "var(--color-semantic-error)",
              fontSize: "14px",
            }}
          >
            {error}
          </div>
        )}
      </section>

      <section
        style={{
          display: "grid",
          gridTemplateColumns: "minmax(0, 1.35fr) minmax(300px, 1fr)",
          gap: "16px",
          alignItems: "start",
        }}
      >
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
              backgroundColor: "var(--color-canvas-soft)",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <span style={{ fontSize: "14px", fontWeight: 600, color: "var(--color-ink)" }}>
              Team Roster
            </span>
            <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
              {loadingList ? "Loading..." : `${employees.length} employees`}
            </span>
          </div>

          {!loadingList && employees.length === 0 ? (
            <div style={{ padding: "32px 20px", textAlign: "center", color: "var(--color-muted)", fontSize: "14px" }}>
              No employees match the current search or department filter.
            </div>
          ) : (
            <div>
              {employees.map((emp) => {
                const isSelected = emp.id === selectedId;
                return (
                  <button
                    key={emp.id}
                    type="button"
                    onClick={() => setSelectedId(emp.id)}
                    style={{
                      width: "100%",
                      textAlign: "left",
                      padding: "14px 18px",
                      border: "none",
                      borderBottom: "1px solid var(--color-hairline-soft)",
                      backgroundColor: isSelected ? "var(--color-canvas-soft)" : "var(--color-surface-card)",
                      cursor: "pointer",
                      display: "grid",
                      gap: "4px",
                      borderLeft: isSelected ? "3px solid var(--color-primary)" : "3px solid transparent",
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
                      <span style={{ fontSize: "15px", fontWeight: 600, color: "var(--color-ink)" }}>
                        {emp.full_name}
                      </span>
                      <span className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                        {emp.employee_code}
                      </span>
                    </div>
                    <div style={{ fontSize: "13px", color: "var(--color-body)" }}>
                      {emp.job_title} · {emp.department.name}
                    </div>
                    <div className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                      {emp.email} · {emp.location}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <aside
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "20px",
            display: "grid",
            gap: "18px",
          }}
        >
          {loadingDetail && (
            <div style={{ fontSize: "14px", color: "var(--color-muted)" }}>
              Loading profile...
            </div>
          )}

          {!loadingDetail && !selectedDetail && (
            <div style={{ fontSize: "14px", color: "var(--color-muted)" }}>
              Select an employee to view their profile and reporting structure.
            </div>
          )}

          {!loadingDetail && selectedDetail && (
            <>
              <div style={{ display: "grid", gap: "6px", borderBottom: "1px solid var(--color-hairline)", paddingBottom: "14px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
                  <h2 style={{ fontSize: "20px", fontWeight: 600, color: "var(--color-ink)" }}>
                    {selectedDetail.full_name}
                  </h2>
                  <span
                    className="mono"
                    style={{
                      fontSize: "11px",
                      fontWeight: 600,
                      padding: "3px 8px",
                      borderRadius: "var(--rounded-pill)",
                      backgroundColor: "var(--color-surface-strong)",
                      color: "var(--color-ink)",
                    }}
                  >
                    {selectedDetail.employee_code}
                  </span>
                </div>
                <div style={{ fontSize: "14px", color: "var(--color-body)" }}>
                  {selectedDetail.job_title}
                </div>
                <div className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                  {selectedDetail.email}
                </div>
              </div>

              <div style={{ display: "grid", gap: "10px", fontSize: "13px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
                  <span style={{ color: "var(--color-muted)" }}>Department</span>
                  <span style={{ color: "var(--color-ink)", fontWeight: 500 }}>
                    {selectedDetail.department.name}
                  </span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
                  <span style={{ color: "var(--color-muted)" }}>Location</span>
                  <span style={{ color: "var(--color-ink)" }}>{selectedDetail.location}</span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
                  <span style={{ color: "var(--color-muted)" }}>Phone Ext</span>
                  <span className="mono" style={{ color: "var(--color-ink)" }}>
                    {selectedDetail.phone_extension ?? "—"}
                  </span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
                  <span style={{ color: "var(--color-muted)" }}>Employment Type</span>
                  <span className="mono" style={{ color: "var(--color-ink)" }}>
                    {selectedDetail.employment_type}
                  </span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
                  <span style={{ color: "var(--color-muted)" }}>Start Date</span>
                  <span className="mono" style={{ color: "var(--color-ink)" }}>
                    {selectedDetail.start_date}
                  </span>
                </div>
              </div>

              <div
                style={{
                  borderTop: "1px solid var(--color-hairline)",
                  paddingTop: "14px",
                  display: "grid",
                  gap: "10px",
                }}
              >
                <div
                  style={{
                    fontSize: "11px",
                    fontWeight: 600,
                    letterSpacing: "0.88px",
                    textTransform: "uppercase",
                    color: "var(--color-muted)",
                  }}
                >
                  Org & Reporting
                </div>

                <div>
                  <div style={{ fontSize: "12px", color: "var(--color-muted)", marginBottom: "4px" }}>
                    Reports To
                  </div>
                  {selectedDetail.manager ? (
                    <button
                      type="button"
                      onClick={() => setSelectedId(selectedDetail.manager!.id)}
                      style={{
                        width: "100%",
                        textAlign: "left",
                        padding: "8px 10px",
                        borderRadius: "var(--rounded-md)",
                        border: "1px solid var(--color-hairline)",
                        backgroundColor: "var(--color-canvas-soft)",
                        cursor: "pointer",
                        display: "grid",
                        gap: "2px",
                      }}
                    >
                      <span style={{ fontSize: "13px", fontWeight: 600, color: "var(--color-ink)" }}>
                        {selectedDetail.manager.full_name}
                      </span>
                      <span style={{ fontSize: "12px", color: "var(--color-body)" }}>
                        {selectedDetail.manager.job_title}
                      </span>
                    </button>
                  ) : (
                    <span style={{ fontSize: "13px", color: "var(--color-muted)" }}>
                      Department / Executive Lead
                    </span>
                  )}
                </div>

                <div>
                  <div style={{ fontSize: "12px", color: "var(--color-muted)", marginBottom: "4px" }}>
                    Direct Reports ({selectedDetail.direct_reports.length})
                  </div>
                  {selectedDetail.direct_reports.length === 0 ? (
                    <span style={{ fontSize: "13px", color: "var(--color-muted)" }}>
                      No direct reports
                    </span>
                  ) : (
                    <div style={{ display: "grid", gap: "6px" }}>
                      {selectedDetail.direct_reports.map((report) => (
                        <button
                          key={report.id}
                          type="button"
                          onClick={() => setSelectedId(report.id)}
                          style={{
                            width: "100%",
                            textAlign: "left",
                            padding: "8px 10px",
                            borderRadius: "var(--rounded-md)",
                            border: "1px solid var(--color-hairline)",
                            backgroundColor: "var(--color-surface-card)",
                            cursor: "pointer",
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            gap: "8px",
                          }}
                        >
                          <div>
                            <div style={{ fontSize: "13px", fontWeight: 500, color: "var(--color-ink)" }}>
                              {report.full_name}
                            </div>
                            <div style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                              {report.job_title}
                            </div>
                          </div>
                          <span className="mono" style={{ fontSize: "11px", color: "var(--color-muted)" }}>
                            {report.employee_code}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              {selectedDetail.hr_record && (
                <div
                  style={{
                    borderTop: "1px solid var(--color-hairline)",
                    paddingTop: "14px",
                    display: "grid",
                    gap: "10px",
                  }}
                >
                  <div
                    style={{
                      fontSize: "11px",
                      fontWeight: 600,
                      letterSpacing: "0.88px",
                      textTransform: "uppercase",
                      color: "var(--color-semantic-success)",
                    }}
                  >
                    Restricted HR Record
                  </div>
                  <div
                    style={{
                      padding: "12px",
                      borderRadius: "var(--rounded-md)",
                      backgroundColor: "var(--color-canvas-soft)",
                      border: "1px solid var(--color-hairline)",
                      display: "grid",
                      gap: "8px",
                      fontSize: "13px",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
                      <span style={{ color: "var(--color-muted)" }}>Salary Band</span>
                      <span className="mono" style={{ color: "var(--color-ink)" }}>
                        {selectedDetail.hr_record.salary_band ?? "—"}
                      </span>
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
                      <span style={{ color: "var(--color-muted)" }}>Level / Comp Band</span>
                      <span className="mono" style={{ color: "var(--color-ink)" }}>
                        {selectedDetail.hr_record.compensation_band ?? "—"}
                      </span>
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
                      <span style={{ color: "var(--color-muted)" }}>Performance Rating</span>
                      <span style={{ color: "var(--color-ink)", fontWeight: 500 }}>
                        {selectedDetail.hr_record.performance_rating ?? "—"}
                      </span>
                    </div>
                    <div>
                      <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>Home Address</div>
                      <div style={{ color: "var(--color-ink)" }}>
                        {selectedDetail.hr_record.home_address ?? "—"}
                      </div>
                    </div>
                    <div>
                      <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>Emergency Contact</div>
                      <div style={{ color: "var(--color-ink)" }}>
                        {selectedDetail.hr_record.emergency_contact ?? "—"}
                      </div>
                    </div>
                    {selectedDetail.hr_record.hr_notes && (
                      <div>
                        <div style={{ color: "var(--color-muted)", fontSize: "12px" }}>HR Notes</div>
                        <div style={{ color: "var(--color-body)" }}>
                          {selectedDetail.hr_record.hr_notes}
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </aside>
      </section>
    </div>
  );
}

export default function DirectoryPage() {
  return <AppShell>{(user) => <DirectoryWorkspace user={user} />}</AppShell>;
}
