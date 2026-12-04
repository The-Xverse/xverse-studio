# STV-T007 independent implementation review, round 4 (repair successor r3)

- **Target:** Studio `feature/002-hardware-verification-workbench`, range `034e9c6f..1464291c`.
  - Code/test commits `9818fd58` (binding table `reader.binding_violations`, provider records the exact
    retained set, tests) and `67b758ad` (STV-T006 expectation follow-up).
  - Evidence commit `1464291c`: `evidence/studio/002-hardware-verification/stv-t007-r3/` and
    `stv-t007-r2/SUPERSEDED.md`.
- **Repairs reviewed:** `stv-t007-review-round3.md`, findings T7R3-01 to T7R3-05.
- **Normative inputs:** platform worktree `platform-024` at `94d17e7b9`: `design_draft.md` §5, §9, §10 and
  §12; `contracts/runtime-and-evidence.md` (result model, retained provenance, hardware Argus source);
  `egm/amendments/A-006.md`; `implementation-files.json`.
- **Closing rule applied (orchestrator):** this is the final round for the retained-evidence binding.
  Blocker/Major only for:
  - a forgery, deletion or addition of retained hardware files that keeps downloads 200 or the result
    valid without touching the run record;
  - a false invalidation of an honest run;
  - a regression in STV-T008, STV-T009 or M1 behavior;
  - incorrect evidence.

  Everything else is a Nit. Out of scope (recorded residual): an actor who also rewrites the run record
  consistently; runs settled before this change that lack the retained set.
- **Mode:** read-only. Only committed content was reviewed. No repository file was modified.
  - Scratch work used a `git archive 1464291c` extraction, `git init` plus commit, the worktree `.venv`,
    `env.sh`, and `PYTHONPATH` set to the extraction's `services/studio-api/src`. The import path was
    confirmed to resolve to the extraction.
  - Reviewer probe files were written only into the scratch extraction. The whole scratch area was deleted
    afterwards.
- **Reviewer:** independent agent with no prior context. Date 2026-11-29.

## Counts

| Severity | Count |
| --- | --- |
| Blocker | 0 |
| Major | 2 |
| Nit | 3 |

## Verdicts on the round-3 findings

| ID | Round-3 severity | Verdict |
| --- | --- | --- |
| T7R3-01 | Major | **Resolved for every retained member file.** The provider now records the exact retained set (role, `sha256`, `sizeBytes`) in `hardwareEvidence.artifacts`. A consistent rewrite of any member therefore gives `invalid` and 409 for every member (reviewer probes below). The field-level provenance pins also hold without the set, except for the documented residual fields. The same class remains open for the Argus **event stream** (**T7R4-01**). It also remains open for runs whose provider writer **failed**, because these never get a recorded set (**T7R4-02**). |
| T7R3-02 | Major | **Resolved.** A consistent root that omits the capture or the provenance group gives `CAPTURE_MISSING` or `PROVENANCE_MISSING`, `invalid`, and 409 for every member. The "Provenance is not retained" limitation is suppressed. With the recorded set, dropping the trace (with or without its status) is also `invalid`. |
| T7R3-03 | Nit | **Resolved.** `test_provider_recorded_invalid_capture_is_a_result_fact_not_an_integrity_change` now reaches both branches: the foreign-identity branch (the vcd-negative capture retained under the trace-off run) and the unparseable branch (`parse_capture` fails). Each returns `False` only because the record says `invalid` with an equal digest. The same bytes recorded as `verified` give `invalid`. |
| T7R3-04 | Nit | **Resolved, with residual text errors.** The README cites A-006 at `94d17e7b9` and drops "all are recorded". `stv-t007-r2/SUPERSEDED.md` corrects the r2 citation and the stale `b/c/i` reference without changing the r2 bytes (r2 `SHA256SUMS` still checks 23/23). For new small inaccuracies, see **T7R4-05**. |
| T7R3-05 | Nit | **Resolved.** The STV-T006 comment now states that an identity mismatch stays a pure result fact only when the provider recorded that capture as invalid with the same digest, and it names the r3 boundary test. |

