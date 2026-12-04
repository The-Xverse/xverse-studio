import { test, expect, type Browser, type BrowserContext, type Locator, type Page } from "@playwright/test";
import { spawn, type ChildProcess } from "node:child_process";
import { createHash } from "node:crypto";
import { chmodSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import net from "node:net";
import path from "node:path";

/*
 * STV-T007 actual browser workflow: bounded VCD trace coverage and safe original-artifact download
 * (platform 024 design §9, RV-AC16 Studio portion, RV-AC17/18 portions). Every case runs against a real
 * native launcher that independently enrolls the RV-T005 trace-capable qualified bundle; nothing here
 * fabricates a descriptor, run, trace status or artifact. Inputs come from the environment only:
 *   STUDIO_RTL_RENODE_ROOT (or RENODE_ROOT);
 *   STUDIO_RTL_TRACE_BUNDLE / STUDIO_RTL_TRACE_TRUST, defaulting to
 *   $PLATFORM_WT/build/rtl-verification/bundles/m2r1-vcd and its .trust-candidate.json.
 * The frontend must be built first (npm run build); the launcher serves apps/studio-web/dist.
 */
const PLATFORM = process.env.PLATFORM_WT || "";
const BUNDLES = PLATFORM ? path.join(PLATFORM, "build/rtl-verification/bundles") : "";
const INPUTS = {
  renodeRoot: process.env.STUDIO_RTL_RENODE_ROOT || process.env.RENODE_ROOT || "",
  bundle: process.env.STUDIO_RTL_TRACE_BUNDLE || (BUNDLES && path.join(BUNDLES, "m2r1-vcd")),
  trustRecord: process.env.STUDIO_RTL_TRACE_TRUST || (BUNDLES && path.join(BUNDLES, "m2r1-vcd.trust-candidate.json")),
};
const CONFIGURED = Object.values(INPUTS).every((value) => value && existsSync(value));
const PROVIDER = "renode.verilator";

type Host = { origin: string; data: string; child: ChildProcess; storageState: Awaited<ReturnType<BrowserContext["storageState"]>> };
test.describe.configure({ mode: "serial" });
let host: Host | undefined;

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
  const operator = path.join(data, "..", "operator.private");
  mkdirSync(operator, { recursive: true, mode: 0o700 });
  const trust = path.join(operator, "trust.json");
  writeFileSync(trust, readFileSync(INPUTS.trustRecord)); // the qualified candidate itself stays untouched
  const args = ["-I", "-m", "xverse_studio.host.launcher", "--data-dir", data, "--port", String(port),
    "--static-dir", path.resolve("apps/studio-web/dist"), "--renode-root", INPUTS.renodeRoot,
    "--rtl-reference-bundle", INPUTS.bundle, "--rtl-trust-record", trust];
  const child = spawn(python, args, { stdio: ["ignore", "pipe", "pipe"] });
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
  test.skip(!CONFIGURED, "The trace-capable qualified bundle or Renode root is not configured; this journey stays NOT_RUN.");
  expect(existsSync(path.resolve("apps/studio-web/dist/index.html")), "Build the frontend first (npm run build).").toBe(true);
  const data = info.outputPath("rtl-trace-host.private");
  mkdirSync(data, { recursive: true, mode: 0o700 });
  const { origin, child } = await launch(data);
  const bootstrap = JSON.parse(readFileSync(path.join(data, "bootstrap.json"), "utf8"));
  const context = await browser.newContext({ baseURL: origin });
  expect((await context.request.post(origin + "/api/v1/session", { headers: { Origin: origin }, data: { bootstrapToken: bootstrap.bootstrapToken } })).status()).toBe(200);
  const storageState = await context.storageState();
  const capabilities = await (await context.request.get("/api/v1/capabilities")).json();
  await context.close();
  const descriptor = capabilities.providers.find((provider: any) => provider.providerId === PROVIDER);
  expect(descriptor?.available, "renode.verilator must enroll the trace-capable bundle").toBe(true);
  expect(descriptor.hardwareVerification.traceFormats).toEqual(["none", "vcd"]);
  expect(descriptor.hardwareVerification.enrolledBuilds[0].traceCapability).toBe("vcd");
  host = { origin, data, child, storageState };
});
test.afterAll(async () => {
  if (host) await shutdown(host.child);
});

