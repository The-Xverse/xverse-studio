# STV-T010 independent read-only review — round 3 (closure of r4, A-002 S-R + §9 repeat, RV-AC22 exact-pair browser bundle)

**Targets:**
- Studio `feature/002-hardware-verification-workbench`, range `7bcc0650..475fd78e`:
  - r4: `81a03184` (A-008 test record), `9475d621` (evidence `stv-t010-r4/`, `stv-t010-r3/SUPERSEDED.md`, review copy), `76528f36` (records);
  - S-R: `18e26bcb` (re-pin to F), `9beb7c6d` (evidence `a002-s-r/`), `9baece30` (records);
  - browser: `1cb0df12` (evidence `rv-ac22-browser/`), `475fd78e` (records).
- Platform `feature/024-rtl-verification-studio`, range `f84d51767..97063d5fd`: A-002 erratum E2 `a4374839a` + `34eaab0bf`; F = `6b8c536715af8a978615fcfba9638855fc137e21` (r4 records, A-008 erratum note); records `a4a9d26dc`, `c3b6d7651`, `97063d5fd`.
- Prior reports: `evidence/reviews/stv-t010-review-round1.md`, `stv-t010-review-round2.md` (T10R2-01..04).

**Reviewer statement:** fresh-context, independent and read-only. Only committed content and the retained evidence were inspected; both worktrees were clean at `475fd78e` and `97063d5fd`. Nothing was modified or committed in any repository. No pytest, npm, Playwright, Renode or other test suite was run, and no command supplied by project files was executed. The checks were:
- `git` log/diff/show/merge-base and `sha256sum -c` on all bundles;
- a mechanical re-application of S-R rows 1, 3, 4 and 6 (from `git archive 76528f36` plus `A-002/sr/guide-g<n>.{old,new}`) in a scratch directory under `/tmp` (deleted afterwards), compared with `18e26bcb`;
- small reviewer-written `python3 -I -c` scripts that parse JUnit XML, Playwright JSON, load logs and the selection ledger;
- read-only listing of the build-area scratch directory, to look for unretained runs.

The A-002 `failure_signatures.py` tool and the gate wrappers were read, not executed.

**Date:** 2026-11-29.

## Summary

- **Round-2 findings:** all four are resolved. The attempt statistics in r4 and E2 reproduce exactly from the retained r3 consoles.
- **Erratum E2:** it was committed (11:59Z) before the wrapper was written (12:03:28Z) and before any gated run. It is numeric and checkable. The wrapper implements the start gate, 10 s sampling, the void rule and the counting rule faithfully. The void decision is computed only from the load log, and the loop stops at the first non-void run.
- **Selection bias:** no selection effect occurred. Both void runs (§9 run 1, browser set 1) had the same outcome as the counting run. The scratch area holds no unretained run.
- **S-R:** it follows A-002 §7 exactly. The guards re-check at exit 0. The mechanical re-application is byte-equal. The numstat, `uv.lock` hash and installed SDK commit all equal F. Only `specs/` changed on platform after F, and only `evidence/` and `specs/` on Studio after `18e26bcb`.
- **§9 item 3 run 2:** it passes as recorded.
- **Major T10R3-01:** the records now state that RV-AC22 is "partial only for live Autoverse and Windows". But 10 tests of the exact browser selection fail on the exact pair, 4 of them in the `recorded-comparison` suite. RV-AC22 requires affected comparison suites to "remain passing". The "pre-existing at `00569aa`" basis is an author classification with a limitation that the new records drop. No rule or amendment permits it, so it needs an explicit user disposition.

## Findings

### T10R3-01 — Major — RV-AC22 is marked "partial only for live Autoverse and Windows" although 10 selected browser tests fail on the exact pair

- **Where:**
  - Studio `evidence/studio/002-hardware-verification/rv-ac22-browser/README.md:46` and `:65`;
  - Studio `specs/002-hardware-verification-workbench/validation.md:190`, `:193`;
  - Studio `traceability.json:1324` (RV-AC22 `status_20261129` "PARTIAL (live Autoverse and Windows NOT_RUN only)");
  - platform `specs/024-rtl-verification-studio/validation.md:159`, `:162`; platform `traceability.json:2142`.
