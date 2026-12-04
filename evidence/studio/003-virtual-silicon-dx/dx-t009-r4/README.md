# DX-T009 successor r4 evidence — integration QA (M1-DX)

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T009, `acceptance.md`. Decisions: errata E-28, E-29, E-30,
E-31 and **E-32** (review `dx-t009-review-round4.md`, 0/1/6; visual re-review `dx-t008-visual-review-round4.md`, 0/0/4;
coordinator decisions). Status: **executed**; M1-DX is not closable (DX-AC16a FAIL on the base's known A2-K5 only; DX-AC09
UNSUPPORTED goes to the user in the DX acceptance request; DX-AC16e pending); pending independent review and the visual
re-review of the screenshots below. This run is also the evidence of DX-T008 r6 and of the DX-T005/DX-T007 files E-28…E-32 edit.
It supersedes `../dx-t009-r3/` (`../dx-t009-r3/SUPERSEDED.md`, with its corrections), which is unchanged.

## Candidate and run

| Item | Value |
| --- | --- |
| Studio candidate (clean before and after) | `eec562914da25114f142e2febfd4766f54338370` |
| Studio commits since r3 (`51d9c68d`) | `b15a5006` (forwarder deduplication withdrawn, `remotetimeout` 30, tests), `e401f8f5` (DX-T008 r6, VR4-01…04), `eec56291` (r1/r3 superseded notes) |
| Platform DX worktree HEAD (clean) | `fe864a066659e42fd76ce600ec58515417f18e1b` (E-32; `launch.json.template` with `remotetimeout`) |
| Platform 024 worktree HEAD | `2b229f9f5957fff5c339f0685e2b8648aca63bf3` (read-only) |
| Window (UTC) | 2026-12-01T08:40:30Z – 12:46:53Z (`run/`) |
| Gate (E-30, E-32 (2)) | every attempt started with load1 and load5 ≤ 6.0 on a quiet host (`run/gate-log.txt`); `run/host-samples.log` 1474 samples every 10 s under the exact `gate_v2` rule: **0 busy samples** (no process of another worktree or build-root executable outside this run; the own-worktree exclusion relies on the single-writer rule, E-32 (2)); 221 samples above 8.0 (load1 up to 48.35), all inside the two void Studio attempts, during which the samples also recorded external pytest processes (outside the build root: 64 and 21 samples); every counted attempt has 0 samples above 8.0 and no external process |
| Scripts | `procedures/` as executed, not sanitized: `commands.sh`, `gate.py`, `hostcheck.py` (gate_v2 rule), `reservation.sh` + `reservation-check.sh` (marker and abort cleanup), `bundle.sh` (this assembly), `tracked-check.py`, `live.py` (+ `vscode-driver/`), `browser.spec.ts`, `playwright.config.ts`, `assemble.py`, `sanitize.py`, `s0-argv.json`, `p0-argv.json` |

## Parts and verdicts

| Part | Attempts (verdict from samples; exit) | Counted |
| --- | --- | --- |
| PA module (three consecutive valid runs) | 1 valid 0; 2 valid 0; 3 valid 0 | attempts 1, 2, 3 |
| R-1 Studio | **1 void** 1 (09:07:21–10:17:27Z: 206 samples above 8.0, max 48.35, external pytest; 849 passed, 1 failed — not counted); **2 void** 1 (10:19:08–11:26:44Z: 15 samples above 8.0, max 14.25, external pytest; 849 passed, 1 failed — not counted); 3 valid 1 | attempt 3 |
| R-1 platform | 1 valid 0 | attempt 1 |
| R-1 browser | 1 valid 0 | attempt 1 |
| Live L-01/L-16b, L-12, L-17 | 1 valid 0 | attempt 1 |
| Live L-07 (a, b), L-11h | 1 valid 0 | attempt 1 |

## Results of the counted attempts

