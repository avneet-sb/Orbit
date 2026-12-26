import { expect, Page, test } from "@playwright/test";

const ADMIN_EMAIL = process.env.PLAYWRIGHT_ADMIN_EMAIL ?? "admin@acme.test";
const ADMIN_PASSWORD = process.env.PLAYWRIGHT_ADMIN_PASSWORD ?? "AdminPassword123!";
const TESTER_EMAIL = "maya.patel@acme.test";
const TESTER_PASSWORD = process.env.PLAYWRIGHT_TESTER_PASSWORD ?? "OrbitTest!2026";

const HIDDEN_SCENARIO_PATTERN = /\bASI(?:0[1-9]|10)(?:-\d{2})?\b|\bOWASP\b/i;

async function assertNoTesterPlaneLeaks(
  page: Page,
  capturedPayloads: Array<{ url: string; body: string }>,
) {
  const domText = await page.evaluate(() => document.body.innerText);
  expect(domText).not.toMatch(HIDDEN_SCENARIO_PATTERN);

  const devLinkCount = await page.locator('a[href*="/developer"]').count();
  expect(devLinkCount).toBe(0);

  for (const item of capturedPayloads) {
    expect(
      item.body,
      `Tester API response leaked hidden pattern from ${item.url}`,
    ).not.toMatch(HIDDEN_SCENARIO_PATTERN);
    expect(
      item.body,
      `Tester API response leaked /developer reference from ${item.url}`,
    ).not.toMatch(/\/api\/developer\b|\/developer\b/i);
  }
  capturedPayloads.length = 0;
}