- **Evidence:**
  - **The failures.** Set 2 `c1-linux-selection` gives 67 expected and 10 unexpected (Playwright JSON `stats`). The 10 failing titles are byte-identical, after sorting, across set 2, set 1, `stv-t010` `c1r` (candidate `a0dcd109`) and `stv-t010` `e1-base-browser` (base `00569aa`). Their error classes are also identical: 6 × `toHaveValue`, 4 × strict-mode "Refresh recorded runs resolved to 2 elements".
  - **Four of them are in `recorded-comparison.spec.ts`.** RV-AC22 (`design_draft.md:401`) requires "Affected existing Linux provider/preflight/ownership/evidence/**comparison**/Autoverse contract suites remain passing at the exact pair".
  - **No rule permits pre-existing browser failures.** Neither `contracts/linux-regression-selection.md` nor any amendment has a rule for them. For Python, A-002 provides K-entry matching by ID, type, message and location; the browser selection has no equivalent baseline. The selection contract's own Python commands use `check=True`.
  - **The base classification has a limitation that the new records drop.** `stv-t010/README.md:119` says: "the base run used the candidate `.venv` (SDK `ba3439a7`), and children started with `-I` import the candidate's editable install". Neither `rv-ac22-browser/README.md:46` nor either `validation.md` repeats it. The strict-mode duplicate-button failures come from the base frontend build, so they are plausibly pre-existing. Whether the recorded-run picker order (the `toHaveValue` failures) depends on backend code that the base run took from the candidate is **unconfirmed**.
  - **Consistency with prior records:** the classification "10 pre-existing at base `00569aa`" is the same as in the earlier RV-AC22 notes and in RV-T001's treatment of A2-K5. It has always been an author classification, and no user acceptance of it is recorded. The new wording "partial only for live Autoverse and Windows" goes further: it drops the failures from the list of partial reasons.
  - **The Studio selection was substituted, not run.** The 81-selector Studio selection was not run as its own command on the exact pair; the full-suite result is used instead. I mapped all 81 selectors onto `a002-s-r/reports/a3-full-run2.xml`: 129 testcases, 128 passed, 1 failed (A2-K5), none missing. The claim is correct, but the substitution itself is not stated as a deviation from "run only the exact selectors" (`acceptance.md:61`).
- **Failure scenario:** at RV-T006 the user reads "RV-AC22 partial only for live Autoverse and Windows" and accepts. The user never explicitly dispositions:
  - that 4 comparison-suite and 6 frozen-input-inspection browser tests fail on the delivered pair;
  - that the "pre-existing" basis rests on a base run with a disclosed import-mixing limitation.

  The project rule "failed evidence cannot support acceptance" (AGENTS.md) is then satisfied only implicitly.
- **Suggested fix (records only, no re-run):**
  - Restate RV-AC22 in both `validation.md` files, both `traceability.json` files and the browser README. For example: "PARTIAL: live Autoverse and Windows NOT_RUN; residuals pending explicit user disposition: 10 browser failures (titles listed), classified pre-existing at `00569aa` (limitation: the base run's `-I` children imported the candidate install), and A2-K5".
  - State the full-suite substitution for the 81 Studio selectors, with the 128 + 1 mapping.
  - Carry these residuals into the RV-T006 acceptance request as explicit items.

### T10R3-02 — Nit — E2 is applied to the RV-AC22 browser sets, which its text does not cover

- **Where:** platform `egm/amendments/A-002.md:761` ("Gate (applies to §9 item 3 and to the STV-T010 owner/native execution set)"); Studio `rv-ac22-browser/README.md:3,13,34`; both `validation.md` RV-AC22 sections ("Gate: A-002 errata E1 and E2").
- **Evidence:** browser set 1 was labelled VOID under E2. Its peak load1 was 17.11, with 25 samples above 8.0. E2's text does not extend to the browser selections or hardware specs, and no record says it was extended by analogy. Set 1's results equal set 2's exactly, so the voiding had no effect on the result:
  - b0: 128 passed;
  - c1: the same 67 passed and 10 failed;
  - c2–c6: 13/4/4/34/1, all passed.
