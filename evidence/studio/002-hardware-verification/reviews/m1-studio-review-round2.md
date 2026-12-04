# M1 Studio implementation review — round 2 (read-only)

- **Reviewer:** independent read-only reviewer (Claude Opus 5.5) with no prior context. No repository file was modified; this report is the only file written.
- **Repository / worktree:** xverse-studio `worktrees/studio-002`, branch `feature/002-hardware-verification-workbench`, HEAD `d2f11311cf6058de34a0d9e4f2f7fb9376d305d3`. The working tree was clean before and after the test runs.
- **Change under review:** `git diff d15369db d2f11311` (7 files, +356/−48). Product code: `providers/renode_verilator/{adapter,evidence,execution}.py`. Tests: `tests/contract/test_renode_verilator_{admission,owner}.py`, `tests/integration/test_renode_verilator_execution.py`, `tests/e2e/hardware-verification.spec.ts`. No `specs/` or `docs/` record and no evidence bundle changed.
- **Round-1 input:** `evidence/reviews/m1-studio-review-round1.md` (0 Blocker / 2 Major / 10 Nit).
- **Normative target:** platform-024 `specs/024-rtl-verification-studio/design_draft.md` §7, §9–§12; `contracts/runtime-and-evidence.md` (including "Closed child environment (amendment A-001)", control/marker/cleanup paragraphs at lines 61–65 and 147–149, and the result vocabulary at lines 166 and 178); `implementation-files.json`.
- **Also read for context:** the surrounding `RunDriver` (`execute`, `_abandon`, `_start`, `_observe`, `_settle`, `classify`), `RenodeRun._check`/`startup_check`, `owner.release_run`/`record_attempt`, `enrollment.verify_current`/`check_trust_record`, `installation.read_member`/`runtime_closure`, and the installed SDK `xverse/maestro/execution/runtime.py` (`read`, `_claim`, `start`) to confirm that `MPX-RUN-NOT-FOUND` also consults the on-disk claim file. Also `App.tsx` stream recovery and the panel's use of the descriptor.

## Verification executed (read-only, after sourcing `env.sh`)

| Command | Result |
|---|---|
| `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider -rs tests/contract/test_renode_verilator_owner.py tests/integration/test_renode_verilator_execution.py tests/contract/test_renode_verilator_admission.py tests/integration/test_hardware_verification_evidence.py` | **229 passed, 0 skipped**, 1 warning (Starlette deprecation), 238.43 s, exit 0 |
| The same interpreter, `-k "native_stop_after_readiness or native_cancel_before_ready or pre_start or fault_before_any_claim"` on the execution and owner files, repeated 5 times | **5/5 runs: 5 passed** each (~22 s per run) |
| `STUDIO_BROWSER_REPORT=<scratch> STUDIO_BROWSER_OUTPUT=<scratch> npm run test:e2e -- tests/e2e/hardware-verification.spec.ts` | **13 passed, 0 skipped**, 2.6 min, exit 0. Annotations: stop-race branch `completed; stale-version stop refused (sent 1, current 4 stopped)`; reconnect `transport lost while preparing; resync attempted during the loss; down until stopped; recovered via run-state read and retained history` (no stream response after restore) |

These results reproduce the counts in the commit message for (a) and (b). They are reviewer observations and not a retained evidence bundle (see M1R2-06).

## (a) Round-1 Majors

### M1-01 — repaired
- `_hold_completion` (`tests/integration/test_renode_verilator_execution.py:516`) monkeypatches `RenodeRun.poll_capture` on the test side only. It returns `None` until `intent.event` is set. The real fixed script publishes the capture and then waits for the owned `stop.json` under its 30 s watchdog, so normal completion cannot race the control. `_hold_readiness` (`:528`) holds `_wait_ready` inside the aggregate budget until a user intent exists. The `control_gate=_child_launched` check proves the direct child was launched before the control was sent. Neither hook is in product code.
- The assertions are now strict:
  - Stop: `("stopped","complete")`, `("user-stop",["RTL_CANCELLED"],"released")`, `startedAt` present, `stopMarkerPublished`, `exitObserved == "after-stop-marker"`, `signalledByPublicStop is False`, `controlReceiptToReleaseNs ≤ 5e9`, command result completed with a `stop-` id, capture verified, child-env removed.
  - Cancel: `user-cancel`, no `startedAt`, `platformStatus.failureCode == "RTL_CANCELLED"`, launched and released.
