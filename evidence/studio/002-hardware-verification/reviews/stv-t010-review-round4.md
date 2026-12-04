# STV-T010 independent read-only review — round 4 (narrow closure re-check of successor r5)

**Targets:**
- Studio `feature/002-hardware-verification-workbench`, range `475fd78e..894911a5`:
  - `3b96509a`: evidence `rv-ac22-base/` (fresh base classification and isolation audit), `rv-ac22-browser/ERRATA.md`, review copy of round 3;
  - `894911a5`: records (`validation.md`, `traceability.json`, `tasks.md`, `review.md`) and `specs/002-hardware-verification-workbench/acceptance-request.md`.
- Platform `feature/024-rtl-verification-studio`, range `97063d5fd..30e4a218f`:
  - `5f005e01d` (14:49:45Z): A-002 erratum note E2a and the A-008 wording erratum;
  - `30e4a218f` (16:24:43Z): records and the E2a isolation correction.
- Prior report: `evidence/reviews/stv-t010-review-round3.md` (T10R3-01..06).

**Reviewer statement:** fresh-context, independent and read-only. Nothing was modified or committed in any repository. Both worktrees were clean at `894911a5` and `30e4a218f`. No pytest, npm, Playwright, Renode or other test suite was run, and no command from project files was executed. The checks were:
- `git` log, diff, reflog and merge-base, plus `sha256sum -c`;
- read-only `find -newermt` and `ls` of the build area (`worktrees/`, `scratch/`, `evidence/`, `toolchains/`, `cache/`);
- small reviewer-written `python3 -I -c` parsers for the Playwright JSON reports and the gate load logs.

No `git archive` was needed. This file is the only one created.

**Date:** 2026-11-29.

## Closure of round-3 findings

| Id | Verdict | Basis |
| --- | --- | --- |
| T10R3-01 (Major) | **Resolved** (residual wording: T10R4-06) | **Records restated.** RV-AC22 is restated as "PARTIAL … residuals pending the user's explicit disposition" in:<ul><li>both `traceability.json` files (Studio RV-AC22; platform `:2142`);</li><li>a new section in both `validation.md` files (Studio `:195-229`, platform `:164-198`);</li><li>`rv-ac22-browser/ERRATA.md`;</li><li>acceptance-request §3.2–3.3.</li></ul>**Base-run limitation and substitution.** The base-run limitation is restored, and a fresh base run replaces that run as the basis. The 81-selector substitution is stated as 128 + A2-K5.<br>**Stale line.** The older "RV-AC22 is now partial only…" line (Studio `validation.md:193`, platform `:162`) has no superseded marker. |
| T10R3-02 | **Resolved** | E2a item 1 (`A-002.md:774`) extends E2 to the browser sets and the base classification. It was committed (14:49:45Z) before any base set started (first set 15:38:45Z). |
| T10R3-03 | **Partly resolved; superseded by T10R4-01** | E2a items 2–4 state the old wrappers accurately. The E2a correction (`:781-793`) replaces items 2 and 4, but it does not state the own-worktree exclusion that `gate_v2.py` now applies and under which base set 2 counts. |
| T10R3-04 | **Resolved** (residual: T10R4-06) | An additive wording erratum is at `A-008.md:13`. Both `validation.md` files, both `traceability.json` STV-T010 notes and acceptance-request §2 now say "low load". The hash-locked `stv-t010-r4/README.md:38`, `stv-t010-r4/candidate-evidence-manifest.json:29` and `stv-t010-r3/SUPERSEDED.md:8` still say "moderate load" and have no errata note. |
| T10R3-05 | **Resolved** (residual: T10R4-06) | Updated:<ul><li>both `tasks.md` STV-T010 entries;</li><li>both `review.md` rows;</li><li>the forward note on the superseded NOT_RUN line;</li><li>the platform RV-T006 note;</li><li>the RV-T001 leading space.</li></ul>Not updated: the `traceability.json` STV-T010 status notes (Studio `:901`, platform `:1561`). They still end at "rv-ac22-browser, set 2 counts". |
| T10R3-06 | **Resolved** (one inaccuracy: T10R4-06) | The PID and create-time disclosure is extended in both `validation.md` files and in acceptance-request §3.7. `ERRATA.md` discloses that the browser bundle's witnesses are missing. The base bundle carries its own import identity and git states. |

