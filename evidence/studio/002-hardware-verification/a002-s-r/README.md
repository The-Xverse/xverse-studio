# A-002 S-R re-pin and §9 repeat on the final pair (errata E1 and E2)

**Tasks:** RV-T001 (S-R owner), STV-T010 (exact-candidate verification). **Amendment:** A-002 §7 (S-R) and §9, with
erratum E1 (process scope, platform `601acd017`) and erratum E2 (numeric load gate, platform `a4374839a`,
corrected `34eaab0bf`), both pending user acceptance with A-002.
**State:** verification evidence for the final pair. No aggregate case is closed and no user acceptance is implied.
Windows NOT_RUN.

**Result: A-002 §9 passes on the S-R tree.** Items 1, 2 and 4 pass. Item 3 run 2 counts under E2 and its
`failure_signatures.py check` exits 0. Item 3 run 1 is VOID under E2. It is retained, labelled void, and is not a
pass or a fail.

## The final pair

| Item | Value |
| --- | --- |
| Studio | `18e26bcb8b67c4ed910be87074672d2ce8d3864f` (the S-R commit on `76528f36`), clean before and after each item-3 run (`run/a3-full-run*-git-*.txt`) |
| Platform `F` | `6b8c536715af8a978615fcfba9638855fc137e21` (after the STV-T010 r4 records). Later platform commits touch only `specs/024-rtl-verification-studio/`. |
| Installed SDK | `direct_url.json` `commit_id` = F (`gate/import-identity.txt`: Studio import from the checkout; Python 3.13.13, pytest 9.0.2; xverse-xdl commit F) |

## S-R (A-002 §7; details in Studio `specs/002-hardware-verification-workbench/validation.md`)

| Step | Result |
| --- | --- |
| §7.3 guards (`s-r/guards.txt`) | ancestry ×2, native bridge and SDK input: all exit 0 |
| Stop-rule pre-checks | guide pre-hash `89211a31…55e5` (`s-r/guide-prehash.txt`); each `guide-g<n>.old` occurs once; A-002 `SHA256SUMS` OK |
| Rows 1, 3, 4, 6 | applied mechanically (`scripts/apply_sr.py rows`) |
| §7.4 `uv lock` / `uv sync --frozen` | exit 0 / exit 0 (`s-r/uv-*.log`), with a per-command `file://` rewrite (uv 0.12.17) |
| Row 5 (`s-r/row5.txt`) | `uv.lock` `sha256:2ccd34a8…9dc2`; `implementationDigest` `sha256:16fed82d…12d8` |
| Numstat | compat 4/4, baseline 1/1, guide 48/26, pyproject 1/1, `xdl/__init__.py` 1/1, `uv.lock` 2/2; equal to the §7.5 dry run |
| Checker (`s-r/checker.log`) | exit 0, `"valid": true` |

## §9 repeat

**Host reservation:** a `HOST-RESERVED` marker in the build root, holding only the purpose and start time, existed from
12:03:31Z to 13:31:57Z (`gate/gate-summary.json`). Before each gated start, the runner waited until no
pytest/Playwright/Renode process of this work and no npm/node/npx process of the `studio-dx` worktree was running.

| Item | Command | Result |
| --- | --- | --- |
| 1 | the six A2-E files with the §9 options + `--junitxml` | exit 0, **113 passed** |
| 2 | `scripts/check_platform_compatibility.py` | exit 0, **`"valid": true`** |
| 4 | `npm run typecheck` | exit 0 |
| 3, run 1 | exact §9 argv (`commands/a3-full-run1/pytest-argv.json`) | **VOID (E2):** load1 peaked at 9.81. Three samples exceeded 8.0 (12:30:14Z–12:30:34Z), with no process of ours present. For the record only: pytest 9 failed / 2240 passed / 16 skipped / 2 deselected, and `check` exited 0. Not counted. |
| 3, run 2 | exact §9 argv (`commands/a3-full-run2/pytest-argv.json`) | **Counts (E2): PASS.** See below. |

**Item 3, run 2** (12:49:26Z–13:31:57Z, 42 min 28 s):
- **Gate at start:** load1 4.34 and load5 3.64, nothing of ours running.
- **Load during the run** (254 samples at 10 s; `gate/a3-full-run2-load.jsonl`, SHA-256
  `88fb1b933dbbb99a6f41cb5ffca93bd8afd4fdc72696933fee2382fe00656f3d`):
  - load1 1.50–5.23, load5 at most 4.17;
  - processes of ours in 0 samples;
  - external processes outside this work in 156 samples (recorded under E1, not gating).
- **pytest:** exit 1, **9 failed, 2240 passed, 16 skipped, 2 deselected**.
- **`failure_signatures.py check`** (A-002 tool and baseline unchanged; `SHA256SUMS` OK):
  - **exit 0**, `pass: true`, reasons `[]`;
  - K1–K9 matched by ID, type, normalized message and location;
  - `unmatched`, `knownPassed`, `knownAbsent` and `knownNotRun` all empty;
  - errors 0, xfailed 0, `transientCandidate: false`.
- **Testcases:** 2265, which is 2264 (the STV-T010 r1 record) + 1 (the T10-04 refusal-record test).
- **Skip set:** exactly the recorded 16 `tests.platform.test_windows_managed_io_native::*`.
- **Argv:** exactly `-m pytest -q -p no:cacheprovider -o xfail_strict=true -rfE --owned-failure-dir <scratch>
  --deselect X1 --deselect X2 --junitxml=<scratch> tests`.
- **A-008 node:** both variants passed on attempt 1, with max gaps 4.9 ms and 3.9 ms (JUnit testsuite properties
  `a008SamplingAttempts[*]`).
- **Redaction:** the redacted `reports/a3-full-run2.xml` and argv reproduce a byte-equal verdict.

## Redaction note

The full-suite JUnit reports carry testsuite properties written by existing tests. These include ephemeral test-process
PIDs and process create times. This bundle redacts them (`<pid>`, `<create-time>`), using the extended
`scripts/sanitize.py`. The earlier, hash-locked `../stv-t010/reports/full.xml` and `../stv-t010-r1/reports/full.xml` each
still contain three such PIDs of short-lived test processes. They are not secrets, are disclosed here, and are not
rewritten.

## NOT_RUN

- The Linux browser selection, the SDK/Studio Linux selections and the hardware browser specs were not re-run on
  this exact pair. Their last results are on Studio `a0dcd109` / platform `db3f533fb` (`../stv-t010/`). Since
  `a0dcd109` the following changed:
  - the STV-T009 owner and execution repairs of r2;
  - test-only edits (A-007, A-008, r2 and r4 tests);
  - S-R's pin witnesses (`PLATFORM_REVISION`, `pyproject.toml`, `uv.lock`, the compatibility config and two
    documents) and the installed SDK.

  The SDK-input guard shows the installed package bytes are unchanged since `ba3439a7`. No frontend or
  browser-test source changed. Item 3 above re-executes every Python test on the final pair. RV-AC22's exact-pair
  clause for the browser selections therefore remains NOT_RUN.
- Fresh HTTPS-only installation: NOT_RUN until F is published (A-002 §7.4).
- Windows, live Autoverse, real Palladium (M3b).

## Files

- `commands/`: argv, exit, times, concurrency and console for each command.
- `reports/`: JUnit XML, redacted.
- `gate/`: gate waits, 10 s load logs, per-run gate verdicts, import identity.
- `s-r/`: guards, uv logs, row 5, checker.
- `scripts/`: redacted copies of the scripts that ran.
- `transform.json`, `candidate-evidence-manifest.json`.
- `SHA256SUMS`: covers every other file in this directory.
