import {
  test,
  expect,
  type Browser,
  type BrowserContext,
  type Locator,
  type Page,
  type Request as BrowserRequest,
  type Response as BrowserResponse,
} from "@playwright/test";
import { spawn, type ChildProcess } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import http from "node:http";
import net from "node:net";
import path from "node:path";

/*
 * STV-T005 actual browser workflow for the M55 + APB3 RTL reference (platform 024 design §10 M1,
 * RV-AC08 portions). Every case runs against a real native launcher that independently enrolls the
 * operator-selected Renode root, qualified reference bundle and trust record; nothing here fabricates
 * a descriptor, receipt, project revision or run result. Inputs come from the environment only:
 *   STUDIO_RTL_RENODE_ROOT (or RENODE_ROOT), STUDIO_RTL_REFERENCE_BUNDLE (or RTL_BUNDLE),
 *   STUDIO_RTL_TRUST_RECORD (or RTL_TRUST_CANDIDATE); optional STUDIO_TEST_PYTHON.
 * The frontend must be built first (npm run build); the launcher serves apps/studio-web/dist.
 *
 * Native execution runs the enrolled direct Renode apphost under the closed child environment of
 * amendment A-001 (accepted): the keyboard Start cases and the live cases assert actual native outcomes.
 */
const RTL_INPUTS = {
  renodeRoot: process.env.STUDIO_RTL_RENODE_ROOT || process.env.RENODE_ROOT || "",
  bundle: process.env.STUDIO_RTL_REFERENCE_BUNDLE || process.env.RTL_BUNDLE || "",
  trustRecord: process.env.STUDIO_RTL_TRUST_RECORD || process.env.RTL_TRUST_CANDIDATE || "",
};
const CONFIGURED = Object.values(RTL_INPUTS).every(Boolean);
const PROVIDER = "renode.verilator";
const RTL = "io.xverse.verification.rtl";
const ARTIFACT_TOKENS = [
  "FIRMWARE_URI",
  "FIRMWARE_DIGEST",
  "MODEL_URI",
  "MODEL_DIGEST",
  "BUILD_RECEIPT_URI",
  "BUILD_RECEIPT_DIGEST",
];

type Member = { uri: string; sha256: string; sizeBytes: number };
type Build = {
  enrollmentId: string;
  firmwareArtifact: Member;
  modelArtifact: Member;
  buildReceipt: Member;
  sourceProvenance: Member;
  [key: string]: unknown;
};
type Host = {
  origin: string;
  data: string;
  child: ChildProcess;
  storageState: Awaited<ReturnType<BrowserContext["storageState"]>>;
  enrollmentSetDigest: string;
  build: Build;
  limitations: string[];
};
type Doc = { path: string; format: string; content: string };
type Project = { projectId: string; revision: number; documents: Record<string, Doc> };

test.describe.configure({ mode: "serial" });
let host: Host | undefined;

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
async function launch(data: string, withRtl: boolean) {
  const python =
      process.env.STUDIO_TEST_PYTHON ||
      path.resolve(process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python"),
    port = await freePort(),
    origin = `http://127.0.0.1:${port}`;
  const args = [
    "-I",
    "-m",
    "xverse_studio.host.launcher",
    "--data-dir",
    data,
    "--port",
    String(port),
    "--static-dir",
    path.resolve("apps/studio-web/dist"),
  ];
  if (withRtl)
    args.push(
      "--renode-root",
      RTL_INPUTS.renodeRoot,
      "--rtl-reference-bundle",
      RTL_INPUTS.bundle,
      "--rtl-trust-record",
      RTL_INPUTS.trustRecord,
    );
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
  test.skip(!CONFIGURED, "Real RTL enrollment inputs are not configured; this browser journey stays NOT_RUN.");
  expect(existsSync(path.resolve("apps/studio-web/dist/index.html")), "Build the frontend first (npm run build).").toBe(true);
  const data = info.outputPath("rtl-host.private");
  mkdirSync(data, { recursive: true, mode: 0o700 });
  const { origin, child } = await launch(data, true);
  const storageState = await signIn(browser, origin, data);
  const context = await browser.newContext({ baseURL: origin, storageState });
  const capabilities = await (await context.request.get("/api/v1/capabilities")).json();
  await context.close();
  const descriptor = capabilities.providers.find((provider: any) => provider.providerId === PROVIDER);
  // Supplied enrollment inputs must actually enroll; a refusal is a failure, not a skip.
  expect(descriptor?.available, "renode.verilator must be enrolled from the supplied inputs").toBe(true);
  expect(descriptor.hardwareVerification.enrolledBuilds).toHaveLength(1);
  host = {
    origin,
    data,
    child,
    storageState,
    enrollmentSetDigest: descriptor.hardwareVerification.enrollmentSetDigest,
    build: descriptor.hardwareVerification.enrolledBuilds[0],
    limitations: descriptor.limitations,
  };
});
test.afterAll(async () => {
  if (host) await shutdown(host.child);
});

