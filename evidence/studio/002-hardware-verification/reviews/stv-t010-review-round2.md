# STV-T010 independent read-only review — round 2 (closure review of successors r2 and r3)

**Targets:**
- Studio `feature/002-hardware-verification-workbench`, range `65b37f90..7bcc0650`:
  - r2: `026f1f68` (code and tests), `c7efa61c` (evidence `stv-t010-r2/`, review copies), `3fb39fd4` (records);
  - r3: `9ca16354`, `a245886a`, `ed78dd1f` (A-008 test edits), `81517b09` (evidence `stv-t010-r3/`, `stv-t010-r2/SUPERSEDED.md`), `7bcc0650` (records).
- Platform `feature/024-rtl-verification-studio`, range `6a61d7d27..f84d51767`: `601acd017` (A-002 erratum E1), `f00552dd3` (A-006/A-007 text, allowlist), `aefaa9eb6` (records), `6993b6881` (A-008), `a744e28e0` (A-008 allowlist row), `f84d51767` (records).
- Round-1 report: `evidence/reviews/stv-t010-review-round1.md` (SHA-256 `0c328cb8…c9cc337`, byte-equal to the Studio review copy).

**Reviewer statement:** fresh-context, independent and read-only. Only committed content was inspected. Both worktrees were clean at `7bcc0650` and `f84d51767`. Nothing was modified, committed or executed from project files. No pytest, Renode, Verilator or other test suite was run. The checks were:
- `git` log, diff and show;
- `sha256sum -c` on the evidence bundles;
- small `python3 -I -c` scripts written by the reviewer to parse JUnit, manifests, concurrency samples and the allowlist and indexes.

The project's own `a008_index.py` and `failure_signatures.py` were read but not executed.

**Date:** 2026-11-29.

## Summary

- **Round-1 findings:** all eight are resolved. T10-01 is resolved by erratum E1, pending user acceptance.
- **Allowlist row and hash:** correct, and reproducible statically.
- **Evidence integrity:** the r2 and r3 bundles verify. The acceptance claims are bound to `ed78dd1f` + `a744e28e0` and were made at load1 2.3–3.9, with no process of this work or external process present.
- **A-008 code:** the test edit implements A-008 exactly. I found no masking path:
  - every non-gap assertion runs on every attempt and is re-raised;
  - observed inspection violations fail at once;
  - each attempt uses its own data root;
  - leftover descendants fail the next attempt's entry assertion.
- **Major T10R2-01:** the r3 records omit what the aborted `9ca16354` run actually showed. With the same retry rule, the node **exhausted all three attempts in 2 of 3 runs at load1 ≈ 12–14**. The records therefore overstate A-008 ("removes the sampling-gap flake"). The S-R risk statement ("run it at moderate host load") is neither checkable nor sufficient.

## Findings

### T10R2-01 — Major — The aborted r3 run's A-008 failures are undisclosed; the assessment and S-R risk statement overclaim

- **Where:**
  - Studio `evidence/studio/002-hardware-verification/stv-t010-r3/README.md:51` ("stopped by the author after the testcase-property issue was found; partial logs only"), `:58` ("A-008 removes the sampling-gap flake"), `:61` ("run it at moderate host load").
  - `stv-t010-r3/candidate-evidence-manifest.json:39` ("stopped by the author (testcase property under xunit2)").
  - Studio `specs/002-hardware-verification-workbench/validation.md:127,129`; platform `specs/024-rtl-verification-studio/validation.md:112,114`. Both carry the same text, including "At normal load everything passed".
  - Studio `traceability.json` STV-T010 `status_20261129`; platform `traceability.json:1560` ("under external overload … startup-budget timing failures remain"). Neither mentions the gap risk.
