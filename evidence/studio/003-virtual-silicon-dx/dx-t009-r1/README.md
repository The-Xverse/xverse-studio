# DX-T009 successor r1 evidence — integration QA (M1-DX)

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T009, `acceptance.md`. Decisions: errata **E-28**
(coordinator decisions after DX-T009 and the review `dx-t009-review-round1.md`, 0/2/7) and **E-29** (DX-T008 successor r3,
visual review `dx-t008-visual-review.md`, 3/6/3). Status: **executed; M1-DX not closable** (DX-AC16a FAIL on the base's known A2-K5 failure only; DX-AC09 UNSUPPORTED awaits the user's recorded acceptance; DX-AC16e pending) ****; pending independent review (Astra/high)
and the Terra visual re-review of the screenshots below. This run is also the evidence of DX-T008 r3 and of the DX-T005/DX-T007
files that E-28 edits. It supersedes `../dx-t009/` (`../dx-t009/SUPERSEDED.md`); that bundle is unchanged (hash-locked).

## Candidate and run

| Item | Value |
| --- | --- |
| Studio candidate (clean before and after) | `bd0cb2a352b2482e4295e55d2c2967af69804680` |
| Studio commits since DX-T009 (`3ff996ff`) | `1e9e88ec`, `0f5d86ab` (DX-T008 r3, E-29); `734d6096` (E-28 (2)(3), X9-02/04/05/08); `757bf05f` (X9-01 forwarder fix, PA harness); `bd0cb2a3` (PA harness warning) |
| Platform DX worktree HEAD (clean) | `2381493f62ff4c113260447b7e2bcf045d115206` (`b0b19933b` §4 pin of the four VSIX before L-07 ran; `11c6a9c2c` E-28/E-29 and the allowlist; `2381493f6` token correction) |
| Platform 024 worktree HEAD | `2b229f9f5957fff5c339f0685e2b8648aca63bf3` (read-only: `RTL_BUNDLE` and `XVERSE_RTL_BUILD_DIR`) |
| Window (UTC) | 2026-11-30T13:22:48Z – 15:05:38Z (`run/`) |
| Host state | quiet before and after (`run/quiet-*.txt`, exit 0); `run/host-samples.log` 617 samples every 10 s, **0 busy** (no reservation, no process of another worktree); load1 0.41–13.67 (a heavy workload outside the worktrees, an emulator test run, was active on this host at times; the sampler does not count it). Not overlapped. |
| Scripts | `procedures/commands.sh` (whole run), `hostcheck.py`, `live.py` (+ `vscode-driver/`), `browser.spec.ts`, `playwright.config.ts`, `assemble.py`, `sanitize.py` (placeholders; junit `hostname="HOST-REDACTED"`; process IDs → `<PID>`), `s0-argv.json`/`p0-argv.json` |

## Results

| Part | Result | Files |
| --- | --- | --- |
| `uv lock --check`, typecheck, build | 0, 0, 0 | `run/*.log`, `run/dist-SHA256SUMS` |
| PA module, three consecutive runs (E-28 (4)) | **8/8, 8/8, 8/8 passed**, identical values | `run/pa-{1,2,3}-*` |
| R-1 Studio pytest (024 selection + five 024 M1 files + every DX Studio test file) | **846 passed, 1 failed, 0 skipped** | `run/studio-junit.xml`, `run/studio-pytest.log` |
| R-1 platform pytest (78 SDK node IDs + `m55-apb3/tests` + `virtual-hdk/tests`) | **207 passed, 0 failed** (136 subtests) | `run/platform-junit.xml`, `run/platform-pytest.log` |
| R-1 browser (`hardware-verification.spec.ts` 13, `developer-session.spec.ts` 9) | **22 passed, 0 failed** | `run/e2e.log`, `run/e2e-report.json`, `run/screenshots/` |
| Live L-01/L-16b, L-12, L-17 | **all checks passed** | `run/live/` |
| Live L-07 (a, b), L-11h (VS Code + Cortex-Debug, loopback-only network namespace) | **all checks passed** | `run/live-vscode/` |
| R-1 relays (X9-02) | 16 relays, 39 connections, 0 violations, 0 CLI requests on unproved connections; 6 foreign `Go-http-client/1.1` requests refused | `run/relays/`, `run/results.json` |