async function workspace(browser: Browser) {
  const context = await browser.newContext({ baseURL: host!.origin, storageState: host!.storageState, viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
  const page = await context.newPage();
  await page.goto("/");
  await expect(page.getByRole("button", { name: "X-Verse Studio home", exact: true })).toBeVisible();
  return { context, page };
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
function sha256(bytes: Buffer | string) {
  return "sha256:" + createHash("sha256").update(bytes).digest("hex");
}
async function startRun(page: Page, trace: "none" | "vcd") {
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
  await expect(radio).toBeChecked();
  await panel.getByLabel("Reference case").selectOption("poll-and-irq");
  const traceMode = panel.getByLabel("Trace mode");
  await traceMode.focus();
  await traceMode.selectOption(trace);
  await expect(traceMode).toHaveValue(trace);
  await keyboardActivate(page, panel.getByRole("button", { name: "Apply enrolled build", exact: true }));
  await expect(panel.getByText(/Enrolled build applied\./)).toBeVisible({ timeout: 30000 });
  await expect
    .poll(() => page.evaluate((id) => localStorage.getItem("studio.selection." + id) || "", projectId), { timeout: 30000 })
    .toContain("deploymentRef");
  await keyboardActivate(page, page.getByRole("button", { name: "Preflight & run", exact: true }).first());
  const dialog = page.getByRole("dialog", { name: "Execution preflight" });
  await expect(dialog.getByRole("heading", { name: /Admission decision: ready/ })).toBeVisible({ timeout: 30000 });
  const resources = dialog.getByRole("table", { name: "Independent readiness dimensions" }).getByRole("row")
    .filter({ has: page.getByRole("rowheader", { name: "Resource availability", exact: true }) });
  await expect(resources).toContainText("stagingPath");
  await expect(resources).toContainText(/"symlinkFree": ?true/);
  const start = dialog.getByRole("button", { name: "Start frozen snapshot" });
  await start.focus();
  await page.keyboard.press("Enter");
  await expect.poll(() => page.evaluate((id) => localStorage.getItem("studio.lastRun." + id), projectId), { timeout: 30000 }).toBeTruthy();
  const runId = (await page.evaluate((id) => localStorage.getItem("studio.lastRun." + id), projectId))!;
  await expect
    .poll(async () => (await (await page.request.get(`/api/v1/runs/${encodeURIComponent(runId)}`)).json()).state, { timeout: 60000 })
    .toMatch(/^(stopped|failed)$/);
  const result = await (await page.request.get(`/api/v1/runs/${encodeURIComponent(runId)}/hardware-result`)).json();
  const results = page.getByRole("region", { name: "Hardware verification result" });
  await expect(results).toBeVisible({ timeout: 30000 });
  await expect(results.getByRole("status", { name: "Hardware run lifecycle" })).toContainText("stopped", { timeout: 30000 });
  return { projectId, runId, result, results };
}
function hardwareRoot(runId: string) {
  return path.join(host!.data, "platform-runtime", PROVIDER, `${runId}.hardware.argus`);
}

test("a VCD run shows honest partial coverage and downloads the verified original waveform by keyboard", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const { runId, result, results } = await startRun(page, "vcd");
    expect([result.firmwareVerdict, result.caseAssessment]).toEqual(["pass", "pass"]);
    expect(result.trace).toMatchObject({ status: "partial", reason: "cycle-cap", lastCycle: "110000" });
    const artifacts = results.getByRole("region", { name: "Trace and retained artifacts" });
    const coverage = artifacts.getByRole("status", { name: "Trace coverage" });
    await expect(coverage).toContainText("Partial coverage");
    await expect(coverage).toContainText("Captured rising edges 0–110000 only.");
    await expect(coverage).toContainText("110,000-cycle cap");
    await expect(coverage).not.toContainText("Complete coverage");
    await expect(artifacts.getByText("1 ns", { exact: true })).toBeVisible();
    await expect(artifacts.getByText(`${result.trace.bytes.toLocaleString("en-US")} bytes of at most 8,388,608`)).toBeVisible();
    await expect(results.getByText("RTL_TRACE_PARTIAL").first()).toBeVisible();

    const pages = context.pages().length,
      url = page.url();
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      keyboardActivate(page, artifacts.getByRole("button", { name: "Download Waveform (VCD)" })),
    ]);
    expect(download.suggestedFilename()).toBe(`${runId}.trace.vcd`);
    const saved = readFileSync((await download.path())!);
    const original = readFileSync(path.join(hardwareRoot(runId), "trace.vcd"));
    expect(saved.equals(original)).toBe(true);
    expect(saved.byteLength).toBe(result.trace.bytes);
    expect(saved.subarray(0, 64).toString("ascii")).toMatch(/^\$version/);
    await expect(artifacts.getByRole("status").filter({ hasText: `Downloaded ${runId}.trace.vcd` })).toContainText(sha256(original));
    // No preview, new window, navigation or external launch: the page and tab set are unchanged.
    expect(context.pages().length).toBe(pages);
    expect(page.url()).toBe(url);

    const receipt = result.provenance.build.receipt;
    const [second] = await Promise.all([
      page.waitForEvent("download"),
      keyboardActivate(page, artifacts.getByRole("button", { name: "Download Build receipt" })),
    ]);
    expect(second.suggestedFilename()).toBe(`${runId}.build-receipt.json`);
    expect(sha256(readFileSync((await second.path())!))).toBe(receipt.sha256);

    // Retained readback after a browser reload keeps the same honest coverage.
    await page.reload();
    await page.getByRole("tab", { name: /Results/ }).click();
    const retained = page.getByRole("region", { name: "Trace and retained artifacts" });
    await expect(retained.getByRole("status", { name: "Trace coverage" })).toContainText("Partial coverage", { timeout: 30000 });
  } finally {
    await context.close();
  }
});

