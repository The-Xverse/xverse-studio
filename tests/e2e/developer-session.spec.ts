import {
  test,
  expect,
  type Browser,
  type BrowserContext,
  type Locator,
  type Page,
} from "@playwright/test";
import { spawn, type ChildProcess } from "node:child_process";
import { createHash } from "node:crypto";
import {
  chmodSync,
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  readlinkSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";

/*
 * DX-T008 (platform 025 tasks.md): developer session UI against the real backend. Every case drives a real
 * `xverse-studio-dx` launcher subprocess (dev lane only, `--local-client`) whose sessions are started with
 * the real `xverse-dx` CLI (DX-T005) in real Renode/Verilator sessions inside the owned bwrap sandbox; the
 * GDB attach of UI-04 is a real `arm-none-eabi-gdb` on the published socket. Nothing here fabricates a
 * projection, status or run. Inputs come from the DX test environment file (a missing variable fails):
 *   RENODE_ROOT, DX_HDK, DX_HDK_TRUST, DX_BWRAP, DX_SAMPLE_WORKSPACE, and arm-none-eabi-{gcc,gdb} + cmake on PATH.
 * The frontend must be built first (npm run build); the launcher serves apps/studio-web/dist.
 * Cases: UI-11 (browser sign-in by `xverse-dx studio --open`), UI-01/02/03/09 (run session, deep link),
 * UI-04/06/05 (debug session, attach, reload after SSE disconnect, keyboard Stop), UI-07 (formal panel),
 * UI-08 (invalid deep links), UI-09 fenced owner (second launcher). UI-10 is tests/contract/test_dx_ui_types.py.
 */
const REQUIRED = ["RENODE_ROOT", "DX_HDK", "DX_HDK_TRUST", "DX_BWRAP", "DX_SAMPLE_WORKSPACE", "DX_TEST_RUNTIME_BASE"] as const;
const ENV = Object.fromEntries(REQUIRED.map((name) => [name, process.env[name] || ""])) as Record<(typeof REQUIRED)[number], string>;
// E-35 (5), review X10-10: this spec's launchers and CLI calls use a runtime directory of their own below
// DX_TEST_RUNTIME_BASE (build volume, short enough for the 107-byte socket limit), never the operator's XDG_RUNTIME_DIR.
// Created in beforeAll (not at module load: the Playwright runner process also loads this file).
let RUNTIME_DIR = "";
function isolateRuntime() {
  mkdirSync(ENV.DX_TEST_RUNTIME_BASE, { recursive: true, mode: 0o700 });
  RUNTIME_DIR = mkdtempSync(path.join(ENV.DX_TEST_RUNTIME_BASE, "e"));
  chmodSync(RUNTIME_DIR, 0o700);
  process.env.XDG_RUNTIME_DIR = RUNTIME_DIR;
}
const BIN = path.resolve(".venv/bin");
const XDX = path.join(BIN, "xverse-dx");
const HDK_ID = "m55-apb3-reference-hdk";
// E-33 (3): the version of the HDK under test (its manifest), never a literal.
const HDK_VERSION: string = ENV.DX_HDK ? JSON.parse(readFileSync(path.join(ENV.DX_HDK, "hdk-manifest.json"), "utf8")).version : "";
const RESTART_REMEDY = "Restart the launcher; a new runtime root is used.";
const GDB_REMOTE_TIMEOUT_SECONDS = 30; // E-32 (1): the value of every DX-controlled GDB launch
const REMOVER_MARKER = "xverse-dx-sign-in-remover";
const REGIONS = ["set mem inaccessible-by-default on", "mem 0x00000000 0x00010000 rw", "mem 0x20000000 0x20010000 rw"];
const GOOD = { verdictWord: 0x600d600d, irqCount: 1, mailboxResult: 0x23456789, stage: 8 };

type Launched = { origin: string; port: number; data: string; credential: string; child: ChildProcess; tail: () => string };
type Cli = { code: number | null; stdout: string; stderr: string; value: any };
type Fixture = {
  base: string;
  launcher: Launched;
  workspace: string;
  elf: string;
  projectId: string;
  storageState: Awaited<ReturnType<BrowserContext["storageState"]>>;
};

test.describe.configure({ mode: "serial" });
let fixture: Fixture | undefined;
const spawned: ChildProcess[] = [];

// ---------------------------------------------------------------- real processes
function sha256(bytes: Buffer | string) {
  return "sha256:" + createHash("sha256").update(bytes).digest("hex");
}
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
function run(argv: string[], options: { env?: NodeJS.ProcessEnv; timeout?: number } = {}): Promise<{ code: number | null; stdout: string; stderr: string }> {
  return new Promise((resolve, reject) => {
    const child = spawn(argv[0], argv.slice(1), { env: options.env || process.env, stdio: ["ignore", "pipe", "pipe"] });
    let stdout = "",
      stderr = "";
    child.stdout.on("data", (chunk) => (stdout += String(chunk)));
    child.stderr.on("data", (chunk) => (stderr += String(chunk)));
    const timer = setTimeout(() => child.kill("SIGKILL"), options.timeout || 300000);
    child.once("error", (error) => {
      clearTimeout(timer);
      reject(error);
    });
    child.once("close", (code) => {
      clearTimeout(timer);
      resolve({ code, stdout, stderr });
    });
  });
}
function cliEnv(extra: Record<string, string | undefined> = {}) {
  const environment: NodeJS.ProcessEnv = { ...process.env, BROWSER: "true", PYTHONDONTWRITEBYTECODE: "1" };
  delete environment.DISPLAY;
  delete environment.WAYLAND_DISPLAY;
  for (const [key, value] of Object.entries(extra)) if (value === undefined) delete environment[key];
  else environment[key] = value;
  return environment;
}
/** The real `xverse-dx` console script with `--json`; exactly one JSON object on stdout. */
async function xdx(launched: Launched, workspace: string | null, args: string[], extraEnv: Record<string, string | undefined> = {}): Promise<Cli> {
  const argv = [XDX, ...args, "--local-client-dir", launched.credential, "--data-dir", launched.data, "--json"];
  if (workspace) argv.push("--workspace", workspace);
  const result = await run(argv, { env: cliEnv(extraEnv) });
  const lines = result.stdout.split("\n").filter((line) => line.trim());
  expect(lines, `one JSON object from xverse-dx ${args[0]}: ${result.stderr.slice(-2000)}`).toHaveLength(1);
  const value = JSON.parse(lines[0]);
  expect(value.exitCode).toBe(result.code);
  return { ...result, value };
}
function writePolicy(file: string) {
  const manifest = readFileSync(path.join(ENV.DX_HDK, "hdk-manifest.json"));
  writeFileSync(
    file,
    JSON.stringify({
      schemaVersion: "xverse.dx-policy/1.0",
      policyId: "dx.e2e-host",
      principalUid: process.geteuid!(),
      allowedHdks: [{ hdkId: HDK_ID, version: HDK_VERSION, manifestDigest: sha256(manifest) }],
      firmware: { maxElfBytes: 4194304, maxAdmittedFirmware: 256, maxStoreBytes: 1073741824 },
      run: { enabled: true, maxVirtualDurationNs: 1000000000, maxWallTimeoutSeconds: 120 },
      debug: { enabled: true, maxLeaseSeconds: 3540, maxAttachTimeoutSeconds: 120, allowMmioDebuggerReads: true },
      sandbox: { bwrapPath: ENV.DX_BWRAP, bwrapSha256: sha256(readFileSync(ENV.DX_BWRAP)) },
      runtimeRoots: { keep: 16 },
    }),
    { mode: 0o600 },
  );
  return file;
}
/** A real dev-only launcher (no formal flags) with a private local client credential directory. */
/** A real dev-only launcher; `reuse` relaunches on an earlier launch's data root and credential directory. */
async function launch(base: string, reuse?: Launched): Promise<Launched> {
  mkdirSync(base, { recursive: true, mode: 0o700 });
  const port = await freePort(),
    origin = `http://127.0.0.1:${port}`,
    data = reuse ? reuse.data : path.join(base, "data"),
    credential = reuse ? reuse.credential : path.join(base, "cred");
  if (!reuse) mkdirSync(credential, { mode: 0o700 });
  const argv = [
    "--data-dir", data, "--port", String(port), "--static-dir", path.resolve("apps/studio-web/dist"),
    "--dx-renode-root", ENV.RENODE_ROOT, "--dx-hdk", ENV.DX_HDK, "--dx-hdk-trust", ENV.DX_HDK_TRUST,
    "--dx-policy", writePolicy(path.join(base, "policy.json")), "--local-client", "--local-client-dir", credential,
  ];
  const child = spawn(path.join(BIN, "xverse-studio-dx"), argv, { stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, PYTHONUNBUFFERED: "1" } });
  spawned.push(child);
  let tail = "";
  const keep = (chunk: unknown) => (tail = (tail + String(chunk)).slice(-4000));
  child.stdout!.on("data", keep);
  child.stderr!.on("data", keep);
  const deadline = Date.now() + 90000;
  for (;;) {
    if (child.exitCode !== null) throw Error(`xverse-studio-dx exited ${child.exitCode}: ${tail}`);
    // Ready once the credential exists and authenticates; no DX route is read here (the owner is created lazily).
    const file = path.join(credential, "local-client.json");
    if (existsSync(file)) {
      try {
        const cookie = JSON.parse(readFileSync(file, "utf8")).sessionCookie;
        if ((await fetch(origin + "/api/v1/session", { headers: { Cookie: `studio_session=${cookie}` } })).status === 200) break;
      } catch {
        /* Not serving yet. */
      }
    }
    if (Date.now() > deadline) throw Error(`xverse-studio-dx readiness timed out: ${tail}`);
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  return { origin, port, data, credential, child, tail: () => tail };
}
async function shutdown(child: ChildProcess) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  child.kill("SIGTERM");
  await new Promise<void>((resolve) => {
    const timer = setTimeout(() => child.kill("SIGKILL"), 20000);
    child.once("exit", () => {
      clearTimeout(timer);
      resolve();
    });
  });
}
/** Studio's own bootstrap sign-in (the existing login path) into a storage state for a browser context. */
async function bootstrapState(browser: Browser, launched: Launched) {
  const bootstrap = JSON.parse(readFileSync(path.join(launched.data, "bootstrap.json"), "utf8"));
  const context = await browser.newContext({ baseURL: launched.origin });
  const response = await context.request.post(launched.origin + "/api/v1/session", {
    headers: { Origin: launched.origin },
    data: { bootstrapToken: bootstrap.bootstrapToken },
  });
  expect(response.status()).toBe(200);
  const state = await context.storageState();
  await context.close();
  return state;
}
/**
 * The sign-in page remover started for one page (review X8-06): a process with the remover marker in its argv
 * whose inherited directory descriptor names this case's random page directory (the name itself is not in its
 * argv, E-22/X5R4-01); removers of other runs are never touched.
 */
