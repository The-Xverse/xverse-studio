import { test, expect, type Browser, type BrowserContext, type Locator, type Page } from "@playwright/test";
import { spawn, type ChildProcess } from "node:child_process";
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import net from "node:net";
import path from "node:path";

/*
 * STV-T009 browser evidence probe (retained with the evidence, not a product regression test: the
 * implementation allowlist assigns no e2e file to STV-T009). One real native launcher enrolls the
 * operator-selected Renode root and qualified bundle (`m2r1-none` by default); the browser applies the
 * enrolled build, starts the reference run, then uses the existing Results view "Rerun frozen inputs"
 * control. The rerun is a new native run with its own snapshot lineage; the original stays unchanged.
 * Inputs: STUDIO_RTL_RENODE_ROOT (or RENODE_ROOT), STUDIO_RTL_REFERENCE_BUNDLE / STUDIO_RTL_TRUST_RECORD
 * (default: $PLATFORM_WT/build/rtl-verification/bundles/m2r1-none and its .trust-candidate.json).
 * Run from the Studio worktree root after `npm run build`. Helpers are copied from
 * tests/e2e/hardware-verification.spec.ts (STV-T005), unchanged in behavior.
 */
const BUNDLES = process.env.PLATFORM_WT ? path.join(process.env.PLATFORM_WT, "build/rtl-verification/bundles") : "";
const RTL_INPUTS = {
  renodeRoot: process.env.STUDIO_RTL_RENODE_ROOT || process.env.RENODE_ROOT || "",
  bundle: process.env.STUDIO_RTL_REFERENCE_BUNDLE || (BUNDLES && path.join(BUNDLES, "m2r1-none")),
  trustRecord:
    process.env.STUDIO_RTL_TRUST_RECORD || (BUNDLES && path.join(BUNDLES, "m2r1-none.trust-candidate.json")),
};
const CONFIGURED = Object.values(RTL_INPUTS).every(Boolean);
const STUDIO = process.cwd();

