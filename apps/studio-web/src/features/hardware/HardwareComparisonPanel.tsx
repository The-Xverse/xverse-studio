import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  createHardwareComparison,
  importHardwareEvidenceText,
  listHardwareImports,
  mutationKey,
  readHardwareComparison,
  readHardwareImport,
  readHardwareResult,
} from "../../api/client";
import type { Data, Run } from "../../api/types";
import { Badge, KeyValues, statusTone } from "../../app/ui";

/*
 * STV-T008 (platform 024 design §10 M2, import-result.md, comparison-result.md). Imported external
 * evidence is inert data: the original bytes and an explicitly user-normalized report are retained by
 * the backend; nothing here or there executes imported content. Comparison is exact equality of the
 * selected unsigned 32-bit functional fields and the phase firmware verdict under explicit mappings.
 * Every displayed value comes from the server projections; the browser never derives a verdict,
 * assessment, compatibility or timing claim, and never aligns clocks across simulators.
 */
const FIELDS = ["verdictWord", "irqCount", "mailboxResult", "stage", "ipStatus", "ipResult", "pending"] as const;
const PHASES = ["after-run", "after-settle"] as const;
const LABELS: Record<string, string> = {
  verdictWord: "Mailbox verdict",
  irqCount: "IRQ count",
  mailboxResult: "Mailbox result",
  stage: "Stage",
  ipStatus: "IP status",
  ipResult: "IP result",
  pending: "IRQ pending",
};
const STATUS_TEXT: Record<string, string> = {
  "equal-for-selected-functional-fields": "Equal for the selected functional fields",
  different: "Different",
  incompatible: "Incompatible inputs — values not compared",
  indeterminate: "Indeterminate — no admitted complete pair",
};
const REASONS: Record<string, string> = {
  NATIVE_SOURCE_UNAVAILABLE: "Required original native evidence bytes cannot be read.",
  NATIVE_SOURCE_INTEGRITY_INVALID: "Original native evidence failed digest/schema/reader verification.",
  EXTERNAL_SOURCE_UNAVAILABLE: "Retained external original bytes cannot be read.",
  EXTERNAL_SOURCE_INTEGRITY_INVALID: "Retained external original bytes failed verification.",
  NATIVE_OBSERVATION_MISSING: "The mapped native observation is absent.",
  EXTERNAL_OBSERVATION_MISSING: "A selected external value is absent (never treated as zero).",
  PARTIAL_COVERAGE: "A source declares incomplete coverage.",
  COVERAGE_UNKNOWN: "A source's coverage is explicitly unknown.",
  UNKNOWN_FIRMWARE_VERDICT: "A mapped verdict word decodes to neither pass nor fail.",
  IDENTITY_UNAVAILABLE: "A required compatibility identity is unknown (not a wildcard).",
  CONTRACT_MISMATCH: "Contract identities differ.",
  CASE_MISMATCH: "The mapped canonical cases differ.",
  FIRMWARE_IDENTITY_MISMATCH: "Firmware ELF identities differ.",
  RTL_IDENTITY_MISMATCH: "RTL source-closure identities differ.",
  FUNCTIONAL_CONFIG_MISMATCH: "Functional configuration (CPU/bus/reset/IRQ/clock) differs.",
  FIELD_DIFFERENCE: "A selected field value differs.",
  FIRMWARE_VERDICT_DIFFERENCE: "The phase firmware verdicts differ.",
  NATIVE_SOURCE_CHANGED: "Native original bytes changed since this decision.",
  EXTERNAL_SOURCE_CHANGED: "External original bytes changed since this decision.",
  SOURCE_NOT_PINNED: "New bytes appeared where the original decision had no pinned digest.",
  RAW_CHANGED: "Retained original bytes changed.",
  RAW_INVALID: "Retained original bytes are unsafe, over-bound or unreadable consistently.",
  RAW_UNAVAILABLE: "Retained original bytes are missing or unreadable.",
  REPORT_CHANGED: "Retained normalized report bytes changed.",
  REPORT_INVALID: "Retained normalized report is structurally invalid or unsafe.",
  REPORT_UNAVAILABLE: "Retained normalized report is missing or unreadable.",
};