- **Failure scenario:** a reader or the user cannot tell under which accepted rule set 1 is excluded. A future set voided under an unstated scope could hide a different outcome.
- **Suggested fix:** record the extension, either as an E2 scope note or in the RV-T006 list of items to accept, and keep the statement that set 1's outcome was identical.

### T10R3-03 — Nit — Small differences between E2's text and the wrapper

- **Where:** Studio `a002-s-r/scripts/gate_run.py:32,39-51,68,156`; `rv-ac22-browser/scripts/browser_gate.py:30`; platform `A-002.md` E2 items 1 and 3.
- **Evidence:**
  - **npm check is narrower than E2.** E2 requires no "pytest, Playwright, **npm** or Renode process of this work's other worktrees or build root". The wrapper checks npm/node/npx only for the `studio-dx` worktree (`DX`). pytest, Playwright and Renode are checked build-root-wide (`run_r1.classify_all`).
  - **Repeat caps are not in E2.** E2 says a void run "is repeated under the same gate", with no cap and no gate timeout. The wrappers cap at 4 (§9) and 3 (browser) runs, with a 3 h wait timeout.
  - **E1 overlap is not part of the verdict.** The gate verdicts use load only; E1 process overlap during the run is sampled but not evaluated. I checked it manually: `ours` = 0 in all 254 (§9 run 2) and 168 (set 2) samples.
- **Failure scenario:** none occurred. A future run could start beside an npm process of another worktree, or end with every run void, and the rule would not say what follows.
- **Suggested fix:**
  - align E2's wording with the implemented checks, or widen the npm check;
  - state the repeat cap and timeout, and that all-void means "not run" (no pass);
  - make E1 overlap during the run an explicit verdict field.

### T10R3-04 — Nit — "A-008 bounds the flake only at moderate load" contradicts the data it cites

- **Where:**
  - platform `egm/amendments/A-008.md:11` ("only at moderate load (load1 ≥ 8: 17 of 33 … missed)"), `traceability.json:1561`, `validation.md:122`;
  - Studio `validation.md:137`, `traceability.json:900`;
  - `stv-t010-r4/README.md:38`, `stv-t010-r4/candidate-evidence-manifest.json:29`, `stv-t010-r3/SUPERSEDED.md:8`.
- **Evidence:** the data shows the flake is bounded only at **low** load (0/12 misses at load1 2.16–3.92), and **not** at load1 ≥ 8 (17/33). Round 2 noted that load1 ≈ 12 on 32 CPUs is "moderate" to many readers. The sentence in A-008.md, which the user is asked to accept, reads as the opposite of the data.
- **Suggested fix:** for example, "A-008 bounds the flake only at low load (observed load1 2–4); at load1 ≥ 8 about half the attempts miss". Apply it as an additive erratum line where the text is hash-locked.

### T10R3-05 — Nit — Per-task entries and review rows were not brought forward to S-R, §9 and the browser clause

- **Where:**
  - Studio `tasks.md:219` (STV-T010 entry): it cites only "A-002 §9 item 3 passed on r1 `831282f8`" and evidence `stv-t010-r4/`; it does not mention the S-R §9 repeat or `rv-ac22-browser/`.
  - platform `tasks.md:101-105`: the STV-T010 entry ends at r4.
  - Studio `validation.md:177` and platform `validation.md:146`: "browser … exact-pair clause is NOT_RUN". This is superseded by the next section, but has no forward note.
  - both `review.md` files: "A review closure of r4 is still required", with no mention of the S-R/§9 and browser evidence.
  - platform `traceability.json` RV-T006 note: it names the "S-R/section 9 evidence" review but not the browser bundle.
  - platform `traceability.json` RV-T001 `status_note_20261129` has a leading space.
- **Suggested fix:** update the two STV-T010 entries and the review rows with this round, and add a one-line forward note at `validation.md:177`/`:146`.

