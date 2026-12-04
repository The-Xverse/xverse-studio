# DX-T008 successor r2 — repairs of review round 2 (evidence by DX-T009)

Status: **successor r2 implemented; pending focused re-review** (and the Terra visual review; screenshots in `../dx-t009/`).
Review input: `$VSDX_ROOT/evidence/reviews/dx-t008-review-round2.md` (0/0/6). Erratum E-26.

| Finding | Change (Studio `42d07801`) | Case |
| --- | --- | --- |
| X8R2-01 | the Stop notice bound to its session | "UI-05 a refused Stop is one request, …" (notice absent under another session) |
| X8R2-02 | the SIGKILL case removes its socket directory; DX-T009's survivors check counts `$XDG_RUNTIME_DIR/xverse-dx` entries | UI-09 case; `../dx-t009/` |
| X8R2-03 | test: one POST, refusal text, still running | "UI-05 a refused Stop is one request, …" |
| X8R2-04 | UI-11: exactly one remover, its exit, the page directory gone | UI-11 |
| X8R2-05 | persistent status region; Dismiss focuses Stop or the heading | UI-05 (heading focused after Dismiss) |
| X8R2-06 | E-24 corrected and `cli.md` §5 amended in E-26; file scope below | — |

**File scope (per commit, `git diff-tree --no-commit-id --name-only -r <commit>`):** `5eb9c0d3`, `6a28545b`, `42d07801`:
`apps/studio-web/src/…` only; `200e2f13`, `8fb5a96d`, `bb285387`, `9932f314`: `tests/e2e/developer-session.spec.ts`
(and `tests/contract/test_dx_ui_types.py` in `200e2f13`). No backend file is touched by a DX-T008 commit.

**Evidence.** No separate run (coordinator's decision): DX-T009's runs on the final candidate are the evidence. Targeted pre-run on
the uncommitted repairs (22:46Z; scratch only): `developer-session.spec.ts` 8 passed; `$XDG_RUNTIME_DIR/xverse-dx` held 10 entries
before and after (stale directories of earlier runs; removed afterwards when their `owner.lock` was free).

**Interruption.** The work was stopped once by an API rate limit (between the targeted pre-runs, 2026-11-29 evening, and
2026-11-30T01:15Z). On resumption no process of this work was running (no launcher, Playwright/Chromium, Renode, GDB or
sign-in page remover) and `$XDG_RUNTIME_DIR/xverse-dx` was empty; the pytest temporary roots of the pre-runs were removed.