// ---------------------------------------------------------------- browser helpers
async function workspace(browser: Browser) {
  const context = await browser.newContext({
    baseURL: host!.origin,
    storageState: host!.storageState,
    viewport: { width: 1440, height: 1000 },
    acceptDownloads: true,
  });
  return { context, page: await tab(context) };
}
async function tab(context: BrowserContext) {
  const page = await context.newPage();
  await page.goto("/");
  await expect(page.getByRole("button", { name: "X-Verse Studio home", exact: true })).toBeVisible();
  return page;
}
async function createReference(page: Page) {
  const before = await page.evaluate(() => localStorage.getItem("studio.projectId"));
  await page.getByRole("button", { name: "X-Verse Studio home", exact: true }).click();
  await page.locator(".example-card", { hasText: "M55 + RTL reference" }).click();
  await expect.poll(() => page.evaluate(() => localStorage.getItem("studio.projectId"))).not.toBe(before);
  const projectId = (await page.evaluate(() => localStorage.getItem("studio.projectId")))!;
  return { projectId, panel: await hardwarePanel(page) };
}
async function hardwarePanel(page: Page) {
  await page.getByRole("tab", { name: /Deployment/ }).click();
  const panel = page.getByRole("region", { name: /Hardware verification · M55/ });
  await expect(panel).toBeVisible();
  // The pinned template and admitted profile schema have loaded once fixed fields explain themselves.
  await expect(panel.getByText("Read-only: fixed by the admitted reference profile.").first()).toBeVisible({ timeout: 30000 });
  return panel;
}
async function readProject(page: Page, projectId: string): Promise<Project> {
  const response = await page.request.get(`/api/v1/projects/${encodeURIComponent(projectId)}`);
  expect(response.status()).toBe(200);
  return response.json();
}
function documentOf(project: Project, kind: string) {
  const entry = Object.entries(project.documents).find(([, document]) => JSON.parse(document.content).kind === kind);
  expect(entry, `${kind} document`).toBeTruthy();
  return { documentId: entry![0], ...entry![1], value: JSON.parse(entry![1].content) };
}
function sha256(bytes: Buffer | string) {
  return "sha256:" + createHash("sha256").update(bytes).digest("hex");
}
/** Moves real keyboard focus with Tab until the control is focused, then activates it with a key. */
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
/** Observes (never alters) the document PUTs and their genuine backend responses. */
function recordPuts(page: Page) {
  const puts: { url: string; documentId: string; ifMatch: string | undefined; response?: BrowserResponse }[] = [];
  page.on("request", (request: BrowserRequest) => {
    if (request.method() === "PUT" && /\/api\/v1\/projects\/[^/]+\/documents\//.test(request.url()))
      puts.push({ url: request.url(), documentId: decodeURIComponent(request.url().split("/").pop()!), ifMatch: request.headers()["if-match"] });
  });
  page.on("response", (response) => {
    const match = puts.find((item) => item.url === response.url() && !item.response && response.request().method() === "PUT");
    if (match) match.response = response;
  });
  return puts;
}
async function selectBuild(panel: Locator, caseId: "poll-and-irq" | "irq-disconnected") {
  const radio = panel.getByRole("radio");
  await expect(radio).toHaveCount(1);
  // Keyboard selection of the one enrolled tuple; nothing is selected automatically.
  await radio.focus();
  await radio.press("Space");
  await expect(radio).toBeChecked();
  const select = panel.getByLabel("Reference case");
  await select.focus();
  await select.selectOption(caseId);
  await expect(select).toHaveValue(caseId);
}
async function applyEnrolled(page: Page, panel: Locator) {
  await keyboardActivate(page, panel.getByRole("button", { name: "Apply enrolled build", exact: true }));
  await expect(panel.getByText(/Enrolled build applied\./)).toBeVisible({ timeout: 30000 });
}
async function openSourceDocument(page: Page, documentPath: string) {
  await page.getByRole("button", { name: "XDL source", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Authored XDL source" });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Resource").selectOption({ label: documentPath });
  const editor = dialog.locator("#xdl-source");
  await expect(editor).toBeEnabled();
  return { dialog, editor };
}
async function closeDialog(dialog: Locator) {
  await dialog.getByRole("button", { name: "Close dialog" }).click();
  await expect(dialog).toBeHidden();
}
/** A genuine second-tab source save through the existing source editor and document PUT. */
async function saveScenarioDescriptionFrom(page: Page, projectId: string, description: string) {
  const scenario = documentOf(await readProject(page, projectId), "Scenario");
  const { dialog, editor } = await openSourceDocument(page, scenario.path);
  const value = JSON.parse(await editor.inputValue());
  value.metadata.description = description;
  await editor.fill(JSON.stringify(value, null, 2) + "\n");
  const saved = page.waitForResponse(
    (response) => response.request().method() === "PUT" && response.url().endsWith(`/documents/${encodeURIComponent(scenario.documentId)}`),
  );
  await dialog.getByRole("button", { name: "Save source revision" }).click();
  expect((await saved).status()).toBe(200);
  await closeDialog(dialog);
}
/**
 * The existing Deployment composer resolves its automatic single-variant default after the
 * applied revision loads; that resolution supersedes any readiness request already in flight
 * (existing App behaviour), so a user-visible preflight is requested only after it settles.
 */
async function executionSelectionSettled(page: Page, projectId: string) {
  await expect
    .poll(() => page.evaluate((id) => localStorage.getItem("studio.selection." + id) || "", projectId), { timeout: 30000 })
    .toContain("deploymentRef");
}
async function preflight(page: Page) {
  await keyboardActivate(page, page.getByRole("button", { name: "Preflight & run", exact: true }).first());
  const dialog = page.getByRole("dialog", { name: "Execution preflight" });
  await expect(dialog).toBeVisible({ timeout: 30000 });
  return dialog;
}
function readinessRow(dialog: Locator, label: string) {
  return dialog.getByRole("table", { name: "Independent readiness dimensions" }).getByRole("row").filter({ has: dialog.page().getByRole("rowheader", { name: label, exact: true }) });
}
async function runOf(page: Page, runId: string) {
  const response = await page.request.get(`/api/v1/runs/${encodeURIComponent(runId)}`);
  expect(response.status()).toBe(200);
  return response.json();
}
async function settledRun(page: Page, projectId: string) {
  await expect.poll(() => page.evaluate((id) => localStorage.getItem("studio.lastRun." + id), projectId), { timeout: 30000 }).toBeTruthy();
  const runId = (await page.evaluate((id) => localStorage.getItem("studio.lastRun." + id), projectId))!;
  await expect
    .poll(async () => (await runOf(page, runId)).state, { timeout: 60000 })
    .toMatch(/^(completed|failed|cancelled|stopped|unknown)$/);
  return runOf(page, runId);
}
async function runsOf(page: Page, projectId: string) {
  const response = await page.request.get(`/api/v1/runs?projectId=${encodeURIComponent(projectId)}`);
  expect(response.status()).toBe(200);
  return (await response.json()).items as any[];
}
async function hardwareResultApi(page: Page, runId: string) {
  const response = await page.request.get(`/api/v1/runs/${encodeURIComponent(runId)}/hardware-result`);
  expect(response.status()).toBe(200);
  return response.json();
}
function outcomeCell(results: Locator, column: number) {
  return results.getByRole("table").first().getByRole("row").nth(1).getByRole("cell").nth(column);
}

// ---------------------------------------------------------------- cases against the real backend
test("static reference blueprint stays inspectable and unresolved; real enrollment and original receipts are inspectable before a run", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const { projectId, panel } = await createReference(page);
    const project = await readProject(page, projectId);
    expect(project.revision).toBe(1);
    expect(Object.keys(project.documents)).toHaveLength(6);
    const deployment = documentOf(project, "Deployment"),
      scenario = documentOf(project, "Scenario");
    for (const token of ARTIFACT_TOKENS) expect(deployment.content).toContain(`{{${token}}}`);
    for (const token of ["FIRMWARE_URI", "FIRMWARE_DIGEST", "MODEL_URI", "MODEL_DIGEST", "BUILD_RECEIPT_DIGEST"])
      expect(scenario.content).toContain(`{{${token}}}`);
    await expect(panel.getByText(/\d+ unresolved artifact token\(s\) · not runnable/)).toBeVisible();
    await expect(panel.getByText("FIRMWARE_DIGEST", { exact: true }).first()).toBeVisible();

    // The one actually enrolled tuple is listed, suggested but not selected.
    const radio = panel.getByRole("radio");
    await expect(radio).toHaveCount(1);
    await expect(radio).not.toBeChecked();
    await expect(panel.getByText("Suggested", { exact: true })).toBeVisible();
    await expect(panel.getByText(`${host!.build.firmwareArtifact.sha256} · ${host!.build.firmwareArtifact.sizeBytes} bytes`)).toBeVisible();
    await expect(panel.getByText(host!.enrollmentSetDigest)).toBeVisible();
    for (const limitation of host!.limitations) await expect(panel.getByText(limitation, { exact: true })).toBeVisible();
    await expect(panel.getByRole("button", { name: "Apply enrolled build", exact: true })).toBeDisabled();
    await expect(panel.locator("#hardware-apply-reason")).toHaveText("Select an enrolled build explicitly.");

    // Preflight of the unresolved static source: separate readiness facts, no Start.
    const dialog = await preflight(page);
    await expect(dialog.getByRole("heading", { name: /Admission decision: blocked/ })).toBeVisible();
    await expect(readinessRow(dialog, "Artifact availability")).toContainText("blocked");
    await expect(readinessRow(dialog, "Artifact availability")).toContainText("ARTIFACT_TOKENS_UNRESOLVED");
    await expect(readinessRow(dialog, "Model validity")).toContainText("invalid");
    await expect(readinessRow(dialog, "Provider / host compatibility")).toContainText("available");
    await expect(dialog.getByRole("button", { name: "Start frozen snapshot" })).toBeDisabled();
    await dialog.getByRole("button", { name: "Back to draft" }).click();
    await expect(dialog).toBeHidden();
    expect(await runsOf(page, projectId)).toHaveLength(0);

    // Original host-enrolled receipt and source provenance, verified against the selected tuple.
    await radio.focus();
    await radio.press("Space");
    await expect(radio).toBeChecked();
    for (const [kind, label, fileName, member] of [
      ["build-receipt", "Inspect host-enrolled build receipt", "build-receipt.json", host!.build.buildReceipt],
      ["source-provenance", "Inspect source provenance", "reference-provenance.json", host!.build.sourceProvenance],
    ] as const) {
      await keyboardActivate(page, panel.getByRole("button", { name: label, exact: true }));
      const view = panel.getByRole("region", { name: fileName });
      await expect(view.getByText(/size and SHA-256 verified/)).toBeVisible({ timeout: 30000 });
      const shown = (await view.locator("pre").textContent())!;
      expect(sha256(Buffer.from(shown, "utf8"))).toBe(member.sha256);
      const direct = await page.request.get(
        `/api/v1/providers/${PROVIDER}/enrollments/${host!.build.enrollmentId}/artifacts/${kind}?enrollmentSetDigest=${encodeURIComponent(host!.enrollmentSetDigest)}`,
      );
      expect(direct.status()).toBe(200);
      const original = Buffer.from((await direct.json()).contentBase64, "base64");
      expect(original.toString("utf8")).toBe(shown);
      expect(original.byteLength).toBe(member.sizeBytes);
      const [download] = await Promise.all([page.waitForEvent("download"), view.getByRole("button", { name: `Download ${fileName}` }).click()]);
      expect(download.suggestedFilename()).toBe(fileName);
      expect(sha256(readFileSync((await download.path())!))).toBe(member.sha256);
    }
    // Inspection is read-only: no source write happened.
    expect((await readProject(page, projectId)).revision).toBe(1);
  } finally {
    await context.close();
  }
});