The single Studio failure is `tests/integration/test_preflight.py::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan`,
the Studio base's known failure (024 amendment A-002 signature A2-K5, extra key `observations`); DX changes no file under
`xverse_studio/`. The X5R2-01 relay case passed; NS-22 median F5 latency 3.831 s (≤ 8 s); the new cases
(`test_r1_x9_01_*` native and unit, `test_r1_t9_*`, `test_r1_x9_04_*`, `test_r1_x9_05_*`, the X9-06 e2e case) passed.

## Pause measurements → `PAUSE_QUALIFICATION` (E-28 (4))
Rule (recorded before this run): the constant is derived from three consecutive complete PA module runs (PA-01…PA-09 present
and passed) on the final candidate; a failing run is retained, root-caused and either invalidates the set or is attributed
with evidence. The three runs of this evidence run (`run/pa-{1,2,3}-pytest.log`, 13:22–13:48Z, not overlapped) and R-1's PA cases
measured identical values: `P_base1 == P_base2 == 3` for both probe ELFs, `P_halt 3` (PA-02/PA-03), `P_read 1 < 3` (PA-04),
PA-05 `time-driven` (`P_delay 1`), PA-06 `qualified` (58 steps, load and store passed, `P_step 3`), PA-07 `qualified` (ISPR0 bit
set, one handler hit, `P_pend 3`), PA-08 `unsupported` (0 handler entries in 400 steps, `P_irqStep 3`), PA-09 load `0x58565254`
completed within the instruction. `PAUSE_QUALIFICATION` therefore stays as set in `65a41843`: `breakpointHalt`,
`instructionStep`, `pendingIrqHalt` = `qualified`, `stepWithPendingIrq` = `unsupported`.

Corrections to DX-T009 (review X9-01, X9-03; the DX-T009 files are not edited): DX-T009 run 1 measured PA-01…PA-05 and PA-07
with these values and produced no PA-06, PA-08 or PA-09 value, so "all three runs measured the same values" was not true; run 2
overlapped the RV-T006 reservation from 01:30:06Z (20 of its 48 samples) and does not count as a quiet-host measurement.

**Run 1's failures, root cause (`pa-diagnostics/`):** "Invalid hex digit 79" (79 = `O`) was a reply shift on the RSP stream.
When the session's Renode stalls (heavy host load) while GDB waits for the stub's acknowledgement, GDB retransmits after its
2 s `remotetimeout`; the forwarder relayed every copy, the stub executed and answered each, and every later reply moved by one.
Reproduced deterministically by stopping the session's Renode for 6 s during a breakpoint insertion
(`stall-experiment/default-6/`: `Z0,f4,2` sent three times, the next step answered `OK`, a register read answered `S05`).
Fixed in the forwarder (`757bf05f`); the native case `test_r1_x9_01_a_stalled_stub_does_not_desynchronize_the_rsp_stream`
fails on the predecessor (`predecessor-checks/x9-01-native-on-predecessor.txt`) and passes here. "Connection refused right
after ready" was not reproduced (five PA module runs before the fix, plain and under 14 or 24 self-started busy loops; twelve
debug sessions under 26). Under such load sessions miss their 10 s startup budget (`startup-timeout`; every session at 24/26
loops, one PA-09 session at 14), and the PA helper's `wait_ready` also returned for a failed session, after which the case
connected regardless (`load14-run3/`). Run 1's PA-06 is consistent with a session that failed at its budget right after
publishing its socket, but run 1 kept no session log: attributed, not proven. The helper now requires `ready` before attaching
and stops a failed case's session (no OWNER_BUSY cascade). The 10 s budget is unchanged; startup-timeout under heavy host load
is a stated limitation.

