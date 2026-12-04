# STV-T007 repair r3 evidence

This bundle is the successor verification for STV-T007 after the independent review
`stv-t007-review-round3.md` (0 Blocker / 2 Major / 3 Nit). It supersedes `../stv-t007-r2/` (see
`../stv-t007-r2/SUPERSEDED.md`). It closes no acceptance case and implies no user acceptance. The record
files are intentionally unchanged.

## Candidate identity

| Item | Value |
| --- | --- |
| Branch | `feature/002-hardware-verification-workbench` |
| Base head | `034e9c6f` |
| Verified revision | `67b758ad42f7fda860e93e13a39e5fa8d689cab4` (clean tree before and after every command) |
| Repair commits | `9818fd58` (binding table and tests), `67b758ad` (STV-T006 expectation follow-up) |
| Platform | SDK pin `ba3439a7fe110c818aa370f5477dd4f07aeae45c` (unchanged). A-006 at platform `94d17e7b9`. |
| Bundles | `m2r1-vcd` (`20261128T153234Z-0c06d6f8`) and `m2r1-none` (`20261128T153039Z-82bbca34`) are read only. `m0-final` is the default for the existing suites b, c, j and k. All are unchanged. |

**Earlier attempt, not retained.** A first evidence run on `9818fd58` was stopped after command b reported
1 failure. The STV-T006 test still expected the old "Provenance is not retained" limitation, which r3
deliberately replaces with `PROVENANCE_MISSING` (T7R3-02). This was a deterministic expectation change,
not host load. It was fixed in `67b758ad`, and the complete set was rerun on that revision; the partial run
is not retained.

## The run-record binding table (T7R3-01, T7R3-02)

`reader.binding_violations` is called by `evaluate_hardware_sources`. That single decision serves
`GET hardware-result` and every `GET hardware-artifacts`.

**What does the pinning.** The provider's Studio run record (`runtimeStatus.execution`) is kept outside the
hardware Argus root. Together with the frozen snapshot, it pins what the root must hold.

**On any violation:**
- the hardware source integrity is `invalid` (`RTL_ARTIFACT_UNAVAILABLE`);
- every download returns 409;
- disagreeing provenance is not projected;
- a recorded-but-missing provenance group is never described as "not retained".

| Member / group | Required present when | Bytes / fields bound to |
| --- | --- | --- |
| `capture.json` | provider source complete and `execution.capture.byteDigest` set | `execution.capture.byteDigest`; run identity, unless the provider recorded it invalid (honest boundary, T7R3-03) |
| provenance group (`provenance.json`, `build-receipt.json`, `reference-provenance.json`) | `hardwareEvidence.provenance == "retained"` (source complete) | see the provenance pins below |
| `trace-status.json`, `trace.vcd` | profile trace `vcd` and `execution.trace` records them | `execution.trace.statusDigest` / `traceDigest`; status runId, nonce and size; the VCD header |
| exact retained set | `hardwareEvidence.artifacts` recorded (runs settled by this Studio; new in r3) | every role, `sha256` and `sizeBytes` equal: nothing more, nothing less |
| anything else | never | trace members on a trace-off run, a member the record says was not retained, and any file in the root other than `manifest.json`, the event stream and indexed artifacts |

**Provenance pins:**
- receipt and source-provenance digests (snapshot);
- run, snapshot, contract and artifacts (snapshot);
- `generatedScriptDigest` and `launchDigest` (`execution`);
- `tools`, equal to the retained receipt's tools;
- `baselines.reference`, equal to the enrolled build's `sourceRevision`;
- `provider`;
- the requested-virtual and host clock constants;
- `clocks.rtl` and `limitations`, equal to the derivation from the verified trace.

**Provider change.** `evidence.record_settled_run` now records `hardwareEvidence.artifacts` (role,
`sha256`, `sizeBytes`) after a successful finalize. This is the run-record pin that binds every member
byte-for-byte, including provenance fields that nothing else records.

### Residual (out of scope)

- **Run-record rewrite.** The run record lives in the same data root (`studio.sqlite` and run state). An
  actor who can also rewrite the run record consistently can defeat every binding.
- **Runs settled before r3.** These lack `hardwareEvidence.artifacts`. For them,
  `baselines.platform`, `baselines.studio` and `clocks.host.finalObservationValue` stay unbound; the test
  asserts this residual explicitly. All other fields and the presence rules still apply to them.

## Finding dispositions

