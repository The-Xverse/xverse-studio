# DX-T011 successor r2 verification evidence

Platform 025 and Studio 003, Virtual Silicon DX. This evidence addresses E-36, the release and rollback guide, and the final Linux qualification. E-36a repairs DX11-R1-01. E-36b corrects the listener fixture identified in DX11-R2-01 and retains diagnostics for DX11-R2-02. Both predecessor bundles retain their original verdicts. The preceding `../dx-t011/` remains hash-locked and records its cadence finding and run verdicts. The previous DX-T010 bundles are preserved with their own verdicts. The correction note next to `dx-t010-r1/` records the changes to its historical interpretation.

## Candidate and scope

| Identity | Value |
| --- | --- |
| Tested Studio commit | `ac13e8d72f6d12d5362f4bf0ced1266468cc5f85` |
| Tested platform DX commit | `677f0ce5ef39a485c4349b1d682f4b3a1d3a11e2` |
| Studio guide | `docs/implementation/VIRTUAL_SILICON_DX_GUIDE.md` |
| Identity records | `run/candidate-before.txt` and `run/candidate-after.txt` identify both clean candidates |
| Run boundaries | E-30/E-32 numeric gate and foreign-process rules, E-34 per-part windows, E-35 (10) part caps, E-36 six-reject cap on PA and checked candidate identities |
| Tool and build records | `run/tool-versions.txt`, VSIX digests, lock, type-check and build results, `run/dist-SHA256SUMS`, and the tested 024 identity |
| Counted parts | Three consecutive valid PA attempts, R-1 Studio, platform, browser, L-01/L-16b/L-12/L-17, and L-07/L-11h |

## Run results

### Pause qualification

| Attempt | Verdict | JUnit | Host samples | Peak one-minute load |
| --- | --- | --- | --- | --- |
| 1 | Valid | 8 passed, 0 skipped | 52 | 3.05 |
| 2 | Valid | 8 passed, 0 skipped | 53 | 2.44 |
| 3 | Valid | 8 passed, 0 skipped | 53 | 1.94 |

The three dedicated pause attempts had identical observations. PA-05 classified the model as time-driven. PA-06 qualified instruction stepping and PA-07 qualified halting with a pending interrupt. PA-08 measured zero interrupt handler entries in 400 steps for `stepWithPendingIrq`, which remains unsupported. PA-09 retained its atomic APB observation. The embedded PA-08 case also passed in the full Studio selection on r2. The predecessor's one failed startup remains recorded. Its reason could not be established.

### Counted Studio, platform, browser and live qualification

| Part | Attempt | Counted result |
| --- | --- | --- |
| Studio | 1 | Valid, 1,237 passed, 1 failed, 0 errors, 0 skipped |
| Platform | 1 | Valid, 207 passed |
| Browser | 1 | Valid, 30 passed |
| Live | 1 | Valid, L-01, L-16b, L-12 and L-17 passed |
| Live VS Code | 1 | Valid, L-07 and L-11h passed |

The sole Studio failure is the recorded A2-K5 signature, an extra `observations` readiness fact in `test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan`. The repaired listener test, the SIGTERM transition regression and the live JU-11 reference suite all passed. JU-11 recorded two cases and two passes. The `irq-disconnected` case retained its expected firmware failure and passing case assessment. NS-22 recorded a median developer-session startup latency of 3.896 s over ten attempts. The relay diagnostics contain one intentional negative-control violation and zero foreign requests with credentials. Runtime and temporary-process survivor counters were zero, and the launcher released the host reservation.

All eight wrapper verdicts recompute from the retained samples with each E-34 window. The 715 sample rows contain no busy samples and no reported one-minute load above 8.0. Peak one-minute load was 4.76 and the longest observed sample interval was 11 seconds. The supplemental audit exited 0 with no findings. The predecessor's 16-second interval is retained in its own bundle.

### Acceptance evidence