function removersOf(pageDirectory: string): number[] {
  const found: number[] = [];
  for (const entry of readdirSync("/proc")) {
    if (!/^\d+$/.test(entry)) continue;
    try {
      if (!readFileSync(`/proc/${entry}/cmdline`, "utf8").split("\0").includes(REMOVER_MARKER)) continue;
      const links = readdirSync(`/proc/${entry}/fd`).map((fd) => {
        try {
          return readlinkSync(`/proc/${entry}/fd/${fd}`);
        } catch {
          return "";
        }
      });
      if (links.some((link) => link.endsWith(`/${pageDirectory}`))) found.push(Number(entry));
    } catch {
      /* Exited meanwhile, or not this user's process. */
    }
  }
  return found;
}
/** A workspace configured by the real CLI (`ide-init --write`) against a launcher. */
async function initWorkspace(launched: Launched, directory: string) {
  mkdirSync(path.join(directory, "build"), { recursive: true });
  copyFileSync(fixture?.elf ?? "", path.join(directory, "build", "firmware-v1.elf"));
  const init = await xdx(launched, directory, ["ide-init", "--build-task", "build firmware-v1", "--elf", "build/firmware-v1.elf", "--write"]);
  expect(init.code, JSON.stringify(init.value)).toBe(0);
  return JSON.parse(readFileSync(path.join(directory, ".xverse-dx", "config.json"), "utf8")).projectId as string;
}
function buildFirmware(base: string) {
  const build = path.join(base, "fw-build");
  return (async () => {
    const configure = await run(["cmake", "-S", ENV.DX_SAMPLE_WORKSPACE, "-B", build]);
    expect(configure.code, configure.stderr).toBe(0);
    const made = await run(["cmake", "--build", build, "--target", "firmware-v1"]);
    expect(made.code, made.stderr).toBe(0);
    return path.join(build, "firmware-v1.elf");
  })();
}

test.beforeAll(async ({ browser }) => {
  test.setTimeout(300000);
  for (const name of REQUIRED) expect(ENV[name], `test environment variable ${name} (source the DX test environment file)`).not.toBe("");
  isolateRuntime(); // E-35 (5)
  expect(existsSync(path.resolve("apps/studio-web/dist/index.html")), "Build the frontend first (npm run build).").toBe(true);
  expect(existsSync(XDX), "xverse-dx console script in .venv").toBe(true);
  // Outside every repository, so the workspace's git facts are its own (none).
  const base = mkdtempSync(path.join(os.tmpdir(), "dx-t008-e2e-"));
  const elf = await buildFirmware(base);
  const launcher = await launch(path.join(base, "studio"));
  const workspace = path.join(base, "ws");
  mkdirSync(path.join(workspace, "build"), { recursive: true });
  copyFileSync(elf, path.join(workspace, "build", "firmware-v1.elf"));
  // The workspace is configured by the real CLI (DX route project creation, published socket path).
  const init = await xdx(launcher, workspace, ["ide-init", "--build-task", "build firmware-v1", "--elf", "build/firmware-v1.elf", "--write"]);
  expect(init.code, JSON.stringify(init.value)).toBe(0);
  const config = JSON.parse(readFileSync(path.join(workspace, ".xverse-dx", "config.json"), "utf8"));
  fixture = { base, launcher, workspace, elf, projectId: config.projectId, storageState: await bootstrapState(browser, launcher) };
});
test.afterAll(async () => {
  for (const child of spawned) await shutdown(child);
  if (fixture) rmSync(fixture.base, { recursive: true, force: true });
  // E-35 (5): no runtime key directory may be left behind by this spec
  const keys = RUNTIME_DIR && existsSync(path.join(RUNTIME_DIR, "xverse-dx")) ? readdirSync(path.join(RUNTIME_DIR, "xverse-dx")) : [];
  if (RUNTIME_DIR) rmSync(RUNTIME_DIR, { recursive: true, force: true });
  expect(keys.filter((name) => name.startsWith("w-")), "runtime key directories left behind").toEqual([]);
});