## Findings

### T7R4-01: Major. The hardware event stream is unbound, so forged annotation reason codes are projected into a result that stays `valid` with every download 200

- **Location:**
  - `services/studio-api/src/xverse_studio/hardware_verification/reader.py`:
    - `_hardware_facts` (line 351) takes `facts["reasonCodes"]` from the `run-finalized` annotation;
    - `evaluate_hardware_sources` (lines 750 and 800) adds these `hardware_codes` to the result `reasonCodes`;
    - `binding_violations` (line 546) allows the event stream by name (rule (c)) but binds none of its content.
  - The manifest's recorded and assessed evidence status are likewise not compared with
    `hardwareEvidence.state`.
- **Evidence (reviewer probe):**
  - **Setup:** FRESH NATIVE m2r1-vcd runs on the `1464291c` extraction. The run record was not touched. The
    hardware root was replaced through the public `HardwareEvidenceWriter` with the **byte-identical original
    members** (so the recorded exact set still matches). The forgery was a `control_observed("op-forged", …)`
    annotation plus `finalize(["RTL_FIRMWARE_FAILED", "RTL_CLEANUP_FAILED", "RTL_OBSERVATION_MISMATCH"])`.
  - **Trace-off run:** `GET hardware-result` returned 200 with `sources[1].integrity == "valid"`,
    recorded/assessed `complete`, `firmwareVerdict: pass`, `caseAssessment: pass`, and
    `reasonCodes == ["RTL_FIRMWARE_FAILED", "RTL_CLEANUP_FAILED", "RTL_OBSERVATION_MISMATCH"]`. All 4 downloads
    returned 200.
  - **vcd-positive run:** the same outcome, with `RTL_TRACE_PARTIAL` appended, and all 6 downloads 200.
  - **Control:** an identical rewrite without the forged codes stays `valid` with the honest
    `["RTL_TRACE_PARTIAL"]`. The run-record reason codes are `[]` and `[]`.
- **Why Major under the closing rule:**
  - The event stream is a retained file of the hardware Argus root. Forging it, without touching the run
    record, changes the typed result while integrity stays `valid` and every download stays 200.
  - The forged facts contradict the run record: execution `reasonCodes` is empty and `cleanup` is
    `released`. They also contradict the result itself (`RTL_OBSERVATION_MISMATCH` together with
    `caseAssessment: pass`).
  - runtime-and-evidence.md requires `reasonCodes` from the closed provider facts. Design RV-AC13 requires a
    tampered source to downgrade integrity.
  - **Mitigations:** write access to the data root is required. The forgery can only add codes: it cannot
    remove a code, because every honest annotation code is also derived from the run record or the
    re-verified trace. It cannot produce PASS or change a verdict, an assessment or a served byte. That is
    why this is Major, not Blocker.
- **Repair (one rule in `binding_violations`):**
  - Require the `run-finalized` `reasonCodes` to equal what the provider passed to `finalize`: the
    admitted `execution.reasonCodes` followed by the trace codes that the reader recomputes. The simpler
    alternative is to stop projecting `hardware_codes` at all, because they are redundant with
    `lifecycle_codes` plus `trace_codes`.
  - Optionally record the hardware manifest's event-stream digest (or the finalize reason codes) in
    `hardwareEvidence`, next to `artifacts`.
  - Add the probe above as a test.

### T7R4-02: Major. A run whose provider writer failed has no recorded set, and a substituted complete root is served as valid with forged provenance

- **Location:**
  - `evidence.record_settled_run` (lines 979-988):
    - `status["artifacts"]` is written only after a successful `finalize`;
    - on a `retain` or `finalize` failure, the record is `state: "failed"` while `provenance` stays
      `"retained"`, because that value was set before `retain`.
  - `reader.binding_violations` (lines 550 and 580):
    - the presence rules apply only when `state == "complete"`;
    - the exact-set rule applies only when `artifacts` is present;
    - `hardwareEvidence.state` (`failed`, `not-written`) is never compared with the root, so a finalized
      complete root is accepted for a run whose provider recorded that writing failed.
