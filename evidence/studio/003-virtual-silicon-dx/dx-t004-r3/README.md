# DX-T004 successor r3 evidence — repairs of independent review round 2

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T004. Status: **successor r3 implemented;
pending focused re-review**. Review input: `dx-t004-review-round2.md` (0/1/7: X4R2-01 Major, X4R2-02…08 Nits).
Exploratory verification; not acceptance. One pytest session (shared with `../dx-t006-r1/`) ran every DX-T004 and
DX-T006 test file on the clean candidate; the files here are the same run's files.

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `d3ff1c84a32d8e1272e963b60a9ebe3ec098b105` |
| DX-T004 r3 commits | `827cd358` product repairs; `865c6cae` tests; `d3ff1c84` test stub adapted (after the second run) |
| Also in the candidate | DX-T006 r1 `3361f9e9`, `43c1cd52`, `e18af7bc` |
| Platform DX worktree HEAD at the run | `d6d62e38b` (erratum E-14 corrects E-6/E-7/E-8, adds seam CN-12) |
| Run window (UTC) | 2026-11-29T03:20:34Z – 04:01:18Z; tree clean before and after; surviving launchers: 0 |

## Repairs (finding → change → test)

| Finding | Change | Test |
| --- | --- | --- |
| X4R2-01 Major | a stop signal recorded after the pre-serve check is handed to uvicorn (`handle_exit` → `should_exit`) as soon as its handlers are installed | `test_r3_x4r2_01_*[SIGTERM,SIGHUP,SIGINT]`: signal injected inside `uvicorn.Config.__init__` (review probe P1); exit 0/0/130 without a second signal; fails on r2 (verified), passes on r3 |
| X4R2-02 | directory verified before minting; minted-but-unwritten session deleted | `test_r3_x4r2_02_*` |
| X4R2-03 | status has no slot (closed schema): stderr only, docstring corrected; `xverse-dx doctor` (DX-T005) warns on an overdue rotation | E-14 |
| X4R2-04 | `stop()` purges only this issuer's sessions; Ctrl+C after the close is inert; pre-serve exception ordering accepted in E-14 | `test_r3_x4r2_04_*` (2) |
| X4R2-05 | E-14: ≤ 2 s per read, ≤ 2 reads per readiness evaluation | `test_r3_x4r2_05_*` (counted reads; real exclusive-lock stall ≤ 2.5 s) |
| X4R2-06 | seam CN-12 (Studio `idempotency` table and encoding); pre-removal re-check refuses `PENDING_SESSION`, fails closed on an unreadable snapshot; crash window accepted (E-14) | CN-12, `test_r3_x4r2_06_*` |
| X4R2-07 | both `traceability.json` refreshed | records |
| X4R2-08 | autouse guard kills every process naming a test data root, also after the launcher exited, and fails the test; root cause of the observed orphans unknown (not reproduced since r2) | all LA cases |

## Results (exit 0; 335 passed, 0 failed, 0 skipped)
DX-T004 groups: LA 31 (incl. LA-11 of DX-T006), BD 4, CN 12, SC 12, SCH 6, RC 1, LC 24 (LC-16 600 s), PH 24,
E 24, FR 8, DP 11, FP 4 (FP-01: 274 formal tests passed, 0 skipped), plus 33 regression cases of successors
r1–r3 (9 new in r3: X4R2-01 ×3, X4R2-02, X4R2-04 ×2, X4R2-05, X4R2-06, CN-12 counted under CN). DX-T006 groups
in the same session: see `../dx-t006-r1/README.md`. History of the two failed runs: same file.

## Files
`README.md`, `commands.sh`, `results.json`, `tool-identity.json`, `junit.xml`, `pytest.log`, `uv-lock-check.log`,
`SHA256SUMS`. Supersedes `../dx-t004-r2/` (see its `SUPERSEDED.md`).