test("Apply chains Deployment then Scenario revisions and defers while an unsaved source draft exists", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const { projectId, panel } = await createReference(page);
    const before = await readProject(page, projectId);
    const deployment = documentOf(before, "Deployment"),
      scenario = documentOf(before, "Scenario"),
      system = documentOf(before, "System");
    const puts = recordPuts(page);

    // An unsaved draft in the existing source editor defers Apply and is preserved exactly.
    let { dialog, editor } = await openSourceDocument(page, system.path);
    const draft = system.content.replace('"metadata": {', '"metadata": { ');
    expect(draft).not.toBe(system.content);
    await editor.fill(draft);
    await expect(dialog.getByText("Unsaved draft", { exact: true })).toBeVisible();
    await closeDialog(dialog);
    const draftKey = `studio.draft.${projectId}.${system.documentId}`;
    expect(await page.evaluate((key) => sessionStorage.getItem(key), draftKey)).toBe(draft);
    await hardwarePanel(page);
    await selectBuild(panel, "poll-and-irq");
    await expect(panel.getByText(/xdl\/deployment\.xdl\.json · 6 leaf change\(s\)/)).toBeVisible();
    await expect(panel.getByText(/xdl\/scenario\.xdl\.json · \d+ leaf change\(s\)/)).toBeVisible();
    await keyboardActivate(page, panel.getByRole("button", { name: "Apply enrolled build", exact: true }));
    await expect(panel.getByText(`An unsaved source draft exists for ${system.path}. Save or discard it in the source editor before Apply.`)).toBeVisible();
    expect(puts).toHaveLength(0);
    expect((await readProject(page, projectId)).revision).toBe(1);
    expect(await page.evaluate((key) => sessionStorage.getItem(key), draftKey)).toBe(draft);
    ({ dialog, editor } = await openSourceDocument(page, system.path));
    await expect(editor).toHaveValue(draft);
    // Discard the draft in the source editor itself by restoring the saved revision text.
    await editor.fill(system.content);
    await expect(dialog.getByText("Saved revision", { exact: true })).toBeVisible();
    await closeDialog(dialog);
    await expect.poll(() => page.evaluate((key) => sessionStorage.getItem(key), draftKey)).toBeNull();

    // Apply: Deployment at R, then Scenario at the returned R+1, then read-back.
    const panelAgain = await hardwarePanel(page);
    await selectBuild(panelAgain, "poll-and-irq");
    await applyEnrolled(page, panelAgain);
    expect(puts.map((item) => [item.documentId, item.ifMatch])).toEqual([
      [deployment.documentId, '"1"'],
      [scenario.documentId, '"2"'],
    ]);
    expect(puts.map((item) => item.response?.status())).toEqual([200, 200]);
    expect((await puts[0].response!.json()).revision).toBe(2);
    expect((await puts[1].response!.json()).revision).toBe(3);

    const after = await readProject(page, projectId);
    expect(after.revision).toBe(3);
    const build = host!.build;
    const savedDeployment = documentOf(after, "Deployment").value,
      savedScenario = documentOf(after, "Scenario").value;
    expect(savedDeployment.spec.artifacts.map((item: any) => [item.id, item.sourceRef, item.digest])).toEqual([
      ["firmware", build.firmwareArtifact.uri, build.firmwareArtifact.sha256],
      ["model", build.modelArtifact.uri, build.modelArtifact.sha256],
      ["receipt", build.buildReceipt.uri, build.buildReceipt.sha256],
    ]);
    const extension = savedScenario.extensions[RTL];
    expect(extension.firmwareArtifact).toEqual({ uri: build.firmwareArtifact.uri, sha256: build.firmwareArtifact.sha256 });
    expect(extension.modelArtifact).toEqual({ uri: build.modelArtifact.uri, sha256: build.modelArtifact.sha256 });
    expect(extension.buildReceiptDigest).toBe(build.buildReceipt.sha256);
    expect([savedScenario.spec.initialConditions.caseId, extension.caseId, extension.irq.connected]).toEqual(["poll-and-irq", "poll-and-irq", true]);
    expect(Object.values(after.documents).some((document) => document.content.includes("{{"))).toBe(false);
    // The four untouched documents keep their exact bytes.
    for (const [documentId, document] of Object.entries(before.documents))
      if (![deployment.documentId, scenario.documentId].includes(documentId)) expect(after.documents[documentId].content).toBe(document.content);
    await expect(panelAgain.getByText("In source", { exact: true })).toBeVisible();
    await expect(panelAgain.getByText("No unresolved tokens · validation and admission still decide readiness")).toBeVisible();
    await expect(panelAgain.locator("#hardware-apply-reason")).toHaveText("The selected build, case and trace are already applied.");
  } finally {
    await context.close();
  }
});

