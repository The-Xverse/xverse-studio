# STV-T008 repair r1 evidence — successor after independent review round 1

**Supersedes:** `../stv-t008/` (candidate `1cdaf134`). That bundle is kept unchanged as history, plus a
`SUPERSEDED.md` note; its logs are now committed so its own `SHA256SUMS` verifies.
**Review repaired:** `evidence/reviews/stv-t008-review-round1.md` (0/3/7). This bundle covers T8-01,
T8-02 and T8-04 to T8-10. T8-03 is owned by the STV-T007 repairs; see below.
**Task:** Studio 002 / platform 024 `STV-T008` (M2 [P]). **Requirements:** RV-FR-011, RV-FR-014,
RV-FR-015, RV-FR-017. **Case contributions:** RV-AC15 (comparison and clock-display clause), RV-AC19,
RV-AC20, RV-AC21.
**State:** task-local successor candidate with retained verification. No aggregate case is closed, and
no user acceptance is implied. The Studio `specs/002…` records were not edited.

## Candidate identity

| Item | Value |
| --- | --- |
| Studio branch | `feature/002-stv-t008`. The original range is `eaae4c33`, `0d935c03`, `1cdaf134` and `3fc18fe3` (merged into `feature/002` as `4bb9ac00`). Repairs: `46d3fda3` (code and contracts), `f509e9a9` (tests). |
| Executed candidate | `f509e9a9`, with a clean tree before and after every command (`git status --porcelain` empty) |
| Evidence commit | The next commit adds only this directory, plus the logs and `SUPERSEDED.md` of `../stv-t008/`. It is a docs-only successor; the executed sources are unchanged. |
| Platform (read-only) | Checked out at `7b8234674`. `design_draft.md`, `contracts/` and `implementation-files.json` are byte-identical across `fe7809dd5`, `67ae3c52b` and `7b8234674` (`git diff --stat` is empty), and the input hashes in the manifest were recomputed at `7b8234674`. **T8-09 (evidence part).** |
| Native inputs | Bundle manifest `sha256:bd16d028…fd1a1`, trust candidate `sha256:fa831827…3c159`, Renode 1.17.0 `sha256:822209a2…138f` |

Environment: `${VSDX_ROOT}/env.sh`, the worktree `.venv` (`uv sync --frozen --offline`) and
`node_modules` (`npm ci --offline`).

## Commands and results

The exact argv, timing, exit status and original/retained log digests are in `commands/<id>.json` and
`candidate-evidence-manifest.json`. The logs are retained here. They match the repository's `*.log`
ignore rule, so they are committed with `git add -f`; `.gitignore` is unchanged (**T8-01**). Confirm
the bundle from a clean checkout with `sha256sum -c SHA256SUMS`.

| Id | Command | Result |
| --- | --- | --- |
| d | `npm run typecheck` | exit 0 |
| e | `npm run build` | exit 0 |
| f | `scripts/generate_contracts.py` then `git diff --exit-code -- packages/contracts` | exit 0: the regenerated contracts, now including the `HardwareImportRequest` component, reproduce |
| a | pytest: `test_hardware_external_import.py`, `test_hardware_comparison.py` | **81 passed** (57 + 24) |
| b | pytest: hardware-verification selection (the 3 `test_renode_verilator_*` contract files, `test_renode_verilator_execution.py`, `test_hardware_verification_evidence.py`, and the two STV-T008 files) | **355 passed**, including FRESH NATIVE Renode + Verilator runs |
| g | `npm run test:e2e -- tests/e2e/hardware-comparison.spec.ts` against a real RTL-enrolled launcher | **4 passed** (two native runs started from the browser) |

Not repeated in this successor: the Linux Studio regression selection (`c`) and the
`hardware-verification` / `recorded-comparison` browser specs (`h2`, `i2`). The repairs touch only
STV-T008 modules, the STV-T008 panel and the generated contracts. Those earlier results, including the
failures that also occur at base `ed193be7`, are in `../stv-t008/`, whose logs are now committed. The
whole-candidate regression belongs to STV-T010.

