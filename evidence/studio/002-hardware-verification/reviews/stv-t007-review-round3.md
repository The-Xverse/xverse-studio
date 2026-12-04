# STV-T007 independent implementation review, round 3 (repair successor r2)

- **Target:** Studio `feature/002-hardware-verification-workbench`, range `1868d4e1..034e9c6f`.
  - Code/test commit `e172925b`.
  - Evidence commit `034e9c6f`: `evidence/studio/002-hardware-verification/stv-t007-r2/` and `stv-t007-r1/SUPERSEDED.md`.
- **Repairs reviewed:** `stv-t007-review-round2.md`, findings T7R2-01 to T7R2-07.
- **Normative inputs:** platform worktree `platform-024`, read through `git show`. Scope:
  - `design_draft.md` §5, §9, §10 and §12 (RV-AC13, RV-AC16 to RV-AC18);
  - `contracts/runtime-and-evidence.md` (generated-script identity, result model, retained provenance, hardware Argus source);
  - `capture.schema.json` and `provenance.schema.json`;
  - `egm/amendments/A-006.md` and `implementation-files.json` at `e4b8010ba` and at `94d17e7b9`.
- **Mode:** read-only. Only committed content was reviewed. No repository file was modified.
  - Scratch work used a `git archive 034e9c6f` extraction, `git init` plus commit, the worktree `.venv`, `env.sh`, and
    `PYTHONPATH` set to the extraction's `services/studio-api/src`. The import path was confirmed to resolve to the
    extraction.
  - The scratch was deleted afterwards.
- **Reviewer:** independent agent with no prior context. Date 2026-11-29.

## Counts

| Severity | Count |
| --- | --- |
| Blocker | 0 |
| Major | 2 |
| Nit | 3 |

## Verdicts on the round-2 findings

| ID | Round-2 severity | Verdict |
| --- | --- | --- |
| T7R2-01 | Major | **Resolved for the capture.** See the details below this table. The same class remains open for provenance, for trace members of a trace-off run, and for recorded originals that are missing (**T7R3-01**, **T7R3-02**). |
| T7R2-02 | Major | **Resolved.** Platform `e4b8010ba` adds the `owner.py` row to A-006 and to `implementation-files.json` (tasks STV-T004, STV-T007, STV-T009, amendment A-006). `stv-t007-r1/SUPERSEDED.md` corrects the premature r1 statement without changing the r1 bundle bytes. The r1 `SHA256SUMS` still checks 24/24. |
| T7R2-03 | Nit | **Resolved.** See below this table. |
| T7R2-04 | Nit | **Resolved.** `ATTACHMENT_CSP` is now strictly tighter than `DEFAULT_CSP`: `default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; sandbox`. Directive by directive, see below this table. The header test asserts the new value. |
| T7R2-05 | Nit | **Resolved.** Command `k` runs `tests/integration/test_hardware_rerun.py`: exit 0, 23 passed, and the log hash matches. |
| T7R2-06 | Nit | **Resolved.** See below this table. |
| T7R2-07 | Nit | **Resolved.** The r2 README limitations state the residual staging-path window between Start admission and `cpu-prepare`, and they state that its outcome is safe. |

### T7R2-01 details

- `capture_disagrees` is called inside `evaluate_hardware_sources`, so `hardware-result` and `hardware-artifacts`
  still share one decision.
- **Rule:** a retained capture is a source-integrity disagreement when either condition holds:
  - its digest differs from `execution.capture.byteDigest`;
  - its identity is foreign, or it fails to parse, and the provider record is absent or `verified`.
- **Effect:** the source integrity becomes `invalid` with `RTL_ARTIFACT_UNAVAILABLE`. Every member then returns 409,
  including `trace` and `trace-status`.
- **Reviewer re-run:** the round-2 probe returns 409 for every member on both runs:
  - trace-off: capture;
  - vcd-positive: capture, trace-status and trace.