## Fresh base run (check 2)

- **Results reproduce.** I parsed the four reports myself:
  - base attempt 1 set 1, base attempt 2 sets 1 and 2, and exact-pair `rv-ac22-browser/set2/c1`;
  - each has 77 tests, `expected` 67, `unexpected` 10, `flaky` 0;
  - the sorted failing (file, line, title) sets are **identical across all four**: frozen-input-inspection line 26 ×6, recorded-comparison lines 229 ×2 and 404 ×2;
  - the bundle's `comparison.json` equals the scratch original.
- **Test IDs are comparable.** The six selection spec files and `package-lock.json` are byte-identical between `00569aa` and `18e26bcb`. `uv.lock` differs only in the SDK pin lines.
- **Environment independence is confirmed** where the record allows:
  - `base-import-identity.txt`: Studio is imported from `worktrees/studio-base-00569aa/…`, Python 3.13.13, and `direct_url` commit `7e6f91e385f8…` (= `00569aa:uv.lock:540`);
  - `launcher-argv.json`: the base `.venv/bin/python -I` with the base `dist` as the static directory;
  - `cwd.txt` is the base worktree;
  - the build log resolves `node_modules` inside the base worktree;
  - `base-git-{before,after}` is `00569aa` with 0 porcelain lines;
  - the worktree is absent from `git worktree list`.
  - **Unconfirmed:** the `--frozen --offline` flags, the `file://` rewrite and "nothing fetched". The argv of `uv sync`, `npm ci` and `npm run build` is not retained, only their output (T10R4-02).
- **Re-evaluation of set 2.**
  - **Stored verdict.** The wrapper stored `e1Invalid: true` with key `python@studio-base-00569aa`.
  - **What the retained keys show.** The same key appears in the load log at 16:17:04 and also in `concurrency.txt` at 16:14:34, a sample the README omits. Neither sample shows any other-worktree key.
  - **The process is the run's own worktree.** The worktree was created for this run and removed afterwards. Under the orchestrator's rule (only *other* worktrees), the flag is a wrapper over-reach. I judge the re-evaluation legitimate in substance.
  - **Unconfirmed:** that the process was a "re-parented test backend". The key records only the executable name and the worktree.
- **Selection bias: none possible.**
  - Set 3 opened at 16:22:19 and the marker was removed at 16:22:23, so it was aborted before any result. `base-v2.out` ends in a `KeyboardInterrupt`.
  - The re-evaluation was made after set 2's outcome was known. But every base execution, valid or not, gave the identical failure set. Counting any of them yields the same classification.
- **Not transparently recorded.**
  - The stored verdict and the post-hoc re-evaluation are explained only in the Studio README (`:26-31`).
  - The manifest (`:16`), both `validation.md` files and acceptance-request §3.2/§3.4 present set 2 as plainly "counted under E1/E2/E2a".
  - The platform E2a correction states a rule under which set 2 is invalid. See T10R4-01.

## Isolation audit of the counted runs (check 3)

I cross-checked the audit against the other agent's records and against the filesystem and git state.

**The other agent's records:**
- `scratch/dx-t008/waits.log`: waiting with `busy=1` from 12:03:47 to 13:34:56 ("trial run 6 starts"), and from 13:41:40 to 14:38:47 ("repair pre-run starts"). The last `busy=1` line is at 14:35:40.
- `scratch/dx-final/waits.log`: waiting from 16:01:39 to 16:23:40.
- `dx-t008` `started`/`finished`: 13:35:41 and 13:39:05. `kit-run.out` is from 13:39:12, and `run/out` has mtime 13:39:39.
- `dx-t005-r3` = `dx-t007-r1`: 14:40:03 to 15:38:43, with `run/out` at 15:38:58.

