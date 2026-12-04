import { useEffect, useRef, useState } from "react";
import { ApiError, downloadHardwareArtifact } from "../../api/client";
import type { Data, Run } from "../../api/types";
import { Badge, Icon, KeyValues, statusTone } from "../../app/ui";

/*
 * STV-T007 — bounded trace metadata, coverage and safe original-artifact downloads (platform 024 design
 * section 9). Everything shown comes from the read-only typed hardware result of this exact run; the
 * download is a separate explicit user action through GET /runs/{runId}/hardware-artifacts/{artifactId},
 * which resolves the opaque ID only through the run's immutable manifest. There is no waveform viewer,
 * preview, embedded markup or external tool launch.
 */
export const TRACE_MAX_CYCLES = 110000;
export const TRACE_MAX_BYTES = 8388608;
const SIGNAL_SET = "reference-public-v1";

const COVERAGE: Record<string, string> = {
  disabled: "Trace off",
  complete: "Complete coverage",
  partial: "Partial coverage",
  unavailable: "Trace unavailable",
};
const REASONS: Record<string, string> = {
  "cycle-cap": `The waveform stopped at the ${TRACE_MAX_CYCLES.toLocaleString("en-US")}-cycle cap; later rising edges in this run were not captured and no sample after the cap is inferred.`,
  "byte-cap": `The waveform stopped before its ${TRACE_MAX_BYTES.toLocaleString("en-US")}-byte cap; later samples were not written.`,
  "io-error": "A trace write failed; only the samples committed before the failure are in the waveform.",
  "missing-signals": "The native header lacked a required reference signal, so no admissible waveform exists.",
  "close-incomplete": "The native trace did not close completely, so no admissible waveform exists.",
  "missing-status": "No finalized native trace status was retained (for example, the run was cancelled before the trace closed).",
  "integrity-invalid": "The retained trace status or waveform no longer matches its original identity; it is not interpreted.",
};