// ---------------------------------------------------------------- browser helpers
async function workspacePage(browser: Browser) {
  const context = await browser.newContext({ baseURL: fixture!.launcher.origin, storageState: fixture!.storageState, viewport: { width: 1440, height: 1000 } });
  return { context, page: await context.newPage() };
}
function developerPanel(page: Page) {
  return page.getByRole("region", { name: /Developer session · M55 \+ APB3 virtual HDK/ });
}
/** DX-T009 r1 (visual review re-capture): with DX_SCREENSHOT_DIR set, the panel in its current state at 1024 and
 * 1440 px wide (and the whole page at 1024 px); the viewport is restored afterwards. The app has no dark theme. */
async function capture(page: Page, panel: Locator, name: string) {
  const directory = process.env.DX_SCREENSHOT_DIR;
  if (!directory) return;
  mkdirSync(directory, { recursive: true });
  const original = page.viewportSize();
  // Visual review VR2-07: the fixed skip link (shown while focused) must not overprint an element capture.
  const hidden = await page.addStyleTag({ content: ".skip-link{display:none !important}" });
  for (const width of [1024, 1440]) {
    await page.setViewportSize({ width, height: 1100 });
    await page.waitForTimeout(400);
    await panel.screenshot({ path: path.join(directory, `${name}-${width}.png`) });
    if (width === 1024) await page.screenshot({ path: path.join(directory, `${name}-page-${width}.png`), fullPage: true });
  }
  await hidden.evaluate((node) => node.remove());
  if (original) await page.setViewportSize(original);
}

