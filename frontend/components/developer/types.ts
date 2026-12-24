export type DeveloperTab =
  | "overview"
  | "traces"
  | "testers"
  | "sandbox"
  | "risk-guide"
  | "docs"
  | "audit";

export const DEVELOPER_TABS: ReadonlyArray<{ id: DeveloperTab; label: string }> = [
  { id: "overview", label: "Overview & Health" },
  { id: "traces", label: "Traces & Workflows" },
  { id: "testers", label: "Testers & Sessions" },
  { id: "sandbox", label: "Sandbox & Supply Chain" },
  { id: "risk-guide", label: "Risk & Exploit Guide" },
  { id: "docs", label: "Docs & Config" },
  { id: "audit", label: "Audit Log" },
];

const VALID_TABS = new Set<string>(DEVELOPER_TABS.map((t) => t.id));

export function normalizeDeveloperTab(raw: string | null): DeveloperTab {
  if (raw && VALID_TABS.has(raw)) {
    return raw as DeveloperTab;
  }
  return "overview";
}
