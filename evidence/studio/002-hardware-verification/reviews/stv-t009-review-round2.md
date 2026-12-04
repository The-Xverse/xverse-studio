# STV-T009 independent read-only implementation review — round 2 (repair r1)

**Target:** Studio `feature/002-hardware-verification-workbench`, range `1825436b..14e56c4f`:
- code `4b974be2` (`owner.py`, `execution.py`, `adapter.py`);
- tests `659e4500` (`tests/integration/test_hardware_rerun.py`);
- evidence `14e56c4f` (`evidence/studio/002-hardware-verification/stv-t009-r1/`, plus `stv-t009/SUPERSEDED.md`).

**Repairs reviewed against:** `evidence/reviews/stv-t009-review-round1.md` (findings T9-01 … T9-09; its SHA-256 `e6c2fa13…0913` matches the manifest).

**Normative inputs:**
- Platform `7b8234674`: `specs/024-rtl-verification-studio/{design_draft.md, acceptance.md, implementation-files.json, contracts/runtime-and-evidence.md}`. The platform worktree is at `0f20939a7`; these four files are byte-identical to the pin (hashes recomputed, and `git diff 7b8234674` over them is empty).
- Maestro SDK `xverse/maestro/execution/{process,runtime}.py`. The installed Studio venv copy is byte-identical to platform-024.

**Mode:** read-only. No repository file was modified, and the Studio tree was clean before and after the run. Scratch was used only under `scratch/rev-stv-t009-r1/` and was deleted afterwards.
**Date:** 2026-11-28.

## Summary

| Severity | Count |
| --- | --- |
| Blocker | 0 |
| Major | 0 |
| Nit | 4 |

Every round-1 finding is resolved, or resolved by a recorded deviation. The Major (T9-01) is closed. The new tests reach the real `RunDriver`, the real owner predicates, the real adapter dispatch and the real generic rerun gate. Synthetic inputs are injected only into the SDK `service.read`, or as pre-seeded owner identity sets that are then handed to the unmodified real methods.

Four Nits remain:
- The reordering in `_start_cpu` opens a narrow fail-open path when an unexpected exception type occurs.
- A refused handle is dropped rather than quarantined.
- Two documentation statements overclaim.
- One request-binding gap that existed before this repair.

## Verdicts on round-1 findings

| Id | Round-1 severity | Verdict | Basis |
| --- | --- | --- | --- |
| T9-01 | Major | **Resolved** | Six new cases (the pre-start read ×2, real dispatch, snapshot tamper ×3) and a rewritten reused-handle test drive the real seams. See "Test genuineness" below. |
| T9-02 | Nit | **Resolved** (two residual Nits: T9R2-01, T9R2-02) | A refused handle is never assigned to `self.child`. `_release_child` returns `unknown` without signalling. `_child_uncertain()` keeps staging. `register_child` fences the owner. The test proves that `stop` is never called and that the stand-in outlives the settled run. |
| T9-03 | Nit | **Resolved by recorded deviation** (open item) | `RTL_FRESH_RUN_REQUIRED` is listed as deviation 4. The read-error code now passes through `START_REFUSALS`. Refusal reasons are retained in `describe()["refusals"]`. The contract amendment is only "to be proposed", so it stays open for the acceptance gate. See also T9R2-03. |
| T9-04 | Nit | **Resolved** | `assert_available` raises `RTL_FRESH_RUN_REQUIRED`/`record-full` without setting `self.fence`. Readiness emits that resources diagnostic. The test shows that preflight is blocked, rerun and a late start are refused before dispatch (`ADMISSION_REJECTED`), there is no fence, and readiness returns to `ready` once the cap is restored. Restart semantics are documented in the owner docstring, the README and `REMEDIATION`. |
| T9-05 | Nit | **Resolved** | `request_lineage` (bounded read, parse, digests) runs before `with self._lock`. `admit_fresh(admission, verified)` does identity checks only, using the in-memory result. Nothing re-reads the file between verification and the identity checks. See T9R2-04 for a binding gap that existed before this repair. |
| T9-06 | Nit | **Resolved** | A parametrized test (file changed, store row changed, file deleted) on a `renode.verilator` source enters `verify_installed_source` and gets 422 `SNAPSHOT_INTEGRITY`. The snapshot directory listing, runs, operations, claims and processes are unchanged. The changed/missing ELF assertion is now exact (`RTL_INSTALLATION_CHANGED` with `STAGED_INSTALLATION_CHANGED`/`STAGED_INSTALLATION_MEMBERS`). |
| T9-07 | Nit | **Resolved** (recorded as deviation 3) | The probe stays at `stv-t009/probe/`. A decision is deferred to STV-T010 (amendment or explicit acceptance). |
| T9-08 | Nit | **Resolved** | `reruns_enabled` is a property: `RERUN_CONTRACT is not None` on the optional owner module, and the same expression drives `_rerun_contract()`. No generic code reads the attribute on the class. The README correctly fixes a round-1 error: Autoverse also imports `runs.frozen.CONTRACT` (`providers/autoverse/adapter.py:89`). |
| T9-09 | Nit | **Resolved** | `prepare_backend_task` pops `_admissions[run_id]` on any exception from `owner.prepare_task`. The test genuinely depends on this: on re-dispatch, `admit_dispatch` re-caches, and the `admissions == []` assertion would fail without the fix. The same holds for the real-start refusal case. |