- **The honest boundary is correct per the contract:**
  - The provider retains `run.capture.data` whatever its verification outcome (`evidence.record_settled_run`).
  - It records `MarkerFact.projection()` = `{byteDigest: H(data), status: "invalid", code}` for the same bytes.
  - A provider-recorded invalid capture with an equal digest is therefore the honest original. It is a result fact
    (`RTL_RESULT_IDENTITY_MISMATCH` or `RTL_RESULT_INVALID`, never PASS) and not a current-integrity change.
  - runtime-and-evidence.md: "retain original bytes, then derive typed values". Malformed capture yields
    `RTL_RESULT_INVALID`.

### T7R2-03 details

- `_comparison_index` scans the stored comparisons once per `state()` call. The scan is lazy: it runs at the first
  selected `renode.verilator` run and is shared by every later one.
- Fail-closed behavior is unchanged:
  - any unadmitted version, or a missing or disagreeing run ID, sets `unresolved`, which blocks every selected
    hardware run;
  - a non-JSON row still raises `ValueError` inside the same `try`, giving `SOURCE_DEPENDENCIES_UNRESOLVED`;
  - `ProofLimit` still refuses the plan.
- The worst case is now 128 reads instead of 16,384.

### T7R2-04 details

`ATTACHMENT_CSP` compared with `DEFAULT_CSP`, directive by directive:

| Directive | `DEFAULT_CSP` | `ATTACHMENT_CSP` |
| --- | --- | --- |
| `default-src` | `'self'` | `'none'` |
| `script-src`, `style-src`, `img-src`, `connect-src`, `object-src` | various | fall back to `'none'` |
| `frame-ancestors` | `'none'` | `'none'` (equal) |
| `base-uri` | `'none'` | `'none'` (equal) |
| `form-action` | absent (unrestricted) | `'none'` |
| `sandbox` | absent | present |

### T7R2-06 details

- **Retention:**
  - The fixture adds a second, unrelated FRESH NATIVE run.
  - The test proves that a real comparison of run A does not block retention of run B: B is removed,
    `snapshotProtected`, `providerEvidencePreserved`.
  - The docstring now matches the test.
  - The restored-root claim assertion was updated only because the fixture now holds two released claims.
- **Browser:**
  - The new Playwright case alters the waveform bytes in transit and keeps the same size, the artifact-ID header and a
    self-consistent `Content-Digest`.
  - The trace row has `sha256: null` (`HardwareArtifactsPanel.tsx`), so only the `artifactIdOf` recomputation in
    `client.ts` can refuse the alteration. The test is therefore a meaningful check of the refusal path.
  - The unaltered bytes then download.
  - This case is in evidence command `h` (4/4). The reviewer did not re-run it.

## Findings

### T7R3-01 — Major — A consistent rewrite of other hardware members is still served as a verified original (provenance; trace members of a trace-off run)

- **Location:** `services/studio-api/src/xverse_studio/hardware_verification/reader.py`:
  - `_provenance_projection` (lines 397-466) compares `provenance.json` only with the frozen snapshot context.
  - `trace_projection` returns `disabled, [], False` before looking at any trace role when
    `context["traceFormat"] != "vcd"`.
  - `read_hardware_artifact` then serves any role in `roles`.
- **Evidence:** a reviewer probe ran on the `034e9c6f` extraction, using FRESH NATIVE m2r1-vcd runs. Each hardware root
  was rewritten through the public `HardwareEvidenceWriter`, so the manifest and annotations stay consistent.
  1. **Trace-off run, `provenance.json` forged:**
     - The probe set `generatedScriptDigest` to `sha256:55…55`. The provider-recorded
       `runtimeStatus.execution.generatedScriptDigest` is `sha256:02d5…5e43`.
     - The original receipt, source provenance and capture were kept.
     - **Result:** `GET hardware-result` returned 200 with `sources[1].integrity == "valid"`, verdict and assessment
       `pass`, and `provenance.generatedScriptDigest` projecting the **forged** value.
     - **Downloads:** every member returned 200, and `provenance` returned exactly the forged bytes.
     - The same outcome occurred with a forged `tools[0].version` and with a forged `baselines.platform.revision`.
  2. **Trace-off run, `trace-status.json` and `trace.vcd` added:**
     - The probe copied the VCD run's waveform and set the status `runId` to this run.
     - The provider record for this run is `execution.trace: null`, and the profile has `trace.format: none`.
     - **Result:** `trace.status == "disabled"` and `integrity == "valid"`.
     - **Downloads:** `trace-status` returned **200** and `trace` returned **200**. A waveform that this run never
       produced is served as a verified original.
