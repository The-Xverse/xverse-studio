import { test, expect, type Browser, type BrowserContext, type Locator, type Page } from "@playwright/test";
import { spawn, type ChildProcess } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import net from "node:net";
import path from "node:path";

/*
 * STV-T008 actual browser workflow for inert external import and typed functional comparison
 * (platform 024 design §10 M2; RV-AC19, RV-AC21 and the RV-AC15 clock-display clause).
 *
 * Evidence classes:
 * - NATIVE: real launcher enrollment of the operator-selected Renode root, qualified reference bundle
 *   and trust record; each native run is the actual Renode apphost + Verilator RTL model started
 *   through the existing browser preflight/Start controls.
 * - SYNTHETIC EXTERNAL: every imported report and original file below is a hand-built, explicitly
 *   user-normalized synthetic fixture. Nothing was produced by Palladium or another simulator; these
 *   cases prove parser/comparison/presentation behavior only, never vendor authenticity or equivalence.
 * Inputs come from the environment only (as in hardware-verification.spec.ts):
 *   STUDIO_RTL_RENODE_ROOT (or RENODE_ROOT), STUDIO_RTL_REFERENCE_BUNDLE (or RTL_BUNDLE),
 *   STUDIO_RTL_TRUST_RECORD (or RTL_TRUST_CANDIDATE); optional STUDIO_TEST_PYTHON.
 */
const RTL_INPUTS = {
  renodeRoot: process.env.STUDIO_RTL_RENODE_ROOT || process.env.RENODE_ROOT || "",
  bundle: process.env.STUDIO_RTL_REFERENCE_BUNDLE || process.env.RTL_BUNDLE || "",
  trustRecord: process.env.STUDIO_RTL_TRUST_RECORD || process.env.RTL_TRUST_CANDIDATE || "",
};
const CONFIGURED = Object.values(RTL_INPUTS).every(Boolean);
const PROVIDER = "renode.verilator";
const ORACLE = {
  "poll-and-irq": { verdictWord: 0x600d600d, irqCount: 1, mailboxResult: 0x23456789, stage: 8, ipStatus: 2, ipResult: 0x23456789, pending: 0 },
  "irq-disconnected": { verdictWord: 0xbad00008, irqCount: 0, mailboxResult: 1, stage: 6, ipStatus: 2, ipResult: 0x23456789, pending: 1 },
} as const;
type CaseId = keyof typeof ORACLE;
type Words = Record<keyof (typeof ORACLE)["poll-and-irq"], number>;
type Host = { origin: string; data: string; child: ChildProcess; storageState: Awaited<ReturnType<BrowserContext["storageState"]>> };

test.describe.configure({ mode: "serial" });
test.setTimeout(300000);
let host: Host | undefined;
const runs: Partial<Record<CaseId, { projectId: string; runId: string; result: any }>> = {};