test("trace stays off by default and a trace-off run offers no waveform", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const { result, results } = await startRun(page, "none");
    expect(result.trace).toMatchObject({ status: "disabled", artifactId: null, bytes: 0, lastCycle: null });
    const artifacts = results.getByRole("region", { name: "Trace and retained artifacts" });
    await expect(artifacts.getByRole("status", { name: "Trace coverage" })).toContainText("Trace off");
    await expect(artifacts.getByRole("button", { name: "Download Waveform (VCD)" })).toHaveCount(0);
    await expect(artifacts.getByRole("button", { name: "Download Run provenance" })).toBeVisible();
  } finally {
    await context.close();
  }
});

test("a waveform changed after display is refused on download and current integrity is shown", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const { runId, result, results } = await startRun(page, "vcd");
    const artifacts = results.getByRole("region", { name: "Trace and retained artifacts" });
    const button = artifacts.getByRole("button", { name: "Download Waveform (VCD)" });
    await expect(button).toBeVisible();
    // SYNTHETIC tamper of the retained original (same length) after the panel was rendered.
    const file = path.join(hardwareRoot(runId), "trace.vcd");
    chmodSync(file, 0o600);
    const bytes = readFileSync(file);
    bytes[bytes.length - 2] ^= 1;
    writeFileSync(file, bytes);
    let downloads = 0;
    page.on("download", () => downloads++);
    await keyboardActivate(page, button);
    await expect(artifacts.getByRole("alert")).toContainText("Waveform (VCD) failed its current integrity check");
    expect(downloads).toBe(0);
    const direct = await page.request.get(`/api/v1/runs/${encodeURIComponent(runId)}/hardware-artifacts/${result.trace.artifactId}`);
    expect(direct.status()).toBe(409);
    expect((await direct.json()).code).toBe("RTL_ARTIFACT_MISMATCH");
    // A fresh read reports the downgraded trace instead of a stale complete/partial claim.
    await results.getByRole("button", { name: "Reload hardware result" }).click();
    await expect(artifacts.getByRole("status", { name: "Trace coverage" })).toContainText("Trace unavailable");
    await expect(artifacts.getByRole("status", { name: "Trace coverage" })).toContainText("no longer matches its original identity");
    await expect(artifacts.getByRole("button", { name: "Download Waveform (VCD)" })).toHaveCount(0);
  } finally {
    await context.close();
  }
});

test("the browser discards bytes whose recomputed artifact ID does not bind to the requested original", async ({ browser }) => {
  // T7R2-06: the response is altered in transit by a test route (SYNTHETIC) with a self-consistent
  // Content-Digest, the same artifact-ID header and the same size, so only the browser's recomputation of
  // the contract artifact ID ([runId, "trace.vcd", sha256]) can detect that these are not the original bytes.
  const { context, page } = await workspace(browser);
  try {
    const { runId, result, results } = await startRun(page, "vcd");
    const artifacts = results.getByRole("region", { name: "Trace and retained artifacts" });
    let altered = 0;
    await page.route(`**/api/v1/runs/${encodeURIComponent(runId)}/hardware-artifacts/${result.trace.artifactId}`, async (route) => {
      const original = await route.fetch();
      const body = Buffer.from(await original.body());
      body[body.length - 2] ^= 1;
      altered++;
      await route.fulfill({
        status: 200,
        body,
        headers: { ...original.headers(), "content-digest": `sha-256=:${createHash("sha256").update(body).digest("base64")}:` },
      });
    });
    let downloads = 0;
    page.on("download", () => downloads++);
    await keyboardActivate(page, artifacts.getByRole("button", { name: "Download Waveform (VCD)" }));
    await expect(artifacts.getByRole("alert")).toContainText("Waveform (VCD) failed its current integrity check");
    expect(altered).toBe(1);
    expect(downloads).toBe(0);
    // Without the alteration the same row downloads the original bytes (binding holds for real data).
    await page.unroute(`**/api/v1/runs/${encodeURIComponent(runId)}/hardware-artifacts/${result.trace.artifactId}`);
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      keyboardActivate(page, artifacts.getByRole("button", { name: "Download Waveform (VCD)" })),
    ]);
    expect(readFileSync((await download.path())!).equals(readFileSync(path.join(hardwareRoot(runId), "trace.vcd")))).toBe(true);
  } finally {
    await context.close();
  }
});