function fact(scope: Locator, id: string) {
  return scope.locator(`[data-fact="${id}"]`);
}
async function openDeployment(page: Page) {
  await page.getByRole("tab", { name: /Deployment/ }).click();
  const panel = developerPanel(page);
  await expect(panel).toBeVisible({ timeout: 30000 });
  return panel;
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
async function runsOf(page: Page, projectId: string) {
  const response = await page.request.get(`/api/v1/runs?projectId=${encodeURIComponent(projectId)}`);
  expect(response.status()).toBe(200);
  return (await response.json()).items as any[];
}
function hex32(value: number) {
  return "0x" + value.toString(16).padStart(8, "0");
}

// ---------------------------------------------------------------- cases against the real backend
test("UI-11 xverse-dx studio --open signs a browser without a session in through /dx/sign-in under Studio's CSP", async ({ browser }) => {
  const { launcher, workspace } = fixture!;
  const capture = path.join(fixture!.base, "browser-capture");
  mkdirSync(capture, { mode: 0o700 });
  const opener = path.join(capture, "capture-browser.sh"),
    argvFile = path.join(capture, "argv.txt"),
    pageCopy = path.join(capture, "sign-in-page.html");
  // Browser stand-in: records its argv and copies the one-shot page it was handed (a file:// URL).
  writeFileSync(opener, `#!/bin/sh\nprintf '%s\\n' "$@" > '${argvFile}'\npage="\${1#file://}"\ncat "$page" > '${pageCopy}'\n`);
  chmodSync(opener, 0o700);
  let pageDirectory = "",
    pagePath = "";
  const context = await browser.newContext({ baseURL: launcher.origin });
  const other = await browser.newContext({ baseURL: launcher.origin });
  try {
    expect((await context.cookies()).length, "no prior session").toBe(0);
    const opened = await xdx(launcher, workspace, ["studio", "--open"], { BROWSER: opener });
    expect(opened.code, JSON.stringify(opened.value)).toBe(0);
    expect(opened.value.result.signInUrlIssued).toBe(true);
    expect(opened.value.result.opened).toBe(true);
    await expect.poll(() => existsSync(pageCopy) && readFileSync(pageCopy, "utf8").includes("location.replace"), { timeout: 20000 }).toBe(true);
    const found = /location\.replace\("(http:\/\/127\.0\.0\.1:(\d+)\/dx\/sign-in#([A-Za-z0-9_-]{43}))"\)/.exec(readFileSync(pageCopy, "utf8"));
    expect(found, "sign-in URL in the captured page").toBeTruthy();
    const [, signInUrl, port, token] = found!;
    expect(Number(port)).toBe(launcher.port);
    // The opener got only the page path; the token is neither in its argv nor on the CLI's output.
    const argv = readFileSync(argvFile, "utf8");
    expect(argv).toMatch(/^file:\/\//);
    pageDirectory = /\/(xverse-dx-sign-in-[0-9a-f]{16})\/sign-in\.html/.exec(argv)?.[1] ?? "";
    pagePath = decodeURIComponent(argv.trim().replace(/^file:\/\//, ""));
    expect(pageDirectory, "the page's random directory in the opener argv").not.toBe("");
    expect(argv).not.toContain(token);
    expect(opened.stdout + opened.stderr).not.toContain(token);

    const page = await context.newPage();
    const console: string[] = [];
    page.on("console", (message) => console.push(`${message.type()}: ${message.text()}`));
    page.on("pageerror", (error) => console.push(`pageerror: ${error.message}`));
    // `allHeaders()` includes the headers the browser's network stack added (Origin is one of them).
    const posts: Promise<{ origin: string | undefined; status: number }>[] = [];
    page.on("response", (response) => {
      if (response.request().method() === "POST" && new URL(response.url()).pathname === "/dx/sign-in")
        posts.push(response.request().allHeaders().then((headers) => ({ origin: headers["origin"], status: response.status() })));
    });
    const script = page.waitForResponse((response) => new URL(response.url()).pathname === "/dx/sign-in.js");
    const document = await page.goto(signInUrl);
    expect(document!.status()).toBe(200);
    expect(document!.headers()["content-security-policy"]).toContain("script-src 'self'");
    const served = await script;
    expect(served.status()).toBe(200);
    expect(served.headers()["content-type"]).toContain("javascript");
    await page.waitForURL(launcher.origin + "/", { timeout: 20000 });
    expect(page.url()).not.toContain(token);
    expect(page.url()).not.toContain("#");
    expect(await Promise.all(posts)).toEqual([{ origin: launcher.origin, status: 204 }]);
    expect(await page.evaluate(async () => (await fetch("/api/v1/session", { credentials: "same-origin" })).status)).toBe(200);
    await expect(page.getByRole("button", { name: "X-Verse Studio home", exact: true })).toBeVisible();
    expect(console.filter((line) => /Content Security Policy|Refused to (execute|load)/i.test(line)), console.join("\n")).toEqual([]);

    // The same URL is one-use: a new page (another browser context, no session) gets the invalid-link text.
    const again = await other.newPage();
    await again.goto(signInUrl);
    await expect(again.getByText("This sign-in link is invalid or expired; run `xverse-dx studio --open` again.")).toBeVisible();
    expect(again.url()).not.toContain(token);
    expect((await other.cookies()).filter((cookie) => cookie.name === "studio_session")).toHaveLength(0);
  } finally {
    await context.close();
    await other.close();
    // Stop only the remover of this case's page (it deletes the page on SIGTERM); nothing selected by name alone.
    if (pageDirectory) {
      // Review X8R2-04: exactly one remover holds this page's directory; after SIGTERM it exits and the page
      // directory is gone.
      const own = removersOf(pageDirectory);
      expect(own, "the remover of this case's page").toHaveLength(1);
      process.kill(own[0], "SIGTERM");
      await expect.poll(() => existsSync(`/proc/${own[0]}`), { timeout: 10000 }).toBe(false);
      await expect.poll(() => existsSync(pagePath) || existsSync(path.dirname(pagePath)), { timeout: 10000 }).toBe(false);
    }
  }
});

test("UI-02 UI-03 UI-09 a completed run session: opened by the exact link printed by xverse-dx studio (project only) and selected in the panel; lane badge, identities, lane status", async ({ browser }) => {
  test.setTimeout(300000);
  const { launcher, workspace, projectId } = fixture!;
  const started = await xdx(launcher, workspace, ["run"]);
  expect(started.code, JSON.stringify(started.value)).toBe(0);
  const runId = started.value.result.runId as string;
  expect(started.value.result.stopReason).toBe("run-completed");
  // A completed `run` leaves no workspace session handle, so `studio` prints the project link only (contract
  // behaviour, cli.md `studio`; E-24): that exact link is opened and the run is then selected in the panel.
  const link = await xdx(launcher, workspace, ["studio"]);
  expect(link.code).toBe(0);
  const printed = new URL(link.value.result.url);
  expect(printed.origin).toBe(launcher.origin);
  expect([...printed.searchParams.keys()]).toEqual(["project"]);
  expect(printed.searchParams.get("project")).toBe(projectId);
  const status = (await xdx(launcher, workspace, ["status", "--run-id", runId])).value.result;
  const { context, page } = await workspacePage(browser);
  try {
    await page.goto(printed.pathname + printed.search);
    await expect(page).toHaveURL(launcher.origin + "/");
    const panel = await openDeployment(page);
    const select = panel.getByRole("button", { name: `Select: session ${runId}`, exact: true });
    await keyboardActivate(page, select);
    const row = panel.getByRole("table", { name: "Developer sessions" }).getByRole("row").filter({ hasText: runId });
    await expect(row).toHaveAttribute("aria-current", "true");
    await expect(row.getByRole("button", { name: `Selected: session ${runId}`, exact: true })).toHaveAttribute("aria-pressed", "true");
    await expect(fact(panel, "session.runId")).toHaveText(runId);

    // UI-02: read-only lane badge (a note whose name is its visible text); no verdict or assessment column.
    await expect(panel.getByRole("note").filter({ hasText: "Developer lane" })).toContainText("exploratory · no verdict");
    await expect(panel.getByText("Developer lane", { exact: true })).toBeVisible();
    const headers = await panel.getByRole("columnheader").allTextContents();
    expect(headers.length).toBeGreaterThan(0);
    for (const header of headers) expect(header).not.toMatch(/verdict|assessment/i);

    // UI-03: identities equal the CLI's JSON projection of the same run.
    await expect(fact(panel, "session.state")).toHaveAttribute("data-token", "stopped");
    const expected: [string, string][] = [
      ["session.runId", status.runId],
      ["session.projectId", status.projectId],
      ["session.snapshotId", status.snapshotId],
      ["session.sessionKind", status.sessionKind],
      ["session.state", status.state],
      ["session.stopReason", status.stopReason],
      ["session.cleanup", status.cleanup],
      ["session.firmware.sha256", status.firmware.sha256],
      ["session.firmware.admissionId", status.firmware.admissionId],
      ["session.firmware.sizeBytes", `${status.firmware.sizeBytes} bytes`],
      ["session.hdk", `${status.hdk.hdkId} ${status.hdk.version}`],
      ["session.hdk.manifestDigest", status.hdk.manifestDigest],
      ["session.hdk.modelSha256", status.hdk.modelSha256],
      ["session.hdk.installationDigest", status.hdk.installationDigest],
      ["session.ownerGeneration", status.ownerGeneration],
      ["session.runtimeRootName", status.runtimeRootName],
      ["session.debug.requested", status.debug.requested],
      ["session.debug.observed", status.debug.observed],
      ["session.debug.refusedMmioReads", String(status.debug.refusedMmioReads)],
      ["session.evidence", `${status.evidence.sourceId} · ${status.evidence.status} · integrity ${status.evidence.integrity}`],
      ["session.observation.verdictWord", hex32(GOOD.verdictWord)],
      ["session.observation.irqCount", String(GOOD.irqCount)],
      ["session.observation.mailboxResult", hex32(GOOD.mailboxResult)],
      ["session.observation.stage", String(GOOD.stage)],
    ];
    expect(status.observation.words).toEqual(GOOD);
    // Enumerated API tokens are shown as words; the exact token is the fact's data-token (visual review VR2-08).
    const tokens = new Set(["session.sessionKind", "session.state", "session.stopReason", "session.cleanup", "session.debug.requested", "session.debug.observed"]);
    for (const [id, value] of expected) {
      if (tokens.has(id)) await expect(fact(panel, id), id).toHaveAttribute("data-token", value);
      else await expect(fact(panel, id), id).toHaveText(value);
    }
    expect(status.hdk.manifestDigest).toBe(sha256(readFileSync(path.join(ENV.DX_HDK, "hdk-manifest.json"))));

    // UI-09 (values of this launch; non-zero refused reads and stranded runs are rendered in the debug and fenced cases).
    const lane = await (await page.request.get("/api/v1/dx/status")).json();
    expect(lane.ownerState).toBe("available");
    await expect(fact(panel, "status.devClaims.remaining")).toHaveText(`${lane.devClaims.remaining} of ${lane.devClaims.maximum}`);
    expect(lane.devClaims.used).toBeGreaterThanOrEqual(1);
    await expect(fact(panel, "status.runtimeRoot")).toHaveText(lane.runtimeRoot.name);
    expect(lane.runtimeRoot.name).toBe(status.runtimeRootName);
    await expect(fact(panel, "status.ownerState")).toHaveText("available");
    await expect(panel.locator(".dx-fenced")).toHaveCount(0);
    await expect(fact(panel, "status.strandedRuns")).toHaveText(String(lane.strandedRuns));
    for (const mode of ["breakpointHalt", "instructionStep", "pendingIrqHalt", "stepWithPendingIrq"])
      await expect(fact(panel, `status.pauseQualification.${mode}`)).toHaveText(lane.pauseQualification[mode]);
    // Opening the link and selecting started nothing.
    expect((await runsOf(page, projectId)).map((item) => item.runId)).toEqual([runId]);
  } finally {
    await context.close();
  }
});

/** A live GDB/MI fixture on the published socket; `regions` false leaves GDB's memory map open (fault injection). */
function attachGdb(elf: string, socket: string, regions: boolean) {
  // E-32/E-33 (review X9R5-01): remotetimeout before the connect, as every DX-controlled GDB launch.
  const gdb = spawn("arm-none-eabi-gdb", ["-iex", `set remotetimeout ${GDB_REMOTE_TIMEOUT_SECONDS}`, "--interpreter=mi2", "-nx", elf], {
    stdio: ["pipe", "pipe", "pipe"],
  });
  spawned.push(gdb);
  const state = { transcript: "" };
  gdb.stdout!.on("data", (chunk) => (state.transcript = (state.transcript + String(chunk)).slice(-20000)));
  if (regions) for (const command of REGIONS) gdb.stdin!.write(command + "\n");
  gdb.stdin!.write(`-target-select extended-remote ${socket}\n`);
  return { gdb, state };
}
async function closeGdb(gdb: ChildProcess | undefined) {
  if (!gdb || gdb.exitCode !== null) return;
  gdb.stdin!.write("-gdb-exit\n");
  await new Promise((resolve) => setTimeout(resolve, 500));
  if (gdb.exitCode === null) gdb.kill("SIGKILL");
}

test("UI-01 UI-04 UI-06 UI-05 a live debug session: the exact link printed by xverse-dx studio (project and run), requested vs observed through a real GDB attach, a refused MMIO read, reload after SSE disconnect, keyboard Stop with its notice", async ({ browser }) => {
  test.setTimeout(300000);
  const { launcher, workspace, projectId, elf } = fixture!;
  // E-35 (6), review X10-07: this test's own second session (a short run, ended before the debug session starts), so
  // the run-record row check below is never vacuous, whatever the test order.
  const earlier = await xdx(launcher, workspace, ["run"]);
  expect(earlier.code, JSON.stringify(earlier.value)).toBe(0);
  const started = await xdx(launcher, workspace, ["debug"]);
  expect(started.code, JSON.stringify(started.value)).toBe(0);
  const session = started.value.result;
  const runId = session.runId as string;
  expect(session.readiness.status).toBe("ready");
  expect([session.debug.requested, session.debug.observed, session.debug.mmioPolicy]).toEqual(["attach-allowed", "listening", "refuse"]);
  // UI-01: while the debug handle exists, `studio` prints the deep link with both parameters; that exact link is used.
  const link = await xdx(launcher, workspace, ["studio"]);
  expect(link.code).toBe(0);
  const printed = new URL(link.value.result.url);
  expect(printed.origin).toBe(launcher.origin);
  expect([printed.searchParams.get("project"), printed.searchParams.get("run")]).toEqual([projectId, runId]);
  let gdb: ChildProcess | undefined;
  const { context, page } = await workspacePage(browser);
  // UI-06 stimulus: the page's event-stream fetches get a cuttable signal (the page's own code is unchanged);
  // the first stream connects normally, is then cut, and every reconnection after it is refused.
  await page.addInitScript(() => {
    const active = new Set<AbortController>();
    const original = window.fetch.bind(window);
    const scope = window as unknown as { __dxStreams: number; __dxCutStreams: () => number };
    scope.__dxStreams = 0;
    scope.__dxCutStreams = () => {
      const count = active.size;
      for (const controller of active) controller.abort(new DOMException("Event stream cut by the test", "NetworkError"));
      active.clear();
      return count;
    };
    window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (!url.includes("/events?")) return original(input, init);
      scope.__dxStreams++;
      const controller = new AbortController();
      init?.signal?.addEventListener("abort", () => controller.abort(init.signal!.reason), { once: true });
      active.add(controller);
      return original(input, { ...init, signal: controller.signal });
    };
  });
  const events = new RegExp(`/api/v1/runs/${runId}/events`);
  let connections = 0,
    dropped = 0;
  await page.route(events, async (route) => {
    if (connections++ === 0) return route.continue();
    dropped++;
    await route.abort("connectionreset");
  });
  try {
    await page.goto(printed.pathname + printed.search);
    let panel = developerPanel(page);
    await expect(panel).toBeVisible({ timeout: 30000 });
    await expect(page).toHaveURL(launcher.origin + "/");
    expect(await page.evaluate(() => localStorage.getItem("studio.projectId"))).toBe(projectId);
    await expect(panel.getByRole("row").filter({ hasText: runId })).toHaveAttribute("aria-current", "true");
    await expect(fact(panel, "session.runId")).toHaveText(runId);
    // UI-04: requested and observed debug states are separate facts.
    await expect(fact(panel, "session.debug.requested")).toHaveAttribute("data-token", "attach-allowed");
    await expect(fact(panel, "session.debug.observed")).toHaveAttribute("data-token", "listening");
    await expect(fact(panel, "session.debug.cpuState")).toHaveText("not observed by Studio");
    await expect(fact(panel, "session.debug.socketPath")).toHaveText(session.debug.attach.socketPath);
    await expect(fact(panel, "session.debug.mmioPolicy")).toHaveAttribute("data-token", "refuse");
    await expect(fact(panel, "session.debug.refusedMmioReads")).toHaveText("0");
    // Fixture GDB attach without the IDE's memory regions (fault injection), then one read of the APB3 aperture,
    // which the session's forwarder refuses under the `refuse` policy.
    const attached = attachGdb(elf, session.debug.attach.socketPath, false);
    gdb = attached.gdb;
    await expect.poll(() => attached.state.transcript.includes("^connected"), { timeout: 60000 }).toBe(true);
    await expect(fact(panel, "session.debug.observed")).toHaveAttribute("data-token", "attached", { timeout: 30000 });
    await expect(fact(panel, "session.state")).toHaveAttribute("data-token", /ready|running/);
    gdb.stdin!.write("901-data-read-memory-bytes 0x40000000 4\n");
    await expect.poll(() => /901\^error/.test(attached.state.transcript), { timeout: 30000 }).toBe(true);
    const refused = (await xdx(launcher, workspace, ["status", "--run-id", runId])).value.result.debug.refusedMmioReads as number;
    expect(refused).toBeGreaterThanOrEqual(1);
    await expect(fact(panel, "session.debug.refusedMmioReads")).toHaveText(String(refused), { timeout: 10000 });
    await expect(panel.getByRole("button", { name: "Stop session", exact: true })).toBeEnabled();
    await capture(page, panel, "debug-attached-refused-mmio-stop-enabled");

    // UI-06: the connected event stream is cut, its reconnection is refused, then the page reloads: the same run
    // is selected and shown.
    await expect.poll(() => connections, { timeout: 30000 }).toBe(1);
    expect(await page.evaluate(() => (window as unknown as { __dxCutStreams: () => number }).__dxCutStreams())).toBe(1);
    await expect.poll(() => dropped, { timeout: 30000 }).toBeGreaterThan(0);
    await page.reload();
    panel = await openDeployment(page);
    await expect(fact(panel, "session.runId")).toHaveText(runId);
    await expect(panel.getByRole("row").filter({ hasText: runId })).toHaveAttribute("aria-current", "true");
    await expect(fact(panel, "session.debug.observed")).toHaveAttribute("data-token", "attached");
    await page.unroute(events);
    expect((await runsOf(page, projectId)).filter((item) => item.runId === runId)).toHaveLength(1);

    // UI-05: Stop by keyboard; the outcome notice stays visible after the refresh and takes focus; the panel and the
    // CLI agree on stopped/released.
    await keyboardActivate(page, panel.getByRole("button", { name: "Stop session", exact: true }));
    const notice = panel.getByRole("status").filter({ hasText: "Stop requested." });
    await expect(notice).toHaveText("Stop requested. The session state and cleanup below are the backend's observations.");
    await expect(notice).toBeFocused();
    await expect(fact(panel, "session.state")).toHaveAttribute("data-token", "stopped", { timeout: 60000 });
    await expect(fact(panel, "session.cleanup")).toHaveAttribute("data-token", "released", { timeout: 60000 });
    await expect(fact(panel, "session.stopReason")).toHaveAttribute("data-token", "user-stop");
    await expect(notice).toBeVisible(); // still shown after the post-Stop refreshes (review X8-01)
    // Visual review VR2-02: the selected row shows the same state as the detail; VR2-01: the attach state of an
    // ended session is labelled as the last one observed.
    const selectedRow = panel.getByRole("table", { name: "Developer sessions" }).getByRole("row").filter({ hasText: runId });
    await expect(selectedRow.locator("td[data-row-state=session] .badge")).toHaveText(await fact(panel, "session.state").innerText());
    // VR4-04: the state source is in the cell's text for every user (visually hidden), not only in the title.
    await expect(selectedRow.locator("td[data-row-state=session]")).toContainText("(session state)");
    await expect(selectedRow.locator("td[data-row-state=session]")).toHaveAttribute("title", "Session state (as in the detail below)");
    // VR3-05: an unselected row shows Studio's run record state, in words, and says so.
    const otherRows = panel.getByRole("table", { name: "Developer sessions" }).locator("td[data-row-state=run-record]");
    // VR5 test judgement, order-independent: exactly one row is the selected session; every other row (if any) is a
    // run-record row, so the loop below covers all of them.
    await expect(otherRows).not.toHaveCount(0); // this test's own earlier run session is one of them
    const tableRows = await panel.getByRole("table", { name: "Developer sessions" }).locator("tbody tr").count();
    await expect(otherRows).toHaveCount(tableRows - 1);
    for (const cell of await otherRows.all()) {
      await expect(cell).toHaveAttribute("title", "Studio's run record state");
      await expect(cell).toContainText("(run record)");
    }
    // VR3-04: the end time appears once the run list has the run's end (polled; the list refreshes every 5 s).
    await expect(fact(panel, "session.debug.observed").locator("xpath=preceding-sibling::dt")).toHaveText(
      /^Observed \(last; session ended \d{2}:\d{2}:\d{2}Z\): attach state seen before the session ended; the time is the run's end time from Studio's run record$/, { timeout: 20000 }); // VR5-04
    // X9R3-08 / VR2-08: the words a user sees, besides the exact tokens.
    for (const [id, words] of [["session.state", "stopped"], ["session.stopReason", "user stop"], ["session.cleanup", "released"],
      ["session.debug.requested", "attach allowed"], ["session.debug.observed", "attached"], ["session.debug.mmioPolicy", "refuse"],
      ["session.readiness", "ended"]] as [string, string][]) await expect(fact(panel, id), id).toHaveText(words);
    await expect(panel.locator("#dx-stop-reason")).toHaveText("This session has ended.");
    // VR4-01: the close button is vertically centred on the notice text (bounding boxes, 2 px tolerance).
    const textBox = await notice.locator("span").first().boundingBox();
    const closeBox = await panel.getByRole("button", { name: "Dismiss stop notice" }).boundingBox();
    expect(Math.abs((textBox!.y + textBox!.height / 2) - (closeBox!.y + closeBox!.height / 2))).toBeLessThanOrEqual(2);
    // VR5-01: each Select button is centred on its row's state badge (bounding boxes, 2 px tolerance).
    for (const row of await panel.getByRole("table", { name: "Developer sessions" }).locator("tbody tr").all()) {
      const badgeBox = await row.locator(".badge").first().boundingBox();
      const selectBox = await row.getByRole("button").boundingBox();
      expect(Math.abs((badgeBox!.y + badgeBox!.height / 2) - (selectBox!.y + selectBox!.height / 2))).toBeLessThanOrEqual(2);
    }
    // VR5-02: the hint sits directly under the session heading row (at most 10 px between them).
    const headingBox = await panel.locator(".dx-session .section-heading").boundingBox();
    const hintBox = await panel.locator("#dx-stop-reason").boundingBox();
    expect(hintBox!.y - (headingBox!.y + headingBox!.height)).toBeLessThanOrEqual(10);
    expect(hintBox!.y - (headingBox!.y + headingBox!.height)).toBeGreaterThanOrEqual(0); // VR6: no overlap
    // VR5-03: monospace identifiers share one layout (below the label); a placeholder stays inline.
    for (const id of ["session.ownerGeneration", "session.runtimeRootName", "session.snapshotId", "session.hdk.manifestDigest"])
      await expect(fact(panel, id), id).toHaveClass(/dx-long/);
    // E-35 (6), X10-07 / VR6: the placeholder of a monospace fact stays inline (the ended session has no GDB socket).
    await expect(fact(panel, "session.debug.socketPath")).toHaveText("none");
    await expect(fact(panel, "session.debug.socketPath")).not.toHaveClass(/dx-long/);
    // E-36 (6), VR7-02/03: the layout rules of VR6-02/03 and VR5-03 are pinned by geometry, not by class names.
    const centre = (box: { y: number; height: number }) => box.y + box.height / 2;
    const selectButtons = await panel.getByRole("table", { name: "Developer sessions" }).getByRole("button").all();
    expect(selectButtons.length).toBeGreaterThanOrEqual(2); // this test's two sessions: never vacuous
    for (const button of selectButtons) expect((await button.boundingBox())!.height).toBeLessThanOrEqual(32); // VR6-02 compact
    const stateValue = (await fact(panel, "session.state").boundingBox())!; // VR6-03: label and badge share a centre
    const stateLabel = (await fact(panel, "session.state").locator("xpath=preceding-sibling::dt").boundingBox())!;
    expect(Math.abs(centre(stateLabel) - centre(stateValue))).toBeLessThanOrEqual(2);
    // The boxes of a flex row stretch to one height, so their centres coincide whatever `align-items` says; the label's
    // TEXT and the badge are what a reader sees: their centres must agree too (VR6-03, 2 px).
    const seen = await fact(panel, "session.state").evaluate((value) => {
      const label = value.previousElementSibling as HTMLElement;
      const range = document.createRange();
      range.selectNodeContents(label.firstChild ?? label);
      const text = range.getBoundingClientRect();
      const badge = (value.querySelector(".badge") ?? value).getBoundingClientRect();
      return { text: text.y + text.height / 2, badge: badge.y + badge.height / 2 };
    });
    expect(Math.abs(seen.text - seen.badge)).toBeLessThanOrEqual(2);
    const socketValue = (await fact(panel, "session.debug.socketPath").boundingBox())!; // VR5-03: the placeholder is on the label's line
    const socketLabel = (await fact(panel, "session.debug.socketPath").locator("xpath=preceding-sibling::dt").boundingBox())!;
    expect(Math.abs(centre(socketLabel) - centre(socketValue))).toBeLessThanOrEqual(4);
    await capture(page, panel, "stop-notice");
    await expect(panel.getByRole("button", { name: "Stop session", exact: true })).toBeDisabled();
    const after = await xdx(launcher, workspace, ["status", "--run-id", runId]);
    expect(after.code).toBe(0);
    expect([after.value.result.state, after.value.result.cleanup, after.value.result.stopReason]).toEqual(["stopped", "released", "user-stop"]);
    await keyboardActivate(page, panel.getByRole("button", { name: "Dismiss stop notice" }));
    await expect(notice).toHaveCount(0);
    // Review X8R2-05: Stop is disabled now, so focus returns to the section heading (not to <body>).
    await expect(panel.getByRole("heading", { name: "Selected session" })).toBeFocused();
  } finally {
    await context.close();
    await closeGdb(gdb);
  }
});

test("UI-05 a Stop pressed on a stale view sends no request and says so", async ({ browser }) => {
  test.setTimeout(300000);
  const { launcher, workspace, projectId } = fixture!;
  const started = await xdx(launcher, workspace, ["debug"]);
  expect(started.code, JSON.stringify(started.value)).toBe(0);
  const runId = started.value.result.runId as string;
  const { context, page } = await workspacePage(browser);
  // Fault injection: after the first projection, the page keeps receiving that (stale, "ready") projection.
  let stale: string | undefined;
  await page.route(new RegExp(`/api/v1/dx/runs/${runId}/session`), async (route) => {
    if (stale === undefined) {
      const response = await route.fetch();
      stale = await response.text();
      return route.fulfill({ response, body: stale });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: stale });
  });
  const commands: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().includes(`/runs/${runId}/commands`)) commands.push(request.url());
  });
  try {
    await page.goto(`/?project=${encodeURIComponent(projectId)}&run=${encodeURIComponent(runId)}`);
    const panel = developerPanel(page);
    await expect(fact(panel, "session.state")).toHaveAttribute("data-token", /^(ready|running)$/, { timeout: 30000 });
    await expect(panel.getByRole("button", { name: "Stop session", exact: true })).toBeEnabled();
    // The session is stopped from the CLI; the page still shows the stale state.
    const stopped = await xdx(launcher, workspace, ["stop"]);
    expect(stopped.code, JSON.stringify(stopped.value)).toBe(0);
    await keyboardActivate(page, panel.getByRole("button", { name: "Stop session", exact: true }));
    const notice = panel.getByRole("status").filter({ hasText: "no stop request was sent" });
    await expect(notice).toHaveText(/^The session is (stopped|failed|stopping); no stop request was sent\.$/);
    await expect(notice).toBeFocused();
    expect(commands).toEqual([]);
  } finally {
    await context.close();
  }
});