- **Why this is the T7R2-01 class:**
  - It is the same consistent-rewrite threat that the r2 repair closes for `capture.json`.
  - runtime-and-evidence.md, generated-script identity: "the retained digest is the original provider-recorded
    preparation identity … Evidence readers … must never … replace a recorded digest".
  - runtime-and-evidence.md, retained provenance: "If current originals are changed/missing, preserve recorded
    identities and show invalid/unavailable".
  - Design §9: "Trace is opt-in and disabled by default".
  - RV-AC13: a tampered artifact downgrades integrity.
  - The run record already holds both `generatedScriptDigest` and `launchDigest`. It holds `execution.trace = null`
    for a trace-off run, and `hardwareEvidence.trace` is absent.
  - As in rounds 1 and 2, reaching this state needs write access to the data root, so the rating is **Major, not
    Blocker**.
  - **Inherent limit:** the run record carries no provenance digest. Fields that nothing records (tools, baselines,
    clocks, limitations) cannot be bound without one.
- **Repair (one shared predicate, as for the capture):**
  1. Make the hardware source `invalid` (`RTL_ARTIFACT_UNAVAILABLE`) when a retained provenance's
     `generatedScriptDigest` or `launchDigest` differs from the run record's `execution` values.
  2. Make it `invalid` when the profile trace format is not `vcd` and a `trace` or `trace-status` role is retained, or
     when `execution.trace` is null and such a role is present.
  3. Optionally, record the provenance digest in the provider's run-record status (`hardwareEvidence`) and bind it as
     the capture is bound. That change touches `evidence.py`/`execution.py` (A-006 rows exist), so record the scope.
  4. Add these probe cases to `test_hardware_artifacts.py`: the result reports `invalid` and every member returns 409.

### T7R3-02 — Major — Originals that the provider recorded as retained, but that are now missing, do not downgrade integrity (capture, provenance group)

- **Location:** `reader.py`:
  - `capture_disagrees` returns `False` when `"capture" not in roles`.
  - `_capture_state` then gives `missing`, which reduces to no reason code.
  - `evaluate_hardware_sources` treats a missing provenance group as "Provenance is not retained for this run".
- **Evidence (the same reviewer probe, consistent public-writer rewrites):**
  1. **Trace-off run, capture omitted:**
     - The run record has `execution.capture = {status: verified, byteDigest: sha256:a6f4…}` and
       `hardwareEvidence.state = complete`.
     - **Result:** 200 with `integrity == "valid"`, `reasonCodes == []`, firmware verdict `unknown` and assessment
       `indeterminate`.
     - **Downloads:** every remaining member returned 200.
  2. **VCD run, capture omitted:** the same result, with the trace still `partial`, and trace, trace-status and
     provenance all served 200.
  3. **Trace-off run, provenance, receipt and source provenance omitted:**
     - The run record has `hardwareEvidence.provenance = "retained"`.
     - **Result:** 200 with `integrity == "valid"`, verdict and assessment `pass`, `provenance: null`, and the
       limitation "Provenance is not retained for this run".
     - **Downloads:** the capture returned 200.
- **Why this matters:**
  - The trace rule from round 1 (T7-06) already makes "recorded verified but not retained" `integrity-invalid`, and
    the probe confirmed it: a dropped trace on the VCD run gives `invalid` and every member 409. The capture and
    provenance follow a weaker rule.
  - The result reports a valid, complete hardware source for a root that lost recorded originals. Delivery acceptance
    keys on "valid complete sources", so this is not only cosmetic.
  - The provenance limitation states something the run record contradicts.
  - runtime-and-evidence.md: "If current originals are changed/missing … show invalid/unavailable", and "A missing
    record stays null/unavailable".
  - No forged bytes are served in these cases, and the verdict is never PASS when the capture is missing. With a
    missing provenance group, however, the verdict is `pass` together with `integrity: valid`.
  - Write access to the data root is again needed. **Major.**
