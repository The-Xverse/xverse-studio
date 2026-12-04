# STV-T009 repair r1 evidence — frozen rerun without replaying ownership

**Task:** Studio 002 / platform 024 `STV-T009` (M2). **Requirement:** RV-FR-013.

**Case contribution:** the rerun clauses of RV-AC18. The historical-readback portion is STV-T007.

**Supersedes:** [`../stv-t009/`](../stv-t009/README.md) (candidate `3a481111`).

**Review:** this successor answers independent review round 1:
`${VSDX_ROOT}/evidence/reviews/stv-t009-review-round1.md`, findings 0/1/8; its hash is in the
manifest. The orchestrator's decisions for each finding are applied below.

**State:** task-local implementation with retained verification.
- No aggregate acceptance case is closed, and no user acceptance is implied.
- The Studio `specs/002…` records (`tasks.md`, `validation.md`, `review.md`, `traceability.json`)
  were deliberately not edited.
- A review of this repair round is still required.

## Candidate identity

| Item | Value |
| --- | --- |
| Studio branch | `feature/002-hardware-verification-workbench` |
| Base | `1825436b`: the merge of the STV-T008 repairs on top of `e88c6e4c` |
| Executed candidate | `659e4500`: repair `4b974be2` (code) and `659e4500` (tests). The tree was clean and HEAD unchanged before and after the whole command set. |
| Unchanged from predecessor | `91bb2199` and `f32be015` (repaired by the commits above); browser probe `3a481111` (`evidence/…/stv-t009/probe/`, unchanged and re-run as k) |
| Evidence commit | The next commit adds this directory and `../stv-t009/SUPERSEDED.md`. It is a docs-only successor; the executed sources are unchanged. |
| Platform (read-only) | The worktree was at `0f20939a7`. `design_draft.md`, `acceptance.md`, `implementation-files.json` and `contracts/` are byte-identical to the stated pin `7b8234674`; `git diff --stat` is empty. Hashes are in the manifest. |
| Native inputs | `m2r1-none`, `m2r1-vcd` and `m0-final` bundle manifests and trust candidates, and the Renode 1.17.0 apphost; hashes are in the manifest. No bundle was modified. |

## Repairs, by finding

### T9-01 (Major): new tests that drive the real seams

The new tests are in `tests/integration/test_hardware_rerun.py`, which now has 22 cases. Each one goes
through the real `RunDriver` or the real generic dispatch.

