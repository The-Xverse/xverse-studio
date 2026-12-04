# DX-T005 successor r3 evidence — repairs of review round 3

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T005. Status: **successor r3 implemented; pending
focused re-review**. Review input: `$VSDX_ROOT/evidence/reviews/dx-t005-review-round3.md` (0/1/4: X5R3-01 Major, X5R3-02…05
Nits; findings recorded there before this repair). Exploratory verification of the exact candidate; not acceptance (all DX-AC
remain NOT_RUN). The same run is the evidence of DX-T007 successor r1 (`../dx-t007-r1/`, identical shared artifacts).

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `a8191cf3` (full SHA in `studio-head.txt`) |
| Commits (this successor) | `f961c350` CLI repairs and tests X5R3-01…04 (`SDX/cli/main.py`, `SDX/cli/workspace.py`, `tests/contract/test_dx_cli.py`) |
| Also on the candidate | DX-T007 r1 `cbbc31c4`, `a87da133`, `a8191cf3`; DX-T008 `5eb9c0d3`, `200e2f13` (records `1144297e`) |
| Platform DX worktree HEAD at the run | `032006b1c` (E-21); this successor's erratum E-22 is recorded afterwards |
| Platform 024 worktree HEAD at the run | `97063d5f` |
| Run window (UTC) | 2026-11-29T14:40:03Z – 15:38:43Z; Studio tree clean before and after |

## Repairs (finding → change → test) — erratum E-22

| Finding | Change | Tests |
| --- | --- | --- |
| X5R3-01 (Major) | `status`/`diff` with `--ignore-submodules=dirty` (a moved gitlink is reported; git never enters a submodule); whenever `git ls-files --stage` lists a gitlink the claim is `dirty: true` with the stderr warning "…submodules whose contents were not inspected…"; an unlistable index gives `dirty`/`dirtyDiffDigest` null. Never `dirty: false` unless verified. The r2 assertion `dirty is False` for a dirty submodule is corrected. | `test_r2_x5r2_06_…` (2a) unchanged superproject with a submodule → dirty, warning, digest of the empty diff; (2b) modified file inside the submodule (its own filter driver never runs) → dirty; (2c) moved submodule commit → ` M sub`, dirty, digest ≠ empty-diff digest; (2d) unlistable index → null facts |
| X5R3-02 | gdb probe: a group-writable component carrying a POSIX access ACL is untrusted (unreadable attribute fails closed); the NSS-enumeration residual is recorded (best effort; the probe only warns) | `test_r2_x5r2_03_gdb_trust_rules` (ACL on a 0775 private-group directory → refused with the ACL reason; without group write → trusted; real file → no ACL; EIO → fails closed) |
| X5R3-03 | tests only | remover argv and environment searched for the raw token and the URL; the linked-worktree case relabelled a non-regression check |
| X5R3-04 | the opened sign-in base is `fstat`-checked again (private runtime rule or sticky/private rule) and must still be named by the base path after the page is created; else `DX_SIGN_IN_UNAVAILABLE`, nothing left | `test_r2_x5r2_04_opener_argv_and_page_base_selection` (base swapped for a 0777 directory between check and open → refused, nothing created) |
| X5R3-05 | evidence: remover counts and survivors are retained files under `SHA256SUMS` | `remover-count-*.txt`, `survivors.txt` |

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

## History (not passing evidence)
Targeted pre-runs on the committed successor before this run (14:38–14:40Z, after a passing quiet-host check): CL-32 failed
once because it asserted DX-T007 r0's kept stale digest (repaired in `a8191cf3`, see `../dx-t007-r1/`); then the selected
r2/r3/r1/CL cases 13 passed and `test_dx_ide_templates.py` 12 passed. Before that the host was reserved by other workloads
(12:03–13:34Z and 13:35–14:38Z); every start was preceded by the quiet-host check and the waits were polled every 3 min.

## Limitations
- Focused re-review pending. Static NSS/ACL behaviour (X5R3-02) is covered by substituted lookups, not by a directory service.
- Logs sanitized (`sanitize.py`: `<VSDX_ROOT>`, `<HOME>`, `<XDG_RUNTIME_DIR>`, `<HOST>`, `<USER>`); junit `hostname` is `<HOST>`.

## Files
`README.md`, `commands.sh`, `quiet.sh`, `sampler.sh`, `assemble.py`, `sanitize.py`, `results.json`, `junit.xml`, `pytest.log`,
`tool-versions.txt`, `uv-lock-check.log`, `build.log`, `developer-session-e2e.log`, `developer-session-report.json`,
`host-samples.log`, `quiet-before.txt`, `quiet-after.txt`, `survivors.txt`, `remover-count-before.txt`,
`remover-count-after-pytest.txt`, `*.exit`, `studio-head.txt`, `platform-dx-head.txt`, `platform-024-head.txt`, `started.txt`,
`finished.txt`, `SHA256SUMS`.