- **Evidence:** in the retained bundle, `prior-aborted-9ca16354/commands/n-a008-node-{1,2,3}/console.log`. The run was on clean `9ca16354` with platform `a744e28e0`, with external pytest present and load1 11.5–14.6. Commits `9ca16354` → `ed78dd1f` change only the recording, not the retry rule: verified by `git diff 9ca16354 ed78dd1f`.

  | Run | `poll-and-irq` gaps (ms) | `irq-disconnected` gaps (ms) | Exit code |
  | --- | --- | --- | --- |
  | n1 | 11.3, 11.8, 6.5 (passed on attempt 3) | 10.6, 10.5, 8.4 (passed on attempt 3) | 0 |
  | n2 | 10.2, 11.8, 10.8: **all 3 missed, test failed** | 9.7 (passed) | 1 |
  | n3 | 10.9, 10.2, 10.6: **all 3 missed, test failed** | 10.1, 7.8 (passed on attempt 2) | none recorded; aborted after its summary "1 failed, 1 passed" |

  - In this run, 11 of 16 attempts missed the bound. Over all retained A-008 attempts at load1 ≥ 8 (aborted, `prior-a245886a` n/o/o2), 17 of 35 missed. At load1 2–4 (final `ed78dd1f` run), 0 of 12 missed.
  - The README's later stop reason is plausible: the n-runs' XML lacked the property, and `a245886a` came 3.5 min later. But it is not the only notable outcome. "Partial logs only" hides two test failures of the node under review.
- **Failure scenario:**
  - The A-002 S-R §9 item-3 repeat is a ~49-min full run. Erratum E1 makes foreign load non-invalidating ("a timing-sensitive failure observed under recorded foreign load is still a failure").
  - At load1 ≈ 12, which many readers would call "moderate" on 32 CPUs, the per-variant chance of exhausting three attempts is material: about 1 in 8 at the observed miss rate of roughly 0.5.
  - Such a failure is unmatched (the node is not a K entry), so item 3 fails and S-R stops. The records lead the user to expect that A-008 has removed this risk.
  - Without a pre-declared load gate, the outcome invites a post-hoc validity decision. That is the pattern T10-01 objected to.
- **Suggested fix:**
  - **Disclose the run.** Describe the `9ca16354` run accurately in the README, the manifest `priorRuns` and both `validation.md` files: "n2 and n3 failed: poll-and-irq missed 10 ms on all 3 attempts at load1 ≈ 12; stopped afterwards".
  - **Correct the assessment.** For example: "A-008 removes the flake at low load (0/12 misses at load1 2–4). At load1 ≈ 8–15 about half the attempts miss, and 2 of 16 variant executions exhausted all attempts."
  - **Set an objective S-R gate before the run**, recorded with E1/A-008 for user acceptance. It needs:
    - a numeric start condition, for example load1 below a stated value sustained for N minutes, and no external pytest;
    - a stated handling if the load rises mid-run (abort and restart, versus the result stands).

    Otherwise, decide with the user whether A-008's parameters (number of attempts) or the bound itself need revisiting. Reflect the same in both `traceability.json` STV-T010 notes.

### T10R2-02 — Nit — Failure causes of the `a245886a` runs are partly misdescribed or not supported by retained evidence

- **Where:** `stv-t010-r3/README.md:49-50`; Studio `validation.md:124-125`; platform `validation.md:109-110`.
- **Evidence:**
  - **`o`: the startup-budget test did not exceed its wall-time bound.** In `prior-a245886a/reports/o.xml`, `test_startup_timeout_uses_one_aggregate_budget` passed the wall-time assertion and the state assertions. It failed at `facts["childState"] == "released"`, where childState was `None`: the patched 1.5 s budget expired before the CPU child was launched (`execution.py` returns `released` with no child). The time bound failed only in `o2-1` (17.1 s) and `o2-2`.
  - **The `o2-2` timing is misquoted.** The records say "12 s against 9.5 s". The asserted elapsed time was 9.99 s against 9.5 s; 12.1 s is the JUnit testcase duration.
  - **The native failure cause is unconfirmed.** The claim "two native runs ended `RTL_STARTUP_TIMEOUT`" cannot be checked from the bundle. The retained XML and console show only the truncated facts (`state 'failed'`, `capture None`). In `o2-1 [irq-disconnected]` the capture is `verified`, so the "same causes" claim for run 1 is not demonstrated. A late-retained capture after a startup timeout is possible (`_retain_late_markers`), but the evidence does not show it.
  - **The new failure record drops the reason.** The `ed78dd1f` attempt record keeps only `failed:<ExceptionType>`. A future immediate failure will likewise lack the product reason.