| ID | Severity | Disposition |
| --- | --- | --- |
| T7R3-01 | Major | Complete binding table above. **Tests** (consistent public-writer rewrites, each giving invalid integrity and 409 for every member): each forged provenance field (generatedScriptDigest, launchDigest, tools, baselines.reference, baselines.platform, provider, clocks.rtl, clocks.host, limitations), each checked with and without the recorded set; trace members added to a trace-off run; an unknown extra file in the root. |
| T7R3-02 | Major | Presence rules for the capture and the provenance group. **Tests:** capture omitted (trace-off and VCD runs) and provenance group omitted, each giving invalid and 409. The STV-T006 test now expects `PROVENANCE_MISSING` (`67b758ad`). |
| T7R3-03 | Nit | The honest boundary is now reached through the foreign-identity branch (another run's capture recorded invalid with an equal digest) and through the unparseable branch (a malformed capture recorded `RTL_RESULT_INVALID`). Both keep the source valid and are never PASS; the same bytes recorded as `verified` give invalid. |
| T7R3-04 | Nit | This README cites A-006 at `94d17e7b9` and makes no "all recorded" claim. The stale `b/c/i` role text is fixed in this manifest and corrected for r2 in `../stv-t007-r2/SUPERSEDED.md`. Process note: no new out-of-allowlist path was introduced in r3. Every path edited here already has an STV-T007 row: `reader.py` and the two STV-T007 test files by allowlist; `evidence.py` and `test_hardware_verification_evidence.py` by A-006. |
| T7R3-05 | Nit | The STV-T006 comment now says that an identity mismatch stays a pure result fact only when the provider itself recorded that capture as invalid with the same digest, and it references the r3 boundary test. |

## Paths outside the original STV-T007 allowlist

These are recorded in platform amendment A-006 at `94d17e7b9`:

| Path | Original tasks |
| --- | --- |
| `providers/renode_verilator/enrollment.py` | STV-T002 |
| `providers/renode_verilator/preparation.py` | STV-T003 |
| `providers/renode_verilator/adapter.py` | STV-T003 |
| `providers/renode_verilator/execution.py` | STV-T004, STV-T009 |
| `providers/renode_verilator/evidence.py` | STV-T006 |
| `providers/renode_verilator/owner.py` | STV-T004, STV-T009 |
| `tests/e2e/hardware-artifacts.spec.ts` | none |
| `tests/integration/test_hardware_verification_evidence.py` | STV-T002, STV-T006 |

## Commands and outcomes

Argv, times, exit status and log hashes are in `candidate-evidence-manifest.json`.

| ID | Command | Result |
| --- | --- | --- |
| a | pytest `test_hardware_artifacts.py`, `test_hardware_retention.py` | exit 0: **98 passed** (FRESH NATIVE m2r1-vcd/m2r1-none) |
| b | pytest the five provider/evidence files (m0-final) | exit 0: **274 passed** |
| c | pytest the nine retention/backup/recovery/advanced API files | exit 0: **145 passed** |
| j | pytest the STV-T008 import/comparison files | exit 0: **81 passed** |
| k | pytest `test_hardware_rerun.py` (STV-T009) | exit 0: **23 passed** |
| d | b against m2r1-none | exit 0: **274 passed** |
| e | `npm run typecheck` | exit 0 |
| f | `npm run build` | exit 0 |
| g | contract regeneration plus `git diff --exit-code -- packages/contracts` | exit 0 (byte-stable) |
| h | Playwright `hardware-artifacts.spec.ts` (m2r1-vcd) | exit 0: **4 passed** |

**Totals:** 895 pytest passed, 0 failed, 0 skipped; 4 browser cases passed, 0 skipped. The host was
shared with DX test runs (load average 2.3 to 10). Nothing failed under load, so no isolated rerun was
needed.

## NOT_RUN and limitations

Not run:
- The existing STV-T005 browser spec. The UI is unchanged since r1, where it passed 13 of 13.
- Native cancel-before-trace-close through Studio.
- Natively complete trace coverage (prevented by the A-004 cycle cap).
- Windows (ADR-0069).
- The full linux-regression-selection (STV-T010).
- The independent review of this successor.

Limitations (unchanged from r2):
- **Staging-path window.** A symlink introduced between Start admission and `cpu-prepare` is not
  rechecked by Studio; the outcome is a safe pre-launch failure or silently unavailable tracing.
- **Whole-source refusal.** Downloads are refused for the whole hardware source whenever its current
  integrity is not valid.
- **Run-record trust root.** This is the residual above.

## Files

`candidate-evidence-manifest.json`, `commands/<id>.{stdout,stderr}.log` (sanitized, bounded, force-added),
`h.browser-report.json`, `SHA256SUMS`.
