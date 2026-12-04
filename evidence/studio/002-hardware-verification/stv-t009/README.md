# STV-T009 evidence — frozen rerun without replaying ownership

**Task:** Studio 002 / platform 024 `STV-T009` (M2). **Requirement:** RV-FR-013. **Case contribution:**
the rerun clauses of RV-AC18: a new ID with a current permit, refusal of changed or missing original
artifacts, and an inert request when tools are absent. The historical-readback portion of RV-AC18 is
STV-T007 evidence.

**State:** task-local implementation with retained verification. No aggregate acceptance case is
closed and no user acceptance is implied. The Studio `specs/002…` records (`tasks.md`,
`validation.md`, `review.md`, `traceability.json`) were deliberately not edited. The separate
read-only review has not been performed.

## Candidate identity

| Item | Value |
| --- | --- |
| Studio branch | `feature/002-hardware-verification-workbench` |
| Base | `b077a208`. This is an evidence-only child of the stated base `4bb9ac00`, committed concurrently by another session. Source and tests are identical to `4bb9ac00`. |
| Executed candidate | `3a481111` (`91bb2199` code, `f32be015` tests, `3a481111` browser probe). The tree was clean and HEAD unchanged before and after the whole command set. |
| Evidence commit | The next commit adds the remaining files of this directory: README, manifest, commands, reports and SHA256SUMS. It is a docs-only successor; the executed sources are unchanged. |
| Platform (read-only) | `7b8234674`, with a clean `specs/024…` tree. Input hashes are in the manifest. |
| Native inputs | `m2r1-none` manifest `sha256:c399019f…bc66f3`; `m2r1-vcd` manifest `sha256:c1857abb…6a97e2`; `m0-final` manifest `sha256:bd16d028…5fd1a1`; Renode 1.17.0 apphost `sha256:822209a2…34138f`. No bundle was modified. Trust candidates were copied into test-private operator areas. |

## What was implemented

1. **The existing contract is enabled, with no new dispatch.** The `renode.verilator` descriptor now
   carries the generic frozen rerun contract of `runs/frozen.py`, unchanged, with
   `sourceVersions: ["0.1.0"]`. The contract is exported by `owner.py` (`RERUN_CONTRACT`), and the
   adapter adds it only when that owner module is installed.
   - The generic `POST /api/v1/runs/{runId}/reruns` path does the frozen-side work, unchanged:
     - it verifies the original snapshot;
     - it requires the same installation and evidence scope;
     - it recompiles and requires the same plan, semantics and effective configuration, including
       the artifact tuple and enrollment set;
     - it runs a full fresh preflight;
     - it creates a new snapshot with lineage and a new run through the normal start path.
2. **Fresh-run policy in the persistent owner (`owner.py`).** `admit_fresh` runs under the owner lock
   before any service, staging or process acquisition. It refuses:
   - a reused run ID or start operation ID;
   - a backend request that changed after admission;
   - an incomplete or self-referencing rerun lineage (same source run, parent snapshot or rerun
     operation);
   - a source run that is still active;
   - a source claim recorded as `attempted` or `unresolved`, refused with
     `RTL_OWNER_RECOVERY_REQUIRED` / `RERUN_SOURCE_OWNERSHIP_UNKNOWN` because unknown ownership never
     activates.
3. **Single-use permits and original handles.**
   - In `execution.py`, `RunDriver` registers each newly issued `HostExecutionPermit` with the owner
     before the claim. The permit ID, digest and approval reference must be new and bound to the
     run's own start operation.
   - Before the public start, public `read(runId)` must prove that no claim exists yet
     (`MPX-RUN-NOT-FOUND`).
   - A `RenodeRun` context launches at most once (`CHILD_ALREADY_ACQUIRED`).
   - The launched `OwnedChild` reference is registered once per run. A refused handle is still
     released through owned cleanup.
   - Nothing reconstructs authority from a PID, name or record.

## Commands and results

The exact argv, timing, exit status and original/retained digests are in `commands/<id>.json` and
`candidate-evidence-manifest.json`. Sanitized logs are retained as `commands/<id>.{stdout,stderr}.txt`.
The `.txt` suffix is used because the repository ignores `*.log`. Browser JSON reports are retained as
`<id>.browser-report.json`.