**File modifications in each counted window** (depth ≤ 7, excluding `node_modules`, `.venv` and git objects):
- §9 run 2 (12:49:26–13:31:57): only `scratch/stv-t010-sr/` (the run, plus the author's `assemble_sr.sh` at 12:49:51).
- Browser set 2 (14:08:06–14:36:12): only `scratch/stv-t010-sr/browser/` and `studio-002` (`dist` at 14:10:11 and `.studio-local`).
- Base set 2 (16:07:33–16:22:18): only `scratch/stv-t010-r5/base-v2/set2/` and the run's npm debug log.

**Git activity in the windows:**
- `studio-dx` reflog: none (12:17:47 → 13:35:37; 13:41:26 → 14:40:03; last 16:00:32).
- `platform-dx`: none.
- `studio-t008` and `platform-rvt004`: no entries on 2026-11-29.

**Conclusion: "no overlap" is supported** for every workload of the other agent (test, build or run) in all three counted windows. Caveats are in T10R4-04:
- the other agent's reservation polls ran inside every window by design;
- the audit's sources are unretained scratch files;
- the end of set 1's overlap is later than stated. Set 1 was already void, so this has no effect.

## E2a against the corrected wrapper (check 4)

- **Matches:**
  - **Scope and caps:** items 1 and 3 match `base_gate.py` (`MAX_SETS = 3`) and the existing wrappers.
  - **A-008:** its wording erratum is correct and additive.
  - **Acceptance status:** both E2a paragraphs say "pending explicit user acceptance".
- **Does not match:** the correction (`A-002.md:784-786`) defines the offending processes as "outside the runner's own process tree" under `worktrees/` or the toolchains, with only shell and coreutils helpers ignored. The retained `gate_v2.py:16-18,58-59` also skips `GATE_OWN_WORKTREES`. E2a never mentions that exclusion. There are also small differences: the wrapper matches `argv[0]` (not the executable) under the whole build root, and arguments by substring.

  See T10R4-01.

## Acceptance request (check 5)

**Covered:**
- **Exact pair and presented-heads rule.** The rule is correct. Both checks hold for the current heads: Studio outside `evidence`/`specs` is empty, and platform `F..30e4a218f` touches only `specs/024-rtl-verification-studio/`.
- **Decisions requested.** A-002 with E1, E2 and E2a, and A-003..A-008, with "low load" in the A-008 row.
- **Residuals.** K1–K9 with A2-K5, the 10 browser failures (4 in the comparison suite), the substitution, the isolation audit, the load qualification, and the other recorded limitations.
- **Disclosures.** The PIDs, the NOT_RUN list and the integration plan (isolated worktree, assembled verification, recorded main commits).
- **Acceptance status.** No acceptance is claimed.

**Gaps:**
- The base re-evaluation is missing (T10R4-01).
- A-001 errata E-1/E-2, the A-008 ordering erratum and the concrete presented heads are not named (T10R4-05).

## Evidence integrity and records (check 6)

- **Checksums.** `SHA256SUMS` verify for `rv-ac22-base/` (79 entries; file set equal) and `rv-ac22-browser/` (unchanged; `ERRATA.md` is the only extra file, as it declares). `reviews/reports.sha256` also verifies, and the round-3 review copy is byte-equal to the build-area original. Platform `A-002/SHA256SUMS` verifies.
- **Sanitization.** The new Studio and platform content has no `/media/`, `/home/`, account name, volume ID, host name, e-mail, token value or PID. The only IP is `127.0.0.1`, on launcher ports.
- **Scope.** Platform `F..30e4a218f` touches only `specs/024-rtl-verification-studio/`. Studio `18e26bcb..894911a5` touches only `evidence/` (302 files) and `specs/` (5). Both ancestry checks hold.

## Findings

### T10R4-01 — Major — E2a's corrected E1 rule does not contain the own-worktree exclusion under which the only counted base set counts, and the post-hoc re-evaluation is recorded only in the Studio README

- **Where:**
  - platform `egm/amendments/A-002.md:784-786`;
  - Studio `rv-ac22-base/README.md:26,29-32`, `candidate-evidence-manifest.json:16`, `gate/base-v2-gate-set2.json` (`"e1Invalid": true`);
  - Studio `validation.md:229`, platform `validation.md:198`;
  - `acceptance-request.md:22,37,39`.
- **Evidence:**
  - **E2a's text:** "no process outside the runner's own process tree may have its working directory or arguments under `<build root>/worktrees/` … any such process during a run makes the run INVALID under E1". There is no own-worktree exception.
  - **Set 2 under that text:** the process `python@studio-base-00569aa` (16:14:34 and 16:17:04) was outside the runner's tree and under `worktrees/`. By E2a as written, set 2 is invalid, which is exactly what the wrapper stored. The cap of 3 then required set 3, which the author aborted.
  - **When the exclusion was added:** `gate_v2.py` gained `GATE_OWN_WORKTREES` at 16:23:01Z (scratch mtime). That is after set 2 ended (16:22:18), after set 3 was aborted and after `comparison.json` (16:22:37). The E2a correction was committed at 16:24:43 without it.
  - **The acceptance request and both `validation.md` files** call set 2 "counted under E1/E2/E2a" and say "two base sets were invalid … one was counted". They do not say that the wrapper's own verdict was invalid and was overridden after the outcome was known.
  - **The orchestrator's rule** ("other worktrees only") and acceptance-request `:22` ("any process of another worktree") support the re-evaluation. But that rule is not the E2a text the user is asked to accept.
- **Failure scenario:** the user accepts E2a "with its isolation correction" as written. Under that accepted rule, the fresh base classification has no valid set: attempt 1 set 1 and attempt 2 sets 1 and 2 are all invalid, and set 3 was aborted. The classification basis for the 10 residual browser failures then rests on a rule the user did not accept. Alternatively, a later reader recomputes set 2 from the hashed verdict file and finds it invalid.
- **Suggested fix (records only; no re-run, because the outcome is identical in every base execution):**
  - add an E2a correction line: processes whose working directory or argument lies in a worktree created for and used only by the run itself (named in `GATE_OWN_WORKTREES`) are the run's own and are excluded. Also state the `argv[0]`/substring matching;
  - state in E2a, both `validation.md` files, the manifest (for example `"attempt2/set2": "COUNTS (wrapper stored e1Invalid: own-worktree key only; re-evaluated after the run under the other-worktrees rule)"`) and acceptance-request §3.2/§3.4 that set 2's stored verdict was overridden after the run, that set 3 was aborted, and that all three base executions had the identical failure set;
  - make that re-evaluation an explicit item for the user's decision.

### T10R4-02 — Nit — The retained scripts are not the ones that produced the base verdicts, and the environment commands are not retained

- **Where:** `rv-ac22-base/README.md:54` ("redacted copies of the scripts that ran"), `scripts/gate_v2.py`, `scripts/base_gate.py`, `env/`.
- **Evidence:**
  - **`gate_v2.py`:** the retained copy equals the scratch file whose mtime is 16:23:01, after the last set. The version that produced attempt 2's `e1Invalid` verdicts (without `OWN`) is not retained.
  - **`base_gate.py`:** the retained copy imports `gate_v2` and writes `e1Invalid`. Attempt 1's verdict has no such field, and the scratch `base_gate.py` mtime (15:43:53) falls inside attempt 1. Attempt 1's script is therefore not retained either.
  - **`env/`:** it holds outputs only, not the argv of `uv sync`, `npm ci` and `npm run build`, nor the `file://` rewrite. So "offline" and "nothing fetched" cannot be checked.
- **Suggested fix:** reconstruct and retain the pre-fix versions (or their hashes, with a diff) and say which script produced which attempt. Record the environment argv. Until then, correct `README.md:54`.

### T10R4-03 — Nit — Sample listings in the base README are incomplete

- **Where:** `rv-ac22-base/README.md:25-26`, Studio `validation.md:229`.
- **Evidence:**
  - **Attempt 2 set 1:** `concurrency.txt` also shows `git@platform-dx` at 15:55:00, another worktree. The README names only `ugrep@studio-dx` at 15:59:50.
  - **Set 2:** the "only sampled key … at 16:17:04" was also sampled at 16:14:34 by the 20 s sampler.

  Neither omission changes a verdict.
- **Suggested fix:** list every overlapping key and time from both samplers.

### T10R4-04 — Nit — Isolation audit: the reservation polls are uncounted, the end of set 1's overlap is understated, and the audit sources are not retained

- **Where:** `rv-ac22-base/README.md:41-46`, `rv-ac22-browser/ERRATA.md:18-21`, `A-002.md:787-791`.
- **Evidence:**
  - **Polls inside the counted windows.** The other agent's reservation polls (`quiet.sh` every 3 min; `hostcheck.py check` every 2 min) ran inside every counted window, including base set 2 (polls 16:09:39 to 16:21:40). Their working directory is unknown. Under E2a's strict rule, which invalidated attempt 2 set 1 for a read-only `ugrep`, such sub-second processes would also count if their working directory was in `studio-dx`. A 10 s sampler cannot see them. **Unconfirmed** either way.
  - **Set 1's overlap.** `dx-t008/run/out` was written until 13:39:39, not 13:39:12. Set 1 was already void.
  - **Audit sources.** The audit relies on the other agent's scratch `waits.log`, `started`/`finished` and `kit-run.out` files. They are neither retained nor hashed in the bundle.
- **Suggested fix:**
  - state that a waiting agent's reservation polls are outside E1, or record them as a known limitation;
  - correct the end of set 1's overlap to "≥ 13:39:39 (post-processing)";
  - retain copies, or SHA-256 values, of the cited audit sources in `rv-ac22-base/`.

### T10R4-05 — Nit — Omissions in the acceptance request

- **Where:** `acceptance-request.md:10-13,19,28`.
- **Evidence:**
  - **A-001 errata.** A-001 is listed as user-accepted with no decision needed. But its errata E-1/E-2 changed normative behaviour after that acceptance and were only author-accepted (A1I-01, `A-001-review/status.md:45-49`). Round 3 asked to "confirm whether the user wants to ratify those".
  - **A-008 ordering erratum.** The 19 s order inversion (`A-008.md:11`) is not named.
  - **Presented heads.** Section 1 gives the head rule but not the concrete presented heads (`894911a5`, `30e4a218f`, or their successors).
- **Suggested fix:** add an A-001 E-1/E-2 row ("author-accepted; ratify?"), name the A-008 errata in its row, and fill in the presented heads when the request is finalized.

### T10R4-06 — Nit — Residual stale or inexact wording

- **Stale "partial only" line.** Studio `validation.md:193` and platform `:162` still say "RV-AC22 is now partial only for live Autoverse and Windows", with no "superseded below" marker.
- **"Moderate load" in hash-locked files.** It remains in `stv-t010-r4/README.md:38`, `stv-t010-r4/candidate-evidence-manifest.json:29` and `stv-t010-r3/SUPERSEDED.md:8`. Add an errata or forward note next to them.
- **STV-T010 status notes.** Studio `traceability.json:901` and platform `:1561` do not mention r5 or `rv-ac22-base/`.
- **Witness claim in `ERRATA.md:16-17`.** It says the base bundle "records both inside itself". The base bundle has an installed-SDK witness, but no platform state, which does not apply to a base run. Say so.
- **Comparison key.** Studio `validation.md:207` says "compared by test title and project". The README and `comparison.json` use (file, line, title). Both hold, but use one.

## Counts

Blocker/Major/Nit = 0/1/5

## Verdict

- **Round-3 closure:** **closed** for T10R3-01, -02, -04, -05 and -06, with the Nit residuals listed. T10R3-03 is carried into T10R4-01.
- **Fresh base run:**
  - the classification is substantively sound: an independent environment, and an identical failure set in all three base executions and on the exact pair;
  - the post-hoc re-evaluation of set 2 is legitimate under the "other worktrees" rule and creates no selection effect;
  - it is not consistently recorded, and the E2a text contradicts it (T10R4-01).
- **Isolation audit:** "no overlap" for §9 item 3 run 2 and browser set 2 (and base set 2) is **supported**. The caveats are in T10R4-04.
- **STV-T010 r5:** **not closed**, because of T10R4-01 (Major).
- **Readiness for RV-T006:** **not ready to present** until T10R4-01 is repaired. The repair is records-only:
  - add the own-worktree exclusion to E2a;
  - disclose the stored `e1Invalid` and its post-run override in E2a, the manifest, both `validation.md` files and acceptance-request §3.2/§3.4, as a user decision item.

  After that repair, which a narrow records check can confirm, the candidate is ready to present. The Nits may be fixed in the same pass or carried as disclosed items.