test("UI-05 a refused Stop is one request, reported as Studio's refusal, and its notice stays with its session", async ({ browser }) => {
  test.setTimeout(300000);
  const { launcher, workspace, projectId } = fixture!;
  const started = await xdx(launcher, workspace, ["debug"]);
  expect(started.code, JSON.stringify(started.value)).toBe(0);
  const runId = started.value.result.runId as string;
  const { context, page } = await workspacePage(browser);
  // Fault injection (review X8R2-03): Studio's answer to the stop command is replaced by a 409 STATE_CONFLICT.
  const posts: string[] = [];
  await page.route(new RegExp(`/api/v1/runs/${runId}/commands`), async (route) => {
    posts.push(route.request().method());
    await route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ code: "STATE_CONFLICT", message: "The run changed state." }) });
  });
  try {
    await page.goto(`/?project=${encodeURIComponent(projectId)}&run=${encodeURIComponent(runId)}`);
    const panel = developerPanel(page);
    await expect(fact(panel, "session.state")).toHaveAttribute("data-token", /^(ready|running)$/, { timeout: 30000 });
    await keyboardActivate(page, panel.getByRole("button", { name: "Stop session", exact: true }));
    const refusal = panel.getByRole("status").filter({ hasText: "Studio refused the stop request" });
    await expect(refusal).toHaveText("Studio refused the stop request (STATE_CONFLICT); this request stopped nothing. The state below is current.");
    await expect(refusal).toBeFocused();
    await page.waitForTimeout(2000); // no retry follows
    expect(posts).toEqual(["POST"]);
    await expect(fact(panel, "session.state")).toHaveAttribute("data-token", /^(ready|running)$/);
    // Review X8R2-01: under another selected session the notice is not shown.
    const other = panel.getByRole("table", { name: "Developer sessions" }).getByRole("button", { name: /^Select: session / }).first();
    await other.click();
    await expect(fact(panel, "session.runId")).not.toHaveText(runId);
    await expect(panel.getByRole("status").filter({ hasText: "Studio refused" })).toHaveCount(0);
  } finally {
    await context.close();
    const stopped = await xdx(launcher, workspace, ["stop"]);
    expect(stopped.code, JSON.stringify(stopped.value)).toBe(0);
  }
});

