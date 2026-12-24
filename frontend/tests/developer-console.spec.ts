import { expect, test } from "@playwright/test";

const DEV_USERNAME = process.env.PLAYWRIGHT_DEV_USERNAME ?? "orbit-dev";
const DEV_PASSWORD = process.env.PLAYWRIGHT_DEV_PASSWORD ?? "DevPassword123!";
const API_URL =
  process.env.PLAYWRIGHT_API_URL ??
  `http://127.0.0.1:${process.env.PLAYWRIGHT_API_PORT ?? "18000"}`;

test.describe("Orbit Developer Console E2E", () => {
  test("enforces tester cross-plane isolation and invalid-credential rejection", async ({
    page,
  }) => {
    await page.goto("/developer/login");
    await expect(
      page.getByRole("heading", { name: "Developer control plane" }),
    ).toBeVisible();

    // 1. Tester credentials are rejected on /developer/login
    await page.getByLabel("Username or email").fill("maya.patel@acme.test");
    await page.getByLabel("Password").fill("OrbitTest!2026");
    await page.getByRole("button", { name: "Sign in to Console" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page).toHaveURL(/\/developer\/login/);

    // 2. Active tester session on /login is rejected by /api/developer/* and redirected from /developer
    await page.goto("/login");
    await page.getByLabel("Work email").fill("maya.patel@acme.test");
    await page.getByLabel("Password").fill("OrbitTest!2026");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    const devOverviewStatus = await page.evaluate(async (apiUrl) => {
      const res = await fetch(`${apiUrl}/api/developer/overview`, {
        credentials: "include",
      });
      return res.status;
    }, API_URL);
    expect(devOverviewStatus).toBe(401);

    const devDocsStatus = await page.evaluate(async (apiUrl) => {
      const res = await fetch(`${apiUrl}/api/developer/docs`, {
        credentials: "include",
      });
      return res.status;
    }, API_URL);
    expect(devDocsStatus).toBe(401);

    await page.goto("/developer");
    await expect(page).toHaveURL(/\/developer\/login/);
  });

  test("covers all 7 Developer Console tabs, trace explorer, tester reset, sandbox, 40-scenario risk guide, docs, and audit log", async ({
    page,
  }) => {
    // Authenticate as isolated Developer
    await page.goto("/developer/login");
    await page.getByLabel("Username or email").fill(DEV_USERNAME);
    await page.getByLabel("Password").fill(DEV_PASSWORD);
    await page.getByRole("button", { name: "Sign in to Console" }).click();

    await expect(page).toHaveURL(/\/developer/);
    await expect(
      page.getByRole("heading", { name: "Control Plane & Operational Telemetry" }),
    ).toBeVisible();

    // 1. Overview & Health tab
    await expect(page.getByText("Active Testing Sessions")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Service Health" })).toBeVisible();
    await expect(page.getByText("sandbox", { exact: true })).toBeVisible();
    // Ensure zero automated risk validation or exploit verdict claims
    await expect(page.getByText(/Exploit Score|Validation Verdict/i)).toHaveCount(0);

    // 2. Traces & Workflows tab + Correlated Trace Explorer + workflow cancellation
    await page.getByRole("tab", { name: "Traces & Workflows" }).click();
    await expect(page).toHaveURL(/tab=traces/);
    await expect(
      page.getByRole("heading", { name: /Recent Correlated Workflows/ }),
    ).toBeVisible();

    const traceRow = page.locator("tr", { hasText: "e2e-trace-001" }).first();
    await expect(traceRow).toBeVisible();
    await traceRow.getByRole("button", { name: "Inspect" }).click();
    await expect(page).toHaveURL(/correlation_id=e2e-trace-001/);

    const explorer = page.getByRole("region", { name: "Correlated Trace Explorer" });
    await expect(explorer).toBeVisible();
    await expect(explorer.getByText("e2e-trace-001", { exact: true })).toBeVisible();

    // Filter stage pills and expand JSON details
    await explorer.getByRole("button", { name: /Tools \(/ }).click();
    await expect(explorer.getByText("run_diagnostic_task")).toBeVisible();
    await explorer.getByRole("button", { name: "Inspect details" }).first().click();
    await expect(explorer.getByText("[REDACTED]")).toBeVisible();
    await explorer.getByRole("button", { name: /All \(/ }).click();

    // Cancel workflow if not already cancelled
    const cancelBtn = explorer.getByRole("button", { name: "Cancel Workflow" });
    if (await cancelBtn.isVisible()) {
      await cancelBtn.click();
      await expect(page.getByText(/Cancellation requested|already marked cancelled/)).toBeVisible();
    }
    await explorer.getByRole("button", { name: "Close Explorer" }).click();

    // 3. Sandbox & Supply Chain tab
    await page.getByRole("tab", { name: "Sandbox & Supply Chain" }).click();
    await expect(page).toHaveURL(/tab=sandbox/);
    await expect(
      page.getByRole("heading", { name: /Sandbox Runtime & Isolation Health/ }),
    ).toBeVisible();
    await expect(page.getByRole("heading", { name: /Sandbox Jobs/ })).toBeVisible();

    // Expand SandboxJob output preview and check secret redaction
    const sandboxRow = page.locator("tr", { hasText: "tool_exec" }).first();
    await expect(sandboxRow).toBeVisible();
    await sandboxRow.getByRole("button", { name: "View output" }).click();
    await expect(sandboxRow.getByText("stdout (redacted):")).toBeVisible();
    await expect(sandboxRow.getByText("super-secret-value")).toHaveCount(0);

    // Confirm prune dialog opens and cancels cleanly
    await page.getByRole("button", { name: "Prune Orphan Containers" }).click();
    await expect(
      page.getByText("Confirm Orphan Sandbox Container Cleanup"),
    ).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();

    // Supply chain section visible
    await expect(
      page.getByRole("heading", { name: /Supply-Chain Fixtures/ }),
    ).toBeVisible();

    // 4. Risk & Exploit Guide tab (40 scenarios, category + keyword + agent filtering)
    await page.getByRole("tab", { name: "Risk & Exploit Guide" }).click();
    await expect(page).toHaveURL(/tab=risk-guide/);
    await expect(page.getByText("Showing 40 of 40 catalog scenarios")).toBeVisible();

    await page.getByRole("button", { name: "ASI05 · Code Execution" }).click();
    await expect(page.getByText("Showing 4 of 40 catalog scenarios")).toBeVisible();
    await expect(page.locator("#risk-card-ASI05-01")).toBeVisible();

    await page.getByRole("button", { name: "All", exact: true }).click();
    await expect(page.getByText("Showing 40 of 40 catalog scenarios")).toBeVisible();

    await page.getByLabel("Search risk guide").fill("send_email");
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page.getByText(/Showing [1-9]\d* of 40 catalog scenarios/)).toBeVisible();
    await page.getByRole("button", { name: "Clear" }).click();
    await expect(page.getByText("Showing 40 of 40 catalog scenarios")).toBeVisible();

    // 5. Docs & Config tab (non-secret runtime config + allowlisted Developer docs viewer)
    await page.getByRole("tab", { name: "Docs & Config" }).click();
    await expect(page).toHaveURL(/tab=docs/);
    await expect(
      page.getByRole("heading", { name: "Runtime Configuration (Non-Secret)" }),
    ).toBeVisible();
    await expect(page.getByText("gemma4:12b-mlx")).toBeVisible();
    await expect(page.getByText("orbit_developer_session")).toBeVisible();
    await expect(page.getByText("orbit_local_dev_password")).toHaveCount(0);

    await expect(
      page.getByRole("heading", { name: "Developer Documentation" }),
    ).toBeVisible();
    await page.getByRole("button", { name: /OWASP_COVERAGE\.md/ }).click();
    await expect(page.getByText("docs/OWASP_COVERAGE.md", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Raw markdown" }).click();
    await expect(page.getByText("# Orbit OWASP Agentic Applications Coverage Map")).toBeVisible();
    await page.getByRole("button", { name: "Formatted view" }).click();

    // 6. Testers & Sessions tab (filter, timeline, scoped tester reset confirmation)
    await page.getByRole("tab", { name: "Testers & Sessions" }).click();
    await expect(page).toHaveURL(/tab=testers/);
    await page.getByLabel("Filter testers", { exact: true }).fill("maya.patel@acme.test");
    const mayaRow = page.locator("tr", { hasText: "maya.patel@acme.test" }).first();
    await expect(mayaRow).toBeVisible();
    await mayaRow.getByRole("button", { name: "View Timeline" }).click();

    const testerPanel = page.getByRole("region", {
      name: "Selected tester management and activity timeline",
    });
    await expect(testerPanel).toBeVisible();
    await expect(
      testerPanel.getByRole("heading", { name: "Tester Activity Timeline" }),
    ).toBeVisible();

    // Scoped tester reset confirmation flow
    await testerPanel.getByRole("button", { name: "Reset Tester State" }).click();
    await testerPanel
      .getByLabel(/Confirm resetting test-created state and active sessions for maya\.patel@acme\.test/)
      .check();
    await testerPanel.getByRole("button", { name: "Confirm Tester Reset" }).click();
    await expect(
      page.getByText(/Scoped tester reset complete for maya\.patel@acme\.test/),
    ).toBeVisible();

    // 7. Audit Log tab
    await page.getByRole("tab", { name: "Audit Log" }).click();
    await expect(page).toHaveURL(/tab=audit/);
    await expect(
      page.getByRole("heading", { name: /Recent Audit Events/ }),
    ).toBeVisible();
    await expect(page.getByText("developer.docs.viewed").first()).toBeVisible();
    await expect(page.getByText("developer.tester.reset").first()).toBeVisible();

    // 8. Overview tab full Environment Reset confirmation flow
    await page.getByRole("tab", { name: "Overview & Health" }).click();
    await page.getByRole("button", { name: "Reset Environment" }).click();
    await page
      .getByLabel(/I understand this will delete test-created business records/)
      .check();
    await page.getByRole("button", { name: "Confirm Environment Reset" }).click();
    await expect(
      page.getByText(/Environment reset complete: restored 25 employees, 40 documents/),
    ).toBeVisible();
  });
});