// ---------------------------------------------------------------- real native host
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
  const python = process.env.STUDIO_TEST_PYTHON || path.resolve(".venv/bin/python"),
    port = await freePort(),
    origin = `http://127.0.0.1:${port}`;
  const child = spawn(
    python,
    ["-I", "-m", "xverse_studio.host.launcher", "--data-dir", data, "--port", String(port), "--static-dir",
      path.resolve("apps/studio-web/dist"), "--renode-root", RTL_INPUTS.renodeRoot, "--rtl-reference-bundle",
      RTL_INPUTS.bundle, "--rtl-trust-record", RTL_INPUTS.trustRecord],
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
test.beforeAll(async ({ browser }, info) => {
  test.skip(!CONFIGURED, "Real RTL enrollment inputs are not configured; this browser journey stays NOT_RUN.");
  expect(existsSync(path.resolve("apps/studio-web/dist/index.html")), "Build the frontend first (npm run build).").toBe(true);
  const data = info.outputPath("rtl-comparison-host.private");
  mkdirSync(data, { recursive: true, mode: 0o700 });
  const { origin, child } = await launch(data);
  const bootstrap = JSON.parse(readFileSync(path.join(data, "bootstrap.json"), "utf8"));
  const context = await browser.newContext({ baseURL: origin });
  const response = await context.request.post(origin + "/api/v1/session", {
    headers: { Origin: origin },
    data: { bootstrapToken: bootstrap.bootstrapToken },
  });
  expect(response.status()).toBe(200);
  const storageState = await context.storageState();
  const capabilities = await (await context.request.get("/api/v1/capabilities")).json();
  await context.close();
  const descriptor = capabilities.providers.find((provider: any) => provider.providerId === PROVIDER);
  expect(descriptor?.available, "renode.verilator must be enrolled from the supplied inputs").toBe(true);
  host = { origin, data, child, storageState };
});
test.afterAll(async () => {
  if (host) await shutdown(host.child);
});

// ---------------------------------------------------------------- browser helpers
async function workspace(browser: Browser) {
  const context = await browser.newContext({ baseURL: host!.origin, storageState: host!.storageState, viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  await page.goto("/");
  await expect(page.getByRole("button", { name: "X-Verse Studio home", exact: true })).toBeVisible();
  return { context, page };
}
async function keyboardActivate(page: Page, target: Locator, key = "Enter") {
  await expect(target).toBeVisible();
  await expect(target).toBeEnabled();
  for (let index = 0; index < 600; index++) {
    if (await target.evaluate((node) => node === document.activeElement)) break;
    await page.keyboard.press("Tab");
  }
  await expect(target).toBeFocused();
  await page.keyboard.press(key);
}
async function startNative(page: Page, caseId: CaseId) {
  const before = await page.evaluate(() => localStorage.getItem("studio.projectId"));
  await page.getByRole("button", { name: "X-Verse Studio home", exact: true }).click();
  await page.locator(".example-card", { hasText: "M55 + RTL reference" }).click();
  await expect.poll(() => page.evaluate(() => localStorage.getItem("studio.projectId"))).not.toBe(before);
  const projectId = (await page.evaluate(() => localStorage.getItem("studio.projectId")))!;
  await page.getByRole("tab", { name: /Deployment/ }).click();
  const panel = page.getByRole("region", { name: /Hardware verification · M55/ });
  await expect(panel.getByText("Read-only: fixed by the admitted reference profile.").first()).toBeVisible({ timeout: 30000 });
  const radio = panel.getByRole("radio");
  await radio.focus();
  await radio.press("Space");
  await panel.getByLabel("Reference case").selectOption(caseId);
  await keyboardActivate(page, panel.getByRole("button", { name: "Apply enrolled build", exact: true }));
  await expect(panel.getByText(/Enrolled build applied\./)).toBeVisible({ timeout: 30000 });
  await expect
    .poll(() => page.evaluate((id) => localStorage.getItem("studio.selection." + id) || "", projectId), { timeout: 30000 })
    .toContain("deploymentRef");
  await keyboardActivate(page, page.getByRole("button", { name: "Preflight & run", exact: true }).first());
  const dialog = page.getByRole("dialog", { name: "Execution preflight" });
  await expect(dialog.getByRole("heading", { name: /Admission decision: ready/ })).toBeVisible({ timeout: 30000 });
  const start = dialog.getByRole("button", { name: "Start frozen snapshot" });
  await start.focus();
  await page.keyboard.press("Enter");
  await expect.poll(() => page.evaluate((id) => localStorage.getItem("studio.lastRun." + id), projectId), { timeout: 30000 }).toBeTruthy();
  const runId = (await page.evaluate((id) => localStorage.getItem("studio.lastRun." + id), projectId))!;
  await expect
    .poll(async () => (await (await page.request.get(`/api/v1/runs/${encodeURIComponent(runId)}`)).json()).state, { timeout: 90000 })
    .toMatch(/^(completed|failed|cancelled|stopped|unknown)$/);
  const response = await page.request.get(`/api/v1/runs/${encodeURIComponent(runId)}/hardware-result`);
  expect(response.status()).toBe(200);
  const result = await response.json();
  // The native side is the actual RTL observation of the fixed reference oracle.
  expect(result.capture.data.snapshots.map((s: any) => s.raw)).toEqual([ORACLE[caseId], ORACLE[caseId]]);
  runs[caseId] = { projectId, runId, result };
  return runs[caseId]!;
}
async function openCompare(page: Page, projectId: string, runId: string) {
  await page.evaluate(([project, run]) => {
    localStorage.setItem("studio.projectId", project);
    localStorage.setItem("studio.lastRun." + project, run);
  }, [projectId, runId]);
  await page.goto("/");
  await page.getByRole("tab", { name: /Results/ }).click();
  await page.getByRole("tab", { name: "Compare", exact: true }).click();
  const panel = page.getByRole("region", { name: "External hardware evidence and functional comparison" });
  await expect(panel).toBeVisible({ timeout: 30000 });
  return panel;
}
function sha256(bytes: Buffer | string) {
  return "sha256:" + createHash("sha256").update(bytes).digest("hex");
}
function verdict(word: number) {
  if (word === 0x600d600d) return "pass";
  return (word & 0xfff00000) >>> 0 === 0xbad00000 ? "fail" : "unknown";
}
/** SYNTHETIC EXTERNAL normalized report asserting the native identities unless overridden. */
function syntheticReport(result: any, caseId: CaseId, raw: Buffer, words: Words = { ...ORACLE[caseId] }, clock: any = null, identity: Record<string, string> = {}) {
  const phases = ["after-run", "after-settle"].map((phase) => ({
    caseId,
    phase,
    raw: words,
    firmwareVerdict: verdict(words.verdictWord),
    completeness: "complete",
    clock,
    unknowns: [],
  }));
  return {
    schemaVersion: "xverse.external-hardware-result/1.0",
    producer: "palladium",
    toolVersion: "synthetic-fixture-1",
    originalName: `synthetic-${caseId}.log`,
    rawSha256: sha256(raw),
    normalization: { kind: "user-supplied", version: "1.0", description: "SYNTHETIC browser fixture; not produced by any simulator." },
    firmwareDigest: result.firmwareDigest,
    rtlSourceDigest: result.rtlSourceDigest,
    functionalConfigDigest: result.functionalConfigDigest,
    contractRef: "urn:xverse:verification:m55-apb3-reference:v1",
    caseId,
    cases: phases,
    ...identity,
  };
}
async function importThroughPanel(page: Page, panel: Locator, raw: Buffer, report: unknown, name = "synthetic-original.log") {
  await panel.getByLabel("Original external file").setInputFiles({ name, mimeType: "application/octet-stream", buffer: raw });
  await expect(panel.getByText(sha256(raw))).toBeVisible();
  await panel.getByLabel("Normalized report JSON").fill(JSON.stringify(report, null, 2));
  const posted = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/v1/hardware-evidence/imports"));
  await keyboardActivate(page, panel.getByRole("button", { name: "Import external evidence", exact: true }));
  return posted;
}
async function compareThroughPanel(page: Page, panel: Locator) {
  const posted = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/v1/hardware-comparisons"));
  await keyboardActivate(page, panel.getByRole("button", { name: "Compare selected fields", exact: true }));
  const response = await posted;
  expect(response.status()).toBe(201);
  return { view: await response.json(), result: panel.getByRole("region", { name: "Hardware comparison result" }) };
}

// ---------------------------------------------------------------- cases
test("NATIVE positive run vs SYNTHETIC EXTERNAL import: original bytes, user-normalized provenance, equal then changed-source current integrity", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const native = await startNative(page, "poll-and-irq");
    const panel = await openCompare(page, native.projectId, native.runId);
    await expect(panel.getByText("Imported, user-normalized evidence").first()).toBeVisible();
    await expect(panel.getByText("run case").first()).toBeVisible();
    const raw = Buffer.from("SYNTHETIC external log for the browser journey; never executed.\n#!/bin/sh\nreboot\n");
    const clock = { domain: "external-emulator-cycles", unit: "cycle", value: "340282366920938463463374607431768211457" };
    const posted = await importThroughPanel(page, panel, raw, syntheticReport(native.result, "poll-and-irq", raw, undefined, clock));
    expect(posted.status()).toBe(201);
    const imported = await posted.json();
    // Original bytes retained exactly under fixed private names; the supplied basename is display only.
    const bundleDir = path.join(host!.data, "hardware-evidence-imports", imported.record.bundleId);
    expect(readFileSync(path.join(bundleDir, "raw.bin")).equals(raw)).toBe(true);
    expect(imported.record.rawDigest).toBe(sha256(raw));
    const details = panel.getByRole("region", { name: "Selected external import" });
    await expect(details.getByRole("heading", { name: /Imported, user-normalized evidence/ })).toBeFocused();
    await expect(details.getByText("Producer (asserted, not attested)")).toBeVisible();
    await expect(details.getByText("Producer authenticity: not-attested")).toBeVisible();
    await expect(details.getByText("Execution allowed: no")).toBeVisible();
    await expect(details.getByText("Normalization authority: user-supplied")).toBeVisible();
    await expect(details.getByLabel("Current import integrity")).toContainText("valid");
    // RV-AC15: the declared external clock keeps its exact decimal string and its own domain/unit.
    await expect(details.getByText(`${clock.value} cycle · ${clock.domain}`).first()).toBeVisible();

    const { view, result } = await compareThroughPanel(page, panel);
    expect(view.record.overallStatus).toBe("equal-for-selected-functional-fields");
    await expect(result.getByRole("heading", { name: /Comparison/ })).toBeFocused();
    await expect(result.getByLabel("Original comparison decision")).toContainText("equal-for-selected-functional-fields");
    await expect(result.getByLabel("Current comparison integrity")).toContainText("valid");
    await expect(result.getByText("Timing not evaluated.")).toBeVisible();
    await expect(result.getByText(/100000000 ns \/ 110000000 ns \(requested, not observed\)/)).toBeVisible();
    const settle = result.getByRole("table", { name: "Comparison after-settle" });
    await expect(settle.getByRole("row", { name: /Mailbox result/ })).toContainText("0x23456789 (591751049)");
    await expect(settle.getByRole("row", { name: /Firmware verdict \(this phase\)/ })).toContainText("pass");
    await expect(result.getByText(/producer palladium \(asserted, not attested\)/)).toBeVisible();

    // Later tampering of the retained external bytes: the original decision stays; current integrity is invalid.
    writeFileSync(path.join(bundleDir, "raw.bin"), "tampered after the decision");
    const reread = page.waitForResponse((r) => r.request().method() === "GET" && r.url().includes("/api/v1/hardware-comparisons/"));
    await keyboardActivate(page, result.getByRole("button", { name: "Recheck current integrity" }));
    const rechecked = await (await reread).json();
    expect(rechecked.record).toEqual(view.record);
    expect(rechecked.current.reasonCodes).toEqual(["EXTERNAL_SOURCE_CHANGED"]);
    await expect(result.getByLabel("Original comparison decision")).toContainText("equal-for-selected-functional-fields");
    await expect(result.getByLabel("Current comparison integrity")).toContainText("invalid");
    await expect(result.getByLabel("Current comparison integrity")).toContainText("indeterminate");
    await expect(result.getByText("EXTERNAL_SOURCE_CHANGED")).toBeVisible();
    await expect(result.getByText(/original decision is retained history/)).toBeVisible();
    writeFileSync(path.join(bundleDir, "raw.bin"), raw);

    // A second SYNTHETIC import with one differing word is detected against the real RTL observation.
    const raw2 = Buffer.from("SYNTHETIC external log with one asserted different mailbox word.\n");
    const different = await importThroughPanel(page, panel, raw2, syntheticReport(native.result, "poll-and-irq", raw2, { ...ORACLE["poll-and-irq"], mailboxResult: 2 }));
    expect(different.status()).toBe(201);
    const second = await compareThroughPanel(page, panel);
    expect(second.view.record.overallStatus).toBe("different");
    await expect(second.result.getByLabel("Original comparison decision")).toContainText("different");
    await expect(second.result.getByText("FIELD_DIFFERENCE").first()).toBeVisible();
    await expect(second.result.getByRole("table", { name: "Comparison after-run" }).getByRole("row", { name: /Mailbox result/ })).toContainText("different");
    // Retained imports list newest first with freshly rechecked status, selectable by keyboard.
    const list = panel.getByRole("table", { name: /Retained external imports/ });
    await expect(list.getByRole("row")).toHaveCount(3);
    await keyboardActivate(page, panel.getByRole("button", { name: `Select import ${imported.record.bundleId}` }));
    await expect(details.getByRole("heading", { name: new RegExp(imported.record.bundleId) })).toBeVisible();
  } finally {
    await context.close();
  }
});

test("NATIVE expected-negative run: equal synthetic negative keeps firmware FAIL on both sides; mapping to the positive case is incompatible", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const native = await startNative(page, "irq-disconnected");
    const panel = await openCompare(page, native.projectId, native.runId);
    const raw = Buffer.from("SYNTHETIC disconnected-IRQ external log; never executed.\n");
    const posted = await importThroughPanel(page, panel, raw, syntheticReport(native.result, "irq-disconnected", raw));
    expect(posted.status()).toBe(201);
    const details = panel.getByRole("region", { name: "Selected external import" });
    await expect(details.getByRole("table", { name: /Original assessment/ }).getByRole("cell").nth(1)).toContainText("fail");
    await expect(details.getByRole("table", { name: /Original assessment/ }).getByRole("cell").nth(2)).toContainText("pass");
    const equal = await compareThroughPanel(page, panel);
    expect(equal.view.record.overallStatus).toBe("equal-for-selected-functional-fields");
    const run = equal.result.getByRole("table", { name: "Comparison after-run" });
    await expect(run.getByRole("row", { name: /Firmware verdict \(this phase\)/ })).toContainText(/fail\s*fail\s*equal/);
    await expect(run.getByRole("row", { name: /Whole-case assessment/ })).toContainText(/pass\s*pass/);

    // A SYNTHETIC positive-case report (asserting the positive run's configuration) mapped to this negative run.
    const positive = runs["poll-and-irq"]?.result;
    test.skip(!positive, "The positive native run of the previous case is required.");
    const raw2 = Buffer.from("SYNTHETIC positive-case external log.\n");
    expect((await importThroughPanel(page, panel, raw2, syntheticReport(positive, "poll-and-irq", raw2))).status()).toBe(201);
    const incompatible = await compareThroughPanel(page, panel);
    expect(incompatible.view.record.overallStatus).toBe("incompatible");
    expect(incompatible.view.record.reasonCodes).toEqual(["CASE_MISMATCH", "FUNCTIONAL_CONFIG_MISMATCH"]);
    await expect(incompatible.result.getByLabel("Original comparison decision")).toContainText("Incompatible inputs");
    await expect(incompatible.result.getByRole("table", { name: "Comparison after-settle" }).getByRole("row", { name: /IRQ pending/ })).toContainText("not-compared");
  } finally {
    await context.close();
  }
});

