# STV-T009 independent read-only implementation review — round 1

**Target:** Studio `feature/002-hardware-verification-workbench`, range `b077a208..e88c6e4c`: code `91bb2199` (`owner.py`, `execution.py`, `adapter.py`), tests `f32be015`, browser probe `3a481111`, evidence `e88c6e4c` (`evidence/studio/002-hardware-verification/stv-t009/`). The later merge `1825436b` (STV-T008 repairs) is out of scope. It touches no rerun-relevant file: `git diff --stat 3a481111 1825436b` covers only `api/hardware_verification.py`, `hardware_verification/{comparison,exchange}.py` and two STV-T008 tests.
**Normative inputs:**
- Platform `7b8234674`: `specs/024-rtl-verification-studio/design_draft.md` (§4 RV-FR-013, §7, §10, §11 STV-T009 row and file boundary, §12 RV-AC18 and the evidence manifest), `acceptance.md` RV-AC18, `contracts/runtime-and-evidence.md` (descriptor/rerun paragraph, closed `reasonCodes`, closed `Problem` codes) and `implementation-files.json`.
- Maestro SDK as installed in the Studio venv: `xverse/maestro/execution/{runtime,permissions,process}.py`.
- Studio: `specs/002-hardware-verification-workbench/{tasks.md,traceability.json}` STV-T009, `runs/frozen.py`, `api/reruns.py`, `runs/service.py` dispatch, and both AGENTS.md files.

**Mode:** read-only. No repository file was modified. Scratch was used only under `scratch/rev-stv-t009/` and was deleted afterwards.
**Date:** 2026-11-28.

## Summary

| Severity | Count |
| --- | --- |
| Blocker | 0 |
| Major | 1 |
| Nit | 8 |

The core rerun design is sound. The candidate reuses the unchanged generic frozen rerun path, including its exact frozen-input verification, full fresh preflight and new snapshot/run with lineage. It adds an owner-side fresh-run gate before any acquisition. Permits stay single-use: a new permit is issued per admission, and `host_permit` pops the cached admission. The SDK also refuses a different permit for an existing claim (`MPX-START-CONFLICT`). The public read happens before `record_attempt` and before `service.start`. Restart safety rests on the durable ledger and the `PRIOR_CLAIMS_NOT_RETIRED` fence, and that is adequate (see Verified).

The one Major is a test gap. The two new runtime refusal seams in `execution.py`, and the dispatch-level surfacing of the owner refusals, are never executed through the real driver/dispatch. The owner policy is tested only by calling `admit_fresh`, `register_permit` and `register_child` directly with constructed inputs.

## Findings

### T9-01 — Major — The new runtime refusal paths are never exercised end-to-end, but the README asserts their behaviour

- **Where:**
  - `execution.py:1451-1467` (`RunDriver._admit_fresh_start`), called at `execution.py:1435`.
  - The refusal is then settled through `execution.py:1536-1538`, and through `_abandon`, `execution.py:1400-1427`.
  - `owner.py:366-372` turns an `admit_fresh` refusal into a `Problem`. `runs/service.py:727-731` collapses that `Problem` to `PROVIDER_TASK_PREPARATION_FAILED`.