## X5R2-01 intermittent failure: root cause and repetition (E-28 (2), review X9-02)
Root cause in the **test relay**, not the CLI. On the predecessor relay, 3 of 17 looped runs failed; every unproved entry was
`GET /` from `User-Agent: Go-http-client/1.1` without cookie, CSRF token or the CLI's contract header, on a third connection,
while all CLI requests (each with the cookie) used proved connections (`x5r2-01-analysis/`): another program on this host
probes loopback ports. The relay now refuses non-CLI requests, keeps per-connection records and fails any test whose relay
receives a Cookie/CSRF header before that connection's proof. The case with the predecessor relay behaviour fails on its
injected foreign probe (`predecessor-checks/x5r2-01-case-with-predecessor-relay.txt`).
Full-session repetition (`x9-02-diagnostics/`, Studio `757bf05f`): two `test_dx_cli.py` sessions with 300 copies of the case
interleaved among the module's 84 cases (diagnostic plugin; CL-17/LC-16 at 30 s): plain 384/384 passed, under 8 busy loops
384/384 passed; 316 relays each; CLI requests 2050 and 2290, all with the cookie on a proved connection; **0 violations**;
foreign requests refused 72 and 170 (`Go-http-client/1.1`, none with a credential) plus the 301 injected probes each.
R-1's Studio part (one more complete DX session, CL-17/LC-16 at 600 s) recorded 16 relays with 0 violations.

## Live procedures
- **L-01/L-16b, L-12, L-17:** as in DX-T009 (`run/live/*.json`, 71 steps, every check passed, 15:03:06–15:04:15Z); L-12's
  panel captures are `run/live/screenshots/*-completed-runs-{1024,1440}.png` (light only).
- **L-07 (DX-AC07), E-28 (1):** fresh profile copied from the one the five pinned VSIX were installed into (`procedures/vscode-driver/`
  settings and install log); scratch copy of `sample-workspace/` and `include/`; `xverse-dx ide-init --build-task "build firmware-v1"
  --elf build/firmware-v1.elf --write --merge-tasks` (the toolchain directory on `PATH` holds the logging GDB wrapper, so
  `launch.json` names it); F5 with the generated configuration through the extension-test driver. (a) build task exit 0,
  `xverse-dx debug` exit 0, attach; first stop `x/4wx 0x20000000` = four zero words; break `main` → stopped in `main`; Step Over →
  `main`, next line; `IP_IRQHandler` hit once; stop debugging → `xverse-dx stop` exit 0; MI log without `load`, `monitor reset`,
  `monitor halt`; RSP log without an `m`/`x` packet intersecting the aperture; one developer session, `refusedMmioReads 0`,
  cleanup `released`. (b) `#error` appended to `main.c`: the build task fails, `xverse-dx debug` never starts, no debug session,
  no GDB, no new run. Both in a network namespace with only `lo`, and VS Code held no non-loopback socket
  (`run/live-vscode/l07*.json`, `*-gdb-mi.log`, `*-gdb-remote.log`, `*-driver.json`).
- **L-11h (NS-17 with VS Code attached):** attached and halted at the first stop; the launcher SIGKILLed; Renode gone ≤ 2 s; the
  killed session left its key directory and the relaunch removed it (E-28 (3)); VS Code ended the session on the next debugger
  action (Continue); after the relaunch the run is `unknown`/`unknown`, `strandedRuns 1`, a new runtime root, and a new
  `xverse-dx debug` in the same workspace starts on the same socket path; `xverse-dx stop` exit 0.

