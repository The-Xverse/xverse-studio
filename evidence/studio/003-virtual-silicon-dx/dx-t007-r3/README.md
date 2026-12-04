# DX-T007 successor r3 — repairs of review round 3 (evidence by DX-T009)

Status: **successor r3 implemented; pending focused re-review.** Review input: `$VSDX_ROOT/evidence/reviews/dx-t007-review-round3.md`
(0/1/6; recorded there before this repair). Erratum E-26.

| Finding | Change (Studio `8e528c6e`) | Tests (`0c40de57`) |
| --- | --- | --- |
| X7R3-01 (Major) | `ide-init` plans every refusal read-only first, including the `--project` lookup; nothing written on a refusal | `test_r3_x7r3_01_ide_init_with_an_unknown_project_writes_nothing` |
| X7R3-02 | stop signals re-delivered after the section on success and failure; per-invocation reset; single delivery in the end-of-section race | `test_r3_x7r3_02_…` |
| X7R3-03 | `doctor` reports an unsafe journal; the refusal names the remedy; docstring aligned | `test_r3_x7r3_03_…` |
| X7R3-04 | directory `fsync` after renames/creates/journal removal; `doctor` reports `*.tmp-*`; guarantee worded in E-26 | `test_r3_x7r3_04_…` |
| X7R3-05 | `retarget` compares with the on-disk config before recovery | `test_r3_x7r3_05_…` (also recovery through `ide-init`) |
| X7R3-06 | `ide-init` takes the workspace lock (creating the file) after the refusals, re-reads and re-plans inside | `test_r3_x7r3_06_…` (two concurrent first runs: one key, one project); X7-03 updated |
| X7R3-07 | evidence notes and placeholder (E-26); DX-T009's bundle uses `HOST-REDACTED` and checks that `junit.xml` parses | `../dx-t009/` |

**Evidence.** No separate run (coordinator's decision): DX-T009's full runs on the final candidate are the evidence. The targeted
pre-run on the uncommitted repairs (22:41–22:46Z; scratch only) first failed 3 cases (the X7-03 lock assertion, the concurrent
case's data-root argument and build label, the recovery case's build label), all test-side, then passed (29 + 12 IT).

**Interruption.** The work was stopped once by an API rate limit (between the targeted pre-runs, 2026-11-29 evening, and
2026-11-30T01:15Z). On resumption no process of this work was running (no launcher, Playwright/Chromium, Renode, GDB or
sign-in page remover) and `$XDG_RUNTIME_DIR/xverse-dx` was empty; the pytest temporary roots of the pre-runs were removed.