- **Evidence (reviewer probe):**
  - **Setup:** the FRESH NATIVE vcd-positive run. The run record was given the exact shape that the
    `except HardwareEvidenceError` path produces: `artifacts` removed, `state: "failed"`,
    `reason: "ARGUS_FINALIZE_REFUSED:…"`, and `provenance: "retained"` kept. The root was replaced through
    the public writer with:
    - the original capture, trace status, waveform, receipt and source provenance;
    - a provenance with `baselines.platform.revision = "1"×40`, `baselines.studio.revision = "2"×40` and
      `clocks.host.finalObservationValue = "7"`.
  - **Result:** `integrity == "valid"`, `recordedStatus == "complete"`, verdict `pass`, and the projected
    provenance and clocks show the forged platform and studio revisions and host clock.
  - **Downloads:** all 6 members returned 200, and `provenance` returned exactly the forged bytes.
  - **Control:** the same root under the honest (set-recorded) record gives `invalid`.
- **Why this is not the stated residual:**
  - The residual covers runs settled **before** this change.
  - A writer failure after this change also leaves no set, yet the record explicitly says that the source
    was not completed. The reader can therefore detect the contradiction without any new recorded data.
  - Without the substitution, an honest failed-writer run never reads `valid`: the aborted root reads
    `incomplete` or `invalid`.
- **Precondition:** an honest `retain` or `finalize` failure must occur first, plus write access to the
  data root. If the failure happens at `open`, the record says `provenance: "not-retained"`, so only a
  capture-only root (with the genuine capture, for example from the run-root `hardware-capture.json`
  marker) can be made to read `valid`. That root forges no content, but it still presents a complete
  source the provider recorded as failed. Major, not Blocker.
- **Repair:**
  - When `hardwareEvidence` is present and its `state` is not `complete` or `incomplete`, treat a
    finalized root as a violation (for example `SOURCE_NOT_IMPLIED`). An aborted honest root keeps its
    current `incomplete`/`invalid` reading.
  - When `state` is `complete` or `incomplete`, also require the manifest's recorded status to equal it.
  - Add the probe as a test.

### T7R4-03: Nit. A deleted or emptied hardware root of a run recorded `complete` is described as "not retained yet"

- **Location:** `evaluate_hardware_sources`, together with `binding_violations`, which is skipped when
  `manifest is None`.
- **Evidence (reviewer probe, vcd-positive):**
  - Removing the root, or emptying it, gives `availability: unavailable` and the limitation "No hardware
    evidence source is retained for this run yet."
  - The record says `state: complete` with a recorded set.
  - The result is not `valid`: it is `invalid` here through the trace rule, and `unavailable` for a
    trace-off run. Downloads cannot resolve, so no forged byte is served.
  - Removing only `manifest.json`, or only the event stream, gives `invalid` and 409 for everything.
- **Repair (optional):** when a recorded set or `state: complete` exists and the root is absent or empty,
  report `invalid` with a "recorded originals are missing" limitation.

### T7R4-04: Nit. The A-006 rows do not describe the r3 use of the two out-of-allowlist files

- **Location:** platform `egm/amendments/A-006.md`, at `94d17e7b9`.
- **Evidence:**
  - The `evidence.py` row's purpose is "write verified trace evidence and provenance". r3 adds a new
    responsibility to it: recording the exact retained set in the run record.
  - The `test_hardware_verification_evidence.py` row says "one assertion … now expects source `invalid`".
    `67b758ad` changes a second assertion (`PROVENANCE_MISSING`).
  - Both paths do have an STV-T007 row, so no new out-of-allowlist path exists. The README discloses both
    edits.
- **Repair:** extend the two row descriptions when the records are next updated.

### T7R4-05: Nit. Small inaccuracies in the evidence text

- **Evidence:**
  - `stv-t007-r2/SUPERSEDED.md` says that r3 "verifies repair r3 (`9818fd58`)". The verified revision is
    `67b758ad`, as stated correctly in the r3 README and manifest.
  - The r3 manifest `notRun` still says the STV-T005 spec was "not re-run in r2".
  - The r3 manifest `reviewFindings` is `[]`, although the README dispositions T7R3-01..05.
  - None of these affects a hash, a count or a claimed result.

