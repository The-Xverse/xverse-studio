// DX-T009 r1 L-07 / L-11h driver: runs in the VS Code extension host (extension test runner), presses "F5" through
// vscode.debug.startDebugging with the generated configuration, and records DAP traffic, task exits and checks.
// Modes (DX_L07_MODE): "normal" (DX-AC07 a), "failing" (DX-AC07 b), "hold" (L-11h: attach, then wait for the
// controller to kill the launcher and observe the session end).
const fs = require("fs");
const CONFIG = "X-Verse DX: attach (M55 + RTL reference HDK)";

exports.run = async function () {
  const vscode = require("vscode");
  const out = process.env.DX_L07_OUT, mode = process.env.DX_L07_MODE, control = process.env.DX_L07_CONTROL;
  const t0 = Date.now(), events = [], result = { mode, checks: {}, tasks: [], taskStarts: [], stops: [], repl: [] };
  const save = () => fs.writeFileSync(out, JSON.stringify({ ...result, events }, null, 1));
  const rec = (entry) => { events.push({ t: Date.now() - t0, ...entry }); save(); };
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  let stopWaiters = [], outputText = "", terminated = null;

  const ext = vscode.extensions.getExtension("marus25.cortex-debug");
  const installed = process.env.DX_L07_EXTS;  // the fresh profile's extensions directory (built-ins are not listed)
  result.extensions = vscode.extensions.all.filter((e) => e.extensionPath.startsWith(installed + "/"))
    .map((e) => `${e.id}@${e.packageJSON.version}`).sort();
  await ext.activate();
  rec({ step: "cortex-debug activated", version: ext.packageJSON.version });

  vscode.tasks.onDidStartTask((e) => { result.taskStarts.push(e.execution.task.name); rec({ task: "start", name: e.execution.task.name }); });
  vscode.tasks.onDidEndTaskProcess((e) => { result.tasks.push({ name: e.execution.task.name, exitCode: e.exitCode }); rec({ task: "end", name: e.execution.task.name, exitCode: e.exitCode }); });
  vscode.debug.onDidTerminateDebugSession((s) => { terminated = Date.now() - t0; rec({ step: "debug session terminated", name: s.name }); });
  vscode.debug.registerDebugAdapterTrackerFactory("cortex-debug", {
    createDebugAdapterTracker() {
      return {
        onWillReceiveMessage(m) {
          if (m.type === "request") rec({ dap: "request", command: m.command, arguments: ["evaluate", "setFunctionBreakpoints", "next", "continue"].includes(m.command) ? m.arguments : undefined });
        },
        onDidSendMessage(m) {
          if (m.type === "event" && m.event === "output") { outputText += m.body.output; rec({ dap: "output", category: m.body.category, output: m.body.output.slice(0, 400) }); }
          else if (m.type === "event") { rec({ dap: "event", event: m.event, body: m.event === "stopped" || m.event === "terminated" ? m.body : undefined }); if (m.event === "stopped") { const w = stopWaiters; stopWaiters = []; w.forEach((f) => f(m.body)); } }
          else if (m.type === "response") rec({ dap: "response", command: m.command, success: m.success, message: m.message, body: ["evaluate", "stackTrace", "setFunctionBreakpoints"].includes(m.command) ? m.body : undefined });
        },
        onError(error) { rec({ dap: "error", error: String(error) }); },
        onExit(code, signal) { rec({ dap: "exit", code, signal }); },
      };
    },
  });
  const nextStop = (ms) => new Promise((resolve) => { const timer = setTimeout(() => resolve(null), ms); stopWaiters.push((body) => { clearTimeout(timer); resolve(body); }); });
  const top = async (session, threadId) => {
    const trace = await session.customRequest("stackTrace", { threadId, startFrame: 0, levels: 1 });
    const frame = trace.stackFrames[0];
    // Cortex-Debug names a frame `<function>@<pc>`
    return { name: frame.name, function: frame.name.split("@")[0], line: frame.line, source: frame.source && frame.source.name, id: frame.id };
  };
  const folder = vscode.workspace.workspaceFolders[0];
  const firstStop = nextStop(180000);
  const started = await vscode.debug.startDebugging(folder, CONFIG);
  rec({ step: "startDebugging", started });
  result.checks.started = started;
  if (mode === "failing") {
    await sleep(8000);
    result.checks.activeSession = vscode.debug.activeDebugSession ? vscode.debug.activeDebugSession.name : null;
    save();
    return;
  }
  const stop0 = await firstStop;
  const session = vscode.debug.activeDebugSession;
  result.stops.push(stop0);
  if (!stop0 || !session) { result.checks.error = "no first stop"; save(); return; }
  const threadId = stop0.threadId || 1;
  result.checks.firstStopFrame = await top(session, threadId);
  outputText = "";
  const memory = await session.customRequest("evaluate", { expression: "x/4wx 0x20000000", context: "repl", frameId: result.checks.firstStopFrame.id });
  await sleep(500);
  result.repl.push({ expression: "x/4wx 0x20000000", response: memory, output: outputText });
  const words = (outputText.match(/0x20000000[^:]*:\s*((?:0x[0-9a-f]+\s*){4})/i) || [])[1];
  result.checks.firstStopMailbox = words ? words.trim().split(/\s+/) : null;
  if (mode === "hold") {
    fs.writeFileSync(control + ".attached", String(Date.now()));
    rec({ step: "attached; waiting for the controller" });
    let end = Date.now() + 120000;
    while (!fs.existsSync(control + ".killed") && Date.now() < end) await sleep(100);
    // The target is halted, so GDB notices the closed connection only on its next request: the developer's next
    // action (Continue) is what makes the IDE see that the session is gone.
    rec({ step: "launcher killed; Continue" });
    try { await session.customRequest("continue", { threadId }); } catch (error) { rec({ step: "continue refused", error: String(error) }); }
    end = Date.now() + 60000;
    while (terminated === null && Date.now() < end) await sleep(100);
    result.checks.terminatedAfterMs = terminated;
    if (terminated === null) { result.checks.stopDebuggingNeeded = true; await vscode.debug.stopDebugging(session); }
    await sleep(15000); // the postDebugTask (xverse-dx stop) runs and exits
    save();
    return;
  }
  vscode.debug.addBreakpoints([new vscode.FunctionBreakpoint("main")]);
  await sleep(1500);
  let stop = nextStop(60000);
  await session.customRequest("continue", { threadId });
  const atMain = await stop; result.stops.push(atMain);
  result.checks.mainFrame = atMain ? await top(session, threadId) : null;
  stop = nextStop(60000);
  await session.customRequest("next", { threadId });
  const stepped = await stop; result.stops.push(stepped);
  result.checks.stepFrame = stepped ? await top(session, threadId) : null;
  vscode.debug.addBreakpoints([new vscode.FunctionBreakpoint("IP_IRQHandler")]);
  await sleep(1500);
  let irqHits = 0;
  stop = nextStop(60000);
  await session.customRequest("continue", { threadId });
  let hit = await stop; result.stops.push(hit);
  while (hit) {
    const frame = await top(session, threadId);
    if (frame.function === "IP_IRQHandler") irqHits += 1;
    rec({ step: "stop", frame });
    stop = nextStop(8000);
    await session.customRequest("continue", { threadId });
    hit = await stop; if (hit) result.stops.push(hit);
    if (result.stops.length > 12) break;
  }
  result.checks.irqHits = irqHits;
  await vscode.debug.stopDebugging(session);
  const end = Date.now() + 30000;
  while (terminated === null && Date.now() < end) await sleep(100);
  await sleep(10000); // postDebugTask
  result.checks.terminated = terminated !== null;
  save();
};
