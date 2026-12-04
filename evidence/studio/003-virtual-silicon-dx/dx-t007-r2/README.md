# DX-T007 successor r2 evidence — repairs of review round 2

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T007. Status: **successor r2 implemented; pending
focused re-review**. Review input: `$VSDX_ROOT/evidence/reviews/dx-t007-review-round2.md` (0/0/6; recorded there before this
repair). Exploratory verification of the exact candidate; not acceptance.

## Repairs (finding → change → test) — erratum E-25

| Finding | Change | Tests |
| --- | --- | --- |
| X7R2-01 | Studio `2cca210d`, `f821e078`: SIGHUP cancels like SIGINT/SIGTERM; the IDE write section (journal `.xverse-dx/ide-pending.json`, `config.json`, `.vscode` files, reconciliation, journal removal) defers the three signals (recorded by the handler, raised after the section); a SIGKILL inside leaves the journal, recovered by the next `ide-init`/`retarget --write` (planned in a dry run) and reported by `doctor`. E-23's guarantee is restated in E-25 with the residual (a partially written file is treated as user-modified). | `test_r2_x7r2_01_stop_signals_are_deferred_across_the_write_section`, `test_r2_x7r2_01_a_retarget_killed_inside_its_write_section_is_recovered` (real SIGKILL of a CLI process inside the section) |
| X7R2-02 | provisional `config.json` (key, `pending-project`, kept digests) before the project is created; other commands refuse it with the remedy; `doctor` fails `workspace`; a re-run reuses key and project | `test_r2_x7r2_02_an_interrupted_ide_init_reuses_its_key_and_project` (Studio created the project, the CLI was interrupted) |
| X7R2-03 | `retarget` plans every digest with the reconciliation rule (dry run and `--write` agree) | `test_r2_x7r2_03_retarget_reports_the_reconciled_config_change` |
| X7R2-04 | `retarget` checks `.xverse-dx`/`config.json` before the lock (missing → `DX_CONFIG_MISSING`, symlink → `DX_CONFIG_UNSAFE`, nothing created) and the planned config (limits, UTF-8) before any Studio change; `ide-init` checks UTF-8 of every config value | `test_r2_x7r2_04_retarget_checks_the_workspace_before_the_lock_and_limits_before_studio` |
| X7R2-05 | evidence: corrected statements in this bundle; 10 s sampler with reservation capture and all other worktrees' processes; tree-status files retained; `sanitize.py` invoked by `commands.sh` | this bundle |
| X7R2-06 | records: `supersededEvidence` (`dx-t007/`, `dx-t007-r1/`), full candidate SHA, erratum commits; X7-06 remainder completed (below) | records commit |

**Corrections to `../dx-t007-r1/README.md` and `../dx-t005-r3/README.md` (X7R2-05; those files stay unchanged):** foreign
processes were seen in **5** samples, not 6; the reservation time (14:49:25Z) and purpose were read from the reservation
file, which was not retained (the retained sampler brackets the start between 14:49:19Z and 14:49:34Z); that sampler counted
only studio-002/platform-024 processes; the pre-runs at 14:39:42Z and 14:39:57Z ran on the uncommitted CL-32 fix.

**X7-06 remainder (no dedicated case yet; Nits):** E-20 (1) negative argv[0] path; (3) `--merge-tasks` without `--write` writes
nothing in `.vscode`, and a strict-JSON `tasks.json` of another shape; (4) `.vscode` file mode; (6) GDB fallback /
`DX_GDB_NOT_FOUND`; (7) project-name shortening; (8) `--new-project` ignored; `--irq-disconnected`; a symbolic-link
`.vscode/launch.json` file; `doctor` with tracked and stale findings together.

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