| Id | Command | Result |
| --- | --- | --- |
| d | `ruff check` on the changed Python files | exit 0, all checks passed |
| e | `npm run typecheck` | exit 0 |
| f | `npm run build` (frontend unchanged; required by the browser specs) | exit 0 |
| a | pytest `tests/integration/test_hardware_rerun.py -v` | **16 passed** |
| c | pytest `tests/integration/test_recorded_replay_and_rerun.py -v` (generic rerun path) | **8 passed** |
| b | pytest affected selection: 3 `test_renode_verilator_*` contract files, `test_renode_verilator_execution.py`, `test_hardware_verification_evidence.py`, `test_hardware_artifacts.py`, `test_hardware_retention.py`, `test_hardware_external_import.py`, `test_hardware_comparison.py`, `test_hardware_rerun.py` | **436 passed**, 0 failed, 0 skipped |
| g | `npm run test:e2e -- tests/e2e/hardware-verification.spec.ts` (m0-final, native) | **13 passed** |
| h | `npm run test:e2e -- tests/e2e/hardware-artifacts.spec.ts` (m2r1-vcd, native) | **3 passed** |
| i | `npm run test:e2e -- tests/e2e/hardware-comparison.spec.ts` (native) | **3 passed** |
| j | the four `tests/e2e/frozen-rerun-*.spec.ts` on an isolated reference launcher | **34 passed** |
| k | `npx playwright test -c …/stv-t009/probe/playwright.config.ts` (hardware rerun from the Results view, m2r1-none, native) | **1 passed** |

Totals: **pytest** 460 executions (16 + 8 + 436). File a is included again in b. **Browser** 54
passed. **Failures and skips:** none.

**Native runs.**

- **a** (and again in **b**):
  - 3 `m2r1-none` runs: the source S and reruns R1 and R2.
  - 1 `m0-final` source run (`irq-disconnected`).
  - 2 `m2r1-vcd` VCD source runs before the tampering.
  - The rest of a/b repeat the existing native cases of the earlier tasks.
- **g, h, i:** the native browser flows of STV-T005, STV-T007 and STV-T008.
- **k:** 2 native runs, a source and its browser-initiated rerun. Their IDs are in `k.stdout.txt`.

## What the tests prove (and what they do not)

Evidence classes are labeled in each test docstring: FRESH NATIVE, RETAINED NATIVE COPY, FAKE CHILD
and SYNTHETIC.

- **New ID, current permit, no reuse** (FRESH NATIVE).
  - Each rerun has a new run ID and a new snapshot ID with exact lineage (`sourceRunId`,
    `parentSnapshotId`, `sourceSnapshotDigest`, `rerunOperationId`).
  - The documents, plan, semantics, configuration and selection digests are identical to the
    source.
  - The rerun executed natively: its capture binds its own run and snapshot, with a new capture nonce
    and a different capture digest.
  - The owner record shows that S, R1 and R2 have pairwise distinct start operations, permit digests
    and child references. All three claims are `released`.
  - The source evidence tree is byte-identical before and after the reruns.
- **Retained reads have no effects.** Repeated hardware-result and snapshot reads leave runs,
  operations, claims and processes unchanged.
- **Lost acknowledgement, retries and restart.**
  - An identical Idempotency-Key retry returns the same operation and starts nothing.
  - Acknowledgement lost after the durable child start (SYNTHETIC exception): reconciliation maps
    exactly one child.
  - Acknowledgement lost before any start: the operation stays `unknown` / `RERUN_DISPATCH_UNKNOWN`
    and is never replayed.
  - A rerun accepted but never dispatched becomes `unknown` after a real backend restart. Its retry
    returns the same operation and no run.
  - After the restart, a new rerun is refused because the existing `PRIOR_CLAIMS_NOT_RETIRED` fence
    blocks fresh preflight. Capacity stays at 3 claims.
- **Tools absent.** On a RETAINED NATIVE COPY with no installed provider:
  - the original and rerun results read back unchanged;
  - a rerun request returns `RERUN_UNSUPPORTED` with no run, no operation and no process
    (`subprocess.Popen` is forbidden in that test).
- **Changed or missing original artifacts.**
  - Source on `m0-final`, then a restart with `m2r1-none` enrolled: `RERUN_UNSUPPORTED`, because the
    original installation and artifact tuple is not current.
  - SYNTHETIC change of one byte of the private staged ELF, or deletion of the staged model: the
    first rerun is refused with `ADMISSION_REJECTED`, carrying `RTL_INSTALLATION_CHANGED` or
    `RTL_ARTIFACT_MISMATCH`.
  - The latch then makes the next attempt return `PROVIDER_UNAVAILABLE` (503).
  - In each case there is no new run, claim or process, and the original evidence is unchanged.
