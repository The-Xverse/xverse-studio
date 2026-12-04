# Investigation: `test_public_service_start_cancellation_releases_actual_owned_children` (STV-T010 unmatched failure)

**Date:** 2026-11-29 (07:41Z–08:15Z). **Scope:** read-only root-cause investigation; no code or branch changed.
**Subject:** Studio candidate `a0dcd109` (feature/002) against base `00569aa`; node
`tests/contract/test_autoverse_platform_mode.py::test_public_service_start_cancellation_releases_actual_owned_children`.
**Trigger:** STV-T010 evidence (`stv-t010/README.md`, sections a3 and d3/g2): 3 of 8 isolated candidate runs failed
(one about 166 s against a 10 s bound), and 4 of 4 base runs passed.

## Verdict

- **This is not a regression introduced by feature 002, and no first bad commit exists in `00569aa..a0dcd109`.**
  Base `00569aa` reproduces the identical failure (same assertion, same `entered.wait(5)` thread failure,
  about 168–171 s) at the same rate as the candidate when both run interleaved under the same host conditions.
- **Root cause: a latent timing defect in the test, present since it was added in `99669a88` (2026-10-29).**
  The cancel thread gives the run 5 s (`entered.wait(5)`) to reach the `carla-server-prepare` phase. Reaching that
  phase costs about 4–11 s of pure single-thread CPU work, mostly repeated XDL YAML parsing and JSON Schema
  validation. That cost depends on which core the process runs on and on its clock speed. The host is a hybrid
  i9-14900HX (P-cores 0–15, E-cores 16–31) running the `powersave` governor. When entry takes more than 5 s, no
  cancel command is ever written. The run then stays in the test's infinite `prepare_simulator` loop until the
  phase's own 160 s deadline. That is the "166 s hang". It is not a deadlock and not a cleanup or ownership
  failure: cleanup is `released` and the child is reaped in every run.
- `git bisect` was not run. The start point does not satisfy the "good" predicate: on base, P(at least one failure in
  8 runs) is about 0.77–0.90 at the measured failure rate. A bisect over this range would yield a random commit.

## What the test asserts

Test file lines (unchanged since `99669a88`; `git log 00569aa..a0dcd109` is empty for the Autoverse provider,
the worker, `storage/` and `security/`):

- L109: `start_router` is replaced by a 120 s `sleep` child.
- L111–115: `prepare_simulator` is replaced by `wait_for_cancellation()`, which sets `entered` and then calls
  `demo.tick()` **forever** (it can only exit through `Cancelled` or a phase deadline).
- L116–117: the cancel thread runs `assert entered.wait(5)` and writes the signed cancel command only if that succeeds.
- L121–123: the thread starts before `started = time.monotonic()`.
- L125–126: `result = run(demo)`; `assert time.monotonic() - started < 10`.
- L127–129: the result must be `MPX-START-CANCELLED` with cleanup `released`, and the router child must have exited.

The 5 s window therefore covers *all* work in `run()` before the 7th lifecycle phase. That work lives in
`providers/autoverse/maestro_worker.py` `run()` L239–262: `validate_requested_inputs` (XDL compile), `prepare_snapshot`,
`PublicExecutionService(...)`, `service.start(...)`, then SDK `prepare_execution`/`inspect_submission` and the
`carla-router-prepare` phase. It is not limited to cancellation latency.

## Mechanism (evidence)

1. **Pre-entry work is CPU-bound.** In the probe (below), process CPU time ≈ wall time up to entry, for example
   `entered=6.763 s, entered_cpu=6.665 s` (base) and `6.405/6.295 s` (candidate). A cProfile of one pre-entry run
   showed 9 calls to `xverse_xdl.validate.validate_sources`, 5 Studio `XDLAdapter.compile` calls, 3 calls to
   `validate_requested_inputs`, 126 `Draft202012Validator.check_schema` calls (each validation rebuilds
   `CoreSchemaRegistry` and re-meta-validates every core and profile schema, `xverse_xdl/schema.py:39–47, 111`;
   `validate.py:25–33`), and about 39 M Python function calls. The top self-time entries are ruamel YAML scanning
   and jsonschema `descend`. `fsync` and I/O do not appear in the top entries.
2. **The latency depends on core type and boost, not on the revision.** Same probe, pinned with `taskset`, interleaved:

   | CPU set | base `00569aa` entry (s) | candidate `a0dcd109` entry (s) |
   | --- | --- | --- |
   | P-cores 0–15 | 6.19, 6.26 | 6.20, 6.39 |
   | E-cores 16–31 | 10.42, 10.43 | 10.86, 10.88 |

   Unpinned, the entry time ranged from 4.14 to 9.92 s across the session. Governor `powersave`, EPP
   `balance_performance`; P-core max 5.6–5.8 GHz, E-core max 4.1 GHz. Sampled current clocks were 0.8–2.7 GHz.
   Load average does not predict the time well: medians were 4.7 s at load about 22 and 6.6 s at load about 10.
   Turbo headroom and core placement, both shared with the unrelated Bazel jobs on the host, are what matter.
