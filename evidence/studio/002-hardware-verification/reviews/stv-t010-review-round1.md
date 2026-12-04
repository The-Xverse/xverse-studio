# STV-T010 independent read-only review — round 1

**Targets** (Studio `feature/002-hardware-verification-workbench` at `65b37f90`; platform `feature/024-rtl-verification-studio` at `6a61d7d27`):

1. STV-T009 repair r2: `19593d80` (code), `2474d15c` (tests), `bf6a0b1a` (evidence `stv-t009-r2/`). Repairs T9R2-01..03 of `stv-t009-review-round2.md` (SHA-256 `b38c2005…`).
2. STV-T010 cleanup `a0dcd109`: T7R5-01 (`stv-t007-review-round5.md`), T9R2-04, with tests.
3. A-007 test edit `831282f8` (`tests/contract/test_autoverse_platform_mode.py`). Amendment: platform `d20c2cb56`. Investigation: `evidence/reviews/autoverse-cancel-regression-investigation.md` (SHA-256 `60187827…`).
4. STV-T010 evidence and records:
   - Studio: `d16dd6ba` (`stv-t010/`, review copies), `32de24a2` (records), `ca661271` (`stv-t010-r1/`, `stv-t010/SUPERSEDED.md`), `65b37f90` (records).
   - Platform: `745f6edd3`, `6a61d7d27` (records), `1f3c4c75c` (indexes, 95 entries).
   - Also checked, because the r1 records rely on it: platform `12d53f2fb` (the RV-T003 test literal).

**Normative inputs:** platform `specs/024-rtl-verification-studio/`: `design_draft.md` §11/§12 (STV-T010 and RV-T006 rows, RV-AC22/23), `tasks.md`, `validation.md`, `review.md`, `traceability.json`, `implementation-files.json` and `egm/amendments/A-001..A-007`. A-002 §3, §4.0, §8, §9, §13 and its "Review closure" and "S-A acceptance run outcome" sections were read in full. Both `AGENTS.md` files.

**Mode:** read-only, committed content only. The trees were extracted with `git archive` into scratch. Scratch `scratch/rev-stv-t010/` was deleted afterwards. Both worktrees were clean, with HEAD unchanged, before and after the review. No pytest or browser run was executed. Two tools were run:
- `failure_signatures.py check`, a stdlib-only tool, on the retained XML;
- `ruff check` on the archived sources.

**Date:** 2026-11-29.

## Summary

| Severity | Count |
| --- | --- |
| Blocker | 0 |
| Major | 1 |
| Nit | 7 |

- **Code repairs.** T9R2-01, T9R2-02, T9R2-03, T7R5-01 and T9R2-04 are correct. The tests for T9R2-01/02, T7R5-01 and T9R2-04 are meaningful: each fails on the predecessor, and they drive the real seams. Residual gaps are recorded as Nits T10-03 and T10-04.
- **A-007 edit.** It matches the amendment and the investigation's proposed fix exactly. Every release, cleanup, child-exit, Argus and owner-record assertion is unchanged.
- **A-002 item-3 verdicts.** Both verdicts (r0 exit 1 and r1 exit 0) reproduce byte-for-byte from the retained redacted XML and argv with the unchanged A-002 tool. The argv is exact, K1–K9 match, the skip set is the recorded 16, and 2264 = 2235 + 29 with no S-A testcase absent.
- **Major T10-01.** The r1 run did not meet A-002 §9's isolation precondition ("no other pytest process on the host"). The runner narrowed the idle rule to "processes of ours" without a recorded decision, yet every record states item 3 **PASS** and calls the blocker resolved.

## Verdicts on the repaired findings

