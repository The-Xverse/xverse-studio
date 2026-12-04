# DX-T009 successor r2 evidence — integration QA (M1-DX)

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T009, `acceptance.md`. Decisions: errata **E-28**,
**E-29** and **E-30** (review `dx-t009-review-round2.md`, 0/2/6; visual re-review `dx-t008-visual-review-round2.md`, 0/2/6;
coordinator decisions). Status: **executed; M1-DX not closable** (DX-AC16a FAIL on the base's known A2-K5 failure only; DX-AC09 UNSUPPORTED goes to the user in the DX acceptance request; DX-AC16e pending) ****; pending independent review and the visual re-review of the
screenshots below. This run is also the evidence of DX-T008 r4 and of the DX-T005/DX-T007 files E-28/E-30 edit. It supersedes
`../dx-t009-r1/` (`../dx-t009-r1/SUPERSEDED.md`); that bundle is unchanged (hash-locked).

## Candidate and run

| Item | Value |
| --- | --- |
| Studio candidate (clean before and after) | `9cadbb8dc25966820a4e537090a95eb3e21aab6a` |
| Studio commits since r1 (`7f70777c`) | `ec8268bc` (X9R2-01/02 forwarder transaction), `f85072a0` (X9R2-04/05), `9cadbb8d` (DX-T008 r4, VR2-01…08) |
| Platform DX worktree HEAD (clean) | `470f7f886111a192961e336f935dd982542ed763` (`470f7f886`: E-30 and the DX-T009 Files line) |
| Platform 024 worktree HEAD | `2b229f9f5957fff5c339f0685e2b8648aca63bf3` (read-only) |
| Window (UTC) | 2026-11-30T15:46:29Z – 17:33:21Z (one counted run, `run/`) |
| Load gate (E-30 (1)) | every part started at load1 and load5 ≤ 6.0 on a quiet host (`run/gate-log.txt`); `run/host-samples.log` 641 samples every 10 s, **0 above 8.0** (load1 0.54–6.37), **0 busy** (no other worktree's process, no other workload's reservation); every attempt's verdict is **valid** (`run/parts.txt`, `run/*/attempt-*/verdict.json`); no void or invalid attempt. A host reservation marker was held for the run. |
| Scripts | `procedures/` as executed (not sanitized): `commands.sh`, `gate.py` (E-30 gate and verdicts), `hostcheck.py`, `live.py` (+ `vscode-driver/`), `browser.spec.ts`, `playwright.config.ts`, `assemble.py`, `sanitize.py` (self-test in `run/sanitize-self-test.txt`), `s0-argv.json`, `p0-argv.json` |

## Parts and verdicts

| Part | Attempts | Verdict (from samples) | Outcome |
| --- | --- | --- | --- |
| PA module (three consecutive valid runs required) | 3 | valid, valid, valid (load1 max 5.22, 6.00, 5.88) | 8/8, 8/8, 8/8 passed |
| R-1 Studio | 1 | valid (load1 max 6.37) | 848 passed, 1 failed |
| R-1 platform | 1 | valid (4.45) | 207 passed |
| R-1 browser | 1 | valid (4.59) | 22 passed |
| Live L-01/L-16b, L-12, L-17 | 1 | valid (3.16) | all checks passed |
| Live L-07 (a, b), L-11h | 1 | valid (4.55) | all checks passed |

## Results of the counted attempts

| Part | Result | Files |
| --- | --- | --- |
| sanitizer self-test, `uv lock --check`, typecheck, build | 0, 0, 0, 0 | `run/sanitize-self-test.txt`, `run/*.log`, `run/dist-SHA256SUMS` |
| PA module ×3 | **8/8 each**, `PA-RESULT` lines identical across the three runs and R-1 | `run/pa/attempt-{1,2,3}/` |
| R-1 Studio (024 selection + five 024 M1 files + every DX Studio test file) | **848 passed, 1 failed, 0 skipped** | `run/studio/attempt-1/` |
| R-1 platform (78 SDK node IDs + `m55-apb3/tests` + `virtual-hdk/tests`) | **207 passed** (136 subtests) | `run/platform/attempt-1/` |
| R-1 browser (`hardware-verification.spec.ts` 13 — the formal panel, `developer-session.spec.ts` 9) | **22 passed** | `run/e2e/attempt-1/` |
| Live L-01/L-16b, L-12, L-17 | **all checks passed** | `run/live/attempt-1/live/` |
| Live L-07 (a, b), L-11h | **all checks passed** | `run/live-vscode/attempt-1/live-vscode/` |
| R-1 relays (X9-02, X9R2-05) | 17 relays; 1 violation, which is the negative control `test_r2_x9r2_05_*` (its relay, one connection with a cookie on purpose); every other relay 0; 5 foreign requests refused, none with a credential | `run/studio/attempt-1/relays/`, `run/results.json` |

The single Studio failure is the base's known A2-K5 (`test_preflight.py::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan`);
DX changes no file under `xverse_studio/`. NS-22 median F5 latency 3.927 s (≤ 8 s). The new cases (`test_r2_x9r2_01_*`,
`test_r2_x9r2_05_*`, the reworked native stall case and doctor case, the VR2 e2e assertions) passed.

## Pause measurements → `PAUSE_QUALIFICATION`
Three consecutive valid runs (`run/pa/attempt-{1,2,3}/`, 15:46–16:13Z) and R-1's PA cases measured identical values (same
`PA-RESULT` digest): `P_base1 == P_base2 == 3`, `P_halt 3`, `P_read 1`, PA-05 `time-driven`, PA-06 `qualified` (58 steps, `P_step 3`),
PA-07 `qualified` (ISPR0 set, one handler hit), PA-08 `unsupported` (0 entries in 400 steps), PA-09 load completed. `PAUSE_QUALIFICATION`
is unchanged: `breakpointHalt`, `instructionStep`, `pendingIrqHalt` qualified; `stepWithPendingIrq` unsupported.

