import { expect, test } from "@playwright/test";

test("main mock-mode journey: add chatbot, make test set, run, evaluate, gate, report", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Runs" })).toBeVisible();

  // 1. Add a chatbot and test its connection
  await page.getByRole("button", { name: "Apps", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Apps & Connections" })
  ).toBeVisible();
  await page.getByLabel("App name").fill("E2E Demo Bot");
  await page.getByLabel("Endpoint URL").fill("http://127.0.0.1:8001/chat");
  await page.getByLabel("Key variable name").fill("MOCK_APP_TEST_KEY");
  await page.getByRole("button", { name: "Add app" }).click();
  await expect(page.getByText(/E2E Demo Bot/i).first()).toBeVisible();
  await page.getByRole("button", { name: "Save and test" }).click();
  await expect(page.getByTestId("connection-test-result")).toBeVisible();

  // 2. Make a test set (templates only — no AI call)
  await page
    .getByRole("button", { name: "Generate suite", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Generate Suite" })
  ).toBeVisible();
  const seedBox = page.getByLabel(/Seed file text/i);
  if (await seedBox.isVisible().catch(() => false)) {
    await seedBox.fill(
      "# Facts\n- Refunds are accepted within 30 days. Key: 30 days\n"
    );
  }
  await page.getByRole("button", { name: "Generate suite" }).last().click();
  await expect(page.getByTestId("gen-working").or(page.getByText(/done|status/i).first())).toBeVisible();

  // 3. Open a run, evaluate it, and read the Quality report
  await page.getByRole("button", { name: "Runs", exact: true }).click();
  await page.getByRole("button", { name: "run-001" }).click();
  await expect(page.getByRole("heading", { name: /run-001/i })).toBeVisible();
  await page.getByRole("button", { name: "Evaluate" }).click();
  await expect(
    page.getByRole("button", { name: /Quality report/i })
  ).toBeVisible();
  await page.getByRole("button", { name: /Quality report/i }).click();
  await expect(page.getByTestId("report-reading-guide")).toBeVisible();
  await expect(page.getByTestId("report-headline")).toBeVisible();

  // 4. Run the release gate on two runs of the same suite
  await page.getByRole("button", { name: "Gate", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Release Gate" })
  ).toBeVisible();
  const baseSelect = page.getByLabel("Baseline run");
  const candSelect = page.getByLabel("Candidate run");
  const baseVal = await baseSelect.locator("option").nth(1).getAttribute("value");
  expect(baseVal).toBeTruthy();
  await baseSelect.selectOption(baseVal!);
  const candVal = await candSelect.locator("option").nth(1).getAttribute("value");
  expect(candVal).toBeTruthy();
  await candSelect.selectOption(candVal!);
  await page.getByRole("button", { name: "Run gate" }).click();
  await expect(page.getByTestId("gate-next-step")).toBeVisible();
});
