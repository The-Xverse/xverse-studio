# DX-T011 final verification evidence

Platform 025 and Studio 003, Virtual Silicon DX. This evidence addresses E-36, the release and rollback guide, and the final Linux qualification. It supports a user decision on the exact pair. The previous DX-T010 bundles are preserved with their own verdicts. The correction note next to `dx-t010-r1/` records the changes to its historical interpretation.

## Candidate and scope

| Identity | Value |
| --- | --- |
| Tested Studio commit | `a986b7e8a96eddfd6502e667de8679a0ba883587` |
| Tested platform DX commit | `c30ff1b29de9c6860d9abdfb8e20ad9408873ab4` |
| Studio guide | `docs/implementation/VIRTUAL_SILICON_DX_GUIDE.md` |
| Identity records | `run/candidate-before.txt` and `run/candidate-after.txt` identify both clean candidates |
| Run boundaries | E-30/E-32 numeric gate and foreign-process rules, E-34 per-part windows, E-35 (10) part caps, E-36 six-reject cap on PA and checked candidate identities |
| Tool and build records | `run/tool-versions.txt`, VSIX digests, lock, type-check and build results, `run/dist-SHA256SUMS`, and the tested 024 identity |
| Counted parts | Three consecutive valid PA attempts, R-1 Studio, platform, browser, L-01/L-16b/L-12/L-17, and L-07/L-11h |

## Run results

### Pause qualification

| Attempt | Verdict | JUnit | Host samples | Peak one-minute load |
| --- | --- | --- | --- | --- |
| 1 | Valid | 8 passed, 0 skipped | 52 | 3.46 |
| 2 | Valid | 8 passed, 0 skipped | 53 | 3.22 |
| 3 | Valid | 8 passed, 0 skipped | 53 | 2.71 |

All three attempts completed consecutively with no busy samples and identical recorded observations. PA-05 classified the model as time-driven. PA-06 qualified instruction stepping and PA-07 qualified halting with a pending interrupt. PA-08 classified stepping with an enabled pending interrupt as unsupported, with zero handler entries in 400 steps in each attempt. PA-09 retained its atomic APB observation. The source records are `run/pa/attempt-{1,2,3}/{junit.xml,verdict.json,pytest.log}`.

### Studio regression

Attempt 1 was valid with a peak one-minute load of 3.07 and zero busy samples. The counted JUnit reports 1,237 passes, one failure, zero errors and zero skips. The failure is `tests/integration/test_preflight.py::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan`, with the extra `observations` readiness fact. This matches A2-K5, accepted for the 024 candidate in `specs/024-rtl-verification-studio/acceptance-decision.md` §3.1. The final DX request must ask for its disposition on this pair. DX-AC16a remains FAIL.

### Platform, browser and live verification

| Part | Attempt | Counted result | Evidence path under `run/` |
| --- | --- | --- | --- |
| Platform | 1 | Valid, 207 passed, zero failures or skips | `platform/attempt-1/platform-junit.xml` |
| Browser | 1 | Valid, 30 passed, zero failures or skips | `e2e/attempt-1/e2e-report.json` |
| Live | 1 | Valid, L-01, L-16b, L-12 and L-17 passed | `live/attempt-1/live/` |
| Live VS Code | 1 | Valid, L-07 and L-11h passed | `live-vscode/attempt-1/live-vscode/` |

Live JU-11 reported two cases, two passes, zero failures, zero errors and zero skips. For `irq-disconnected` the JUnit evidence preserves the expected firmware failure and passing case assessment. The same distinctions appear in the L-01 browser capture. Studio NS-22 recorded a median developer-session startup latency of 3.896 s over ten attempts. The relay diagnostics contain one intentional negative-control violation and zero foreign requests with credentials. Runtime and temporary-process survivor counters were zero before or after as applicable, and the launcher released the host reservation.

### Load evidence and cadence observation

The retained sampler has 710 rows, no busy samples and no reported one-minute load above 8.0. All eight wrapper verdicts recompute from the retained samples with each E-34 window. The additional scratch audit exited 1 because it identified one interval above its supplemental 12-second check. The gap was 16 seconds between 12:34:13 and 12:34:29 UTC, within PA attempt 1. Its endpoint one-minute loads were 2.17 and 2.98. The 10-second cadence is stated in A-002 E2. E-30 defines no cadence-gap rule for voiding an attempted part. The wrapper counts PA attempt 1 as valid. The interval remains a disclosed loss of observation between those timestamps and is carried into the review.

