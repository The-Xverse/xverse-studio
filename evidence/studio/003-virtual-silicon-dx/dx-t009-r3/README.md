# DX-T009 successor r3 evidence — integration QA (M1-DX)

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T009, `acceptance.md`. Decisions: errata E-28, E-29,
E-30 and **E-31** (review `dx-t009-review-round3.md`, 0/3/5; visual re-review `dx-t008-visual-review-round3.md`, 0/0/6;
coordinator decisions). Status: **executed; M1-DX not closable** (DX-AC16a FAIL: the base's A2-K5 and one probabilistic 024 test failure, both outside DX; DX-AC09 UNSUPPORTED goes to the user in the DX acceptance request; DX-AC16e pending) ****; pending independent review and the visual re-review of the
screenshots below. This run is also the evidence of DX-T008 r5 and of the DX-T005/DX-T007 files E-28…E-31 edit. It supersedes
`../dx-t009-r2/` (`../dx-t009-r2/SUPERSEDED.md`), which is unchanged; its hash-listed logs and r1's are now tracked (E-31 (2)).

## Candidate and run

| Item | Value |
| --- | --- |
| Studio candidate (clean before and after) | `5ee4afdf64230da514e3c15e75e1227cf326c2eb` |
| Studio commits since r2 (`cb489318`) | `3d88e1bd` (forwarder ack pairing, X9R3-01/06/07), `7c9b618d` (doctor unknown state, X9R3-05), `d2cc2b3d` (r1/r2 bundle files tracked, X9R3-02), `5ee4afdf` (DX-T008 r5, VR3-02…06, X9R3-08 e2e words) |
| Platform DX worktree HEAD (clean) | `76fbb069f6a9ade52560c5487d1a19a1f5263f52` (`76fbb069f`: E-31) |
| Platform 024 worktree HEAD | `2b229f9f5957fff5c339f0685e2b8648aca63bf3` (read-only) |
| Window (UTC) | 2026-12-01T04:03:52Z – 07:30:01Z (`run/`) |
| Gate (E-30, E-31 (3)) | every attempt started with load1 and load5 ≤ 6.0 on a quiet host (`run/gate-log.txt`); `run/host-samples.log` 1236 samples every 10 s under the E2a process rule: **0 samples with a foreign process** (no other worktree's or toolchain process outside this run, no other reservation; every sample lists them, here none); 35 samples above 8.0: 28 inside the three void attempts below and 7 between platform attempts 1 and 2 (07:17:41–07:18:41Z) while the gate waited (load bursts of a workload outside the build root); every counted attempt has 0 samples above 8.0. The run's reservation marker was held and removed by its exit trap. |
| Scripts | `procedures/` as executed, not sanitized: `commands.sh`, `gate.py`, `hostcheck.py` (E2a process rule), `reservation.sh` + `reservation-check.sh` (marker), `tracked-check.py` (bundle completeness), `live.py` (+ `vscode-driver/`), `browser.spec.ts`, `playwright.config.ts`, `assemble.py`, `sanitize.py` (self-test samples use invented numbers), `s0-argv.json`, `p0-argv.json` |

## Parts and verdicts

| Part | Attempts (verdict from samples; exit) | Counted |
| --- | --- | --- |
| PA module (three consecutive valid runs) | 1 valid 0; 2 valid 0; **3 void** 0 (04:21:51–04:30:31Z, 9 samples above 8.0, max 11.30; resets the count); 4 valid 0; 5 valid 0; 6 valid 0 | attempts 4, 5, 6 |
| R-1 Studio | **1 void** 1 (04:57:36–06:05:19Z, 17 samples above 8.0 around 05:30Z and 05:47Z, max 13.48; 851 passed, 1 failed — not counted); 2 valid 1 | attempt 2 |
| R-1 platform | **1 void** 0 (07:13:44–07:17:28Z, 2 samples above 8.0, max 9.33; 207 passed — not counted); 2 valid 0 | attempt 2 |
| R-1 browser | 1 valid 0 | attempt 1 |
| Live L-01/L-16b, L-12, L-17 | 1 valid 0 | attempt 1 |
| Live L-07 (a, b), L-11h | 1 valid 0 | attempt 1 |

## Results of the counted attempts

| Part | Result | Files |
| --- | --- | --- |
| sanitizer self-test, reservation check, `uv lock --check`, typecheck, build | 0, 0, 0, 0, 0 | `run/sanitize-self-test.txt`, `run/reservation-check.txt`, `run/*.log` |
| PA ×3 (attempts 4–6) | **8/8 each**; `PA-RESULT` identical in all six attempts and in R-1 | `run/pa/attempt-*/` |
| R-1 Studio (attempt 2) | **850 passed, 2 failed, 0 skipped** | `run/studio/attempt-2/` |
| R-1 platform (attempt 2) | **207 passed** (136 subtests) | `run/platform/attempt-2/` |
| R-1 browser (`hardware-verification.spec.ts` 13 — formal panel, `developer-session.spec.ts` 9) | **22 passed** | `run/e2e/attempt-1/` |
| Live L-01/L-16b, L-12, L-17 | **all checks passed** | `run/live/attempt-1/live/` |
| Live L-07 (a, b), L-11h | **all checks passed** | `run/live-vscode/attempt-1/live-vscode/` |
| R-1 relays | 17 relays; the only violation is the X9R2-05 negative control's (on purpose); 3 foreign requests refused, none with a credential | `run/studio/attempt-2/relays/` |

The two Studio failures, both in code DX does not change (`xverse_studio/`, 024 tests):
1. `tests/integration/test_preflight.py::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan` — the base's
   known A2-K5.
2. `tests/integration/test_hardware_verification_evidence.py::test_checkout_baseline_undetermined_is_explicit_never_invented`
   — "DID NOT RAISE" at `:508`. The test corrupts the git index by replacing its last byte (the end of the index checksum)
   with `0x00`; when that byte already is `0x00` (about 1 in 256 fresh repositories, the hash varies with commit times) the index
   is unchanged and valid, so no error is raised. A probabilistic defect of the 024 test, not of DX; the failure counts as is.
   `checks/024-baseline-test-rerun.txt`: 30 of 30 passed afterwards (not counted). It passed in DX-T009, r1 and r2.

NS-22 median F5 latency 3.923 s (≤ 8 s). The new cases (`test_r3_x9r3_01/06/07_*`, the doctor case, the VR3 e2e assertions)
passed.

## Pause measurements → `PAUSE_QUALIFICATION`
Attempts 4, 5 and 6 (04:30–04:57Z) are the three consecutive valid runs; attempts 1, 2 and the void attempt 3 measured the same
values, as did R-1 (same `PA-RESULT` digest): `P_base1 == P_base2 == 3`, `P_halt 3`, `P_read 1`, PA-05 `time-driven`, PA-06
`qualified`, PA-07 `qualified`, PA-08 `unsupported` (0 entries in 400 steps), PA-09 load completed. `PAUSE_QUALIFICATION` is
unchanged: `breakpointHalt`, `instructionStep`, `pendingIrqHalt` qualified; `stepWithPendingIrq` unsupported.

## Fixes and their predecessor checks (each with command and tree)
- **X9R3-01/06/07 forwarder (ack pairing, E-31 (1)):** `predecessor-checks/x9r3-01-06-07-unit-on-f85072a0.txt`: the three ordering
  cases fail on `f85072a0` (copy relayed after GDB's `+` for `$S05`; QStartNoAckMode copy relayed; timeout NAKs relayed);
  they pass here.
- **X9R3-02 bundle completeness:** `checks/untracked-dx-t009-r{1,2}.txt` list the 50 and 39 files force-added unchanged in
  `d2cc2b3d`; `../dx-t009-r3.tracked-check.txt` (next to this bundle, written after the bundle commit so the bundle itself is not
  changed) shows every listed file of `dx-t009-r1/`, `dx-t009-r2/` and this bundle tracked and hash-verified.
- **X9R3-03 process rule:** `hostcheck.py` applies the 024 E2a rule and records foreign processes per sample
  (executable@place counts). r2's overlap verdict is not established (E-31 (3)).
- **X9R3-04 marker:** `run/reservation-check.txt` (the stand-in run killed with SIGTERM, SIGINT, SIGHUP and ended normally: no
  marker left; a foreign marker kept); `predecessor-checks/x9r3-04-r2-trap.txt`: r2's lines leave the marker after a normal exit.
  The aborted run 1 (`aborted-run-1/`) was stopped with SIGTERM and its marker was removed by the trap.
- **X9R3-05 doctor:** `predecessor-checks/x9r3-05-doctor-on-3d88e1bd.txt` (= `f85072a0` for these files): the predecessor reports
  an undeterminable lock state, including a held one, as stale.
- **VR3-01…06 (DX-T008 r5):** see E-31 (7); the e2e asserts the end time (polled), the hint, the state sources and the visible words.

## Live procedures
As in r2 (`run/live/attempt-1/`, `run/live-vscode/attempt-1/`): L-01 oracle, L-16b, L-12, L-17; L-07 (a) F5, first stop zero
mailbox, `main`, Step Over, `IP_IRQHandler` once, no `load`/`monitor reset`/`monitor halt`, no aperture read, `refusedMmioReads 0`,
released, (b) failing build, no session; L-11h kill, Renode gone ≤ 2 s, stale key directory removed by the relaunch, run unknown and
counted, new session on the same socket path. Real GDB/Cortex-Debug and Renode ran with the ack-pairing forwarder throughout.

## Screenshots (visual re-review)
`run/e2e/attempt-1/screenshots/` at 1024 and 1440 px (and the page at 1024): `debug-attached-refused-mmio-stop-enabled-*`,
`stop-notice-*` (with the end time in the Observed label: the e2e waits for it before capturing), `fenced-owner-stranded-run-*`;
`run/live/attempt-1/live/screenshots/*-completed-runs-*` and the L-01 pages, with the skip link hidden (VR3-01). No dark variants.

## Acceptance (M1-DX) — this host, this candidate

| AC | Verdict | Basis |
| --- | --- | --- |
| DX-AC01 | PASS | FP-01…FP-03, IS-09, BD, CN, LA, DP-06, XS-07; L-01 |
| DX-AC02 | PASS | T3-1…T3-12, PH, RC-01, LA-01/03/11 |
| DX-AC03 | PASS | E-01…E-24, DP-01…DP-04, NS-09, NS-15, NS-16 |
| DX-AC04 | PASS | every listed case, the X5R2-01 relay case and the X9R2-05 control |
| DX-AC05 | PASS | UI-01…UI-05, UI-07…UI-11 (incl. X9-06, VR2/VR3 assertions), SCH-01, NS-01, LC-19, CL-33 |
| DX-AC06 | PASS | IT-01…IT-11 |
| DX-AC07 | PASS | NS-02; L-07 (a) and (b) |
| DX-AC08 | PASS | IS-01…IS-13 |
| DX-AC09 | **UNSUPPORTED** | PA-01…PA-03, PA-09 passed in three consecutive valid runs + R-1; `stepWithPendingIrq` unsupported (E-28 (6)); to the user in the DX acceptance request |
| DX-AC10 | PASS | MM-01…MM-10, PA-04, TT-1…TT-7, EV-01, the forwarder ordering tests |
| DX-AC11 | PASS | all listed cases, the stalled-stub native case; L-11h |
| DX-AC12 | PASS | NS-09, NS-14, SW-1…SW-4; L-12 |
| DX-AC13 | PASS | DP-05, EV-04, FP-04, XS-01…XS-07 |
| DX-AC14 | PASS | EV-02, EV-03, EV-05, EV-06, UI-06, RR-08 |
| DX-AC16a | **FAIL** | two Studio failures outside DX: the base's A2-K5 and the probabilistic 024 baseline test (above) |
| DX-AC16b | PASS | SC-03; L-16b |
| DX-AC16c | PASS | FR-01…FR-08, OW-01, LC-07, LC-16, CL-17, RR-01…RR-07, RR-09, RR-10, NS-22 (3.923 s) |
| DX-AC16d | NOT_RUN (expected) | Windows lane NOT_RUN (ADR-0069) |
| DX-AC16e | PENDING | independent review and the acceptance request still to come |
| DX-AC17 | PASS | RR-01…RR-08, EV-06; L-17 |
| DX-AC15 | not in M1-DX | DX-T010 (not started) |

## Survivors
No launcher, Renode, bwrap, GDB, VS Code or sign-in page remover remained (`run/survivors.txt`). `$XDG_RUNTIME_DIR/xverse-dx`: 1 entry
before (a key directory left by an earlier check, removed by the reaper at the run's first launcher start), 0 after. The
reservation marker was removed by the run's exit trap (no marker afterwards).

## History and interruptions
2026-11-30/12-01 (UTC). The work paused between about 18:00Z and 03:40Z (no run active). 03:42–03:55Z: trials on the r3 candidate
(not counted): developer-session and hardware-verification e2e (22 passed), native session cases with the new forwarder, the
reservation check, and a sanity run of the DX contract tests that reported 1 failed, 380 passed; its output was not kept and the
failing case is not known; a repeat gave 381 passed (`checks/contract-sanity-rerun.txt`). **Aborted counted run 1**
(`aborted-run-1/`, 03:55:19–03:56Z): started before that sanity result had been read; stopped with SIGTERM during PA attempt 1 to
investigate; its marker was removed by the new trap. This run: 04:03:52–07:30:01Z; three attempts void (above), each repeated.

## Open items
- OI-T9R3-1 DX-AC16a: the base's A2-K5 until the M2 rebase (DX-T010), and the probabilistic 024 baseline test (a 024 test defect;
  for 024's owner).
- OI-T9R3-2 DX-AC09 UNSUPPORTED (`stepWithPendingIrq`): to the user in the DX acceptance request.
- OI-T9R3-3 Forwarder bound (E-31 (1)): a stub stalled beyond GDB's retry budget still desynchronizes the next command.
- OI-T9R3-4 Reaper lock window (E-30 (4)): a concurrent session start of another launcher on the same key directory fails closed.
- OI-T9R3-5 One unidentified failure in an uncounted pre-run sanity run (repeat 381/381).
- OI-T9R3-6 dx-t009-r2's process-overlap verdict is not established (E-31 (3)); r2's README typo stays (hash-locked).

## Files
`README.md`, `run/` (`results.json`, `parts.txt`, `gate-log.txt`, `host-samples.log`, `reservation-check.txt`,
per part `attempt-<n>/` with `verdict.json`), `predecessor-checks/`, `checks/`, `aborted-run-1/`,
`procedures/`, `SHA256SUMS`.