- The tests passed 6/6 times across the two runs. The e2e race test is now explicitly annotated as a race and points at the deterministic proofs.
- **Residual (M1R2-01):** the native stop lands in the post-capture marker-wait window, not in the blocked `RunFor` call. The test name was honestly changed from "during RunFor" to "after readiness". However, the native SIGTERM path for a stop inside `RunFor` (design §9 / line 229: "Stop during RunFor uses this path too") is now covered only by the fake child (`test_user_stop_while_waiting_for_capture_is_released_within_budget`). No record says so.

### M1-02 — repaired, with the narrower clause recorded NOT_RUN (author decision 1)
- A test-side HTTP proxy (`outageProxy`) drops every socket, including the established event stream, and refuses new connections. It never fabricates a response.
- The test asserts:
  - an established `events` 200 before the outage;
  - a backend-direct `preparing|running` state;
  - a `resync` request issued after the outage;
  - a cursor (`after=`) events retry;
  - recovery with no main-frame navigation, the terminal state rendered, "Retained history available", and exactly one run.
- `page.reload()` and `setOffline` are gone. The existing recovery path (stream error, then resync, then cursor retry, then the 2 s state poll) is genuinely exercised for a run that was active when the connection dropped.
- **Residual (M1R2-02):** the active-at-disconnect proof is a read made *before* `proxy.drop()` (`hardware-verification.spec.ts:993–996`). The `resync`-after-outage assertion makes a false pass unlikely, because a terminal stream would end with `stream.end` and no resync. Still, the strongest proof is cheap: a probe read *after* the drop that is still non-terminal. The round-1 request for an owner-claim count was replaced by `runsOf == 1`, which is adequate given the SDK's `O_EXCL` claim.

## (b) Repaired nits — correctness and regression check

### Cancel during the pre-start recheck (new settlement, `execution.py:511`, `:1355–1372`)
- `startup_check` raises `RunFailure` (an `ExecutionInputError`/`ValueError`, **not** an `InstallationError`). It therefore passes through `verify_current`'s `except InstallationError` handlers and `read_member`'s `except OSError` without latching the enrollment. `_start` catches it, and `_settle(None)` runs.
- The run is settled `stopped/user-*` only when `release_run(claimed=False)` proves `MPX-RUN-NOT-FOUND`. The SDK `read` checks both `_runs` and the on-disk `*.claim.json`, so that is a real no-claim proof.
- `host_permit` pops the admission before rechecking, so no permit can survive.
- `commandResults[op] = {completed, platformStopOperationId: null}` matches runtime-and-evidence.md:61 (nothing to release, no public stop).
- The supervisor's `request_stop` exits once `start_returned` is set.
- No ownership or fencing rule is violated. **Correct.**

### Pre-claim fence change (`_abandon`, `execution.py:1237–1263`)
- `_abandon` uses the same public-read proof as `_settle(None)` and runs on the same thread as `_start`, so no claim can appear after the proof.
- A partially written claim (`O_EXCL` created, then the write failed) reads as `MPX-CLAIM-INVALID`, which counts as "exists" and fences.
- A non-`ExecutionInputError` from `service.start` after `_claim` leaves the run in `_runs` or on disk, which also fences.
- An exception from the proof itself fences.
- A fault after a settled claim still fences: the second `release_run(claimed=True, released=False)` behaves as before.
- The test covers both branches.
- **Correct.** The new state.json reason `RTL_OWNER_TASK_FAILED` is undocumented (M1R2-07).

### M1-03 (`classify`, `execution.py:1098`)
- Escalation on the normal-completion path now reports `cleanup: "failed"` together with `RTL_CLEANUP_FAILED`, so the field and the code no longer contradict.
- The owner still treats `failed` as handle-released (`released` includes `failed`), so there is no spurious fence.
- The dropped `stopMarkerPublished`/`exitObserved` conditions follow runtime-and-evidence.md:149 ("If exit is first observed after stop/completion intent was selected … records the actual observed state").
- Exit before intent is still `unexpected-exit` through `_observe`.
- Completion is still selected only after an observed-running child.
- The user-stop path is unchanged: SIGTERM on a stop during `RunFor` remains a success, per design line 229.
- **Correct.**

### M1-06
- The deadline and intent callback now runs between 1 MiB chunks of the Renode runtime closure, which dominates the cost (~187 MB).
- The implementation inventory, `read_bundle` (9 members including `libVtop.so`), `host_binding` and `_verify_published` are still not bounded (`enrollment.py:806–820`).
- **Partially repaired** (M1R2-04). A pre-claim startup timeout now reports `stopReason: null` (M1R2-03).

### M1-07
- **Repaired** (see "Pre-claim fence change" above).