test.describe.configure({ mode: "serial" });
let host: { origin: string; child: ChildProcess; storageState: any } | undefined;

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const port = (server.address() as net.AddressInfo).port;
      server.close(() => resolve(port));
    });
  });
}
async function launch(data: string) {
  const python = process.env.STUDIO_TEST_PYTHON || path.join(STUDIO, ".venv/bin/python");
  const port = await freePort(),
    origin = `http://127.0.0.1:${port}`;
  const child = spawn(
    python,
    ["-I", "-m", "xverse_studio.host.launcher", "--data-dir", data, "--port", String(port),
     "--static-dir", path.join(STUDIO, "apps/studio-web/dist"), "--renode-root", RTL_INPUTS.renodeRoot,
     "--rtl-reference-bundle", RTL_INPUTS.bundle, "--rtl-trust-record", RTL_INPUTS.trustRecord],
    { stdio: ["ignore", "pipe", "pipe"] },
  );
  let tail = "";
  const keep = (chunk: unknown) => {
    tail = (tail + String(chunk)).slice(-4000);
  };
  child.stdout.on("data", keep);
  child.stderr.on("data", keep);
  const deadline = Date.now() + 60000;
  for (;;) {
    if (child.exitCode !== null) throw Error(`Studio launcher exited ${child.exitCode}: ${tail}`);
    try {
      if ((await fetch(origin + "/api/v1/session")).status === 401) break;
    } catch {
      /* Not listening yet. */
    }
    if (Date.now() > deadline) {
      child.kill("SIGTERM");
      throw Error(`Studio launcher readiness timed out: ${tail}`);
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  return { origin, child };
}
async function shutdown(child: ChildProcess) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  child.kill("SIGTERM");
  await new Promise<void>((resolve) => {
    const timer = setTimeout(() => child.kill("SIGKILL"), 15000);
    child.once("exit", () => {
      clearTimeout(timer);
      resolve();
    });
  });
}
async function signIn(browser: Browser, origin: string, data: string) {
  const bootstrap = JSON.parse(readFileSync(path.join(data, "bootstrap.json"), "utf8"));
  const context = await browser.newContext({ baseURL: origin });
  const response = await context.request.post(origin + "/api/v1/session", {
    headers: { Origin: origin },
    data: { bootstrapToken: bootstrap.bootstrapToken },
  });
  expect(response.status()).toBe(200);
  const state = await context.storageState();
  await context.close();
  return state;
}

test.beforeAll(async ({ browser }, info) => {
  test.skip(!CONFIGURED, "Real RTL enrollment inputs are not configured; this probe stays NOT_RUN.");
  expect(existsSync(path.join(STUDIO, "apps/studio-web/dist/index.html")), "npm run build first").toBe(true);
  const data = info.outputPath("rtl-host.private");
  mkdirSync(data, { recursive: true, mode: 0o700 });
  const { origin, child } = await launch(data);
  host = { origin, child, storageState: await signIn(browser, origin, data) };
});
test.afterAll(async () => {
  if (host) await shutdown(host.child);
});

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
async function api(page: Page, route: string) {
  const response = await page.request.get("/api/v1" + route);
  expect(response.status(), route).toBe(200);
  return response.json();
}
async function settled(page: Page, runId: string) {
  await expect
    .poll(async () => (await api(page, "/runs/" + encodeURIComponent(runId))).state, { timeout: 90000 })
    .toMatch(/^(stopped|failed|unknown)$/);
  return api(page, "/runs/" + encodeURIComponent(runId));
}

test("hardware run reruns its frozen inputs from the Results view as a new native run", async ({ browser }) => {
  const context: BrowserContext = await browser.newContext({
    baseURL: host!.origin,
    storageState: host!.storageState,
    viewport: { width: 1440, height: 1000 },
  });
  try {
    const page = await context.newPage();
    await page.goto("/");
    await expect(page.getByRole("button", { name: "X-Verse Studio home", exact: true })).toBeVisible();
    const descriptor = (await api(page, "/providers")).items.find((p: any) => p.providerId === "renode.verilator");
    expect(descriptor.rerunContract).toMatchObject({ contractVersion: "1.0", physicalEffects: false,
      admissionPolicy: "current-full-preflight", sourceVersions: ["0.1.0"] });
    // Apply the one enrolled tuple through the existing hardware panel, preflight and start.
    const before = await page.evaluate(() => localStorage.getItem("studio.projectId"));
    await page.getByRole("button", { name: "X-Verse Studio home", exact: true }).click();
    await page.locator(".example-card", { hasText: "M55 + RTL reference" }).click();
    await expect.poll(() => page.evaluate(() => localStorage.getItem("studio.projectId"))).not.toBe(before);
    const projectId = (await page.evaluate(() => localStorage.getItem("studio.projectId")))!;
    await page.getByRole("tab", { name: /Deployment/ }).click();
    const panel = page.getByRole("region", { name: /Hardware verification · M55/ });
    await expect(panel.getByText("Read-only: fixed by the admitted reference profile.").first()).toBeVisible({ timeout: 30000 });
    const radio = panel.getByRole("radio");
    await expect(radio).toHaveCount(1);
    await radio.focus();
    await radio.press("Space");
    await panel.getByLabel("Reference case").selectOption("poll-and-irq");
    await keyboardActivate(page, panel.getByRole("button", { name: "Apply enrolled build", exact: true }));
    await expect(panel.getByText(/Enrolled build applied\./)).toBeVisible({ timeout: 30000 });
    await expect
      .poll(() => page.evaluate((id) => localStorage.getItem("studio.selection." + id) || "", projectId), { timeout: 30000 })
      .toContain("deploymentRef");
    await keyboardActivate(page, page.getByRole("button", { name: "Preflight & run", exact: true }).first());
    const dialog = page.getByRole("dialog", { name: "Execution preflight" });
    await expect(dialog.getByRole("heading", { name: /Admission decision: ready/ })).toBeVisible({ timeout: 30000 });
    const startButton = dialog.getByRole("button", { name: "Start frozen snapshot" });
    await startButton.focus();
    await page.keyboard.press("Enter");
    const key = "studio.lastRun." + projectId;
    await expect.poll(() => page.evaluate((k) => localStorage.getItem(k), key), { timeout: 30000 }).toBeTruthy();
    const sourceId = (await page.evaluate((k) => localStorage.getItem(k), key))!;
    const source = await settled(page, sourceId);
    expect(source.state).toBe("stopped");
    const sourceResult = await api(page, `/runs/${encodeURIComponent(sourceId)}/hardware-result`);
    expect([sourceResult.firmwareVerdict, sourceResult.caseAssessment]).toEqual(["pass", "pass"]);

    // The existing Results control is enabled for this hardware run and creates a fresh run.
    await page.getByRole("tab", { name: "Results", exact: false }).click();
    const rerunButton = page.getByRole("button", { name: "Rerun frozen inputs", exact: true });
    await expect(rerunButton).toBeEnabled({ timeout: 30000 });
    await keyboardActivate(page, rerunButton);
    await expect.poll(() => page.evaluate((k) => localStorage.getItem(k), key), { timeout: 60000 }).not.toBe(sourceId);
    const rerunId = (await page.evaluate((k) => localStorage.getItem(k), key))!;
    const rerun = await settled(page, rerunId);
    expect(rerun.state).toBe("stopped");
    const [child, original] = await Promise.all([
      api(page, `/runs/${encodeURIComponent(rerunId)}/snapshot`),
      api(page, `/runs/${encodeURIComponent(sourceId)}/snapshot`),
    ]);
    expect(child.snapshot.snapshotId).not.toBe(original.snapshot.snapshotId);
    expect([child.snapshot.sourceRunId, child.snapshot.parentSnapshotId, child.snapshot.sourceSnapshotDigest]).toEqual(
      [sourceId, original.snapshot.snapshotId, original.snapshot.snapshotDigest]);
    expect(child.snapshot.planDigest).toBe(original.snapshot.planDigest);
    expect(child.snapshot.semanticDigest).toBe(original.snapshot.semanticDigest);
    const rerunResult = await api(page, `/runs/${encodeURIComponent(rerunId)}/hardware-result`);
    expect([rerunResult.runId, rerunResult.firmwareVerdict, rerunResult.caseAssessment]).toEqual([rerunId, "pass", "pass"]);
    expect(rerunResult.capture.data.captureNonce).not.toBe(sourceResult.capture.data.captureNonce);
    const results = page.getByRole("region", { name: "Hardware verification result" });
    for (const item of rerunResult.sources) await expect(results.getByText(item.sourceId, { exact: true })).toBeVisible();
    // The original retained result is unchanged by the rerun.
    expect(await api(page, `/runs/${encodeURIComponent(sourceId)}/hardware-result`)).toEqual(sourceResult);
    console.log(`probe: source ${sourceId} rerun ${rerunId} (both native, stopped, case pass)`);
  } finally {
    await context.close();
  }
});
