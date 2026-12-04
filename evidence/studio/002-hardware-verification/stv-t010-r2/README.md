# STV-T010 successor r2 evidence — repairs of review round 1

**Task:** Studio 002 / platform 024 `STV-T010` (M2), with STV-T009 owner repairs. **Requirements:** RV-FR-013,
RV-FR-016, RV-FR-018. **Supersedes:** [`../stv-t010-r1/`](../stv-t010-r1/README.md) (see its `SUPERSEDED.md`).
**Review repaired:** `../reviews/stv-t010-review-round1.md` (0/1/7).
**State:** task-local verification of the repairs. No full suite was run: A-002 §9 item 3 repeats after S-R on
the final pair. No aggregate case closed; no user acceptance. Windows NOT_RUN.

## Candidate identity

| Item | Value |
| --- | --- |
| Studio | `026f1f686c47f3e2093b830d25f1018fa91a092f` (repairs on `65b37f90`); clean before and after (`run/git-*.txt`) |
| Platform | `f00552dd3f7796e5879c5da45b22ce1b88b8bf54` (A-006/A-007 text and adapter row; allowlist SHA-256 `2c92ebd695459ea5483ad6b19af04728e7e9edfea704a967eddae893769f8866`, 95 entries, consistency check ok); includes erratum E1 `601acd017` |
| SDK pin | interim `ba3439a7` (S-R not performed) |

## Finding dispositions

| Id | Severity | Disposition |
| --- | --- | --- |
| T10-01 | Major | **Resolved by A-002 erratum E1** (platform `601acd017`): §9's isolation precondition is scoped to this work's processes and other acceptance runs; foreign load is recorded. Under E1, the r1 item-3 run (Studio `831282f8`) passes; E1 is pending explicit user acceptance with A-002. Records corrected (`../stv-t010-r1/SUPERSEDED.md`, Studio and platform `validation.md`). |
| T10-02 | Nit | A-007 test: the cancel timestamp is recorded before the cancel-command write (Studio `026f1f68`); A-007 addendum (platform `f00552dd3`). |
| T10-03 | Nit | `owner.py`: quarantine entries keep their refusal reason. Maintenance closes only `CHILD_REGISTRATION_FAILED` handles (this run's own new child, never held by a run), after an observed exit. `CHILD_HANDLE_REUSED` / `CHILD_ALREADY_BOUND` handles are reported `held-refused` and are never observed, stopped or closed, so no descriptor is closed twice. Docstrings and the `execution.py` comment aligned. Test: the refused-handle test asserts `held-refused`, no stop and the quarantine kept for `reused-reference`; `closed-after-exit` for `registry-fault`. |
| T10-04 | Nit | New test `test_fake_child_prepare_task_refusals_are_retained_with_their_code_and_reason` covers `ACTIVE_RUN`, `ALREADY_DISPATCHED`, `CLAIM_CAPACITY_EXHAUSTED`, `RUN_DIRECTORY_MISMATCH`, `SERVICE_ROOT_UNAVAILABLE` (retained `{code, reason}` equals the Problem code; nothing acquired; no fence). Consistent codes: the run's failure reason token is the registry's own reason, equal to the owner's refusal/fence reason; the run's code stays `RTL_SOURCE_CHANGED` (closed result vocabulary); a registry fault is recorded as `RTL_OWNER_RECOVERY_REQUIRED`. |
| T10-05 | Nit | A-006 and the `adapter.py` allowlist row name `request_digest` (platform `f00552dd3`). |
| T10-06 | Nit | 001 `tasks.md` / `traceability.json` cross-reference updated additively (A-007; node classification). |
| T10-07 | Nit | STV-T010 is unchecked in both repositories: implemented, task-local verification passed, review closure pending. Each result's executed Studio/platform revision is listed in both `validation.md` files. |
| T10-08 | Nit | A-007 wording fixed; r1 errata in `../stv-t010-r1/SUPERSEDED.md`; `12d53f2fb` named in the review records (checked by round 1). |

## Commands and outcomes (clean `026f1f68`; waited until no process of this work ran)

| Id | Command | Result |
| --- | --- | --- |
| n1–n5 | A-007 node `test_public_service_start_cancellation_releases_actual_owned_children` | **5/5 passed** (5.2–5.5 s) |
| r | `tests/integration/test_hardware_rerun.py` | **24 passed** (23 + the new T10-04 test) |
| o | `tests/contract/test_renode_verilator_owner.py`, `tests/integration/test_renode_verilator_execution.py` | exit 1: **53 passed, 1 failed** — `test_native_direct_renode_run_retains_actual_two_phase_capture[poll-and-irq]`, `/proc` sampler `max_gap` 18.0 ms > 10 ms |
| o2 ×3 | that function alone (both variants) | 2/2 passed, 2/2 passed, **1 of 2 failed** (`[irq-disconnected]`, 10.7 ms > 10 ms) |
| l | `ruff check` on the four changed files | exit 0 |

The `o`/`o2` failures are the known load-sensitive STV-T004 sampler bound (seen before in `stv-t007-r4` b and the
A-002 S-A run); r2 changes nothing on the launch or sampling path. During `o`/`o2`, external pytest processes
(outside this work) ran and load1 was 9.8–20.1. **Risk:** this node can produce an unmatched failure in the A-002
§9 item-3 repeat after S-R; it passed in both full-suite runs of this task (r0, r1).

## NOT_RUN and open items

- NOT_RUN: full suite (repeats after S-R); Windows; live Autoverse; real Palladium (M3b); live resync during an
  active hardware run; native cancel-before-trace-close; natively complete trace coverage (A-004).
- Review closure of this successor; A-002 S-R and its §9 repeat; user acceptance of A-002 (with E1)..A-007 and
  of the exact candidate.
- Open nits T8R2-01..04; the STV-T004 sampler bound (above).

## Files

`commands/<id>/` (argv, cwd, times, exit, concurrency with ours/external split, console), `reports/*.xml`,
`run/`, `scripts/` (redacted copies of the scripts that ran, including the record-update scripts),
`transform.json`, `candidate-evidence-manifest.json`, `SHA256SUMS` (covers every other file).
