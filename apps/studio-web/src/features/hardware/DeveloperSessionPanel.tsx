import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, items, mutationKey } from "../../api/client";
import type { Project, Run } from "../../api/types";
import type { DoAction } from "../../app/App";
import { Badge, Icon, statusTone } from "../../app/ui";
import {
  DX_PROVIDER_ID,
  DX_RESTART_REMEDY,
  DX_TERMINAL_STATES,
  dxSettled,
  readDxSession,
  readDxStatus,
  type DxSession,
  type DxStatus,
} from "./dxApi";
import { LaneBadge } from "./HardwareVerificationPanel";
import "./hardware.css";

/*
 * Developer session panel (platform 025 design.md §7.11, tasks.md DX-T008). Read-only view of the
 * developer lane of one project: lane status (owner, runtime root, remaining claims, pause
 * qualification, stranded runs), the project's developer sessions and the closed projection of the
 * selected one. The only action is Stop, sent through Studio's existing run command route. Observed
 * mailbox words are exploratory observations: no firmware verdict or case assessment exists here.
 */
const STATUS_POLL_MS = 5000;
const SESSION_POLL_MS = 1000;
// Studio's stop command is legal only in these run states (Studio's command admission; review X8-03).
const STOPPABLE = ["preparing", "ready", "running"];
const PAUSE_MODES: [keyof NonNullable<DxStatus["pauseQualification"]>, string][] = [
  ["breakpointHalt", "Breakpoint halt"],
  ["instructionStep", "Instruction step"],
  ["pendingIrqHalt", "Halt with a pending IRQ"],
  ["stepWithPendingIrq", "Step with a pending IRQ"],
];

function hex32(value: number) {
  return "0x" + value.toString(16).padStart(8, "0");
}
function errorText(error: unknown) {
  if (error instanceof ApiError) return `${error.code}: ${error.message}`;
  return error instanceof Error ? error.message : "The request failed.";
}
/** One fact; identifiers and digests are shown verbatim in monospace below their label (visual reviews V-06,
 * VR2-04). An enumerated API token (`token`) is shown as words (`not_started` and `not-started` both read "not
 * started", VR2-08); the exact token stays in `data-token` and the tooltip. */
const LONG_VALUE = 30; // characters; a longer value sits below its label (visual reviews VR3-03, VR4-03)
// VR5-03 (DX-T010): every monospace identifier sits below its label, so adjacent identifier rows share one layout;
// only a placeholder ("none") stays inline. Other values follow the length rule.
const PLACEHOLDERS = new Set(["", "none", "not applicable", "…"]);

function Fact({ id, label, mono, valueText, token, labelNote, children }: { id: string; label: ReactNode; mono?: boolean; valueText?: string; token?: string | null; labelNote?: string; children?: ReactNode }) {
  const content = children ?? (token === undefined ? null : tokenText(token));
  // The value's text decides the layout: identifiers, digests and other values longer than LONG_VALUE characters sit
  // below their label, left aligned; short values (also short identifiers such as "none") stay inline.
  const measured = valueText ?? (typeof content === "string" || typeof content === "number" ? String(content) : "");
  const long = mono ? !PLACEHOLDERS.has(measured.trim()) : measured.length > LONG_VALUE;
  const className = [mono ? "dx-mono" : "", long ? "dx-long" : ""].filter(Boolean).join(" ") || undefined;
  return (
    <div>
      {/* VR4-04: the explanation is part of the label for every user (visually hidden), not only a hover title;
          VR5-04: one clause after a colon, without repeating the visible label. */}
      <dt title={labelNote}>
        {label}
        {labelNote && <span className="dx-visually-hidden">: {labelNote}</span>}
      </dt>
      <dd data-fact={id} data-token={token ?? undefined} title={token ?? undefined} className={className}>
        {mono ? <code>{content}</code> : content}
      </dd>
    </div>
  );
}
function tokenText(value: string | null | undefined) {
  return value === null || value === undefined ? "none" : value.replace(/[_-]/g, " ");
}
function utcTime(seconds: unknown) {
  return typeof seconds === "number" && Number.isFinite(seconds) ? new Date(seconds * 1000).toISOString().slice(11, 19) + "Z" : null;
}
function text(value: unknown) {
  return value === null || value === undefined ? "none" : String(value);
}

