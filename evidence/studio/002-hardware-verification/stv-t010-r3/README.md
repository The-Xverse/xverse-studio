# STV-T010 successor r3 evidence — amendment A-008 (native capture sampling-quality retry)

**Task:** Studio 002 / platform 024 `STV-T010` (M2). **Amendment:** platform A-008 (`6993b6881`).
**Supersedes:** [`../stv-t010-r2/`](../stv-t010-r2/README.md) (see its `SUPERSEDED.md`).
**State:** task-local verification. No full suite: A-002 §9 item 3 repeats after S-R. No aggregate case closed;
no user acceptance. Windows NOT_RUN.

## Candidate identity

| Item | Value |
| --- | --- |
| Studio | `ed78dd1fe04d748b6ff430100ee342dfc60c8f08` (clean before and after, `run/git-*.txt`). A-008 in `tests/integration/test_renode_verilator_execution.py` only, in three commits: `9ca16354` retry, `a245886a` JUnit testsuite property, `ed78dd1f` record every attempt. Product code unchanged since `026f1f68`. |
| Platform | `a744e28e0365744026fb53ec46ea5ffb96fadd67` (clean): A-008 allowlist row, where FILE-072 `test_renode_verilator_execution.py` gains owner STV-T010 (+RV-FR-016/018, +RV-AC22). Allowlist SHA-256 `8a5ab62c16c392a6f5c1b47f3c47e05f61b21c736791ad51e056b74f7771e9fd`, 95 entries, consistency check ok before and after (`scripts/a008_index.py`). |
| SDK pin | interim `ba3439a7` (S-R not performed) |

## A-008 implementation

`test_native_direct_renode_run_retains_actual_two_phase_capture` (both parametrizations):
- Each attempt is one native run in its own data root (`_assert_native_capture_attempt`).
- Every product assertion is kept. The live-child inspection runs with `assert_clean(gap=False)`, so every
  inspection property except the gap bound is still checked.
- **Gap bound only:** if `max_gap > 10 ms`, the attempt is recorded as `sampling-gap-bound-missed` and the native
  run is repeated. There are at most 3 attempts. The passing attempt must itself meet 10 ms. Three misses fail the test.
- **Any other assertion** fails at once. That attempt is recorded as `failed:<ExceptionType>`, with no retry.
- **Recording:** each attempt's gap, load average at start and outcome are printed, and also written as the JUnit
  testsuite property `a008SamplingAttempts[<case>]`. A testcase property is ignored under pytest's default
  `xunit2` family; this was found in the aborted first run.

**Probes** (`probe/`, SYNTHETIC scratch plugins, `[irq-disconnected]`, run on the working tree that became `ed78dd1f`):
- bound forced to 1e-9 s: three recorded `sampling-gap-bound-missed` attempts, then the failure;
- wrong oracle: one recorded `failed:AssertionError` attempt, then the immediate failure.

## Commands and outcomes

**Final candidate `ed78dd1f`.** The run waited until no process of this work was running. During the run, no
process of ours or external test process appeared in any sample; load1 was 2–4.

| Id | Command | Result |
| --- | --- | --- |
| n1–n5 | the A-008 node (both variants) | **5/5 passed**; all 10 variants passed on attempt 1 (max_gap 3.0–5.4 ms) |
| o | `tests/contract/test_renode_verilator_owner.py`, `tests/integration/test_renode_verilator_execution.py` | **54 passed** |
| l | `ruff check` on the test file | exit 0 |

**Earlier runs, retained in `prior-a245886a/` and `prior-aborted-9ca16354/`; not acceptance inputs.**

| Run | Result | load1 |
| --- | --- | --- |
| `a245886a` node ×5 | 5/5 passed; one variant on attempt 3 (gaps 18.9 ms, 10.1 ms, then 7.6 ms) | 8–14 |
| `a245886a` owner + native set | 51 passed, **3 failed**: two native runs ended `RTL_STARTUP_TIMEOUT` (the provider's 10 s startup budget), and `test_startup_timeout_uses_one_aggregate_budget` exceeded its wall-time bound | 9 → 48 (external jobs) |
| `a245886a` the three nodes alone ×2 | run 1: 3 failed, same causes; run 2: both capture variants passed (one on attempt 2), and the startup-budget test failed (12 s vs 9.5 s) | 33–44 |
| `9ca16354` first r3 run | stopped by the author after the testcase-property issue was found; partial logs only | 11–15 |

A low-load repeat on `a245886a` was cancelled before it started, because a DX run of this work had begun
(`prior-a245886a/run/load-wait-o3.txt`).

## Assessment and risk

A-008 removes the sampling-gap flake. Under external overload (load average about 35–48 on 32 CPUs), two other
timing bounds can still fail: the provider's own 10 s startup budget and the owner test's wall-time bound. These
are product timing bounds, not sampling quality, and A-008 correctly does not retry them. **Risk for the S-R
item-3 repeat:** run it at moderate host load, and record the load as A-002 erratum E1 requires.

## NOT_RUN and open items

- NOT_RUN: full suite (after S-R); Windows; live Autoverse; real Palladium (M3b); live resync during an active
  hardware run; native cancel-before-trace-close; natively complete trace coverage (A-004).
- Still to do: one closure review over r2 and r3; A-002 S-R and its §9 repeat; user acceptance of A-002 (with
  E1)..A-008 and of the exact candidate.

## Files

- `commands/`, `reports/`, `run/`: the final run.
- `prior-*/`: the earlier runs.
- `probe/`: probe plugins, logs and JUnit.
- `scripts/`: redacted copies of the scripts that ran, including the record-update script.
- `transform.json`, `candidate-evidence-manifest.json`.
- `SHA256SUMS`: covers every other file.