- **Evidence:**
  - `git grep` over `tests/` at `e88c6e4c` finds no reference to `RTL_FRESH_RUN_REQUIRED`, `_admit_fresh_start`, `PROVIDER_TASK_PREPARATION_FAILED`, `FRESH_RUN_RECORD_FULL` or `MPX-RUN-NOT-FOUND`.
  - `test_fake_child_fresh_run_policy_refusals_at_the_owner_seam` calls `owner.admit_fresh(...)`, `owner.register_permit(...)` and `owner.register_child(...)` directly. Its inputs are a constructed `_Admission` and `Permit`/`Child` stand-ins. It proves the predicate logic, not the wiring.
  - The following paths are therefore unverified:
    - The public `read` finds an existing claim and returns a snapshot. This includes a predecessor claim, which the SDK reports as `state:"unknown"` (`runtime.py:273-288`). The start is refused, and `_settle → release_run(claimed=False)` returns `False` because the claim exists. `_abandon` then issues `request_stop` against a claim this run never created. That is inert in the SDK (`runtime.py:594-605` returns early for `run is None`). Finally the foreign run ID is written to the ledger as `unresolved`, and the owner is fenced.
    - `read` raises a code other than `MPX-RUN-NOT-FOUND`, for example `MPX-RUNTIME-ROOT-CHANGED`.
    - `register_permit` refuses inside a real `RunDriver`. No claim and no ledger entry should follow.
    - An `admit_fresh` refusal arrives through `binding.prepare_backend_task(root)`, or through a real start. The run should be recorded as failed with `PROVIDER_TASK_PREPARATION_FAILED`, with no ledger entry, context, staging or process.
    - The 1024-entry cap.
  - README §"NOT_RUN and limitations" states as fact: "If the public read finds an unexpected existing claim, the run is refused, and the existing abandon path fences the owner." Decision 3 likewise states: "A pre-claim refusal surfaces as the run `reason`; a dispatch refusal surfaces as … `PROVIDER_TASK_PREPARATION_FAILED`." Neither statement is backed by an executed test.
  - Design §12 requires tests that "exercise real semantics and failure boundaries, not merely mirror implementation branches". The STV-T009 exit is "original child/permit is never reused". Its permit half is verified only against a constructed object.
- **Repair:** Add FAKE CHILD tests in `tests/integration/test_hardware_rerun.py` that drive the real seams:
  1. Monkeypatch the owner's `service.read` to return a snapshot for the run ID before start, on one call only. Assert the run's final state and reason, that `service.start` is never called, that no process is launched, that the ledger state and fence are exactly as documented, and that no stop is issued against a run the service owns.
  2. Make `read` raise a non-NOT-FOUND code. Assert the same properties.
  3. Make `register_permit` refuse inside a real dispatch. Assert no `attempted` ledger entry and no claim.
  4. Make the same `request.json` root reach `binding.prepare_backend_task` twice, or pre-seed `owner.fresh` or `owner._operations`. Assert that the run record shows `PROVIDER_TASK_PREPARATION_FAILED` with nothing acquired. Optionally, fill `owner.fresh` to 1024 entries and assert the refusal.

  If the abandon/fence outcome for a foreign claim is not the intended behaviour, correct it, or document it as the intended conservative outcome.

### T9-02 — Nit — The response to a reused child handle would release the very handle it refuses

- **Where:** `execution.py:833-838`. The comment reads "The new handle is already retained above, so owned cleanup still releases it." The check is `owner.py:450-466` (`register_child`).
- **Evidence:** `self.child = child` is assigned before `child_registry` runs. If the reference were really reused, the handle would belong to another run, and this run's owned cleanup would call `OwnedChild.stop` on that run's original child. That is the adoption the check exists to prevent. It cannot happen today: `OwnedChild.reference` is `'child-' + uuid4().hex` per handle (`process.py:120`), and `launch` always constructs a new handle. The test `test_fake_child_one_context_never_launches_or_registers_a_second_child` forces a refusal on a new handle, so it validates only the benign case.
- **Repair:** On `CHILD_HANDLE_REUSED`, treat ownership as unknown instead of releasing. Keep the handle out of this run's cleanup and fence `ownership-unknown`. Alternatively, document the check as an unreachable assertion and make it fail closed with a fence.

### T9-03 — Nit — The new code `RTL_FRESH_RUN_REQUIRED` is outside the contract vocabulary, and the specific reason is lost on the dispatch path