function isObject(value: unknown): value is Data {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function text(value: unknown) {
  return value === null || value === undefined || value === "" ? "Not reported" : String(value);
}
/** Unsigned 32-bit value as hex and decimal; null stays visibly absent, never zero. */
function word(value: unknown) {
  return Number.isInteger(value) && (value as number) >= 0 && (value as number) <= 0xffffffff
    ? `0x${(value as number).toString(16).padStart(8, "0")} (${value})`
    : "absent";
}
function problem(error: unknown) {
  if (error instanceof ApiError) return `${error.code}: ${error.message}`.slice(0, 600);
  return error instanceof Error ? error.message.slice(0, 600) : "The request could not be confirmed.";
}
async function sha256(bytes: ArrayBuffer) {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return "sha256:" + Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join("");
}
function base64(bytes: ArrayBuffer) {
  const view = new Uint8Array(bytes);
  let binary = "";
  for (let index = 0; index < view.length; index += 0x8000)
    binary += String.fromCharCode(...view.subarray(index, index + 0x8000));
  return btoa(binary);
}
function Reasons({ codes, label }: { codes: unknown; label: string }) {
  if (!Array.isArray(codes) || !codes.length) return null;
  return (
    <ul aria-label={label}>
      {codes.map((code) => (
        <li key={String(code)}>
          <code>{String(code)}</code> — {REASONS[String(code)] || "See the comparison contract."}
        </li>
      ))}
    </ul>
  );
}

type Selected = { file: File; bytes: ArrayBuffer; digest: string } | null;

export function HardwareComparisonPanel({ run }: { run: Run }) {
  const [native, setNative] = useState<Data | null>(null),
    [page, setPage] = useState<Data | null>(null),
    [offsets, setOffsets] = useState<string[]>([]),
    [selectedImport, setSelectedImport] = useState<Data | null>(null),
    [original, setOriginal] = useState<Selected>(null),
    [reportText, setReportText] = useState(""),
    [phases, setPhases] = useState<string[]>([...PHASES]),
    [fields, setFields] = useState<string[]>([...FIELDS]),
    [comparison, setComparison] = useState<Data | null>(null),
    [busy, setBusy] = useState(""),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [focus, setFocus] = useState<"import" | "result" | null>(null);
  const keys = useRef(new Map<string, string>());
  const alive = useRef(true);
  const resultHeading = useRef<HTMLHeadingElement>(null),
    importHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    alive.current = true;
    const controller = new AbortController();
    readHardwareResult(run.runId, controller.signal)
      .then((value) => alive.current && setNative(value as Data))
      .catch(() => alive.current && setNative(null));
    void loadPage(null);
    return () => {
      alive.current = false;
      controller.abort();
    };
  }, [run.runId]);
  // Move focus to the newly rendered heading after the server projection is shown (keyboard users).
  useEffect(() => {
    if (!focus) return;
    (focus === "import" ? importHeading : resultHeading).current?.focus();
    setFocus(null);
  }, [focus, selectedImport, comparison]);
  /** One idempotency key per pending submission, so a retry after a failed or lost response is not a new record. */
  function keyFor(fingerprint: string) {
    if (!keys.current.has(fingerprint)) keys.current.set(fingerprint, mutationKey());
    return keys.current.get(fingerprint)!;
  }
  async function guarded(label: string, operation: () => Promise<void>) {
    if (busy) return;
    setBusy(label);
    setError("");
    setNotice("");
    try {
      await operation();
    } catch (failure) {
      if (alive.current) setError(problem(failure));
    } finally {
      if (alive.current) setBusy("");
    }
  }
  function loadPage(cursor: string | null) {
    return guarded("Reading retained imports", async () => {
      const value = await listHardwareImports(cursor);
      if (!alive.current) return;
      setPage(value as Data);
      setOffsets((previous) => (cursor === null ? [] : previous));
    });
  }
  async function choose(bundleId: string) {
    await guarded("Reading the selected import", async () => {
      const value = await readHardwareImport(bundleId);
      if (!alive.current) return;
      setSelectedImport(value as Data);
      setComparison(null);
      setFocus("import");
    });
  }
  async function chooseFile(file: File | undefined) {
    setOriginal(null);
    if (!file) return;
    const bytes = await file.arrayBuffer();
    setOriginal({ file, bytes, digest: await sha256(bytes) });
  }
  function submitImport() {
    void guarded("Importing inert external evidence", async () => {
      if (!original) throw Error("Choose the original external file whose bytes the report normalizes.");
      try {
        JSON.parse(reportText);
      } catch {
        throw Error("The normalized report must be JSON (schema xverse.external-hardware-result/1.0).");
      }
      const encoded = base64(original.bytes);
      const fingerprint = `import:${original.digest}:${reportText}`;
      const { status, view } = await importHardwareEvidenceText(reportText, encoded, keyFor(fingerprint));
      keys.current.delete(fingerprint); // only a retry after a failed/lost response reuses the key
      if (!alive.current) return;
      setSelectedImport(view as Data);
      setComparison(null);
      setNotice(status === 201 ? "External evidence imported as inert data." : "Identical import already retained; current integrity rechecked.");
      setFocus("import");
      const refreshed = await listHardwareImports(null); // a failure surfaces through guarded()'s alert
      if (alive.current) {
        setPage(refreshed as Data);
        setOffsets([]);
      }
    });
  }
  const runCase: string | null = isObject(native) ? native.caseId : null;
  const externalCase: string | null = selectedImport?.record?.report?.caseId ?? null;
  function submitComparison() {
    void guarded("Comparing selected functional fields", async () => {
      if (!selectedImport || !runCase || !externalCase) throw Error("Select a retained import and a run with a typed hardware result.");
      const body = {
        runId: run.runId,
        bundleId: selectedImport.record.bundleId as string,
        mappings: PHASES.filter((phase) => phases.includes(phase)).map((phase) => ({
          runCaseId: runCase,
          externalCaseId: externalCase,
          phase,
        })),
        fields: FIELDS.filter((name) => fields.includes(name)),
      };
      const fingerprint = "compare:" + JSON.stringify(body);
      const view = await createHardwareComparison(body as any, keyFor(fingerprint));
      keys.current.delete(fingerprint); // a later Compare is a new decision over current sources
      if (!alive.current) return;
      setComparison(view as Data);
      setFocus("result");
    });
  }
  function recheck() {
    void guarded("Rechecking current integrity", async () => {
      const view = await readHardwareComparison(comparison!.record.comparisonId);
      if (alive.current) setComparison(view as Data);
    });
  }
  const items: Data[] = Array.isArray(page?.items) ? page!.items : [];
  return (
    <section className="panel hardware-comparison" aria-label="External hardware evidence and functional comparison">
      <h3>External evidence and typed functional comparison</h3>
      <p>
        <Badge tone="warning">Imported, user-normalized evidence</Badge> The importer accepts only an explicit normalized
        report (<code>xverse.external-hardware-result/1.0</code>) plus the original file bytes. File integrity does not
        attest that Palladium or any producer created the data, nor that the supplied mapping is correct. Imported content
        is never executed. Timing, throughput, cycle parity and full-system equivalence are not evaluated.
      </p>

      <form
        aria-label="Import external evidence"
        onSubmit={(event) => {
          event.preventDefault();
          submitImport();
        }}
      >
        <label>
          Original external file (bytes retained, never executed)
          <input type="file" aria-label="Original external file" onChange={(e) => void chooseFile(e.target.files?.[0])} />
        </label>
        {original && (
          <p className="hint" role="status">
            {original.file.size} bytes · <code>{original.digest}</code> (computed in this browser; the server recomputes it)
          </p>
        )}
        <label>
          Normalized report JSON
          <textarea
            aria-label="Normalized report JSON"
            rows={8}
            spellCheck={false}
            value={reportText}
            onChange={(e) => setReportText(e.target.value)}
          />
        </label>
        <button className="button primary" disabled={Boolean(busy) || !original || !reportText.trim()}>
          Import external evidence
        </button>
      </form>

      <div className="form-actions">
        <button className="button" type="button" disabled={Boolean(busy)} onClick={() => void loadPage(null)}>
          Refresh imports
        </button>
        <button
          className="small-button"
          type="button"
          disabled={Boolean(busy) || !offsets.length}
          onClick={() => {
            const previous = offsets.slice(0, -1);
            void guarded("Reading retained imports", async () => {
              const value = await listHardwareImports(previous.length ? previous[previous.length - 1] : null);
              if (!alive.current) return;
              setPage(value as Data);
              setOffsets(previous);
            });
          }}
        >
          Previous imports page
        </button>
        <button
          className="small-button"
          type="button"
          disabled={Boolean(busy) || !page?.nextCursor}
          onClick={() => {
            const next = String(page!.nextCursor);
            void guarded("Reading retained imports", async () => {
              const value = await listHardwareImports(next);
              if (!alive.current) return;
              setPage(value as Data);
              setOffsets((previous) => [...previous, next]);
            });
          }}
        >
          Next imports page
        </button>
      </div>
      <div className="table-scroll">
        <table className="data-table">
          <caption>Retained external imports (newest first; status freshly rechecked)</caption>
          <thead>
            <tr>
              <th scope="col">Import</th>
              <th scope="col">Producer (asserted)</th>
              <th scope="col">Created (host UTC)</th>
              <th scope="col">Current integrity</th>
              <th scope="col">Case assessment</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.bundleId}>
                <th scope="row">
                  <button
                    className="small-button"
                    type="button"
                    aria-label={`Select import ${item.bundleId}`}
                    aria-pressed={selectedImport?.record?.bundleId === item.bundleId}
                    onClick={() => void choose(item.bundleId)}
                  >
                    <code>{item.bundleId}</code>
                  </button>
                </th>
                <td>{text(item.producer)}</td>
                <td>{text(item.createdAt)}</td>
                <td>
                  {text(item.status?.integrity)} / {text(item.status?.availability)}
                </td>
                <td>{text(item.status?.caseAssessment)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {page && !items.length && <p role="status">No external imports are retained on this page.</p>}

      {selectedImport && <ImportDetails view={selectedImport} heading={importHeading} />}

      <form
        aria-label="Typed functional comparison"
        onSubmit={(event) => {
          event.preventDefault();
          submitComparison();
        }}
      >
        <h4>Typed functional comparison</h4>
        <p>
          Selected run <code>{run.runId}</code> · run case <code>{text(runCase)}</code> · external case{" "}
          <code>{text(externalCase)}</code>. Each mapping pairs the same explicit phase on both sides; there is no
          alias or implicit latest snapshot.
        </p>
        <fieldset>
          <legend>Phases</legend>
          {PHASES.map((phase) => (
            <label key={phase}>
              <input
                type="checkbox"
                checked={phases.includes(phase)}
                onChange={(e) => setPhases((list) => (e.target.checked ? [...list, phase] : list.filter((p) => p !== phase)))}
              />
              Compare {phase}
            </label>
          ))}
        </fieldset>
        <fieldset>
          <legend>Functional fields (exact unsigned 32-bit equality)</legend>
          {FIELDS.map((name) => (
            <label key={name}>
              <input
                type="checkbox"
                checked={fields.includes(name)}
                onChange={(e) => setFields((list) => (e.target.checked ? [...list, name] : list.filter((f) => f !== name)))}
              />
              {LABELS[name]} <code>{name}</code>
            </label>
          ))}
        </fieldset>
        <button
          className="button primary"
          disabled={Boolean(busy) || !selectedImport || !runCase || !phases.length || !fields.length}
        >
          Compare selected fields
        </button>
        {!runCase && <p className="hint">This run has no typed hardware result to compare.</p>}
      </form>

      {busy && <p role="status">{busy}… No workload is started; retained originals are only read.</p>}
      {notice && <p role="status">{notice}</p>}
      {error && (
        <p role="alert" className="hardware-comparison-error">
          {error}
        </p>
      )}
      {comparison && (
        <ComparisonResult view={comparison} native={native} heading={resultHeading} busy={Boolean(busy)} onRecheck={recheck} />
      )}
    </section>
  );
}

