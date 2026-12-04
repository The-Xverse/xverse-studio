# DX-T009 evidence — integration QA (M1-DX)

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T009, `acceptance.md`. Status: **executed; M1-DX not
closable** (one BLOCKED case, R-1 not all-pass; see the table). Pending independent review (Astra/high) and the separate Terra
visual review (screenshots below). Decisions: erratum E-27. This run is also the evidence of DX-T005 r5, DX-T007 r3 and
DX-T008 r2 (`../dx-t005-r5/`, `../dx-t007-r3/`, `../dx-t008-r2/`).

## Candidate and run

| Item | Value |
| --- | --- |
| Studio candidate (final; clean before and after) | `65a41843d836b0afad8410d416181023398f317a` (`DEV:qualification.py` `PAUSE_QUALIFICATION` set from the measurements; parent `fac7e20c` holds DX-T005 r5, DX-T007 r3, DX-T008 r2) |
| Platform DX worktree HEAD (clean) | `9a2dd1132c8558f5292ee12ba6229c5c6f10d55a` (E-26) |
| Platform 024 worktree HEAD | `2b229f9f5…` (the accepted 024 M2 head, moved there by its owner; used read-only for `RTL_BUNDLE` = `m0-final` and `XVERSE_RTL_BUILD_DIR`) |
| Window (UTC) | 2026-11-30T01:45:12Z – 03:01:05Z (`run/`) |
| Host state | quiet before and after (`run/quiet-*.txt`, exit 0); `run/host-samples.log` 455 samples every 10 s, **0 busy** (no reservation, no process of another worktree); load1 2.29–17.45. Not overlapped. |
| Scripts | `procedures/commands.sh` (whole run), `hostcheck.py` (checks and sampler), `live.py` + `browser.spec.ts` + `playwright.config.ts` (live procedures), `assemble.py` (`run/results.json`), `sanitize.py` (placeholders; junit `hostname="HOST-REDACTED"`, every `junit.xml` parses), `s0-argv.json`/`p0-argv.json` (the 024 selections as in DX-T003) |

## Results

| Part | Result | Files |
| --- | --- | --- |
| `uv lock --check`, typecheck, build | 0, 0, 0 | `run/*.log`, `run/dist-SHA256SUMS` |
| R-1 Studio pytest (024 selection: 81 node IDs + five 024 M1 files; every DX Studio test file) | **839 passed, 2 failed, 0 skipped** | `run/studio-junit.xml`, `run/studio-pytest.log` |
| R-1 platform pytest (78 SDK node IDs + `m55-apb3/tests` + `virtual-hdk/tests`) | **207 passed, 0 failed, 0 skipped** (136 subtests) | `run/platform-junit.xml`, `run/platform-pytest.log` |
| R-1 browser (`hardware-verification.spec.ts`, `developer-session.spec.ts`) | **21 passed, 0 failed, 0 skipped** | `run/e2e.log`, `run/e2e-report.json` |
| Live procedures L-01/L-16b, L-12, L-17 | **all checks passed** | `run/live/*.json`, `run/live/steps.jsonl` |

The two Studio failures:
1. `tests/integration/test_preflight.py::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan` — the known
   failure of the Studio base, 024 amendment A-002 signature A2-K5 (extra key `observations`), also failing in DX-T003's step 0;
   DX changes no Studio code under `xverse_studio/`.
2. `tests/contract/test_dx_cli.py::test_r2_x5r2_01_cli_stop_retry_after_a_dropped_response_proves_a_new_connection` — one relayed
   request came from a client port the test relay had not recorded as proved (`{42132, 42148, 57662} ⊄ {42132, 42148}`).
   Supplementary re-runs on the same candidate (`rerun-x5r2-01/`, after a quiet check): **5 of 5 passed**. It passed in the
   four earlier full DX sessions. Intermittent; whether the CLI or the test relay's bookkeeping is at fault is not established
   (open item OI-T9-2).

The DX-T009 re-run list after the `PAUSE_QUALIFICATION` edit — NS-01, NS-09, UI-02, UI-03, EV-01, XS-06, XS-07 — is contained in
R-1 on the edited candidate and passed.

