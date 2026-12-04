# DX-T010 successor r1 evidence: JUnit repairs, runtime isolation and the full counted run

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T010, `acceptance.md`, `contracts/junit-mapping.md`.
Decisions: errata E-30, E-32, E-34 and **E-35** (successor r1: JUnit in every outcome, leaves restore, mapping
robustness, abort-trap ownership, runtime isolation, scan, e2e and JU-11 repairs, records, VR6, and the kit of this run).
Reviews repaired: `dx-t010-review-round1.md` (0 Blocker / 2 Major / 10 Nit, X10-01 to X10-12) and
`dx-t008-visual-review-round6.md` (0/0/3, VR6-01 to VR6-03). Status: **executed**; every counted part is valid; pending
independent review and the visual re-review of the screenshots. This bundle is a complete run of every part on the r1
candidate; it does not combine results of earlier bundles. `../dx-t010/` and `../dx-t010-r1-studio-repeat/` stay
hash-locked and are superseded for the verdict by this run (their correction notes are `CORRECTIONS.md` next to them).

## Candidate and run

| Item | Value |
| --- | --- |
| Studio candidate (clean before and after) | `789df8035031b9cedc692fb4339eebfa92a67573` (branch `feature/virtual-silicon-dx`). Product and test changes of r1: `2403dc00`, `31ff2bd7`, `fca8140d`; records `789df803`. `run/candidate-before.txt` and `run/candidate-after.txt` show an empty diff outside `evidence/` and `specs/` |
| Platform DX worktree HEAD (clean) | `fd14eb83fbb4c1fb9e4183fddf710390f8c725ab`: E-35 `dcf6fce27`, kit commits `602253a55`, `fd14eb83f`; no difference outside `specs/025-virtual-silicon-dx` |
| Platform 024 worktree HEAD | `2b229f9f5957fff5c339f0685e2b8648aca63bf3` (read-only) |
| Predecessor candidate | Studio `f079818f` with platform `30a90b028` (`../dx-t010/`) |
| Step 0 | unchanged from `../dx-t010/`: SDK pin `xverse-xdl` @ `6b8c5367`, formal identity `../dx-t010-m2-formal-identity.json`, HDK 1.1.0 from `m2r1-none`; `PAUSE_QUALIFICATION` unchanged |
| Rules applied | E-30/E-32 gate (exact `gate_v2` rule: start load1 and load5 <= 6.0; void if any 1-minute sample > 8.0 or no sample in the window; invalid on a foreign process or another reservation); E-34 window (part start to the tests' exit plus one 10 s sample, housekeeping outside it) for **every** part; E-35 (10) caps: PA 9 attempts (three consecutive valid), R-1 Studio 6, other parts 3; failed PA data roots retained outside the bundle input (none needed) |
| Kit | `procedures/` as executed (unsanitized; `sanitize.py` as used at assembly: `run/sanitize-self-test.txt`). Differences to the earlier kits: `kit/r1-kit.diff` (against the `dx-t010` `kit-r1` files) and `kit/dx-test-env.diff` (the new `DX_TEST_RUNTIME_BASE`); `kit/commands.sh.dx-t010-repeat` is the predecessor's command file for comparison. `run/reservation-check.txt` is the kill check of this run's reservation script, including the foreign build-root process that must survive: `survived-every-abort=yes` |
| Window (UTC) | 2026-12-02T08:59:16Z to 10:58:12Z; run exit 0; `run/marker-after-exit.txt`: host reservation marker absent |
| Host | `run/host-samples.log`: 712 samples, load1 min 1.01, max 5.69, **0 above 8.0**, **0 busy**; build, type-check, lock check, sanitize self-test, both quiet checks exit 0 |
| Tool versions | `run/tool-versions.txt`; VSIX hashes `run/vsix-sha256.txt` (all verified: `run/vsix-sha256-check.txt`) |

## Parts and verdicts

| Part | Attempts (UTC window, verdict, exit) | Counted |
| --- | --- | --- |
| PA module | 1 (08:59:28-09:08:08) valid, 0; 2 (09:08:30-09:17:11) valid, 0; 3 (09:17:33-09:26:15) valid, 0 | three consecutive valid attempts (1 to 3) |
| R-1 Studio | 1 (09:26:37-10:44:14) valid, exit 1 (A2-K5) | attempt 1 |
| R-1 platform | 1 (10:44:40-10:48:21) valid, 0 | attempt 1 |
| Browser (e2e) | 1 (10:48:43-10:54:50) valid, 0 | attempt 1 |
| Live (L-01, L-16b, L-12, L-17) | 1 (10:55:13-10:56:25) valid, 0 | attempt 1 |
| Live VS Code (L-07, L-11h) | 1 (10:56:36-10:58:01) valid, 0 | attempt 1 |

Every attempt: 0 samples above 8.0, 0 busy samples, no foreign-process sample (`run/<part>/attempt-<n>/verdict.json`).
Load1 maxima per attempt: PA 5.69, 3.33, 2.48; Studio 5.44; platform 5.46; e2e 3.62; live 3.42; live VS Code 3.53.
External `renode` or `pytest` processes outside the build root were sampled in PA attempt 1, Studio and platform (recorded,
not gating). No part needed a repeat, so no attempt was void.

## Results of the counted attempts

| Part | Result |
| --- | --- |
| R-1 Studio | 1214 tests: **1213 passed, 1 failed, 0 skipped** (1 h 17 min 36 s). The failure is `tests/integration/test_preflight.py::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan`, the same test as in `../dx-t010/` and `../dx-t010-r1-studio-repeat/`: A2-K5, the accepted 024 M2 residual (024 `acceptance-decision.md` section 3.1). It is the only failure; the earlier load-dependent observations (PA-07, `test_platform_owner.py::test_original_service_survives_two_distinct_input_runs_and_retires_only_released_contexts`) did not recur |
| Relays | 17 relay diagnostics, 37 connections, 1 violation: the X9R2-05 negative control (`test_r2_x9r2_05_the_relay_detects_a_credential_sent_before_the_identity_proof`, a credential sent before the identity proof, detected as intended: `GET /api/v1/dx/status` with a cookie). 3 foreign requests, none with a credential; 1 CLI request on an unproved connection (`run/results.json`) |
| R-1 platform | 207 passed, 0 failed, 0 skipped |
| Browser | 30 passed: `hardware-verification` 13, `developer-session` 9, `hardware-artifacts` 4, `hardware-comparison` 4 (UI-07 passes) |
| L-01, L-16b | all checks passed |
| L-12, L-17 | all checks passed |
| L-07 (a, b), L-11h | all checks passed |
| NS-22 (F5 latency) | median 3.901 s (ten runs 3.829 to 3.931 s) |

## Pause measurements and `PAUSE_QUALIFICATION`
PA attempts 1 to 3 each passed 8/8 (`run/pa/attempt-<n>/junit.xml`). The `PA-RESULT` lines of the three attempts and of
the R-1 Studio part are byte-identical: `P_base1 == P_base2 == 3`, `P_halt 3`, `P_read 1`, PA-05 `time-driven`, PA-06
`qualified`, PA-07 `qualified`, PA-08 `unsupported` (0 handler entries in 400 steps), PA-09 load completed. These equal the
values of `../dx-t010/` attempts 5 to 7. `PAUSE_QUALIFICATION` is unchanged.

## DX-T010 cases (JUnit, DX-AC15)
In the counted Studio part `test_dx_junit.py` ran with the E-35 tests (ten tests named `test_e35_*`, each of which fails
on `f079818f` except the 90 s timeout test; see the predecessor check below) and JU-01 to JU-17, LC-15 and CL-26; all
passed. Live JU-11 (`JU-11-RESULT` in the part's log): `tests=2 failures=0 errors=0 skipped=0`, `poll-and-irq`
`firmwareVerdict=pass` `caseAssessment=pass`, `irq-disconnected` `firmwareVerdict=fail` `caseAssessment=pass`. The JUnit file
itself is retained and hash-listed (X10-09): `run/studio/attempt-1/relays/ju11-junit.xml`.

## Findings addressed (all in this candidate; none is closed by this run's author)

| Finding | Repair and proof |
| --- | --- |
| X10-01 (Major) JUnit missing in reachable paths | `2403dc00`: output path checked first (exit 2 `DX_OUTPUT_UNWRITABLE`, nothing started); the file is written in every later outcome (row 1 before a start, row 2 after it, `NOT_RUN: DX_CANCELLED`, `NOT_RUN: DX_INTERNAL_ERROR`). Fake-server tests (`test_e35_*`) pass in the counted part. Predecessor proof: `predecessor-checks/x10-01-02-08-e35-tests-on-f079818f.txt`: the E-35 tests against the `f079818f` CLI fail (9 failed, 1 passed) |
| X10-02 (Major) leaves not restored after cancel or error | `2403dc00`: the CLI records the leaves it wrote after each Scenario PUT and restores the original leaves on every exit when the current leaves are the original or its own; warns only on foreign leaves. Tests cancel during case 1 and case 2; the same predecessor proof |
| X10-03 survivor counter | `run/survivors.txt`: the counter now counts only processes outside the run's own tree that name the run's temporary paths (`run-temporary-outside-run=0`); the earlier bundles' `CORRECTIONS.md` records the old counter's meaning |
| X10-04 end-of-attempt load attribution | Records only: this README attributes no load to housekeeping; each attempt's `housekeeping-samples.txt` is recorded outside the verdict window. The cause of any load is "not identified" unless the samples show it |
| X10-05 launch-site scan | `31ff2bd7`: the scan parses Python (AST: list displays and process calls whose first argv element names GDB, f-strings with `N.GDB`), checks the `-iex "set remotetimeout ..."` pair or `remotetimeout_args()` inside the argv expression, checks the TypeScript and product forms structurally, excludes the scanner's own source by line range, and has a synthetic self-test. `test_gdb_launch_sites_all_set_remotetimeout` passes. Predecessor proof: `predecessor-checks/x10-05-scan-on-f079818f.txt`: the old scan misses all three synthetic launches (multi-line argv, marker comment, lower-case variable); the r1 scan finds all three |
| X10-06 abort-trap ownership | Kit (E-35 (4), (10)): the trap stops only the run's own process group and session and processes proven the run's (run tag `DX_RUN_TAG` read from the process environment, or the run's own worktrees, started after the run); processes placed only by the build root are recorded and not signalled. `run/reservation-check.txt`: cases TERM, INT, HUP, escaped and normal leave no marker; the foreign build-root process survives every abort. Predecessor proof: `predecessor-checks/x10-06-check-on-dx-t010-reservation.txt`: the same check against the `dx-t010` reservation script reports `survived-every-abort=no`. Trial: `trials/reservation-check-trial-1.txt` |
| X10-07 vacuous VR5 e2e judgement | `fca8140d`: the UI-01 test creates its own second (ended) session so the run-record row check cannot be vacuous, asserts that a placeholder value stays inline and that the hint gap is >= 0; the e2e launchers have a runtime directory of their own. Browser part: 30 passed |
| X10-08 mapping robustness | `2403dc00`: row 4 requires exactly two sources; a result naming another case or run is row 2 `RESULT_MISMATCH`; every message, the skipped one included, is bounded to 512 characters; a skipped code is taken from the server only if it matches `^[A-Z][A-Z0-9_]{0,63}$`; attribute values are reduced to XML 1.0 characters (hostile-input test). Predecessor proof as for X10-01 |
| X10-09 JU-11 file not retained | `2403dc00`: the live JU-11 file is copied to the attempt's diagnostics and hash-listed (`run/studio/attempt-1/relays/ju11-junit.xml`, also in `SHA256SUMS`) |
| X10-10 runtime directory | `31ff2bd7`: every DX test module runs with its own 0700 `XDG_RUNTIME_DIR` below `DX_TEST_RUNTIME_BASE` (a short path on the build volume: the 107-byte socket limit; `kit/dx-test-env.diff`), and a per-test fixture fails a test that leaves a stale key directory (lock free) and removes it; XS-06 creates its private parent. Evidence: `run/runtime-dirs-before.txt` and `run/runtime-dirs-after.txt`, `xverse-dx-runtime-dirs-after=0` in `run/survivors.txt` (the previous runs left one stale directory, likely from CL-09) |
| X10-11 records inconsistencies | Records commits of this assembly (Studio and platform): file lists, acceptance results, open items and the bundle name `m2r1-none` aligned (see the commit messages) |
| X10-12 record slips | `../dx-t010/CORRECTIONS.md` and `../dx-t010-r1-studio-repeat/CORRECTIONS.md` (`789df803`); the marker text is fixed in this kit |
| VR6-01 uneven non-mono layout, state-dependent height | Accepted as is and recorded (identifier below its label, placeholder inline, by the VR5-03 rule) |
| VR6-02 non-compact Select buttons | `fca8140d`: compact Select/Selected buttons in the sessions table, as the Stop button. Screenshots re-captured |
| VR6-03 labels 3 px above value text; dead heading rule | `fca8140d`: label and value of a fact are vertically centred (badge rows); the dead `.dx-panel .dx-session .section-heading { margin-bottom: 8px }` rule is removed. The placement of the panel before the rest of the Deployment view is unchanged (not a defect of this task) |

## Live procedures
`run/live/attempt-1/live/` (L-01, L-16b, L-12, L-17: JSON results, launcher logs, `steps.jsonl`, `summary.json`, browser
logs, screenshots) and `run/live-vscode/attempt-1/live-vscode/` (L-07 a and b, L-11h: driver JSON, GDB MI and remote logs,
VS Code logs). All checks of every procedure passed (`run/results.json`).

## Screenshots (visual re-review)
`run/e2e/attempt-1/screenshots/`: `debug-attached-refused-mmio-stop-enabled`, `fenced-owner-stranded-run` and `stop-notice`
at 1024 and 1440 px, with the page-level captures at 1024 px. `run/live/attempt-1/live/screenshots/`: the developer panel
and the page with completed runs at 1024 and 1440 px. These are for the independent visual re-review, which has not been
performed.

## Acceptance: this host, this candidate

| AC | Verdict | Basis |
| --- | --- | --- |
| DX-AC01 | PASS | FP-01 to FP-03, IS-09, BD, CN, LA, DP-06, XS-07 (Studio); L-01 |
| DX-AC02 | PASS | T3-1 to T3-12 (platform), PH, RC-01, LA (Studio) |
| DX-AC03 | PASS | E-01 to E-24, DP-01 to DP-04, NS-09, NS-15, NS-16 (Studio) |
| DX-AC04 | PASS | the listed cases including the X5R2-01 relay case and the X9R2-05 control (Studio) |
| DX-AC05 | PASS | UI-01 to UI-05 and UI-07 to UI-11 with the VR5 and VR6 assertions (browser), SCH-01, NS-01, LC-19, CL-33 (Studio) |
| DX-AC06 | PASS | IT-01 to IT-11 and the `remotetimeout` configuration test (Studio) |
| DX-AC07 | PASS | NS-02 (Studio); L-07 (a) and (b) |
| DX-AC08 | PASS | IS-01 to IS-13 (Studio) |
| DX-AC09 | **UNSUPPORTED** | PA-01 to PA-03, PA-09 in PA attempts 1 to 3 and R-1; `stepWithPendingIrq` unsupported (PA-08); to the user |
| DX-AC10 | PASS | MM-01 to MM-10, PA-04, TT-1 to TT-7, EV-01, the byte-transparency test (Studio) |
| DX-AC11 | PASS | the listed cases including the 6 s stall case (Studio); L-11h |
| DX-AC12 | PASS | NS-09, NS-14 (Studio), SW-1 to SW-4 (platform); L-12 |
| DX-AC13 | PASS | DP-05, EV-04, FP-04, XS-01 to XS-07 (Studio) |
| DX-AC14 | PASS | EV-02, EV-03, EV-05, EV-06, UI-06, RR-08 (Studio, browser) |
| DX-AC15 | PASS | JU-01 to JU-17 including live JU-11, LC-15, CL-26, LA-13 and the E-35 tests (Studio) |
| DX-AC16a | **FAIL** | one failure in R-1 Studio, A2-K5 only: the accepted 024 M2 residual; the user's decision in the DX acceptance request |
| DX-AC16b | PASS | SC-03 (Studio); L-16b |
| DX-AC16c | PASS | FR-01 to FR-08, OW-01, LC-07, LC-16, CL-17, RR-01 to RR-07, RR-09, RR-10, NS-22 (3.901 s) (Studio) |
| DX-AC16d | NOT_RUN (expected) | Windows lane (ADR-0069) |
| DX-AC16e | PENDING | independent review; DX acceptance request |
| DX-AC16f | PENDING | DX-T011 (not started) |
| DX-AC17 | PASS | RR-01 to RR-08, EV-06 (Studio, browser); L-17 |

The case lists are those of the earlier bundles' mapping; this run's basis is the counted parts above (1213 of 1214 Studio
tests passed and the single failure is A2-K5). Source inspection or an earlier bundle does not support any verdict here.

## Survivors and the reservation marker
`run/survivors.txt`: no launcher, Renode, bwrap, GDB, VS Code or sign-in page remover left; `run-temporary-outside-run=0`;
runtime directories before and after: 0 and 0. `run/quiet-after.txt`: no foreign or build-root process. Marker:
`run/marker-after-exit.txt` (absent after the exit).

## History, trials and interruptions
2026-12-01 (UTC). E-35 was committed in the platform repository (`dcf6fce27`, 23:34Z) before the repairs. The kit change
(`602253a55`, 23:46Z; `fd14eb83f`, 23:57Z) followed. Trials, not counted and on the working tree before the r1 commits
(`trials/`): `reservation-check-trial-1.txt` (23:41Z); the first sanity batch (`trials/sanity/`, started 23:46Z): the DX
contract suite (2 failed, 409 passed; `test_code_table_is_total` and
`test_r2_x7r2_01_a_retarget_killed_inside_its_write_section_is_recovered`, both because `test_dx_cli.py` had no
module-level isolation import and a killed-launcher program lacked the `dx_native` module), the DX native suite (1 failed,
67 passed; `test_xs06_failed_dev_session_never_makes_a_formal_preflight_stale`: XS-06 had to create its private parent),
build and the two e2e specs (passed), and one stale runtime key directory under the real runtime directory
(`trials/sanity/leftovers.txt`, removed at 08:49Z).

The implementer's session was interrupted by its usage limit on 2026-12-01 at about 23:50Z, while sanity batch 1 was running.
The retained progress files show every step of that batch ending with an exit status (the last at 00:22Z); no record of an
aborted suite was found, so the batch-1 results are kept as completed trials. The affected cases were repaired in the working tree (`31ff2bd7`) and re-run in the second sanity batch
(`trials/sanity-2/`, 2026-12-02 08:49Z to 08:58Z): type-check, `test_dx_cli.py` and `test_dx_junit.py` (118 passed), XS-06
(1 passed), build and the developer-session e2e spec (passed); no leftover directory. The r1 code commits are dated
08:58Z, the counted run started at 08:59Z, and the predecessor scan check (`x10-05`) was re-run at 08:58Z on `f079818f`.
The counted run started on a quiet host at 08:59:16Z; every part was valid on its first attempt (PA three consecutive),
so no part was repeated.

Assembly of this bundle (README, the bundle, `SHA256SUMS`, the commit and the tracked check) and the records in both
repositories was done by a different agent after the implementer reached its usage limit, directly after the counted run
had finished. That agent changed no product code or tests and ran no tests.

## Open items
- OI-T10R1-1 DX-AC16a FAIL on A2-K5 (accepted 024 M2 residual): the user's decision in the DX acceptance request.
- OI-T10R1-2 DX-AC09 UNSUPPORTED (`stepWithPendingIrq`): to the user.
- OI-T10R1-3 Independent review of this candidate and the visual re-review of the screenshots (DX-AC16e); VR6-01 accepted as is.
- OI-T10R1-4 DX-T011 (release guide, rollback, acceptance request) not started (DX-AC16f); the Windows lane is not run (DX-AC16d).
- OI-T10R1-5 SIGINT and SIGHUP caveat (E-33 (6)): a shell started with them ignored cannot trap them; `start.py` starts a counted run with default dispositions; SIGTERM is the documented stop.
- OI-T10R1-6 The load-only failures seen in `../dx-t010/` (PA-07, the platform-owner test) did not recur here; their cause under load is not identified.

## Files
`README.md`, `run/` (`results.json`, `parts.txt`, `parts-selected.txt`, `gate-log.txt`, `host-samples.log`,
`reservation-check.txt`, `candidate-before.txt`, `candidate-after.txt`, `marker-after-exit.txt`, `survivors.txt`,
`tool-versions.txt`, `quiet-before.txt`, `quiet-after.txt`, per part `attempt-<n>/` with `verdict.json`, `tests-ended.txt`
and `housekeeping-samples.txt`, the logs, JUnit files, relay diagnostics, screenshots and live results), `kit/`,
`predecessor-checks/`, `trials/`, `procedures/`, `SHA256SUMS`;
`../dx-t010-r1.tracked-check.txt` next to the bundle.