function isObject(value: unknown): value is Data {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function bytes(value: unknown) {
  return Number.isInteger(value) ? `${(value as number).toLocaleString("en-US")} bytes` : "Not reported";
}

type Row = { key: string; label: string; memberName: string; artifactId: string; sizeBytes: number | null; sha256: string | null; note: string };

/** Downloadable originals named by the typed result itself; nothing is guessed from a path. */
export function artifactRows(result: Data): Row[] {
  const rows: Row[] = [];
  const trace = isObject(result.trace) ? result.trace : null;
  if (trace && typeof trace.artifactId === "string" && (trace.status === "complete" || trace.status === "partial"))
    rows.push({ key: "trace", label: "Waveform (VCD)", memberName: "trace.vcd", artifactId: trace.artifactId, sizeBytes: Number.isInteger(trace.bytes) ? trace.bytes : null, sha256: null, note: "text/vnd.xverse.vcd · open with your own VCD viewer" });
  const provenance = isObject(result.provenance) ? result.provenance : null;
  if (provenance && typeof provenance.artifactId === "string") {
    rows.push({ key: "provenance", label: "Run provenance", memberName: "provenance.json", artifactId: provenance.artifactId, sizeBytes: null, sha256: typeof provenance.digest === "string" ? provenance.digest : null, note: "application/json" });
    const build = isObject(provenance.build) ? provenance.build : {};
    for (const [key, label, memberName] of [
      ["receipt", "Build receipt", "build-receipt.json"],
      ["sourceProvenance", "Source provenance", "reference-provenance.json"],
    ] as const) {
      const reference = build[key];
      if (isObject(reference) && typeof reference.artifactId === "string")
        rows.push({ key, label, memberName, artifactId: reference.artifactId, sizeBytes: Number.isInteger(reference.sizeBytes) ? reference.sizeBytes : null, sha256: typeof reference.sha256 === "string" ? reference.sha256 : null, note: "application/json" });
    }
  }
  return rows;
}

type Outcome = { tone: "success" | "danger"; text: string } | null;

export function HardwareArtifactsPanel({ run, result }: { run: Run; result: Data }) {
  const [busy, setBusy] = useState<string | null>(null),
    [outcome, setOutcome] = useState<Outcome>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => setOutcome(null), [run.runId]);
  const trace: Data = isObject(result.trace) ? result.trace : { status: "unavailable", reason: null };
  const rtl: Data | null = isObject(result.clocks) && isObject(result.clocks.rtl) ? result.clocks.rtl : null;
  const status = String(trace.status || "unavailable");
  const rows = artifactRows(result);

  async function download(row: Row) {
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    setBusy(row.artifactId);
    setOutcome(null);
    try {
      const file = await downloadHardwareArtifact(run.runId, row.artifactId, { sha256: row.sha256, sizeBytes: row.sizeBytes, memberName: row.memberName }, current.signal);
      const url = URL.createObjectURL(file.blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = file.fileName;
      anchor.rel = "noopener";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
      setOutcome({ tone: "success", text: `Downloaded ${file.fileName}: ${bytes(file.sizeBytes)}, ${file.sha256} (verified against the original retained identity).` });
    } catch (error) {
      if (current.signal.aborted) return;
      const code = error instanceof ApiError ? error.status : 0;
      setOutcome({
        tone: "danger",
        text:
          code === 404
            ? `${row.label} is not available for this run; nothing was downloaded.`
            : code === 409
              ? `${row.label} failed its current integrity check; the original record is preserved and nothing was downloaded.`
              : code === 413
                ? `${row.label} exceeds its download bound; nothing was downloaded.`
                : `${row.label} could not be downloaded. Retained evidence is unchanged.`,
      });
    } finally {
      if (controller.current === current) setBusy(null);
    }
  }

  return (
    <section className="hardware-artifacts" aria-labelledby="hardware-artifacts-heading">
      <h3 id="hardware-artifacts-heading">Trace and retained artifacts</h3>
      <p className="hardware-trace-coverage" role="status" aria-label="Trace coverage">
        <Badge tone={status === "disabled" ? "neutral" : statusTone(status)}>{COVERAGE[status] || status}</Badge>{" "}
        {status === "disabled"
          ? "No waveform was requested for this run (trace is off by default)."
          : status === "complete"
            ? "The bounded waveform covers every observed rising edge of this run."
            : status === "partial"
              ? `Captured rising edges 0–${trace.lastCycle ?? "?"} only.`
              : "No admissible waveform is available for this run."}{" "}
        {typeof trace.reason === "string" && REASONS[trace.reason] ? REASONS[trace.reason] : null}
      </p>
      {status !== "disabled" && (
        <KeyValues
          values={{
            "Coverage reason": trace.reason ?? "none",
            "Last captured rising edge": trace.lastCycle != null ? `${trace.lastCycle} (exact decimal)` : "Not measured",
            "Waveform size": status === "unavailable" ? "No admissible waveform" : `${bytes(trace.bytes)} of at most ${TRACE_MAX_BYTES.toLocaleString("en-US")}`,
            "Cycle cap": `${TRACE_MAX_CYCLES.toLocaleString("en-US")} rising edges`,
            "Signal set": SIGNAL_SET,
            "Clock domain": `${trace.clockDomain} · origin ${trace.origin} · reset edges ${trace.includesReset ? "included" : "excluded"} · tick ${trace.tickMeaning}`,
            "VCD timescale": rtl?.vcdTimescale ?? "Not recorded",
            "Time mapping": rtl?.timestampMapping ?? "no-cross-domain-mapping",
          }}
        />
      )}
      <p className="hint">
        Trace cycles are a local RTL count, not Renode virtual time or CPU cycles. The HAL capture and the firmware verdict never depend on the waveform.
      </p>
      {rows.length > 0 ? (
        <table className="data-table hardware-artifact-downloads">
          <caption>Original retained artifacts (explicit download; nothing is opened or previewed)</caption>
          <thead>
            <tr>
              <th scope="col">Artifact</th>
              <th scope="col">Size</th>
              <th scope="col">Identity</th>
              <th scope="col">Action</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key}>
                <th scope="row">
                  {row.label}
                  <small> {row.note}</small>
                </th>
                <td>{row.sizeBytes != null ? bytes(row.sizeBytes) : "Checked on download"}</td>
                <td>
                  <code>{row.sha256 ?? row.artifactId}</code>
                </td>
                <td>
                  <button
                    className="button"
                    type="button"
                    disabled={busy !== null}
                    aria-label={`Download ${row.label}`}
                    onClick={() => void download(row)}
                  >
                    <Icon name="download" />
                    {busy === row.artifactId ? "Downloading…" : "Download"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="hint">No retained original artifact is available for download yet.</p>
      )}
      {outcome && (
        <p className={`hardware-artifact-outcome ${outcome.tone}`} role={outcome.tone === "danger" ? "alert" : "status"}>
          {outcome.text}
        </p>
      )}
    </section>
  );
}
