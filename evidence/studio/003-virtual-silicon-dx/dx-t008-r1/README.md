# DX-T008 successor r1 evidence — Studio UI after review round 1

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T008. Status: **successor r1 implemented; pending
focused re-review** (and the Terra visual review). Review input: `$VSDX_ROOT/evidence/reviews/dx-t008-review-round1.md`
(0/2/6; recorded there before this repair). Exploratory verification of the exact candidate; not acceptance (DX-AC05 NOT_RUN).

## Done condition (all passed, none skipped)
`npm run typecheck` 0, `npm run build` 0, UI-10 4 passed (in the pytest session), `developer-session.spec.ts` 7 passed
(UI-01…UI-09, UI-11), UI-07 non-regression `hardware-verification.spec.ts` 13 passed. No backend file changed by DX-T008
(`git diff 200e2f13..9932f314 -- apps tests/e2e tests/contract/test_dx_ui_types.py` touches only DX-T008 files).

## Repairs (finding → change → test) — erratum E-24

| Finding | Change | Case (exact titles in `developer-session-report.json`) |
| --- | --- | --- |
| X8-01 (Major) | `6a28545b`: the Stop notice persists across the post-Stop refresh, is cleared only by another selection or Dismiss, and takes focus | "UI-01 UI-04 UI-06 UI-05 a live debug session: …": after Enter on Stop the `role=status` text "Stop requested. …" is visible and focused, still visible after `stopped`/`released`, then dismissed |
| X8-02 (Major) | `8fb5a96d`: UI-01 opens **exactly the link printed by `xverse-dx studio` during the live debug session** (`project=` and `run=` asserted); the completed-run case opens the printed **project-only** link (no `run=` after a completed `run`, the CLI's handle-based contract behaviour; CLI unchanged) and selects the run in the panel | "UI-02 UI-03 UI-09 a completed run session: opened by the exact link printed by xverse-dx studio (project only) …"; "UI-01 UI-04 UI-06 UI-05 a live debug session: the exact link printed by xverse-dx studio (project and run) …" |
| X8-03 | Stop only in `preparing`/`ready`/`running`; one re-read, at most one command; accurate refusal text | "UI-05 a Stop pressed on a stale view sends no request and says so" (stale projection injected; the CLI stops the session; the panel's Stop says "The session is <state>; no stop request was sent." and no command is posted) |
| X8-04 | test | "UI-08 …": a valid saved project stays closed on an invalid link (and opens without one) |
| X8-05 | test (fault injection) | UI-04: GDB attached without memory regions reads the APB3 aperture → `refusedMmioReads` ≥ 1, equal to `xverse-dx status`; "UI-09 a stranded run and a fenced developer owner …": launcher SIGKILL during a debug session and relaunch → `strandedRuns` 1, the stranded run `unknown` with Stop disabled, plus the fenced owner and remedy |
| X8-06 | `bb285387`: UI-11 stops only the remover whose inherited directory descriptor names its own page directory | UI-11 |
| X8-07 | badge `role="note"` named by its visible text; selection button names start with their visible text; focus to the Stop notice | UI-02, UI-05 |
| X8-08 | `SHA256SUMS` covers `dist-SHA256SUMS` | this bundle |

## Shared run (one combined evidence run; byte-identical artifacts in `../dx-t005-r4/`, `../dx-t007-r2/`, `../dx-t008-r1/`)

| Item | Value |
| --- | --- |
| Studio candidate (clean tree before and after; `studio-status*.txt` empty) | `9932f3147fbe12059fe765e2327cbfb204c625da` |
| Platform DX worktree HEAD at the run | `01848a61f9296dadbbad3fa24f6d1ff02a2ce104` (E-24); E-25 recorded afterwards |
| Platform 024 worktree HEAD at the run | `30e4a218fc808d24e86ea6d8283218ae7c1b8353` |
| Run window (UTC) | 2026-11-29T16:32:06Z – 17:35:45Z |
| Steps and exits | `uv lock --check` 0, `npm run typecheck` 0, `npm run build` 0 (`dist-SHA256SUMS`), whole DX pytest session 0, `developer-session.spec.ts` 0, `hardware-verification.spec.ts` 0 |
| pytest (every DX test file, FP-01's formal tests and UI-10 included; LC-16 ×2 and CL-17 at 600 s) | **430 passed, 0 failed, 0 skipped** (`test_dx_cli.py` 73 incl. X5-R4 1, X7-R1 5, X7-R2 5; `test_dx_ide_templates.py` 12; `test_dx_ui_types.py` 4) |
| `developer-session.spec.ts` | **7 passed, 0 failed, 0 skipped** |
| `hardware-verification.spec.ts` (UI-07 non-regression, unchanged file) | **13 passed, 0 failed, 0 skipped** |
| Survivors (`survivors.txt`) | 0 processes naming the worktree or the temporary root, 0 bwrap, 0 GDB, 0 sign-in page removers |

**Host state (`host-samples.log`, `hostcheck.py`):** quiet before (`quiet-before.txt`, exit 0) and after (`quiet-after.txt`,
exit 0); 382 samples every 10 s, **0 busy samples**: no `HOST-RESERVED` (no `reservation-*.txt` was written) and no process
of another worktree under the DX root (pytest, node, playwright, chromium, Renode, xverse-studio; processes of this run and
of this worktree excluded); load1 1.45–12.65. The run is **not overlapped**. `commands.sh` runs every step, `assemble.py`
derives `results.json`, and `commands.sh` invokes `sanitize.py` (`<VSDX_ROOT>`, `<HOME>`, `<XDG_RUNTIME_DIR>`, `<HOST>`,
`<USER>`; junit `hostname` = `<HOST>`). `SHA256SUMS` covers every file of the bundle except itself (`dist-SHA256SUMS` and
this README included; review X8-08); it was regenerated after the README was added.

**History (not passing evidence).** Pre-runs on the committed successor tree after passing host checks (16:23–16:27Z):
the `test_dx_cli.py` selection failed 3 cases (sticky-ancestor test order, in-process signal deferral, the data-directory
stimulus; repaired in `f821e078`), then 21 passed; `developer-session.spec.ts` failed once (the stale-view case expected
`ready` while the session was `running`; repaired in `9932f314`), then 7 passed. A first combined run started at 16:28:10Z
was aborted after four minutes: its sampler counted this run's own launcher (arguments naming the platform DX worktree and
`--dx-renode-root`) as a foreign process; `hostcheck.py` was corrected (program name, descendant and worktree exclusion)
and the run restarted. Waits for other workloads' reservations were polled (from 16:00Z to 16:23Z before these runs).

## Files
Same set as `../dx-t005-r4/` (byte-identical shared artifacts) plus this README; `SHA256SUMS`.
