import { useEffect, useState } from "react";
import { ApiError, readHardwareResult } from "../../api/client";
import type { Data, Run } from "../../api/types";
import { Badge, Icon, Json, KeyValues, statusTone } from "../../app/ui";
import { HardwareArtifactsPanel } from "./HardwareArtifactsPanel";
import { RTL_PROFILE_NAMESPACE, isToken, parseSource } from "./HardwareVerificationPanel";
import "./hardware.css";

/*
 * Typed hardware result presentation (platform 024 runtime-and-evidence.md "Result model"). Every value
 * shown comes from the read-only GET /runs/{runId}/hardware-result projection; when it is absent or
 * unsupported the panel says so and renders no substitute verdict, assessment or cleanup state.
 */
export const HARDWARE_RESULT_SCHEMA = "xverse.hardware-result/1.0";
export const HARDWARE_EVIDENCE_SCOPE = "firmware_rtl_reference";
const WORDS = ["verdictWord", "irqCount", "mailboxResult", "stage", "ipStatus", "ipResult", "pending"] as const;
const WORD_LABELS: Record<(typeof WORDS)[number], string> = {
  verdictWord: "Mailbox verdict",
  irqCount: "IRQ count",
  mailboxResult: "Mailbox result",
  stage: "Stage",
  ipStatus: "IP status",
  ipResult: "IP result",
  pending: "IRQ pending",
};
const ACTIVE = ["requested", "accepted", "preparing", "starting", "ready", "running", "stopping"];
const EXPECTED_LABELS: Record<string, string> = {
  "firmware-pass": "Firmware pass expected",
  "missing-irq-failure": "Missing-IRQ firmware failure expected",
};

/** Attach by the admitted result contract or the provider's declared evidence scope, never by industry. */
export function hardwareResultSupported(run: Run | null, providers: Data[]) {
  if (!run) return false;
  const descriptor = providers.find((provider) => provider.providerId === run.providerId);
  return descriptor?.hardwareVerification?.resultSchema === HARDWARE_RESULT_SCHEMA || run.evidenceScope === HARDWARE_EVIDENCE_SCOPE;
}

type Loaded =
  | { status: "loading" }
  | { status: "available"; result: Data }
  | { status: "unavailable" | "invalid" | "unsupported" | "error"; message: string };

