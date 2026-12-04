# STV-T010 independent read-only review — round 5 (narrow records check of successor r6)

**Targets:**
- Studio `feature/002-hardware-verification-workbench`, range `894911a5..43a69008`:
  - `1d45f9d1`: `rv-ac22-base/successor-r6/` (README, reconstructed scripts, audit sources, `env-commands.txt`, `SHA256SUMS`), `rv-ac22-browser/ERRATA.md`, `stv-t010-r3/SUPERSEDED.md`, new `stv-t010-r4/ERRATA.md`, review copy of round 4;
  - `8c63f1aa`: records (`validation.md`, `traceability.json`, `review.md`, `acceptance-request.md`);
  - `43a69008`: the concrete presented heads in `acceptance-request.md`.
- Platform `feature/024-rtl-verification-studio`, range `30e4a218f..1eff30a17`: `dd19a6202` (A-002 E2a clarification) and `1eff30a17` (records).
- Prior report: `evidence/reviews/stv-t010-review-round4.md` (T10R4-01..06).

**Reviewer statement:** fresh-context, independent and read-only. Nothing was modified or committed in any repository; both worktrees were clean at `43a69008` and `1eff30a17`. No test suite and no command from project files was run. Checks used `git` (log, diff, merge-base), `cmp`, `diff`, `sha256sum -c`, `grep`, and small reviewer-written `python3 -I -c` JSON checks. No `git archive` was needed. This file is the only one created.

**Date:** 2026-11-29.

## Closure of round-4 findings

| Id | Verdict | Basis |
| --- | --- | --- |
| T10R4-01 (Major) | **Resolved** (wording residuals: T10R5-01, -02) | **Exclusion stated.** The E2a clarification (`A-002.md:795-807`) adds the own-worktree exclusion via `GATE_OWN_WORKTREES`, the matching rules (working directory, argument substring, `argv[0]` under the build root, Chromium split), and disclosure that the exclusion was added at 16:23:01Z, after set 2 ended at 16:22:18Z, and that the wrapper stored `e1Invalid: true`.<br>**Same outcome everywhere.** The clarification records the identical 10-ID outcome of all base executions, the aborted set 3, and the re-evaluation as an **explicit user decision item**. It matches `gate_v2.final.py:16-18,46-59` except for the precedence edge case in T10R5-01.<br>**Disclosed consistently** in:<ul><li>`successor-r6/README.md:6-22`, including a read-as for the hash-locked manifest `"COUNTS"`;</li><li>both `validation.md` files (r5 closing paragraph plus the r6 section);</li><li>both `traceability.json` (STV-T010 and RV-AC22 notes);</li><li>acceptance-request §3.2 (`:44`, "Please accept or reject this re-evaluation explicitly") and §3.4 (`:47`).</li></ul> |
| T10R4-02 | **Resolved** (residual: T10R5-04) | **What I checked.**<ul><li>`base_gate.attempt2.py` is byte-equal to the parent's `scripts/base_gate.py`, and `gate_v2.final.py` to `scripts/gate_v2.py`.</li><li>The two reconstructions differ from these only by the described edits: the `gate_v2` import and `e1Invalid`/`e1Overlap`, and `OWN`.</li><li>The attempt-1 reconstruction's verdict keys equal the keys of `gate/base-gate-set1.json` exactly. The attempt-2 `gate_v2` reconstruction (no `OWN`) reproduces the stored `e1Invalid` for set 2 and the continuation to set 3.</li></ul>**Labelling.** Both are labelled "reconstructions", and nothing claims they are original bytes. `env-commands.txt` records the argv as reconstructed and states that "offline" cannot be verified. |
| T10R4-03 | **Resolved** | `successor-r6/README.md:41-44` lists `git@platform-dx` 15:55:00, `ugrep@studio-dx` 15:59:50, and `python@studio-base-00569aa` at 16:14:34 and 16:17:04. |
| T10R4-04 | **Resolved** (residual: T10R5-03) | **Sources retained.** Audit sources are retained with an `INDEX.txt` giving the original and retained SHA-256 and mtime. Where redaction changed bytes (3 files), this is disclosed by differing hashes.<br>**Set 1's end corrected** to "≥ 13:39:39" in the README and `rv-ac22-browser/ERRATA.md`.<br>**Polls.** The poll limitation is in the README, E2a item 4 and acceptance §3.4. |
| T10R4-05 | **Resolved** | **A-001 E-1/E-2.** The row reads "author-accepted only … ratify?" (`:26`).<br>**A-008.** The row names both errata (`:35`).<br>**Concrete heads.** Studio `8c63f1aa` plus `43a69008`, and platform `1eff30a17` (`:15-19`), tied to `18e26bcb`/F by the §1 rule. |
| T10R4-06 | **Resolved** (residual: T10R5-03) | **Done:**<ul><li>superseded markers at Studio `validation.md:193` and platform `:162`;</li><li>`stv-t010-r4/ERRATA.md` added, and `stv-t010-r3/SUPERSEDED.md` corrected (it is not in any `SHA256SUMS`);</li><li>STV-T010 notes updated;</li><li>the witness claim corrected;</li><li>the comparison key now reads "(file, line, title)".</li></ul> |