test("a concurrent tab's newer revision refuses Apply before any write and is resolved by reload", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const { projectId, panel } = await createReference(page);
    const puts = recordPuts(page);
    // Second tab of the same session opens the same project and saves a permitted description edit.
    const second = await tab(context);
    await expect(second.getByRole("tab", { name: /Deployment/ })).toBeVisible();
    await saveScenarioDescriptionFrom(second, projectId, "Edited concurrently in a second tab.");
    expect((await readProject(page, projectId)).revision).toBe(2);

    // The first tab still shows revision 1; Apply re-reads and refuses without writing.
    await selectBuild(panel, "irq-disconnected");
    await keyboardActivate(page, panel.getByRole("button", { name: "Apply enrolled build", exact: true }));
    await expect(panel.getByText("The project has a newer revision. Reload and review the preview; nothing was saved.")).toBeVisible();
    expect(puts).toHaveLength(0);
    expect((await readProject(page, projectId)).revision).toBe(2);

    // Explicit reload, then Apply against the current revision preserves the other tab's edit.
    await page.reload();
    const current = await hardwarePanel(page);
    await selectBuild(current, "irq-disconnected");
    await applyEnrolled(page, current);
    expect(puts.map((item) => item.ifMatch)).toEqual(['"2"', '"3"']);
    const after = await readProject(page, projectId);
    expect(after.revision).toBe(4);
    const scenario = documentOf(after, "Scenario").value;
    expect(scenario.metadata.description).toBe("Edited concurrently in a second tab.");
    expect([scenario.spec.initialConditions.caseId, scenario.extensions[RTL].caseId, scenario.extensions[RTL].irq.connected]).toEqual([
      "irq-disconnected",
      "irq-disconnected",
      false,
    ]);
  } finally {
    await context.close();
  }
});

test("a genuinely stale second save leaves an incomplete Apply that blocks preflight until reload and reconciliation", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const { projectId, panel } = await createReference(page);
    const second = await tab(context);
    await expect(second.getByRole("tab", { name: /Deployment/ })).toBeVisible();
    const initial = await readProject(page, projectId);
    const scenarioId = documentOf(initial, "Scenario").documentId,
      deploymentId = documentOf(initial, "Deployment").documentId;
    const puts = recordPuts(page);
    // Synchronization only: the Scenario PUT is held, the second tab genuinely saves a newer
    // revision, then the original request continues unmodified. The 412 is the backend's own.
    let reached!: () => void, release!: () => void;
    const atScenarioPut = new Promise<void>((resolve) => (reached = resolve)),
      released = new Promise<void>((resolve) => (release = resolve));
    await page.route(`**/api/v1/projects/*/documents/${encodeURIComponent(scenarioId)}`, async (route) => {
      if (route.request().method() === "PUT") {
        reached();
        await released;
      }
      await route.continue();
    });
    await selectBuild(panel, "poll-and-irq");
    await keyboardActivate(page, panel.getByRole("button", { name: "Apply enrolled build", exact: true }));
    await atScenarioPut;
    // The second tab loads the revision the first tab's Deployment save just produced, then saves.
    await second.reload();
    await expect(second.getByRole("tab", { name: /Deployment/ })).toBeVisible();
    expect((await readProject(second, projectId)).revision).toBe(2);
    await saveScenarioDescriptionFrom(second, projectId, "Saved by the second tab during Apply.");
    release();
    await expect(panel.getByRole("alert").filter({ hasText: "Source update incomplete; reload and compare" })).toBeVisible({ timeout: 30000 });
    await page.unroute(`**/api/v1/projects/*/documents/${encodeURIComponent(scenarioId)}`);
    expect(puts.map((item) => [item.documentId, item.ifMatch])).toEqual([
      [deploymentId, '"1"'],
      [scenarioId, '"2"'],
    ]);
    await expect.poll(() => puts[1].response?.status()).toBe(412);
    expect(puts[0].response?.status()).toBe(200);

    // Exactly one of the two documents committed; the other tab's save is intact.
    const partial = await readProject(page, projectId);
    expect(partial.revision).toBe(3);
    expect(documentOf(partial, "Deployment").value.spec.artifacts[0].digest).toBe(host!.build.firmwareArtifact.sha256);
    expect(documentOf(partial, "Scenario").content).toContain("{{FIRMWARE_DIGEST}}");
    expect(documentOf(partial, "Scenario").value.metadata.description).toBe("Saved by the second tab during Apply.");

    // Preflight/start stay paused in this client until reload; no preflight request is sent.
    let preflights = 0;
    page.on("request", (request) => {
      if (request.method() === "POST" && request.url().includes("/preflights")) preflights++;
    });
    await page.getByRole("button", { name: "Preflight & run", exact: true }).first().click();
    await expect(page.getByText(/Source update incomplete; reload and compare\. One, both or neither document may have been saved\./).first()).toBeVisible();
    expect(preflights).toBe(0);
    await page.getByRole("button", { name: "Dismiss error" }).click();
    await expect(panel.getByRole("button", { name: "Apply enrolled build", exact: true })).toBeDisabled();

    // Explicit reload and per-document comparison; no rollback or automatic retry.
    await keyboardActivate(page, panel.getByRole("button", { name: "Reload and compare", exact: true }));
    const comparison = panel.getByRole("region", { name: /Reload comparison · revision 3/ });
    await expect(comparison).toBeVisible({ timeout: 30000 });
    await expect(comparison.getByText(/xdl\/deployment\.xdl\.json · committed: current source equals the applied candidate/)).toBeVisible();
    await expect(comparison.getByText(/xdl\/scenario\.xdl\.json · not committed: current source was changed by another save/)).toBeVisible();
    expect(puts).toHaveLength(2);

    // Re-Apply the same tuple against the current revision: only Scenario remains to save.
    await selectBuild(panel, "poll-and-irq");
    await expect(panel.getByText(/xdl\/deployment\.xdl\.json · unchanged, not saved/)).toBeVisible();
    await applyEnrolled(page, panel);
    expect(puts.slice(2).map((item) => [item.documentId, item.ifMatch])).toEqual([[scenarioId, '"3"']]);
    const after = await readProject(page, projectId);
    expect(after.revision).toBe(4);
    expect(documentOf(after, "Scenario").value.extensions[RTL].buildReceiptDigest).toBe(host!.build.buildReceipt.sha256);
    expect(documentOf(after, "Scenario").value.metadata.description).toBe("Saved by the second tab during Apply.");
  } finally {
    await context.close();
  }
});

