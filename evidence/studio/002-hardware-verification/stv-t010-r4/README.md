# STV-T010 successor r4 evidence — closure review round 2 repairs and disclosures

**Task:** Studio 002 / platform 024 `STV-T010` (M2). **Supersedes:** [`../stv-t010-r3/`](../stv-t010-r3/README.md)
(hash-locked; its errors are corrected here and in its `SUPERSEDED.md`).
**Review repaired:** `../reviews/stv-t010-review-round2.md` (0/1/3).
**State:** records and test-only repair. No full suite here: A-002 §9 item 3 is repeated after the S-R re-pin, under
errata E1 and E2. No aggregate case closed; no user acceptance. Windows NOT_RUN.

## Candidate identity

| Item | Value |
| --- | --- |
| Studio | `81a03184d5980c4eacbf321343934a2ecf7b71e4` (T10R2-02 test-only repair on `7bcc0650`) |
| Platform | `34eaab0bf` and later records commits (A-002 erratum E2 `a4374839a`, corrected in `34eaab0bf`); allowlist unchanged (SHA-256 `8a5ab62c…e9fd`, 95 entries) |

## T10R2-01 (Major) — disclosure and corrected assessment

**The aborted `9ca16354` run** (`../stv-t010-r3/prior-aborted-9ca16354/`) was described in r3 as "stopped …; partial
logs only". That hid two test failures of the node under review. It ran on clean `9ca16354` with platform
`a744e28e0`, while external pytest processes were running and load1 was 11–15. `9ca16354` → `ed78dd1f` changes only
how attempts are recorded, not the retry rule.

| Run | `poll-and-irq` max gaps (ms) | `irq-disconnected` max gaps (ms) | Exit |
| --- | --- | --- | --- |
| n1 | 11.3, 11.8, 6.5: passed on attempt 3 | 10.6, 10.5, 8.4: passed on attempt 3 | 0 |
| n2 | 10.2, 11.8, 10.8: **all 3 missed; test failed** | 9.7: passed | 1 |
| n3 | 10.9, 10.2, 10.6: **all 3 missed; test failed** | 10.1, 7.8: passed on attempt 2 | none; stopped by the author after its summary "1 failed, 1 passed" |

**Attempt statistics** (recount from all retained r3 console records; only gap-evaluated attempts are counted,
because an attempt that failed another assertion was not recorded before `ed78dd1f`):
- at load1 ≥ 8 (aborted run and `a245886a` runs, load1 8.3–38.1): **17 of 33 attempts missed** the 10 ms bound;
  in the aborted run (load1 11–15), **2 of 6 variant executions exhausted all three attempts**;
- at load1 2–4 (final `ed78dd1f` run): **0 of 12 attempts missed**.

The review counted 35 attempts, which includes two unrecorded ones; the miss count is the same.

**Corrected assessment.** The r3 claim "A-008 removes the sampling-gap flake" is **withdrawn**. A-008 bounds the flake
only at moderate load. At low load (load1 2–4) no attempt missed. At load1 ≈ 8–15 about half the attempts miss, and
the node can exhaust all three attempts. The r3 advice "run it at moderate host load" was neither checkable nor
sufficient. It is replaced by the objective gate **A-002 erratum E2** (platform `a4374839a`, corrected `34eaab0bf`;
pending user acceptance with A-002 and E1):

- **Start:** load1 and load5 both ≤ 6.0, with no process of this work's other worktrees and a host reservation marker.
- **During the run:** load is sampled every 10 s into a retained, hashed log.
- **Void:** any load1 sample > 8.0 makes the run void (retained, repeated).
- **Otherwise:** every failure counts.

## T10R2-02 — corrected failure causes of the `a245886a` runs

| r3 statement | Correction (from `../stv-t010-r3/prior-a245886a/reports/`) |
| --- | --- |
| `o`: "the owner startup-budget test exceeded its wall-time bound" | **Wrong.** In `o`, `test_startup_timeout_uses_one_aggregate_budget` passed its wall-time and state assertions. It failed at `facts["childState"] == "released"` (childState `None`): the patched 1.5 s budget expired before the CPU child launched. The wall-time bound failed only in `o2-1` (17.1 s against 9.5 s) and `o2-2`. |
| `o2-2`: "12 s against 9.5 s" | **Misquoted.** The asserted elapsed time was 9.99 s against 9.5 s. 12.1 s is the JUnit testcase duration. |
| "two native runs ended `RTL_STARTUP_TIMEOUT`"; `o2-1` "same causes" | **Unconfirmed.** The retained XML and console show only truncated facts (`state 'failed'`, `capture None`; in `o2-1 [irq-disconnected]` the capture is `verified`). Reason codes were not retained, and the `RTL_STARTUP_TIMEOUT` strings in that console log cannot be tied to these runs. |

**Repair (test only, within A-008):** Studio `81a03184` makes the A-008 failed-attempt record include the run's
`state`, `stopReason` and `reasonCodes`, captured before any assertion.

**Probe**, bound to a clean commit (`probe/git-state.txt`: HEAD `81a03184`, porcelain empty before and after):
SYNTHETIC wrong oracle, `[irq-disconnected]`. Result: exit 1, one recorded attempt
`{"outcome":"failed:AssertionError","state":"stopped","stopReason":"completed","reasonCodes":[]}`, then the
immediate failure.

## T10R2-03 — project-level traceability notes and status lines

Both repositories' `tasks.md` top status lines and Studio `traceability.json` (`assembled_pair_runtime_verification_20261129`,
`runtime_tests_20261129`) now name r3/r4 and the `ed78dd1f` + `a744e28e0` results. The r2 failure is listed as superseded.

## T10R2-04 — errata (history not rewritten)

- **Order of operations:** Studio `9ca16354` (10:21:57Z) edited the A-008 test file 19 s **before** platform `a744e28e0`
  (10:22:16Z) added STV-T010 to its allowlist row. The amendment `6993b6881` (10:19:50Z) came first, and no run happened in
  between (the first r3 run started 10:22:26Z). This is recorded as an ordering erratum, as in A-008's record.
- **Probe binding:** the r3 probes were run on the working tree that became `ed78dd1f`, with no recorded git state.
  Their tracebacks show the `ed78dd1f` source. The r4 probe above is bound to the clean commit `81a03184` by a
  git-state record.

## NOT_RUN

Full suite (after S-R, under E1/E2); Windows; live Autoverse; real Palladium (M3b); live resync during an active hardware
run; native cancel-before-trace-close; natively complete trace coverage (A-004).

`SHA256SUMS` covers every other file in this directory.