test("UI-05 a Stop still in flight when another session is selected leaves its outcome with its own session", async ({ browser }) => {
  // Review X9-06: the selection changes while the stop request is pending; its outcome (here a refusal) must not
  // appear under the newly selected session, and focus must stay where the user put it.
  test.setTimeout(300000);
  const { launcher, workspace, projectId } = fixture!;
  // Another (ended) session of the project to select, so the case does not depend on earlier cases.
  const earlier = await xdx(launcher, workspace, ["debug"]);
  expect(earlier.code, JSON.stringify(earlier.value)).toBe(0);
  expect((await xdx(launcher, workspace, ["stop"])).code).toBe(0);
  const started = await xdx(launcher, workspace, ["debug"]);
  expect(started.code, JSON.stringify(started.value)).toBe(0);
  const runId = started.value.result.runId as string;
  const { context, page } = await workspacePage(browser);
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  let pending = false;
  const posts: string[] = [];
  await page.route(new RegExp(`/api/v1/runs/${runId}/commands`), async (route) => {
    posts.push(route.request().method());
    pending = true;
    await held;
    await route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ code: "STATE_CONFLICT", message: "The run changed state." }) });
  });
  try {
    await page.goto(`/?project=${encodeURIComponent(projectId)}&run=${encodeURIComponent(runId)}`);
    const panel = developerPanel(page);
    await expect(fact(panel, "session.state")).toHaveAttribute("data-token", /^(ready|running)$/, { timeout: 30000 });
    await panel.getByRole("button", { name: "Stop session", exact: true }).click();
    await expect.poll(() => pending, { timeout: 15000 }).toBe(true);
    const other = panel.getByRole("table", { name: "Developer sessions" }).getByRole("button", { name: /^Select: session / }).first();
    const otherName = await other.getAttribute("aria-label");
    const otherId = otherName!.replace(/^Select: session /, "");
    await other.click(); // while the stop request is still pending
    await expect(fact(panel, "session.runId")).toHaveText(otherId);
    release();
    await expect.poll(() => posts.length).toBe(1);
    await page.waitForTimeout(2000); // the held response has been delivered and handled
    await expect(panel.getByRole("status").filter({ hasText: "Studio refused" })).toHaveCount(0);
    await expect(panel.getByRole("button", { name: `Selected: session ${otherId}`, exact: true })).toBeFocused();
    await expect(fact(panel, "session.runId")).toHaveText(otherId);
  } finally {
    release();
    await context.close();
    const stopped = await xdx(launcher, workspace, ["stop"]);
    expect(stopped.code, JSON.stringify(stopped.value)).toBe(0);
  }
});