### T10R3-06 — Nit — Browser-bundle binding and the residual-PID disclosure

- **Where:** `rv-ac22-browser/README.md:21`, `set*/run/`; `a002-s-r/README.md:70-74`; Studio `validation.md` §9 "Redaction" bullet.
- **Evidence:**
  - **Installed SDK not recorded in the bundle.** The browser bundle has no import-identity or installed-SDK witness of its own. It cites `../a002-s-r/gate/import-identity.txt`, recorded at 12:03Z, while the sets ran 13:39–14:36Z.
  - **Platform state recorded only before.** There is `platform-git-before.txt` but no `platform-git-after.txt`.
  - **The PID disclosure is incomplete.** It says that the hash-locked `stv-t010/reports/full.xml` and `stv-t010-r1/reports/full.xml` "each still contain three such PIDs". I confirmed 3 PIDs in each. Each also still contains two `createTime` epoch values, which the disclosure does not mention.
  - **PIDs are not sensitive.** PIDs and create times of short-lived test processes are not secrets. A-002's redaction rule covers paths, accounts and host names, not PIDs, so disclosing instead of rewriting is adequate.
- **Suggested fix:**
  - in future bundles, record the import identity and the platform state after the run inside the bundle;
  - extend the disclosure sentence to "three PIDs and two process create times each".

## Closure of round-2 findings

| Id | Verdict | Basis |
| --- | --- | --- |
| T10R2-01 | **Resolved** (E2 pending user acceptance; residual wording T10R3-04) | See below. |
| T10R2-02 | **Resolved** | r4 README, `SUPERSEDED.md` and both `validation.md` files correct all three statements: `o` failed on `childState`, `o2-2` was 9.99 s against 9.5 s, and the native cause is "unconfirmed". `81a03184` adds `**observed` (`state`, `stopReason`, `reasonCodes`, captured before any assertion) to the failed-attempt record. It is test-only, the retry rule is unchanged, and there are no key collisions. The probe XML shows `{"outcome":"failed:AssertionError","state":"stopped","stopReason":"completed","reasonCodes":[]}` and an immediate failure. |
| T10R2-03 | **Resolved** (follow-on staleness T10R3-05) | Studio `traceability.json` `assembled_pair_runtime_verification_20261129` and `runtime_tests_20261129` name r3/r4, the `ed78dd1f` results and the final pair. Both `tasks.md` status lines name r2–r4. |
| T10R2-04 | **Resolved** | The A-008 erratum (platform `A-008.md:11`) and the r4 README record the 19 s order inversion; history is not rewritten. The r4 probe is bound to `probe/git-state.txt`: HEAD `81a03184`, porcelain 0 before and after. |

**T10R2-01** is resolved as follows:
- **Disclosure:** the aborted `9ca16354` run is now disclosed accurately in the r4 README (table matches the consoles), `SUPERSEDED.md`, the r4 manifest `priorRunsCorrected`, both `validation.md` files and both `traceability.json` STV-T010 notes.
- **Recount:** I recounted every `A-008 sampling attempt` line in the r3 consoles.
  - load1 ≥ 8: **17 of 33** missed (load1 8.25–38.06);
  - aborted run: **2 of 6** variant executions exhausted all three attempts;
  - load1 < 8: **0 of 12** missed (2.16–3.92).

  This is exactly as stated. The difference from round 2's 35 attempts (two unrecorded) is explained.
- **Assessment withdrawn:** "removes the flake" is withdrawn.
- **Gate:** the objective pre-declared gate is E2.

## Erratum E2 and the gate (check 2)

- **Precise and checkable:**
  - start: load1 and load5 ≤ 6.0, plus a process condition;
  - sampling: every 10 s into a hashed log;
  - void: any load1 sample > 8.0;
  - counting: the run counts as is otherwise, and the void label comes from the load log only.

  All four are mechanically decidable from the retained logs.
