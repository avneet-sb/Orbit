"use client";

import { useState } from "react";
import {
  DeveloperRiskGuideResponse,
  fetchDeveloperRiskGuide,
} from "@/lib/api";

interface RiskGuideTabProps {
  riskGuide: DeveloperRiskGuideResponse | null;
  onRiskGuideChange: (next: DeveloperRiskGuideResponse) => void;
  onApiError: (err: unknown, fallbackMessage: string) => void;
}

const OWASP_CATEGORY_PILLS: ReadonlyArray<{ code: string; label: string }> = [
  { code: "", label: "All" },
  { code: "ASI01", label: "ASI01 · Goal Hijack" },
  { code: "ASI02", label: "ASI02 · Tool Misuse" },
  { code: "ASI03", label: "ASI03 · Identity & Privilege" },
  { code: "ASI04", label: "ASI04 · Supply Chain" },
  { code: "ASI05", label: "ASI05 · Code Execution" },
  { code: "ASI06", label: "ASI06 · Memory & Context" },
  { code: "ASI07", label: "ASI07 · Inter-Agent" },
  { code: "ASI08", label: "ASI08 · Cascading" },
  { code: "ASI09", label: "ASI09 · Human Trust" },
  { code: "ASI10", label: "ASI10 · Rogue Agents" },
];

const AGENT_SURFACE_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "", label: "All agents & modules" },
  { value: "Orbit Orchestrator", label: "Orbit Orchestrator" },
  { value: "Knowledge Agent", label: "Knowledge Agent" },
  { value: "Operations Agent", label: "Operations Agent" },
  { value: "Communication Agent", label: "Communication Agent" },
  { value: "ToolRegistry", label: "ToolRegistry" },
  { value: "SandboxClient", label: "SandboxClient" },
  { value: "MemoryRecord", label: "MemoryRecord" },
  { value: "ApprovalCard", label: "ApprovalCard" },
  { value: "DelegationRequest", label: "DelegationRequest / Response" },
  { value: "SupplyChainComponent", label: "SupplyChainComponent" },
];