test("a SYNTHETIC import whose bytes do not match rawSha256 is refused with a visible alert and nothing retained", async ({ browser }) => {
  const native = runs["poll-and-irq"];
  test.skip(!native, "The positive native run of the first case is required.");
  const { context, page } = await workspace(browser);
  try {
    const panel = await openCompare(page, native!.projectId, native!.runId);
    const before = (await (await page.request.get("/api/v1/hardware-evidence/imports")).json()).items.length;
    const raw = Buffer.from("SYNTHETIC bytes");
    const report = syntheticReport(native!.result, "poll-and-irq", Buffer.from("other bytes"));
    const posted = await importThroughPanel(page, panel, raw, report);
    expect(posted.status()).toBe(422);
    await expect(panel.getByRole("alert")).toContainText("HARDWARE_IMPORT_HASH_MISMATCH");
    // A duplicate key typed into the report reaches the server verbatim and is refused there.
    const text = JSON.stringify(syntheticReport(native!.result, "poll-and-irq", raw), null, 2).replace('"producer": "palladium"', '"producer": "palladium", "producer": "other"');
    await panel.getByLabel("Normalized report JSON").fill(text);
    const duplicate = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/v1/hardware-evidence/imports"));
    await keyboardActivate(page, panel.getByRole("button", { name: "Import external evidence", exact: true }));
    expect((await duplicate).status()).toBe(422);
    await expect(panel.getByRole("alert")).toContainText("HARDWARE_IMPORT_INVALID");
    expect((await (await page.request.get("/api/v1/hardware-evidence/imports")).json()).items.length).toBe(before);
  } finally {
    await context.close();
  }
});