## Pause measurements (§8) → `PAUSE_QUALIFICATION`
`pause-measurements/run-1/` (01:18Z, candidate `fac7e20c`): PA-06, PA-08, PA-09 failed transiently (GDB "connection refused"
right after `ready`; "Invalid hex digit 79" during stepping; the next case then found the owner busy) — not used for the
classification. `run-2/` (01:25Z, same candidate): **8 of 8 passed**. R-1 (final candidate): PA 8 of 8 passed. All three runs
measured the same values: `P_base1 == P_base2 == 3`, `P_halt 3`, `P_read 1`, PA-05 `time-driven` (`P_delay 1`), PA-06
`qualified` (58 steps, `P_step 3`), PA-07 `qualified` (ISPR0 bit set, one handler hit), PA-08 `unsupported` (no handler entry in
400 steps; final words good), PA-09 load completed within the instruction. Set: `breakpointHalt`, `instructionStep`,
`pendingIrqHalt` = `qualified`; `stepWithPendingIrq` = `unsupported` (a stated limitation; the panel and
`GET /api/v1/dx/status` show it).

## Live procedures
- **L-01 (DX-AC01 b):** fresh R_F, `xverse-studio-dx` with the formal trio + dev flags + `--local-client`; no formal claims at
  launch; both formal cases through the browser (reference project, Apply, preflight, Start): poll-and-irq pass/pass/released
  `{0x600d600d,1,0x23456789,8}`, irq-disconnected fail/pass/released `{0xbad00008,0,1,6}` = the 024 oracle (`live/l01-*.png`).
- **L-16b (DX-AC16b):** after L-01 and one dev `kind=run` session on R_F: plain `xverse-studio` with the same formal options is
  usable, DX routes absent (GET 404, POST 404/405); the formal readiness under `xverse-studio` equals the one under the relaunched
  `xverse-studio-dx` and is fenced (`ownership blocked`, `RTL_OWNER_RECOVERY_REQUIRED`, E-27 (3)); back on `xverse-studio-dx`, the
  first launch's dev run projects from its own root (integrity valid) and the relaunch uses a new root.