for (const caseId of ["poll-and-irq", "irq-disconnected"] as const)
  test(`preflight reports separate readiness facts and a keyboard Start of ${caseId} completes natively with its case outcome`, async ({ browser }) => {
    const { context, page } = await workspace(browser);
    try {
      const { projectId, panel } = await createReference(page);
      await selectBuild(panel, caseId);
      await applyEnrolled(page, panel);
      await executionSelectionSettled(page, projectId);
      const dialog = await preflight(page);
      await expect(dialog.getByRole("heading", { name: /Admission decision: ready/ })).toBeVisible();
      for (const [label, state] of [
        ["Studio backend", "available"],
        ["Provider / host compatibility", "available"],
        ["Model validity", "valid"],
        ["Artifact availability", "available"],
        ["Capability compatibility", "compatible"],
        ["Target readiness", "available"],
        ["Resource availability", "available"],
        ["Execution ownership", "available"],
        ["Clock mappings", "compatible"],
        ["Execution authority", "available"],
      ])
        await expect(readinessRow(dialog, label)).toContainText(state);
      await expect(readinessRow(dialog, "Artifact availability")).toContainText(host!.build.enrollmentId);
      await expect(readinessRow(dialog, "Capability compatibility")).toContainText(caseId);
      await expect(readinessRow(dialog, "Resource availability")).toContainText("executionCapacity");
      await expect(readinessRow(dialog, "Clock mappings")).toContainText("requestedVirtualTimeNs");
      await expect(readinessRow(dialog, "Provider / host compatibility")).toContainText(host!.enrollmentSetDigest);

      // Keyboard Start through the existing frozen-snapshot control.
      const start = dialog.getByRole("button", { name: "Start frozen snapshot" });
      await expect(start).toBeEnabled();
      await start.focus();
      await page.keyboard.press("Enter");
      const run = await settledRun(page, projectId);
      // The admitted start launched the one direct Renode child and completed through the owned stop.
      const native = caseId === "poll-and-irq" ? ["pass", "pass"] : ["fail", "pass"];
      expect([run.state, run.cleanup, run.reason]).toEqual(["stopped", "complete", undefined]);
      expect(run.runtimeStatus.execution.stopReason).toBe("completed");
      expect(run.runtimeStatus.execution.childState).toBe("released");
      expect(run.runtimeStatus.execution.processExitCode).toBeNull();
      expect(run.runtimeStatus.execution.launchDigest).toMatch(/^sha256:[0-9a-f]{64}$/);
      expect(run.runtimeStatus.components.cpu).toBe("released");
      expect(await runsOf(page, projectId)).toHaveLength(1);
      const result = await hardwareResultApi(page, run.runId);
      expect([result.caseId, result.firmwareVerdict, result.caseAssessment, result.reasonCodes]).toEqual([caseId, ...native, []]);
      expect(result.capture.data.snapshots.map((snapshot: { raw: unknown }) => snapshot.raw)).toEqual(
        caseId === "poll-and-irq"
          ? Array(2).fill({ verdictWord: 0x600d600d, irqCount: 1, mailboxResult: 0x23456789, stage: 8, ipStatus: 2, ipResult: 0x23456789, pending: 0 })
          : Array(2).fill({ verdictWord: 0xbad00008, irqCount: 0, mailboxResult: 1, stage: 6, ipStatus: 2, ipResult: 0x23456789, pending: 1 }),
      );

      // Browser presentation of the same facts: verdict and case assessment shown separately.
      await expect(page.getByRole("heading", { name: /Run results/ })).toBeVisible({ timeout: 30000 });
      await expect(page.getByRole("region", { name: "Reported startup" })).toContainText("Workload start recorded");
      const results = page.getByRole("region", { name: "Hardware verification result" });
      await expect(results).toBeVisible();
      await expect(outcomeCell(results, 0)).toContainText(caseId === "poll-and-irq" ? "Firmware pass expected" : "Missing-IRQ firmware failure expected");
      await expect(outcomeCell(results, 1)).toContainText(native[0]);
      await expect(outcomeCell(results, 2)).toContainText(native[1]);
      await expect(outcomeCell(results, 4)).toContainText(result.execution.cleanup);
      await expect(results.getByText("No verified capture is retained yet; register values are not shown.")).toHaveCount(0);
      await expect(results.getByRole("status", { name: "Hardware run lifecycle" })).toContainText("stopped");
      await expect(results.getByText("Expected IRQ failure detected")).toHaveCount(caseId === "irq-disconnected" ? 1 : 0);
      await expect(results.getByText("unavailable (unsupported-by-public-handle)")).toBeVisible();
      for (const source of result.sources) await expect(results.getByText(source.sourceId, { exact: true })).toBeVisible();
      // Controls are backend-admitted only for legal states; a failed run offers no Stop/Cancel.
      const controls = page.getByRole("region", { name: "Run controls" });
      await expect(controls.getByRole("button", { name: "Stop", exact: true })).toBeDisabled();
      await expect(controls.getByRole("button", { name: "Cancel", exact: true })).toBeDisabled();

      // Frozen inputs carry the applied tuple and case.
      await keyboardActivate(page, page.getByRole("button", { name: "Frozen inputs", exact: true }));
      const frozen = page.getByRole("dialog", { name: "Frozen run inputs · read-only" });
      await expect(frozen).toBeVisible();
      const hardwareInputs = frozen.getByRole("region", { name: "Frozen hardware verification inputs" });
      await expect(hardwareInputs).toContainText(host!.build.firmwareArtifact.sha256);
      await expect(hardwareInputs).toContainText(caseId);
      await page.keyboard.press("Escape");
      await expect(frozen).toBeHidden();

      // Retained readback after a browser reload: same run, no duplicate start.
      await page.reload();
      await page.getByRole("tab", { name: /Results/ }).click();
      const retained = page.getByRole("region", { name: "Hardware verification result" });
      await expect(retained).toBeVisible({ timeout: 30000 });
      await expect(page.getByText(run.runId, { exact: true })).toBeVisible();
      await expect(outcomeCell(retained, 1)).toContainText(native[0]);
      await expect(outcomeCell(retained, 2)).toContainText(native[1]);
      expect(await runsOf(page, projectId)).toHaveLength(1);
    } finally {
      await context.close();
    }
  });

