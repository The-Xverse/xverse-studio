# STV-T010 evidence — affected Linux/Autoverse regressions and the real browser candidate

**Task:** Studio 002 / platform 024 `STV-T010` (M2). **Requirements:** RV-FR-016, RV-FR-018. **Case
contributions:** RV-AC22, RV-AC23 (and the final-regression clause of RV-AC01).
**State:** verification evidence for the exact candidate below. It closes no aggregate acceptance case and
implies no user acceptance. Windows: NOT_RUN (ADR-0069 hold); no Windows-policy test body was executed.

**Verdict summary**

| Gate | Result |
| --- | --- |
| A-002 §9 item 3 (full suite, unchanged JUnit `check`) | **NOT PASSED — `check` exit 1, `UNMATCHED_FAILURES`** (one Autoverse timing node; see below). A-002 items 1, 2, 4 pass. |
| Linux regression selection, SDK (78 selectors) | **128 passed** (after providing the test-owned native exchange artifact; first attempt was a setup error) |
| Linux regression selection, Studio (81 selectors) | 128 passed, 1 failed = the pre-existing A2-K5 (`test_preflight` readiness `observations`), same as RV-T001 at base |
| Linux regression selection, browser (6 files) | 67 passed, 10 failed; **the identical 10 fail at Studio base `00569aa`** (pre-existing) |
| Platform m55-apb3 fixture tests | **56 passed** |
| Platform RV-T003 profile tests | 71 passed, **1 failed** (stale textual assertion after RV-T005; platform finding) |
| Hardware browser specs on real native runs | **hardware-verification 13, hardware-artifacts 4, hardware-comparison 4: all passed** |
| Frozen-rerun specs (4 files) + STV-T009 hardware rerun probe | **34 passed; probe 1 passed** |

## Candidate identity

| Item | Value |
| --- | --- |
| Studio branch / executed revision | `feature/002-hardware-verification-workbench`, `a0dcd10909994ac73ca1cf3d410b86b39ef6be7f` (STV-T010 cleanup on `16faac5a`). `git status --porcelain` empty before and after every stage (`run/*-git-*.txt`). |
| Platform branch / revision | `feature/024-rtl-verification-studio`, `db3f533fb9739a1d54a0f15b5c693d7e9c6545c1`, clean. `src/` and `tests/maestro_public/` are unchanged since SDK base `7e6f91e3`. |
| Installed SDK in the Studio `.venv` | interim pin `ba3439a7fe110c818aa370f5477dd4f07aeae45c` (`direct_url.json`); the A-002 S-R re-pin has **not** been done (orchestrator-sequenced). |
| Native inputs (read only) | bundles `m0-final` (default), `m2r1-vcd` (artifacts spec), `m2r1-none` (rerun probe), Renode 1.17.0 portable, unchanged. |
| Evidence commit | the commit that adds this directory; it is a docs-only successor of `a0dcd109`. |

## Environment