| Id | Verdict | Basis |
| --- | --- | --- |
| T9R2-01 | **Resolved** | `execution.py` `_start_cpu` sets `handle_refused = True` and `child_state = "unknown"` under the lock before calling the registry. It catches `Exception`, not just `ExecutionInputError`, and clears the marks only after a successful registration. Any registry fault therefore leaves `_release_child` → `unknown` and `_child_uncertain()` true, so staging is retained. SDK `start` runs dispatch under `_operations`, the same lock as `_expire`/`stop` → `_cleanup`, so the short gap between clearing the marks and assigning `self.child` cannot be observed by cleanup. Test case `registry-fault` raises `TypeError`. On r1 code the `TypeError` would escape with `child is None`, giving cleanup `released` and no quarantine, so the test's `cleanup == "unknown"` and quarantine assertions would fail. |
| T9R2-02 | **Resolved** (residual Nit T10-03) | The handle is kept in `owner.quarantine` with a bound of 128, and every quarantine also fences. Its pidfd is not closed. `release_quarantined_exited` closes a handle only after `observe() == "exited"`. Once `Popen.poll()` has a return code it is cached, so `stop()`'s internal `observe()` also returns `exited` and no `pidfd_send_signal(SIGTERM)` path is reachable. `close()` runs it. The test asserts all of the following: maintenance while running gives `{run: "running"}` with no stop; the stand-in exits by its own watchdog; maintenance after exit gives `closed-after-exit`; the only `stop` call observed `exited`; the quarantine ends empty; no descendant remains. |
| T9R2-03 | **Resolved** (residual Nit T10-04) | All five remaining `prepare_task` refusals now go through `_problem` → `record_refusal`, with reasons `ACTIVE_RUN`, `ALREADY_DISPATCHED`, `CLAIM_CAPACITY_EXHAUSTED`, `RUN_DIRECTORY_MISMATCH` and `SERVICE_ROOT_UNAVAILABLE`. The module docstring now states the three uses of `RTL_FRESH_RUN_REQUIRED`: never a transport `Problem`; the readiness diagnostic for `record-full`; `run.reason` on a pre-claim refusal. This matches README deviation 4 and A-005's scope note in `stv-t009-r2/README.md`. `stv-t009-r1/SUPERSEDED.md` corrects the r1 overclaim without changing r1 bytes. |
| T7R5-01 | **Resolved** | The always-true `or not roles` is gone. Under a record with no settled source there are now two branches. A missing or empty root (`availability: unavailable`, from `_source_projection`'s empty-root rule) gives "not retained yet". Members without a readable manifest (`available` / `invalid` / `incomplete`) give the new wording. The settled-record branch is unchanged. In the new test, the manifest-only cases fail on the previous reader, which emitted "not yet". Downloads stay non-served: 404 `RTL_ARTIFACT_UNAVAILABLE` for an absent root, 409 `RTL_ARTIFACT_MISMATCH` for members without a manifest. |
| T9R2-04 | **Resolved** (allowlist-description Nit T10-05) | `RenodeVerilatorAdmission.request_digest = bytes_digest(data)`. Here `data` is exactly the bytes `admit_dispatch` parsed (`adapter.py:400`; it is not reassigned before line 445), and `bytes_digest` is `"sha256:" + hex`. `request_lineage` compares the digest of the re-read bytes before parsing. A mismatch raises `ValueError`, which becomes `RTL_SOURCE_CHANGED` / `RUN_REQUEST_CHANGED`. The constructor at line 442 is the only one. The owner-seam case `requestRewritten` keeps run, operation, `snapshotId` and configuration and changes only the lineage keys, self-consistently. On the previous owner it would not produce `RUN_REQUEST_CHANGED`. `RunDriver`'s third plain read is recorded as a residual. |

## Findings

### T10-01 — Major — The r1 A-002 §9 item-3 "PASS" was obtained without the §9 isolation precondition, under a silently narrowed idle rule

- **Where:**
  - Studio `stv-t010-r1/README.md` ("Idle rule … External processes are recorded, not gated") and `scripts/run_r1.py` (`wait_idle_ours`, `classify_all`: "ours" means cwd or argv under the DX build root).
  - The records that state PASS or "blocker resolved": Studio `validation.md` r1 section, `tasks.md` STV-T010, `traceability.json` (STV-T010, M2, RV-AC22, `runtime_tests_20261129`, `assembled_pair_runtime_verification_20261129`); platform `validation.md` "STV-T010 successor r1", `tasks.md` STV-T010, `traceability.json` STV-T010 / M2 / RV-AC22.
- **Evidence:**
  - A-002 §9 says: "Run after S-A, and again after S-R, in the §3 environment, in a Git checkout of the candidate commit, **with no other pytest process on the host**."
  - The S-A outcome section applied this literally. An S-A run during which another agent's pytest overlapped was classified "**invalid (not a pass and not a regression finding)**". The decision then required item 3 to be repeated "on the final Studio candidate **on an idle host**".
  - The r0 runner (`stv-t010/README.md` "Idle-host rule") gated on "no process outside its own process tree". Platform `validation.md` (r0) says each stage "waited for an idle host (no foreign pytest/Playwright/Renode process)".
  - The r1 runner gates only on processes "of ours". `commands/a3-full/concurrency.txt` (148 samples, recounted) shows an external pytest in **24 samples** (12 pytest only, 10 pytest+Renode, 1 with 2 pytest, 1 with 3 pytest), from 09:23:09Z to 09:43:11Z. That is the last 20 minutes of the 49-minute run. A further 44 samples show only an external Renode process.
  - No amendment, erratum or decision records the change of the precondition's scope. The records disclose the overlap but still call the result "PASS" and remove "A-002 item 3" from the blocker list.
- **Why it matters:** A-002's pass criterion includes its run precondition, and the same precondition was used to invalidate the S-A run. Applying it only when a run fails is not consistent. The tool verdict itself is sound and reproducible (see Verified). External load makes a spurious failure more likely than a spurious pass, so the evidence value is probably high. But the acceptance decision belongs to the user. The same question will arise again for the S-R §9 repeat.
- **Repair (one of):**
  - Repeat item 3 on `831282f8` (or the next successor) while no other pytest process runs on the host, using the r0 rule.
  - Or record an explicit decision or A-002 erratum that defines the scope of the §9 isolation precondition and why a pass under external load is acceptable, for example "processes under this project's control". Present it for user acceptance with A-002.

  Until then, record item 3 as "`check` exit 0; §9 isolation precondition not met (external pytest in 24/148 samples); validity pending decision", and keep it listed as an open item.

### T10-02 — Nit — The A-007 timing marker is written by the cancel thread after the command write and is read without a join

- **Where:** `tests/contract/test_autoverse_platform_mode.py` (at `831282f8`): `cancel()` runs `atomic(...)` and then `sent.append(time.monotonic())`. The main thread checks `assert sent and time.monotonic() - sent[0] < 10` right after `run(demo)` returns. `cancellation.join` happens only in `finally`.
- **Evidence:** once the command file is renamed into place, the worker can observe it and finish cancellation, cleanup and evidence before the cancel thread is scheduled again to append. If that happens, `assert sent` fails spuriously. The cleanup and I/O in between make this very unlikely; the 20/20 + 20/20 runs and the a3 pass (7.18 s) did not hit it. It is still a host-scheduling race of the same kind A-007 removes.
- **Repair:** call `cancellation.join(timeout=…)` before the elapsed assertion, or take the timestamp immediately before `atomic(...)`. The second option is conservative: it measures from the start of the write.

### T10-03 — Nit — Quarantine maintenance may close a handle that, by its refusal reason, belongs to another run

- **Where:**
  - `owner.py` `quarantine_handle`, `release_quarantined_exited`, `close()`.
  - `execution.py` `_start_cpu`, whose comment reads: "A refused handle may be another run's original child: this run never retains, stops or releases it."
- **Evidence:**
  - For `CHILD_HANDLE_REUSED` the reference is already registered, so the object can be another run's `OwnedChild`. The owner quarantines it anyway. After that process exits, maintenance calls `child.stop()`, which closes `_pidfd` and sets `_closed`. That is "release" in the SDK's terms. This contradicts the comment above and `quarantine_handle`'s own docstring ("never signalled, released or adopted").
  - Maintenance holds the owner lock, while the owning run's `_release_child` holds its run lock. Both can pass `if self._closed` on an exited child and call `os.close` on the same descriptor number, which is a double close.
  - This is unreachable in practice, because references are fresh random identities per handle (round-2 analysis). The `registry-fault` case is this run's own new child, and for that case the quarantine is correct.
- **Repair:**
  - Close in maintenance only handles quarantined for `CHILD_REGISTRATION_FAILED`, or only handles whose reference is not bound to another fresh entry.
  - Align the docstring and comment ("its descriptor is closed only after an observed exit").

### T10-04 — Nit — T9R2-03 refusal records are untested, and refusal codes are inconsistent between the run and the owner record

- **Evidence:**
  - No test asserts `describe()["refusals"]` for `ACTIVE_RUN`, `ALREADY_DISPATCHED`, `CLAIM_CAPACITY_EXHAUSTED`, `RUN_DIRECTORY_MISMATCH` or `SERVICE_ROOT_UNAVAILABLE`. A repository-wide `git grep` at `65b37f90` finds these reasons only in product code and in admission and readiness tests, which do not read the owner record. The repair is correct by inspection only.
  - For `registry-fault`, the owner records `{code: RTL_FRESH_RUN_REQUIRED, reason: CHILD_REGISTRATION_FAILED}`, but the run fails with `RTL_SOURCE_CHANGED` / `CHILD_REGISTRATION_FAILED`.
  - Any `ExecutionInputError` from the registry, including `register_child`'s `CHILD_ALREADY_BOUND`, is labelled `CHILD_HANDLE_REUSED` on the run. This predates r2; the owner record keeps the precise reason.
- **Repair:**
  - Add one owner-seam case per new reason that asserts the retained `{code, reason}`.
  - Optionally, pass the registry's own reason through to the run reason.

### T10-05 — Nit — The `a0dcd109` change to `adapter.py` is outside the A-006 STV-T009 row description

- **Where:** platform `implementation-files.json` / `A-006.md`. The `adapter.py` row for STV-T009 reads: "advertise the generic rerun contract and derive `reruns_enabled` from the owner".
- **Evidence:**
  - `a0dcd109` adds `request_digest` to `RenodeVerilatorAdmission` and populates it in `admit_dispatch`. That is a new admission-binding responsibility. The path and task are allowlisted, so no new out-of-allowlist path exists.
  - `bf6a0b1a` itself deferred T9R2-04 because "the fix requires an `adapter.py` change".
  - The precedent is T7R4-04 (Nit), for which `db3f533fb` extended the A-006 text.
- **Repair:** extend the A-006 row and description: "STV-T009 (T9R2-04): carry the admitted `request.json` digest in the admission". Apply it with the next index update.

### T10-06 — Nit — The Studio 001 cross-reference is stale after A-007

- **Where:** Studio `specs/001-industry-agnostic-studio/tasks.md` and `traceability.json` `additive_feature_002_cross_reference`, written in `32de24a2` and not updated in `65b37f90`.
- **Evidence:**
  - The cross-reference says existing 001 tests were edited "only under platform amendment A-002 (A2-E1..E6)", and it lists the Autoverse node as "intermittent … (unclassified)".
  - `831282f8` edits the existing 001 test `tests/contract/test_autoverse_platform_mode.py` under A-007, and the investigation classifies the node as a pre-existing, host-sensitive flake.
  - Both 001 files are allowlisted to STV-T010 for this kind of additive cross-reference.
- **Repair:** make an additive update: "…and A-007 (`test_autoverse_platform_mode.py`, timing only; pending user acceptance)", and give the node's classification.

### T10-07 — Nit — The STV-T010 state is ahead of its done condition and differs between repositories; carried results are bound to another pair

- **Evidence:**
  - Design §11 gives the STV-T010 done condition as: "…exact source/evidence/**independent review records are complete**…".
  - Studio `tasks.md` checks STV-T010 `[x]` and calls r1 "verified". Both `traceability.json` files set `PASS_TASK_LOCAL`. Platform `tasks.md` keeps STV-T010 `[ ]`, although its STV-T007..T009 boxes are `[x]`.
  - Every record does say "pending the separate review", so this is wording and consistency, not a hidden claim.
  - A-002 items 1/2/4, the SDK/Studio/browser selections, m55-apb3 and the hardware browser specs were executed on Studio `a0dcd109` + platform `db3f533fb`.
    - The inference that they hold for `831282f8` + `1f3c4c75c` is sound. Checked: the Studio diff outside `evidence/` and `specs/` is only the A-007 file. The platform diff is `specs/` plus one line of `tests/test_rtl_verification_profile.py`. The compatibility checker does not hash that test.
    - However, RV-AC22 says "at the exact pair". Studio `assembled_pair_runtime_verification_20261129` names the r1 pair without saying that most of its checks ran on the r0 pair.
- **Repair:**
  - Keep STV-T010 unchecked, at "implemented / verification pending review", until this review's disposition is recorded, and align both repositories.
  - State the executed pair next to each carried result. The S-R repeat must re-execute on the final pair in any case.

### T10-08 — Nit — Small record inaccuracies

- A-007 says the index update lands "in the same records commit". It was applied in the separate commit `1f3c4c75c`, before the records commit `6a61d7d27`.
- `stv-t010-r1/README.md` gives a load1 median of 5.2. Recomputed from `concurrency.txt` it is 5.09; the minimum 1.93 and maximum 18.38 match.
- r1 retains no import-identity witness for the a3 run itself; only `n-base-import-identity.txt` exists. The a3 environment is inherited from `run_acceptance.studio_env`, which `stv-t010/run/a-import-identity.txt` witnessed for r0.
- The platform repair `12d53f2fb` is not named in any review obligation. This review checked it: `examples/rtl-cosim/m55-apb3/sim/renode_adapter.cpp:577` at `1f3c4c75c` is `bus.prst = &top.rst;`, the edit is one assertion literal, and the file is allowlisted to RV-T003.

## Verified (no finding)

- **A-007 edit against the amendment:** the edit has three parts, each matching the amendment.
  - (1) `entered.wait(5)` became `entered.wait(60)`.
  - (2) `started` was removed, and the bound is `time.monotonic() - sent[0] < 10`, with `sent` taken after the cancel-command write.
  - (3) `while True` became a 60-s bounded loop that raises `AssertionError`.

  The edit is byte-for-byte the investigation's "Minimal proposed fix". The unchanged assertions are: `MPX-START-CANCELLED`, cleanup `released`, router child exited, a `cleanup-outcome` record, and the `maestro.private.json` run ID. `git diff a0dcd109 831282f8` outside `evidence/` and `specs/` is only this file. `scripts/a007.patch` equals that diff (SHA-256 `e223fc65…`), and the patched file is `5a7f8568…`. The allowlist row (STV-T010, A-007, test-only reason) was committed (`1f3c4c75c`, 08:12:24Z) before the test edit (08:12:25Z).
- **A-002 item-3 argv:** `pytest-argv.json` is exactly `-m pytest -q -p no:cacheprovider -o xfail_strict=true -rfE --owned-failure-dir <…> --deselect X1 --deselect X2 --junitxml=<…> tests`. X1/X2 are the two frozen Windows-policy IDs, and the tool raised no `ARGV_*` or `ARGV_DESELECTION_CHANGED` reason. `run_r1.py` builds the argv from `ra.PFX` and passes the same list.
- **Verdict reproduction:**
  - The platform A-002 directory at `6a61d7d27` verifies against its `SHA256SUMS` and is unchanged since `0f20939a7`, the accepted successor 3.
  - From that directory, `python3 -I A-002/failure_signatures.py check --junit <retained full.xml> --argv <retained pytest-argv.json> --exit-code <retained exit> --baseline A-002/failure-signatures.json --scope full` gives:
    - **r1: exit 0, output byte-equal to `verdict.json`**: `pass: true`, reasons `[]`, 9 matched (A2-K1..K9), `unmatched`, `knownPassed`, `knownAbsent` and `knownNotRun` empty, errors 0, xfailed 0;
    - **r0: exit 1, byte-equal**, with `UNMATCHED_FAILURES`.
  - The redacted XML parses. Its `hostname` is `host-redacted`.
- **Counts and skip set:**
  - The XML has 2264 testcases, 9 failed, 16 skipped and 0 errors, which matches the console summary "9 failed, 2239 passed, 16 skipped, 2 deselected".
  - Compared with the S-A item-3 XML (platform `evidence/a002-s-a/item3-full/junit.xml`, 2235 cases): no S-A testcase is absent, and the 29 new IDs are all in `tests.integration.test_hardware_artifacts`, including the four `test_unsettled_root_wording…` cases.
  - The r0 and r1 ID sets are equal. The skip set is exactly the 16 `tests.platform.test_windows_managed_io_native::*`, equal to S-A.
  - The re-recording is within A-002's allowance (A2R4-05 and the S-A outcome).
- **A-007 node runs:** `n-summary.json` shows 20/20 base (detached worktree of `00569aa` plus the patch; the import identity points at that worktree) and 20/20 candidate, both with a median of about 8.0 s (7.0–9.1). load1 ranged 4.46–10.20 (base) and 4.31–10.26 (candidate), as stated.
- **Platform indexes at `6a61d7d27`, checked independently:**
  - `implementation-files.json` has 95 entries, `planned_files` has 95, and `counts.planned_files` is 95.
  - The SHA-256 of the allowlist bytes equals `canonical_authority.allowlist_sha256` (`a3c6c735…c660`).
  - Rows equal the planned files (repository, path, action, tasks, reason), and the IDs run FILE-001..095 in sequence.
  - `path_to_file`, `file_to_tasks`, `file_to_requirements`, `file_to_cases`, `task_to_files` and `requirement_to_files` equal the values recomputed from the planned files, as do every task's `planned_file_ids` and every case's `planned_test_file_ids`.
  - FILE-095 has requirements `RV-FR-016`/`RV-FR-018`, equal to `task_to_requirements[STV-T010]`, and case RV-AC22.
  - `START_HERE.md` says 95 (84 + 9 + 1 + 1), and no stale "94" path count remains.
  - `design_sha256` still matches `design_draft.md`.
- **Evidence integrity:**
  - From a clean `git archive` of `65b37f90`, `sha256sum -c` passes for `stv-t010/` (287 entries; only the later `SUPERSEDED.md` is unlisted, as stated), `stv-t010-r1/` (272; set-equal to the files present) and `stv-t009-r2/` (11).
  - In the r1 manifest, all 42 command entries' retained console SHA-256 and size match, and exit files equal `exitCode`.
  - The repository identities (`831282f8` and `1f3c4c75c`, clean; pin `ba3439a7`) match `run/a3-git-*.txt` and `p-platform-git.txt`.
  - The `stv-t010/` bytes are unchanged between `d16dd6ba` and `65b37f90` except for the added `SUPERSEDED.md`.
- **Review copies:** in Studio `evidence/…/reviews/`, `reports.sha256` verifies. Ten copies are byte-identical to the DX-area originals. `stv-t007-review-round5.md` differs only in the one redacted build-area fragment, as `review.md` states.
- **STV-T009 r2 evidence:**
  - Commands a/b/d exit 0: 23 passed, 446 passed, ruff clean. `SUPERSEDED.md` is accurate.
  - The A-005 status and the open T9R2-04 status were correct at that time.
  - Independently, `ruff check` on the seven changed files from a clean archive of `65b37f90` exits 0 (ruff 0.15.4).
- **Sanitization:** the retained `stv-t010/`, `stv-t010-r1/`, `stv-t009-r2/` and review copies contain no `/media/`, `/home/`, account, volume-ID, host-name, author e-mail or credential strings. The only hits are regex literals in `scripts/sanitize.py` and quoted grep descriptions in review reports. XML placeholders are escaped.
- **States not overclaimed (apart from T10-01 and T10-07):**
  - RV-T006 is `PLANNED / NOT_RUN` in both repositories.
  - Amendments A-002..A-007 are listed as pending explicit user acceptance, and A-007's basis is "author decision … presented for explicit acceptance".
  - The NOT_RUN list is consistent across the README, manifest and both `validation.md` files: Windows, live Autoverse, Palladium, live resync during an active hardware run, native cancel-before-trace-close, native complete trace coverage.
  - The residuals cover the staging window, whole-source download refusal, the run record as trust root, quarantined handles and the third `request.json` read. The open nits T8R2-01..04 are listed.
  - The r0 BLOCKED state is preserved as superseded history.
  - No user acceptance, merge or aggregate-case closure is claimed. Allowlist scope: `a0dcd109` touches only paths allowlisted to STV-T007/T009 (but see T10-05), and `831282f8` touches only the A-007 row.

## Counts

Blocker 0 · Major 1 (T10-01) · Nit 7 (T10-02 … T10-08).