// ---------------------------------------------------------------- live native cases
async function startApplied(page: Page, caseId: "poll-and-irq" | "irq-disconnected") {
  const { projectId, panel } = await createReference(page);
  await selectBuild(panel, caseId);
  await applyEnrolled(page, panel);
  await executionSelectionSettled(page, projectId);
  const dialog = await preflight(page);
  await expect(dialog.getByRole("heading", { name: /Admission decision: ready/ })).toBeVisible();
  const start = dialog.getByRole("button", { name: "Start frozen snapshot" });
  await start.focus();
  await page.keyboard.press("Enter");
  await expect.poll(() => page.evaluate((id) => localStorage.getItem("studio.lastRun." + id), projectId), { timeout: 30000 }).toBeTruthy();
  const runId = (await page.evaluate((id) => localStorage.getItem("studio.lastRun." + id), projectId))!;
  return { projectId, runId };
}
function word(value: number) {
  return `0x${value.toString(16).padStart(8, "0")} (${value})`;
}

test("live positive poll-and-irq run completes with firmware PASS and case PASS through Studio", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const { projectId, runId } = await startApplied(page, "poll-and-irq");
    const run = await settledRun(page, projectId);
    expect(run.runId).toBe(runId);
    const result = await hardwareResultApi(page, runId);
    expect([result.firmwareVerdict, result.caseAssessment, result.execution.cleanup]).toEqual(["pass", "pass", "released"]);
    const settle = result.capture.data.snapshots[1].raw;
    expect(settle).toEqual({ verdictWord: 0x600d600d, irqCount: 1, mailboxResult: 0x23456789, stage: 8, ipStatus: 2, ipResult: 0x23456789, pending: 0 });
    const results = page.getByRole("region", { name: "Hardware verification result" });
    await expect(outcomeCell(results, 1)).toContainText("pass");
    await expect(outcomeCell(results, 2)).toContainText("pass");
    await expect(results.getByText("Expected IRQ failure detected")).toHaveCount(0);
    await expect(results.getByText(word(0x23456789)).first()).toBeVisible();
    for (const source of result.sources) await expect(results.getByText(source.sourceId, { exact: true })).toBeVisible();
    await expect(results.getByText(/requested durations, not observed clock samples/)).toBeVisible();
  } finally {
    await context.close();
  }
});

test("live expected-negative irq-disconnected run shows Expected IRQ failure detected with firmware FAIL visible", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const { projectId, runId } = await startApplied(page, "irq-disconnected");
    await settledRun(page, projectId);
    const result = await hardwareResultApi(page, runId);
    expect([result.expectedOutcome, result.firmwareVerdict, result.caseAssessment]).toEqual(["missing-irq-failure", "fail", "pass"]);
    const settle = result.capture.data.snapshots[1].raw;
    expect(settle).toEqual({ verdictWord: 0xbad00008, irqCount: 0, mailboxResult: 1, stage: 6, ipStatus: 2, ipResult: 0x23456789, pending: 1 });
    const results = page.getByRole("region", { name: "Hardware verification result" });
    await expect(results.getByText("Expected IRQ failure detected")).toBeVisible();
    await expect(results.getByText(/firmware verdict remains/)).toContainText("FAIL");
    await expect(outcomeCell(results, 1)).toContainText("fail");
    await expect(outcomeCell(results, 2)).toContainText("pass");
    // Mailbox keeps the earlier polling result; the IP register holds the second result.
    await expect(results.getByText("Mailbox result (firmware copy, after settle)").locator("..")).toContainText(word(1));
    await expect(results.getByText("IP result register (after settle)").locator("..")).toContainText(word(0x23456789));
  } finally {
    await context.close();
  }
});

async function focusByKeyboard(page: Page, target: Locator) {
  await expect(target).toBeVisible();
  for (let index = 0; index < 400; index++) {
    if (await target.evaluate((node) => node === document.activeElement)) break;
    await page.keyboard.press("Tab");
  }
  await expect(target).toBeFocused();
}
function commandResponse(page: Page, runId: string, timeout: number) {
  return page
    .waitForResponse(
      (response) => response.request().method() === "POST" && response.url().includes(`/api/v1/runs/${encodeURIComponent(runId)}/commands`),
      { timeout },
    )
    .then(
      async (response) => ({
        status: response.status(),
        body: await response.json(),
        sent: response.request().postDataJSON() as { kind: string; expectedStateVersion: number },
        at: Date.now(),
      }),
      () => null,
    );
}
async function operationOf(page: Page, operationId: string) {
  const response = await page.request.get(`/api/v1/operations/${encodeURIComponent(operationId)}`);
  expect(response.status()).toBe(200);
  return response.json();
}

async function controlDuringStartup(page: Page, runId: string, label: "Stop" | "Cancel") {
  const controls = page.getByRole("region", { name: "Run controls" });
  const button = controls.getByRole("button", { name: label, exact: true });
  // Deterministic: the control is pressed while the backend still reports the startup (`preparing`) state.
  let accepted: { status: number; body: any; at: number } | null = null;
  for (let attempt = 0; attempt < 20 && !accepted; attempt++) {
    await expect.poll(async () => (await runOf(page, runId)).state, { timeout: 30000 }).toBe("preparing");
    await expect(button).toBeEnabled({ timeout: 30000 });
    await focusByKeyboard(page, button);
    const reply = commandResponse(page, runId, 10000);
    await page.keyboard.press("Enter");
    const response = await reply;
    expect(response).not.toBeNull();
    // A version refreshed by the UI's own poll may race the first press; resend only while still preparing.
    if (response!.status === 202) accepted = response;
    else expect([response!.status, response!.body.code]).toEqual([409, "STATE_CONFLICT"]);
  }
  expect(accepted).not.toBeNull();
  return accepted!;
}