| Cases | Recorded result or disposition |
| --- | --- |
| DX-AC01 through DX-AC04 | Passed on the counted selections and L-01. The X9R2-05 negative control detected its deliberate violation. |
| DX-AC05 through DX-AC08 | Passed on Studio, browser and live L-07 witnesses for the Linux reference profile. |
| DX-AC09 | UNSUPPORTED for `stepWithPendingIrq`, per PA-08. |
| DX-AC10 through DX-AC14 | Passed on Studio, platform, browser and corresponding live witnesses. |
| DX-AC15 | Passed on JU-01 through JU-17 including the live JU-11 reference suite. |
| DX-AC16a | FAIL on the reproduced A2-K5 residual. |
| DX-AC16b and DX-AC16c | Passed on rollback, capacity, credential-rotation, prune and startup-latency witnesses. |
| DX-AC16d | NOT_RUN on Windows, per ADR-0069. |
| DX-AC16e | Separate review and exact-head acceptance request follow assembly. |
| DX-AC16f | Counted final run and guide available. The all-pass requirement has an A2-K5 exception for user disposition. |
| DX-AC17 | Passed on platform and Studio witnesses and live L-17. |

## Carried findings and verification

| Finding | Evidence to inspect |
| --- | --- |
| X10R2-01 and X10R2-02 | E-36 test nodes in `test_dx_junit.py` cover cancellation, early and loop exceptions, restore and write, the XML bound, cleanup types, mismatch identity and non-HTTP reason types. Verify them in the counted Studio JUnit. |
| X10R2-03 | Added exact tests for 401 during polling, polling transport retry, internal error, write failure and pre-case cancellation. Coverage-only tests already green on the predecessor are recorded as such. The prior 90 s predecessor claim is corrected in E-36 and the DX-T010 note. |
| X10R2-04 | The final kit records an actual separate run session, checks ownership before signalling and retains a short abort trial. Predecessor evidence shows the shared-session failure. The first DX-T011 preflight exposed a separate working-directory ownership error. It stopped before counted tests and is retained under `../dx-t011/preflight-rejected-01/`. The final reservation check repeats both bystanders from the Studio worktree. |
| X10R2-05 and X10R2-06 | Studio DX-T010 `studioFiles` is reconciled to its 27 allowlisted paths. The new correction note preserves the older evidence bytes and records wording, provenance and interruption gaps. |
| X10R2-07 | The sanitizer self-test keeps the scalar sample counters while still redacting actual process identifiers. The corrected DX-T010 sample counts are in its correction note. |
| X10R2-08 | New test-level and teardown checks cover both the test runtime base and the fallback. CL-09 passed alone with zero runtime key directories on both sides. The earlier stale directory attribution remains unconfirmed. Verify run-level counts before and after the full suite. |
| X10R2-09 | Counted Studio tests check the source launch sites and the synthetic shell, JSON, template and dynamic TypeScript examples. |
| VR7-02 and VR7-03 | Counted browser checks assert compact Select buttons, badge fact alignment, and the same-line socket-path placeholder. The predecessor bundle's trial logs include the two deliberate layout regressions and their effects on the browser assertions. |

The first DX-T011 focused trials recorded 8 CLI and 20 JUnit passes. The E-36a successor regression fails on the reviewed predecessor, and the repaired worktree passed all 46 selected focused JUnit tests. See `../dx-t011-r1/provenance/`. The E-36b controlled root probe reproduces the predecessor fixture failure. The repaired listener test, root-owner refusal, relay negative control and code-table assertion pass in the four-case focused run under `provenance/`. The full inherited contract preflight recorded 154 passes and one failure because a test-environment name was identified as a CLI error code. The focused run verified the correction. The final counted verification is a separate run. The two abbreviated host paths in predecessor test failures are represented with placeholders in the copied bundle. Raw logs remain in scratch.

## Evidence integrity

The assembly verifies the launch-time kit, parses XML, JSON and JSONL, reports its text privacy scan in `run/privacy-scan.txt`, and generates `SHA256SUMS`. It retains the supplemental audit and scope checks in `provenance/`. The adjacent tracked check covers the committed evidence through all DX-T011 runs and the earlier counted bundles.
