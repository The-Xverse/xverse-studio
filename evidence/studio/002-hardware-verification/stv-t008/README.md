# STV-T008 evidence — normalized external import and typed functional comparison

**Task:** Studio 002 / platform 024 `STV-T008` (M2 [P]). **Requirements:** RV-FR-011, RV-FR-014,
RV-FR-015, RV-FR-017. **Case contributions:** RV-AC15 (comparison and clock-display clause),
RV-AC19, RV-AC20, RV-AC21. **State:** task-local implementation with retained verification. No
aggregate acceptance case is closed, and no user acceptance is implied. Studio `specs/002…`
records (`tasks.md`, `validation.md`, `review.md`, `traceability.json`) were deliberately not edited.
That bookkeeping, the separate read-only review and the merge into the main feature branch remain
open.

## Candidate identity

| Item | Value |
| --- | --- |
| Studio branch / base | `feature/002-stv-t008` from `ed193be7` (M1 records) |
| Executed candidate | `1cdaf134` (code `eaae4c33`, tests `0d935c03`, UI/e2e `1cdaf134`); clean tree before and after every command |
| Evidence commit | The next commit adds only this directory. It is a docs-only successor; the executed sources above are unchanged. |
| Platform (read-only) | Stated pin `fe7809dd5`; the worktree was checked out at `67ae3c52b`, a child of `fe7809dd5`. `design_draft.md`, `contracts/` and `implementation-files.json` are byte-identical between the two revisions. Input hashes are listed in the manifest. |
| Native inputs | Bundle manifest `sha256:bd16d028…fd1a1`, trust candidate `sha256:fa831827…3c159`, Renode 1.17.0 `sha256:822209a2…138f` |

Environment: `${VSDX_ROOT}/env.sh`. The worktree `.venv` was created with `uv sync --frozen --offline`
and `node_modules` with `npm ci --offline`; both exited 0, so no fallback interpreter was used. The
manifest lists tool versions and executable hashes.

## Commands and results

The exact argv, timing, exit status and original/retained log digests are in `commands/<id>.json` and
`candidate-evidence-manifest.json`. Logs are sanitized: host prefixes are replaced with `${…}`
placeholders, and user names and PIDs are removed. The `environmentAdditions` field lists inherited
`STUDIO_*` variables as placeholders only.

| Id | Command | Result |
| --- | --- | --- |
| d | `npm run typecheck` | exit 0 |
| e | `npm run build` | exit 0 |
| f | `generate_contracts.py` then `git diff --exit-code packages/contracts` | exit 0: generated contracts are reproducible |
| a | pytest: `test_hardware_external_import.py`, `test_hardware_comparison.py` | **78 passed** (56 + 22) |
| b | pytest: hardware-verification selection (3 `test_renode_verilator_*` contract files, `test_renode_verilator_execution.py`, `test_hardware_verification_evidence.py`, and the two STV-T008 files) | **352 passed** |
| c | pytest: the 81 Studio node IDs of platform `linux-regression-selection.json` (129 parametrized cases) | 128 passed, **1 failed**: `test_preflight.py::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan`. This failure is **pre-existing**: it fails identically on an archive of base `ed193be7` (the extra `observations` readiness dimension from earlier 002 work). It is unrelated to STV-T008. |
| g | `npm run test:e2e -- tests/e2e/hardware-comparison.spec.ts` (real RTL-enrolled launcher) | **3 passed** |
| h | `npm run test:e2e -- tests/e2e/hardware-verification.spec.ts` | 1 failed, 2 not run. Cause: **ENOSPC**; the shared build volume was full (see the log). Superseded by h2. |
| h2 | same as h, re-run after freeing this task's own temporary data | **13 passed** |
| i | `recorded-comparison.spec.ts` on an isolated launcher | 18 failed: the backend could not start while the volume was full (`ERR_CONNECTION_REFUSED`). Superseded by i2. |
| i2 | same as i, re-run | 14 passed, **4 failed**: two "deliberate focus" cases and two "bounded paging" cases. Each fails a Playwright strict-mode check because the label "Refresh recorded runs" matches two buttons: `ComparisonWorkspace` and the existing `RecordedRunPicker`. This is **pre-existing**: the same 4 cases fail on base `ed193be7`; see `base-check/recorded-comparison-at-ed193be7.log`. The STV-T008 panel renders only for hardware runs and is absent from these reference-process runs. |

Native execution in this evidence:

- **b** (`test_hardware_comparison.py::test_fresh_native_runs_compare_equal_to_synthetic_normalized_reports`)
  ran actual Renode with the Verilator RTL model for both reference cases.
- **g** ran two real Renode runs, started from the browser.
- **h2** exercised the M1 native browser flows.

## What the tests prove (and what they do not)

**Every external report is SYNTHETIC.** Each one is either hand-built or taken from the platform's
synthetic `import-examples.json`. These reports prove parser, storage, integrity, comparison and
presentation behavior only. They never prove vendor authenticity, normalization correctness or
Palladium equivalence.

- **RV-AC19:**
  - Original bytes are retained exactly as `raw.bin`, and the canonical report as `report.json`, under
    fixed private names. The supplied basename is never used as a path.
  - `rawSha256` is recomputed, and the requestDigest, reportDigest and recordDigest derivations are
    exact.
  - The platform contract examples reproduce their byte-exact original records and validate against
    `import-result.schema.json`.
  - The UI shows "Imported, user-normalized evidence", the asserted producer and the full
    qualification.