## Screenshots (visual re-review, E-29)
`run/screenshots/` (e2e, live sessions of `developer-session.spec.ts`), each at 1024 and 1440 px plus the page at 1024 px:
`debug-attached-refused-mmio-stop-enabled-*` (attached GDB, refused MMIO reads 3, Stop enabled), `stop-notice-*` (the keyboard
Stop's notice; state stopped/released), `fenced-owner-stranded-run-*` (fenced owner notice with the remedy, stranded runs 1 with
the warning line). `run/live/screenshots/developer-panel-completed-runs-{1024,1440}.png`: two completed runs (L-12). No dark
variants: Studio has no dark theme. Observations for the visual re-review (not repaired): in `stop-notice-1024.png` a page
link ("…orkspace") overlaps the panel's left edge in the element capture; right after Stop the sessions table still shows
`running` for the stopped run until its next list refresh (the detail is current).

## Acceptance (M1-DX) — this host, this candidate

| AC | Verdict | Basis |
| --- | --- | --- |
| DX-AC01 | PASS | FP-01…FP-03, IS-09, BD, CN, LA, DP-06, XS-07 in R-1; L-01 |
| DX-AC02 | PASS | T3-1…T3-12 (platform), PH, RC-01, LA-01/03/11 |
| DX-AC03 | PASS | E-01…E-24, DP-01…DP-04, NS-09, NS-15, NS-16 |
| DX-AC04 | PASS | every listed case passed, including the X5R2-01 relay case (root cause in the test relay, E-28 (2); 600 in-session repetitions, 0 violations) |
| DX-AC05 | PASS | UI-01…UI-05, UI-07…UI-11 (e2e, incl. the X9-06 case), SCH-01, NS-01, LC-19, CL-33 |
| DX-AC06 | PASS | IT-01…IT-11 |
| DX-AC07 | PASS | NS-02; L-07 (a) and (b) |
| DX-AC08 | PASS | IS-01…IS-13 |
| DX-AC09 | **UNSUPPORTED** | PA-01…PA-03, PA-09 passed in 3+1 runs; PA-05 `time-driven`; PA-06/PA-07 `qualified`; PA-08 `unsupported` = a measured limitation (E-28 (6)); counts toward M1-DX only with the user's recorded acceptance |
| DX-AC10 | PASS | MM-01…MM-10, PA-04, TT-1…TT-7, EV-01, the X9-01 filter test |
| DX-AC11 | PASS | all listed cases, the X9-01 native case; L-11h |
| DX-AC12 | PASS | NS-09, NS-14, SW-1…SW-4; L-12 |
| DX-AC13 | PASS | DP-05, EV-04, FP-04, XS-01…XS-07 |
| DX-AC14 | PASS | EV-02, EV-03, EV-05, EV-06, UI-06, RR-08 |
| DX-AC16a | **FAIL** | R-1: one Studio failure, the base's A2-K5 (resolved only by the M2 rebase, DX-T010) |
| DX-AC16b | PASS | SC-03; L-16b |
| DX-AC16c | PASS | FR-01…FR-08, OW-01, LC-07, LC-16, CL-17, RR-01…RR-07, RR-09, RR-10, NS-22 (median 3.831 s ≤ 8 s) |
| DX-AC16d | NOT_RUN (expected) | Windows lane recorded NOT_RUN (ADR-0069) |
| DX-AC16e | PENDING | evidence complete here; independent review and the acceptance request are still to come |
| DX-AC17 | PASS | RR-01…RR-08, EV-06; L-17 |
| DX-AC15 | not in M1-DX | DX-T010 (not started) |

M1-DX is **not closable** now: DX-AC16a FAIL (base A2-K5), DX-AC09 UNSUPPORTED pending the user's decision, DX-AC16e pending.

## Corrections and records (review X9-03, X9-07)
- `dx-t008-r2/README.md` says `42d07801` touches `apps/studio-web/src/…` only; it also touches
  `tests/e2e/developer-session.spec.ts` (still no backend file).
- `dx-t009/vscode-probe/probe-log-tail.txt` contains two process IDs; `corrections/probe-log-tail.redacted.txt` is the
  redacted copy (the original stays, hash-locked by `dx-t009/SHA256SUMS`).