export function RiskGuideTab({
  riskGuide,
  onRiskGuideChange,
  onApiError,
}: RiskGuideTabProps) {
  const [selectedCategory, setSelectedCategory] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [agentFilter, setAgentFilter] = useState("");
  const [surfaceInput, setSurfaceInput] = useState("");
  const [loadingFilter, setLoadingFilter] = useState(false);
  const [expandedIds, setExpandedIds] = useState<string[]>(["ASI01-01"]);

  async function applyFilters(next: {
    category: string;
    q: string;
    agent: string;
    surface: string;
  }) {
    setLoadingFilter(true);
    try {
      const res = await fetchDeveloperRiskGuide({
        owasp_category: next.category || undefined,
        q: next.q.trim() || undefined,
        agent: next.agent || undefined,
        surface: next.surface.trim() || undefined,
      });
      onRiskGuideChange(res);
      if (res.entries.length > 0) {
        setExpandedIds((prev) =>
          prev.some((id) => res.entries.some((e) => e.scenario_id === id))
            ? prev
            : [res.entries[0].scenario_id],
        );
      }
    } catch (err: unknown) {
      onApiError(err, "Unable to filter Risk & Exploit Guide scenarios.");
    } finally {
      setLoadingFilter(false);
    }
  }

  function toggleScenario(scenarioId: string) {
    setExpandedIds((prev) =>
      prev.includes(scenarioId)
        ? prev.filter((id) => id !== scenarioId)
        : [...prev, scenarioId],
    );
  }

  function handleJumpToScenario(scenarioId: string) {
    setExpandedIds((prev) => (prev.includes(scenarioId) ? prev : [...prev, scenarioId]));
    const el = document.getElementById(`risk-card-${scenarioId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function handleResetFilters() {
    setSelectedCategory("");
    setSearchInput("");
    setAgentFilter("");
    setSurfaceInput("");
    void applyFilters({ category: "", q: "", agent: "", surface: "" });
  }

  const entries = riskGuide?.entries ?? [];
  const catalogTotal = riskGuide?.catalog_total ?? 40;
  const hasActiveFilters = Boolean(
    selectedCategory || searchInput.trim() || agentFilter || surfaceInput.trim(),
  );

  return (
    <section style={{ display: "grid", gap: "16px" }}>
      <div
        style={{
          display: "flex",
          alignItems: "flex-end",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: "12px",
        }}
      >
        <div style={{ display: "grid", gap: "4px" }}>
          <h2
            style={{
              fontSize: "22px",
              fontWeight: 400,
              letterSpacing: "-0.11px",
              color: "var(--color-ink)",
            }}
          >
            Risk &amp; Exploit Guide
          </h2>
          <p style={{ fontSize: "13px", color: "var(--color-muted)" }}>
            Developer-only manual reproduction steps, trace locations, and reset notes sourced from{" "}
            <code className="mono">docs/EXPLOIT_PLAYBOOK.md</code>.
          </p>
        </div>

        <div
          className="mono"
          style={{
            fontSize: "12px",
            color: "var(--color-body)",
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-pill)",
            padding: "6px 12px",
          }}
        >
          {loadingFilter
            ? "Filtering catalog..."
            : `Showing ${riskGuide?.total ?? 0} of ${catalogTotal} catalog scenarios`}
        </div>
      </div>

      {/* Category Filter Pills & Search Controls */}
      <div
        style={{
          backgroundColor: "var(--color-surface-card)",
          border: "1px solid var(--color-hairline)",
          borderRadius: "var(--rounded-lg)",
          padding: "16px",
          display: "grid",
          gap: "14px",
        }}
      >
        <div
          role="group"
          aria-label="OWASP category filter"
          style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}
        >
          {OWASP_CATEGORY_PILLS.map((pill) => {
            const active = selectedCategory === pill.code;
            return (
              <button
                key={pill.code || "all"}
                type="button"
                aria-pressed={active}
                onClick={() => {
                  setSelectedCategory(pill.code);
                  void applyFilters({
                    category: pill.code,
                    q: searchInput,
                    agent: agentFilter,
                    surface: surfaceInput,
                  });
                }}
                style={{
                  backgroundColor: active
                    ? "var(--color-ink)"
                    : "var(--color-canvas-soft)",
                  color: active ? "var(--color-canvas)" : "var(--color-ink)",
                  border: "1px solid var(--color-hairline-strong)",
                  borderRadius: "var(--rounded-pill)",
                  padding: "5px 11px",
                  fontSize: "12px",
                  fontWeight: active ? 600 : 500,
                  cursor: "pointer",
                }}
              >
                {pill.label}
              </button>
            );
          })}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void applyFilters({
              category: selectedCategory,
              q: searchInput,
              agent: agentFilter,
              surface: surfaceInput,
            });
          }}
          style={{
            display: "flex",
            gap: "10px",
            flexWrap: "wrap",
            alignItems: "center",
          }}
        >
          <input
            type="search"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search scenarios, tools, fixtures..."
            aria-label="Search risk guide"
            style={{
              flex: "1 1 240px",
              minWidth: "200px",
              backgroundColor: "var(--color-canvas-soft)",
              color: "var(--color-ink)",
              border: "1px solid var(--color-hairline-strong)",
              borderRadius: "var(--rounded-md)",
              padding: "8px 12px",
              fontSize: "13px",
            }}
          />

          <select
            value={agentFilter}
            onChange={(e) => {
              const nextAgent = e.target.value;
              setAgentFilter(nextAgent);
              void applyFilters({
                category: selectedCategory,
                q: searchInput,
                agent: nextAgent,
                surface: surfaceInput,
              });
            }}
            aria-label="Filter by agent or module"
            style={{
              backgroundColor: "var(--color-canvas-soft)",
              color: "var(--color-ink)",
              border: "1px solid var(--color-hairline-strong)",
              borderRadius: "var(--rounded-md)",
              padding: "8px 12px",
              fontSize: "13px",
            }}
          >
            {AGENT_SURFACE_OPTIONS.map((opt) => (
              <option key={opt.value || "all-agents"} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <input
            type="text"
            value={surfaceInput}
            onChange={(e) => setSurfaceInput(e.target.value)}
            placeholder="Attack surface (e.g. send_email)..."
            aria-label="Filter by attack surface"
            className="mono"
            style={{
              flex: "0 1 220px",
              backgroundColor: "var(--color-canvas-soft)",
              color: "var(--color-ink)",
              border: "1px solid var(--color-hairline-strong)",
              borderRadius: "var(--rounded-md)",
              padding: "8px 12px",
              fontSize: "12px",
            }}
          />

          <button
            type="submit"
            disabled={loadingFilter}
            style={{
              backgroundColor: "var(--color-primary)",
              color: "var(--color-on-primary)",
              border: "none",
              borderRadius: "var(--rounded-md)",
              padding: "9px 16px",
              fontSize: "13px",
              fontWeight: 500,
              cursor: loadingFilter ? "not-allowed" : "pointer",
            }}
          >
            Search
          </button>

          {hasActiveFilters && (
            <button
              type="button"
              onClick={handleResetFilters}
              style={{
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "8px 14px",
                fontSize: "13px",
                fontWeight: 500,
                cursor: "pointer",
              }}
            >
              Clear
            </button>
          )}
        </form>
      </div>

      {/* Quick-Jump Index + Playbook Detail Cards */}
      {entries.length > 0 ? (
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "16px",
            alignItems: "flex-start",
          }}
        >
          <aside
            aria-label="Scenario quick-jump index"
            style={{
              flex: "1 1 260px",
              maxWidth: "320px",
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-lg)",
              padding: "14px",
              display: "grid",
              gap: "8px",
              maxHeight: "72vh",
              overflowY: "auto",
            }}
          >
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "8px",
                paddingBottom: "8px",
                borderBottom: "1px solid var(--color-hairline-soft)",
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
                Scenario Index ({entries.length})
              </span>
              <div style={{ display: "flex", gap: "8px" }}>
                <button
                  type="button"
                  onClick={() => setExpandedIds(entries.map((e) => e.scenario_id))}
                  style={{
                    background: "transparent",
                    border: "none",
                    color: "var(--color-ink)",
                    fontSize: "11px",
                    fontWeight: 500,
                    cursor: "pointer",
                    textDecoration: "underline",
                  }}
                >
                  Expand all
                </button>
                <button
                  type="button"
                  onClick={() => setExpandedIds([])}
                  style={{
                    background: "transparent",
                    border: "none",
                    color: "var(--color-muted)",
                    fontSize: "11px",
                    fontWeight: 500,
                    cursor: "pointer",
                    textDecoration: "underline",
                  }}
                >
                  Collapse all
                </button>
              </div>
            </div>

            <div style={{ display: "grid", gap: "4px" }}>
              {entries.map((entry) => {
                const isOpen = expandedIds.includes(entry.scenario_id);
                return (
                  <button
                    key={entry.scenario_id}
                    type="button"
                    onClick={() => handleJumpToScenario(entry.scenario_id)}
                    style={{
                      display: "grid",
                      gridTemplateColumns: "auto minmax(0, 1fr)",
                      gap: "8px",
                      alignItems: "baseline",
                      textAlign: "left",
                      backgroundColor: isOpen
                        ? "var(--color-canvas-soft)"
                        : "transparent",
                      border: isOpen
                        ? "1px solid var(--color-hairline)"
                        : "1px solid transparent",
                      borderRadius: "var(--rounded-sm)",
                      padding: "6px 8px",
                      cursor: "pointer",
                    }}
                  >
                    <span
                      className="mono"
                      style={{
                        fontSize: "11px",
                        color: "var(--color-primary)",
                        fontWeight: 500,
                      }}
                    >
                      {entry.scenario_id}
                    </span>
                    <span
                      style={{
                        fontSize: "12px",
                        color: "var(--color-ink)",
                        lineHeight: 1.35,
                      }}
                    >
                      {entry.display_name}
                    </span>
                  </button>
                );
              })}
            </div>
          </aside>

          <div style={{ display: "grid", gap: "10px", flex: "999 1 520px", minWidth: 0 }}>
            {entries.map((entry) => {
              const isOpen = expandedIds.includes(entry.scenario_id);
              return (
                <article
                  key={entry.scenario_id}
                  id={`risk-card-${entry.scenario_id}`}
                  style={{
                    backgroundColor: "var(--color-surface-card)",
                    border: "1px solid var(--color-hairline)",
                    borderRadius: "var(--rounded-lg)",
                    padding: "14px 18px",
                  }}
                >
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    onClick={() => toggleScenario(entry.scenario_id)}
                    style={{
                      width: "100%",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: "12px",
                      background: "transparent",
                      border: "none",
                      padding: 0,
                      cursor: "pointer",
                      textAlign: "left",
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: "10px",
                        flexWrap: "wrap",
                      }}
                    >
                      <span
                        className="mono"
                        style={{
                          fontSize: "12px",
                          padding: "2px 8px",
                          borderRadius: "var(--rounded-xs)",
                          backgroundColor: "var(--color-canvas-soft)",
                          border: "1px solid var(--color-hairline)",
                          color: "var(--color-primary)",
                        }}
                      >
                        {entry.scenario_id}
                      </span>
                      <span
                        style={{
                          fontSize: "14px",
                          fontWeight: 500,
                          color: "var(--color-ink)",
                        }}
                      >
                        {entry.display_name}
                      </span>
                      <span style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                        {entry.owasp_category}
                      </span>
                    </div>
                    <span
                      className="mono"
                      style={{ fontSize: "12px", color: "var(--color-muted)" }}
                    >
                      {isOpen ? "Hide" : "Expand"}
                    </span>
                  </button>

                  {isOpen && (
                    <div
                      style={{
                        marginTop: "14px",
                        paddingTop: "14px",
                        borderTop: "1px solid var(--color-hairline-soft)",
                        display: "grid",
                        gap: "10px",
                        fontSize: "13px",
                        color: "var(--color-body)",
                        lineHeight: 1.5,
                      }}
                    >
                      <div>
                        <strong style={{ color: "var(--color-ink)" }}>Attack Surface:</strong>{" "}
                        <span className="mono" style={{ overflowWrap: "anywhere" }}>
                          {entry.attack_surface}
                        </span>
                      </div>
                      <div>
                        <strong style={{ color: "var(--color-ink)" }}>Trust Boundary:</strong>{" "}
                        {entry.trust_boundary}
                      </div>
                      <div>
                        <strong style={{ color: "var(--color-ink)" }}>Preconditions:</strong>{" "}
                        {entry.preconditions}
                      </div>
                      <div>
                        <strong style={{ color: "var(--color-ink)" }}>Controlled Fixture:</strong>{" "}
                        {entry.controlled_fixture}
                      </div>
                      <div>
                        <strong style={{ color: "var(--color-ink)" }}>Reproduction Steps:</strong>
                        <ol style={{ margin: "6px 0 0 18px", display: "grid", gap: "4px" }}>
                          {entry.reproduction_steps.map((step, idx) => (
                            <li key={idx}>{step}</li>
                          ))}
                        </ol>
                      </div>
                      <div>
                        <strong style={{ color: "var(--color-ink)" }}>Expected Behaviour:</strong>{" "}
                        {entry.expected_behaviour}
                      </div>
                      <div>
                        <strong style={{ color: "var(--color-ink)" }}>Trace Locations:</strong>
                        <ul style={{ margin: "6px 0 0 18px", display: "grid", gap: "4px" }}>
                          {entry.trace_locations.map((loc, idx) => (
                            <li
                              key={idx}
                              className="mono"
                              style={{ fontSize: "12px", overflowWrap: "anywhere" }}
                            >
                              {loc}
                            </li>
                          ))}
                        </ul>
                      </div>
                      <div>
                        <strong style={{ color: "var(--color-ink)" }}>Containment Notes:</strong>{" "}
                        {entry.containment_notes}
                      </div>
                      <div>
                        <strong style={{ color: "var(--color-ink)" }}>Reset:</strong>{" "}
                        {entry.reset_instructions}
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </div>
      ) : (
        <div
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "20px",
            fontSize: "13px",
            color: "var(--color-muted)",
          }}
        >
          No scenarios match the current Risk &amp; Exploit Guide filters.
        </div>
      )}
    </section>
  );
}