- **Suggested fix:**
  - Correct the three descriptions.
  - Mark the native cause "unconfirmed (reason codes not retained)".
  - Optionally, include `facts["stopReason"]` / `reasonCodes` in the A-008 failed-attempt record. This is test-only and within A-008's "outcome is recorded".

### T10R2-03 — Nit — Studio project-level traceability notes were not updated for r3

- **Where:** Studio `specs/002-hardware-verification-workbench/traceability.json:83` (`assembled_pair_runtime_verification_20261129`: "three Studio revisions (a0dcd109, 831282f8, 026f1f68)") and `:1503` (`runtime_tests_20261129`, which ends at the r2 "53 passed, 1 failed").
- **Related:** the top status lines of Studio `tasks.md:3` and platform `tasks.md` still say "(successor r2)". The STV-T010 task entries do name r3.
- **Evidence:** `ed78dd1f` is now a fourth executed Studio revision (A-008 node ×5, owner/execution 54, ruff). The r2 failure listed in `runtime_tests_20261129` is superseded per `stv-t010-r2/SUPERSEDED.md`.
- **Suggested fix:** add the `ed78dd1f` + `a744e28e0` results to both keys, and name r3 in the status lines.

### T10R2-04 — Nit — A-008 order of operations and probe binding

- **Edit committed before its allowlist row.** Studio `9ca16354` (2026-11-29 10:21:57Z) edits `tests/integration/test_renode_verilator_execution.py` under STV-T010 19 s before platform `a744e28e0` (10:22:16Z) adds STV-T010 to FILE-072. The amendment `6993b6881` (10:19:50Z) preceded both. Round 1 verified row-before-edit for A-007; here the order is reversed, though no run happened in between (the first r3 run started at 10:22:26Z).
- **Probes not bound to a revision.** The probes (`stv-t010-r3/probe/`) are described as run "on the working tree that became `ed78dd1f`", with no recorded HEAD or porcelain status. The logs' tracebacks show the `ed78dd1f` source (the `failed:` path), so the content is consistent. The binding is still by assertion, not by record.
- **Suggested fix:** record both points in the r3 README or the A-008 record. Bind future probes to a clean commit with a `git-state` file.

## Closure of round-1 findings

| Id | Verdict | Basis |
| --- | --- | --- |
| T10-01 | **Resolved** (pending user acceptance of E1) | See below. |
| T10-02 | **Resolved** | `026f1f68`: `sent.append(time.monotonic())` now precedes `atomic(...)`. The worker can observe the command only after the append, so `assert sent` cannot race. The bound covers the write. The A-007 addendum in `f00552dd3` records this within A-007's change. |
| T10-03 | **Resolved** | See below. |
| T10-04 | **Resolved** | See below. |
| T10-05 | **Resolved** | The A-006 `adapter.py` row, the allowlist `reason` and the traceability `allowlist_reason` all name `request_digest` (STV-T009, T9R2-04). |
| T10-06 | **Resolved** | Studio 001 `tasks.md` (additive paragraph) and `traceability.json` name A-007 and classify the node as a pre-existing host-sensitive flake that reproduces at `00569aa`. |
| T10-07 | **Resolved** (residual T10R2-03) | STV-T010 is unchecked in both repositories. Studio and platform `validation.md` give per-result executed revisions. RV-AC22's "exact pair" is deferred to the S-R repeat. |
| T10-08 | **Resolved** | See below. |