- **Where:** `owner.py:67` (`FRESH_RUN_CODE`), `owner.py:369-372`, `execution.py:1466-1467`, and `runs/service.py:727-731`.
- **Evidence:**
  - `contracts/runtime-and-evidence.md` gives closed lists: line 178 for result `reasonCodes` and line 242 for `Problem` transport codes. `RTL_FRESH_RUN_REQUIRED` is in neither list.
  - The HTTP boundary stays conformant. The owner's `Problem` never reaches transport, because generic dispatch collapses every `prepare_backend_task` `Problem` to the pre-existing Studio code `PROVIDER_TASK_PREPARATION_FAILED`. The hardware-result `reasonCodes` correctly filters the code out (`execution.py:1549`).
  - However, the code is written verbatim to `run.reason` on the `RunDriver` path. The precedent for provider-specific `run.reason` values is `RTL_OWNER_TASK_FAILED`.
  - On the `prepare_task` path, the refusal code and its reason (`RUN_ID_REUSED`, `RERUN_SOURCE_ACTIVE`, `RERUN_SOURCE_OWNERSHIP_UNKNOWN`, …) are not retained anywhere: not in the run record, the evidence or a log.
  - README Decision 3 calls this "a new provider problem code", but it is not listed under "Deviations".
  - `_admit_fresh_start` also folds every non-NOT-FOUND read error into `RTL_FRESH_RUN_REQUIRED`. Those errors include `MPX-RUNTIME-ROOT-CHANGED`, which `START_REFUSALS` would otherwise map to `RTL_OWNER_RECOVERY_REQUIRED`.
- **Repair:**
  - Either map the refusals to existing contract codes (`RTL_OWNER_BUSY`, `RTL_SOURCE_CHANGED`, `RTL_OWNER_RECOVERY_REQUIRED`), or record the new code as a contract amendment or deviation.
  - Pass a read error through `START_REFUSALS` instead of collapsing it.
  - Retain the bounded owner refusal reason somewhere observable.

### T9-04 — Nit — When the fresh record is full, the refusal says `RTL_RUN_ROOT_FULL` and readiness does not show it

- **Where:** `owner.py:398-400`. The record limit is `owner.py:69` (`FRESH_RECORD_LIMIT = 1024`).
- **Evidence:**
  - Once 1024 dispatches have been admitted in one owner lifetime, every dispatch is refused as `RTL_RUN_ROOT_FULL`/`FRESH_RUN_RECORD_FULL`. The 128-claim ledger cap is far lower, so only pre-claim refusals can reach 1024.
  - Readiness `executionCapacity` is ledger-based, so preflight still reports `ready` with capacity remaining. The service root is not full.
  - A backend restart clears the record. That is safe, because restart freshness comes from the ledger and fence, but the README does not state it. No test covers the cap (see T9-01).
- **Repair:** Use a distinct reason that is truthful (for example `RTL_OWNER_RECOVERY_REQUIRED`/`FRESH_RUN_RECORD_FULL`), or surface the condition in readiness. Document the restart semantics.

### T9-05 — Nit — File IO happens under the owner lock

- **Where:** `owner.py:356-372` and `owner.py:93-121`.
- **Evidence:** `prepare_task` holds `self._lock`, an `RLock` that `claims_used`/readiness, `record_attempt` and `release_run` also take. While holding it, `admit_fresh → request_lineage` reads `request.json` (bound 16 MiB), parses it with a duplicate-key hook and digests the snapshot and configuration. Design §7 says: "Owner locks cover short state changes only, never blocking service start/observe/stop or file IO." Pre-existing code in the same critical section already constructs the service, so this is not new in kind, but STV-T009 adds a bounded file read.
- **Repair:** Read and validate the request (`request_lineage`) before taking the lock. Keep only the identity-set checks and `_record_fresh` under it. The admission's run, operation and snapshot binding is re-checked from immutable values in any case.

### T9-06 — Nit — "Changed or missing original inputs" is covered only for enrolled artifacts, not for the source's frozen snapshot on the hardware path