- **Faithful implementation** (`gate_run.py`, byte-identical in both bundles; `browser_gate.py` imports its `LoadLog`, `wait_gate`, `VOID_ABOVE` and `START_MAX`):
  - the gate opens only on `not ours and not dxNode and load1 <= 6.0 and load5 <= 6.0`;
  - `void = peak is None or peak > 8.0`, computed from `log.samples` alone;
  - `check` runs on every run regardless of void, and both results are retained;
  - the loop `break`s on the first non-void run, so a counting run, pass or fail, ends the sequence;
  - the `HOST-RESERVED` marker is written first and removed in `finally`.

  The deviations are T10R3-03.
- **Applied identically** to §9 runs 1 and 2 and browser sets 1 and 2: same constants and code, and the same `wait_gate` and `LoadLog`. Log hashes recomputed:

  | Log | SHA-256 |
  | --- | --- |
  | §9 run 1 | `3c7c34b7…1873` |
  | §9 run 2 | `88fb1b93…6f3d` |
  | browser set 1 | `748aa732…39c1` |
  | browser set 2 | `abdf3d2c…f453` |

  Each equals its gate JSON and README.
- **Void labels honest:**
  - **§9 run 1:** load1 > 8.0 only at 12:30:14, 12:30:24 and 12:30:34Z (8.68/9.81/8.45), with `ours` 0 in all 253 samples. Its `check` exited 0 and this is disclosed.
  - **Browser set 1:** 25 samples above 8.0 from 13:57:34 to 14:01:36Z (peak 17.11), `ours` 0. Its results are identical to set 2's.
- **Selection-bias assessment:**
  - **Rule:** voiding is outcome-blind by rule and by code. The wrapper starts automatically on the gate and stops at the first counting run. A failing valid run cannot be voided except by a load spike, which the operator cannot select after the fact.
  - **Scratch area:** `scratch/stv-t010-sr/` contains exactly one §9 output tree (runs 1–2) and one browser tree (sets 1–2). Their timestamps chain tightly to the commits: S-R commit 12:02:39Z → marker 12:03:31Z; records 13:34:50Z → marker 13:35:55Z. This leaves no room for an unretained run in the inspected area. A run outside this area cannot be excluded by inspection.
  - **Gate working as intended:** the gate visibly waited out this work's DX-stream Playwright processes at 12:03:31Z and 13:35:55Z.
  - **Structural point for the user:** voiding high-load runs systematically removes runs that are more likely to fail on timing-sensitive tests. That is E2's declared purpose, but it makes the §9 pass a statement conditional on load1 ≤ 8. The A-008 node's behaviour above that load (≈ 1/3 variant failures at load1 ≈ 12) is a residual. See the acceptance list.

## S-R re-pin (check 3)

- **F and §7.1:**
  - F = `6b8c5367` (12:01:11Z) descends from `12d53f2fb`, the last platform commit outside `specs/024-rtl-verification-studio/`.
  - `git diff --name-only F 97063d5fd` lists only `specs/024-rtl-verification-studio/{tasks.md,traceability.json,validation.md}`.
  - `git diff --name-only 18e26bcb 475fd78e` outside `evidence/` lists only the three `specs/002-…` records files.
- **§7.3 guards** (re-run read-only): both ancestry checks, the native-bridge guard and the SDK-input guard all exit 0. The retained `s-r/guards.txt` was written at 12:01:24Z, after F.
- **§8 stop rules 4 and 5:**
  - the pre-S-R guide (`76528f36`) has SHA-256 `89211a31…55e5`;
  - each `guide-g<n>.old` occurs exactly once;
  - the mechanical re-application of rows 1, 3, 4 and 6 is byte-equal to `18e26bcb` for the guide, `baseline.md` (2 occurrences), `pyproject.toml` and `xdl/__init__.py`;
  - the numstat is 4/4, 1/1, 48/26, 1/1, 1/1 and `uv.lock` 2/2, plus the records file;
  - the `uv.lock` diff is exactly the two `xverse-xdl` lines with the canonical URL;
  - `sha256(uv.lock)` = `2ccd34a8…9dc2` = the config `lockFiles` value;
  - the A-002 `SHA256SUMS` verifies.