## Other checks

- **Head rules.** `18e26bcb` and F are ancestors of the presented heads. `git diff --name-only 18e26bcb 43a69008 -- . ':!evidence' ':!specs'` is empty. `F..1eff30a17` touches only `specs/024-rtl-verification-studio/`. `43a69008` changes only `acceptance-request.md`.
- **Acceptance request content.**
  - **Amendments and errata:** A-001 E-1/E-2; A-002 with E1/E2/E2a; A-003..A-008 with the A-008 errata.
  - **Residuals:** K1–K9 incl. A2-K5; 10 browser failures, 4 of them in the comparison suite; the substitution.
  - **Gates and audit:** load qualification; isolation audit with the polls limitation; PIDs.
  - **NOT_RUN:** live Autoverse, Windows hold, HTTPS install after publication, real Palladium.
  - **Integration plan:** isolated worktree, assembled verification, recorded main commits.
  - **Acceptance:** no acceptance is claimed.
- **Checksums.** Every `SHA256SUMS`/`reports.sha256` under `evidence/studio/002-hardware-verification/` verifies, including `successor-r6/` (20 entries, file set equal). The round-4 review copy is byte-equal to the build-area original. Platform `A-002/SHA256SUMS` verifies.
- **Hash-locked files.** The modified files (`rv-ac22-browser/ERRATA.md`, `stv-t010-r3/SUPERSEDED.md`, `reviews/reports.sha256`) are not listed in any `SHA256SUMS`. Every other evidence change is an addition.
- **Sanitization.** New Studio and platform content has no `/media/`, `/home/`, account or user name, volume ID, e-mail, token or PID. Audit sources use `<build-root>`/`<toolchains>` placeholders.
- **JSON.** Both `traceability.json` files parse.

## Findings

### T10R5-01 — Nit — E2a clarification: the exclusion does not state the wrapper's precedence, and in one case rule 1 is broader than the wrapper

- **Where:** platform `egm/amendments/A-002.md:797,798-803`; Studio `rv-ac22-base/successor-r6/scripts-reconstructed/gate_v2.final.py:49-59`.
- **Evidence:** the wrapper derives one worktree per process. It uses the working directory if that is under `worktrees/`. Otherwise it uses the *first* argument containing `worktrees/`. Otherwise it uses `"toolchain"`. It excludes the process only if that single name is in `OWN`.
  - **Rule 1 is broader.** Rule 1 says a process whose "working directory **or** argument" lies in an own worktree is the run's own. A process with its working directory in another worktree and an argument in the run's own worktree is excluded by rule 1 but counted by the wrapper.
  - **Precedence is not stated.** "The worktree name is taken from the path that matched" (`:803`) does not state the precedence when several paths match.
  - **No effect on recorded verdicts.** Set 2's only key was the own worktree, so it counts under either reading.
- **Fix:** replace rule 1's condition with the wrapper's: "the worktree derived from the working directory if under `worktrees/`, else from the first argument containing `<build root>/worktrees/`, is one of the run's own worktrees". Also state the helper exemption here, or point to the correction.

### T10R5-02 — Nit — Acceptance request: the §2 row does not name the E2a clarification, and the §3.2 decision paragraph merges with the classification text