## Findings

### T9R2-01 — Nit — If `child_registry` raises any exception other than `ExecutionInputError`, a live child is left unretained, and cleanup reports `released`

- **Where:** `execution.py:832-843` (`_start_cpu`) and `execution.py:1023-1027` (`_release_child`).
- **Evidence:**
  - The repair moved `self.child = child` to after the `child_registry` call. Only `ExecutionInputError` sets `handle_refused`.
  - Any other exception escapes `_start_cpu` with `self.child is None` and `handle_refused is False`. Examples: a `TypeError`/`AttributeError` from a future change to `register_child` or `record_refusal`, or a non-`ExecutionInputError` raised by a substituted registry.
  - Cleanup of `cpu-start` then returns `"released"` (`child is None` → `"released"`). `_child_uncertain()` is false, so later phases remove the CPU staging that a live child is still using.
  - The predecessor retained the handle before the registry call, so this path failed closed.
  - It is unreachable with the current `register_child` body, which only raises `FreshRunRefusal`. The severity is therefore Nit, but the change is a regression in the fail-closed guarantee that the round-1 repair was meant to strengthen.
- **Repair:** Set `handle_refused = True` (or a "registration pending" flag) before calling the registry, and clear it only after it succeeds. Alternatively, catch `Exception` and not just `ExecutionInputError`, so that every registry failure is ownership-unknown.

### T9R2-02 — Nit — A refused handle is discarded rather than quarantined: its pidfd leaks, and the owner cannot act on it later

- **Where:** `execution.py:836-841`. SDK `process.py:117-195` (`OwnedChild` has no finalizer; `stop` is the only place that closes `_pidfd`).
- **Evidence:**
  - The refused `OwnedChild` exists only as a local in `_start_cpu`, so it is garbage-collected when `_fail` raises.
  - Its pidfd (a raw `int` from `os.pidfd_open`) is never closed, and the `Popen` is left to CPython's `_active` reaping.
  - `CHILD_HANDLE_REUSED` is impossible with per-handle random references, and `CHILD_ALREADY_BOUND` is guarded by `_launch_attempted`. In practice, then, this path can be reached only by a registry fault, and the handle is this run's own new child. Dropping it discards the only original handle.
  - The README says the child is left "until its own watchdog or explicit host maintenance". The real child does have a bounded self-exit: the enrolled recipe's `ownerWatchdogSeconds: 30` (`enrollment.py:173`). But host maintenance has no owned means of acting on the child (PID signalling is excluded by design).
  - The documented consequence is accurate for the watchdog, but incomplete about the leaked descriptor and the lost handle.
- **Repair:** Keep the refused handle in a separate quarantine attribute that cleanup never signals. Close its descriptor only after `observe()` reports `exited`, for example at owner close or in later maintenance. At minimum, add the descriptor leak and the reliance on the 30-second owner watchdog to the README's "Unreleased child" limitation.

### T9R2-03 — Nit — Two repair statements overclaim: "every owner refusal" is retained, and the new code "never reaches HTTP transport"

- **Where:**
  - Commit `4b974be2` text and README §"Other findings" T9-03 ("Every owner refusal is retained …").
  - `owner.py` module docstring ("it never reaches HTTP transport or the hardware-result `reasonCodes`").
- **Evidence:**
  - `prepare_task` still raises these without `record_refusal`:
    - `RTL_OWNER_BUSY` (active task, and "already dispatched");
    - `RTL_RUN_ROOT_FULL`;
    - the run-directory mismatch `RTL_SOURCE_CHANGED`;
    - `RTL_OWNER_RECOVERY_REQUIRED` when the service root is unavailable (`owner.py:383-398`).

    Generic dispatch collapses all of them to `PROVIDER_TASK_PREPARATION_FAILED`, so their specific reason is still lost. This is the T9-03 gap for pre-existing codes.
  - The `record-full` readiness diagnostic does reach HTTP bodies. The new test asserts `(RTL_FRESH_RUN_REQUIRED, record-full)` inside the preflight `diagnostics` and inside the `ADMISSION_REJECTED` response of rerun and start. README deviation 4 discloses this correctly; the module docstring does not.