### Acceptance evidence

The verification summary follows the witness families in platform `acceptance.md`. This bundle records observations for the user decision, including residuals.

| Case | Recorded result or disposition |
| --- | --- |
| DX-AC01 through DX-AC04 | Passed on the counted selections and L-01. The X9R2-05 relay negative control detected its deliberate violation. |
| DX-AC05 through DX-AC08 | Passed on Studio, browser and live L-07 witnesses for the Linux reference profile. |
| DX-AC09 | UNSUPPORTED for `stepWithPendingIrq`, per PA-08. |
| DX-AC10 through DX-AC14 | Passed on Studio, platform, browser and corresponding live witnesses. |
| DX-AC15 | Passed on JU-01 through JU-17 including the live JU-11 reference suite. |
| DX-AC16a | FAIL on the reproduced A2-K5 residual. |
| DX-AC16b and DX-AC16c | Passed on the rollback, capacity, credential-rotation, prune and startup-latency witnesses. |
| DX-AC16d | NOT_RUN on Windows, per ADR-0069. |
| DX-AC16e | Separate review and acceptance request follow assembly. |
| DX-AC16f | Counted final run and guide available. The all-pass requirement has an A2-K5 exception for user disposition. |
| DX-AC17 | Passed on the platform and Studio witnesses and live L-17. |

## Carried findings and verification

| Finding | Evidence to inspect |
| --- | --- |
| X10R2-01 and X10R2-02 | E-36 test nodes in `test_dx_junit.py` cover cancellation, early and loop exceptions, restore and write, the XML bound, cleanup types, mismatch identity and non-HTTP reason types. Verify them in the counted Studio JUnit. |
| X10R2-03 | Added exact tests for 401 during polling, polling transport retry, internal error, write failure and pre-case cancellation. Coverage-only tests already green on the predecessor are recorded as such. The prior 90 s predecessor claim is corrected in E-36 and the DX-T010 note. |
| X10R2-04 | The final kit records an actual separate run session, checks ownership before signalling and retains a short abort trial. Predecessor evidence shows the shared-session failure. The first DX-T011 preflight exposed a separate working-directory ownership error. It stopped before counted tests and is retained under `preflight-rejected-01/`. The final reservation check repeats both bystanders from the Studio worktree. |
| X10R2-05 and X10R2-06 | Studio DX-T010 `studioFiles` is reconciled to its 27 allowlisted paths. The new correction note preserves the older evidence bytes and records wording, provenance and interruption gaps. |
| X10R2-07 | The sanitizer self-test keeps the scalar sample counters while still redacting actual process identifiers. The corrected DX-T010 sample counts are in its correction note. |
| X10R2-08 | New test-level and teardown checks cover both the test runtime base and the fallback. CL-09 passed alone with zero runtime key directories on both sides. The earlier stale directory attribution remains unconfirmed. Verify run-level counts before and after the full suite. |
| X10R2-09 | Counted Studio tests check the source launch sites and the synthetic shell, JSON, template and dynamic TypeScript examples. |
| VR7-02 and VR7-03 | Counted browser checks assert compact Select buttons, badge fact alignment, and the same-line socket-path placeholder. Trial logs include the two deliberate layout regressions and their effects on the browser assertions. |

The focused successor trials recorded 8 CLI and 20 JUnit passes. The full inherited contract preflight recorded 154 passes and one failure because a test-environment name was identified as a CLI error code. The focused run verified the correction. The final counted verification is a separate run. The two abbreviated host paths in predecessor test failures are represented with placeholders in the copied bundle. Raw logs remain in scratch.

## Evidence integrity

The launch-time kit hash manifest is in `provenance/kit-at-launch.sha256`. The unmodified kit is retained under `procedures/` alongside the executed post-run assembly script and supplemental verifier. The latter's exact output and exit are retained in `provenance/terminal-audit.json` and `provenance/terminal-audit.exit`. The pre-commit assembly parses XML, JSON and JSONL, reports its text privacy scan in `run/privacy-scan.txt`, and generates `SHA256SUMS`. The adjacent tracked check covers the committed blobs in this bundle and the seven prior counted bundles.