## Verified (no finding)

### Forgeries of retained members (FRESH NATIVE m2r1-vcd and m2r1-vcd trace-off, run record untouched)

Each case was a consistent rewrite through the public writer unless stated otherwise.

| Probe | Integrity | Downloads | Tokens |
| --- | --- | --- | --- |
| `build-receipt.json` re-serialized | invalid | all 6 return 409 | `ARTIFACT_SET_DISAGREES` |
| `reference-provenance.json` re-serialized | invalid | all 6 return 409 | `ARTIFACT_SET_DISAGREES` |
| `provenance.json` re-serialized (same JSON value) | invalid, provenance not projected | all 6 return 409 | `ARTIFACT_SET_DISAGREES`, `PROVENANCE_DIGEST` |
| `trace-status.json` re-serialized | invalid | all 6 return 409 | `PROVENANCE_RTL_CLOCK`, `PROVENANCE_LIMITATIONS`, `ARTIFACT_SET_DISAGREES`, … |
| `trace.vcd` one body byte changed (same size) | invalid | all 6 return 409 | as above |
| `capture.json` value changed (`irqCount`) | invalid, `capture: null` | all 6 return 409 | `CAPTURE_DISAGREES`, `ARTIFACT_SET_DISAGREES` |
| Trace removed (status kept) | invalid | all 5 return 409 | `ARTIFACT_SET_DISAGREES`, … |
| Trace and status removed | invalid | all 4 return 409 | as above |
| Provenance group removed | invalid | all 3 return 409 | `PROVENANCE_MISSING`, `ARTIFACT_SET_DISAGREES` |
| Writer aborted instead of finalized (same members) | invalid, incomplete | all return 409 | `CAPTURE_MISSING`, `PROVENANCE_MISSING`, … |
| Extra subdirectory, dot-file, or `provenance.json.bak` (direct, no rewrite) | invalid | all 6 return 409 | `MEMBER_UNKNOWN` |
| Event stream file deleted, or `manifest.json` deleted (direct) | invalid | all return 409, or cannot resolve | — |

- **Single-member provenance drops:** the public writer refuses them (`PROVENANCE_MEMBERS_INCOMPLETE`). A
  status-less waveform is also refused (`TRACE_STATUS_MISSING`).
- **Already covered by committed tests (all passed in the reviewer run):**
  - every provenance field: `generatedScriptDigest`, `launchDigest`, `tools`, `baselines.reference`,
    `baselines.platform`, `provider`, `clocks.rtl`, `clocks.host` and `limitations`, each with and without
    the set;
  - trace members added to a trace-off run;
  - a missing capture on both runs.
- **Manifest entry fields:**
  - `sha256` and `bytes` are bound through the set;
  - an unannotated entry gives `ARTIFACT_UNANNOTATED`;
  - type spoofing (`mediaType`, `schemaVersion`, `role`) is refused per member at download.

### Honest runs stay valid

| Run | Integrity | Verdict / assessment | Downloads |
| --- | --- | --- | --- |
| m2r1-vcd trace-off | valid | pass/pass | all 4 return 200 |
| m2r1-vcd vcd-positive | valid | pass/pass | all 6 return 200 |
| m2r1-vcd vcd-negative | valid | fail/pass (expected missing-IRQ) | all 6 return 200 |
| m2r1-vcd user-stopped | valid | pass/pass, `RTL_CANCELLED` | all 6 return 200 |
| m2r1-none trace-off | valid | pass/pass | all 4 return 200 |

- **m0-final:** see the regression runs below. The native m0-final suites include the honest
  valid-source assertions.
- **Field pins on an honest root:**
  - `_expected_rtl` and `trace_limitations` reproduce the provider derivation exactly, for each trace
    status: none, unavailable, and partial/complete;
  - `tools` equals `_tools(receipt)`;
  - `baselines.reference` equals the enrolled build's `sourceRevision` with a null dirty digest.