DX-T009 r1 reclassified under E-30 (`r1-reclassification/`, verdicts recomputed from r1's retained samples by the same
`gate.py`): PA run 1 valid (load1 max 2.84), **PA run 2 void** (13 samples above 8.0, 13:35:19–13:37:29Z, peak 13.67), PA run 3
valid (load1 max 2.36). r1 is not rewritten.

## Fixes and their predecessor checks
- **X9R2-01 forwarder:** the relayed packet's transaction lasts until GDB acknowledges the stub's reply (E-30 (2)).
  `predecessor-checks/x9r2-01-unit-on-757bf05f.txt`: the ordering unit test fails on `757bf05f` (the copy handled after the
  stub's `+` was relayed); it passes here.
- **X9R2-02 native stall test:** retransmission asserted from GDB's `<Timeout: 2 seconds>`, repeated writes and the
  forwarder's session-log record; 5 s stall; the ordering is carried by the unit test (it cannot be forced natively).
- **X9R2-04 doctor/reaper:** one shared predicate; `predecessor-checks/x9r2-04-doctor-on-bd0cb2a3.txt`: on the predecessor doctor
  reported 3 "stale" directories (the irregular and the young one included) where the reaper removes 1.
- **X9R2-05:** negative control `test_r2_x9r2_05_*` (exactly one violation for a credential on an unproved connection).
- **X9R2-06/07:** sanitizer JSON PID forms with a self-test; procedures copied as executed; VSIX hashes in
  `run/vsix-sha256.txt`; r1's aborted run 1 Studio log (`r1-aborted-evidence-run-1/`, its FAILED lines: the owner test,
  A2-K5, `test_code_table_is_total`; stopped before pytest printed tracebacks, so none exist) and the 40/40 owner-test re-run
  (`r1-owner-test-rerun/`). The r1 bundle keeps two PIDs and the DX-T009 bundle two (E-30 (6), disclosed, not rewritten); r1's
  README line 5 has a stray `****` (typo, not corrected there).
- **VR2-01…08 (DX-T008 r4):** see E-30 (9). `predecessor-checks/vr2-e2e-ui01-on-bd0cb2a3.log`: the updated UI-01 case fails on
  the r3 panel, at its first token assertion (the r3 panel has no `data-token`), before the VR2-01/VR2-02 assertions are
  reached; a finer predecessor proof was not made.

## Live procedures
As in r1 (`run/live/attempt-1/`, `run/live-vscode/attempt-1/`): L-01 oracle, L-16b fence and routes, L-12 two runs, L-17
pruning; L-07 (a) F5, first stop zero mailbox, `main`, Step Over, `IP_IRQHandler` once, no `load`/`monitor reset`/`monitor halt`,
no aperture read, `refusedMmioReads 0`, released; (b) failing build, no session; L-11h kill, Renode gone ≤ 2 s, stale key directory
removed by the relaunch, run unknown and counted, new session on the same socket path. Loopback-only network namespace; no PID is
recorded any more (E-30 (6)).

## Screenshots (visual re-review)
`run/e2e/attempt-1/screenshots/` at 1024 and 1440 px (and the page at 1024): `debug-attached-refused-mmio-stop-enabled-*`,
`stop-notice-*`, `fenced-owner-stranded-run-*`; `run/live/attempt-1/live/screenshots/*-completed-runs-*`. The skip link is hidden
during element captures (VR2-07); no dark variants (no dark theme). Note: in `stop-notice-*` the Debug label reads "Observed
(last, before the session ended)" without a time, because Studio's run list had not yet refreshed the run's end time when the
capture was taken; the time appears with the next list refresh (the projection itself has no timestamp).

## Acceptance (M1-DX) — this host, this candidate

