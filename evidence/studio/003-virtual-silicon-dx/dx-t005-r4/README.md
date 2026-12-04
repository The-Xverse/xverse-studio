# DX-T005 successor r4 evidence — repairs of review round 4

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T005. Status: **successor r4 implemented; pending
focused re-review**. Review input: `$VSDX_ROOT/evidence/reviews/dx-t005-review-round4.md` (0/0/2; recorded there before this
repair). Exploratory verification of the exact candidate; not acceptance (all DX-AC remain NOT_RUN).

## Repairs (finding → change → test) — erratum E-25

| Finding | Change | Tests |
| --- | --- | --- |
| X5R4-01 | Studio `5355dc49`: a sign-in page base qualifies only when its path holds no symbolic link and every ancestor is owned by root or the user, not other-writable, group-writable only by the user's private group without an ACL, unless sticky; else the next base, none → `DX_SIGN_IN_UNAVAILABLE` naming the remedy. The remover gets the random directory name on stdin, not in its argv. | `test_r4_x5r4_01_sign_in_base_requires_ancestors_no_other_user_can_re_point` (private group, shared group, other-writable, sticky, symbolic link, no base); `test_r2_x5r2_04_page_survives_…` (directory name absent from the remover argv); UI-11 (the e2e finds its remover by the inherited directory descriptor) |
| X5R4-02 | records: full candidate SHA, erratum commits, `supersededEvidence` incl. `dx-t005-r3/` | records commit |
| (pre-run) | `f821e078`: test order of the sticky-ancestor case | the same test |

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
`README.md`, `commands.sh`, `hostcheck.py`, `assemble.py`, `sanitize.py`, `results.json`, `junit.xml`, `pytest.log`,
`tool-versions.txt`, `uv-lock-check.log`, `typecheck.log`, `build.log`, `dist-SHA256SUMS`, `developer-session-e2e.log`,
`developer-session-report.json`, `hardware-verification-e2e.log`, `hardware-verification-report.json`, `host-samples.log`,
`quiet-before.txt`, `quiet-after.txt`, `survivors.txt`, `studio-status.txt`, `studio-status-after.txt`, `*.exit`,
`studio-head.txt`, `platform-dx-head.txt`, `platform-024-head.txt`, `started.txt`, `finished.txt`, `SHA256SUMS`.
