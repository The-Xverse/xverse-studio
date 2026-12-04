# DX-T011 successor r1 verification evidence

Platform 025 and Studio 003, Virtual Silicon DX. This evidence addresses E-36, the release and rollback guide, and the final Linux qualification. The repair responds to read-only finding DX11-R1-01 under E-36a. The preceding `../dx-t011/` remains hash-locked and records its cadence finding and run verdicts. The previous DX-T010 bundles are preserved with their own verdicts. The correction note next to `dx-t010-r1/` records the changes to its historical interpretation.

## Candidate and scope

| Identity | Value |
| --- | --- |
| Tested Studio commit | `0d6a57ca29b4ff70a632da6badf57b9042c27308` |
| Tested platform DX commit | `98c113e8938bebd5dd7a1876440b7197f5fd143e` |
| Studio guide | `docs/implementation/VIRTUAL_SILICON_DX_GUIDE.md` |
| Identity records | `run/candidate-before.txt` and `run/candidate-after.txt` identify both clean candidates |
| Run boundaries | E-30/E-32 numeric gate and foreign-process rules, E-34 per-part windows, E-35 (10) part caps, E-36 six-reject cap on PA and checked candidate identities |
| Tool and build records | `run/tool-versions.txt`, VSIX digests, lock, type-check and build results, `run/dist-SHA256SUMS`, and the tested 024 identity |
| Counted parts | Three consecutive valid PA attempts, R-1 Studio, platform, browser, L-01/L-16b/L-12/L-17, and L-07/L-11h |

## Run results

### Pause qualification

| Attempt | Verdict | JUnit | Host samples | Peak one-minute load |
| --- | --- | --- | --- | --- |
| 1 | Valid | 8 passed, 0 skipped | 52 | 2.72 |
| 2 | Valid | 8 passed, 0 skipped | 53 | 4.09 |
| 3 | Valid | 8 passed, 0 skipped | 54 | 3.95 |

The three attempts were valid consecutively, with identical observations matching the predecessor's recorded PA results. PA-05 classified the model as time-driven. PA-06 qualified instruction stepping and PA-07 qualified halting with a pending interrupt. PA-08 measured zero interrupt handler entries in 400 steps for `stepWithPendingIrq`, which remains unsupported. PA-09 retained its atomic APB observation. Sources are `run/pa/attempt-{1,2,3}/{junit.xml,verdict.json,pytest.log}`.

### Counted Studio, platform, browser and live results

| Part | Attempt | Counted result |
| --- | --- | --- |
| Studio | 1 | Valid, 1,235 passed, 3 failed, 0 skipped |
| Platform | 1 | Valid, 207 passed |
| Browser | 1 | Valid, 30 passed |
| Live | 1 | Valid, L-01, L-16b, L-12 and L-17 passed |
| Live VS Code | 1 | Valid, L-07 and L-11h passed |

The Studio JUnit names these three failures:

1. `test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan` reported the known A2-K5 `observations` readiness-fact mismatch.
2. `test_r1_x5_02_impostor_on_the_port_receives_no_credential_and_runs_nothing` failed its path assertion after the listener recorded two extra anonymous-looking homepage requests. The failed assertion precedes the final credential-header assertions. The counted trace establishes an unexpected request shape. It leaves the origin and full header contents of those requests unverified.
3. `test_pa08_step_with_an_enabled_pending_irq` in the Studio sweep saw a failed debug session before the fixture reached readiness. Cleanup was `released`. The stepping measurement did not run in that case. The three dedicated PA attempts recorded identical completed measurements. The abbreviated Studio JUnit does not retain the failure reason.

Three subsequent targeted diagnostic attempts passed both the listener test and PA-08 on the same pair. A separate controlled case sent one anonymous homepage request to the local listener and reproduced the path assertion failure. It recorded one anonymous request plus five identity requests, with no credential headers on any of them. These separate diagnostics clarify the fixture flaw and the PA-08 observation. They leave the counted failures visible. Evidence is under `diagnostic/`.

The E-36a signal-transition regression and the live JU-11 reference suite passed. Studio NS-22 recorded a median developer-session startup latency of 3.850 s over ten attempts. The launcher released the reservation and all retained survivor counters are zero.

The auditor and wrapper agree on all eight eligible attempt verdicts. The sampler retained 705 rows with no busy samples or one-minute load above 8.0. Peak one-minute load was 4.09 and no cadence finding recurred. The supplemental audit exited 1 because Studio had additional failing nodes.

DX-AC16a remains FAIL. DX-AC16f's all-pass condition is unmet. DX-AC04's listener assertion failed on this attempt and the DX-AC09 unsupported-mode observations are limited to the three completed standalone PA attempts. Windows remains NOT_RUN.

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

The first DX-T011 focused trials recorded 8 CLI and 20 JUnit passes. The E-36a successor regression fails on the reviewed predecessor, and the repaired worktree passed all 46 selected focused JUnit tests. See `provenance/signal-transition-predecessor.log` and `provenance/signal-transition-successor.log`. The full inherited contract preflight recorded 154 passes and one failure because a test-environment name was identified as a CLI error code. The focused run verified the correction. The final counted verification is a separate run. The two abbreviated host paths in predecessor test failures are represented with placeholders in the copied bundle. Raw logs remain in scratch.

## Evidence integrity

The assembly verifies the launch-time kit, parses XML, JSON and JSONL, reports its text privacy scan in `run/privacy-scan.txt`, and generates `SHA256SUMS`. It retains the supplemental audit and scope checks in `provenance/`. The adjacent tracked check covers every committed bundle file through both DX-T011 runs and the earlier counted evidence. Focused diagnostics are separated from counted results.