3. **Why the run lasts about 166 s and not 10 s.** With no cancel, `wait_for_cancellation` keeps calling
   `demo.tick()`. `tick()` calls `check_phase_deadline()` (`providers/autoverse/worker.py:111–112, 185–188`), and
   `execution.py:66` sets that deadline from the phase context. `carla-server-prepare` has a **160 s** budget
   (`providers/autoverse/preparation.py:74`). So the observed time is entry (about 5–7 s) + 160 s + cleanup, which
   gives 166–171 s in every failure, as observed. The 120 s router `sleep` is unrelated to the total.
4. **Cleanup and ownership are not implicated.** In all 61 probe runs (base and candidate) cleanup was
   `released`, the state was `MPX-START-CANCELLED`, and the router child had exited. In every failing pytest run, the
   only failure signals were the cancel thread's `entered.wait(5)` and the 10 s elapsed check.
5. **The only feature-002 code on this path has a negligible effect.** Commit `613fed7c` (STV-T001) adds the RTL
   profile schema to `XDLAdapter.profile_schema_paths` (`xdl/__init__.py:63–65`). That path flows into the SDK
   inspection host (`providers/autoverse/preparation.py:110–115`), so every validation meta-validates one extra
   schema. Measured cost: deterministic call count per `XDLAdapter().compile` of the platform example is
   3,713,684 on base and 3,758,702 on `613fed7c` and `a0dcd109`, which is **+1.2 %**. Median CPU time per compile,
   6 interleaved rounds of 10 at load about 4.5, was base 0.450 s, `613fed7c` 0.442 s and `a0dcd109` 0.465 s,
   which is inside the noise. Compared with the 4–11 s spread in entry time caused by core placement, this can at
   most change the failure probability by a small amount. It is not a cause. The installed SDK is the same for every
   variant: one `.venv` at `ba3439a7`, and the platform `src/` diff `7e6f91e3..ba3439a7` is empty.

## Reproduction data

All runs used the studio-002 `.venv` (Python 3.13.13, pytest 9.0.2) with `PYTHONPATH` pointing at a detached
investigation worktree; the import origin was checked. `env.sh` was sourced, `PYTEST_ADDOPTS`/`PYTEST_PLUGINS` were
unset, `PYTHONDONTWRITEBYTECODE=1` was set, each pytest run had its own `TMPDIR`, and the probe was run under
`-X faulthandler`. Base and candidate were strictly interleaved and run one at a time, never concurrently with
each other. Host: Ubuntu 22.04, kernel 6.8.0, 32 logical CPUs (i9-14900HX). Unrelated external Bazel test jobs
were running throughout; `load1` is recorded per run.

**A. Real pytest node, 8 interleaved pairs** (exact STV-T010 argv: `-q -p no:cacheprovider -rfE <node>`):

| start (UTC) | revision | result | seconds | load1 at start | `entered.wait(5)` failed |
| --- | --- | --- | --- | --- | --- |
| 07:48:19 | base | PASS | 5.8 | 13.4 | no |
| 07:48:24 | cand | PASS | 6.0 | 11.9 | no |
| 07:48:30 | base | PASS | 5.8 | 11.4 | no |
| 07:48:36 | cand | PASS | 6.7 | 10.9 | no |
| 07:48:43 | base | **FAIL** | 170.8 | 10.5 | yes |
| 07:51:34 | cand | PASS | 6.5 | 14.9 | no |
| 07:51:40 | base | PASS | 6.2 | 13.5 | no |
| 07:51:46 | cand | PASS | 6.1 | 12.7 | no |
| 07:51:53 | base | PASS | 6.2 | 12.2 | no |
| 07:51:59 | cand | **FAIL** | 167.8 | 11.5 | yes |
| 07:54:47 | base | **FAIL** | 168.3 | 32.9 | yes |
| 07:57:35 | cand | **FAIL** | 167.7 | 18.6 | yes |
| 08:00:23 | base | PASS | 5.8 | 4.0 | no |
| 08:00:28 | cand | PASS | 5.8 | 4.1 | no |
| 08:00:34 | base | PASS | 5.7 | 3.9 | no |
| 08:00:40 | cand | PASS | 5.8 | 4.0 | no |