- **L-12 (DX-AC12), with the L-07 workspace preparation:** scratch copy of `sample-workspace/` and `include/`; `xverse-dx ide-init
  --build-task "build firmware-v1" --elf build/firmware-v1.elf --write --merge-tasks` (tasks merged); `cmake --build build --target
  firmware-v1|v2` (the platform's own sample, no imported command) and `xverse-dx run --elf …` for each: distinct firmware
  digests, identical HDK identity, two runs, both `{0x600d600d,1,0x23456789,8}`, no build process under the launcher during
  the runs (descendant sampling every 0.2 s); both runs visible in Studio.
- **L-17 (DX-AC17):** the exact sequence (1)…(6) with `runtimeRoots.keep = 1`: all expected observations held
  (`live/l17.json`, prune plan/apply retained).
- **L-07 and L-11h: BLOCKED** (E-27 (1)): VS Code 1.147.0 runs headless (`vscode-probe/`: a probe extension executed in the
  extension host under `--ozone-platform=headless`), the pinned VSIX is cached (`vsix-sha256.txt` equals sources.md §4), but its
  four declared dependencies are not cached anywhere on this host (`vsix-dependencies.json`, `dependency-search.txt`) and no
  download is permitted, so Cortex-Debug cannot be installed in a fresh profile and F5 cannot be driven. Nothing was substituted.

## Acceptance (M1-DX) — this host, this candidate

| AC | Verdict | Basis |
| --- | --- | --- |
| DX-AC01 | PASS | FP-01…FP-03, IS-09, BD, CN, LA-02/04/05/06/10/12, DP-06, XS-07 in R-1; L-01 |
| DX-AC02 | PASS | T3-1…T3-12 (platform), PH, RC-01, LA-01/03/11 |
| DX-AC03 | PASS | E-01…E-24, DP-01…DP-04, NS-09, NS-15, NS-16 |
| DX-AC04 | **FAIL** | all listed cases passed except the intermittent X5R2-01 relay case of `test_dx_cli.py` (5/5 on re-run; OI-T9-2) |
| DX-AC05 | PASS | UI-01…UI-05, UI-07…UI-11 (e2e), SCH-01, NS-01, LC-19, CL-33 |
| DX-AC06 | PASS | IT-01…IT-11 |
| DX-AC07 | **BLOCKED** | NS-02 passed; L-07 blocked (Cortex-Debug dependencies not available offline) |
| DX-AC08 | PASS | IS-01…IS-13 |
| DX-AC09 | PASS | PA-01…PA-03, PA-09 passed; PA-05 `time-driven`; PA-06/PA-07 `qualified`, PA-08 `unsupported` (recorded limitation) |
| DX-AC10 | PASS | MM-01…MM-10, PA-04, TT-1…TT-7, EV-01 |
| DX-AC11 | PASS (tests) | all listed cases passed; the DX-T009 live procedure L-11h is BLOCKED (VS Code attachment), listed separately |
| DX-AC12 | PASS | NS-09, NS-14, SW-1…SW-4; L-12 |
| DX-AC13 | PASS | DP-05, EV-04, FP-04, XS-01…XS-07 |
| DX-AC14 | PASS | EV-02, EV-03, EV-05, EV-06, UI-06, RR-08 |
| DX-AC16a | **FAIL** | R-1: 2 Studio failures (A2-K5 known base failure; intermittent X5R2-01 case) |
| DX-AC16b | PASS | SC-03; L-16b |
| DX-AC16c | PASS | FR-01…FR-08, OW-01, LC-07, LC-16, CL-17, RR-01…RR-07, RR-09, RR-10, NS-22 (median F5 latency 3.90 s ≤ 8 s) |
| DX-AC16d | NOT_RUN (expected) | Windows lane recorded NOT_RUN (ADR-0069) |
| DX-AC16e | PENDING | evidence complete here; independent review and the acceptance request are still to come |
| DX-AC17 | PASS | RR-01…RR-08, EV-06; L-17 |
| DX-AC15 | not in M1-DX | DX-T010 (blocked on its start signal; not started) |

M1-DX is **not closable**: DX-AC07 BLOCKED, DX-AC04 and DX-AC16a FAIL, DX-AC16e pending.

## Screenshots for the visual review
`run/live/screenshots/`: `developer-panel-{1024,1440}-{light,dark}.png` and full pages; L-01 result pages `run/live/l01-*.png`.
Observations for the reviewer (not repaired here; DX-T009 may edit only the qualification constant): at 1024 px the
"Developer sessions" table overflows its column (the Selection column is clipped, run IDs are upper-cased by the table header
style, "stopped"/"complete" wrap mid-word); the runs table shows Studio's run cleanup `complete` while the projection shows
`released` (two vocabularies); the app has no dark theme (the dark screenshots equal the light ones).

## Survivors
No launcher, Renode, bwrap, GDB or sign-in page remover remained. `run/survivors.txt` counts 3 `dx-t009-temporary` processes:
the run's own script, sampler and probe at the moment of counting (none existed afterwards). `$XDG_RUNTIME_DIR/xverse-dx` held 0
entries before and 1 after: `w-ceda441a…` created at 01:54:37Z during the Studio pytest session (a killed session's key
directory, `owner.lock` free); removed after the run (OI-T9-3).

## History and interruptions
Before this run: the PA measurement runs above; two trials of the live procedures (01:28–01:35Z and 01:44Z; the first exposed
three checker defects in `live.py` — oracle comparison including IDs, the fence reason text, a consumed bootstrap token — fixed
before the second, which passed); a reservation by another workload (01:34:31Z–about 01:43Z) was waited for. The work was
stopped once earlier by an API rate limit (see the successor READMEs).

## Open items
- OI-T9-1 L-07/L-11h BLOCKED until the four Cortex-Debug dependency VSIX files are made available offline (user decision).
- OI-T9-2 intermittent `test_r2_x5r2_01_cli_stop_retry…` (1 failure in 6 runs today; never before).
- OI-T9-3 a killed session's key directory remains in `$XDG_RUNTIME_DIR/xverse-dx` until its key is reused (backend; extends X8R2-02).
- OI-T9-4 transient native failures in the first PA run (connection refused right after `ready`).
- OI-T9-5 R-1's A2-K5 base failure is resolved only by the M2 rebase (DX-T010).
- Visual observations above.

## Files
`README.md`, `run/` (all outputs and `results.json`), `pause-measurements/run-1/`, `run-2/`, `rerun-x5r2-01/`, `procedures/`,
`vscode-probe/`, `SHA256SUMS`.