export function DeveloperSessionPanel({
  project,
  run,
  onSelectRun,
  doAction,
}: {
  project: Project;
  run: Run | null;
  onSelectRun: (run: Run) => void;
  doAction: DoAction;
}) {
  const [status, setStatus] = useState<DxStatus | null>(null),
    [statusError, setStatusError] = useState(""),
    [runs, setRuns] = useState<Run[]>([]),
    [runsError, setRunsError] = useState(""),
    [session, setSession] = useState<DxSession | null>(null),
    [sessionError, setSessionError] = useState(""),
    // Review X8R2-01: the notice belongs to the session it was issued for and is shown only under that session.
    [stopNotice, setStopNotice] = useState<{ runId: string; text: string } | null>(null),
    [focusNotice, setFocusNotice] = useState(false),
    [stopping, setStopping] = useState(false),
    [refreshTick, setRefreshTick] = useState(0);
  const selectedId = run && run.projectId === project.projectId && run.providerId === DX_PROVIDER_ID ? run.runId : "";
  const sessionFor = useRef("");
  const noticeRef = useRef<HTMLDivElement | null>(null),
    stopButtonRef = useRef<HTMLButtonElement | null>(null),
    headingRef = useRef<HTMLHeadingElement | null>(null);
  // Review X8-07: after a keyboard Stop the (now disabled) button loses focus; the outcome notice takes it.
  useEffect(() => {
    if (focusNotice && stopNotice && stopNotice.runId === sessionFor.current) {
      noticeRef.current?.focus();
      setFocusNotice(false);
    }
  }, [focusNotice, stopNotice]);

  // Lane status and the project's developer sessions.
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const load = async () => {
      try {
        const value = await readDxStatus(controller.signal);
        if (active) {
          setStatus(value);
          setStatusError("");
        }
      } catch (error) {
        if (active && !controller.signal.aborted) setStatusError(errorText(error));
      }
      try {
        const value = items<Run>(await api(`/runs?projectId=${encodeURIComponent(project.projectId)}`, { signal: controller.signal }));
        if (active) {
          setRuns(value.filter((item) => item.providerId === DX_PROVIDER_ID));
          setRunsError("");
        }
      } catch (error) {
        if (active && !controller.signal.aborted) setRunsError(errorText(error));
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), STATUS_POLL_MS);
    return () => {
      active = false;
      controller.abort();
      clearInterval(timer);
    };
  }, [project.projectId, refreshTick]);

  // The selected session's projection, polled until it is terminal with a decided cleanup.
  useEffect(() => {
    // Review X8-01: the Stop outcome notice survives the refresh that follows Stop; it is cleared only when another
    // session is selected (or dismissed).
    if (sessionFor.current !== selectedId) {
      sessionFor.current = selectedId;
      setSession(null);
      setSessionError("");
      setStopNotice(null);
    }
    if (!selectedId) return;
    let active = true,
      timer: number | undefined;
    const controller = new AbortController();
    const load = async () => {
      let settled = false;
      try {
        const value = await readDxSession(selectedId, controller.signal);
        if (!active) return;
        setSession(value);
        setSessionError("");
        settled = dxSettled(value);
      } catch (error) {
        if (!active || controller.signal.aborted) return;
        setSessionError(errorText(error));
      }
      if (active && !settled) timer = window.setTimeout(() => void load(), SESSION_POLL_MS);
    };
    void load();
    return () => {
      active = false;
      controller.abort();
      if (timer !== undefined) clearTimeout(timer);
    };
  }, [selectedId, refreshTick]);

  /**
   * One stop request (review X8-03): the run is re-read once; when Studio would not accept `stop` in its state, no
   * request is sent and the notice says so; otherwise exactly one command is sent (no retry loop) and a refusal is
   * reported as Studio's answer, never as a stop.
   */
  const stop = useCallback(async (runId: string) => {
    setStopping(true);
    setStopNotice(null);
    let notice = "";
    try {
      const current = await api<Run>(`/runs/${encodeURIComponent(runId)}`);
      const state = String(current.state || "unknown");
      if (!STOPPABLE.includes(state)) {
        notice = `The session is ${state}; no stop request was sent.`;
        return;
      }
      try {
        await api(`/runs/${encodeURIComponent(runId)}/commands`, {
          method: "POST",
          body: { kind: "stop", expectedStateVersion: current.stateVersion },
          key: mutationKey(),
        });
        notice = "Stop requested. The session state and cleanup below are the backend's observations.";
      } catch (error) {
        if (!(error instanceof ApiError && error.status >= 400 && error.status < 500)) throw error;
        notice = `Studio refused the stop request (${error.code}); this request stopped nothing. The state below is current.`;
      }
    } finally {
      setStopping(false);
      if (notice) {
        setStopNotice({ runId, text: notice });
        // Focus moves to the notice only while the stopped session is still the selected one (review X8R2-01).
        setFocusNotice(sessionFor.current === runId);
      }
      setRefreshTick((value) => value + 1);
    }
  }, []);

  const shown = session && session.runId === selectedId ? session : null;
  const shownEnd = shown ? utcTime(runs.find((item) => item.runId === shown.runId)?.endedAt) : null;
  const reasonText = shown
    ? (shown.reasonCodes.length ? shown.reasonCodes.join(", ") : "none") +
      (!DX_TERMINAL_STATES.includes(shown.state) && shown.evidence.status === "pending" && shown.reasonCodes.includes("DX_EVIDENCE_INVALID")
        ? " (evidence pending: it is completed when the session ends)"
        : "")
    : "";
  const notice = stopNotice && stopNotice.runId === selectedId ? stopNotice.text : "";
  const fenced = status?.ownerState === "fenced";
  const canStop = !!shown && STOPPABLE.includes(shown.state) && !stopping;
  return (
    <section className="panel hardware-panel dx-panel" aria-labelledby="dx-panel-heading">
      <div className="section-heading">
        <div>
          <h3 id="dx-panel-heading">Developer session · M55 + APB3 virtual HDK</h3>
          <LaneBadge />
          <p>
            Sessions are started and debugged with <code>xverse-dx</code>; this panel observes them. Observations are exploratory and never a
            verification verdict.
          </p>
        </div>
        <button className="button" onClick={() => setRefreshTick((value) => value + 1)}>
          <Icon name="refresh" />
          Refresh
        </button>
      </div>

      {fenced && (
        <div className="notice error dx-fenced" role="alert">
          <Icon name="info" />
          <div>
            <strong>Developer owner fenced for this launch ({text(status?.ownerCode)})</strong>
            <p>{DX_RESTART_REMEDY}</p>
          </div>
        </div>
      )}

      <div className="hardware-grid">
        <section aria-labelledby="dx-lane-heading">
          <h4 id="dx-lane-heading">Lane status (this launch)</h4>
          {statusError && <p className="hardware-status danger" role="alert">{statusError}</p>}
          {status && (
            <dl className="key-values dx-facts">
              {/* Visual review V-09: lane availability and owner state in one row (a fenced owner beside "available"
                  read as healthy); each value keeps its own fact id. */}
              <div>
                <dt>Lane · owner state</dt>
                <dd>
                  <span data-fact="status.available">
                    {!status.available
                      ? `lane unavailable (${text(status.unavailableCode)})`
                      : status.ownerState === "fenced"
                        ? "lane enrolled, no new sessions"
                        : "lane available"}
                  </span>
                  {" · owner "}
                  <span data-fact="status.ownerState">
                    <Badge tone={status.ownerState === "fenced" ? "danger" : statusTone(status.ownerState === "available" ? "ready" : "unknown")}>
                      {text(status.ownerState)}
                    </Badge>
                  </span>
                </dd>
              </div>
              {status.ownerCode && (
                <Fact id="status.ownerCode" label="Owner code">
                  {status.ownerCode}
                </Fact>
              )}
              <Fact mono id="status.runtimeRoot" label="Runtime root (this launch)">
                {text(status.runtimeRoot?.name)}
              </Fact>
              <Fact id="status.devClaims.remaining" label="Remaining claims (this root)">
                {status.devClaims ? (
                  <Badge tone={status.devClaims.remaining <= 8 ? "warning" : "neutral"}>
                    {`${status.devClaims.remaining} of ${status.devClaims.maximum}`}
                  </Badge>
                ) : (
                  "none"
                )}
              </Fact>
              <Fact id="status.strandedRuns" label="Stranded runs">
                <Badge tone={status.strandedRuns > 0 ? "warning" : "neutral"}>{status.strandedRuns}</Badge>
              </Fact>
              <Fact mono id="status.activeSessionRunId" label="Active session">
                {text(status.activeSessionRunId)}
              </Fact>
              <Fact id="status.hdk" label="Virtual HDK">
                {status.hdk ? `${status.hdk.hdkId} ${status.hdk.version}` : "none"}
              </Fact>
              <Fact mono id="status.installationDigest" label="Installation digest">
                {text(status.installationDigest)}
              </Fact>
            </dl>
          )}
          {status && status.strandedRuns > 0 && (
            <p className="hint dx-warning">
              {status.strandedRuns === 1 ? "A stranded run occupies" : `${status.strandedRuns} stranded runs occupy`} one of
              Studio's active-run slots each; settle them offline (<code>xverse-studio-dx --dx-settle-dead-dev-runs</code>).
            </p>
          )}
        </section>

        <section aria-labelledby="dx-runs-heading">
          <h4 id="dx-runs-heading">Developer sessions of this project</h4>
          {runsError && <p className="hardware-status danger" role="alert">{runsError}</p>}
          {runs.length ? (
            <table className="dx-table" aria-label="Developer sessions">
              <caption className="hint">The selected row shows its session state, as below; other rows show Studio's run record.</caption>
              <thead>
                <tr>
                  <th scope="col">Run</th>
                  <th scope="col" title="The selected session's row shows its session state (as in the detail below); other rows show Studio's run record">State</th>
                  <th scope="col">Selection</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((item) => {
                  const selected = item.runId === selectedId;
                  return (
                    <tr key={item.runId} aria-current={selected ? "true" : undefined} className={selected ? "selected" : undefined}>
                      {/* Visual review V-01/V-02: the ID verbatim (no header styling), truncated with its full text kept;
                          the cleanup column is gone (V-03): cleanup is shown once, in the projection's vocabulary. */}
                      <td className="dx-run-id">
                        <code title={item.runId}>{item.runId}</code>
                      </td>
                      {/* Visual review VR2-02: the selected row shows the session projection's state, so the table and
                          the detail never disagree; other rows show Studio's run record (refreshed every 5 s). */}
                      <td
                        data-row-state={selected && shown ? "session" : "run-record"}
                        title={selected && shown ? "Session state (as in the detail below)" : "Studio's run record state"}
                      >
                        <Badge tone={statusTone(selected && shown ? shown.state : item.state)}>
                          {tokenText(selected && shown ? shown.state : (item.state as string | undefined))}
                        </Badge>
                        {/* VR4-04: the source is announced to every user, not only in the hover title */}
                        <span className="dx-visually-hidden">{selected && shown ? " (session state)" : " (run record)"}</span>
                      </td>
                      <td>
                        <button
                          className="button"
                          aria-pressed={selected}
                          aria-label={`${selected ? "Selected" : "Select"}: session ${item.runId}`}
                          onClick={() => onSelectRun(item)}
                        >
                          {selected ? "Selected" : "Select"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            !runsError && <p className="hint">No developer session yet. Start one with <code>xverse-dx run</code> or <code>xverse-dx debug</code>.</p>
          )}
          {status?.pauseQualification && (
            <table className="dx-table" aria-label="Pause qualification">
              <thead>
                <tr>
                  <th scope="col">Pause mode</th>
                  <th scope="col">Qualification</th>
                </tr>
              </thead>
              <tbody>
                {PAUSE_MODES.map(([key, label]) => (
                  <tr key={key}>
                    <th scope="row">{label}</th>
                    <td data-fact={`status.pauseQualification.${key}`}>
                      <Badge tone={status.pauseQualification![key] === "qualified" ? "success" : "warning"}>{status.pauseQualification![key]}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>

      {selectedId && (
        <section className="dx-session" aria-labelledby="dx-session-heading">
          <div className="section-heading">
            <h4 id="dx-session-heading" tabIndex={-1} ref={headingRef}>
              Selected session
            </h4>
            <button
              ref={stopButtonRef}
              className="button danger-button"
              disabled={!canStop}
              aria-describedby="dx-stop-reason"
              onClick={() => void doAction("Stopping developer session", () => stop(selectedId))}
            >
              <Icon name="stop" />
              Stop session
            </button>
          </div>
          <p id="dx-stop-reason" className="hint">
            {canStop
              ? "Stop ends the session and releases the sandbox; an attached debugger is disconnected."
              : stopping
                ? "A stop request is being sent."
                : shown && DX_TERMINAL_STATES.includes(shown.state)
                  ? "This session has ended."
                  : shown && shown.state === "unknown"
                    ? "Stop is unavailable: the session state is unknown."
                    : "Stop is available while the session is preparing, ready or running."}
          </p>
          {/* A live region kept mounted while a session is selected; only its text changes (review X8R2-05). */}
          <div
            className={notice ? "hardware-status dx-stop-notice" : "dx-stop-status-empty"}
            role="status"
            tabIndex={-1}
            ref={noticeRef}
          >
            {notice && (
              <>
                <span>{notice}</span>
                <button
                  className="button"
                  aria-label="Dismiss stop notice"
                  onClick={() => {
                    setStopNotice(null);
                    // Focus returns to Stop when it is available, else to the section heading (review X8R2-05).
                    const target = stopButtonRef.current && !stopButtonRef.current.disabled ? stopButtonRef.current : headingRef.current;
                    target?.focus();
                  }}
                >
                  <Icon name="close" size={13} />
                </button>
              </>
            )}
          </div>
          {sessionError && <p className="hardware-status danger" role="alert">{sessionError}</p>}
          {!shown && !sessionError && <p className="hint">Loading the session projection…</p>}
          {shown && (
            <div className="hardware-grid">
              <section aria-labelledby="dx-state-heading">
                <h5 id="dx-state-heading">State</h5>
                <dl className="key-values dx-facts">
                  <Fact mono id="session.runId" label="Run">{shown.runId}</Fact>
                  <Fact id="session.sessionKind" label="Session kind" token={shown.sessionKind} />
                  <Fact id="session.state" label="State" token={shown.state}>
                    <Badge tone={statusTone(shown.state)}>{tokenText(shown.state)}</Badge>
                  </Fact>
                  <Fact id="session.readiness" label="Readiness" token={shown.readiness.status}>
                    {tokenText(shown.readiness.status)}
                    {shown.readiness.reason ? ` (${shown.readiness.reason})` : ""}
                  </Fact>
                  <Fact id="session.stopReason" label="Stop reason" token={shown.stopReason ?? null} />
                  <Fact id="session.cleanup" label="Cleanup" token={shown.cleanup} />
                  <Fact id="session.reasonCodes" label="Reason codes" valueText={reasonText}>
                    {shown.reasonCodes.length ? shown.reasonCodes.join(", ") : "none"}
                    {/* Visual review VR2-08: on a live session the evidence is incomplete by design until it ends. */}
                    {!DX_TERMINAL_STATES.includes(shown.state) && shown.evidence.status === "pending" && shown.reasonCodes.includes("DX_EVIDENCE_INVALID")
                      ? " (evidence pending: it is completed when the session ends)"
                      : ""}
                  </Fact>
                </dl>
              </section>
              <section aria-labelledby="dx-debug-heading">
                <h5 id="dx-debug-heading">Debug</h5>
                <dl className="key-values dx-facts">
                  <Fact id="session.debug.requested" label="Requested" token={shown.debug.requested} />
                  {/* Visual reviews VR2-01, VR3-04: once a debug session has ended, the attach state is the last one
                      observed (the projection keeps it); the label says so and gives the run's end time (Studio's run
                      record), which is the session's end, not the observation's time. */}
                  <Fact
                    id="session.debug.observed"
                    label={
                      shown.sessionKind === "debug" && DX_TERMINAL_STATES.includes(shown.state)
                        ? `Observed (last; session ended ${shownEnd ?? "…"})`
                        : "Observed"
                    }
                    labelNote={
                      shown.sessionKind === "debug" && DX_TERMINAL_STATES.includes(shown.state)
                        ? "attach state seen before the session ended; the time is the run's end time from Studio's run record"
                        : undefined
                    }
                    token={shown.debug.observed}
                  />
                  <Fact id="session.debug.cpuState" label="CPU state">not observed by Studio</Fact>
                  <Fact mono id="session.debug.socketPath" label="GDB socket">{text(shown.debug.attach?.socketPath)}</Fact>
                  <Fact id="session.debug.rejectedConnections" label="Rejected connections">{shown.debug.rejectedConnections}</Fact>
                  <Fact id="session.debug.refusedMmioReads" label="Refused MMIO reads">{shown.debug.refusedMmioReads}</Fact>
                  <Fact id="session.debug.mmioPolicy" label="MMIO debugger reads" token={shown.debug.mmioPolicy} />
                  <Fact id="session.debug.unsupportedPackets" label="Unsupported packets">{shown.debug.unsupportedPackets}</Fact>
                  <Fact id="session.lease" label="Lease">
                    {shown.lease.remainingSeconds === null
                      ? `${shown.lease.budgetSeconds} s budget`
                      : `${shown.lease.remainingSeconds} s of ${shown.lease.budgetSeconds} s left`}
                    {shown.lease.attachTimeoutSeconds === null ? "" : ` · attach within ${shown.lease.attachTimeoutSeconds} s`}
                  </Fact>
                </dl>
              </section>
              <section aria-labelledby="dx-identity-heading">
                <h5 id="dx-identity-heading">Identities</h5>
                <dl className="key-values dx-facts">
                  <Fact mono id="session.projectId" label="Project">{shown.projectId}</Fact>
                  <Fact mono id="session.snapshotId" label="Snapshot">{shown.snapshotId}</Fact>
                  <Fact mono id="session.firmware.sha256" label="Firmware SHA-256">{shown.firmware.sha256}</Fact>
                  <Fact mono id="session.firmware.admissionId" label="Firmware admission">{shown.firmware.admissionId}</Fact>
                  <Fact id="session.firmware.sizeBytes" label="Firmware size">{shown.firmware.sizeBytes} bytes</Fact>
                  <Fact id="session.firmware.source" label="Firmware source">
                    {shown.firmware.source.commit === null
                      ? "not recorded"
                      : `${shown.firmware.source.commit}${shown.firmware.source.dirty === null ? "" : shown.firmware.source.dirty ? " (dirty)" : " (clean)"}`}
                  </Fact>
                  <Fact id="session.hdk" label="Virtual HDK">{`${shown.hdk.hdkId} ${shown.hdk.version}`}</Fact>
                  <Fact mono id="session.hdk.manifestDigest" label="HDK manifest">{shown.hdk.manifestDigest}</Fact>
                  <Fact mono id="session.hdk.modelSha256" label="RTL model SHA-256">{shown.hdk.modelSha256}</Fact>
                  <Fact mono id="session.hdk.installationDigest" label="Installation digest">{shown.hdk.installationDigest}</Fact>
                  <Fact mono id="session.ownerGeneration" label="Owner generation">{shown.ownerGeneration}</Fact>
                  <Fact mono id="session.runtimeRootName" label="Runtime root">{shown.runtimeRootName}</Fact>
                  <Fact id="session.evidence" label="Evidence">
                    {`${text(shown.evidence.sourceId)} · ${shown.evidence.status} · integrity ${shown.evidence.integrity}`}
                  </Fact>
                </dl>
              </section>
              <section aria-labelledby="dx-observation-heading">
                <h5 id="dx-observation-heading">Mailbox observation (exploratory)</h5>
                <dl className="key-values dx-facts">
                  <Fact id="session.observation.status" label="Observation" token={shown.observation.status}>
                    {tokenText(shown.observation.status)}
                    {shown.observation.phase ? ` (${shown.observation.phase})` : ""}
                  </Fact>
                  {shown.observation.words && (
                    <>
                      <Fact id="session.observation.verdictWord" label="Mailbox verdictWord (firmware-written)">{hex32(shown.observation.words.verdictWord)}</Fact>
                      <Fact id="session.observation.irqCount" label="IRQ count">{shown.observation.words.irqCount}</Fact>
                      <Fact id="session.observation.mailboxResult" label="Mailbox result">{hex32(shown.observation.words.mailboxResult)}</Fact>
                      <Fact id="session.observation.stage" label="Stage">{shown.observation.words.stage}</Fact>
                    </>
                  )}
                  <Fact id="session.observation.mmio" label="MMIO">not read</Fact>
                </dl>
                <p className="hint">The firmware's own mailbox words, read once; Studio computes no verdict or assessment for this lane.</p>
              </section>
            </div>
          )}
          {shown && (
            <ul className="hardware-limitations" aria-label="Session limitations">
              {shown.limitations.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          )}
        </section>
      )}
    </section>
  );
}