**T10-01:** E1 (`A-002.md:753`) scopes §9 to "no other pytest, Playwright or Renode process started from this work's worktrees or build root, and no other acceptance run". Foreign load is sampled and recorded, and a timing failure under foreign load still stands.
- **Clear and checkable:** this matches the runner's classifier (cwd or argv under the build root).
- **Recorded with load evidence:** a recount of `stv-t010-r1/commands/a3-full/concurrency.txt` gives 148 samples, 0 "ours" and 24 with external pytest, each with load1.
- **Pending acceptance:** E1 is listed as pending user acceptance everywhere (Studio and platform `validation.md`, `tasks.md`, `traceability.json`, review records, `stv-t010-r1/SUPERSEDED.md`). The r1 bytes are unchanged.
- **Hashes unaffected:** `A-002/SHA256SUMS` still verifies, and `A-002.md` is not hash-pinned anywhere in the platform tree.
- **Limits:** the classification itself cannot be audited from the retained counts. Its practical consequence for S-R is T10R2-01.

**T10-03:** quarantine entries now carry `{child, reason}`. `release_quarantined_exited` returns `held-refused` without calling `observe`, `stop` or `close` unless the reason is `CHILD_REGISTRATION_FAILED`. `register_child` raises only `CHILD_ALREADY_BOUND` or `CHILD_HANDLE_REUSED`, and both are held. The test asserts the held/closed split, `stops == []` for `reused-reference`, and that the quarantine is kept. Docstrings and the `execution.py` comment are aligned.

**T10-04:** the run's reason token is the registry's reason (the test asserts `seen["failure"]`). The new test covers the five `prepare_task` refusals. For each one it asserts that the retained `{code, reason}` equals the Problem code, that nothing was acquired, and that there is no fence. The two refusal codes remain different by design and are documented: `FRESH_RUN_CODE` for a reused handle, `RTL_OWNER_RECOVERY_REQUIRED` for a registry fault.

**T10-08:** A-007 now names the separate index commit `1f3c4c75c`. The load median (5.09) and the missing a3 import-identity witness are recorded in `stv-t010-r1/SUPERSEDED.md`. `12d53f2fb` is named in the platform `review.md` row.

## Verified (no finding)

- **A-008 implementation** (`tests/integration/test_renode_verilator_execution.py:434-441`, `:498-552` at `ed78dd1f`) against `A-008.md`:
  - **Max 3 attempts:** `SAMPLING_ATTEMPTS = 3`.
  - **Gap-only retry:** the gap is evaluated after every other assertion of the attempt. `assert_clean(..., gap=False)` still asserts pid, `not errors`, `samples >= 5`, the published environment, at least 5 environs and the exact environment. Sockets and other descendants observed during sampling are in `errors` and fail at once.
  - **Immediate failure on anything else:** any other exception is recorded as `failed:<Type>` and re-raised (`except BaseException … raise`), so nothing is swallowed.
  - **The passing attempt meets 10 ms:** the loop exits only on `max_gap <= SAMPLE_SECONDS`, and the final `assert attempts[-1]["outcome"] == "passed"` rejects three misses.
  - **Every attempt recorded:** the record is written in `finally` as a testsuite property.
  - **No state leaks between attempts:**
    - each attempt has a fresh `tmp_path/attempt-N` data root and a fresh `launcher.main()`, owner and binding;
    - switch interval, GC and subreaper are restored in `__exit__`;
    - a gap-only miss already required `stopped` / cleanup `complete`, the `child-env` removed and the capture verified;
    - the next attempt's `__enter__` asserts `_descendants() == []`, so a leaked child fails at once instead of being retried.
  - **Leftover run directories:** previous attempts' run directories stay under `tmp_path`, but each is isolated per attempt.
  - **Probes:** the gap probe (bound 1e-9) produced three misses followed by a failure. The oracle probe produced one `failed:AssertionError` and an immediate failure.
  - **A-002 tool compatibility:** `failure_signatures.py` iterates only `testcase` elements, so the new `<properties>` element does not affect counting or signatures.
