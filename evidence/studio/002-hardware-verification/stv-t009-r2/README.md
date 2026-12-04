# STV-T009 repair r2 evidence — fail-closed handle registration and quarantine

**Task:** Studio 002 / platform 024 `STV-T009` (M2), RV-FR-013. It contributes the rerun clauses of
RV-AC18.

**Supersedes:** [`../stv-t009-r1/`](../stv-t009-r1/README.md) (candidate `659e4500`). That bundle in
turn superseded [`../stv-t009/`](../stv-t009/README.md).

**Review:** independent review round 2, `${VSDX_ROOT}/evidence/reviews/stv-t009-review-round2.md`
(0/0/4). Its hash is in the manifest.

**State:** this is task-local evidence.
- No aggregate acceptance case is closed, and no user acceptance is implied.
- The Studio `specs/002…` records were not edited.
- A review of this repair is still required.

Everything in the r1 README still holds for the unchanged parts: candidate inputs, decisions, native
runs, browser results and deviations. The exceptions are the corrections listed below.

## Candidate identity

| Item | Value |
| --- | --- |
| Studio branch | `feature/002-hardware-verification-workbench` |
| Executed candidate | `2474d15c`: repair `19593d80` (code: `owner.py`, `execution.py`) plus `2474d15c` (tests), on top of `14e56c4f`. The tree was clean and HEAD unchanged before and after the command set. |
| Evidence commit | The next commit adds this directory and `../stv-t009-r1/SUPERSEDED.md`. It is a docs-only successor. |
| Platform (read-only) | The worktree is at `9f5117db5`. The normative inputs equal the stated pin `7b8234674`, except `contracts/runtime-and-evidence.md`, which changed only through amendment A-005 (see below). Hashes are in the manifest. |
| Native inputs | Unchanged from r1: `m2r1-none`, `m2r1-vcd` and `m0-final`, with hashes in the manifest. No bundle was modified. |

## Repairs

- **T9R2-01 — fail closed on any registry failure.** Before the owner's child registry is called, the
  run marks the handle refused and its `childState` unknown. Only a successful registration clears
  those marks.
  - Any exception means ownership is unknown, not just `ExecutionInputError`. The reason is
    `CHILD_HANDLE_REUSED` for an `ExecutionInputError` and `CHILD_REGISTRATION_FAILED` for anything
    else.
  - A live child is therefore never reported `released`, and its staging is never removed.
  - New test case `registry-fault`: the registry raises `TypeError`.
- **T9R2-02 — quarantine instead of discard.** A refused handle is kept in the owner's bounded
  quarantine (`describe()["quarantine"]`, at most 128 entries; each refusal also fences the owner).
  - Its pidfd stays open and it is never signalled.
  - `release_quarantined_exited()` is a host-maintenance call, also run at `close()`. It closes a
    handle only after `observe()` reports `exited`, through `OwnedChild.stop`, which sends no signal
    to an exited child.
  - It neither lifts the fence nor settles the claim.
  - The tests (both cases) show all of this:
    - maintenance returns `running` and does nothing while the stand-in is alive;
    - the stand-in exits only through its own watchdog;
    - maintenance then reports `closed-after-exit`;
    - the single `stop` call observed the state `exited`;
    - the quarantine ends empty with no live descendant.
- **T9R2-03 — wording corrections.**
  - The r1 README said "Every owner refusal is retained". In r1, `prepare_task`'s pre-existing
    `RTL_OWNER_BUSY`, `RTL_RUN_ROOT_FULL`, run-directory `RTL_SOURCE_CHANGED` and service-root
    `RTL_OWNER_RECOVERY_REQUIRED` refusals were **not** recorded.
  - From r2 they are recorded, with the reasons `ACTIVE_RUN`, `ALREADY_DISPATCHED`,
    `CLAIM_CAPACITY_EXHAUSTED`, `RUN_DIRECTORY_MISMATCH` and `SERVICE_ROOT_UNAVAILABLE`.
  - Every `prepare_task`, fresh-run, permit, handle and pre-start-read refusal is now retained. The
    store is bounded to 128 entries, oldest dropped first.
  - The `owner.py` docstring is aligned with deviation 4: `RTL_FRESH_RUN_REQUIRED` as a `Problem` code
    never reaches HTTP transport. It does reach HTTP bodies as the **record-full readiness diagnostic**,
    both in preflight `diagnostics` and in `ADMISSION_REJECTED` responses to rerun and start. It is also
    written to `run.reason` on a pre-claim `RunDriver` refusal. The planned contract amendment should
    cover all three uses.

## Commands and results (scope requested for r2)

| Id | Command | Result |
| --- | --- | --- |
| d | `ruff check` on the changed Python files | exit 0 |
| a | pytest `tests/integration/test_hardware_rerun.py -v` | **23 passed** |
| b | pytest on the 10 affected files (as r1) | **446 passed**, 0 failed, 0 skipped (r1 had 445; the new case is `registry-fault`) |

Browser specs, typecheck and build were **not re-run** for r2. Their r1 results (`../stv-t009-r1/`,
candidate `659e4500`) stand, because r2 changes no frontend, API or browser-visible behavior. The r2
code changes only the refused-handle path, refusal recording and docstrings; that path is unreachable in
normal flows. Native Renode runs occur in a and b exactly as in r1.

## Open items and limitations

- **T9R2-04 (pre-existing, not changed):** the owner re-reads `request.json` and accepts it when its
  run, operation, snapshot ID, configuration digest and self-consistent snapshot digest match. It is
  not bound to the digest that `admit_dispatch` admitted. A trusted writer could change the lineage keys
  self-consistently between the two reads. The file is backend-owned. The repair is to carry the
  admitted request digest in the admission, which needs an `adapter.py` change; it is deferred to a
  later successor or STV-T010.
- **Quarantined handles:** a quarantined child stays alive until its own watchdog. The enrolled
  recipe's owner watchdog is 30 s; the stand-in used here waits 4 s. Explicit host maintenance can
  only observe and close it after exit. Nothing signals it.
- **Amendment A-005:** platform `9f5117db5` adds `RTL_FRESH_RUN_REQUIRED` (409, reason detail `record-full`)
  to the contract's `Problem` code list. It is pending explicit acceptance.
  - Once accepted, r1 deviation 4 is resolved for the `Problem` and readiness uses.
  - The code is still written to `run.reason` on a pre-claim `RunDriver` refusal. A-005 does not
    mention this use explicitly.
  - The code stays outside the hardware-result `reasonCodes`, by design.
- **Deviations and NOT_RUN:** unchanged from r1, except deviation 4 as described above. They are `adapter.py`, the admission-test assertion,
  the probe location, `RTL_FRESH_RUN_REQUIRED`, Windows, a rerun after retirement, STV-T010 regression,
  and a review of this repair.