Base failed 2/8 and the candidate failed 2/8 (Fisher exact two-sided p = 1.0). The base failure has the same
signature as STV-T010: `AssertionError` at L126, elapsed about 165.8 s, and the thread exception
`assert entered.wait(5)`. Pooling with the STV-T010 runs gives base 2/12 and candidate 5/16 (p = 0.66). The
STV-T010 split (0/4 against 3/8) had p = 0.49 on its own and was never evidence of a difference. With a true
failure rate of about 17–25 %, 4 straight base passes happen with probability 0.32–0.47.

**B. Entry-latency probe** (the test body replicated in a scratch script outside the repository; it records the
time from `started` to `prepare_simulator` entry and always sends the cancel, so slow runs end quickly. Under the
test, an entry above 5 s is a failure):

| set | conditions | base median (min–max), >5 s | candidate median (min–max), >5 s |
| --- | --- | --- | --- |
| ab1, 12 pairs | unpinned, load about 22 | 4.72 (4.14–9.92), 5/12 | 4.83 (4.26–6.22), 5/12 |
| ab2, 10 pairs | unpinned, load about 10 | 6.55 (6.36–7.08), 10/10 | 6.66 (6.38–7.46), 10/10 |
| ab3, 3 pairs | unpinned, load about 11 | 6.56 (6.20–6.76), 3/3 | 6.41 (6.30–6.80), 3/3 |
| ab4, 2 pairs each | pinned P-cores and E-cores | see table under Mechanism, item 2 | |

**C. Bisect decision.** The requested predicate was "bad if any of N runs fails". Base itself would be classified
bad with probability 1 − (1 − p)^N: 0.77–0.90 for N = 8 and 0.89–0.97 for N = 12, at p = 0.17–0.25. Because the
endpoints do not differ (sections A and B), there is no good→bad transition to locate, so the bisect was not run.
Instead, the only feature-002 change on the code path (`613fed7c`) was measured directly (Mechanism, item 5).

Tools: `py-spy` is not installed, and `perf` is blocked (`perf_event_paranoid = 4`). Timing marks, process CPU time,
cProfile and `taskset` pinning were used instead. The failure is a bounded wait in a known loop, not a hang, and the
pytest output already gives the thread stack (`cancel` → `entered.wait(5)`).

## Minimal proposed fix (test-only; not applied)

Separate "reach the cancellable phase" (setup cost, which depends on the host) from "cancel is honoured and owned
children are released within a bound" (the property under test), and make a missed cancel fail fast instead of
waiting out the 160 s phase deadline:

```python
entered = threading.Event()
sent = []
def wait_for_cancellation():
    entered.set()
    limit = time.monotonic() + 60
    while time.monotonic() < limit:      # fail fast instead of the 160 s phase deadline
        demo.tick()                       # raises Cancelled once the signed command is observed
    raise AssertionError("cancellation was not observed")
demo.prepare_simulator = wait_for_cancellation
def cancel():
    assert entered.wait(60)               # setup latency is not the property under test
    ...write signed command.json...
    sent.append(time.monotonic())
...
result = run(demo)
assert sent and time.monotonic() - sent[0] < 10   # bound measured from the cancel request
```

The remaining assertions (L127–132) stay unchanged. This keeps the 10 s cancellation and release bound, which is
the real contract, and removes the CPU-speed race. Separately, and optionally, setup could be made faster by
avoiding repeated work: `validate_requested_inputs` and the compile in `prepare_effective_configuration` run several
times per start, and `xverse_xdl` rebuilds and re-meta-validates the core and profile schemas on every
`validate_sources`. That is a performance improvement (platform/Studio), not a requirement for this fix.

For A-002/S-R: this node should be treated as a pre-existing, host-sensitive flake that reproduces at base, not as
a 002 regression. The successor amendment or decision that STV-T010 calls for can cite this record.

## Confidence

- **High** that feature 002 did not introduce the failure. It was reproduced on base `00569aa` (2 of 8) with the
  same signature, interleaved with the candidate (2 of 8) under the same conditions. The entry-latency
  distributions for base and candidate match in every condition tested, including when pinned to a core type.
- **High** for the mechanism. The 5 s `entered.wait` races a CPU-bound 4–11 s setup path. The 160 s
  `carla-server-prepare` deadline accounts for the 166–171 s runs exactly.
- **Medium** for the size of the one feature-002 contribution: the extra RTL profile schema adds +1.2 % calls per
  compile and a CPU-time difference inside the noise. It might shift the failure rate by a few percent, but it
  cannot cause the failure.
- Limitation: failure rates were measured on a shared host whose state changed during the session (load 4–33,
  varying boost). Rates are condition-specific; the base-versus-candidate comparison is valid only because the runs
  were interleaved.
