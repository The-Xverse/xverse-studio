# DX-T005 successor r5 — repairs of review round 5 (evidence by DX-T009)

Status: **successor r5 implemented; pending focused re-review.** Review input: `$VSDX_ROOT/evidence/reviews/dx-t005-review-round5.md`
(0/0/2; recorded there before this repair). Erratum E-26.

| Finding | Change (Studio commit) | Tests |
| --- | --- | --- |
| X5R5-01 | `288f9f5f`: the remover installs its handlers before reading stdin; without a name it removes its own directory found through its inherited directory descriptor; docstring states that the name is visible through the opener's argv and the protection rests on the 0700 directory and the ancestor rule | `test_r5_x5r5_01_remover_handles_signals_before_stdin_and_an_empty_name` (`0c40de57`) |
| X5R5-02 | tests only | `test_r5_x5r5_02_ancestor_branches_private_group_acl_and_runtime_fallback` (`0c40de57`) |

**Evidence.** By the coordinator's decision there is no separate run for this successor: DX-T009's full runs on the final
candidate (R-1 and the re-run list; `../dx-t009/`) are its evidence. A targeted pre-run on the uncommitted repairs
(22:41–22:46Z, after passing host checks; scratch only, not retained) passed the changed cases.

**Interruption.** The work was stopped once by an API rate limit (between the targeted pre-runs, 2026-11-29 evening, and
2026-11-30T01:15Z). On resumption no process of this work was running (no launcher, Playwright/Chromium, Renode, GDB or
sign-in page remover) and `$XDG_RUNTIME_DIR/xverse-dx` was empty; the pytest temporary roots of the pre-runs were removed.