for (const [label, reason] of [["Cancel", "user-cancel"], ["Stop", "user-stop"]] as const)
  test(`keyboard ${label} during the native startup window releases with ${reason}`, async ({ browser }) => {
    const { context, page } = await workspace(browser);
    try {
      const { projectId, runId } = await startApplied(page, "poll-and-irq");
      const accepted = await controlDuringStartup(page, runId, label);
      const run = await settledRun(page, projectId);
      expect(run.runId).toBe(runId);
      const result = await hardwareResultApi(page, runId);
      expect([result.execution.stopReason, result.execution.cleanup]).toEqual([reason, "released"]);
      expect(result.reasonCodes).toContain("RTL_CANCELLED");
      expect([result.capture, result.firmwareVerdict, result.caseAssessment]).toEqual([null, "unknown", "indeterminate"]);
      expect(await runsOf(page, projectId)).toHaveLength(1);
      await expect.poll(async () => (await operationOf(page, accepted.body.operationId)).status, { timeout: 30000 }).toBe("completed");
      const results = page.getByRole("region", { name: "Hardware verification result" });
      await expect(results).toContainText(`Stop reason: ${reason}`);
    } finally {
      await context.close();
    }
  });

test("keyboard Stop as soon as the native run is running settles one contract-valid outcome", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  try {
    const { projectId, runId } = await startApplied(page, "poll-and-irq");
    const controls = page.getByRole("region", { name: "Run controls" });
    const button = controls.getByRole("button", { name: "Stop", exact: true });
    await expect(button).toBeEnabled({ timeout: 30000 });
    await focusByKeyboard(page, button);
    // Press as soon as the backend reports `running` (the fixed recipe runs for well under a second).
    await expect.poll(async () => (await runOf(page, runId)).state, { timeout: 30000, intervals: [5] }).toMatch(/^(running|stopping|stopped|failed)$/);
    const reply = commandResponse(page, runId, 5000);
    await page.keyboard.press("Enter");
    const response = await reply;
    const run = await settledRun(page, projectId);
    expect(run.runId).toBe(runId);
    const result = await hardwareResultApi(page, runId);
    expect(result.execution.cleanup).toBe("released");
    expect(await runsOf(page, projectId)).toHaveLength(1);
    let branch: string;
    if (result.execution.stopReason === "user-stop") {
      // Branch A: the provider received the verified Stop before selecting completion.
      expect(response?.status).toBe(202);
      expect(result.reasonCodes).toContain("RTL_CANCELLED");
      await expect.poll(async () => (await operationOf(page, response!.body.operationId)).status, { timeout: 30000 }).toBe("completed");
      branch = "user-stop";
    } else {
      // Branch B: normal completion was selected first (completion-wins contract).
      expect([result.execution.stopReason, result.firmwareVerdict, result.caseAssessment, result.reasonCodes]).toEqual(["completed", "pass", "pass", []]);
      if (response && response.status === 202) {
        await expect
          .poll(async () => {
            const operation = await operationOf(page, response.body.operationId);
            return [operation.status, operation.code];
          }, { timeout: 30000 })
          .toEqual(["failed", "RUN_TERMINAL_BEFORE_COMMAND"]);
        branch = "completed; stop settled RUN_TERMINAL_BEFORE_COMMAND";
      } else if (response && response.body.message === "Run state changed; refresh before controlling it.") {
        // Refused for a stale expectedStateVersion: the UI sent the version of its last poll, the backend
        // had already advanced it, and normal completion followed. Re-read immediately after the 409.
        expect([response.status, response.body.code]).toEqual([409, "STATE_CONFLICT"]);
        const reread = await runOf(page, runId);
        expect(reread.stateVersion).not.toBe(response.sent.expectedStateVersion);
        expect(["running", "stopping", "stopped"]).toContain(reread.state);
        expect(reread.pendingCommandId ?? null).toBeNull();
        expect(run.state).toBe("stopped");
        branch = `completed; stale-version stop refused (sent ${response.sent.expectedStateVersion}, current ${reread.stateVersion} ${reread.state})`;
      } else if (response) {
        // Refused because the run was already terminal when the command reached the backend.
        expect([response.status, response.body.code]).toEqual([409, "STATE_CONFLICT"]);
        expect(response.body.message).toBe("The current owned state does not permit this command.");
        expect(run.state).toBe("stopped");
        expect(run.endedAt * 1000).toBeLessThanOrEqual(response.at);
        branch = "completed; stop refused because terminal";
      } else {
        // The UI disabled Stop because the run was already terminal; nothing was sent.
        await expect(button).toBeDisabled();
        expect(run.state).toBe("stopped");
        branch = "completed; stop not sendable because terminal";
      }
    }
    test.info().annotations.push({ type: "stop-branch", description: branch });
    test.info().annotations.push({
      type: "stop-coverage",
      description:
        "Race test: any contract-valid branch may occur. The deterministic browser user-stop and user-cancel proofs are the startup-window cases; the deterministic native stop after readiness is tests/integration/test_renode_verilator_execution.py.",
    });
    const results = page.getByRole("region", { name: "Hardware verification result" });
    await expect(results).toContainText(`Stop reason: ${result.execution.stopReason}`);
  } finally {
    await context.close();
  }
});

/**
 * Test-side transport for the reconnect case only: an HTTP proxy in front of the real backend that
 * forwards every request unchanged except the Host/Origin/Referer it must present to the local service,
 * and that can drop every connection (an established event stream included) and refuse new ones. It
 * never fabricates a response; the backend, its run and its stream protocol are untouched.
 */