- **Where:** `tests/integration/test_hardware_rerun.py:549-623`. The acceptance text is `acceptance.md` RV-AC18: "changed or missing original inputs must refuse activation". The code path is `api/reruns.py` `verify_installed_source`.
- **Evidence:**
  - The tests cover these cases:
    - an enrollment changed to a different bundle (`RERUN_UNSUPPORTED`);
    - one byte of the staged ELF changed (`ADMISSION_REJECTED` with either `RTL_INSTALLATION_CHANGED` or `RTL_ARTIFACT_MISMATCH`, a loose assertion);
    - the staged model deleted.
  - No test tampers with or removes a hardware source's retained frozen snapshot (`snapshots/<id>/snapshot.json` or the store row), which `verify_installed_source` should refuse with `SNAPSHOT_INTEGRITY`.
  - The generic `test_original_snapshot_tamper_rejects_before_creating_child` exercises only the `studio.reference` branch (`verify_source`), not the installed-provider branch.
  - README Decision 2 records the narrower "artifacts" interpretation, which follows design §12. The acceptance wording is broader.
- **Repair:** Add one parametrized case (file tamper, row tamper, file deleted) on a hardware source. Assert `SNAPSHOT_INTEGRITY`, no new snapshot, run or claim, and no process. Optionally tighten the changed-ELF assertion to the code that is actually expected.

### T9-07 — Nit — The browser probe is test source placed under the generated-evidence glob

- **Where:** `evidence/studio/002-hardware-verification/stv-t009/probe/{hardware-rerun.probe.spec.ts,playwright.config.ts}`.
- **Evidence:**
  - `implementation-files.json` `generatedOutputGlobs` covers `xverse-studio/evidence/studio/002-hardware-verification/**`. Design §11 describes these globs as "generated evidence/build outputs", and `amendmentPolicy` requires an amendment for additional test paths.
  - The probe is hand-written test code, mostly copied from `tests/e2e/hardware-verification.spec.ts`. It is not generated output.
  - Retaining it with the evidence is reasonable for reproducing command `k`. It is honestly disclosed (README Decision 5, commit `3a481111`), but it is not listed under "Deviations".
  - The probe itself is meaningful. It drives the real Results "Rerun frozen inputs" control and checks lineage, a fresh nonce, an unchanged original result and an unchanged rerun contract.
- **Repair:**
  - List the probe as a third deviation that needs the affected review.
  - At STV-T010, either allocate a `tests/e2e` rerun spec through a recorded amendment, or accept the probe explicitly as evidence tooling.
  - Note that the copied helpers can drift from the STV-T005 spec.

### T9-08 — Nit — The adapter deviation is justified, but `reruns_enabled` no longer means what it says, and a provider module now imports a generic runs module

- **Where:** `adapter.py:160-161` and `adapter.py:220-224`. `owner.py:50` and `owner.py:66` define `RERUN_CONTRACT` from `runs/frozen.py`.
- **Evidence and judgement:**
  - The adapter change is justified. `runtime-and-evidence.md` line 31 explicitly assigns the M1 `reruns_enabled=False` flip to STV-T009, `adapter.py` is an allowlisted path (owned by STV-T003), and the change is minimal (+9/−1; the commit text says "7 lines", which the README corrects).
  - The one-assertion change in `test_renode_verilator_admission.py` is likewise justified. It was an M1 pin of "rerunContract absent", and it now pins the exact contract.
  - Both deviations are recorded in the README, as `amendmentPolicy` requires.
  - However, `reruns_enabled = True` is now unconditional, while the descriptor carries `rerunContract` only when the `owner` module is importable. The attribute therefore no longer describes the capability.
  - The provider now depends on `xverse_studio.runs.frozen`. Autoverse keeps its own constant (`providers/autoverse/adapter.py:92`). This is harmless (there is no cycle), but it is a new provider→runs dependency.
- **Repair:** Derive `reruns_enabled` from the contract's presence, or drop the attribute's use. Optionally keep a literal contract constant in the provider, as Autoverse does, and assert its equality with `runs.frozen.CONTRACT` in a test.