Native Linux x86_64, Ubuntu 22.04.5, kernel 6.8.0. Studio `.venv` Python 3.13.13, pytest 9.0.2; platform
`.venv` Python 3.13.13, pytest 8.4.2. Node v24.22.1, Playwright 1.64.1 (Chromium headless shell), Renode
1.17.0 (build `1.17.0+20260907gitf1dd1b4af`), Verilator 5.032, CMake 3.31.6, Ninja. `env.sh` sourced
(`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, ROS/AMENT/COLCON unset); every pytest ran with `PYTEST_ADDOPTS` and
`PYTEST_PLUGINS` unset and `PYTHONDONTWRITEBYTECODE=1` (A2R4-01). Studio commands used
`PYTHONPATH=<studio>/services/studio-api/src` (A2R4-04; `run/a-import-identity.txt` shows the import came
from the checkout). Each stage used a fresh run-private `TMPDIR`.

## Idle-host rule (applied to every stage)

Before each stage the runner polled every 60 s (bound 3 h) until no process outside its own process tree was
a pytest, Playwright/Chromium-headless or Renode process (token-based argv classification, `scripts/`).
Every command then sampled the host every 20 s (`commands/<id>/concurrency.txt`).

- All stages started on an idle host (`run/idle-*.txt`).
- During the 54-minute full suite, **5 of 162 samples (05:54:31–05:56:51Z)** show one foreign pytest
  (an unrelated agent's project). It started after the failing node had run (05:17:54–05:20:41Z, all
  samples `foreign={}`). No other command saw a foreign process, except one sample in `g2-node-candidate-1`.
- The host was otherwise shared (non-test load average about 4–8 on 32 CPUs).

## Commands and outcomes

Exact argv (`commands/<id>/argv.json`), working directory, start/finish times, exit status, bounded console
logs, launcher logs and reports are retained. JUnit XML and Playwright JSON reports are in `reports/`.

### a — A-002 §9 repeat on the final Studio candidate (item 3 as decided in A-002 "S-A acceptance run outcome")

| Id | Command | Result |
| --- | --- | --- |
| a1 | §9 item 1: the six A2-E test files, item-3 options + `--junitxml` | exit 0, **113 passed** |
| a2 | §9 item 2: `scripts/check_platform_compatibility.py` | exit 0, `"valid": true` |
| a4 | §9 item 4: `npm run typecheck` | exit 0 |
| a3 | §9 item 3: exact argv `-m pytest -q -p no:cacheprovider -o xfail_strict=true -rfE --owned-failure-dir <scratch> --deselect X1 --deselect X2 --junitxml=<scratch>/full.xml tests` | exit 1: **10 failed, 2238 passed, 16 skipped, 2 deselected** (53 min 59 s) |
| a3 check | `python3 -I A-002/failure_signatures.py check --junit full.xml --argv pytest-argv.json --exit-code 1 --baseline A-002/failure-signatures.json --scope full` (A-002 `SHA256SUMS` verified OK; tool and baseline unchanged) | **exit 1, `pass: false`, reasons `["UNMATCHED_FAILURES"]`, `transientCandidate: false`** |

Item-3 detail (`commands/a3-full/verdict.json`):

- **K1–K9:** all nine matched by ID, type, normalized message and location. `knownPassed`, `knownAbsent`,
  `knownNotRun` empty. Errors 0, xfailed 0.
- **Re-recorded for the descendant (only as A-002 allows; no rule changed):** **2264 testcases = 2235
  (S-A descendant record) + 29**; the 29 are all new cases in `tests/integration/test_hardware_artifacts.py`
  (STV-T007 repairs r2–r4 and the 4 STV-T010 cleanup cases). No testcase of the S-A run is absent. Skip set:
  exactly the recorded 16 `tests.platform.test_windows_managed_io_native::*` (no `SKIPPED_SET_CHANGED`).
- **Unmatched (1):** `tests.contract.test_autoverse_platform_mode::test_public_service_start_cancellation_releases_actual_owned_children`,
  `AssertionError` at `tests/contract/test_autoverse_platform_mode.py:126`
  (`assert time.monotonic() - started < 10`; elapsed 166.0 s). The test's cancel thread failed
  `assert entered.wait(5)`: the run did not reach the `carla-server-prepare` phase within 5 s, so no cancel
  was sent and the run ended only after the test's 120-s stand-in router child (about 166 s in total).
- The redacted `reports/full.xml` and `commands/a3-full/pytest-argv.json` reproduce a byte-equal verdict.

**Timing-sensitive node reruns (informational; the item-3 result stands as computed).**

| Id | Where | Result |
| --- | --- | --- |
| d3 rerun 1–3 | candidate, isolated, 06:49–06:55Z | pass (5.9 s), **fail** (166.2 s), **fail** (166.2 s); same cause (`entered.wait(5)` false) |
| g2 base 1–4 / candidate 1–4 | alternating, base archive `00569aa` (PYTHONPATH to its sources) and candidate, 07:30Z onward | **8/8 passed** (5.8–6.2 s each) |

Assessment: the node is intermittent on this host; 3 failures in 8 candidate runs, 0 in 4 base runs. The
Autoverse provider, the worker and the test file are unchanged since base `00569aa`
(`git log 00569aa..HEAD` is empty for them), and the node passed at A-002 baseline and S-A. The cause is not
determined; a code cause in 002 is not established, and a pre-existing intermittency is not proven either.
Under A-002 §8 rule 7 this is a STOP for S-R: a successor amendment (for example a transient allowance for
this node analogous to §4.4) or an explicit decision is required.

### b — Linux regression selection (RV-AC22) and platform fixture tests

| Id | Command | Result |
| --- | --- | --- |
| b1 | platform `.venv`: the 78 SDK node IDs of `linux-regression-selection.json` | exit 1: 112 passed, **16 errors** — setup: `XVERSE_MPX_NATIVE_EXCHANGE` (test-owned native artifact) not provided. Superseded by g1c. |
| d1/d2 | first rebuild attempt | configure failed (T025 test toolchain prefix not supplied); d2 repeated the b1 setup error. Recorded, not used. |
| g1a/g1b | `cmake -S <platform> -B <scratch>/sdk-native-build-g -G Ninja` with the admitted X-COM prefix/manifest and `XVERSE_XCOM_T025_TEST_TOOLCHAIN` (as RV-T001), then `--target xverse_maestro_public_native_exchange` | exit 0, exit 0; artifact SHA-256 `a67cfe797bdd47d08e58480fc9b2546d1691d01fa6c5ee81bcb8ab04259f5b54` (`run/g-exchange-sha256.txt`) |
| g1c | the same 78 SDK node IDs with `XVERSE_MPX_NATIVE_EXCHANGE` set | **exit 0, 128 passed** (equals RV-T001) |
| b4 | Studio `.venv`: the 81 Studio node IDs (exclusions X1/X2 not selected; asserted) | exit 1: **128 passed, 1 failed** = A2-K5, pre-existing at base (equals RV-T001) |
| b2 | platform: `examples/rtl-cosim/m55-apb3/tests/` | **exit 0, 56 passed** |
| b3 | platform: `tests/test_rtl_verification_profile.py` (RV-T003) | exit 1: 71 passed, **1 failed**: `test_reset_sequence_matches_pinned_integration_library_and_fixture` asserts the literal `bus->prst = &top.rst;`; RV-T005 (`136218553`/`f9a3f9565`) changed `sim/renode_adapter.cpp` to `bus.prst = &top.rst;` (same active-high wiring). The RV-T003 test was not updated; it is a platform finding, outside the Studio write scope. |

Selection byte witnesses: all 17 selected Python files, the 6 browser files, the excluded-source files and 9 of
10 support files match the ledger hashes. `services/studio-api/pyproject.toml` differs only by the intended
STV-T001 SDK pin line (`7e6f91e3` → `ba3439a7`), re-audited: no host-policy change.

### c — real browser candidate (built frontend `c0`, exit 0)

| Id | Specs | Backend | Result |
| --- | --- | --- | --- |
| c1 | the 6 ledger browser files | reference launcher, data root under scratch | 64 passed, 13 failed. 3 `run-reconnect` failures are a **setup error** (its fixture accepts only `<studio>/.studio-local/browser-tests/*` roots). Superseded by c1r. |
| c1r | the 6 ledger browser files | reference launcher, data root `<studio>/.studio-local/browser-tests/stv-t010-c1r` (deleted afterwards) | exit 1: **67 passed, 10 failed**: `frozen-input-inspection` "new run", "back", "superseded" at 1024/1440 (6; the recorded-run picker lists the newer run first, the spec expects it last) and `recorded-comparison` "deliberate focus" and "bounded paging" at 1024/1440 (4; two "Refresh recorded runs" buttons, Playwright strict mode) |
| e1 | the same 6 files at Studio base `00569aa` (git archive; base frontend built with the identical `node_modules`; launcher and fixtures importing the base sources) | reference launcher, base data root | exit 1: **67 passed, 10 failed — the identical failed set** (`diff` empty). Classification: pre-existing at the selected browser base, not caused by 002. Limitation: the base run used the candidate `.venv` (SDK `ba3439a7`), and children started with `-I` import the candidate's editable install. |
| c2 | `hardware-verification.spec.ts` | own native launchers, `m0-final` | **13 passed** (real Renode/Verilator runs from the browser) |
| c3 | `hardware-artifacts.spec.ts` | own native launcher, `m2r1-vcd` | **4 passed** |
| c4 | `hardware-comparison.spec.ts` | own native launchers | **4 passed** (synthetic external evidence, real native runs) |
| c5 | the 4 `frozen-rerun-*.spec.ts` | isolated reference launcher | **34 passed** |
| c6 | STV-T009 probe `stv-t009/probe/` (hardware frozen rerun from Results) | own native launcher, `m2r1-none` | **1 passed** |

Live Autoverse: **NOT_RUN**. The Autoverse provider is unchanged by 002; the touched shared seams (launcher,
recovery, retention, profile/catalog, XDL examples) are covered by the full suite and the selections above. No
Autoverse demo installation is enrolled in this environment, and RV-AC22 requires live Autoverse evidence only
for touched integration behavior in an available authorized environment.

## Errata for earlier bundles (not editable in place)

- **T7R5-02:** `../stv-t007-r4/README.md` says the r3 README gained the "finalized root" binding row. Only
  `reader.py` gained it; `../stv-t007-r3/README.md` is unchanged (hash-locked).
- **T7R5-03:** `../stv-t007-r4/commands/b.stdout.log` line 34 keeps a truncated private build-area name after
  `${MOUNT}`. The file is hash-locked by r4 `SHA256SUMS`, so it is not rewritten; this bundle's redaction
  replaces such fragments (`<build-area>`).

## NOT_RUN and limitations

- Windows: NOT_RUN (ADR-0069). Live Autoverse: NOT_RUN (above). Real Palladium comparison: NOT_RUN (M3b).
- Completed live resync during an active hardware run: NOT_RUN (unchanged from M1; sub-second recipe).
- Native cancel-before-trace-close through Studio; natively complete trace coverage (A-004 cap): NOT_RUN.
- No separate review of this candidate yet (STV-T009 repair r2, `a0dcd109`, this evidence and the records).
- PIDs and timings inside logs are retained; they are not secrets.

## Redaction

Applied after every verdict (`scripts/sanitize.py`): absolute paths → `<studio>`, `<platform>`, `<scratch>`,
`<venv>`, `<python>`, `<platform-venv>`, `<toolchains>`, `<build-root>`, `<mount>`, `<home>`; truncated
build-area fragments → `<build-area>`; volume ID → `<mount-id>`; account → `<user>`; host → `<host>`; JUnit
`hostname` → `host-redacted`; XML placeholders escaped. `transform.json` lists the original and retained
SHA-256/size of every redacted file. The retained `scripts/` are redacted copies of the scripts that ran. No
bootstrap token, session file or private data root is retained.

`SHA256SUMS` covers every other file in this directory.