- **Unknown ownership** (FAKE CHILD + SYNTHETIC `observe → unknown`): the owner is fenced with
  `RUN_OWNERSHIP_UNRESOLVED`. Reruns of both a completed run and the unknown run are refused with
  `ADMISSION_REJECTED` / `RTL_OWNER_RECOVERY_REQUIRED`, without a claim.
- **Owner seam** (SYNTHETIC): exact refusal codes for every fresh-run rule, permit reuse or second
  permit, and handle reuse or second handle. A second launch in one context is refused. A refused
  handle is still released, the owner is not fenced and no live descendant remains.
- **Browser** (k): the existing Results control is enabled for a hardware run and creates a new native
  run with correct lineage. The original result is byte-equal afterwards.

## Decisions (author, under the user's autonomy instruction)

1. **Reuse the generic rerun path.** The design states "No new generic dispatch implementation is
   required". `api/reruns.py`, `runs/frozen.py` and the UI are unchanged. The provider opts in through
   its descriptor.
2. **Interpretation of "changed/missing original artifacts".** The original frozen artifact tuple and
   installation must equal the current enrollment, and the current enrolled bytes must still verify.
   Both are enforced before the owner by the generic path and the adapter's existing rechecks. The
   owner adds the identity, permit, handle and ownership rules.
3. **Refusal codes.**
   - The new provider problem code `RTL_FRESH_RUN_REQUIRED` covers identity, permit and handle reuse.
   - Unknown source ownership reuses `RTL_OWNER_RECOVERY_REQUIRED`.
   - The closed `reasonCodes` set of the hardware-result contract was not extended. A pre-claim
     refusal surfaces as the run `reason`; a dispatch refusal surfaces as the existing generic
     `PROVIDER_TASK_PREPARATION_FAILED`.
4. **Bounded fresh record.** The record is in memory, capped at 1024 dispatches per owner lifetime and
   never pruned; when it is full the owner refuses instead of forgetting. Child handles are recognised
   by their public random `reference`, so no strong reference keeps a handle alive.
5. **Browser coverage as an evidence probe.** No e2e file is allowlisted to STV-T009, so the browser
   check lives under the allowlisted evidence glob as `probe/`. It is not part of the product
   regression suite.

## Deviations from `implementation-files.json` (unavoidable, recorded)

- `services/studio-api/src/xverse_studio/providers/renode_verilator/adapter.py` is allowlisted to
  STV-T003. The descriptor is emitted only there, and the contract assigns the M1
  `reruns_enabled=False` flip to STV-T009. The diffstat is 9 insertions and 1 deletion; commit `91bb2199` says "7 lines", which understates it. The change is `reruns_enabled = True` and
  `_rerun_contract()`, which reads the owner module.
- `tests/contract/test_renode_verilator_admission.py` is allowlisted to STV-T002 and STV-T003. Its
  one M1 assertion that pinned "rerunContract absent" now pins the STV-T009 contract.

Neither change touches any other behavior. Both need the affected review required by
`amendmentPolicy`.

## NOT_RUN and limitations

- **Windows:** NOT_RUN (ADR-0069 hold).
- **Rerun after a verified public retirement:** NOT_RUN. Retirement is explicit host maintenance with
  no Studio surface. Until it happens, the restart fence blocks all reruns of pre-restart runs.
- **Whole-candidate Linux regression** (`linux-regression-selection`): STV-T010 scope, not run here.
- **Separate read-only review:** not performed. It must be recorded before any repair.
- **Freshness across restarts:** the fresh record is in memory. Across a restart, freshness rests on
  the ledger run-ID check, the public `read` that requires no prior claim, and the
  `PRIOR_CLAIMS_NOT_RETIRED` fence. If the public read finds an unexpected existing claim, the run is
  refused, and the existing abandon path fences the owner.
- **Defense-in-depth checks:** `RERUN_SOURCE_OWNERSHIP_UNKNOWN` and the permit and handle reuse
  checks are practically unreachable while the global fence and single-use admission exist. They are
  exercised only at the owner seam (SYNTHETIC).
- **Fault injection:** the lost-acknowledgement and crash-before-dispatch cases inject exceptions
  around `runs.start` or `Reruns.dispatch`. They are not process crashes.
- **Untimed fresh admission:** a rerun's fresh preflight hashes the full Renode runtime closure
  inside the generic rerun acceptance transaction (existing design). The time was not separately
  measured.
- **Environment:** the shared disk had about 16–18 GB free during the runs. Temporary data was
  removed afterwards.
