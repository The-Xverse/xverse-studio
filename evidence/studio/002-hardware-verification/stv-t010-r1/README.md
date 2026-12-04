# STV-T010 successor r1 evidence — A-007 applied; A-002 §9 item 3 repeated

**Task:** Studio 002 / platform 024 `STV-T010` (M2). **Requirements:** RV-FR-016, RV-FR-018. **Case
contributions:** RV-AC22, RV-AC23.
**Supersedes:** [`../stv-t010/`](../stv-t010/README.md) (candidate `a0dcd109`; see its `SUPERSEDED.md`).
**State:** verification evidence for the exact candidate below. No aggregate case is closed and no user
acceptance is implied. Windows: NOT_RUN (ADR-0069).

**Verdict summary**

| Gate | Result |
| --- | --- |
| A-002 §9 item 3 (exact argv, unchanged JUnit `check`) | **PASS — `check` exit 0**, `pass: true`, no reasons; K1–K9 matched; nothing unmatched |
| A-007 node, 20 runs alternating with base | **candidate 20/20, base 00569aa + same patch 20/20** |
| Platform RV-T003 profile tests at platform head `1f3c4c75c` (contains fix `12d53f2fb`) | **72 passed** |

## Candidate identity

| Item | Value |
| --- | --- |
| Studio | `feature/002-hardware-verification-workbench`, `831282f82942f4b02ca1f4545b1f65f9973b1e72` (A-007 test edit on `32de24a2`; `git diff a0dcd109 831282f8` of executable or test sources is only `tests/contract/test_autoverse_platform_mode.py`). Clean before and after item 3 (`run/a3-git-*.txt`). |
| Platform | `feature/024-rtl-verification-studio`, `1f3c4c75c89be8c83a02750efeb750641a674e73` (clean): RV-T003 test fix `12d53f2fb`, amendment A-007 `d20c2cb56`, A-007 allowlist row `1f3c4c75c` (allowlist SHA-256 `a3c6c735dbb0a6ec2623495d311a41c830b018c27d28a03f6fe380c47576c660`, 95 entries). |
| Installed SDK | interim pin `ba3439a7` (A-002 S-R not performed; orchestrator-sequenced). |
| A-007 patch | `scripts/a007.patch` = `git diff a0dcd109 831282f8 -- tests/contract/test_autoverse_platform_mode.py` (SHA-256 `e223fc65e2019ecb51a47b275eac103aab720e66a922395a7ffdd1da9046039d`); patched file SHA-256 `5a7f85682bb5bf272cf87f496263dea604be4c5e10c6e3aa6e264bb167f9742c` on both sides. |

Environment as `../stv-t010/` (Studio `.venv` Python 3.13.13, pytest 9.0.2; `env.sh`; `PYTEST_ADDOPTS`/`PYTEST_PLUGINS`
unset; `PYTHONDONTWRITEBYTECODE=1`; Studio `PYTHONPATH` to the checkout under test; run-private `TMPDIR`).

## Commands and outcomes

### n — A-007 node, alternating base/candidate (`run/n-summary.json`, `commands/n-*`)

Argv `-m pytest -q -p no:cacheprovider -rfE tests/contract/test_autoverse_platform_mode.py::test_public_service_start_cancellation_releases_actual_owned_children`.
Base: a temporary **detached** worktree of `00569aa` with the same patch applied (no branch created or changed;
`PYTHONPATH` to its sources, import origin in `run/n-base-import-identity.txt`). 08:13:42–08:19:03Z.

| Side | Runs | Passed | Wall time per run (median, min–max) | load1 at start |
| --- | --- | --- | --- | --- |
| base `00569aa` + A-007 | 20 | **20** | 8.0 s (7.0–9.1) | 4.5–10.2 |
| candidate `831282f8` | 20 | **20** | 8.0 s (7.0–9.1) | 4.3–10.3 |

During these runs other DX pytest processes of ours were active (DX-T005); no external test process was seen.

### a3 — A-002 §9 item 3 on the candidate

- **Idle rule:** polled every 60 s from 08:19:03Z until no pytest/Playwright/Renode process **of ours** (cwd or argv
  in the DX build area) existed: idle at 08:54:05Z (`run/idle-a3.txt`; DX-T005's run had finished). External
  processes are recorded, not gated.
- **Argv:** `-m pytest -q -p no:cacheprovider -o xfail_strict=true -rfE --owned-failure-dir <scratch> --deselect X1
  --deselect X2 --junitxml=<scratch>/full.xml tests` (`commands/a3-full/pytest-argv.json`).
- **Result:** pytest exit 1: **9 failed, 2239 passed, 16 skipped, 2 deselected** (49 min 03 s, 08:54:05–09:43:13Z).
- **`failure_signatures.py check` (A-002 tool, baseline and rules unchanged): exit 0, `pass: true`, reasons `[]`.**
  K1–K9 matched by ID, type, normalized message and location; `unmatched`, `knownPassed`, `knownAbsent`,
  `knownNotRun` empty; errors 0; xfailed 0; testcases 2264 (2235 + the 29 recorded in `../stv-t010/`); skip set the
  recorded 16. The A-007 node passed in 7.18 s.
- **Concurrency/load (`commands/a3-full/concurrency.txt`, 148 samples):** processes of ours: **0 samples**. External
  (not ours, outside the DX build area): 68 samples with an external pytest and/or Renode process (44 Renode only,
  12 pytest only, 10 both, 2 with 2–3 pytest). Unrelated external Bazel jobs also ran. load1 min 1.9, median 5.2,
  max 18.4 on 32 CPUs.
- The redacted `reports/full.xml` and `pytest-argv.json` reproduce a byte-equal verdict.

### p — platform RV-T003 profile tests

`<platform-venv>/bin/python -m pytest -q -p no:cacheprovider tests/test_rtl_verification_profile.py` at platform
`1f3c4c75c` (clean): **72 passed** (`commands/p-rtl-profile`, `reports/p.xml`). Supersedes the 1 failure recorded in
`../stv-t010/` at `db3f533fb`.

## Results carried from `../stv-t010/` (valid for this candidate)

Only the A-007 test file changed between `a0dcd109` and `831282f8`. None of the following selects it, so their
results stand for `831282f8`: A-002 items 1, 2, 4 (113 passed; checker valid; typecheck 0); SDK Linux selection
128 passed; Studio Linux selection 128 passed + pre-existing A2-K5; browser selection 67 passed with the 10
pre-existing failures (identical at base `00569aa`); m55-apb3 tests 56 passed; hardware-verification 13,
hardware-artifacts 4, hardware-comparison 4, frozen-rerun 34, STV-T009 probe 1 (all passed on real native runs).

## NOT_RUN, open items and blockers

- NOT_RUN: Windows; live Autoverse; real Palladium (M3b); completed live resync during an active hardware run;
  native cancel-before-trace-close; natively complete trace coverage (A-004).
- **A-002 S-R re-pin and its §9 repeat:** not done (orchestrator-sequenced after DX integration).
- **Separate review:** STV-T009 repair r2, `a0dcd109`, `831282f8` (A-007) and the STV-T010 evidence and records have
  not had a separate read-only review.
- **User acceptance:** amendments A-002..A-007 and the exact candidate (RV-T006).
- Open nits T8R2-01..04; residuals as in `../stv-t010/README.md` and Studio `validation.md`.

## Redaction and files

Same transformation as `../stv-t010/` (`scripts/` there; `transform.json` here lists original/retained hashes).
`scripts/run_r1.py` and `scripts/a007_index.py` are redacted copies of the scripts that ran. `SHA256SUMS` covers
every other file in this directory.
