# DX-T004 successor r2 evidence — review round 1 repairs (launcher close/signals, fail-closed store reads)

Supersedes [`../dx-t004-r1/`](../dx-t004-r1/README.md). Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md`
§ DX-T004. Status: **successor r2 implemented; pending focused re-review** of the repairs. Exploratory verification
of the exact candidate below; not acceptance (all DX-AC remain NOT_RUN until DX-T009).

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `3b3dcbac40c019473efbf010ea480d57937eda22` |
| r2 commits | `3c992fc6` product repairs; `3b3dcbac` tests |
| Review input (recorded before the repair) | `$VSDX_ROOT/evidence/reviews/dx-t004-review-round1.md` (0 Blocker / 3 Major / 8 Nit) and `dx-t004-orphan-launchers-observation.md` |
| Platform DX worktree HEAD at the run | `bd3f9b63d` (errata E-4..E-8 recorded afterwards in a records-only commit) |
| Platform 024 worktree HEAD (bundles) | `9f5117db5` (bundle bytes unchanged: `rtlBundleManifestSha256` in `tool-identity.json`) |
| HDK (`DX_HDK`) | reviewed DX-T003 r3 HDK, manifest `sha256:08262d0a…8eb6` |
| Run window (UTC) | 2026-11-28T22:13:17Z – 22:28:56Z; tree clean before and after; no surviving launcher |

## Repairs (finding → change → verifying cases)

| Finding | Change | Cases |
| --- | --- | --- |
| X4-01 (Major) | `dx_close` idempotent, also called from `main`'s outermost `finally`; releases the dev runtime-root lock | `test_r2_x401_*` (EIO on Studio stdout, exception in `install_dx`, SIGTERM/SIGHUP/SIGINT before serving) |
| X4-02 (Major) | handlers installed first and record-only outside serving; replay into uvicorn while it installs its handlers; all signals deferred during `dx_close`; third Ctrl+C abandons | `test_r2_x402_*` (each signal during a slow owner close; third Ctrl+C), LA-07/08/09 |
| X4-03 (Major) | `ro_records` raises `StoreReadError` (2 s busy timeout); readiness blocked `RTL_DEV_INSTALLATION_UNAVAILABLE`/`STORE_READ_FAILED`; status/inputs/projection 503 `DX_STORE_UNAVAILABLE` | `test_r2_x403_*` |
| X4-04 | write-ahead issued list; temporaries removed at start/stop | `test_r2_x404_*`, LC-09/10 |
| X4-05 | containment check before any mkdir; 0700 chain; rotation refuses a non-private directory | `test_r2_x405_*`, LC-13/18 |
| X4-06 | admission I/O outside Studio's write transaction; inbox unlink after commit | `test_r2_x406_*`, E-01..E-24, FR-08 |
| X4-07 | one maintenance lock over admission and apply; per-digest re-check before removal; final outcomes stored for replay | `test_r2_x407_*`, FR-06 |
| X4-08 | rotation loop survives any failure; status restarts a dead rotation thread | `test_r2_x408_*` |
| X4-09 | SC-03/LC-19 deviations recorded as platform errata E-4/E-5; LA-09 re-run with a dev stream by DX-T006 | — |
| X4-10 | not repaired in code: `xverse-dx` stays a console script whose module arrives with DX-T005 (limitation; no delivery between DX-T004 and DX-T005) | — |
| X4-11 | `require_dev` dependency before body validation; in-process handlers restored; dead code removed | `test_r2_x411_*`, `test_r2_x401_signal_before_serving*` |
| LA-09 orphan | autouse guard kills and fails on any surviving launcher; LA-09 asserts the process tree is gone | LA-09, all LA |

Errata recorded in platform `sources.md` §8: E-4 (SC-03), E-5 (LC-19), E-6 (credential write-ahead and directory
rules), E-7 (store-read failure semantics), E-8 (launcher signals and `dx_close`).

## Commands
`commands.sh` (sanitized run script): `uv lock --check --offline` (exit 0) and the full DX-T004 done-condition set
plus the r2 cases, `DX_LC16_SECONDS=600` (contract duration), `PYTHONDONTWRITEBYTECODE=1`.

## Results (exit 0; none skipped) — `results.json`

| Group | Cases | Passed | Failed | Skipped |
| --- | --- | --- | --- | --- |
| LA (LA-01…10, 12, 13 + r2 X4-01/X4-02) | 29 | 29 | 0 | 0 |
| BD | 4 | 4 | 0 | 0 |
| CN | 11 | 11 | 0 | 0 |
| SC | 12 | 12 | 0 | 0 |
| SCH | 6 | 6 | 0 | 0 |
| RC | 1 | 1 | 0 | 0 |
| LC (LC-01…14, 16…25 + r2 X4-04/05/08) | 28 | 28 | 0 | 0 |
| PH | 24 | 24 | 0 | 0 |
| E | 24 | 24 | 0 | 0 |
| FR (FR-01…06, 08 + r2 X4-06/07) | 10 | 10 | 0 | 0 |
| DP (DP-01…07 + r2 X4-03/X4-11) | 11 | 11 | 0 | 0 |
| FP (FP-01, 02, 04) | 3 | 3 | 0 | 0 |
| **Total** | **163** | **163** | **0** | **0** |

## Decisions (autonomous)
1. Store-read failure on status answers 503 rather than a guessed `strandedRuns` (the `dxStatus` schema has no null).
2. A console invocation keeps stop signals ignored after a signal-driven exit (a late press cannot change the exit
   status); an in-process `main(argv)` restores the previous handlers.
3. Signals delivered while `dx_close` runs never change the exit status; only the third Ctrl+C overall abandons.

## Limitations
- `xverse-dx` (DX-T005) still absent (X4-10). No dev owner in this candidate (DX-T006 follows).
- Signal-window tests are in-process (signals sent to the test process while the launcher's handlers are installed);
  real-terminal hang-up is covered by DX-T006 NS-24.

## Files
`README.md`, `commands.sh`, `results.json`, `tool-identity.json`, `junit.xml`, `pytest.log`, `uv-lock-check.log`
(sanitized), `SHA256SUMS`.