- **RV-AC20 — refused imports:**
  - Oversized, malformed, unknown-version, duplicate-key and non-finite inputs.
  - Floats, booleans or strings in integer fields.
  - Traversal or slash names.
  - Non-canonical, whitespace-containing or URL-safe Base64.
  - Hash mismatches, all-zero digests and contradictory verdict labels.
  - Multi-case, renamed-case and wrong phase-count reports.
  - Reports over the 16 KiB UTF-8 byte bound.
- **RV-AC20 — inert data, current integrity and storage:**
  - No process is created, even when the content looks like a command.
  - Current integrity is recomputed on every GET and identical retry. This covers changed, missing,
    symlinked, hard-linked, over-cap and restored originals.
  - Corrupt stored records return 409 and unsupported versions return 422; the list never skips them.
  - The 129th import is refused; an identical retry still rechecks.
  - Pages are newest first, and the cursor and limit codes are exact.
  - A metadata failure rolls back only the newly published files.
- **RV-AC21:** each case below yields the exact status and reason code from the design's §10 decision
  table:
  - Equal fields, including the expected-negative case: firmware FAIL is kept visible on both sides.
  - A differing field.
  - A firmware-verdict difference.
  - Firmware, RTL (raw-leaf hash substituted for the composite) and configured-clock (2 MHz)
    mismatches, each `incompatible`.
  - Different real cases.
  - Differing observed clock domains: the result stays equal and timing is `not-evaluated`.
  - A missing value, unknown coverage or an unknown verdict, each `indeterminate`.
  - A missing native capture: pins stay null and no value is invented.
  - Sources tampered before the decision.

  Later source changes leave the original record byte-identical. They make `current` invalid with
  `*_SOURCE_CHANGED`, `*_SOURCE_UNAVAILABLE` or `SOURCE_NOT_PINNED`.
- **RV-AC15 (portion):**
  - External clock values such as `340282366920938463463374607431768211457` survive as exact decimal
    strings through the API and UI.
  - Native requested durations are labeled "requested, not observed".
  - No cross-domain mapping or timing comparison is computed.

## Decisions and deviations

All decisions are within the STV-T008 allowlist of `implementation-files.json`; no deviation was
required.

1. **Model placement.** The import and comparison pydantic models live in `exchange.py` and
   `comparison.py`, which are allowlisted to STV-T008 only. They are not in the shared `models.py`,
   which STV-T007 is editing concurrently.
2. **Shared files.** The shared route module `api/hardware_verification.py` only gains an appended
   `install_hardware_exchange` block. `app.py` gains 3 lines.
3. **Raw request bodies.** Request bodies are admitted from the raw bytes, not FastAPI's lenient
   parser. Duplicate keys are therefore detected, and the contract error codes are exact.
   - Import errors use `HARDWARE_IMPORT_INVALID`, `HARDWARE_IMPORT_UNSUPPORTED` and
     `HARDWARE_IMPORT_HASH_MISMATCH`.
   - Comparison structural errors use the existing `REQUEST_INVALID` 422. Unsupported members,
     fields or phases, and case IDs that do not name their source, use
     `HARDWARE_COMPARISON_UNSUPPORTED` 422.
   - OpenAPI documents the closed request schema through `openapi_extra`, referencing the registered
     components.
4. **Compact responses.** Responses are compact UTF-8 JSON, so the 64 KiB caps bound the actual
   bytes.
5. **Native comparison facts.** These come only from the existing typed hardware-result reader, plus
   bounded digests of the four original files: both manifests, `capture.json` and `provenance.json`.
   A pin is recorded only from reader-verified bytes. A retained source that names another identity
   gives an indeterminate comparison (`NATIVE_SOURCE_INTEGRITY_INVALID`). A non-hardware run or an
   unsupported retained schema is refused with 422.
6. **Browser import.** The browser sends the normalized report text verbatim, so the server still
   refuses duplicate keys. An idempotency key is reused only for a retry after a failed or lost
   response.
7. **Styling.** No new CSS: `hardware.css` and `comparison.css` are not allowlisted to STV-T008.
8. **Shared test helpers.** The e2e spec copies the helper functions it needs rather than importing
   another spec file. No shared helper file is allowlisted.

## NOT_RUN and limitations

- A live comparison against real Palladium output is **NOT_RUN** (M3b): no vendor export exists, and
  the normalization has not been reviewed. No producer authenticity, normalization correctness,
  timing, throughput, cycle parity or equivalence is claimed.
- **Windows:** NOT_RUN (ADR-0069 hold).
- **Not in STV-T008 scope:**
  - Backup, restore and retention of the new `hardware-evidence-imports/` root and Store kinds belong
    to STV-T007.
  - Whole-candidate regression belongs to STV-T010.
- **Separate read-only review:** not performed in this task. Per the workflow, it must be recorded
  before any repair.
- **Pre-existing failures** (also present at base `ed193be7`) still need owners:
  - `test_preflight.py::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan`.
  - The 4 `recorded-comparison.spec.ts` cases that hit the duplicate "Refresh recorded runs" label.
- **Environment:** the shared build volume reached 100% use during this run, which affected attempts
  h and i. Only this task's own temporary data was removed.