### T9-09 — Nit — An `admit_fresh` refusal leaves the adapter's cached admission behind

- **Where:** `adapter.py:431-436`, which caches the admission in `_admissions`, and `adapter.py:462-477`. The refusal is raised at `owner.py:369-372`.
- **Evidence:** When `owner.prepare_task` refuses (in any `admit_fresh` refusal and in the pre-existing busy/full cases), `prepare_backend_task` does not pop `_admissions[run_id]`. The no-owner branch does pop it. The entry is bounded (FIFO 128), and no `RunDriver` ever receives it, so it cannot become a permit. It is still un-cleaned state left behind by a refusal that the design says "acquires nothing".
- **Repair:** Pop the admission in `prepare_backend_task` when `owner.prepare_task` raises.

## Verified (no finding)

- **Generic rerun contract unchanged:**
  - `git diff b077a208..e88c6e4c` touches no file under `runs/`, `api/` or `apps/`.
  - The descriptor's `rerunContract` equals `{**runs.frozen.CONTRACT, sourceVersions:["0.1.0"]}`, which satisfies `installed_source`'s digest check.
  - The generic regressions passed: `test_recorded_replay_and_rerun.py` (8) and the four `frozen-rerun-*.spec.ts` (34) were re-run as commands c and j.
- **New run ID and fresh admission:**
  - The installed rerun path runs a full `_build_preflight_sources` with lineage. It requires `status=="ready"` and identical documents, plan, semantics and configuration, then starts a new run through the normal start path with a new `childStartKey`.
  - `admit_dispatch` re-admits against the current enrollment and installation.
  - `admit_fresh` refuses a reused run ID, a reused start operation, a changed `request.json` and incomplete or self-referencing lineage.
  - Natively, R1 and R2 have new run and snapshot IDs, exact lineage, a new capture nonce and an unchanged source evidence tree.
- **Enrollment and artifact identity match:** `frozen.installed_source` requires the frozen `installationDigest` to equal the current one. `admit_dispatch` and `host_permit` re-verify the installation, enrollment set and effective configuration. Natively, a changed enrollment gives `RERUN_UNSUPPORTED`, and a changed ELF or missing model gives `ADMISSION_REJECTED` and then a latched `PROVIDER_UNAVAILABLE`, with no run, claim or process.
- **Source terminal and claim released:**
  - An active source is refused, both by the generic busy readiness and by `RERUN_SOURCE_ACTIVE`.
  - A source whose ledger entry is `attempted` or `unresolved` is refused. That state is in practice already fenced globally (constructor `PRIOR_OWNER_UNRESOLVED`, or `RUN_OWNERSHIP_UNRESOLVED`).
  - A source absent from the ledger was never claimed (pre-claim discard), or it belongs to another data root, in which case the installation digest differs and the rerun is `RERUN_UNSUPPORTED`.
- **Unknown ownership refuses activation:** In the native fake-child test (`observe → unknown`), the owner is fenced with `RUN_OWNERSHIP_UNRESOLVED`. Reruns of the completed run and of the unknown run are both `ADMISSION_REJECTED`/`RTL_OWNER_RECOVERY_REQUIRED`, with no claim, and the process exits only through its own stop marker. No PID or name signalling is used.
- **Permit single-use, bound to run and start operation:**
  - `host_permit` pops the binding's admission, so a second permit for the same admission is refused.
  - `register_permit` requires a permit ID, digest and approval reference that are all new. The approval must have the prefix `renode.verilator:authenticated-start:<this run's operationId>:`.
  - The SDK permit binds the preparation digest, which contains the run ID. `service.start` with a different permit for an existing claim raises `MPX-START-CONFLICT`, so the start cannot adopt an earlier claim.