- **Repair:** Record those refusals as well, or narrow the wording to "every fresh-run and fence refusal". Align the `owner.py` docstring with README deviation 4 ("the `Problem` code never reaches transport; the readiness diagnostic does"). Include the diagnostic use in the planned contract amendment.

### T9R2-04 — Nit — The owner's request re-read is bound to the admission by `snapshotId` and a self-consistent digest, not by the digest that was admitted (pre-existing)

- **Where:** `owner.py:102-130` (`request_lineage`) and `adapter.py:391-447` (`admit_dispatch`).
- **Evidence:**
  - `admit_dispatch` reads `request.json` once to build the admission. `request_lineage` reads it a second time.
  - The second read is accepted when run, operation, `snapshotId`, configuration digest and `snapshotDigest == digest(snapshot minus digest)` all match. A self-consistent rewrite between the two reads that only changes the lineage keys would be accepted, and the `requestDigest` retained in the fresh record is the digest of the second read. `RenodeVerilatorAdmission` carries no snapshot or request digest to compare against.
  - The file is backend-owned under the private data root, so this would need a writer that is already trusted. The weakness predates this repair, and moving the read out of the lock did not change it: the hand-off from the verified read to the identity checks is in memory, with no TOCTOU.
  - `RunDriver.execute` (`execution.py:1382`) reads the file a third time with plain `json.loads`. That is also pre-existing.
- **Repair:** Carry the admitted request digest (or the snapshot digest) in the admission, and require `request_lineage` to reproduce it. Optionally pass the verified request bytes to `RunDriver` instead of re-reading them.

## Test genuineness (T9-01 focus)

- **Pre-start read:** `test_fake_child_pre_start_read_refuses_and_fences_without_acting_on_the_claim[existing-claim|read-error]`.
  - It replaces only the SDK `service.read` for the new run ID. The stand-in returns the exact SDK predecessor shape from `runtime.py:282-288`: `state` is `unknown`, which is in `TERMINAL_SDK_STATES`, so `request_stop` is inert, as the round-1 analysis found. The other variant raises `MPX-RUNTIME-ROOT-CHANGED`.
  - Start goes through HTTP → generic dispatch → `prepare_backend_task` → `owner.prepare_task` → real `RunDriver._start` / `_admit_fresh_start` / `_settle` / `_abandon`.
  - It asserts zero `start` and zero `stop`, at least two reads, no staging and no process. It also asserts the ledger `{source: released, run: unresolved}`, the fence `RUN_OWNERSHIP_UNRESOLVED`, the run outcome `failed`/`unknown`/`RTL_OWNER_RECOVERY_REQUIRED`, and the retained reason.
  - A stop against a running foreign claim is unreachable, because an in-process run with the same ID implies a ledger entry, which `prepare_task` refuses.
- **Owner refusals through real dispatch:** `test_fake_child_owner_refusals_through_real_dispatch`.
  - Permit case: the wrapper pre-seeds `_permit_digests` and then calls the real `register_permit` inside the real driver. Result: run reason `RTL_FRESH_RUN_REQUIRED`, cleanup `complete`, no ledger entry, no start, no staging and no fence.
  - Re-dispatch case: the real `binding.prepare_backend_task` on a terminal run's root gives `RUN_ID_REUSED`, and the cached admission is dropped.
  - Operation-reuse case: the wrapper pre-seeds `_operations` and then calls the real `admit_fresh`. Result: `PROVIDER_TASK_PREPARATION_FAILED`, nothing acquired, and the specific reason retained.
  - Record-full case: an injected module cap is exercised through real readiness, rerun and start.
- **Reused handle:** `test_fake_child_one_context_never_launches_or_adopts_a_reused_handle`.
  - The real `register_child` runs, with the new reference pre-registered.
  - It asserts that `child.stop` is never invoked, that one live descendant remains after settle and then exits through its own watchdog, and that staging and context are kept.
  - It asserts the claim `unresolved`, a fence, and the retained `CHILD_HANDLE_REUSED`.
- **Snapshot tamper:** `test_fake_child_rerun_of_a_tampered_or_missing_source_snapshot_is_refused[3]`. It drives the real `/runs/{id}/reruns` route on a hardware source, which enters `verify_installed_source` (the source `providerId` is not `studio.reference`).
- **Remaining limitation:** no test injects a non-`ExecutionInputError` from the registry (T9R2-01).

## Verified (no finding)