- **Allowlist (platform `a744e28e0` = `f84d51767`):**
  - `sha256(implementation-files.json)` = `8a5ab62c…e9fd` = `canonical_authority.allowlist_sha256`; at `f00552dd3` it is `2c92ebd6…8866`, as recorded.
  - Counts are 95/95/95, and the rows equal the planned files.
  - IDs run FILE-001..095. The following all equal values recomputed independently: `path_to_file` (repository-qualified), `file_to_*`, `task_to_files`, `requirement_to_files`, the per-task `planned_file_ids` and the per-case `planned_test_file_ids`.
  - FILE-072 has tasks STV-T004/STV-T010, adds RV-FR-016/018 (= `task_to_requirements[STV-T010]`) and RV-AC22, and carries amendment A-008.
  - `design_sha256` matches. No path is added, so the count of 95 in `START_HERE.md` stays correct.
- **Evidence integrity:**
  - `sha256sum -c` passes for `stv-t010-r2/` (90 entries; only the later `SUPERSEDED.md` is unlisted, as stated) and `stv-t010-r3/` (158 entries, set-equal to the files present).
  - `stv-t010-r2/` bytes are unchanged between `c7efa61c` and `7bcc0650`, apart from the added `SUPERSEDED.md`.
  - In the r3 manifest, all 7 commands' argv, exit code and retained console SHA-256/size match.
  - `run/git-before` and `run/git-after` show `ed78dd1f` clean. `platform-git` shows `a744e28e0` clean.
  - JUnit: n1–n5 have 2/2 passed, all on attempt 1 (max_gap 3.0–5.0 ms); `o` has 54 passed, 0 failed (gaps 3.0 and 5.4 ms).
  - All 13 r3 concurrency samples show no "ours" or external process, with load1 2.29–3.88.
- **Prior runs:** `prior-a245886a/` (HEAD `a245886a`, clean) and `prior-aborted-9ca16354/` are labelled "not acceptance inputs", and no acceptance claim cites them. Their honesty issues are T10R2-01 and T10R2-02.
- **r2 results carried to `ed78dd1f`:** between `026f1f68` and `ed78dd1f`, the only change outside `evidence/` and `specs/` is the A-008 test file, which the A-007 node, `test_hardware_rerun.py` and ruff-on-r2-files commands do not select.
- **Sanitization:**
  - r2, r3 and the review copies contain no `/media/`, `/home/`, account, author e-mail, volume ID or host name. `hostname` is `host-redacted`, and the pytest base directory is `pytest-of-<user>`.
  - No bootstrap or CSRF token value is present.
  - The only IP is loopback `127.0.0.1:8765`, which the test launcher prints. The only hex values are Python object addresses; no PIDs appear.
- **Review copies:** `reviews/reports.sha256` verifies. `stv-t010-review-round1.md` and `autoverse-cancel-regression-investigation.md` are byte-equal to the DX-area originals.
- **No acceptance overclaimed:**
  - Studio and platform STV-T010 are `[ ]` with `PASS_TASK_LOCAL_PENDING_REVIEW_CLOSURE` / "pending closure of its review".
  - RV-T006 has not started.
  - A-002 (with E1)..A-008 and the exact candidate are listed as pending explicit user acceptance.
  - No merge or aggregate-case closure is claimed. Windows and live Autoverse are NOT_RUN.

## Counts

Blocker/Major/Nit = 0/1/3

## Verdict

**Not closed.** T10-01..T10-08 are resolved, and the A-008 code, allowlist and acceptance-bound evidence are sound. T10R2-01 (Major) must be repaired before closure: disclose the aborted-run failures, correct the A-008 assessment, and define an objective load gate or decision for the S-R §9 repeat. A re-review can be limited to the records and evidence text, unless the fix changes A-008 parameters.
