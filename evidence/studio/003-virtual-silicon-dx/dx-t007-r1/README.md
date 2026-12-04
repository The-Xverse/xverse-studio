# DX-T007 successor r1 evidence — repairs of review round 1

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T007. Status: **successor r1 implemented; pending
focused re-review**. Review input: `$VSDX_ROOT/evidence/reviews/dx-t007-review-round1.md` (0/4/8: X7-01…X7-04 Major,
X7-05…X7-12 Nits; recorded there before this repair). Exploratory verification of the exact candidate; not acceptance. The
same run is the evidence of DX-T005 successor r3 (`../dx-t005-r3/`, identical shared artifacts).

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `a8191cf3` (full SHA in `studio-head.txt`) |
| Commits (this successor) | `cbbc31c4` CLI repairs (`SDX/cli/{ide,main,workspace}.py`); `a87da133` tests (`test_dx_cli.py`, `test_dx_ide_templates.py`); `a8191cf3` CL-32 expectation after the targeted pre-run |
| Also on the candidate | DX-T005 r3 `f961c350`; DX-T008 `5eb9c0d3`, `200e2f13` |
| Platform DX worktree HEAD at the run | `032006b1c`; erratum E-23 recorded afterwards |
| Run window (UTC) | 2026-11-29T14:40:03Z – 15:38:43Z; Studio tree clean before and after |

## Repairs (finding → change → test) — erratum E-23

| Finding | Change | Tests |
| --- | --- | --- |
| X7-01 (Major), X7-07, X7-10 | `ide-init`: every refusal before the project is created or anything written (substituted values with `{{`, `${` or non-UTF-8 → `DX_USAGE`; unsafe `.xverse-dx` → `DX_CONFIG_UNSAFE`; symlinked `.vscode` → `DX_WORKSPACE_INVALID`; tasks checks; socket path length in bytes; config schema limits → `DX_USAGE`); only the read-only status GET precedes it. `retarget` renders and refuses before creating a project or retargeting the HDK. | `test_r1_x7_01_…` (`{{` and `${` labels, 0755 `.xverse-dx`, symlinked `.vscode`, 1100-character and `${` toolchain directories: exit 2, workspace byte/mode/mtime-identical, Studio project list unchanged); `test_r1_x7_06_…` (surrogate path → `DX_USAGE`) |
| X7-02 (Major) | `config.json` (key, project, intended digests) is written before the `.vscode` files and reconciled afterwards, also after a failure (a digest is kept only while the file holds those bytes, else the previous one while it holds the previous bytes, else null); E-20 (8) corrected | `test_r1_x7_02_…` (injected failure of the `tasks.json` merge after `launch.json` was created: key/project recorded, `launch.json` owned, re-run reuses key and project and completes; injected failure of the `tasks.json` regeneration in `retarget --write` after `launch.json` was regenerated: new socket path and `launch.json` ownership recorded, `tasks.json` keeps its previous digest) |
| X7-03 (Major), X7-08, X7-09 | `retarget` reads the config inside the lock; a dry run creates no lock file and writes nothing; `ide-init` holds an existing lock and never creates one | `test_r1_x7_03_…` (relaunch on the same data root with the `/tmp` socket base: dry run leaves the whole workspace byte/mode/mtime-identical, creates no lock, changes no project revision; `--write` gives the unmodified `launch.json` the new `gdbTarget`, new bytes equal to the generator's, digest of the new bytes; a second dry run changes nothing) |
| X7-04 (Major) | evidence: the r0 quiet-host statement is withdrawn (below; `../dx-t007/SUPERSEDED.md`); this run samples load and foreign processes every 15 s into the retained `host-samples.log` | this bundle |
| X7-05 | doctor names the remedy (`ide-init` again, then `retarget --write`) for a missing `xverseDxPath` and a stale task command; tracked and stale findings reported together | `test_r1_x7_05_…` |
| X7-06 | IT renderer escapes like the generator (`ensure_ascii=False`); spaces/non-ASCII paths | `test_r1_x7_06_…`, IT-01/IT-04/IT-07 |
| X7-11 | E-20 wording corrected in E-23 (IT-06's ELF is the E-01 reference, not a deviation; CL-32 runs on the in-process app); IT-06 asserts the E-01 digest | IT-06 |
| X7-12 | `commands.sh` captures heads, tree state and exit codes; `assemble.py` (retained) derives `results.json`; junit `hostname` is `<HOST>` | this bundle |
| (pre-run) | CL-32 asserted r0's stale digest for a user-modified `launch.json`; with the reconciliation (E-20 (5)) it is null | CL-32 (`a8191cf3`) |

Not changed (recorded): E-20 (1) negative argv[0] path, (4) `.vscode` mode, (6) GDB fallback, (7) name shortening, (8)
`--new-project` ignored and `--irq-disconnected` have no dedicated case yet (X7-06 remainder; Nit).

## Withdrawn statement of DX-T007 r0 (review X7-04)
`../dx-t007/README.md` says "`stv-overlap.log` is empty: no STV-T010 pytest process ran during the window". That statement is
withdrawn: the empty file predates the run window and no retained command produced it, and an independent host monitor
recorded two external pytest processes (one with Renode at first) from 10:38Z to 10:46Z with load1 18–29, overlapping the
start of that run and its RR-01 failure. The quiet-host precondition is not shown for r0, the external processes are not
identified, and RR-01's cause is "under host load (not isolated; cause not established)". r0's files are unchanged
(hash-locked); `../dx-t007/SUPERSEDED.md` points here. In this run RR-01 passed (RR 13/13).

## Results (pytest exit 0; 424 passed, 0 failed, 0 skipped) — `results.json`, `junit.xml`
One pytest session on the clean candidate over every DX test file (DX-T004…DX-T008, FP-01's 274 formal tests included;
`test_dx_cli.py` 67, `test_dx_ide_templates.py` 12, `test_dx_ui_types.py` 4; LC-16 ×2 and CL-17 at 600 s each), then
`npm run build` (exit 0) and `tests/e2e/developer-session.spec.ts` (6 passed: UI-11 exercises the changed sign-in page).
`uv lock --check` exit 0. Survivors after the run (`survivors.txt`): 0 processes naming the Studio worktree or the run's
temporary root, 0 bwrap, 0 GDB, 0 sign-in page removers (`remover-count-before.txt` 0, `remover-count-after-pytest.txt` 0;
review X5R3-05). The pytest temporary root held read-only HDK copies that the script's `rm -rf` could not remove; it was
removed by hand after the run (`chmod -R u+w`), nothing else.

## Host state (retained sampler, review X7-04)
The quiet-host check passed at 14:40:03Z (`quiet-before.txt`). `host-samples.log` (15 s, 235 samples, 14:40:03Z–15:38:43Z):
**another workload reserved the host at 14:49:25Z** ("RV-AC22 fresh base browser classification (STV-T010)") and held the
reservation to the end of this run (`quiet-after.txt`); foreign studio-002/platform-024 processes were seen in 6 samples
(14:40:33Z two processes, 14:47:19Z and around 15:13Z one with Renode); load1 0.79–5.44. This run neither started under a
reservation nor paused; the overlap is recorded, not isolated. No case failed.

## Limitations
- Focused re-review pending. DX-AC06/DX-AC07 unchanged (DX-AC07 needs live VS Code in DX-T009).
- Logs sanitized (`sanitize.py`); junit `hostname` is `<HOST>`.

## Files
Same set as `../dx-t005-r3/` (shared run artifacts, byte-identical) plus this README; `SHA256SUMS`.