function isObject(value: unknown): value is Data {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function text(value: unknown) {
  return value === null || value === undefined || value === "" ? "Not reported" : String(value);
}
function word(value: unknown) {
  return Number.isInteger(value) && (value as number) >= 0 && (value as number) <= 0xffffffff
    ? `0x${(value as number).toString(16).padStart(8, "0")} (${value})`
    : "Not reported";
}

export function HardwareResultsPanel({ run }: { run: Run }) {
  const [loaded, setLoaded] = useState<Loaded>({ status: "loading" }),
    [reads, setReads] = useState(0);
  const runState = String(run.state || run.status || "unknown");
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    readHardwareResult(run.runId, controller.signal)
      .then((value: Data) => {
        if (!active) return;
        // Bind the projection to this exact run and snapshot; anything else is not shown.
        if (!isObject(value) || value.schemaVersion !== HARDWARE_RESULT_SCHEMA || value.runId !== run.runId || value.snapshotId !== run.snapshotId)
          setLoaded({ status: "invalid", message: "The hardware result does not match this run's identity or schema; nothing is displayed as an outcome." });
        else setLoaded({ status: "available", result: value });
      })
      .catch((error) => {
        if (!active || controller.signal.aborted) return;
        const status = error instanceof ApiError ? error.status : 0;
        setLoaded(
          status === 404
            ? { status: "unavailable", message: "No typed hardware result is available for this run on this backend." }
            : status === 409
              ? { status: "invalid", message: "The retained hardware evidence source is invalid; the original record is preserved." }
              : status === 422
                ? { status: "unsupported", message: "The retained hardware result schema is unsupported by this Studio version." }
                : { status: "error", message: "The hardware result could not be read. Retained evidence is unchanged." },
        );
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [run.runId, run.snapshotId, run.stateVersion, run.status, run.state, reads]);
  // Lifecycle state comes from the existing run/events/resync flow; the browser does not own the process.
  const lifecycle = (
    <p className="hardware-lifecycle" role="status" aria-label="Hardware run lifecycle">
      {ACTIVE.includes(runState) ? (
        <>
          <strong>{runState === "running" ? "Running" : runState === "stopping" ? "Stopping" : "Startup in progress"}</strong> · backend state{" "}
          <code>{runState}</code>. Closing or reloading the browser neither owns nor stops the native process; use Stop or Cancel.
        </>
      ) : (
        <>
          Run state <code>{runState}</code>
          {typeof run.reason === "string" && run.reason ? (
            <>
              {" "}
              · reported reason <code>{run.reason.slice(0, 128)}</code>
            </>
          ) : null}
        </>
      )}
    </p>
  );
  const reread = (
    <button className="button" onClick={() => setReads((value) => value + 1)}>
      <Icon name="refresh" />
      Reload hardware result
    </button>
  );
  if (loaded.status === "loading")
    return (
      <section className="panel hardware-results" aria-label="Hardware verification result">
        {lifecycle}
        <p role="status">Reading the typed hardware result…</p>
      </section>
    );
  if (loaded.status !== "available")
    return (
      <section className="panel hardware-results" aria-label="Hardware verification result">
        <div className="section-heading">
          <h3>Hardware verification result</h3>
          {reread}
        </div>
        {lifecycle}
        <Badge tone="warning">{loaded.status}</Badge>
        <p className="hint">{loaded.message}</p>
      </section>
    );
  const result = loaded.result;
  const clocks: Data | null = isObject(result.clocks) ? result.clocks : null;
  const settled = snapshotsOf(result).find((snapshot) => snapshot.phase === "after-settle");
  const execution: Data = isObject(result.execution) ? result.execution : {};
  const sources: Data[] = Array.isArray(result.sources) ? result.sources.filter(isObject) : [];
  const snapshots = snapshotsOf(result);
  const expectedNegative = result.expectedOutcome === "missing-irq-failure" && result.caseAssessment === "pass";
  const integrity = sources.length
    ? sources.map((source) => `${text(source.role)}: ${text(source.integrity)} / ${text(source.availability)}`).join(" · ")
    : "Not reported";
  const columns: [string, unknown, string][] = [
    ["Expected outcome", EXPECTED_LABELS[result.expectedOutcome] || result.expectedOutcome, "Fixed by the selected case"],
    ["Firmware verdict", result.firmwareVerdict, "Decoded from captured verdict words"],
    ["Case assessment", result.caseAssessment, "Fixed reference oracle over both snapshots"],
    [
      "Lifecycle",
      [execution.studioState, execution.maestroState, execution.childState].some((v) => v != null)
        ? `Studio ${text(execution.studioState)} · Maestro ${text(execution.maestroState)} · child ${text(execution.childState)}`
        : null,
      `Stop reason: ${text(execution.stopReason)}${typeof run.reason === "string" && run.reason ? ` · reported reason ${run.reason.slice(0, 128)}` : ""}`,
    ],
    ["Cleanup", execution.cleanup, "Owned native process release"],
    ["Integrity", sources.length ? sources.every((s) => s.integrity === "valid") ? "valid" : "see sources" : null, integrity],
  ];
  return (
    <section className="panel hardware-results" aria-labelledby="hardware-results-heading">
      <div className="section-heading">
        <div>
          <h3 id="hardware-results-heading">Hardware verification result</h3>
          <p>
            Case <code>{text(result.caseId)}</code> · contract <code>{text(result.contractRef)}</code>. Each axis is reported independently.
          </p>
        </div>
        {reread}
      </div>
      {lifecycle}
      {clocks?.requestedVirtual && (
        <p className="hint">
          Requested virtual observation budget: {text(clocks.requestedVirtual.afterRun)} ns, then cumulative{" "}
          {text(clocks.requestedVirtual.afterSettle)} ns (requested durations, not observed clock samples).
        </p>
      )}
      {expectedNegative && (
        <p className="hardware-expected-negative" role="status">
          <strong>Expected IRQ failure detected</strong> · firmware verdict remains <strong>{text(result.firmwareVerdict).toUpperCase()}</strong>
        </p>
      )}
      <table className="data-table hardware-outcomes">
        <thead>
          <tr>
            {columns.map(([label]) => (
              <th scope="col" key={label}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            {columns.map(([label, value, detail]) => (
              <td key={label}>
                <Badge tone={statusTone(value)}>{text(value)}</Badge>
                <small>{detail}</small>
              </td>
            ))}
          </tr>
        </tbody>
      </table>
      {settled ? (
        <KeyValues
          values={{
            "Mailbox result (firmware copy, after settle)": word(settled.raw?.mailboxResult),
            "IP result register (after settle)": word(settled.raw?.ipResult),
            "IRQ count (after settle)": word(settled.raw?.irqCount),
            "Stage (after settle)": word(settled.raw?.stage),
          }}
        />
      ) : null}
      {snapshots.length > 0 ? (
        <table className="data-table hardware-snapshots">
          <caption>Captured contract words (byte digest {text(result.capture?.byteDigest)})</caption>
          <thead>
            <tr>
              <th scope="col">Phase</th>
              <th scope="col">Requested virtual time</th>
              {WORDS.map((name) => (
                <th scope="col" key={name}>
                  {WORD_LABELS[name]} <code>{name}</code>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {snapshots.map((snapshot, index) => (
              <tr key={index}>
                <th scope="row">{text(snapshot.phase)}</th>
                <td>{snapshot.requestedVirtualTimeNs != null ? `${snapshot.requestedVirtualTimeNs} ns (requested)` : "Not reported"}</td>
                {WORDS.map((name) => (
                  <td key={name}>
                    <code>{word(snapshot.raw?.[name])}</code>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="hint">No verified capture is retained yet; register values are not shown.</p>
      )}
      {sources.length > 0 && (
        <table className="data-table hardware-sources">
          <caption>Evidence sources</caption>
          <thead>
            <tr>
              <th scope="col">Source</th>
              <th scope="col">Role</th>
              <th scope="col">Availability</th>
              <th scope="col">Integrity</th>
              <th scope="col">Recorded</th>
              <th scope="col">Assessed</th>
            </tr>
          </thead>
          <tbody>
            {sources.map((source) => (
              <tr key={String(source.sourceId)}>
                <th scope="row">
                  <code>{text(source.sourceId)}</code>
                </th>
                <td>{text(source.role)}</td>
                <td>{text(source.availability)}</td>
                <td>{text(source.integrity)}</td>
                <td>{text(source.recordedStatus)}</td>
                <td>{text(source.assessedStatus)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {Array.isArray(result.reasonCodes) && result.reasonCodes.length > 0 && (
        <p>
          Reason codes:{" "}
          {result.reasonCodes.map((code: unknown) => (
            <code key={String(code)}>{String(code)} </code>
          ))}
        </p>
      )}
      <KeyValues
        values={{
          "Plan identity": text(result.planDigest),
          "Input semantic identity": text(result.inputSemanticDigest),
          Firmware: text(result.firmwareDigest),
          Model: text(result.modelDigest),
          "RTL source identity": text(result.rtlSourceDigest),
          Installation: text(result.installationDigest),
          "Functional configuration": text(result.functionalConfigDigest),
          "Process exit code": execution.exitCodeAvailability ? `unavailable (${execution.exitCodeAvailability})` : "Not reported",
          Trace: isObject(result.trace) ? `${text(result.trace.status)}${result.trace.reason ? ` · ${result.trace.reason}` : ""}` : "Not reported",
        }}
      />
      {Array.isArray(result.limitations) && result.limitations.length > 0 && (
        <ul className="hardware-limitations">
          {result.limitations.map((item: unknown, index: number) => (
            <li key={index}>{String(item)}</li>
          ))}
        </ul>
      )}
      {clocks ? (
        <table className="data-table hardware-clocks">
          <caption>Clock facts (independent domains; no cross-domain mapping is inferred)</caption>
          <thead>
            <tr>
              <th scope="col">Domain</th>
              <th scope="col">Value</th>
              <th scope="col">Meaning</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Host elapsed</th>
              <td>{clocks.host?.finalObservationValue != null ? `${clocks.host.finalObservationValue} ns` : "Not reported"}</td>
              <td>Observed host monotonic time from {text(clocks.host?.origin)}</td>
            </tr>
            <tr>
              <th scope="row">Requested virtual duration</th>
              <td>
                {text(clocks.requestedVirtual?.afterRun)} ns · {text(clocks.requestedVirtual?.afterSettle)} ns
              </td>
              <td>Requested RunFor durations; observed: {String(clocks.requestedVirtual?.observed)}</td>
            </tr>
            <tr>
              <th scope="row">RTL rising edges</th>
              <td>{clocks.rtl?.lastCycle != null ? `${clocks.rtl.lastCycle} cycles` : "Not reported"}</td>
              <td>
                Configured {text(clocks.rtl?.configuredHz)} Hz · {text(clocks.rtl?.timestampMapping)}
              </td>
            </tr>
          </tbody>
        </table>
      ) : (
        <p className="hint">No retained provenance, so no clock facts are reported.</p>
      )}
      <HardwareArtifactsPanel run={run} result={result} />
      <details>
        <summary>Retained provenance</summary>
        <Json value={result.provenance ?? null} />
      </details>
    </section>
  );
}

function snapshotsOf(result: Data): Data[] {
  return Array.isArray(result.capture?.data?.snapshots) ? result.capture.data.snapshots.filter(isObject) : [];
}

/** Read-only summary of the frozen RTL inputs; parsed from the immutable snapshot documents only. */
export function FrozenHardwareInputs({ documents }: { documents: Record<string, string> | undefined }) {
  if (!documents) return null;
  let extension: Data | undefined;
  for (const [name, content] of Object.entries(documents)) {
    if (typeof content !== "string" || !content.includes(RTL_PROFILE_NAMESPACE)) continue;
    const { value } = parseSource(content, name.endsWith(".json") ? "json" : "yaml");
    if (isObject(value) && value.kind === "Scenario" && isObject(value.extensions?.[RTL_PROFILE_NAMESPACE])) {
      extension = value.extensions[RTL_PROFILE_NAMESPACE];
    }
  }
  if (!extension) return null;
  const show = (value: unknown) => (isToken(value) ? `unresolved ${value}` : value === undefined ? "absent" : typeof value === "string" ? value : JSON.stringify(value));
  return (
    <section className="hardware-frozen" aria-label="Frozen hardware verification inputs">
      <h3>Frozen hardware verification inputs</h3>
      <KeyValues
        values={{
          Contract: show(extension.contractRef),
          Provider: show(extension.providerId),
          Case: show(extension.caseId),
          "IRQ0 connected": show(extension.irq?.connected),
          Trace: show(extension.trace),
          Firmware: show(extension.firmwareArtifact?.sha256),
          Model: show(extension.modelArtifact?.sha256),
          "Build receipt": show(extension.buildReceiptDigest),
        }}
      />
      <p className="hint">Values are read from the frozen source text; current enrollment does not change them.</p>
    </section>
  );
}