function ImportDetails({ view, heading }: { view: Data; heading: React.RefObject<HTMLHeadingElement | null> }) {
  const record: Data = view.record || {},
    report: Data = record.report || {},
    current: Data = view.current || {},
    assessment: Data = record.assessment || {};
  return (
    <section className="hardware-import" aria-label="Selected external import">
      <h4 tabIndex={-1} ref={heading}>
        Imported, user-normalized evidence · <code>{text(record.bundleId)}</code>
      </h4>
      <KeyValues
        values={{
          "Producer (asserted, not attested)": text(report.producer),
          "Tool version (user-supplied)": text(report.toolVersion),
          "Original name (inert display basename)": text(report.originalName),
          Normalization: `${text(report.normalization?.kind)} v${text(report.normalization?.version)} — ${text(report.normalization?.description)}`,
          "Original bytes": `${text(record.rawSizeBytes)} bytes · ${text(record.rawDigest)}`,
          "Normalized report": `${text(record.reportSizeBytes)} bytes · ${text(record.reportDigest)}`,
          "Asserted firmware identity": text(report.firmwareDigest),
          "Asserted RTL source identity": text(report.rtlSourceDigest),
          "Asserted functional configuration": text(report.functionalConfigDigest),
          "Imported at (host UTC)": text(record.createdAt),
        }}
      />
      <table className="data-table">
        <caption>Original assessment (fixed reference oracle; derived, never supplied by the report)</caption>
        <thead>
          <tr>
            <th scope="col">Expected outcome</th>
            <th scope="col">Firmware verdict</th>
            <th scope="col">Case assessment</th>
            <th scope="col">Completeness</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            {["expectedOutcome", "firmwareVerdict", "caseAssessment", "completeness"].map((key) => (
              <td key={key}>
                <Badge tone={statusTone(assessment[key])}>{text(assessment[key])}</Badge>
              </td>
            ))}
          </tr>
        </tbody>
      </table>
      <p role="status" aria-label="Current import integrity">
        Current integrity (checked {text(current.checkedAt)}): <strong>{text(current.integrity)}</strong> · availability{" "}
        {text(current.availability)} · raw {text(current.files?.raw?.integrity)} · report {text(current.files?.report?.integrity)}
      </p>
      <Reasons codes={current.reasonCodes} label="Current import integrity reasons" />
      <div className="table-scroll">
        <table className="data-table">
          <caption>Normalized phase observations (as asserted; null stays absent)</caption>
          <thead>
            <tr>
              <th scope="col">Phase</th>
              {FIELDS.map((name) => (
                <th scope="col" key={name}>
                  {LABELS[name]}
                </th>
              ))}
              <th scope="col">Firmware verdict</th>
              <th scope="col">Completeness</th>
              <th scope="col">Declared clock (own domain)</th>
              <th scope="col">Normalizer unknowns (as supplied)</th>
            </tr>
          </thead>
          <tbody>
            {(Array.isArray(report.cases) ? report.cases : []).map((item: Data) => (
              <tr key={item.phase}>
                <th scope="row">{text(item.phase)}</th>
                {FIELDS.map((name) => (
                  <td key={name}>
                    <code>{word(item.raw?.[name])}</code>
                  </td>
                ))}
                <td>{text(item.firmwareVerdict)}</td>
                <td>{text(item.completeness)}</td>
                <td>
                  {isObject(item.clock) ? (
                    <code>
                      {item.clock.value} {item.clock.unit} · {item.clock.domain}
                    </code>
                  ) : (
                    "Not declared"
                  )}
                </td>
                <td>
                  {Array.isArray(item.unknowns) && item.unknowns.length ? (
                    <ul aria-label={`Unknowns ${item.phase}`}>
                      {item.unknowns.map((entry: unknown, index: number) => (
                        <li key={index}>{String(entry)}</li>
                      ))}
                    </ul>
                  ) : (
                    "None declared"
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul aria-label="Import qualification">
        <li>Normalization authority: {text(record.qualification?.normalizationAuthority)}</li>
        <li>Producer authenticity: {text(record.qualification?.producerAuthenticity)}</li>
        <li>Execution allowed: {record.qualification?.executionAllowed === false ? "no" : "not reported"}</li>
        <li>Timing: {text(record.qualification?.timing)}</li>
        <li>Full-system equivalence: {text(record.qualification?.fullSystemEquivalence)}</li>
      </ul>
    </section>
  );
}

function ComparisonResult({
  view,
  native,
  heading,
  busy,
  onRecheck,
}: {
  view: Data;
  native: Data | null;
  heading: React.RefObject<HTMLHeadingElement | null>;
  busy: boolean;
  onRecheck: () => void;
}) {
  const record: Data = view.record || {},
    current: Data = view.current || {};
  const stale = current.integrity !== "valid";
  const external: Data = record.sources?.external || {};
  const clocks: Data | null = isObject(native?.clocks) ? native!.clocks : null;
  return (
    <section className="hardware-comparison-result" aria-label="Hardware comparison result">
      <h4 tabIndex={-1} ref={heading}>
        Comparison <code>{text(record.comparisonId)}</code>
      </h4>
      <p role="status" aria-label="Original comparison decision">
        Original decision: <Badge tone={statusTone(record.overallStatus)}>{text(record.overallStatus)}</Badge>{" "}
        {STATUS_TEXT[record.overallStatus] || ""} (recorded {text(record.createdAt)})
      </p>
      <p role="status" aria-label="Current comparison integrity">
        Current integrity: <strong>{text(current.integrity)}</strong> · current status{" "}
        <Badge tone={statusTone(current.status)}>{text(current.status)}</Badge> (checked {text(current.checkedAt)})
      </p>
      {stale && (
        <p className="hint">
          A source changed or became unavailable after this decision. The original decision is retained history, not a
          currently verified result.
        </p>
      )}
      <p>
        Imported, user-normalized evidence · producer <code>{text(external.producer)}</code> (asserted, not attested) ·
        scope {text(record.qualification?.scope)} · timing {text(record.qualification?.timing)} · full-system equivalence{" "}
        {text(record.qualification?.fullSystemEquivalence)}.
      </p>
      <Reasons codes={record.reasonCodes} label="Original decision reasons" />
      <Reasons codes={current.reasonCodes} label="Current integrity reasons" />
      <KeyValues
        values={{
          "Native source (original)": `${text(record.sourceStates?.native?.integrity)} / ${text(record.sourceStates?.native?.availability)} / ${text(record.sourceStates?.native?.completeness)}`,
          "External source (original)": `${text(record.sourceStates?.external?.integrity)} / ${text(record.sourceStates?.external?.availability)} / ${text(record.sourceStates?.external?.completeness)}`,
          "Native source (current)": `${text(current.sources?.native?.integrity)} / ${text(current.sources?.native?.availability)}`,
          "External source (current)": `${text(current.sources?.external?.integrity)} / ${text(current.sources?.external?.availability)}`,
          "Native capture digest": text(record.sources?.native?.captureDigest),
          "External raw digest": text(external.rawDigest),
        }}
      />
      {(Array.isArray(record.rows) ? record.rows : []).map((row: Data) => (
        <div className="table-scroll" key={row.mapping?.phase}>
          <table className="data-table" aria-label={`Comparison ${row.mapping?.phase}`}>
            <caption>
              Phase {text(row.mapping?.phase)} · run case {text(row.mapping?.runCaseId)} ↔ external case{" "}
              {text(row.mapping?.externalCaseId)} · {text(row.status)}
            </caption>
            <thead>
              <tr>
                <th scope="col">Field</th>
                <th scope="col">Native (Renode + RTL)</th>
                <th scope="col">External (user-normalized)</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {(Array.isArray(row.fields) ? row.fields : []).map((item: Data) => (
                <tr key={item.name}>
                  <th scope="row">
                    {LABELS[item.name] || item.name} <code>{item.name}</code>
                  </th>
                  <td>
                    <code>{word(item.native)}</code>
                  </td>
                  <td>
                    <code>{word(item.external)}</code>
                  </td>
                  <td>{text(item.status)}</td>
                </tr>
              ))}
              <tr>
                <th scope="row">Firmware verdict (this phase)</th>
                <td>{text(row.firmwareVerdicts?.native)}</td>
                <td>{text(row.firmwareVerdicts?.external)}</td>
                <td>{text(row.firmwareVerdicts?.status)}</td>
              </tr>
              <tr>
                <th scope="row">Whole-case assessment (displayed, not an equality axis)</th>
                <td>{text(row.caseAssessments?.native)}</td>
                <td>{text(row.caseAssessments?.external)}</td>
                <td>—</td>
              </tr>
            </tbody>
          </table>
          <Reasons codes={row.reasonCodes} label={`Reasons ${row.mapping?.phase}`} />
        </div>
      ))}
      <section aria-label="Clock facts for this comparison">
        <p>
          <strong>Timing not evaluated.</strong> No cross-simulator clock mapping exists; values are compared without
          timing, order or throughput.
        </p>
        <ul>
          <li>
            Native requested virtual durations:{" "}
            {clocks?.requestedVirtual
              ? `${clocks.requestedVirtual.afterRun} ns / ${clocks.requestedVirtual.afterSettle} ns (requested, not observed)`
              : "Not reported"}
          </li>
          <li>
            Native RTL clock: {clocks?.rtl ? `${clocks.rtl.domain} · configured ${clocks.rtl.configuredHz} Hz · ${clocks.rtl.timestampMapping}` : "Not reported"}
          </li>
          <li>External declared clocks are shown per phase with the selected import, in their own domain and units.</li>
        </ul>
      </section>
      <button className="button" type="button" disabled={busy} onClick={onRecheck}>
        Recheck current integrity
      </button>
    </section>
  );
}
