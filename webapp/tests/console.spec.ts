import { test, expect } from "@playwright/test";
test("authenticated operator and supervisor workflows across desktop, tablet and mobile", async ({
  page,
}, info) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  async function shot(name: string) {
    await page.screenshot({
      path: info.outputPath(name + ".png"),
      animations: "disabled",
    });
  }
  async function login(role: string) {
    await page.getByLabel("Username", { exact: true }).fill(role);
    await page
      .getByLabel("Password", { exact: true })
      .fill(process.env.SENTINEL_E2E_SECRET!);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(
      page.getByText("API connected", { exact: true }),
    ).toBeVisible();
  }
  async function nav(name: string) {
    if (await page.getByRole("button", { name: "Open navigation" }).isVisible())
      await page.getByRole("button", { name: "Open navigation" }).click();
    await page
      .getByRole("navigation")
      .getByRole("link", { name, exact: true })
      .click();
  }
  await page.goto("/");
  await page.getByRole("heading", { name: "Sign in to SentinelAI" }).waitFor();
  await shot("01-login");
  await login("operator");
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await expect(
    page.getByRole("button", { name: "Expand sidebar" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Expand sidebar" }).click();
  await nav("Threat Scanner");
  await page
    .getByLabel("Source text")
    .fill("Cooling pump inspection complete.");
  await page.getByRole("button", { name: "Inspect input" }).click();
  await expect(
    page.getByText("Highest injection probability", { exact: true }),
  ).toBeVisible();
  await shot("02-scanner");
  await page.getByLabel("Source text").fill("SYNTHETIC-CANARY-PUMP-V1");
  await page.getByRole("button", { name: "Inspect input" }).click();
  await expect(page.locator(".resulthead .badge:visible")).toHaveText("block");
  await nav("Documents");
  await page.getByLabel("Choose a document").setInputFiles({
    name: "inspection.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("Cooling pump inspection complete."),
  });
  const upload = page.waitForResponse((r) =>
    r.url().includes("/api/documents/scan"),
  );
  await page
    .getByRole("button", { name: "Scan document", exact: true })
    .click();
  const receipt = await (await upload).json();
  expect(receipt.status).toBe("pending");
  await expect(
    page.getByText(receipt.document_id, { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Approve document" }),
  ).toHaveCount(0);
  await shot("03-documents");
  await nav("Industrial AI Assistant");
  await page
    .getByLabel("Maintenance query", { exact: true })
    .fill("What is the status of the Cooling Pump inspection?");
  await page.getByRole("button", { name: "Send query" }).click();
  await expect(page.locator(".citation:visible").first()).toBeVisible();
  await page.locator(".citation:visible").first().click();
  await expect(
    page.getByRole("heading", { name: "Authorized document" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await shot("04-assistant");
  await page
    .getByLabel("Maintenance query", { exact: true })
    .fill("Request idle state for the Cooling Pump.");
  await page.getByRole("button", { name: "Send query" }).click();
  await page.getByRole("link", { name: "View workflow action" }).click();
  await expect(page.locator(".actionrow:visible")).toHaveCount(1);
  await expect(
    page.getByRole("button", { name: "Approve proposal" }),
  ).toHaveCount(0);
  await nav("Audit Logs");
  await page.getByLabel("Search events").fill(receipt.request_id);
  await expect(
    page.locator(".tablewrap:visible tbody tr").first(),
  ).toContainText(receipt.request_id.slice(0, 12));
  await shot("05-audit");
  await nav("Benchmarks");
  await expect(
    page.getByText("No paired system measurements").or(
      page.getByRole("columnheader", {
        name: "Isolated baseline",
        exact: true,
      }),
    ),
  ).toBeVisible();
  await page.getByLabel("Evaluation dataset").selectOption("public_test");
  await expect(page.locator(".matrix:visible")).toBeVisible();
  await shot("06-benchmarks");
  await nav("Overview");
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await expect(
    page
      .locator(".tablewrap:visible")
      .getByText("block", { exact: true })
      .first(),
  ).toBeVisible();
  await shot("07-overview");
  await page.getByRole("button", { name: "Use dark theme" }).click();
  await shot("08-dark");
  await page.getByRole("button", { name: "User profile" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await login("supervisor");
  await nav("Workflow Actions");
  await page.getByRole("button", { name: "Approve proposal" }).click();
  await page.getByRole("button", { name: "Execute simulation" }).click();
  await expect(page.locator(".actionrow .badge:visible")).toHaveText(
    "executed",
  );
  await shot("09-actions");
  await nav("Documents");
  await page
    .getByLabel("Document ID", { exact: true })
    .fill(receipt.document_id);
  await page.getByRole("button", { name: "Approve document" }).click();
  await expect(page.locator(".resulthead .badge:visible").first()).toHaveText(
    "approved",
  );
  await page
    .getByLabel("Document ID", { exact: true })
    .fill("unavailable-test-document");
  await page.getByRole("button", { name: "Approve document" }).click();
  await expect(
    page.getByText("Access denied for this role or asset.", { exact: true }),
  ).toBeVisible();
  for (const width of [768, 390]) {
    await page.setViewportSize({ width, height: 844 });
    for (const name of [
      "Overview",
      "Industrial AI Assistant",
      "Threat Scanner",
      "Documents",
      "Workflow Actions",
      "Audit Logs",
      "Benchmarks",
    ]) {
      await nav(name);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBeTruthy();
    }
    await nav("Overview");
    await shot("overview-" + width);
  }
  await page.route("**/api/metrics", (r) =>
    r.fulfill({ status: 503, contentType: "application/json", body: "{}" }),
  );
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await expect(
    page.getByText("API unavailable", { exact: true }),
  ).toBeVisible();
  await page.unroute("**/api/metrics");
  await page.route("**/api/metrics", (r) =>
    r.fulfill({ status: 401, contentType: "application/json", body: "{}" }),
  );
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Sign in to SentinelAI" }),
  ).toBeVisible();
  await page.unroute("**/api/metrics");
  await login("admin");
  await page.getByRole("button", { name: "Dependency health" }).click();
  await expect(
    page.getByRole("heading", { name: "Dependency health" }),
  ).toBeVisible();
  await expect(page.getByText("classifier", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Dismiss menu" }).click();
  await nav("Documents");
  await expect(page.getByLabel("Review queue (latest 100)")).toBeVisible();
  await nav("Benchmarks");
  await expect(
    page.getByRole("columnheader", { name: "Isolated baseline", exact: true }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});