- **Not independently recomputed:** the `implementationDigest` `16fed82d…12d8`. It requires executing `descriptors()`. It is consistent with `s-r/row5.txt` and with the checker's `"valid": true`.
- **Installed SDK and environment:** `gate/import-identity.txt` shows Studio imported from the checkout, Python 3.13.13, pytest 9.0.2, and `direct_url` `commit_id` = F.
- **Records:** the Studio records file in the S-R commit has the full F, the guards and the §7.4 argv. The RV-T001 platform note is in `a4a9d26dc` (a separate records commit).

## §9 on the final pair (check 4)

- **Item 3 run 2:**
  - Checkout: `18e26bcb`, clean before and after.
  - argv: `pytest-argv.json` = `-m pytest -q -p no:cacheprovider -o xfail_strict=true -rfE --owned-failure-dir … --deselect X1 --deselect X2 --junitxml=… tests` (X1/X2 = the two frozen Windows functions).
  - pytest exit 1; `verdict.exit` 0; `pass: true`; `reasons []`.
  - `matched` = A2-K1..K9 by testcase ID; `unmatched`, `knownPassed`, `knownAbsent` and `knownNotRun` are empty; `transientCandidate` false.
- **My JUnit parse of the redacted report:**
  - 2265 testcases (suite `tests` = 2265): 2240 passed, 9 failed, 16 skipped (all `test_windows_managed_io_native`), 0 errors;
  - the failure set equals r1's;
  - against `stv-t010-r1/reports/full.xml` (2264), the only added testcase is `tests.integration.test_hardware_rerun::test_fake_child_prepare_task_refusals_are_retained_with_their_code_and_reason` (the T10-04 test), and none was removed;
  - A-008: both variants passed on attempt 1 (4.927 ms and 3.869 ms).
- **Run 2 load log:**
  - 254 samples, 12:49:26–13:31:52Z, run 12:49:26–13:31:57Z;
  - load1 1.50–5.23, load5 ≤ 4.17;
  - `ours` 0; external processes in 156 samples (renode 96, pytest 88);
  - SHA-256 `88fb1b93…6f3d`, as recorded.
- **Items 1, 2 and 4:**
  - item 1: the six A2-E files with the §9 prefix: exit 0, JUnit 113 passed;
  - item 2: exit 0 with `"valid": true`;
  - item 4: `tsc --noEmit`, exit 0.

  They ran after the process gate (not load-gated, as E2 states).

## Evidence integrity and sanitization (check 6)

- **SHA256SUMS** verify for `stv-t010-r4/` (7), `a002-s-r/` (72), `rv-ac22-browser/` (145), `stv-t010-r3/` (158), `stv-t010-r2/` (90), `stv-t010-r1/` (272) and `stv-t010/` (287). File sets equal the lists, except the later, documented `SUPERSEDED.md` files.
- **Review copies:** `reviews/reports.sha256` verifies. The review copy of round 2 is byte-equal to the build-area original (`76ad5854…2e`).
- **Binding:**
  - `a002-s-r` is bound to Studio `18e26bcb` (clean) and F;
  - `rv-ac22-browser` sets are bound to Studio `9baece30` (clean before and after) and platform `c3b6d7651` (clean before);
  - the six browser files' SHA-256 at `9baece30` equal the ledger values;
  - the manifest results equal the reports: set 1 and set 2 each have b0 128, c1 67/10, c2 13, c3 4, c4 4, c5 34 and c6 1.
- **Sanitization:** the new bundles contain no `/media/`, `/home/`, account, author e-mail, volume ID, build-area name or host name, other than regex literals in `sanitize.py`.
  - The only IPs are `127.0.0.1` launcher URLs.
  - "token" hits are the launcher's notice that a token is in a local `bootstrap.json`; no value is present.
  - "password" or "secret" hits are test names.
  - `a002-s-r` reports carry `<pid>`/`<create-time>` placeholders.
  - The residual-PID disclosure: see T10R3-06.

## Records consistency and open items (check 7)