### M1-08
- `available` is now `latched is None`, and the latch is published as `blockedReasons` (`adapter.py:136–173`).
- Preflight now reports `unavailable/PROVIDER_UNAVAILABLE` with a re-enroll message. The test expectation was updated. This is consistent with runtime-and-evidence.md:27 ("latches admission unavailable until explicit restart/re-enrollment").
- `/capabilities` now performs a bounded trust-file read that can itself latch a trust change. That is acceptable because latching on an observed change is the contract.
- The panel still renders the enrolled inventory and "Apply enrolled build". Round 1 allowed either the descriptor or the panel, so this is accepted.
- **Repaired.**

### M1-10
- The docstrings (`adapter.py:9–14`, `evidence.py:838–845`) and the renamed admission test are **repaired**.
- The commit-history correction for the A-001/A-002 attribution was not recorded in any traceability note (M1R2-06).

### M1-04
- A limitation string was added to the descriptor `LIMITATIONS` (`adapter.py:77–78`).
- It gives no exact maintenance procedure, and nothing was added to the 002 docs, acceptance or readiness text.
- **Partially repaired** (M1R2-05).

No regression was observed: all 229 + 13 tests pass, and the repaired tests are stable over 5 repeats.

## (c) Author decisions

1. **Live resync completing while the run is still active → NOT_RUN.**
   - **Acceptable.** The e2e backend is a separately spawned launcher process, so the test-side holds used in pytest are not available without a product or launcher hook. The App is outside the allowlisted change scope for this repair, and the test honestly annotates that recovery happened through the run-state read after the run was terminal.
   - The stated reason ("fixed sub-second recipe") is incomplete. The outage already occurs during the natural `preparing` window, which lasts several seconds (hashing and Renode start). A short outage restored while the run is still `preparing` was not attempted and may be feasible.
   - Record the NOT_RUN against design §10 step 6 / RV-AC09 with that caveat.
2. **Deferral of M1-05, M1-09, M1-11, M1-12.**
   - **Acceptable in substance.** M1-05 is a semantics/documentation choice. M1-09 needs a platform schema decision. M1-11 is a records-only item.
   - M1-12 is the weakest: trust-record.md lists the two cases as RV-AC04/05 acceptance items. It is acceptable only if recorded as NOT_RUN against RV-AC04/05 so that M1 closure does not claim them.
   - **Not yet honestly recorded:** the commit message says "Deferred with reasons" but gives no reasons. No repository-owned record (`specs/002-hardware-verification-workbench/{validation,review,traceability}`, all allowlisted in `recordsAllowed`) carries them (M1R2-06).

## (d) Findings (round 2)

No new Blocker or Major was found in the changed code.

### M1R2-01 — Nit — Native in-RunFor stop (public SIGTERM) path is not recorded as fake-only
- **Where:** `tests/integration/test_renode_verilator_execution.py:516–568`. The round-1 test was "stop during RunFor".
- **Evidence:** the hold places the native stop in the post-capture `stop.json` wait. The test asserts `signalledByPublicStop is False`, i.e. the cooperative path. Design line 229 states that stop during RunFor uses the same owned path, with SIGTERM if needed. Natively, that is exercised only by the race e2e (in this run it took the completion branch). The deterministic coverage is the fake child (`test_renode_verilator_owner.py:591`).
- **Repair:** record "native stop inside RunFor (SIGTERM via public `OwnedChild.stop`): fake-child only / native NOT_RUN" in the 002 validation record.

### M1R2-02 — Nit — Reconnect test proves the active state before, not after, the drop
- **Where:** `tests/e2e/hardware-verification.spec.ts:993–996`.
- **Evidence:** `atOutage = await runState(runId)` is followed by `proxy.drop()`. The run could reach a terminal state in between. The later resync-request assertion makes a false pass unlikely but does not prove the state directly.
- **Repair:** after `proxy.drop()`, read the state through the probe and assert it is still `preparing|running` (states are monotonic, so this proves the run was live at the drop). Optionally keep the pre-drop read.

### M1R2-03 — Nit — A pre-claim startup timeout reports `stopReason: null`; a post-claim one reports `startup-timeout`
- **Where:** `execution.py:1355–1366` (the `_settle(None)` branch only maps user intents to a stop reason); `_FAILURE_REASONS["RTL_STARTUP_TIMEOUT"]` at `:1025`.
- **Evidence:** `test_pre_start_installation_recheck_is_bounded_by_the_startup_budget` asserts `reasonCodes == ["RTL_STARTUP_TIMEOUT"]` and does not assert `stopReason`, which is null. The same aggregate-budget overrun after the claim yields `stopReason: "startup-timeout"`. This is not a false success, but it is an inconsistent projection of one closed vocabulary (runtime-and-evidence.md:178).
- **Repair:** in the `snapshot is None` branch, set `stopReason` to the `_FAILURE_REASONS` stop reason when the refusal code maps to one (`startup-timeout`), and assert it in the test.