| Part | Result | Files |
| --- | --- | --- |
| sanitizer self-test (incl. XML), reservation/abort check, `uv lock --check`, typecheck, build | 0, 0, 0, 0, 0 | `run/sanitize-self-test.txt`, `run/reservation-check.txt`, `run/*.log` |
| PA ×3 | **8/8 each**; `PA-RESULT` identical in the three runs and R-1 | `run/pa/attempt-*/` |
| R-1 Studio (attempt 3) | **849 passed, 1 failed, 0 skipped** | `run/studio/attempt-3/` |
| R-1 platform | **207 passed** (136 subtests) | `run/platform/attempt-1/` |
| R-1 browser (`hardware-verification.spec.ts` 13 — the formal panel, `developer-session.spec.ts` 9) | **22 passed** | `run/e2e/attempt-1/` |
| Live L-01/L-16b, L-12, L-17 | **all checks passed** | `run/live/attempt-1/live/` |
| Live L-07 (a, b), L-11h | **all checks passed**, incl. "GDB started with remotetimeout 30 before the connect" (the IDE's GDB command line) | `run/live-vscode/attempt-1/live-vscode/` |
| R-1 relays | 17 relays; the only violation is the X9R2-05 negative control's (on purpose); 3 foreign requests refused, none with a credential | `run/studio/attempt-3/relays/` |

The single Studio failure is the base's known A2-K5 (`test_preflight.py::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan`).
The probabilistic 024 baseline test (r3; its index checksum varies with the index's stat data, so the replaced last byte is
already `0x00` about once in 256) passed here; it stays a disclosed failure of r3 that the coordinator puts to the user. NS-22
median F5 latency 3.913 s (≤ 8 s). The new cases (`test_r4_x9r4_01_*` unit, native and configuration, `test_r4_x9r4_06_*`, the
VR4 e2e assertions) passed.

## Pause measurements → `PAUSE_QUALIFICATION`
Attempts 1–3 (08:40–09:07Z) are three consecutive valid runs with identical values, equal to R-1's: `P_base1 == P_base2 == 3`,
`P_halt 3`, `P_read 1`, PA-05 `time-driven`, PA-06 `qualified`, PA-07 `qualified`, PA-08 `unsupported` (0 entries in 400 steps),
PA-09 load completed. `PAUSE_QUALIFICATION` is unchanged. These runs used the transparent forwarder and GDB `remotetimeout` 30.

## Fixes and their predecessor checks (raw outputs, command and tree in each file)
- **Forwarder (X9R4-01, E-32 (1)):** `predecessor-checks/x9r4-01-transparency-unit-on-5ee4afdf.txt` (the byte-transparency test fails
  on the r3 forwarder); `x9r4-01-native-stall-with-gdb-default-timeout.txt` (the 6 s stall test fails with GDB's default 2 s:
  `<Timeout: 2 seconds>` and a rewritten `Z0`); `x9r4-01-remotetimeout-config-on-5ee4afdf.txt` (the configuration test fails on the
  r3 template and CLI). `latency/`: the GDB/MI request-response measurement behind the 30 s value (max 0.55 s quiet, 0.97 s under
  14 busy loops; `latency/summary.json`).
- **Gate (X9R4-02):** `hostcheck.py` = `gate_v2`; the samples carry `procs=` and `external=` records.
- **Abort (X9R4-03):** `predecessor-checks/x9r4-03-check-on-r3-reservation.txt` (the r3 trap leaves the stand-in's children running);
  `trials/abort-test.txt` and `trials/abort-test-run/` (a real SIGTERM to this run script during a PA attempt: the trap stopped
  bash, bwrap ×2, python ×2, renode, timeout and the sampler, no survivor, the marker was released, the host was quiet 4 s later).
- **XML (X9R4-04):** every XML/JSON/JSONL file of this bundle parses (assembly check, `bundle.sh`).
- **Completeness (X9R4-05):** `predecessor-checks/x9r4-05-staged-file-old-vs-new-check.txt` (the r3 check misses a staged-only file
  and misreads `./.hidden`); `../dx-t009-r4.tracked-check.txt` (r1, r2, r3 and this bundle at the bundle commit).
- **Doctor age rule (X9R4-06):** `test_r4_x9r4_06_*` decides the 2 s rule with an injected clock; the doctor test's young
  directory has an mtime one hour ahead (a test-only change; no predecessor run).
- **VR4-01…04 (DX-T008 r6):** `predecessor-checks/vr4-e2e-ui01-on-5ee4afdf.txt` (the updated UI-01 case fails on the r5 panel at its
  first new assertion, the visually hidden state source).

## Live procedures
As in r3 (`run/live/attempt-1/`, `run/live-vscode/attempt-1/`): L-01 oracle, L-16b, L-12, L-17; L-07 (a) F5 with the generated
configuration (GDB command line includes `-iex set remotetimeout 30`), first stop zero mailbox, `main`, Step Over, `IP_IRQHandler`
once, no `load`/`monitor reset`/`monitor halt`, no aperture read, `refusedMmioReads 0`, released; (b) failing build, no session;
L-11h kill, Renode gone ≤ 2 s, stale key directory removed by the relaunch, run unknown and counted, new session on the same
socket path. No PID is recorded.

## Screenshots (visual re-review)
`run/e2e/attempt-1/screenshots/` at 1024 and 1440 px (and the page at 1024): `debug-attached-refused-mmio-stop-enabled-*`,
`stop-notice-*`, `fenced-owner-stranded-run-*`; `run/live/attempt-1/live/screenshots/*-completed-runs-*` and the L-01 pages, with
the skip link hidden during captures. No dark variants.

## Acceptance (M1-DX) — this host, this candidate

| AC | Verdict | Basis |
| --- | --- | --- |
| DX-AC01 | PASS | FP-01…FP-03, IS-09, BD, CN, LA, DP-06, XS-07; L-01 |
| DX-AC02 | PASS | T3-1…T3-12, PH, RC-01, LA-01/03/11 |
| DX-AC03 | PASS | E-01…E-24, DP-01…DP-04, NS-09, NS-15, NS-16 |
| DX-AC04 | PASS | every listed case, the X5R2-01 relay case and the X9R2-05 control |
| DX-AC05 | PASS | UI-01…UI-05, UI-07…UI-11 (incl. X9-06, VR2–VR4 assertions), SCH-01, NS-01, LC-19, CL-33 |
| DX-AC06 | PASS | IT-01…IT-11 and the `remotetimeout` configuration test |
| DX-AC07 | PASS | NS-02; L-07 (a) and (b) |
| DX-AC08 | PASS | IS-01…IS-13 |
| DX-AC09 | **UNSUPPORTED** | PA-01…PA-03, PA-09 passed in three consecutive valid runs + R-1; `stepWithPendingIrq` unsupported (E-28 (6)); to the user in the DX acceptance request |
| DX-AC10 | PASS | MM-01…MM-10, PA-04, TT-1…TT-7, EV-01, the byte-transparency test |
| DX-AC11 | PASS | all listed cases, the 6 s stall case; L-11h |
| DX-AC12 | PASS | NS-09, NS-14, SW-1…SW-4; L-12 |
| DX-AC13 | PASS | DP-05, EV-04, FP-04, XS-01…XS-07 |
| DX-AC14 | PASS | EV-02, EV-03, EV-05, EV-06, UI-06, RR-08 |
| DX-AC16a | **FAIL** | one Studio failure, the base's A2-K5 (resolved only by the M2 rebase, DX-T010) |
| DX-AC16b | PASS | SC-03; L-16b |
| DX-AC16c | PASS | FR-01…FR-08, OW-01, LC-07, LC-16, CL-17, RR-01…RR-07, RR-09, RR-10, NS-22 (3.913 s) |
| DX-AC16d | NOT_RUN (expected) | Windows lane NOT_RUN (ADR-0069) |
| DX-AC16e | PENDING | independent review and the acceptance request still to come |
| DX-AC17 | PASS | RR-01…RR-08, EV-06; L-17 |
| DX-AC15 | not in M1-DX | DX-T010 (not started) |

## Survivors
No launcher, Renode, bwrap, GDB, VS Code or sign-in page remover remained (`run/survivors.txt`). `$XDG_RUNTIME_DIR/xverse-dx`: 0
entries before and after. The reservation marker was removed by the run's exit trap.

## History and interruptions
2026-12-01 (UTC). 07:55–08:14Z: the GDB/MI latency measurement (`latency/`, plain and under 14 busy loops). 08:14–08:36Z: trials on
the working tree that became the candidate and on the candidate (`trials/`: DX contract sanity 1 with one failure, IT-03 expecting
the old `debuggerArgs`, fixed; native stall and session cases; the e2e specs; DX contract sanity 2 on the candidate, 379 passed).
**Aborted counted run 1** (`aborted-run-1/`, 08:36:43–08:38:47Z): its reservation kill check failed in the normal case (a race in
the check itself, fixed); it was stopped, and the stop exposed that a SIGTERM to the run shell waited for the running command
substitution: the trap then stopped only the sampler, and the PA processes (arm-none-eabi-gdb, bwrap ×2, python ×3, renode,
timeout) were stopped by hand at 08:38:37–47Z (`aborted-run-1/ABORTED.txt`). Fixed: the parts run in the main shell with
interruptible waits; `trials/abort-test.txt` shows the fixed trap stopping a running PA attempt completely. This run:
08:40:30–12:46:53Z; two Studio attempts void (external load), repeated.

## Open items
- OI-T9R4-1 DX-AC16a: the base's A2-K5 until the M2 rebase (DX-T010); the probabilistic 024 baseline test of r3 (024 owner; to the
  user via the coordinator).
- OI-T9R4-2 DX-AC09 UNSUPPORTED (`stepWithPendingIrq`): to the user in the DX acceptance request.
- OI-T9R4-3 Residual (E-32 (1)): a stub stall longer than `remotetimeout` (30 s) behaves as plain GDB connected to Renode does.
- OI-T9R4-4 Reaper lock window (E-30 (4)): a concurrent session start of another launcher on the same key directory fails closed.
- OI-T9R4-5 The abort trap can be set for SIGINT/SIGHUP only when the run is not started with those signals ignored (a background
  `nohup` start ignores them); the run is stopped with SIGTERM.

## Files
`README.md`, `run/` (`results.json`, `parts.txt`, `gate-log.txt`, `host-samples.log`, `reservation-check.txt`, per part
`attempt-<n>/` with `verdict.json`), `predecessor-checks/`, `trials/`, `latency/`, `aborted-run-1/`, `procedures/`, `SHA256SUMS`;
`../dx-t009-r4.tracked-check.txt` next to the bundle.