- **Where:** `specs/002-hardware-verification-workbench/acceptance-request.md:29,44-45`.
- **Evidence:**
  - **§2 row.** The E2/E2a row reads "note E2a (with its isolation correction)". The clarification (`dd19a6202`), which adds a normative exclusion and is "pending user acceptance with A-002, E1, E2 and E2a", is named only inside the §3.2 decision paragraph.
  - **§3.2 rendering.** `:44` and `:45` have no blank line between them, so they render as one paragraph. The decision item precedes the classification it qualifies, and `:45` still reads "counted set under E1/E2/E2a" without qualification.
- **Fix:**
  - name "and its clarification (own-worktree exclusion, matching; platform `dd19a6202`)" in the `:29` row;
  - put the decision paragraph after `:45`, separated by a blank line;
  - change "counted set under E1/E2/E2a" to "counted by the post-run re-evaluation below".

### T10R5-03 — Nit — r5 statements corrected in r6 remain unmarked in the earlier text

- **Where:**
  - Studio `validation.md:203,226`; platform `validation.md:172,195`;
  - platform `A-002.md:791`.
- **Evidence:**
  - "Browser set 1 … overlapped for 5 s (13:39:07–13:39:12Z)" remains, and in `A-002.md:791` it reads "from 13:39:07 to 13:39:12". The r6 sections and the browser `ERRATA.md` say "≥ 13:39:39".
  - "Nothing was fetched beyond the existing caches" remains, but `env-commands.txt` and the r6 sections say this cannot be verified.
  - `A-002.md` is text the user is asked to accept.
- **Fix:** add "(corrected in r6: …)" markers at these lines. In `A-002.md`, add the corrected end time to the clarification.

### T10R5-04 — Nit — `tasks.md` (both repositories) and the platform RV-T006 notes do not reflect round 4 / r6

- **Where:**
  - Studio `tasks.md:219`;
  - platform `tasks.md:3,105,111`;
  - platform `traceability.json` RV-T006 `status_note_20261129`.
- **Evidence:**
  - Both STV-T010 entries end at "round 3 … repaired in r5".
  - Platform RV-T006 (`:111`) still "waits for … the A-002 S-R re-pin and its §9 repeat, and explicit user acceptance of amendments A-002..A-007". This is stale: the re-pin is done and A-008 is missing.
  - The traceability RV-T006 note "waits for the narrow re-check of STV-T010 r5". It omits the A-001 E-1/E-2 ratification and the base re-evaluation decision item that `acceptance-request.md` now lists.
- **Fix:** add the round 4 (0/1/5) and r6 records-only entries to both STV-T010 task entries. Restate platform RV-T006 in `tasks.md` and `traceability.json` as "waits for the review closure of r6 and the user's decisions in `acceptance-request.md`", without enumerating a stale subset.

### T10R5-05 — Nit — The basis of the script reconstructions is not identified

- **Where:** `rv-ac22-base/successor-r6/README.md:32-35`.
- **Evidence:**
  - **Edit record not identified.** "made by reversing the recorded edits exactly" does not say where those edits are recorded. The session transcript is not retained, so the reconstructions are checkable only for plausibility. My checks support them: the verdict-key match for attempt 1, and the reproduction of set 2's `e1Invalid` for attempt 2.
  - **No replacement wording.** `:35` says the parent README's phrase "is corrected accordingly" but gives no replacement wording.
- **Fix:**
  - add "the edits are recorded in the authoring session only, which is not retained; the reconstructions are consistent with the stored verdict fields";
  - give the corrected phrase, for example: "`scripts/base_gate.py` ran in attempt 2; `scripts/gate_v2.py` is the post-run version; the versions that ran otherwise are reconstructed in `successor-r6/`".

## Counts

Blocker/Major/Nit = 0/0/5

## Verdict

- **Round-4 closure:** **closed.** T10R4-01 (Major) is resolved: the own-worktree exclusion is in E2a, and the post-run re-evaluation is disclosed in every listed place and is an explicit user decision item. T10R4-02..06 are resolved, with the Nit residuals above.
- **Reconstructed scripts:** clearly labelled as reconstructions; nothing claims they are original bytes.
- **Acceptance request:** complete, accurate and not misleading. It claims no acceptance. Wording improvements are in T10R5-01, -02 and -03.
- **STV-T010 r6:** **closed** (0 Blocker, 0 Major).
- **Readiness for RV-T006:** **ready to present.** The five Nits are records-only and may be fixed before presenting or carried as disclosed items. If they are fixed, the head rule in §1 still holds for a records-only Studio/platform successor.
