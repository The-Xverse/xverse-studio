# DX-T010 evidence — JUnit (DX4) and the M1-DX re-run on the integrated M2 pair

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T010, `acceptance.md`, `contracts/junit-mapping.md`.
Decisions: errata E-28…E-32 and **E-33** (integration by merge, step-0 re-baseline, carried nits X9R5-01…07 and
VR5-01…04, JUnit details, R-1 scope on M2, A2-K5). Status: **executed**; **DX-T010 not closable on this run: the R-1 Studio part is NOT_RUN** (its three attempts were void under the E-30 gate); every other part is counted; pending independent review and the
visual re-review of the screenshots below. M1-DX evidence before the integration is `../dx-t009-r4/` (with
`CORRECTIONS.md`); it is not carried over: every M1-DX case was re-run here on the integrated pair.

## Candidate and run

| Item | Value |
| --- | --- |
| Studio candidate (clean before and after) | `f079818f12d9e21674998dfdc1892e7cdc1e80a4` |
| Platform DX worktree HEAD (clean) | `30a90b028dbadfb1ac534d37efc6b0da764ad5ee` (E-33 with additions (12)–(15)) |
| Integration (E-33 (1)) | Studio merge `22403ea3` (accepted Studio `2ff1bbaa`), platform merge `2e6529305` (platform `main` `f6313b42`); reviewed heads tagged `dx-m1-reviewed-studio` (`6222a74f`), `dx-m1-reviewed-platform` (`782d34808`) |
| Step 0 | SDK pin `xverse-xdl` @ `6b8c5367`; formal `implementationDigest` `sha256:0097d8fc4f77932e168d90c6ce106d8df0d152b4c2a0018a96b6ce985da805c5` (`../dx-t010-m2-formal-identity.json`); HDK 1.1.0 from `m2r1-none` (manifest `sha256:798b3cdd…`, `.repl` digests unchanged); L-07 scratch copy retargeted live; `PAUSE_QUALIFICATION` unchanged |
| Platform 024 worktree HEAD | `2b229f9f5957fff5c339f0685e2b8648aca63bf3` (read-only) |
| Window (UTC) | 2026-12-01T15:10:18Z – 21:48:30Z (`run/`); run exit status 0; `run/marker-after-exit.txt` (written by `start.py` after the exit, 21:48:35Z): marker absent |
| Gate (E-30, E-32 (2)) | every attempt started with load1 and load5 ≤ 6.0 on a quiet host (`run/gate-log.txt`); `run/host-samples.log` 2379 samples every 10 s under the exact `gate_v2` rule: **0 busy samples**; 406 samples above 8.0 (load1 up to 27.75), in the void attempts and between parts; the cause of the load is not identified (the rule records only pytest/playwright/renode outside the build root: external pytest in some samples, see each `verdict.json`) |
| Scripts | `procedures/` as executed, not sanitized (except `sanitize.py`, which gained the storage-volume rule at assembly, after the run: a tool-truncated path left the volume prefix in two trial logs; `assembly-sanitize-self-test.txt`, while `run/sanitize-self-test.txt` is the run's self-test of the earlier version): `start.py` (signals at their defaults; marker check after the exit), `commands.sh`, `gate.py`, `hostcheck.py`, `reservation.sh` + `reservation-check.sh`, `bundle.sh`, `tracked-check.py`, `live.py` (+ `vscode-driver/`), `browser.spec.ts`, `playwright.config.ts`, `assemble.py`, `sanitize.py`, `s0-argv.json`, `p0-argv.json` |

## Parts and verdicts
| Part | Attempts (verdict from samples; exit) | Counted |
| --- | --- | --- |
| PA module (three consecutive valid runs; a void run resets the count) | 1 valid 0; **2 void** 1 (load1 23.93, 46 samples above 8.0; PA-07 observation `unavailable` under that load); 3 valid 0; **4 void** 0 (load1 18.83); 5 valid 0; 6 valid 0; 7 valid 0 | attempts 5, 6, 7 |
| R-1 Studio (cap 3) | **1 void** 1 (load1 13.04, 17 samples above 8.0); **2 void** 1 (18.11, 33); **3 void** 1 (19.87, 3 samples, all after the last test: 21:19:24–21:19:44Z, while the part deleted its basetemp) | **NOT_RUN** |
| R-1 platform | 1 valid 0 | attempt 1 |
| R-1 browser (4 specs) | 1 valid 0 | attempt 1 |
| Live L-01/L-16b, L-12, L-17 | 1 valid 0 | attempt 1 |
| Live L-07 (a, b; step-0 retarget), L-11h | 1 valid 0 | attempt 1 |

## Results of the counted attempts
| Part | Result | Files |
| --- | --- | --- |
| sanitizer self-test, kill check (incl. the escaped case), `uv lock --check`, typecheck, build | 0, 0, 0, 0, 0 | `run/sanitize-self-test.txt`, `run/reservation-check.txt`, `run/*.log` |
| PA ×3 (attempts 5–7) | **8/8 each**; `PA-RESULT` identical in all valid attempts and equal to r4's on HDK 1.0.0 | `run/pa/attempt-*/` |
| R-1 Studio (not counted; void) | attempt 1: 1203 passed, 1 failed (A2-K5); attempt 2: 1202 passed, 2 failed (A2-K5; `test_platform_owner.py::test_original_service_survives_two_distinct_input_runs_and_retires_only_released_contexts`, with an error at its teardown, under load1 up to 18); attempt 3: 1203 passed, 1 failed (A2-K5). The DX-T010 cases (`test_dx_junit.py` 20/20 incl. live JU-11 and LC-15, CL-26, the GDB launch-site scan) passed in every attempt. The probabilistic 024 baseline test did not fail. | `run/studio/attempt-*/` |
| R-1 platform | **207 passed** | `run/platform/attempt-1/` |
| R-1 browser (`hardware-verification` 13, `developer-session` 9, `hardware-artifacts`, `hardware-comparison`) | **30 passed** | `run/e2e/attempt-1/` |
| Live L-01/L-16b, L-12, L-17 | **all checks passed** | `run/live/attempt-1/live/` |
| Live L-07 (a, b), L-11h | **all checks passed**, incl. the step-0 retarget (exit 0, HDK retargeted, written, `hdkVersion` 1.1.0, same project and workspace key) and GDB `remotetimeout` 30 before the connect | `run/live-vscode/attempt-1/live-vscode/` |

## Pause measurements → `PAUSE_QUALIFICATION`
Attempts 5–7 (16:53–17:19Z) are three consecutive valid runs with identical values: `P_base1 == P_base2 == 3`, `P_halt 3`, `P_read 1`, PA-05 `time-driven`, PA-06 `qualified`, PA-07 `qualified`, PA-08 `unsupported` (0 entries in 400 steps), PA-09 load completed — identical to r4 on HDK 1.0.0. `PAUSE_QUALIFICATION` is unchanged (no DX-T010 edit of `DEV:qualification.py`).

## DX-T010 cases (JUnit, DX-AC15)
`tests/contract/test_dx_junit.py`: JU-01…JU-06, JU-09, JU-10 (mapping and XML over closed `HardwareResult` fixtures validated with Studio's model), JU-07, JU-08, JU-12…JU-17 (the real `xverse-dx` against a fake Studio that proves the launcher identity), JU-11 and LC-15 (live: a fresh data root with the formal trio, `--local-client` and `--formal-disposable-root`; `tests=2 failures=0 errors=0 skipped=0`, `irq-disconnected` `firmwareVerdict=fail` `caseAssessment=pass`, documents equal the blueprint substitution, leaves restored); CL-26 in `test_dx_cli.py`. All passed in each Studio attempt, but those attempts are void, so they are **not counted**. Non-counted support: `trials/ju11-lc15-1.txt` and `trials/sanity/dx-contract.txt` (401 passed).

## Fixes and their predecessor checks (raw outputs, command and tree in each file)
- **X9R5-01 (test GDB launches):** `predecessor-checks/x9r5-01-scan-on-22403ea3.txt` — the repository scan (`test_gdb_launch_sites_all_set_remotetimeout`) applied to the merged tree before the fix: four launch sites without `remotetimeout` (`gdb_batch`, CL-28, the NS-19 helper, `attachGdb`) plus `GdbMi`, which set it through a variable one line before its launch (now inline); verdict FAIL. On the candidate the scan passes with 9 sites.
- **X9R5-03 (abort):** `predecessor-checks/x9r5-03-check-on-r4-reservation.txt` — the DX-T010 kill check with the new "escaped" case (a grandchild double-forks out of the tree, cwd in `studio-dx`) against the r4 `reservation.sh`: the escaped process survives (`tagged-processes-left=1`) while the r4 record says "survivors: none"; exit 1. `trials/reservation-check-1.txt`: the DX-T010 trap finds and stops it (`python3@studio-dx`), exit 0. Abort trials: `trials/abort-pa/` (SIGTERM during a running PA attempt with GDB, two bwrap and Renode: all stopped, no survivor, marker absent after the exit, host quiet), `trials/abort-studio/` (during a running Studio part), `trials/abort-pa-1-early/` and `trials/abort-studio-1-gate-wait.txt` (the two defects these trials exposed and their fixes: no trap before the marker existed; a SIGTERM deferred by the foreground run-start gate wait).
- **VR5-01…04:** `predecessor-checks/vr5-e2e-ui01-on-r6-panel-3.txt` — the candidate's e2e spec against the r6 panel files: fails at the VR5-04 label ("… (the last attach state …)" instead of one clause). The measured r6 values of VR5-01 (Select offset 8 px) and VR5-02 (heading-to-hint 16 px: grid gap plus heading margin) are in `trials/e2e-1/log.txt` and `trials/e2e-2/log.txt`, whose relevant rules equal r6's. `-1`/`-2` record the order-dependent count assertion that was replaced.
- **Step 0:** `step0/hdk-1.1.0-build.txt` (HDK 1.1.0 from `m2r1-none`), `step0/studio-venv-sync.txt` (`xverse-xdl` @ `6b8c5367`, `uv lock --check` 0); `trials/merged-contract-hdk100.txt` (merged tree, HDK 1.0.0: only BD-01 fails), `trials/hdk11-contract-1.txt` (HDK 1.1.0 before the fixture edits: 35 errors from the literal `1.0.0`), `trials/step0-contract-hdk110.txt` (after: 378 passed; its one failure is the CLI module set, edited while it ran); `trials/a2k5-check.txt` (A2-K5 still fails on the integrated tree).

## Live procedures
As in r4, plus the step-0 retarget in L-07 (E-33 (15)): the scratch copy is initialised under HDK 1.0.0, the launcher relaunched on the same data root with HDK 1.1.0, and `xverse-dx retarget --write` rebinds it before F5. L-01 compares the formal runs of the integrated candidate with the 024 oracle. No PID is recorded.

## Screenshots (visual re-review)
`run/e2e/attempt-1/screenshots/` at 1024 and 1440 px (and the page at 1024): `debug-attached-refused-mmio-stop-enabled-*`, `stop-notice-*`, `fenced-owner-stranded-run-*`; `run/live/attempt-1/live/screenshots/*-completed-runs-*`. VR5: panel-wide button reset (Select buttons centred), the grid gap as the only space under the session heading, every monospace identifier below its label, one hidden Observed note.

## Acceptance — this host, this candidate
| AC | Verdict | Basis |
| --- | --- | --- |
| DX-AC01…DX-AC08, DX-AC10…DX-AC14, DX-AC16b, DX-AC16c, DX-AC17 | **NOT ESTABLISHED on this run** | their Studio cases are in R-1 Studio, which is NOT_RUN (three void attempts); their live and browser parts are counted and passed (L-01, L-16b, L-12, L-17, L-07, L-11h; 30 browser tests; PA) |
| DX-AC09 | UNSUPPORTED (unchanged) | PA attempts 5–7; `stepWithPendingIrq` unsupported; to the user |
| DX-AC15 | **NOT ESTABLISHED on this run** | JU-01…JU-17, LC-15 and CL-26 passed in every (void) Studio attempt; the live DX-T010 `test` path also passed in trials; LA-13 in R-1 |
| DX-AC16a | **NOT_RUN** | R-1 Studio void ×3; on the integrated tree A2-K5 still fails (E-33 (13): an accepted 024 M2 residual, identical on `2ff1bbaa`), so a counted R-1 would still FAIL on A2-K5 unless the user disposes it |
| DX-AC16d | NOT_RUN (expected) | Windows lane (ADR-0069) |
| DX-AC16e, DX-AC16f | PENDING | independent review; DX-T011 |

## Survivors and the reservation marker
`run/survivors.txt`: no launcher, Renode, bwrap, GDB, VS Code or sign-in page remover; `$XDG_RUNTIME_DIR/xverse-dx` 0 entries before and after. Its `dx-t010-temporary=6` counts processes whose command text contains the run path: at that time those were the operator's monitoring commands (their text names the run directory); this was not verified at the time, and none matched afterwards (21:50Z). The marker: `run/marker-after-exit.txt` (absent after the exit).

## History, trials and interruptions
2026-12-01 (UTC). Integration and step 0 (E-33 (1)–(3)), 13:00–13:20Z; trials and predecessor checks 13:09–15:09Z (`trials/`, `predecessor-checks/`, `step0/`): DX contract on the merged tree (HDK 1.0.0) and with HDK 1.1.0, e2e trials 1–3 (the VR5 geometry assertions found the specificity and the grid-gap causes), a sanity batch on the candidate (PA 8/8 with HDK 1.1.0, the M2 024 Studio files 606 passed, DX contract 401, DX natives 60), a live trial (all procedures passed), the kill check and two abort trials (a PA part with GDB, a Studio part); the abort trials exposed two defects that were fixed before this run (no trap before the marker existed; a foreground gate wait deferring SIGTERM) — `trials/abort-pa-1-early/`, `trials/abort-studio-1-gate-wait.txt`. This run: 15:10–21:48Z; PA attempts 2 and 4 void, Studio attempts 1–3 void; long gate waits between parts (host load from workloads outside the build root). The coordinator's platform git storage move waited for this run's end (requested during PA).

## Open items
- OI-T10-1 **R-1 Studio NOT_RUN** (three void attempts): DX-AC01…08, 10…14, 15, 16a, 16b, 16c, 17 are not established on this run. A likely contributor is in the kit: the part's basetemp deletion runs inside its timed window and raised load at the end of attempt 3 (and possibly 2). Proposed: delete the basetemp after the verdict window and repeat the Studio part as a separately labelled counted part, on the coordinator's decision.
- OI-T10-2 DX-AC16a: A2-K5 is not resolved by the M2 integration (E-33 (13)); a counted R-1 would FAIL on it unless the user disposes it.
- OI-T10-3 DX-AC09 UNSUPPORTED (`stepWithPendingIrq`): to the user.
- OI-T10-4 Failures seen only under load in void attempts: PA-07 (observation `unavailable`, load1 23.9) and `test_platform_owner.py` (024, load1 18); not counted, not isolated.
- OI-T10-5 The survivor check's `dx-t010-temporary` pattern also matches operator commands; to be narrowed.
- OI-T10-6 `remotetimeout` 30 trade-off and the forwarder wording (E-33 (7), (8)); SIGINT/SIGHUP caveat (E-33 (6): `start.py` starts the run with default dispositions).

## Files
`README.md`, `run/` (`results.json`, `parts.txt`, `gate-log.txt`, `host-samples.log`, `reservation-check.txt`,
`marker-after-exit.txt`, per part `attempt-<n>/` with `verdict.json`; the failed void PA attempt 2 keeps its logs and RSP traces; its data root (a binary database, test-built firmware with build paths, a symlink to a private path) is retained outside the repositories only), `predecessor-checks/`, `trials/`, `procedures/`,
`SHA256SUMS`; `../dx-t010.tracked-check.txt` next to the bundle.