## Repairs

| Finding | Change | Verification |
| --- | --- | --- |
| T8-01 (Major) | Logs force-added in both bundles; SHA256SUMS regenerated here, and checked against the old bundle | `sha256sum -c` on a clean checkout of the evidence commit |
| T8-02 (Major) | The comparison POST does the idempotency lookup after strict admission and **before any source read**. It uses the same scope and fingerprint as `Store.idempotent`, which still re-checks atomically on insert. An identical retry returns 200 with the stored original and a freshly rechecked `current`. Sources are resolved only for a new record. They are not resolved inside the write transaction, because the run reader opens its own Store transactions and that would deadlock on the SQLite write lock. | `test_identical_retry_returns_the_stored_record_even_when_sources_became_unresolvable` reproduces the reviewer's case. Run record removed: 200, same record, `NATIVE_SOURCE_UNAVAILABLE`. Import record then made invalid: 200, `EXTERNAL_SOURCE_INTEGRITY_INVALID`. Changed body: 409. New key: 404. |
| T8-03 (Major, **not STV-T008**) | Left for the STV-T007 repair, as instructed | For that fix: in a `hardwareComparison` Store value `{schemaVersion, recordDigest, record}`, the run ID is at **`$.record.sources.native.runId`** (the pinned original identity; use this one) and also at **`$.record.request.runId`**. `$.record.runId` does not exist. |
| T8-04 | One bounded read per retained original per recheck. The request digest is rebuilt from the same verified raw bytes, so a race degrades the file state instead of raising 409. | `test_each_recheck_reads_each_retained_original_once` |
| T8-05 | The native whole-case assessment is `indeterminate` whenever the native source is not `valid` | `test_tampered_native_capture_at_creation_is_indeterminate_without_its_values` |
| T8-06 | **Decision.** A known hardware run whose retained evidence declares an unsupported schema (`RTL_PROFILE_UNSUPPORTED`) is retained `indeterminate` with `NATIVE_SOURCE_INTEGRITY_INVALID`, per the design §10 table: source problems are retained as indeterminate, and 422 is reserved for request problems. A run with no admitted hardware contract is still refused with 422 `HARDWARE_COMPARISON_UNSUPPORTED`, because its case cannot be identified. | `test_unsupported_retained_native_schema_is_retained_indeterminate`, which injects the reader refusal; it is labeled SYNTHETIC fault injection |
| T8-07 | The "Previous"/"Next imports page" buttons and the post-import list refresh run through `guarded()`, which sets the busy state and shows an alert on failure | typecheck/build; covered by the browser flows |
| T8-08 | Per-phase normalizer `unknowns` are rendered as plain text | Browser case 4: a markup-like description and unknowns appear as literal text, create no `img`/`script`/`iframe`/`object`/`embed`/`javascript:` link, and execute nothing |
| T8-09 | `HardwareImportRequest` and `HardwareComparisonRequest` are registered OpenAPI components, and the request bodies `$ref` them. The client type is therefore generated, and the hand-written type is removed. The platform pin is recorded above. | OpenAPI tests in both files; command `f` |
| T8-10 | Removed the unreachable native `COVERAGE_UNKNOWN` branch; native coverage is `complete` or `partial` (`PARTIAL_COVERAGE`) | Existing completeness tests |

## NOT_RUN and limitations

- A live comparison against real Palladium output is **NOT_RUN** (M3b). Every external report is
  SYNTHETIC. No producer authenticity, normalization correctness, timing, throughput, cycle parity or
  equivalence is claimed.
- **Windows:** NOT_RUN (ADR-0069 hold).
- **Not in this task's scope:**
  - T8-03 and the backup/retention of `hardware-evidence-imports/` belong to STV-T007.
  - The whole-candidate regression belongs to STV-T010.
- **Separate read-only review:** a review of this successor is still required.
- **Pre-existing failures** (recorded in `../stv-t008/`, also present at base `ed193be7`) still need
  owners.