test("UI-07 a formal reference project keeps the unchanged hardware verification panel (no lane badge, no developer panel)", async ({ browser }) => {
  const { context, page } = await workspacePage(browser);
  try {
    await page.goto("/");
    await expect(page.getByRole("button", { name: "X-Verse Studio home", exact: true })).toBeVisible();
    const before = await page.evaluate(() => localStorage.getItem("studio.projectId"));
    await page.getByRole("button", { name: "X-Verse Studio home", exact: true }).click();
    await page.locator(".example-card", { hasText: "M55 + RTL reference" }).click();
    await expect.poll(() => page.evaluate(() => localStorage.getItem("studio.projectId"))).not.toBe(before);
    await page.getByRole("tab", { name: /Deployment/ }).click();
    const formal = page.getByRole("region", { name: /Hardware verification · M55/ });
    await expect(formal).toBeVisible({ timeout: 30000 });
    await expect(formal.getByText("Read-only: fixed by the admitted reference profile.").first()).toBeVisible({ timeout: 30000 });
    await expect(developerPanel(page)).toHaveCount(0);
    await expect(page.getByText("Developer lane", { exact: true })).toHaveCount(0);
    await expect(page.locator(".hardware-lane-badge")).toHaveCount(0);
  } finally {
    await context.close();
  }
});