async function outageProxy(target: string) {
  const upstream = new URL(target);
  const sockets = new Set<net.Socket>();
  let down = false;
  let origin = "";
  const server = http.createServer((request: http.IncomingMessage, response: http.ServerResponse) => {
    const headers = { ...request.headers, host: upstream.host };
    if (headers.origin) headers.origin = upstream.origin;
    if (typeof headers.referer === "string") headers.referer = headers.referer.replace(origin, upstream.origin);
    const forward = http.request(
      { host: upstream.hostname, port: upstream.port, method: request.method, path: request.url, headers },
      (reply: http.IncomingMessage) => {
        response.writeHead(reply.statusCode || 502, reply.headers);
        reply.pipe(response);
      },
    );
    forward.on("error", () => response.destroy());
    request.pipe(forward);
  });
  server.on("connection", (socket: net.Socket) => {
    if (down) return void socket.destroy();
    sockets.add(socket);
    socket.on("close", () => sockets.delete(socket));
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  origin = `http://127.0.0.1:${(server.address() as net.AddressInfo).port}`;
  return {
    origin,
    drop() {
      down = true;
      for (const socket of sockets) socket.destroy();
    },
    restore() {
      down = false;
    },
    close: () => new Promise<void>((resolve) => server.close(() => resolve())),
  };
}

test("reconnect during a real native run resyncs without duplicate execution", async ({ browser }) => {
  const proxy = await outageProxy(host!.origin);
  const context = await browser.newContext({
    baseURL: proxy.origin,
    storageState: host!.storageState,
    viewport: { width: 1440, height: 1000 },
  });
  // An independent signed-in context observes the backend directly while the page's transport is down.
  const probe = await browser.newContext({ baseURL: host!.origin, storageState: host!.storageState });
  const runState = async (id: string) => {
    const response = await probe.request.get(`/api/v1/runs/${encodeURIComponent(id)}`);
    expect(response.status()).toBe(200);
    return response.json();
  };
  try {
    const page = await tab(context);
    const traffic: { kind: "events" | "resync" | "run"; phase: "request" | "response" | "failed"; status?: number; after: boolean; at: number }[] = [];
    const classify = (url: string) => {
      const pathname = new URL(url).pathname;
      return /\/api\/v1\/runs\/[^/]+\/resync$/.test(pathname)
        ? "resync"
        : /\/api\/v1\/runs\/[^/]+\/events$/.test(pathname)
          ? "events"
          : /^\/api\/v1\/runs\/[^/]+$/.test(pathname)
            ? "run"
            : null;
    };
    const record = (phase: "request" | "response" | "failed", url: string, status?: number) => {
      const kind = classify(url);
      if (kind) traffic.push({ kind, phase, status, after: new URL(url).searchParams.has("after"), at: Date.now() });
    };
    page.on("request", (request) => record("request", request.url()));
    page.on("requestfailed", (request) => record("failed", request.url()));
    page.on("response", (response) => record("response", response.url(), response.status()));
    const { projectId, runId } = await startApplied(page, "poll-and-irq");
    let navigations = 0;
    page.on("framenavigated", (frame) => {
      if (frame === page.mainFrame()) navigations++;
    });
    // The live event stream for this run is established before the outage.
    await expect.poll(() => traffic.some((item) => item.kind === "events" && item.phase === "response" && item.status === 200), { timeout: 15000 }).toBe(true);
    const atOutage = await runState(runId);
    expect(["preparing", "running"]).toContain(atOutage.state); // provably active when the connection is lost
    const outageAt = Date.now();
    proxy.drop();
    // The broken stream starts the existing recovery: it requests a resync, which cannot reach the backend.
    await expect.poll(() => traffic.some((item) => item.kind === "resync" && item.phase === "request" && item.at >= outageAt), { timeout: 15000 }).toBe(true);
    // The transport stays down until the backend reports a terminal run that the page could not observe.
    await expect.poll(async () => (await runState(runId)).state, { timeout: 60000 }).toMatch(/^(stopped|failed)$/);
    const terminal = await runState(runId);
    const restoredAt = Date.now();
    proxy.restore();
    // Existing recovery, no reload: while the run was active the session kept its acknowledged cursor and
    // retried (resync, then cursor-resumed events). The run ended during the loss, so the first successful
    // read after restore is the run state; the App then closes the live stream and shows retained history
    // (a run that is still active at restore resumes through the same stream protocol instead).
    await expect
      .poll(() => traffic.some((item) => item.kind === "run" && item.phase === "response" && item.status === 200 && item.at >= restoredAt), { timeout: 30000 })
      .toBe(true);
    await expect(page.getByRole("status", { name: "Hardware run lifecycle" })).toContainText(terminal.state, { timeout: 30000 });
    await expect(page.getByText("Retained history available")).toBeVisible({ timeout: 30000 });
    expect(traffic.some((item) => item.kind === "events" && item.after && item.at >= outageAt)).toBe(true);
    expect(navigations).toBe(0);
    expect(await runsOf(page, projectId)).toHaveLength(1);
    const results = page.getByRole("region", { name: "Hardware verification result" });
    await expect(outcomeCell(results, 2)).toContainText((await hardwareResultApi(page, runId)).caseAssessment);
    const recovered = traffic.filter((item) => item.at >= restoredAt && item.phase === "response" && item.kind !== "run");
    test.info().annotations.push({
      type: "reconnect",
      description: `transport lost while ${atOutage.state}; resync attempted during the loss; down until ${terminal.state}; recovered via run-state read and retained history${
        recovered.length ? ` (stream responses after restore: ${recovered.map((item) => `${item.kind}${item.after ? "(after)" : ""}:${item.status}`).join(", ")})` : ""
      }`,
    });
  } finally {
    await probe.close();
    await context.close();
    await proxy.close();
  }
});

test("retained hardware result reads back after backend restart without execution tools", async ({ browser }) => {
  const { context, page } = await workspace(browser);
  let runId = "",
    projectId = "",
    original: any;
  try {
    ({ projectId, runId } = await startApplied(page, "irq-disconnected"));
    await settledRun(page, projectId);
    original = await hardwareResultApi(page, runId);
  } finally {
    await context.close();
  }
  // Restart the same data root with no Renode/bundle/trust options: readback must not need tools.
  await shutdown(host!.child);
  const restarted = await launch(host!.data, false);
  const storageState = existsSync(path.join(host!.data, "bootstrap.json"))
    ? await signIn(browser, restarted.origin, host!.data)
    : host!.storageState;
  host = { ...host!, ...restarted, storageState };
  const readback = await browser.newContext({ baseURL: host.origin, storageState });
  // A new browser context has no selected project: restore the app's own persisted selection of the
  // original project and run (the same localStorage keys the workspace writes), nothing else.
  await readback.addInitScript(
    ([project, run]) => {
      localStorage.setItem("studio.projectId", project);
      localStorage.setItem("studio.lastRun." + project, run);
    },
    [projectId, runId],
  );
  try {
    const page2 = await readback.newPage();
    const response = await page2.request.get(`/api/v1/runs/${encodeURIComponent(runId)}/hardware-result`);
    expect(response.status()).toBe(200);
    expect(await response.json()).toEqual(original);
    await page2.goto("/");
    await page2.getByRole("tab", { name: /Results/ }).click();
    const results = page2.getByRole("region", { name: "Hardware verification result" });
    await expect(results.getByText("Expected IRQ failure detected")).toBeVisible({ timeout: 30000 });
  } finally {
    await readback.close();
  }
});