- **Version dependence:** `PROVENANCE_PROVIDER` compares with the current `PROVIDER_VERSION`. A future
  version bump would invalidate historical runs. The existing annotation check (`validate_extension`)
  already has the same dependence, so this is not new in r3.

### Run-record write of the retained set

- **Placement:** `status["artifacts"]` is assigned only after `writer.finalize(...)` returns. It is never
  assigned on any exception path. The list is built from `writer.artifacts`, which is the exact
  `{role, sha256, sizeBytes}` that `_place` checked against the Argus index.
- **Persistence:** the record is persisted only inside `RunDriver._settle`. `execution["hardwareEvidence"]`
  is set, then `release_run`, then `report.transition(...)`, which calls `StudioReport.save()`. That is one
  `atomic_write` of `state.json`, so the terminal state, the execution record and the set land together or
  not at all.
- **Crash between `finalize` and that save:** `state.json` keeps the previous non-terminal state with no
  `runtimeStatus.execution`. The reader then has no `hardwareEvidence`. A retained provenance fails
  `PROVENANCE_GENERATED_SCRIPT` and `PROVENANCE_LAUNCH` against the absent execution values, so the source
  reads `invalid` and every download returns 409.
  - This outcome is fail-closed, never a false `valid`.
  - It is not a false invalidation of a completed honest run, because the run never recorded completion.
  - It is not stated in the README. A sentence there would help.

### Regression (reviewer runs on the extraction)

| Suite | Bundle | Result |
| --- | --- | --- |
| Command `a`: `test_hardware_artifacts.py`, `test_hardware_retention.py` | FRESH NATIVE m2r1-vcd/m2r1-none | **98 passed, exit 0** (155 s). Matches the evidence. |
| `test_hardware_verification_evidence.py`, `test_renode_verilator_execution.py` (M1 subset of `b`) | m0-final | **81 passed, exit 0** (118 s) |
| `test_hardware_external_import.py`, `test_hardware_comparison.py` (STV-T008, command `j`) | — | **81 passed, exit 0** (87 s). Matches `j`. |
| `test_hardware_rerun.py` (STV-T009, command `k`) | — | **23 passed, exit 0** (180 s). Matches `k`. |

### Evidence

- **Clean archive:** from a clean `git archive 1464291c`, `stv-t007-r3/SHA256SUMS` checks **23/23 OK**. The
  file set equals the listed set. The r2 `SHA256SUMS` still checks 23/23, and `SUPERSEDED.md` is unlisted,
  as stated.
- **Command logs:** every manifest command (`a`, `b`, `c`, `j`, `k`, `d`, `e`, `f`, `g`, `h`) has exit 0.
  Its retained stdout and stderr match the recorded retained size and SHA-256. The pytest pass counts in the
  logs equal the manifest summaries: 98, 274, 145, 81, 23 and 274, for a total of 895, matching the README.
  `h` reports 4 passed.
- **Candidate identity:** the verified revision is `67b758ad` (clean before and after). The aborted earlier
  attempt on `9818fd58` is disclosed.
- **Sanitization:** a pattern search found no account name, e-mail, host or mount path, token or key
  material in the bundle. Paths are `${…}` placeholders. `f.stderr.log` holds only bundler warnings.

### Allowlist

| Path | Allowlist |
| --- | --- |
| `reader.py` | includes STV-T007 |
| `test_hardware_artifacts.py` | STV-T007 |
| `evidence.py` | STV-T006, plus the A-006 row for STV-T007 |
| `test_hardware_verification_evidence.py` | STV-T002 and STV-T006, plus the A-006 row for STV-T007 |

No new out-of-allowlist path was introduced. See T7R4-04 for the row wording.

## Not reviewed / NOT_RUN by the reviewer

- Playwright `h`, typecheck, build and contract regeneration were not re-run; their outcomes are taken from
  the evidence logs.
- The full `b`, `c` and `d` sets were not re-run; only the M1 subset listed above was.
- Windows was not covered (ADR-0069 hold).

**Totals:** Blocker 0 · Major 2 (T7R4-01, T7R4-02) · Nit 3 (T7R4-03, T7R4-04, T7R4-05).