- The three successor READMEs of DX-T009 (`dx-t005-r5/`, `dx-t007-r3/`, `dx-t008-r2/`) were covered by no `SHA256SUMS`; their
  hashes are listed in `corrections/successor-readme-hashes.txt` (and so covered by this bundle's `SHA256SUMS`).
- Studio `traceability.json` now points DX-T005, DX-T007 and DX-T008 at this run; the DX-T009 entry lists its errata commits
  and the ACs it reports.

## Survivors
No launcher, Renode, bwrap, GDB, VS Code or sign-in page remover remained (`run/survivors.txt`); the 5 `dx-t009-temporary`
processes are the run's own script, sampler and the counting pipeline. `$XDG_RUNTIME_DIR/xverse-dx` held 0 entries before and
0 after (the launcher-start reaper of E-28 (3) removed the key directories of killed sessions during the run).

## History and interruptions
All times UTC, 2026-11-30.
- 03:06–03:36: the four VSIX downloaded and installed (E-28 (1)); isolated loops of the X5R2-01 case on the predecessor relay
  (`x5r2-01-analysis/`; a third loop ran while the test file was being edited: 20 pytest usage errors, not counted); L-07
  trials (the first, without a network namespace, showed a non-loopback HTTPS connection by VS Code → namespace).
- 03:36–04:36: the first diagnostics runner (`aborted/diagnostics/`, `pa-diagnostics/`), restarted twice to reorder and to
  lower an artificial load that made every session miss its startup budget; its CLI session collapsed duplicate node IDs (6
  case runs, not 300) and its CL-13 failed (`ownership-unknown`) at load1 ≈ 47 caused by my own concurrent experiments; the
  runner then hung (a script defect: an empty busy-loop list made it wait for its sampler).
- About 04:36–10:17: **work stopped by an API rate limit.** On resume the hung runner was found and killed; no other process
  of this work was left; the stale key directories it had left were removed by the next launcher start (reaper); temporary
  directories were deleted. Nothing of the stopped runs is counted.
- 10:20–12:12: the X9-02 sessions (`x9-02-diagnostics/`).
- 12:13–13:18: **evidence run 1, aborted** (`aborted/evidence-run-1/`): E-28/E-29 as first committed (`11c6a9c2c`) contained two
  backticked code-shaped tokens absent from the `cli.md` code table, so `test_code_table_is_total` failed; one 024 owner test
  (`test_stale_or_incomplete_retirement_keeps_studio_fenced[installation]`) also failed once (40/40 afterwards in isolation,
  passed in this run). Fixed in `2381493f6` (and the PA harness warning in `bd0cb2a3`); the run was repeated.
- 13:22–15:05: this run.

## Open items
- OI-T9R1-1 DX-AC16a: the base's A2-K5 failure, resolved only by the M2 rebase (DX-T010).
- OI-T9R1-2 DX-AC09 UNSUPPORTED (`stepWithPendingIrq`): needs the user's recorded acceptance (E-28 (6)).
- OI-T9R1-3 Under heavy host load a session can miss its 10 s startup budget (`startup-timeout`); a stated limitation, the budget
  is the contract's.
- OI-T9R1-4 DX-T009 run 1's PA-06 "connection refused": attributed (startup budget right after ready), not proven (no logs then).
- OI-T9R1-5 Single observations not reproduced: the 024 owner test failure in aborted run 1; CL-13 `ownership-unknown` at load1 ≈ 47
  in the aborted first runner (both passed in every later run).
- OI-T9R1-6 Visual observations above (overlapping page link in one capture; sessions table lagging after Stop).
- The X9-01 to X9-09 dispositions are in E-28 (5) and E-29.

## Files
`README.md`, `run/` (outputs, `results.json`), `pa-diagnostics/`, `x5r2-01-analysis/`, `x9-02-diagnostics/`,
`predecessor-checks/`, `aborted/`, `corrections/`, `procedures/`, `SHA256SUMS`.