- **Pre-start public read.** Parametrized over two cases:
  - an existing claim for the new run ID, in the SDK predecessor shape (`state: unknown`);
  - a non-not-found read error (`MPX-RUNTIME-ROOT-CHANGED`).

  Asserted for both:
  - `service.start` is never called;
  - no `service.stop` is issued against the claim (the abandon path's stop is inert);
  - there is no staging and no process;
  - the run ends `failed` / cleanup `unknown` / reason `RTL_OWNER_RECOVERY_REQUIRED`;
  - the ledger records the run ID as `unresolved`, and the owner fences with
    `RUN_OWNERSHIP_UNRESOLVED`;
  - the retained refusal is `RUN_ALREADY_CLAIMED` or `MPX-RUNTIME-ROOT-CHANGED`/`PRE_START_READ_FAILED`.

  This is the **intended conservative outcome**: a claim that cannot be ruled out is never adopted.
- **Permit refusal inside the real driver.** The SYNTHETIC trigger is a pre-seeded permit digest. The
  run fails with reason `RTL_FRESH_RUN_REQUIRED` and cleanup `complete`. There is no ledger entry, no
  public start, no staging and no fence. The refusal `PERMIT_REUSED` is retained.
- **The same backend run root reaching the binding again.** This is a real reuse, refused as
  `RUN_ID_REUSED`. The adapter's cached admission is dropped (T9-09), and no context remains.
- **Owner refusal through a real start.** The SYNTHETIC trigger is a pre-seeded start operation. The
  Studio run is `failed` / `PROVIDER_TASK_PREPARATION_FAILED`. Nothing is acquired, and the specific
  `START_OPERATION_REUSED` is retained by the owner.
- **Record-full cap.** The SYNTHETIC trigger is a small injected `FRESH_RECORD_LIMIT`. Preflight is
  `blocked`, with the resources diagnostic `RTL_FRESH_RUN_REQUIRED` / `record-full`. A rerun, and a
  start from an earlier ready preflight, are both refused with `ADMISSION_REJECTED` and that
  diagnostic, before dispatch: start re-checks readiness. It is not a fence, and readiness recovers
  when the cap is restored.

### T9-02: a reused handle is never stopped

A handle refused by `register_child` is never retained, stopped or released by the refusing run.

- Its `childState` is `unknown`, and cpu-start cleanup reports `unknown`.
- Staging and context are kept.
- The claim settles `unresolved`, and the owner is fenced.

The test wraps the real `register_child` with a pre-registered reference. It asserts that no `stop`
call reaches that handle, that the stand-in is still alive after the run settles, and that it then
exits only through its own short watchdog.

### Other findings

- **T9-03:** `RTL_FRESH_RUN_REQUIRED` is kept internal. This is a **deviation**, recorded below. A
  non-not-found read error now passes its SDK code through `START_REFUSALS`. Every owner refusal is
  retained as a bounded, path-free `{code, reason}` entry in `describe()["refusals"]` (128 entries).
- **T9-04:** a full record refuses with `RTL_FRESH_RUN_REQUIRED` / `record-full`. Readiness reports it
  as a resources fact. A backend restart starts an empty record; freshness then rests on the durable
  ledger, the public no-claim read and the `PRIOR_CLAIMS_NOT_RETIRED` fence.
- **T9-05:** `request.json` is read, parsed and digested outside the owner lock. `admit_fresh`
  receives the verified result and does identity checks only. The request digest is kept in the fresh
  record.
- **T9-06:** three new cases damage a hardware source's frozen snapshot: the snapshot file changed,
  the store row changed, and the file deleted. Each gives `SNAPSHOT_INTEGRITY` 422, with no new
  snapshot, run, operation, claim or process. The changed and missing staged-artifact assertions are
  now exact: `RTL_INSTALLATION_CHANGED` with `STAGED_INSTALLATION_CHANGED` or
  `STAGED_INSTALLATION_MEMBERS`.
- **T9-07:** the probe location is recorded as a deviation (below).
- **T9-08:** `reruns_enabled` is a property, true exactly when the installed owner module provides
  `RERUN_CONTRACT`. The provider-to-`runs.frozen` import is kept. This matches Autoverse, which also
  imports `runs.frozen.CONTRACT` (`providers/autoverse/adapter.py`); the review said Autoverse keeps
  its own constant.
- **T9-09:** `prepare_backend_task` drops the cached admission whenever the owner refuses.

## Commands and results

The exact argv, timing, exit status and digests are in `commands/<id>.json` and
`candidate-evidence-manifest.json`. Sanitized logs are retained as `commands/<id>.{stdout,stderr}.txt`.

| Id | Command | Result |
| --- | --- | --- |
| d | `ruff check` on the changed Python files | exit 0 |
| e | `npm run typecheck` | exit 0 |
| f | `npm run build` (frontend unchanged; dist is needed by the browser specs) | exit 0 |
| a | pytest `tests/integration/test_hardware_rerun.py -v` | **22 passed** |
| c | pytest `tests/integration/test_recorded_replay_and_rerun.py -v` (generic rerun path) | **8 passed** |
| b | pytest: the 10 affected files (3 `test_renode_verilator_*` contract files, `test_renode_verilator_execution.py`, `test_hardware_verification_evidence.py`, `test_hardware_artifacts.py`, `test_hardware_retention.py`, `test_hardware_external_import.py`, `test_hardware_comparison.py`, `test_hardware_rerun.py`) | **445 passed**, 0 failed, 0 skipped. Of these, 436 were in the predecessor, 6 are new rerun cases and 3 come from the merged STV-T008 repair tests. |
| g | `npm run test:e2e -- tests/e2e/hardware-verification.spec.ts` (native) | **13 passed** |
| h | `npm run test:e2e -- tests/e2e/hardware-artifacts.spec.ts` (native, m2r1-vcd) | **3 passed** |
| i | `npm run test:e2e -- tests/e2e/hardware-comparison.spec.ts` (native) | **4 passed** (the merged STV-T008 repair added a case) |
| j | the four `tests/e2e/frozen-rerun-*.spec.ts` on an isolated reference launcher | **34 passed** |
| k | browser probe `…/stv-t009/probe/` (hardware frozen rerun from the Results view, native m2r1-none) | **1 passed** |

**Totals:** 475 pytest executions (a is repeated within b) and 55 browser tests. There were no
failures, skips or timeouts.

**Native runs.**
- a, and again inside b: m2r1-none source S plus reruns R1 and R2; one m0-final run; two m2r1-vcd
  runs before tampering.
- The new r1 cases use the FAKE CHILD stand-in and are labeled as such.
- g, h and i: their existing native browser flows.
- k: a native source run and its browser-initiated native rerun. Their IDs are in `k.stdout.txt`.

## Decisions

1. Reuse the generic rerun path unchanged. The provider opts in through `rerunContract`.
2. "Changed/missing original inputs" covers both the enrolled artifacts and the source's retained
   frozen snapshot, which is checked by the generic `SNAPSHOT_INTEGRITY` gate (T9-06).
3. A pre-start read that cannot prove absence is refused. The abandon path records the run ID
   `unresolved` and fences, so the claim is never adopted or signalled (T9-01).
4. A reused child handle is ownership-unknown and fenced, never released (T9-02).
5. The fresh record is in memory, capped at 1024 dispatches per owner lifetime, and never pruned. When
   full it refuses with `record-full` and is reported by readiness (T9-04).

## Deviations (each needs the affected review required by `amendmentPolicy`)

1. **`adapter.py`**, allowlisted to STV-T003.
   - The diff against base `b077a208` is now +27/−4 lines. This covers the `rerunContract`
     descriptor field, the derived `reruns_enabled` property, the readiness `record-full` fact, the
     `STATUS`/`REMEDIATION` entries and dropping the cached admission.
   - The original commit `91bb2199` said "7 lines", which understates it.
2. **`tests/contract/test_renode_verilator_admission.py`**, allowlisted to STV-T002 and STV-T003. One
   M1 assertion now pins the STV-T009 contract instead of "rerunContract absent".
3. **The browser probe is test source placed under the generated-evidence glob**
   (`evidence/…/stv-t009/probe/`, T9-07).
   - No `tests/e2e` file is allowlisted to STV-T009.
   - The probe is evidence tooling, not part of the product regression suite.
   - Its helpers are copied from `tests/e2e/hardware-verification.spec.ts` and can drift.
   - At STV-T010, either allocate a `tests/e2e` rerun spec by amendment or explicitly accept the probe.
4. **`RTL_FRESH_RUN_REQUIRED`** is outside the closed `Problem` and `reasonCodes` vocabularies of
   `contracts/runtime-and-evidence.md` (T9-03).
   - It never reaches HTTP transport. Generic dispatch reports `PROVIDER_TASK_PREPARATION_FAILED`, and
     preflight wraps the readiness diagnostic in `ADMISSION_REJECTED`.
   - It never reaches the hardware-result `reasonCodes`.
   - It is written to `run.reason` on a pre-claim `RunDriver` refusal, and it appears as a readiness
     diagnostic code for `record-full`.
   - The orchestrator will propose a contract amendment.

## NOT_RUN and limitations

- **NOT_RUN:**
  - Windows (ADR-0069 hold).
  - A rerun after a verified public retirement: retirement has no Studio surface, and the restart
    fence blocks every rerun until it happens.
  - The whole-candidate Linux regression, which is STV-T010 scope.
  - A review of this repair round.
- **Defense-in-depth seams** (the permit, handle, run-ID and operation reuse checks, the
  unknown-ownership source check and the record cap): normal flows cannot reach them. They are
  exercised through the real driver and dispatch with SYNTHETIC pre-seeded identities or an injected
  read.
- **Fault injection:** the lost-acknowledgement and crash-before-dispatch cases inject exceptions.
  They are not real process crashes.
- **Untimed fresh admission:** the fresh preflight of a rerun hashes the full Renode runtime closure
  inside the generic rerun acceptance transaction. Its time was not separately measured.
- **Unreleased child:** when a reused handle is refused, the possibly live child is deliberately left
  running until its own watchdog or explicit host maintenance. The owner stays fenced.