- **Repair:** extend the shared predicate to set `invalid` (`RTL_ARTIFACT_UNAVAILABLE`):
  - when `execution.capture.byteDigest` is non-null and no capture role is retained;
  - when `hardwareEvidence.provenance == "retained"` and the provenance group is absent.

  Restrict both rules to `hardwareEvidence.state == "complete"` if an aborted-writer root must stay `incomplete`
  rather than `invalid`. Add both probe cases as tests.

### T7R3-03 — Nit — The honest-boundary test does not exercise the boundary branch it names

- **Location:** `tests/integration/test_hardware_artifacts.py::test_honest_provider_recorded_invalid_capture_keeps_source_integrity`.
- **Evidence:**
  - The test changes only the record (`status=invalid`) and keeps the run's own capture, whose identity matches the
    context.
  - `capture_disagrees` therefore returns `False` through `foreign == False`. It would return the same if the
    `recorded.get("status") == "verified"` condition were deleted.
  - Neither the foreign-identity case nor the unparseable case "recorded invalid with an equal digest, so the source
    stays valid" is tested at the reader level. The provider-side retention of such captures is tested in
    `test_renode_verilator_owner.py` (`capture-invalid`, `capture-wrong-nonce`).
  - The STV-T006 test that now expects `invalid` covers only the other side: a foreign capture with no matching
    record.
- **Repair:** add one case in which the retained capture names another run, and the record holds its equal digest
  with `status: invalid`. Expect `integrity == "valid"` and `RTL_RESULT_IDENTITY_MISMATCH`. Optionally add the same
  for a malformed capture with `code: RTL_RESULT_INVALID`.

### T7R3-04 — Nit — An allowlist deviation was implemented before it was recorded again, and the README contradicts itself

- **Location:** `e172925b` edits `tests/integration/test_hardware_verification_evidence.py`, which is allowlisted to
  STV-T002 and STV-T006. The A-006 row for it was added in platform `94d17e7b9` (03:19), after both the code commit
  (02:55) and the evidence commit (03:18).
- **Evidence:**
  - The amendment policy requires the recorded amendment "before implementation". This is the third occurrence of
    this gate, after T7-04 and T7R2-02.
  - This time the deviation was disclosed in the commit message and in the README row ("New in r2, not yet in A-006").
    It is now recorded, and this review is the affected fresh review. It is therefore a **Nit**.
  - The README sentence above that table, "All are recorded in platform amendment A-006 (`e4b8010ba`)", contradicts
    its own last row.
  - The manifest's `m0-final` role text names suites "b/c/i", but r2 has no command `i`.
- **Repair:**
  - In the successor bundle, cite A-006 at `94d17e7b9` and drop "all are recorded".
  - Fix the stale `i` reference.
  - Record the amendment before editing an out-of-allowlist path.

### T7R3-05 — Nit — The change to the STV-T006 assertion is justified, but its stated rationale is incomplete

- **Location:** `tests/integration/test_hardware_verification_evidence.py:983-986`.
- **Evidence:**
  - The new expectation (`invalid` plus `RTL_ARTIFACT_UNAVAILABLE`, still never PASS) is correct. The scenario retains
    a foreign capture that the run record does not record as an invalid original, which is exactly the T7R2-01
    disagreement.
  - The comment, the README and A-006 do not say that the original intent of the test, "an identity mismatch is a
    result fact", now holds only when the provider recorded that capture.
  - A reader could take the test as proof that every identity-mismatched capture invalidates the source. The honest
    provider path keeps the source valid.
- **Repair:** add a short clause to the comment. This pairs with the T7R3-03 test.

## Verified (no finding)

### Capture binding (T7R2-01)

- **Code paths:**
  - A recorded `byteDigest` mismatch gives `True` before any byte read.
  - An unreadable or mismatched member gives `True`.
  - A parse failure gives `True` unless the record is present and not `verified`.
  - A foreign identity (all nine `IDENTITY_FIELDS`) gives `True` unless the record is present and not `verified`.