### M1R2-04 — Nit — The M1-06 deadline bounds only the runtime closure
- **Where:** `enrollment.py:806–820`.
- **Evidence:** `implementation_preimage(...)`, `host_binding(...)`, `read_bundle(...)` and `_verify_published(...)` hash without the callback. The design §7 rule ("Hash/copy loops check the aggregate deadline between bounded chunks") is still only partly met. It is low risk, because the overrun is caught at the next check as `RTL_STARTUP_TIMEOUT`.
- **Repair:** pass `deadline` to those loops, or record and measure the residual unbounded part.

### M1R2-05 — Nit — The M1-04 limitation lacks the exact maintenance procedure and the 002 records
- **Where:** `adapter.py:77–78`.
- **Evidence:** the descriptor text names "explicit host maintenance through the public SDK recovery retirement", but there is no procedure (which call, preconditions, what proves verification). No 002 acceptance or readiness text was added, and STV-T009 is not referenced.
- **Repair:** add the procedure, or an explicit deferral to STV-T009, to the 002 records.

### M1R2-06 — Nit (acceptance precondition) — Dispositions, NOT_RUN clauses and successor evidence exist only in the commit message
- **Where:** commit `d2f11311` message. No change under `specs/002-hardware-verification-workbench/` or `evidence/studio/002-hardware-verification/`.
- **Evidence:**
  - The "(a) 229 passed; (b) 13 passed" re-verification of the successor has no retained bundle (argv, tool identities, exit status, logs, hashes). The previous candidate had one: `stv-t004/candidate-evidence-manifest.json` for `4201de94`. The round-1 M1-01 repair explicitly asked to "retain the result".
  - The NOT_RUN decision, the four deferrals ("with reasons", none given), the M1-10 history correction, the M1-11 cross-task edits and the test-side holds are not in any record. AGENTS.md says that missing evidence cannot support acceptance.
- **Repair:** before M1 closure, write a successor evidence manifest bound to `d2f11311` (or its successor), and record every disposition, reason and NOT_RUN clause in the allowlisted 002 `validation.md`/`review.md`/`traceability.json`.

### M1R2-07 — Nit — New state.json reason `RTL_OWNER_TASK_FAILED` is undocumented
- **Where:** `execution.py:1258`.
- **Evidence:** the token is in neither the result `reasonCodes` vocabulary nor the Problem code list in runtime-and-evidence.md:242. state.json `reason` is an open Studio field (other providers use their own tokens), so this is not a contract violation.
- **Repair:** document it in the 002 records, or reuse an existing documented token.

## Round-1 disposition check

| Round-1 | Severity | Claimed | Verified disposition | Notes |
|---|---|---|---|---|
| M1-01 | Major | Repaired | **Repaired** | Deterministic test-side holds, strict assertions, 6/6 passes; residual M1R2-01 |
| M1-02 | Major | Repaired + NOT_RUN | **Repaired; NOT_RUN acceptable** | Real outage of the live stream while preparing; residual M1R2-02; record the NOT_RUN (M1R2-06) |
| M1-03 | Nit | Repaired | **Repaired** | Matches runtime-and-evidence.md:149; no new fence |
| M1-04 | Nit | Limitation text | **Partially repaired** | M1R2-05 |
| M1-05 | Nit | Deferred | **Deferred — acceptable** | Reason not recorded (M1R2-06) |
| M1-06 | Nit | Repaired | **Partially repaired** | Closure only (M1R2-04); new cancel settlement correct; M1R2-03 |
| M1-07 | Nit | Repaired | **Repaired** | Public-read proof includes the on-disk claim; both branches tested |
| M1-08 | Nit | Repaired | **Repaired** | Descriptor unavailable + blockedReasons; panel unchanged (allowed) |
| M1-09 | Nit | Deferred | **Deferred — acceptable** | Needs a platform schema issue; reason not recorded |
| M1-10 | Nit | Repaired | **Repaired (code)** | History note not recorded (M1R2-06) |
| M1-11 | Nit | Deferred | **Deferred — acceptable** | Records-only; must land before closure |
| M1-12 | Nit | Deferred | **Deferred — conditionally acceptable** | Must be recorded NOT_RUN against RV-AC04/05 |

## Counts

- Blocker: **0**
- Major: **0**
- Nit: **7** (M1R2-01 … M1R2-07; M1R2-06 is an acceptance precondition)
- Round-1: 2 Majors and 5 Nits repaired, 2 Nits partially repaired, 4 Nits deferred (acceptable, provided they are recorded).