| AC | Verdict | Basis |
| --- | --- | --- |
| DX-AC01 | PASS | FP-01…FP-03, IS-09, BD, CN, LA, DP-06, XS-07; L-01 |
| DX-AC02 | PASS | T3-1…T3-12, PH, RC-01, LA-01/03/11 |
| DX-AC03 | PASS | E-01…E-24, DP-01…DP-04, NS-09, NS-15, NS-16 |
| DX-AC04 | PASS | every listed case, the X5R2-01 relay case and the X9R2-05 control |
| DX-AC05 | PASS | UI-01…UI-05, UI-07…UI-11 (incl. X9-06 and the VR2 assertions), SCH-01, NS-01, LC-19, CL-33 |
| DX-AC06 | PASS | IT-01…IT-11 |
| DX-AC07 | PASS | NS-02; L-07 (a) and (b) |
| DX-AC08 | PASS | IS-01…IS-13 |
| DX-AC09 | **UNSUPPORTED** | PA-01…PA-03, PA-09 passed in three valid runs + R-1; `stepWithPendingIrq` unsupported (E-28 (6)); goes to the user in the DX acceptance request |
| DX-AC10 | PASS | MM-01…MM-10, PA-04, TT-1…TT-7, EV-01, the X9-01/X9R2-01 filter tests |
| DX-AC11 | PASS | all listed cases, the stalled-stub native case; L-11h |
| DX-AC12 | PASS | NS-09, NS-14, SW-1…SW-4; L-12 |
| DX-AC13 | PASS | DP-05, EV-04, FP-04, XS-01…XS-07 |
| DX-AC14 | PASS | EV-02, EV-03, EV-05, EV-06, UI-06, RR-08 |
| DX-AC16a | **FAIL** | one Studio failure, the base's A2-K5 (resolved only by the M2 rebase, DX-T010) |
| DX-AC16b | PASS | SC-03; L-16b |
| DX-AC16c | PASS | FR-01…FR-08, OW-01, LC-07, LC-16, CL-17, RR-01…RR-07, RR-09, RR-10, NS-22 (3.927 s) |
| DX-AC16d | NOT_RUN (expected) | Windows lane NOT_RUN (ADR-0069) |
| DX-AC16e | PENDING | independent review and the acceptance request still to come |
| DX-AC17 | PASS | RR-01…RR-08, EV-06; L-17 |
| DX-AC15 | not in M1-DX | DX-T010 (not started) |

## Survivors
No launcher, Renode, bwrap, GDB, VS Code or sign-in page remover remained (`run/survivors.txt`). `$XDG_RUNTIME_DIR/xverse-dx`:
1 entry before (a key directory left by the predecessor checks, removed by the reaper at the run's first launcher start), 0 after.
The run's own reservation marker was **not** removed by its exit trap (a defect of `commands.sh`: the comparison used `$(cat …)`,
which drops the marker's final newline); it was removed by hand at 17:33:45Z, 24 s after the run finished. Nothing else of the
run remained.

## History and interruptions
2026-11-30 (UTC). 15:31–15:45: trials on the r2 candidate (not counted): the DX contract tests (378 passed, soak cases at 20 s),
the developer-session and hardware-verification e2e specs (22 passed) and the native stall case; predecessor checks
(`predecessor-checks/`). 15:46:29–17:33:21: this run, every part valid at its first attempt (three for PA). No interruption.
The sanitizer's self-test samples in the executed `sanitize.py` used the process IDs of the r1 and DX-T009 disclosures
(E-30 (6)); `procedures/sanitize.py` replaces those four numbers with invented ones (11111…55555) and is otherwise the executed
file (`procedures/` holds no other deviation); its self-test passes with them.

## Open items
- OI-T9R2-1 DX-AC16a: the base's A2-K5 failure until the M2 rebase (DX-T010).
- OI-T9R2-2 DX-AC09 UNSUPPORTED (`stepWithPendingIrq`): to the user in the DX acceptance request.
- OI-T9R2-3 Forwarder bound (E-30 (2)): a stub stalled beyond GDB's whole retry budget still desynchronizes the next command.
- OI-T9R2-4 Reaper lock window (E-30 (4)): a concurrent session start of another launcher on the same key directory fails closed;
  disclosed, not removed.
- OI-T9R2-5 Startup budget under heavy host load (E-28 (4)); r1's PA-06 refusal attributed, not proven.
- OI-T9R2-6 `commands.sh` reservation-marker trap defect (above; removed by hand).
- OI-T9R2-7 The VR2 e2e assertions were shown failing on the r3 panel only coarsely (first token assertion).

## Files
`README.md`, `run/` (`results.json`, `parts.txt`, `gate-log.txt`, `host-samples.log`, per part `attempt-<n>/` with
`verdict.json`), `predecessor-checks/`, `r1-reclassification/`, `r1-aborted-evidence-run-1/`, `r1-owner-test-rerun/`,
`procedures/`, `SHA256SUMS`.
