# DX-T006 successor r1 evidence — repairs of independent review round 1

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T006. Status: **successor r1 implemented;
pending focused re-review**. Review input: `dx-t006-review-round1.md` (0/1/9: X6-01 Major, X6-02…X6-10 Nits).
Exploratory verification of the exact candidate below; not acceptance (all DX-AC remain NOT_RUN until DX-T009).
The same pytest session also carries the DX-T004 successor r3 evidence (`../dx-t004-r3/`).

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `d3ff1c84a32d8e1272e963b60a9ebe3ec098b105` |
| DX-T006 r1 commits | `3361f9e9` runtime repairs; `43c1cd52` tests; `e18af7bc` deferred attach-counter flush (after the first run) |
| DX-T004 r3 commits in the candidate | `827cd358`, `865c6cae`, `d3ff1c84` (see `../dx-t004-r3/`) |
| Platform DX worktree HEAD at the run | `d6d62e38b` (errata E-14, E-15; allowlist: `test_dx_preparation.py` names DX-T006) |
| Run window (UTC) | 2026-11-29T03:20:34Z – 04:01:18Z; tree clean before and after; surviving launchers: 0 |

## Repairs (finding → change → test)

| Finding | Change | Test |
| --- | --- | --- |
| X6-01 Major | allowlist amendment and erratum E-15 restating DP-03/FR-04; the dispatch-refusal projection assertion is restored with the owner installed | `test_dp03_dispatch_refusal_projects_failed_and_not_acquired[admission,owner]` |
| X6-02 | D4/D5/D6 and the 10 s owner-close bound recorded as erratum E-15 (bound kept: 5 s cleanup budget + ≤ 5 s task settle, inside `dx_close`'s 15 s) | records |
| X6-03 | `qL` recorded (E-15); NS-02 asserts the denied families of a real GDB 15.2 session equal `{qL}` | NS-02 |
| X6-04 | ledger write failure at `record_attempt` refuses before the SDK and fences | `test_r1_x6_04_*` |
| X6-05 | memory rule `!= "allow"`; rendering refuses other values | `test_r1_x6_05_*` |
| X6-06 | post-`flock` inode re-check (`SESSION_PATH_REPLACED`) | `test_r1_x6_06_*` |
| X6-07 | resolved-path staging check | `test_r1_x6_07_*` |
| X6-08 | counter-only `attach.json` re-publication ≤ 1 per 50 ms with a one-shot flush; counters saturate at 1 000 000 | MM-04 (waits ≤ 2 s for the live count), MM/PA/NS natively |
| X6-09 | offline modes: exit 4 `DX_PRUNE_FAILED`/`DX_SETTLE_FAILED` instead of a traceback; symlinked leftover unlinked, never followed; unreadable `pruned-roots.json` refuses the apply and is kept | `test_r1_x6_09_*` (2) |
| X6-10 | manifest and `run-finalized` artifact sets must be equal over the fixed member names | `test_r1_x6_10_*`, EV natively |

## Commands
`commands.sh` (sanitized): `uv lock --check --offline` (exit 0), then one pytest session over every DX-T004 and
DX-T006 test file (both successors change shared files), `DX_LC16_SECONDS=600`, `PYTHONDONTWRITEBYTECODE=1`,
`--junitxml`. Afterwards a process scan found no surviving launcher.

## Results (exit 0; 335 passed, 0 failed, 0 skipped) — `results.json`, `junit.xml`
Groups (test functions incl. parameters): OW 24, RR 13, TT 7, MM 36 (MM-06…09 CPython 31, MM-01…05/10 native 5),
NS 24, IS 13, PA 8, EV 6, XS 7, FP 4 (FP-01 formal selection 274 passed, 0 skipped; FP-03 native), FR 8, LA 31,
LC 24 (LC-16 600 s: 10 928 requests, 284 re-reads), BD 4, CN 12, SC 12, SCH 6, RC 1, PH 24, E 24, DP 11,
regression cases of successors r1–r3 33, other 3. New in DX-T006 r1: 9 cases (DP-03 ×2, X6-04, X6-05, X6-06,
X6-07, X6-09 ×2, X6-10) plus the strengthened NS-02 and MM-04.
Native: every NS, IS, PA, MM-01…05/10, EV, RR-01/08, XS, FP-03, FR-07, DP-03 (session) and FR-04 case runs real
Renode 1.17.0 + Verilator sessions in the owned `bwrap → bwrap → renode` sandbox with real GDB 15.2.

## History (not passing evidence)
1. First run on `43c1cd52`: MM-04 failed (the rate-limited counter was published only by a later packet), run
   aborted at 39 %; repaired in `e18af7bc` (one-shot flush; MM-04 tolerates the bounded lag).
2. Second run on `e18af7bc`: 334 passed, 1 failed (`test_r2_x407_*` stub did not accept the new admission-ID
   argument of the X4R2-06 re-check); repaired in `d3ff1c84`.
3. Third run on `d3ff1c84`: this evidence.

## Limitations
- Focused re-review pending; `PAUSE_QUALIFICATION` unchanged (DX-T009 decides).
- X6-08: live counters lag by ≤ 50 ms plus the owner's marker poll; final counters come from the detach publish.
- Logs sanitized (paths, user name); run and launcher IDs are random.

## Files
`README.md`, `commands.sh`, `results.json`, `tool-identity.json`, `junit.xml`, `pytest.log`, `uv-lock-check.log`,
`SHA256SUMS`. Supersedes `../dx-t006/` (see its `SUPERSEDED.md`).
