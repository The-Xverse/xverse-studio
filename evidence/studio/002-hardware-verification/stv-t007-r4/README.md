# STV-T007 repair r4 evidence

This bundle is the successor verification for STV-T007 after the independent review
`stv-t007-review-round4.md` (0 Blocker / 2 Major / 3 Nit). It supersedes `../stv-t007-r3/` (see
`../stv-t007-r3/SUPERSEDED.md`). It closes no acceptance case and implies no user acceptance. The record
files are intentionally unchanged.

## Candidate identity

| Item | Value |
| --- | --- |
| Branch | `feature/002-hardware-verification-workbench` |
| Base head | `1464291c` |
| Verified revision | `3c79ff0b7fe15fb67ada085fd325ef43d45ebccf` (clean tree before and after every command) |
| Repair commit | `3c79ff0b` (changes only `hardware_verification/reader.py` and `tests/integration/test_hardware_artifacts.py`) |
| Platform | SDK pin `ba3439a7fe110c818aa370f5477dd4f07aeae45c` (unchanged). A-006 at platform `94d17e7b9`. |
| Bundles | `m2r1-vcd` and `m2r1-none` (read only); `m0-final` is the default for b, b2, j and k. All are unchanged. |

## Finding dispositions

| ID | Severity | Disposition |
| --- | --- | --- |
| T7R4-01 | Major | **Rule:** the result's `reasonCodes` come only from the run record (`execution.reasonCodes`) and the reader's own recomputed reducer, integrity and trace codes. The hardware event stream's `run-finalized` codes are no longer projected. The provider passed exactly `execution.reasonCodes` plus the trace codes to `finalize`, so dropping them loses nothing, and a forged stream cannot add codes. **Test (the reviewer's probe):** byte-identical originals plus a forged control annotation and forged finalize codes, on a trace-off run and a VCD run. The result equals the honest one and the downloads return the originals. |
| T7R4-02 | Major | New binding-table row "finalized root". A closed manifest is a violation unless `hardwareEvidence.state` is `complete` or `incomplete` (`SOURCE_NOT_IMPLIED`) and equals the manifest's `evidenceStatus` (`SOURCE_STATE_DISAGREES`). Provenance of such a root is not projected. Honest aborted roots (`writerState` failed) keep their earlier `incomplete`/`invalid` reading. **Tests:** the reviewer's failed-writer record with a substituted complete root carrying forged unpinned provenance gives invalid, no provenance and 409 for every member; a state-disagreement case. **Control:** positive, IRQ-negative, trace-off, user-stopped and `m2r1-none` FRESH NATIVE runs stay valid. |
| T7R4-03 | Nit | A deleted or emptied root, for a source the provider recorded as settled, is now `invalid` with "recorded originals are missing", never "not retained yet". Nothing is served. Tested for both deleted and emptied roots. |
| T7R4-04 | Nit | A platform A-006 wording item. The proposed wording is given to the orchestrator; Studio is unchanged. |
| T7R4-05 | Nit | `../stv-t007-r2/SUPERSEDED.md` now names r3's verified revision `67b758ad`. `../stv-t007-r3/SUPERSEDED.md` records the r3 manifest corrections (the `notRun` wording and the empty `reviewFindings`). This manifest lists `reviewFindings`. |

The binding table in `reader.py` and in `../stv-t007-r3/README.md` gains the "finalized root" row. All other
rows are unchanged, and so is the stated residual: an actor who can also rewrite the run record
consistently (same data root) is out of scope.

## Commands and outcomes

Argv, times, exit status and log hashes are in `candidate-evidence-manifest.json`.

| ID | Command | Result |
| --- | --- | --- |
| a | pytest `test_hardware_artifacts.py`, `test_hardware_retention.py` | exit 0: **104 passed** (FRESH NATIVE m2r1-vcd/m2r1-none) |
| b | pytest the five provider/evidence files (m0-final) | exit 1: **273 passed, 1 failed (load-sensitive; see below)** |
| b2 | the failed node from b, run in isolation (both parametrized cases) | exit 0: **2 passed** |
| j | pytest the STV-T008 import/comparison files | exit 0: **81 passed** |
| k | pytest `test_hardware_rerun.py` (STV-T009) | exit 0: **23 passed** |

**The load-sensitive failure in b.** The failing node was
`tests/integration/test_renode_verilator_execution.py::test_native_direct_renode_run_retains_actual_two_phase_capture[poll-and-irq]`
(STV-T004).

- **What failed:** its live-child inspection measured a largest `/proc` sampling gap of 10.44 ms against
  its 10 ms bound (`LiveChildInspection.max_gap`).
- **Host conditions:** the host was shared with DX test runs, at load average about 6.3.
- **Why it is not caused by r4:** r4 changes only the evidence reader and STV-T007 tests. It does not
  touch the native launch, the child environment or the sampling path.
- **Rerun:** both parametrized cases passed in isolation on the same clean revision (command b2, load
  average about 5.2).
- **Retention:** both runs are retained.

**Totals:** 481 pytest passed and 1 failed in the full set, plus 2 passed in the isolated rerun; 0 skipped.

## NOT_RUN and limitations

Not requested for r4 and not re-run, because r4 has no frontend, contract, retention or provider change
(their last results are in `../stv-t007-r3/` on `67b758ad`):

| Command | Content | Last result on `67b758ad` |
| --- | --- | --- |
| c | retention, backup and recovery suites | 145 passed |
| d | provider suites on `m2r1-none` | 274 passed |
| e, f, g | typecheck, build, contract regeneration | exit 0 |
| h | `hardware-artifacts.spec.ts` | 4 passed |

Also not run:
- The STV-T005 browser spec (unchanged UI; 13 of 13 in r1).
- Native cancel-before-trace-close through Studio.
- Natively complete trace coverage (prevented by the A-004 cap).
- Windows (ADR-0069).
- The full linux-regression-selection (STV-T010).
- The independent review of this successor.

Limitations (unchanged from r3):
- the staging-path window between Start admission and `cpu-prepare`;
- downloads are refused for the whole source whenever its current integrity is not valid;
- the run-record trust root.

## Files

`candidate-evidence-manifest.json`, `commands/<id>.{stdout,stderr}.log` (sanitized, bounded, force-added),
`SHA256SUMS`.