- **Public no-claim read before start:** `_admit_fresh_start` runs before `record_attempt` and `service.start`. SDK `read` is observe-only (`runtime.py:273-288`), and it raises `MPX-RUN-NOT-FOUND` only when no in-process run or root claim exists.
- **One child per run; no handle adoption:**
  - `_launch_attempted` makes a second `_start_cpu` in the same context fail (`CHILD_ALREADY_ACQUIRED`), and this is tested natively with the fake child.
  - A context is per run, and `prepare_task` refuses a run ID that is already in the ledger or the contexts.
  - Handles are never reconstructed. `register_child` keeps only the reference string, not the handle.
  - A refused new handle is released through owned cleanup, with no fence and no live descendant (tested).
- **Cleanup on refusal:** `admit_fresh` refusals happen before the service, `RenodeRun`, staging or process exist. Start-time refusals go through `release_run(claimed=False)`, which proves the claim absent through public read before discarding the ledger entry. The remaining gaps are T9-01 and T9-09.
- **The in-memory record and restart safety:** The record is adequate as designed.
  - Within one owner lifetime, the record (cap 1024, never pruned, refuses when full) blocks run-ID, operation, permit and child-reference reuse.
  - Across a restart, every identity it holds (the permit objects and `OwnedChild` handles) cannot survive the process anyway.
  - Run-ID reuse after a claim stays blocked by the durable ledger. Claims are never deleted, retirement does not remove them, and the SDK root claim plus the public read form a second barrier.
  - Any prior claim fences new activation until every claim is verified as retired (`PRIOR_CLAIMS_NOT_RETIRED`, observed natively after a restart).
  - A run ID whose dispatch was refused before any claim is forgotten on restart. That is harmless, because nothing was acquired and Studio never re-dispatches a terminal run ID.
  - Rerun after a verified retirement is NOT_RUN, and this is recorded.
- **Idempotency, lost acknowledgement and restart:** An identical key returns the same operation and creates no run or claim. An acknowledgement lost after the start maps exactly one child. An acknowledgement lost before the start stays `RERUN_DISPATCH_UNKNOWN`, non-retryable and never replayed. An accepted-but-undispatched operation becomes `unknown` after a real restart and is never replayed.
- **Tools absent:** On a retained copy with no provider, the original and rerun results read back byte-identically. A rerun request gives `RERUN_UNSUPPORTED`, with no run, no operation and `Popen` forbidden.
- **Tests labelled and meaningful:**
  - Docstrings mark the evidence classes: FRESH NATIVE, RETAINED NATIVE COPY, FAKE CHILD and SYNTHETIC.
  - The native module fixture asserts that the real apphost was used.
  - Constructed-input tests do exercise the real owner predicates, but they do not exercise the runtime wiring (T9-01).
- **Independent re-run:** `tests/integration/test_hardware_rerun.py` gave **16 passed, exit 0** (90.3 s). It ran at branch tip `1825436b` (clean tree), whose renode provider, rerun and test files are byte-identical to the candidate `3a481111`.
- **Evidence completeness and sanitization:**
  - `sha256sum -c SHA256SUMS` reports all 42 files OK, and the entries cover every file in the bundle.
  - Each `commands/<id>.json` equals its manifest entry, and every retained stdout/stderr size and hash matches.
  - The logs are committed as `.txt` (repairing the STV-T008 T8-01 class).
  - The manifest records the repository SHAs and clean-tree check, the platform input hashes, the native bundle manifests and trust hashes, tool versions with executable hashes, argv, working-directory role, environment additions, timestamps, exit status and timeout flags.
  - No host user name or `/media` or `/home` prefix remains (grep). Placeholders follow the documented transformation.
  - NOT_RUN items (Windows, rerun after retirement, STV-T010 regression, review) are explicit.
  - Studio `tasks.md` and `traceability.json` were not updated, which is consistent with STV-T007 and STV-T008 before review.
- **Deviations:** The `adapter.py` and `test_renode_verilator_admission.py` deviations are justified and recorded (T9-08). The probe placement is acceptable as evidence tooling but should be recorded as a deviation (T9-07).

## Counts

Blocker 0 · Major 1 (T9-01) · Nit 8 (T9-02 … T9-09).