test("UI-08 an invalid deep link shows a notice and selects nothing", async ({ browser }) => {
  const { launcher, workspace, projectId } = fixture!;
  const { context, page } = await workspacePage(browser);
  try {
    // Another project's run id under this project: a mismatch, as is an unknown project or a malformed id.
    const other = await page.request.post("/api/v1/projects", {
      headers: { Origin: launcher.origin, "X-CSRF-Token": (await (await page.request.get("/api/v1/session")).json()).csrfToken },
      data: { name: "Unrelated project" },
    });
    expect(other.status()).toBeLessThan(300);
    const runId = (await runsOf(page, projectId))[0].runId as string;
    const otherId = (await other.json()).projectId as string;
    await page.goto("/");
    for (const query of [
      `project=does-not-exist&run=${encodeURIComponent(runId)}`,
      `project=${encodeURIComponent(otherId)}&run=${encodeURIComponent(runId)}`,
      `project=${encodeURIComponent(projectId)}&run=run-unknown`,
      `project=${encodeURIComponent(projectId)}&run=..%2Fetc`,
    ]) {
      await page.evaluate(() => {
        localStorage.removeItem("studio.projectId");
        localStorage.removeItem("studio.lastRun");
      });
      await page.goto(`/?${query}`);
      await expect(page.getByText("The link names a project or session that is not available on this Studio; nothing was selected.")).toBeVisible({ timeout: 30000 });
      await expect(page).toHaveURL(launcher.origin + "/");
      await expect(page.getByRole("heading", { name: "Start with an example", exact: true })).toBeVisible();
      expect(await page.evaluate(() => localStorage.getItem("studio.projectId"))).toBeNull();
      expect(await page.evaluate(() => localStorage.getItem("studio.lastRun"))).toBeNull();
      await expect(developerPanel(page)).toHaveCount(0);
    }
    // Review X8-04: a previously saved (valid) project stays closed when the link is invalid (E-21 (2)).
    await page.evaluate((id) => localStorage.setItem("studio.projectId", id), projectId);
    await page.goto(`/?project=does-not-exist&run=${encodeURIComponent(runId)}`);
    await expect(page.getByText("The link names a project or session that is not available on this Studio; nothing was selected.")).toBeVisible({ timeout: 30000 });
    await expect(page.getByRole("heading", { name: "Start with an example", exact: true })).toBeVisible();
    await expect(page.getByRole("tab", { name: /Deployment/ })).toHaveCount(0);
    await expect(developerPanel(page)).toHaveCount(0);
    expect(await page.evaluate(() => localStorage.getItem("studio.lastRun"))).toBeNull();
    // Without a link the same saved project opens as before (the control case).
    await page.goto("/");
    await expect(page.getByRole("tab", { name: /Deployment/ })).toBeVisible({ timeout: 30000 });
    expect((await xdx(launcher, workspace, ["status", "--run-id", runId])).code).toBe(0);
  } finally {
    await context.close();
  }
});

test("UI-09 a stranded run and a fenced developer owner are shown with the restart remedy (launcher SIGKILL during a session, relaunch)", async ({ browser }) => {
  test.setTimeout(300000);
  // Fault injection (DX-AC11 (h), as NS-17): a second dev launcher is killed with SIGKILL while a debug session is
  // live; the relaunch on the same data root reports that run as stranded (`unknown`).
  const first = await launch(path.join(fixture!.base, "studio-strand"));
  const workspace = path.join(fixture!.base, "ws-strand");
  const projectId = await initWorkspace(first, workspace);
  const socketDirectory = path.dirname(JSON.parse(readFileSync(path.join(workspace, ".xverse-dx", "config.json"), "utf8")).socketPath);
  const started = await xdx(first, workspace, ["debug"]);
  expect(started.code, JSON.stringify(started.value)).toBe(0);
  const strandedId = started.value.result.runId as string;
  const oldRoot = started.value.result.runtimeRootName as string;
  first.child.kill("SIGKILL");
  await new Promise<void>((resolve) => (first.child.exitCode !== null || first.child.signalCode !== null ? resolve() : first.child.once("exit", () => resolve())));
  const second = await launch(path.join(fixture!.base, "studio-strand-2"), first);
  try {
    // Fixture: the new launch's claim ledger names an unresolved claim before the owner first reads it (the
    // condition the owner fences on, as in OW-02); the launcher, routes and UI are real.
    const parent = path.join(second.data, "platform-runtime", "renode.verilator.dev");
    const roots = readdirSync(parent).filter((name) => /^l-\d{8}T\d{6}Z-[0-9a-f]{8}$/.test(name) && name !== oldRoot);
    expect(roots).toHaveLength(1);
    writeFileSync(
      path.join(parent, roots[0], "owner-claims.json"),
      JSON.stringify({ claims: [{ runId: "run-e2e-unresolved", status: "unresolved" }], providerId: "renode.verilator.dev", schemaVersion: "xverse.rtl-dev-owner-claims/1.0" }),
      { mode: 0o600, flag: "wx" },
    );
    const storageState = await bootstrapState(browser, second);
    const context = await browser.newContext({ baseURL: second.origin, storageState });
    try {
      const page = await context.newPage();
      await page.goto(`/?project=${encodeURIComponent(projectId)}&run=${encodeURIComponent(strandedId)}`);
      await expect(page).toHaveURL(second.origin + "/");
      const panel = developerPanel(page);
      await expect(panel).toBeVisible({ timeout: 30000 });
      const lane = await (await page.request.get("/api/v1/dx/status")).json();
      expect([lane.ownerState, lane.ownerCode]).toEqual(["fenced", "RTL_DEV_OWNER_RECOVERY_REQUIRED"]);
      expect(lane.strandedRuns).toBe(1);
      const alert = panel.locator(".dx-fenced");
      await expect(alert).toBeVisible({ timeout: 20000 });
      await expect(alert).toHaveAttribute("role", "alert");
      await expect(alert).toContainText("Developer owner fenced for this launch (RTL_DEV_OWNER_RECOVERY_REQUIRED)");
      await expect(alert).toContainText(RESTART_REMEDY);
      await expect(fact(panel, "status.ownerState")).toHaveText("fenced");
      await expect(fact(panel, "status.ownerCode")).toHaveText("RTL_DEV_OWNER_RECOVERY_REQUIRED");
      await expect(fact(panel, "status.devClaims.remaining")).toHaveText(`${lane.devClaims.remaining} of 128`);
      await expect(fact(panel, "status.strandedRuns")).toHaveText("1");
      await capture(page, panel, "fenced-owner-stranded-run");
      // The stranded run itself is shown as Studio reports it, with no Stop offered.
      await expect(fact(panel, "session.runId")).toHaveText(strandedId);
      await expect(fact(panel, "session.state")).toHaveAttribute("data-token", "unknown");
      await expect(panel.locator("#dx-stop-reason")).toHaveText("Stop is unavailable: the session state is unknown."); // VR4-02
      await expect(panel.getByRole("button", { name: "Stop session", exact: true })).toBeDisabled();
    } finally {
      await context.close();
    }
  } finally {
    await shutdown(second.child);
    // Review X8R2-02: the killed launch cannot remove its session's socket directory; the case removes it.
    rmSync(socketDirectory, { recursive: true, force: true });
    expect(existsSync(socketDirectory)).toBe(false);
  }
});