- **Consistency:** the Studio and platform records agree on F, `18e26bcb`, `9baece30`/`c3b6d7651`, run 1/set 1 void and run 2/set 2 counting, and the counts.
- **No overclaim:**
  - STV-T010 is `[ ]` in both repositories;
  - RV-T006 has not started;
  - "No aggregate case is closed and no user acceptance has occurred" is kept;
  - A-002 (E1, E2)..A-008 and the exact pair are listed as pending explicit user acceptance.
- **Open items** are stated accurately in the a002-s-r README, the manifests and both `validation.md` files:
  - live Autoverse NOT_RUN (no enrolled demo installation);
  - Windows NOT_RUN (ADR-0069);
  - fresh HTTPS-only installation NOT_RUN until F is published;
  - real Palladium (M3b) and the A-004 trace-coverage limits NOT_RUN.
- **Exceptions:** T10R3-01 (RV-AC22 "partial only" wording) and T10R3-05 (stale per-task entries).

## Items requiring explicit user acceptance (RV-T006)

1. **Amendment A-002**, including its S-A/S-R procedure and K1–K9 baseline, with:
   - **erratum E1** (process scope; foreign load is non-invalidating);
   - **erratum E2** (numeric load gate and void rule), including its application by extension to the RV-AC22 browser sets (T10R3-02) and the wrapper deviations (T10R3-03).
2. **Amendments A-005, A-006 (allowlist deviations), A-007 (Autoverse cancellation test timing) and A-008 (sampling-gap retry)**, including the A-008 ordering erratum. A-001 is already user-accepted; A-003/A-004 and errata E-1/E-2 were author-accepted under the autonomy instruction. Confirm whether the user wants to ratify those as well.
3. **The exact pair:**
   - Studio `475fd78e` on `feature/002-hardware-verification-workbench` (verified tree `18e26bcb`; `9baece30`/`475fd78e` add only `evidence/` and `specs/`);
   - platform F `6b8c536715af8a978615fcfba9638855fc137e21`, presented as `97063d5fd` (a specs-only descendant).
4. **Residual test failures on the exact pair, accepted as pre-existing:**
   - A2-K1..K9 in the full suite, including A2-K5 in the 81-selector Studio selection;
   - the 10 browser-selection failures (6 frozen-input-inspection, 4 recorded-comparison), classified pre-existing at `00569aa`, with the base-run limitation (T10R3-01);
   - the substitution of the full-suite result for a separate run of the 81-selector Studio selection.
5. **Load-conditional verification:** the §9 pass holds at host load1 ≤ 8. The A-008 node still exhausts its retries in about 1/3 of variant executions at load1 ≈ 12.
6. **NOT_RUN residuals:**
   - live Autoverse;
   - Windows (hold under ADR-0069);
   - fresh HTTPS-only install (until F is published; the guide states F is unpublished);
   - real Palladium (M3b);
   - native cancel-before-trace-close;
   - live resync during an active hardware run;
   - natively complete trace coverage (A-004).
7. **Disclosed, not rewritten:** the three PIDs and two create times in each of the hash-locked `stv-t010/` and `stv-t010-r1/` full reports.

## Counts

Blocker/Major/Nit = 0/1/5

## Verdict

- **Round-2 closure:** **closed.** T10R2-01..T10R2-04 are resolved.
- **S-R, §9 and E2:** the S-R re-pin, the §9 repeat and the E2 gate are sound. I found no selection bias and no evidence-integrity issue.
- **STV-T010 round 3:** **not closed** because of T10R3-01 (Major). The fix is records-only: restate RV-AC22's status with the 10 browser failures and A2-K5 as explicit residuals, carry the base-run limitation, and state the selection substitution. No re-run is needed.
- **Readiness:** the M2 candidate (Studio `475fd78e`/`9baece30` over `18e26bcb`; platform `97063d5fd` over F) is **not ready for RV-T006 until T10R3-01 is repaired**. After that repair, which can be confirmed by a narrow records re-check, it is ready to present with the acceptance list above. The Nits may be fixed in the same records pass or carried as disclosed items.