- **Shared decision:** the predicate shares `evaluate_hardware_sources` with the result route, so there is no route
  divergence. The capture-nonce binding of the trace status still applies whenever the capture state is `verified`.
- **Byte-level probes (reviewer runs on the extraction):**

  | Probe | Integrity | Downloads |
  | --- | --- | --- |
  | Re-indented trace-status, consistent root (VCD) | `invalid` | all 6 return 409 |
  | Trace members dropped (VCD) | `invalid` | all return 409 |
  | Capture entry removed from `manifest.json` only (trace-off) | `invalid` | all return 409 |
  | `manifest.json` re-indented only (same JSON value) | `valid` | 200 |

  The re-indented manifest stays valid because the Argus reader parses the manifest, and no served member changes.
  That is acceptable: sealing the manifest bytes is Argus's concern.
- **Firmware copy:** the probe mutated the installation copy at
  `provider-installations/renode.verilator/<bundle>/firmware.elf`. The result and the downloads are unchanged (`valid`,
  200). This is correct per RV-AC18: historical readback uses frozen snapshot identities, not the current installation.
- **Build receipt and source provenance:** these cannot be forged consistently, because their digests are pinned
  against the snapshot's `buildReceiptDigest` and `sourceProvenanceDigest` (verified by inspection).
- **Residual trust root:** run records live in `studio.sqlite` under the same data root. A writer who can rewrite the
  run record can defeat every run-record binding. This is the same model that rounds 1 and 2 accepted.

### STV-T006 test change

- The reviewer ran `test_real_native_capture_retained_under_another_run_is_never_pass` and
  `test_invalid_missing_or_unavailable_capture_is_never_pass` on the extraction: 2 passed.
- The result stays `capture: null`, `unknown`, `indeterminate`, with `RTL_RESULT_IDENTITY_MISMATCH`.

### Allowlist

At platform `94d17e7b9`, `implementation-files.json` lists:

| Path | Tasks | Amendment |
| --- | --- | --- |
| `reader.py`, `api/app.py` | include STV-T007 | — |
| `retention/service.py`, `test_hardware_artifacts.py`, `test_hardware_retention.py` | STV-T007 | — |
| `test_hardware_verification_evidence.py` | adds STV-T007 | A-006 |
| `owner.py`, `hardware-artifacts.spec.ts` | include STV-T007 | A-006 |

### Evidence

- **Clean archive:** from a clean `git archive 034e9c6f`, `stv-t007-r2/SHA256SUMS` checks 23/23 OK. The file set
  equals the listed set.
- **Command logs:** every manifest command (`a`, `b`, `c`, `d`, `e`, `f`, `g`, `h`, `j`, `k`) has exit 0. Its retained
  stdout and stderr match the size and SHA-256 recorded in the manifest.
- **Totals:** 82 + 274 + 145 + 81 + 23 + 274 = 879 pytest, plus 4 Playwright. This matches the README.
- **Candidate identity:** `e172925b`, with clean-tree checks before and after.
- **Sanitization:** a pattern search found no account name, host path, mount ID, e-mail, PID, token or key material in
  the bundle.

### Reviewer test execution

- **Command `a` equivalent:** `test_hardware_artifacts.py` and `test_hardware_retention.py` on the extraction gave
  **82 passed, exit 0** (143 s, FRESH NATIVE m2r1-vcd/m2r1-none). This matches command `a`.
- **Reviewer probe:** a scratch-only file, since removed, ran 13 cases and all completed. Its observations are cited in
  T7R3-01, T7R3-02 and the Verified section.

## Not reviewed / NOT_RUN by the reviewer

- Playwright `h`, typecheck, build and contract regeneration were not re-run. Their outcomes are taken from the
  evidence logs.
- The provider and evidence suites `b`/`d`, the platform suites `c`, and the STV-T008/STV-T009 suites `j`/`k` were not
  re-run in full. The reviewer ran only the 2 STV-T006 tests named above.
- Windows was not covered (ADR-0069 hold).

**Totals:** Blocker 0 · Major 2 (T7R3-01, T7R3-02) · Nit 3 (T7R3-03, T7R3-04, T7R3-05).
