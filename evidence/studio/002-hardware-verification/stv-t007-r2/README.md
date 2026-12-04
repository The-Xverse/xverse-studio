# STV-T007 repair r2 evidence

This bundle is the successor verification for STV-T007 after the independent review
`stv-t007-review-round2.md` (0 Blocker / 2 Major / 5 Nit). It supersedes `../stv-t007-r1/` (see
`../stv-t007-r1/SUPERSEDED.md`). It closes no acceptance case and implies no user acceptance. The record
files are intentionally unchanged.

## Candidate identity

| Item | Value |
| --- | --- |
| Branch | `feature/002-hardware-verification-workbench` |
| Base head | `1868d4e1` (includes A-002 S-A test/checker edits) |
| Verified revision | `e172925b7068c5d193d7b07e04888d36b8f246cc` (clean tree before and after every command) |
| Repair commit | `e172925b` |
| Platform | SDK pin `ba3439a7fe110c818aa370f5477dd4f07aeae45c` (unchanged); A-006 with the `owner.py` row is platform `e4b8010ba` |
| Bundles | `m2r1-vcd` (`20261128T153234Z-0c06d6f8`), `m2r1-none` (`20261128T153039Z-82bbca34`), `m0-final` (default for the existing suites). All are read only and unchanged. |

## Finding dispositions

| ID | Severity | Disposition |
| --- | --- | --- |
| T7R2-01 | Major | `reader.capture_disagrees` is now part of the shared `evaluate_hardware_sources` decision. The hardware source becomes integrity-invalid (`RTL_ARTIFACT_UNAVAILABLE`) when either: (a) the retained `capture.json` differs from the provider-recorded `byteDigest`; or (b) it names another run, plan, installation or case, and the provider record is absent or says verified. The route then returns 409 for every member, including trace and trace-status on VCD runs. An honest capture that the provider itself recorded as invalid (same digest) stays a result fact and keeps the source valid. **Tests:** a consistent public-writer rewrite with a re-indented capture, on a trace-off run and on a VCD run (every member 409), plus the honest boundary case. |
| T7R2-02 | Major | No code change. The orchestrator recorded the `owner.py` row in A-006 (platform `e4b8010ba`). The premature r1 statement is corrected in `../stv-t007-r1/SUPERSEDED.md` and below. |
| T7R2-03 | Nit | Retention reads the stored comparisons once per plan (`_comparison_index`: the pinned run IDs plus an unresolved flag). All selected hardware runs share that one scan. |
| T7R2-04 | Nit | `ATTACHMENT_CSP` = `default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; sandbox`. It is now strictly tighter than `DEFAULT_CSP`. |
| T7R2-05 | Nit | `tests/integration/test_hardware_rerun.py` (STV-T009) is command `k`. |
| T7R2-06 | Nit | **Retention:** the fixture has a second, unrelated native run. A real STV-T008 comparison of run A does not block retention of run B: B's files are removed and its provider evidence is preserved. The docstring is corrected. **Browser:** a new Playwright case alters the waveform in transit and supplies a self-consistent `Content-Digest`, the same artifact-ID header and the same size. The browser discards it because the recomputed contract artifact ID does not match. The unaltered bytes then download. |
| T7R2-07 | Nit | Documented under the limitations below. |

## Paths outside the STV-T007 allowlist

All are recorded in platform amendment A-006 (`e4b8010ba`); `implementation-files.json` was not edited
by this task.

| Path | Allowlisted to | Reason |
| --- | --- | --- |
| `providers/renode_verilator/enrollment.py` | STV-T002 | Host trace formats for `vcd`-qualified enrollments. |
| `providers/renode_verilator/preparation.py` | STV-T003 | Exact closed `TRACE_VCD` admission for `vcd` builds. |
| `providers/renode_verilator/adapter.py` | STV-T003 | R5R2-03 staging-path preflight. |
| `providers/renode_verilator/execution.py` | STV-T004, STV-T009 | Post-release trace recheck and the runtime trace record. |
| `providers/renode_verilator/evidence.py` | STV-T006 | `trace`/`trace-status` indexing and trace provenance clocks. |
| `providers/renode_verilator/owner.py` | STV-T004, STV-T009 | T7-07 single strict claim parser. |
| `tests/e2e/hardware-artifacts.spec.ts` | none | STV-T007 browser spec. |
| `tests/integration/test_hardware_verification_evidence.py` | STV-T002, STV-T006 | **New in r2, not yet in A-006.** One assertion of `test_real_native_capture_retained_under_another_run_is_never_pass` changes: the source is now integrity-invalid under the T7R2-01 rule, and the test still asserts never PASS. |

## Commands and outcomes

Argv, times, exit status and log hashes are in `candidate-evidence-manifest.json`.

| ID | Command | Result |
| --- | --- | --- |
| a | pytest `test_hardware_artifacts.py`, `test_hardware_retention.py` | exit 0: **82 passed** (FRESH NATIVE m2r1-vcd/m2r1-none) |
| b | pytest the five provider/evidence files (m0-final) | exit 0: **274 passed** |
| c | pytest the nine retention/backup/recovery/advanced API files | exit 0: **145 passed** (the earlier A2-E6 failures are resolved by A-002 S-A) |
| j | pytest the STV-T008 import/comparison files | exit 0: **81 passed** |
| k | pytest `test_hardware_rerun.py` (STV-T009) | exit 0: **23 passed** |
| d | b against m2r1-none | exit 0: **274 passed** |
| e | `npm run typecheck` | exit 0 |
| f | `npm run build` | exit 0 |
| g | contract regeneration plus `git diff --exit-code -- packages/contracts` | exit 0 (byte-stable) |
| h | Playwright `hardware-artifacts.spec.ts` (m2r1-vcd) | exit 0: **4 passed** |

**Totals:** 879 pytest passed, 0 failed, 0 skipped; 4 browser cases passed, 0 skipped. The host was
shared with DX test runs (load average about 6.5). No command failed, so no isolated rerun was needed.

## NOT_RUN and limitations

Not run:
- The existing STV-T005 browser spec `hardware-verification.spec.ts`. The results panel is unchanged
  since r1, where it passed 13 of 13.
- Native cancel-before-trace-close through Studio.
- Natively complete trace coverage (prevented by the A-004 cycle cap).
- Windows (ADR-0069).
- The full linux-regression-selection (STV-T010).
- The independent review of this successor.

Limitations:
- **Staging-path window (T7R2-07).** Preflight and Start's own readiness recheck both refuse a symlinked
  staging path for a VCD run. A link introduced after Start admission and before `cpu-prepare` creates
  the run directory is not rechecked by Studio. In that window the anchored staging I/O, or the native
  adapter's own no-symlink rule, makes the run fail before launch or makes tracing silently
  `unavailable`. That outcome is safe: no false trace and no change to the HAL capture.
- **Whole-source refusal.** Downloads are refused for the whole hardware source whenever its current
  integrity is not valid; one disagreeing member blocks all of them.

## Files

`candidate-evidence-manifest.json`, `commands/<id>.{stdout,stderr}.log` (sanitized, bounded, force-added),
`h.browser-report.json`, `SHA256SUMS`.
