# RV-AC22 exact-pair browser clause — selections and hardware browser specs on the final pair (E1 + E2 gate)

**Tasks:** STV-T010 (RV-AC22 contribution). **Gate:** A-002 errata E1 (process scope) and E2 (numeric load gate), pending
user acceptance with A-002.
**State:** verification evidence. It closes no aggregate case and implies no user acceptance. Windows NOT_RUN.

**Result:** set 2 counts under E2. On the exact pair:
- the SDK Linux selection passes (128);
- the six-file Linux browser selection gives 67 passed and 10 failed, and the failed set is identical to the
  pre-existing set at Studio base `00569aa`;
- every hardware, frozen-rerun and probe browser spec passes on real native runs.

Set 1 is VOID under E2. It is retained and is neither a pass nor a fail.

## Exact pair

| Item | Value |
| --- | --- |
| Studio | `9baece30caf1e6fd34b3ccf98ce337ba60d9beb5`: a specs/evidence-only descendant of the S-R commit `18e26bcb` (`git diff 18e26bcb 9baece30` outside `evidence/` and `specs/` is empty). Clean before and after (`set*/run/studio-git-*.txt`). |
| Platform | `c3b6d765190b357cbf5cfb565c5c6e35c3025363`: a specs-only descendant of F = `6b8c536715af8a978615fcfba9638855fc137e21`. Clean. |
| Installed SDK | commit F (`../a002-s-r/gate/import-identity.txt`) |
| Tools | Node v24.22.1, Playwright 1.64.1 (Chromium headless shell), Python 3.13.13 (Studio pytest 9.0.2, platform pytest 8.4.2), Renode 1.17.0, Ubuntu 22.04.5 |

## Gate

- **Marker:** `HOST-RESERVED` existed from 13:35:55Z to 14:36:12Z, holding only the purpose and start time (`gate/gate-summary.json`).
- **Start condition:** each set started only when load1 and load5 were both ≤ 6.0, no pytest/Playwright/Renode process of
  this work was running, and no npm/node/npx process of the `studio-dx` worktree was running (`gate/gate-wait-set*.jsonl`).
- **Sampling:** load was sampled every 10 s over the whole set (`gate/set*-load.jsonl`).
- **Void rule:** a set is void if any load1 sample exceeds 8.0.

| Set | Start | Samples | load1 | Verdict |
| --- | --- | --- | --- | --- |
| 1 | 13:39:07Z | 173 | 2.19–**17.11** (25 samples > 8.0, 13:57:34–14:01:36Z, external pytest; none of ours) | **VOID**. Its results matched set 2; not counted. |
| 2 | 14:08:06Z (load1 3.92, load5 5.16) | 168 | 1.70–4.76; load5 ≤ 5.16; processes of ours 0; external processes in 71 samples | **counts** |

Load-log SHA-256 values: set 1 `748aa732f6fa0d62ebdbf683351828a8aa84a6b16f8f9173256b224bfc1f39c1`, set 2
`abdf3d2c6f66242084e1bfadd38d275f63863b3f4ea22ca575af9a1d1a50f453`.

## Set 2 results (`set2/`)

| Id | Command | Backend | Result |
| --- | --- | --- | --- |
| b0 | platform `.venv`: the 78 SDK node IDs of `linux-regression-selection.json`, with the test-owned native exchange (SHA-256 `a67cfe79…5b54`; built in STV-T010 from native sources unchanged since `7e6f91e3`, as the S-R native-bridge guard shows) | — | **exit 0, 128 passed** |
| c0 | `npm run build` | — | exit 0 |
| c1 | `npm run test:e2e --` the six ledger browser files | reference launcher; data root under `<studio>/.studio-local/browser-tests/`, deleted afterwards | exit 1: **67 passed, 10 failed**. The failures are `frozen-input-inspection` new run/back/superseded and `recorded-comparison` deliberate focus/bounded paging, each at 1024 and 1440. The failed set is identical (`diff` empty) to the Studio base `00569aa` classification in `../stv-t010/commands/e1-base-browser/`, so these failures are pre-existing. |
| c2 | `hardware-verification.spec.ts` | own native launchers, `m0-final` | **13 passed** |
| c3 | `hardware-artifacts.spec.ts` | own native launcher, `m2r1-vcd` | **4 passed** |
| c4 | `hardware-comparison.spec.ts` | own native launchers | **4 passed** |
| c5 | the four `frozen-rerun-*.spec.ts` | reference launcher, data root deleted afterwards | **34 passed** |
| c6 | STV-T009 hardware rerun probe | own native launcher, `m2r1-none` | **1 passed** |

The Studio 81-selector Linux selection is part of the A-002 §9 full suite, which passed on this pair
(`../a002-s-r/`, item 3 run 2). Its one failing selected node is the pre-existing A2-K5, which was matched.

## RV-AC22 status after this run

| Clause | Status |
| --- | --- |
| Exact node/file selection, Windows exclusions | Run on the exact pair: SDK 128 passed; Studio selection within the §9 full suite (A2-K5 only); browser 67 + 10 failures pre-existing at the selected base |
| Affected provider/preflight/ownership/evidence/comparison/Autoverse contract suites | Pass on the exact pair (§9 full suite, K1–K9 only) |
| Live Autoverse | NOT_RUN: no enrolled demo installation; the Autoverse provider is unchanged |
| Windows | NOT_RUN (ADR-0069) |

RV-AC22 is therefore **partial only for live Autoverse and Windows**, both recorded NOT_RUN. This record makes no acceptance claim.

## Files

- `set1/`, `set2/`: `commands/<id>/` (argv, cwd, times, exit, concurrency, console, launcher logs), `reports/`
  (JUnit and Playwright JSON, redacted), `run/` (git states).
- `gate/`: gate waits, load logs, per-set verdicts, summary.
- `scripts/`: redacted copies of `browser_gate.py`, `gate_run.py` and `sanitize.py`.
- `transform` files inside each set; `candidate-evidence-manifest.json`; `SHA256SUMS` covers every other file.