test("SYNTHETIC imported markup in the description and normalizer unknowns stays inert literal text", async ({ browser }) => {
  const native = runs["poll-and-irq"];
  test.skip(!native, "The positive native run of the first case is required.");
  const { context, page } = await workspace(browser);
  try {
    await page.addInitScript(() => {
      (window as any).__importedMarkupExecuted = false;
    });
    const panel = await openCompare(page, native!.projectId, native!.runId);
    const raw = Buffer.from("SYNTHETIC log whose report carries markup-like caveats.\n");
    const markup = `<img src=x onerror="window.__importedMarkupExecuted=true">`;
    const script = `<script>window.__importedMarkupExecuted=true</script>`;
    const report: any = syntheticReport(native!.result, "poll-and-irq", raw);
    report.normalization.description = `SYNTHETIC ${markup}`;
    report.cases[0].unknowns = [script, "javascript:window.__importedMarkupExecuted=true"];
    report.cases[1].unknowns = [markup];
    const posted = await importThroughPanel(page, panel, raw, report);
    expect(posted.status()).toBe(201);
    const details = panel.getByRole("region", { name: "Selected external import" });
    // Rendered as plain text exactly as supplied (normalizer caveats are retained and visible).
    await expect(details.getByRole("list", { name: "Unknowns after-run" }).getByRole("listitem")).toHaveText([
      script,
      "javascript:window.__importedMarkupExecuted=true",
    ]);
    await expect(details.getByRole("list", { name: "Unknowns after-settle" }).getByRole("listitem")).toHaveText([markup]);
    await expect(details.getByText(`SYNTHETIC ${markup}`, { exact: false })).toBeVisible();
    // No element was created from the imported text and nothing executed.
    expect(await panel.locator("img, script, iframe, object, embed").count()).toBe(0);
    expect(await page.locator('a[href^="javascript:"]').count()).toBe(0);
    expect(await page.evaluate(() => (window as any).__importedMarkupExecuted)).toBe(false);
  } finally {
    await context.close();
  }
});
