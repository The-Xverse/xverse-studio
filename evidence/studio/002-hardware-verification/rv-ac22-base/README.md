# RV-AC22 fresh base classification of the 10 browser failures, and the isolation audit

**Task:** STV-T010, closure review round 3 (T10R3-01) and the orchestrator's isolation alert. **Gate:** A-002 errata
E1, E2 and E2a, including the E2a isolation correction. All are pending user acceptance.
**State:** classification evidence only. It accepts nothing.

**Result:** on a fresh Studio base `00569aa` with **its own** environment, the six-file Linux browser selection gives
**67 passed and 10 failed**. The 10 failures are **identical, by test ID (file, line, title), to the 10 failures on
the exact pair** (`../rv-ac22-browser/set2/`; `comparison.json`: `sameFailedSet: true`, no ID on only one side).

## Base environment (no sharing with the candidate)

| Item | Value |
| --- | --- |
| Worktree | detached worktree of Studio `00569aaef5bf5a52de5199cd6ffa947656af7989` under the build area's `worktrees/` (no branch). Clean before and after (`attempt*/set*/run/base-git-*.txt`). Removed afterwards. |
| Python | `uv sync --frozen --offline` from the base's own `uv.lock`, with the per-command `file://` rewrite for the SDK pin (`env/base-uv-sync.log`). Installed SDK commit `7e6f91e385f836f0f0e944b8c830aee930f5c771` (the base pin). Studio imported from the base worktree (`run/base-import-identity.txt`). Python 3.13.13. |
| Node | `npm ci --offline` from the base's own `package-lock.json` (`env/base-npm-ci.log`), then the base's own `npm run build` (`env/base-build.log`). Playwright 1.64.1. Nothing was fetched beyond the existing caches. |
| Command | `npm run test:e2e --` with the six ledger files, run from the base worktree. The reference launcher was started from the base `.venv` with `-I` (`launcher-argv.json`), with its data root under the base worktree's `.studio-local/browser-tests/`, deleted afterwards. |

## Runs

| Run | Window (UTC) | Load | E1 overlap (other worktrees) | Verdict | Result |
| --- | --- | --- | --- | --- | --- |
| attempt 1, set 1 (old wrapper) | from 15:38:45 | load1 ≤ 3.78 | The other agent's repair run was still finishing its post-run steps until 15:38:58. One sample at 15:50:41 shows a Playwright-classified process outside this run. | **INVALID (E1)** | 67 passed, 10 failed (same IDs) |
| attempt 2, set 1 (fixed wrapper `gate_v2.py`) | from 15:52:58 | load1 ≤ 5.62 | `ugrep@studio-dx` at 15:59:50, a read-only search in another worktree (strict rule: only shell/coreutils helpers are exempt) | **INVALID (E1)** | 67 passed, 10 failed (same IDs) |
| attempt 2, set 2 | 16:07:33–16:22:18 | load1 ≤ 5.70 | none from another worktree. The only sampled key, `python@studio-base-00569aa` at 16:17:04, is the run's own worktree: a test backend re-parented out of the runner's process tree. | **COUNTS** | **67 passed, 10 failed (same IDs)** |
| attempt 2, set 3 | 16:22:19 | — | — | **ABORTED** by the author right after start: set 2 already counted under the stated rule. The wrapper had wrongly flagged the run's own worktree. Its partial files are retained; it is not a result. | — |

**Wrapper fix.** `gate_v2.py` now excludes the run's own worktrees, named in `GATE_OWN_WORKTREES`. That implements
the stated rule, "processes of worktrees other than the run's own". Set 2 was evaluated by that rule from its retained
per-sample keys (`gate/base-v2-set2-load.jsonl`). The wrapper's stored `e1Invalid: true` for set 2 reflects the
pre-fix own-worktree bug. **HOST-RESERVED** was present 14:49:25–15:52:46 (attempt 1) and 15:52:58–16:22:23 (attempt 2) (`gate/*-gate-summary.json`).

## Isolation audit of the earlier counted runs (orchestrator alert)

**Limitation of the earlier wrapper.** It recognised pytest, Playwright and Renode processes by argv token across the
build root, and npm/node/npx only in `studio-dx`. Launchers, gdb, plain node and Chromium of other worktrees were not
seen. The audit therefore relies on the other agent's own run records (start, finish and host-sample files in its
scratch area), compared by time.

| Counted run | Window (UTC) | Other agent's activity | Finding |
| --- | --- | --- | --- |
| A-002 §9 item 3 run 2 (`../a002-s-r/`) | 12:49:26–13:31:57 | trial runs ended 12:03 and script edits 12:17; the next trial started 13:34:56 | **no overlap** — stays counted |
| RV-AC22 browser set 2 (`../rv-ac22-browser/`) | 14:08:06–14:36:12 | waiting on `HOST-RESERVED` from 13:41 to 14:38 (its `waits.log`); repair pre-runs from 14:39 | **no overlap** — stays counted |
| RV-AC22 browser set 1 (already void) | from 13:39:07 | its evidence run until 13:39:12 | overlap of 5 s — also invalid under E1 (it was already void) |
| base attempt 1 (above) | from 15:38:45 | repair run tail until 15:38:58 | overlap — **invalid**, repeated |

## Files

- `attempt1/`, `attempt2/`: per set, `commands/` (argv, cwd, times, exit, concurrency, console, launcher logs), `reports/` (Playwright JSON, redacted) and `run/` (git states, import identity).
- `gate/`: gate waits, 10 s load and process logs (with process keys), per-set verdicts, summaries.
- `env/`: base environment logs.
- `comparison.json`: base vs exact-pair failing IDs.
- `scripts/`: redacted copies of the scripts that ran.
- `candidate-evidence-manifest.json`; `SHA256SUMS` covers every other file.
