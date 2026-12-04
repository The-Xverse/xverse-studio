import { test, expect, type Browser, type Locator, type Page } from "@playwright/test";
import { writeFileSync, mkdirSync } from "node:fs";
import path from "node:path";

/*
 * DX-T009 live browser procedures (driven by live.py): L-01 runs both formal reference cases from the browser on the
 * fresh data root R_F served by `xverse-studio-dx` (formal flags + dev flags + --local-client); L-12 shows both developer
 * runs in Studio and captures the developer panel at 1024 and 1440 px, light and dark, for the separate visual review.
 * The helpers follow the unchanged tests/e2e/hardware-verification.spec.ts.
 */
const ORIGIN = process.env.DX_T009_ORIGIN || "";
const OUT = process.env.DX_T009_OUT || ".";

async function signedIn(browser: Browser, extra: Record<string, unknown> = {}) {
  // The storage state holds the session live.py obtained through Studio's bootstrap login right after the launch.
  const context = await browser.newContext({ baseURL: ORIGIN, storageState: process.env.DX_T009_STATE, ...extra });
  expect((await context.request.get(ORIGIN + "/api/v1/session")).status()).toBe(200);
  return context;
}
async function keyboardActivate(page: Page, target: Locator, key = "Enter") {
  await expect(target).toBeVisible();
  await expect(target).toBeEnabled();
  for (let index = 0; index < 400; index++) {
    if (await target.evaluate((node) => node === document.activeElement)) break;
    await page.keyboard.press("Tab");
  }
  await expect(target).toBeFocused();
  await page.keyboard.press(key);
}
async function createReference(page: Page) {
  const before = await page.evaluate(() => localStorage.getItem("studio.projectId"));
  await page.getByRole("button", { name: "X-Verse Studio home", exact: true }).click();
  await page.locator(".example-card", { hasText: "M55 + RTL reference" }).click();
  await expect.poll(() => page.evaluate(() => localStorage.getItem("studio.projectId"))).not.toBe(before);
  const projectId = (await page.evaluate(() => localStorage.getItem("studio.projectId")))!;
  await page.getByRole("tab", { name: /Deployment/ }).click();
  const panel = page.getByRole("region", { name: /Hardware verification · M55/ });
  await expect(panel.getByText("Read-only: fixed by the admitted reference profile.").first()).toBeVisible({ timeout: 30000 });
  return { projectId, panel };
}
async function runOf(page: Page, runId: string) {
  const response = await page.request.get(`/api/v1/runs/${encodeURIComponent(runId)}`);
  expect(response.status()).toBe(200);
  return response.json();
}
async function formalCase(page: Page, caseId: "poll-and-irq" | "irq-disconnected") {
  const { projectId, panel } = await createReference(page);
  const radio = panel.getByRole("radio");
  await expect(radio).toHaveCount(1);
  await radio.focus();
  await radio.press("Space");
  await panel.getByLabel("Reference case").selectOption(caseId);
  await keyboardActivate(page, panel.getByRole("button", { name: "Apply enrolled build", exact: true }));
  await expect(panel.getByText(/Enrolled build applied\./)).toBeVisible({ timeout: 30000 });
  await expect.poll(() => page.evaluate((id) => localStorage.getItem("studio.selection." + id) || "", projectId), { timeout: 30000 }).toContain("deploymentRef");
  await keyboardActivate(page, page.getByRole("button", { name: "Preflight & run", exact: true }).first());
  const dialog = page.getByRole("dialog", { name: "Execution preflight" });
  await expect(dialog.getByRole("heading", { name: /Admission decision: ready/ })).toBeVisible({ timeout: 30000 });
  const start = dialog.getByRole("button", { name: "Start frozen snapshot" });
  await start.focus();
  await page.keyboard.press("Enter");
  await expect.poll(() => page.evaluate((id) => localStorage.getItem("studio.lastRun." + id), projectId), { timeout: 30000 }).toBeTruthy();
  const runId = (await page.evaluate((id) => localStorage.getItem("studio.lastRun." + id), projectId))!;
  await expect.poll(async () => (await runOf(page, runId)).state, { timeout: 120000 }).toMatch(/^(completed|failed|cancelled|stopped|unknown)$/);
  const result = await (await page.request.get(`/api/v1/runs/${encodeURIComponent(runId)}/hardware-result`)).json();
  const raw = result.capture.data.snapshots[1].raw;
  await page.addStyleTag({ content: ".skip-link{display:none !important}" }); // VR3-01 (capture only)
  await page.screenshot({ path: path.join(OUT, `l01-${caseId}.png`), fullPage: true });
  return { projectId, runId, firmwareVerdict: result.firmwareVerdict, caseAssessment: result.caseAssessment, cleanup: result.execution.cleanup, words: [raw.verdictWord, raw.irqCount, raw.mailboxResult, raw.stage] };
}

test("L-01 both formal cases from the browser on R_F", async ({ browser }) => {
  const context = await signedIn(browser);
  try {
    const page = await context.newPage();
    await page.goto("/");
    await expect(page.getByRole("button", { name: "X-Verse Studio home", exact: true })).toBeVisible();
    const report: Record<string, unknown> = {};
    for (const caseId of ["poll-and-irq", "irq-disconnected"] as const) {
      const outcome = await formalCase(page, caseId);
      report[caseId] = { firmwareVerdict: outcome.firmwareVerdict, caseAssessment: outcome.caseAssessment, cleanup: outcome.cleanup, words: outcome.words };
      (report[caseId] as Record<string, unknown>).runId = outcome.runId;
      (report[caseId] as Record<string, unknown>).projectId = outcome.projectId;
    }
    writeFileSync(path.join(OUT, "l01-browser.json"), JSON.stringify(report, null, 2) + "\n");
  } finally {
    await context.close();
  }
});

test("L-12 both developer runs visible in Studio; panel screenshots", async ({ browser }) => {
  const projectId = process.env.DX_T009_PROJECT || "";
  const runs: string[] = JSON.parse(process.env.DX_T009_RUNS || "[]");
  mkdirSync(path.join(OUT, "screenshots"), { recursive: true });
  // DX-T009 r1: no dark variants (Studio has no dark theme; the DX-T009 light and dark captures were identical).
  for (const width of [1024, 1440])
    for (const scheme of ["light"] as const) {
      const context = await signedIn(browser, { viewport: { width, height: 1100 }, colorScheme: scheme });
      try {
        const page = await context.newPage();
        await page.goto(`/?project=${encodeURIComponent(projectId)}&run=${encodeURIComponent(runs[1])}`);
        const panel = page.getByRole("region", { name: /Developer session · M55 \+ APB3 virtual HDK/ });
        await expect(panel).toBeVisible({ timeout: 30000 });
        for (const runId of runs) await expect(panel.getByRole("row").filter({ hasText: runId })).toBeVisible();
        await expect(panel.locator('[data-fact="session.observation.stage"]')).toHaveText("8");
        // Visual re-review VR3-01: the fixed skip link must not overprint the captures (the test's style only).
        await page.addStyleTag({ content: ".skip-link{display:none !important}" });
        await panel.screenshot({ path: path.join(OUT, "screenshots", `developer-panel-completed-runs-${width}.png`) });
        await page.screenshot({ path: path.join(OUT, "screenshots", `page-completed-runs-${width}.png`), fullPage: true });
      } finally {
        await context.close();
      }
    }
});