- **Scope:**
  - The code diff touches only `adapter.py`, `execution.py`, `owner.py` and `test_hardware_rerun.py`.
  - `owner.py`, `execution.py` and `test_hardware_rerun.py` are allocated to STV-T009 in `implementation-files.json`.
  - `adapter.py` is now +27/−4 against `b077a208` (recomputed), and it is recorded as deviation 1.
  - `test_renode_verilator_admission.py` (+4/−1) is unchanged since round 1 (deviation 2).
  - Nothing under `runs/`, `api/` or `apps/` changed.
- **Record-full is a refusal, not a fence:**
  - The new `assert_available` branch does not assign `self.fence`. `admit_fresh` raises the same code and reason.
  - It is reported in readiness as the resources diagnostic with owner state `unavailable`, without latching the provider unavailable: the test sees `after == "ready"`.
  - `RTL_FRESH_RUN_REQUIRED` is no longer conflated with `RTL_RUN_ROOT_FULL`.
- **Reused handle never stopped:**
  - No path assigns the refused handle to `self.child`.
  - `_release_child` returns `unknown` before any observe or stop.
  - `observe_child` reports `unknown`.
  - `_settle` cannot report `released`, because `childState` is `unknown`, so the ledger entry becomes `unresolved` and `RUN_OWNERSHIP_UNRESOLVED` follows.
  - No PID or name signalling is used.
  - This run's staging is retained, and no other run's staging is touched.
  - The consequence (a child left to its own watchdog, owner fenced) is documented. See T9R2-02 for what is missing.
- **Request read outside the lock:**
  - `request_lineage` is the first statement of `prepare_task` and runs outside `self._lock`. Its refusal is recorded before the lock is taken.
  - The identity checks use only `verified` and immutable admission values. `_record_fresh` stores `verified[1]`.
  - Running the read before `assert_available` means a fenced owner may report `RTL_SOURCE_CHANGED` for a changed request. That is harmless: either way it is a pre-acquisition refusal.
- **Read-error pass-through:**
  - A persistent non-not-found read error makes `_settle`'s `release_run(claimed=False)` return `False`, so `_abandon` fences with `RTL_OWNER_RECOVERY_REQUIRED`.
  - Only a transient error reaches the `START_REFUSALS` mapping. Both outcomes are conservative.
- **No regression:**
  - Evidence command b: the 10 affected files (STV-T002/T003/T004/T006/T007/T008 contract, execution, evidence, artifact, retention, import and comparison tests plus this file) gave 445 passed. That is 436 from the predecessor, 6 new cases and 3 merged STV-T008 cases.
  - Command c: the generic rerun path (`test_recorded_replay_and_rerun.py`) gave 8 passed.
  - Browser commands g/h/i/j/k gave 13/3/4/34/1 passed. Commands d/e/f (ruff, typecheck, build) exited 0.
  - No M1 owner behaviour changed outside the STV-T009 seams. The `self.child` reordering is the only change on a shared path (T9R2-01).
- **Independent re-run:**
  - Command: `tests/integration/test_hardware_rerun.py` at `14e56c4f`, with a clean tree, after `source env.sh`, with `PYTHONDONTWRITEBYTECODE=1` and `-p no:cacheprovider`.
  - Result: **22 passed, exit 0** (134.3 s). This matches evidence command a (22 passed, 130.9 s).
  - The tree was still clean afterwards.
- **Evidence integrity and sanitization:**
  - `sha256sum -c SHA256SUMS` gives 40/40 OK, and the entries cover exactly the files in the bundle.
  - Each `commands/<id>.json` (a–k) equals its manifest entry, every retained stdout/stderr size and SHA-256 matches, and every exit code is 0 with no timeout.
  - The manifest binds the executed revision `659e4500`, the base, the repair and predecessor commits, the clean-tree check, the platform input hashes (recomputed and equal to the pin) and the round-1 review hash (recomputed).
  - A grep for `/media/`, `/home/`, the host user name, the author login and private-key or token patterns finds nothing.
  - The predecessor bundle is unchanged except for an added, unhashed `SUPERSEDED.md` that states what it corrects.
- **Deviations recorded:** all four are listed with their affected-review need: `adapter.py`, the admission contract test, the probe location, and `RTL_FRESH_RUN_REQUIRED`. NOT_RUN items are explicit: Windows, rerun after verified retirement, STV-T010 regression, and this review. Studio `tasks.md`/`traceability.json` were deliberately not edited, which is consistent with prior pre-review practice.

## Counts

Blocker 0 · Major 0 · Nit 4 (T9R2-01 … T9R2-04).

**Open item, not a finding:** the T9-03 contract amendment for `RTL_FRESH_RUN_REQUIRED`, covering both the `run.reason` and the readiness diagnostic, must be recorded or rejected before acceptance.
