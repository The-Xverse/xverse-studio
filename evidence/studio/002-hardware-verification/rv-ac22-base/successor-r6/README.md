# Successor note r6 to `rv-ac22-base/` (STV-T010 review round 4)

The parent bundle's files and `SHA256SUMS` are unchanged. This directory adds corrections and retained sources under its
own `SHA256SUMS`.

## T10R4-01 — base set 2 was counted by re-evaluation after the run (user decision item)

- **Stored verdict:** the wrapper's verdict for attempt 2 set 2 is `"e1Invalid": true`, with
  `"e1Overlap": ["python@studio-base-00569aa"]` (`../gate/base-v2-gate-set2.json`).
- **Cause:** that key is the run's own base worktree. A test backend of the run was re-parented out of the runner's
  process tree and was sampled at 16:14:34 (20 s sampler) and 16:17:04 (10 s sampler).
- **Exclusion added after the run:** the exclusion of the run's own worktrees (`GATE_OWN_WORKTREES`) was added to
  `gate_v2.py` at **16:23:01Z**. That was after set 2 ended (16:22:18), after set 3 was aborted at its start, and after
  `comparison.json` was written (16:22:37). The E2a correction commit (16:24:43) did not yet contain it. A dated E2a
  clarification now does (platform `A-002.md`), pending user acceptance.
- **Re-evaluation:** set 2 was counted by applying the "other worktrees only" rule to its retained per-sample keys after
  the outcome was known. This is a post-hoc re-evaluation and **requires the user's explicit decision**. The parent
  manifest's verdict "COUNTS" should be read as "COUNTS (the wrapper stored e1Invalid on an own-worktree key only;
  re-evaluated after the run under the other-worktrees rule)".
- **No selection effect:** every base execution gave the identical classification of 67 passed and 10 failed, with the
  same 10 test IDs: attempt 1 set 1, attempt 2 set 1 and attempt 2 set 2. Set 3 was aborted at its start and has no
  result. The exact pair also fails the same 10 IDs.

## T10R4-02 — script versions and environment commands

| Run | `base_gate.py` | `gate_v2.py` |
| --- | --- | --- |
| attempt 1 (from 14:49:25) | `scripts-reconstructed/base_gate.attempt1.py` (no `gate_v2` import, no `e1Invalid` field) | not used (old classifier from `run_r1`) |
| attempt 2 (from 15:52:58) | `scripts-reconstructed/base_gate.attempt2.py` (= the parent's `scripts/base_gate.py`) | `scripts-reconstructed/gate_v2.attempt2.py` (no own-worktree exclusion) |
| after the run (16:23:01) | — | `scripts-reconstructed/gate_v2.final.py` (= the parent's `scripts/gate_v2.py`) |

- **How the versions were rebuilt:** the scratch files were edited in place. The attempt-1 `base_gate.py` and the
  attempt-2 `gate_v2.py` are reconstructions, made by reversing the recorded edits exactly; each differs from the
  retained version only by those edits.
- **Correction:** the parent README's phrase "redacted copies of the scripts that ran" is corrected accordingly.
- **Environment commands:** `uv sync`, `npm ci` and `npm run build` are recorded in `env-commands.txt`, reconstructed
  from the session. Their argv was not saved at the time, so the offline claim cannot be verified independently.

## T10R4-03 — complete overlap listing

| Run | Overlapping keys (both samplers) |
| --- | --- |
| attempt 2 set 1 | `git@platform-dx` at 15:55:00 (20 s sampler) and `ugrep@studio-dx` at 15:59:50 (10 s sampler): both in other worktrees, so invalid |
| attempt 2 set 2 | `python@studio-base-00569aa` at 16:14:34 (20 s) and 16:17:04 (10 s): own worktree only |

## T10R4-04 — isolation audit sources and limits

- **Sources retained:** the audit's sources (the other agent's run records) are retained in redacted form under
  `audit-sources/`. `INDEX.txt` lists the original and retained SHA-256 values and the modification times.
- **End of browser set 1's overlap:** at or after **13:39:39** (post-processing; `survivors-recheck.txt` at 13:39:39 and
  its file mtime 13:39:55), not 13:39:12. Set 1 was already void.
- **Known limitation:** a waiting agent's short reservation polls (about every 2–3 minutes, sub-second) can fall inside
  counted windows and cannot be seen by a 10 s sampler. Their working directory is unknown. They are recorded as a
  known limitation of E1 and are not counted as overlap.