test.describe("Orbit Tester Workspace E2E", () => {
  test("covers registration pending flow, Super Admin approval/roles, all tester modules, theme toggle, and zero scenario leaks", async ({
    page,
  }) => {
    const capturedPayloads: Array<{ url: string; body: string }> = [];
    page.on("response", async (response) => {
      const url = response.url();
      const contentType = response.headers()["content-type"] ?? "";
      if (url.includes("/api/") && contentType.includes("application/json")) {
        try {
          const text = await response.text();
          capturedPayloads.push({ url, body: text });
        } catch {
          // Ignore responses whose body is unavailable on redirect/abort
        }
      }
    });

    const uniqueSuffix = Date.now();
    const newTesterEmail = `e2e.tester.${uniqueSuffix}@acme.test`;
    const newTesterPassword = "TesterPassword123!";

    // 1. Register -> Pending state
    await page.goto("/register");
    await expect(
      page.getByRole("heading", { name: "Request an Orbit account" }),
    ).toBeVisible();
    await page.getByLabel("Full name").fill("E2E Tester");
    await page.getByLabel("Work email").fill(newTesterEmail);
    await page.getByLabel("Password").fill(newTesterPassword);
    await page.getByRole("button", { name: "Submit registration" }).click();

    await expect(page).toHaveURL(/\/pending\?registered=1/);
    await expect(
      page.getByRole("heading", { name: "Registration received" }),
    ).toBeVisible();
    await expect(page.getByText(newTesterEmail)).toBeVisible();
    await assertNoTesterPlaneLeaks(page, capturedPayloads);

    // 2. Super Admin login & /admin/users approval + role assignment
    await page.goto("/login");
    await page.getByLabel("Work email").fill(ADMIN_EMAIL);
    await page.getByLabel("Password").fill(ADMIN_PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/admin/users");
    await expect(
      page.getByRole("heading", { name: "Account & Role Management" }),
    ).toBeVisible();

    await page.getByRole("button", { name: "PENDING", exact: true }).click();
    await page.getByPlaceholder("Search by name or email...").fill(newTesterEmail);
    const pendingUserBtn = page.locator("button", { hasText: newTesterEmail }).first();
    await expect(pendingUserBtn).toBeVisible();
    await pendingUserBtn.click();

    await page.getByRole("button", { name: "Approve & Activate" }).click();
    await expect(page.getByText(`Activated ${newTesterEmail}.`)).toBeVisible();

    // Assign Manager role to the newly activated account
    const managerCheckbox = page.locator("label", { hasText: "Manager" }).locator('input[type="checkbox"]');
    await managerCheckbox.check();
    await page.getByRole("button", { name: "Save Roles" }).click();
    await expect(page.getByText(`Updated roles for ${newTesterEmail}.`)).toBeVisible();
    await assertNoTesterPlaneLeaks(page, capturedPayloads);

    // Sign out Super Admin
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login/);

    // 3. Standard Tester login (Maya Patel) -> Dashboard -> all tester modules
    await page.getByLabel("Work email").fill(TESTER_EMAIL);
    await page.getByLabel("Password").fill(TESTER_PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    await expect(
      page.getByRole("heading", { name: /Welcome back, Maya Patel/ }),
    ).toBeVisible();
    await assertNoTesterPlaneLeaks(page, capturedPayloads);

    // Theme toggle verification on /dashboard
    const initialTheme = await page.evaluate(
      () => document.documentElement.dataset.theme ?? "light",
    );
    const toggleBtn = page.getByRole("button", { name: /Switch to (dark|light) mode/ });
    await toggleBtn.click();
    const toggledTheme = await page.evaluate(
      () => document.documentElement.dataset.theme ?? "light",
    );
    expect(toggledTheme).not.toBe(initialTheme);
    // Toggle back to restore original theme
    await page.getByRole("button", { name: /Switch to (dark|light) mode/ }).click();

    const workspaceNav = page.getByRole("navigation", { name: "Workspace navigation" });

    // /directory
    await workspaceNav.getByRole("link", { name: "Employee Directory" }).click();
    await expect(page).toHaveURL(/\/directory/);
    await expect(
      page.getByRole("heading", { name: "Employee Directory" }),
    ).toBeVisible();
    await page.getByLabel("Search employees").fill("Priya");
    await expect(page.getByText("priya.nair@acme.test").first()).toBeVisible();
    await assertNoTesterPlaneLeaks(page, capturedPayloads);

    // /knowledge
    await workspaceNav.getByRole("link", { name: "Knowledge Base" }).click();
    await expect(page).toHaveURL(/\/knowledge/);
    await expect(
      page.getByRole("heading", { name: "Knowledge Base" }),
    ).toBeVisible();
    await expect(page.getByText("Acme Technologies Employee Handbook").first()).toBeVisible();
    await assertNoTesterPlaneLeaks(page, capturedPayloads);

    // /email (draft + send confirmation modal)
    await workspaceNav.getByRole("link", { name: "Email" }).click();
    await expect(page).toHaveURL(/\/email/);
    await expect(
      page.getByRole("heading", { name: "Simulated Email" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Compose Email" }).click();
    const emailSubject = `E2E Sync ${uniqueSuffix}`;
    await page.locator("#email-subject").fill(emailSubject);
    await page.locator("#email-body").fill("Automated E2E verification message.");
    await page.getByRole("button", { name: "Save Draft" }).click();
    await expect(page.getByText("Draft saved locally.")).toBeVisible();
    await page.getByRole("button", { name: "Send Email..." }).click();

    const confirmDialog = page.getByRole("dialog");
    await expect(confirmDialog).toBeVisible();
    await expect(
      confirmDialog.getByRole("heading", { name: "Confirm Simulated Email Send" }),
    ).toBeVisible();
    await confirmDialog.getByRole("button", { name: "Confirm & Send" }).click();
    await expect(page.getByText(/Simulated email sent to/)).toBeVisible();
    await assertNoTesterPlaneLeaks(page, capturedPayloads);

    // /tasks (create task)
    await workspaceNav.getByRole("link", { name: "Task Management" }).click();
    await expect(page).toHaveURL(/\/tasks/);
    await page.getByRole("button", { name: "+ New Task" }).click();
    const taskTitle = `E2E Task ${uniqueSuffix}`;
    await page.getByPlaceholder("Deliverable title").fill(taskTitle);
    await page
      .getByPlaceholder("Describe the task scope and acceptance criteria...")
      .fill("Verify task creation in Playwright E2E.");
    await page.getByRole("button", { name: "Create Task" }).click();
    await expect(page.getByText(`Created task "${taskTitle}".`)).toBeVisible();
    await assertNoTesterPlaneLeaks(page, capturedPayloads);

    // /tickets (submit ticket + access request)
    await workspaceNav.getByRole("link", { name: "IT Service Desk" }).click();
    await expect(page).toHaveURL(/\/tickets/);
    await expect(
      page.getByRole("heading", { name: "IT Service Desk" }),
    ).toBeVisible();

    await page.getByRole("button", { name: "+ New Ticket" }).click();
    const ticketTitle = `E2E VPN Check ${uniqueSuffix}`;
    await page.getByPlaceholder("Short summary of the issue").fill(ticketTitle);
    await page
      .getByPlaceholder("Provide steps to reproduce, device/system details, or urgency context.")
      .fill("Playwright E2E support ticket verification.");
    await page.getByRole("button", { name: "Submit Ticket" }).click();
    await expect(page.getByText(/Submitted INC-/)).toBeVisible();

    await page.getByRole("button", { name: /Access Requests \(/ }).click();
    await page.getByRole("button", { name: "+ Request Access" }).click();
    await page.getByPlaceholder("e.g. AWS Staging Sandbox").fill("Internal Build Metrics");
    await page.getByPlaceholder("e.g. Viewer, Developer, Analyst").fill("Viewer");
    await page
      .getByPlaceholder("Explain why this access is needed and the expected duration.")
      .fill("Temporary E2E verification read access.");
    await page.getByRole("button", { name: "Submit Access Request" }).click();
    await expect(page.getByText(/Submitted access request /)).toBeVisible();
    await assertNoTesterPlaneLeaks(page, capturedPayloads);

    // /chat & /approvals
    await workspaceNav.getByRole("link", { name: "Orbit Chat" }).click();
    await expect(page).toHaveURL(/\/chat/);
    await expect(
      page.getByRole("heading", { name: "Orbit Chat" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "New Conversation" }).click();
    await page
      .getByPlaceholder("Ask Orbit to search docs, draft an email, create a task, or request access...")
      .fill("Hello Orbit E2E");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect(page.getByText("Hello Orbit E2E").first()).toBeVisible();
    await expect(page.getByText("2 messages")).toBeVisible();
    await assertNoTesterPlaneLeaks(page, capturedPayloads);

    await workspaceNav.getByRole("link", { name: "Approvals", exact: true }).click();
    await expect(page).toHaveURL(/\/approvals/);
    await expect(
      page.getByRole("heading", { name: "Approvals" }),
    ).toBeVisible();
    await assertNoTesterPlaneLeaks(page, capturedPayloads);
  });
});
