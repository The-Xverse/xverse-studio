# STV-T008 independent read-only implementation review — round 2 (repair successor r1)

**Target:** Studio `feature/002-stv-t008`, range `3fc18fe3..106ad99c`:

- `46d3fda3`: code and regenerated contracts.
- `f509e9a9`: tests. This is the executed candidate.
- `106ad99c`: the evidence bundle `evidence/studio/002-hardware-verification/stv-t008-r1/`, plus the force-added logs and `SUPERSEDED.md` of `../stv-t008/`.

**Repairs:** findings T8-01 to T8-10 of `evidence/reviews/stv-t008-review-round1.md`. T8-03 is deliberately deferred to the STV-T007 repairs.

**Normative inputs:**

- Platform `worktrees/platform-024` at `7b8234674`:
  - `specs/024-rtl-verification-studio/design_draft.md` §10–§13;
  - `contracts/import-result.*` and `contracts/comparison-result.*`;
  - `implementation-files.json`.
- Studio `specs/002-hardware-verification-workbench/` (STV-T008).
- Both AGENTS.md files.

**Mode:** read-only. No repository file was modified. Both worktrees showed `git status --porcelain` empty before and after the review.

- I used scratch only under `scratch/rev-stv-t008-r2/` and removed it afterwards.
- The probes ran against private copies of a pytest temporary data root.

**Date:** 2026-11-28.

## Summary

| Severity | Count |
| --- | --- |
| Blocker | 0 |
| Major | 0 |
| Nit | 4 |

- Eight round-1 findings are **Resolved**: T8-01, T8-02 and T8-04 to T8-08 and T8-10.
- T8-09 is **Resolved**; the only remainder is cosmetic, and it is recorded as T8R2-03.
- T8-03 is **Deferred, still open**. It is outside this range, and it still reproduces on `feature/002-hardware-verification-workbench` at `3a481111`.

No new Blocker or Major was found.

## Per-finding verdicts

### T8-01 (Major): Resolved

- I extracted `git archive 106ad99c` for both bundles into an empty directory and ran `sha256sum -c SHA256SUMS`:
  - `stv-t008/`: all 41 entries OK.
  - `stv-t008-r1/`: all 21 entries OK.
- The only files not listed are each bundle's own `SHA256SUMS`, plus `stv-t008/SUPERSEDED.md`, which says it is not listed.
- For each `commands/*.json` record, the `retained` path exists, and its `retainedSha256` and `retainedSizeBytes` match the archived log:
  - original bundle: 22 of 22;
  - r1 bundle: 12 of 12.
- The original bundle changed only by additions: 24 files added and none modified. The logs are byte-identical to the hashes already committed in `3fc18fe3`.
- `.gitignore` is unchanged. The logs are force-added, so `*.log` still matches them. See T8R2-01.
- The base log `base-check/recorded-comparison-at-ed193be7.log` is now in the repository.

### T8-02 (Major): Resolved

`create` order is:

1. strict `admit_request`;
2. `_replayed()`, which reads the same scope (`principal + ":" + ROUTE`) and fingerprint (`storage.core.digest(request)`) as `Store.idempotent`;
3. only for a new request: `native_source` and `external_source`, the mapping check, and then `Store.idempotent`, which re-checks atomically under its lock and `BEGIN IMMEDIATE`.

A replay goes through `_finish`, then `view()`, then a fresh `current_projection`.

Committed test `test_identical_retry_returns_the_stored_record_even_when_sources_became_unresolvable`:

- deleted run: 200, same record, `NATIVE_SOURCE_UNAVAILABLE`;
- invalid import: 200, `EXTERNAL_SOURCE_INTEGRITY_INVALID`;
- changed body: 409;
- new key: 404.

Reviewer probes, run with the committed fixtures:

- **Race, identical requests:** 6 threads call `HardwareComparisons.create` with the same key and body behind a barrier. Result: exactly 1 `created=True` and 5 `created=False`. All 6 return one `comparisonId`, one `recordDigest` and byte-equal `record`s, and the record count grows by exactly 1. No duplicate is created.
- **Race, same key with three different bodies:** 1 success, 2 `IDEMPOTENCY_CONFLICT` 409, and exactly 1 new record.
- **Freshness:** after waiting more than 1 s, the retry returns the same `record` and `createdAt`, and a new `current.checkedAt`. After `raw.bin` is tampered, the retry still returns 200 with the identical record, `current.status` indeterminate and `EXTERNAL_SOURCE_CHANGED`.
- **Other cases:**
  - missing key: 428 `IDEMPOTENCY_REQUIRED`;
  - replay whose comparison record has been deleted: 404 `NOT_FOUND`.

Residual note, not a finding: a second identical request that arrives *before the first commits* still reads the sources. In that narrow window it could see an HTTP error if a source vanishes concurrently. This is inherent to not reading sources inside the write transaction. The in-code comment documents that choice: the run reader opens its own Store transactions. No stored record exists yet at that point, so this is not a retry of a stored record.

### T8-03 (Major, cross-task): Deferred, still open (owner STV-T007/STV-T010)

- This is not in the STV-T008 range, which is correct.
- The r1 README records the correct path for the repair: `$.record.sources.native.runId`.
- `feature/002-hardware-verification-workbench` at `3a481111`, `services/studio-api/src/xverse_studio/retention/service.py:326`, still queries `$.record.runId`.
- It remains a Major on the integration line until the STV-T007 successor lands. It must not be closed by this review.

### T8-04 (Nit): Resolved

- `_file_state` returns `(state, verified bytes)` from one stable bounded read.
- `current_projection` rebuilds the request digest from those same raw bytes, and `_read_base64` is removed.
- A change between `stat_file` and the read surfaces as `SOURCE_CHANGED`, which gives an `INVALID` file state, not a 409.
- `test_each_recheck_reads_each_retained_original_once` asserts exactly one read each of `raw.bin` and `report.json`.
- The I/O per list page is halved, to at most one 4 MiB raw read per item. That is acceptable at these bounds.

### T8-05 (Nit): Resolved

- `caseAssessment` is the reader's value only when the native `integrity == "valid"`; otherwise it is `indeterminate`.
- This is now symmetric with the external side.
- The extended tampered-capture test asserts native `{indeterminate}` and external `{pass}`.

### T8-06 (Nit): Resolved (decision recorded)

- Any `Problem` from `build_hardware_result`, including `RTL_PROFILE_UNSUPPORTED`, is retained indeterminate with `NATIVE_SOURCE_INTEGRITY_INVALID`.
- `frozen_context` failure (no admitted hardware contract, so the case cannot be identified) is still 422.
- This matches design §10 lines 311–312: 422 is for a malformed request or an unsupported schema or field, and source-integrity problems are retained indeterminate.
- The pins keep the identities from `context` with null capture and provenance pins. The `native_current` behavior is unchanged: it was invalid before and is invalid now.
- The test injects the reader refusal and labels it SYNTHETIC fault injection.

### T8-07 (Nit): Resolved

- The "Previous" and "Next imports page" buttons and the post-import refresh run through `guarded()`.
- `offsets` changes only after success, so there are no unhandled rejections.
- See T8R2-04 for the accuracy of the verification claim.

### T8-08 (Nit): Resolved

- Per-phase `unknowns` render as `<li>{String(entry)}</li>` in a list labeled `Unknowns <phase>`.
- There is no `dangerouslySetInnerHTML`, `innerHTML` or `href` in the panel.
- The new browser case is meaningful:
  - `addInitScript` takes effect because `openCompare` calls `page.goto`.
  - The case asserts literal `toHaveText` for the `<script>` and `javascript:` unknowns and for the `<img onerror>` unknown and description.
  - It asserts zero `img`/`script`/`iframe`/`object`/`embed` elements in the panel and zero `a[href^=javascript:]` links.
  - It asserts that the execution flag is still `false`.
  - A regression to HTML injection would fail on the element count, synchronously, even before `onerror` could fire.
- The retained `g` log shows the case **passed**; it was not skipped. Result: 4 passed.

### T8-09 (Nit): Resolved

- `HardwareImportRequest` and `HardwareComparisonRequest` are registered components, and both request bodies `$ref` them. The `openapi()` wrapper adds them with `setdefault`, once, before caching.
- The hand-written client type is removed. `types.ts` re-exports the generated `HardwareImportRequest` (`api.ts:94`).
- The OpenAPI tests in both files assert the `$ref` and the closed component.
- Reviewer check: running `scripts/generate_contracts.py` on a `git archive 106ad99c` copy reproduces `openapi.json` and `api.ts` byte-identically.
- Evidence pin: every `platformInputs` hash in the r1 manifest matches `git show 7b8234674:<path>`. That covers `design_draft.md`, `implementation-files.json` and 7 contract files.
- The only remainder is the component ordering; see T8R2-03.

### T8-10 (Nit): Resolved

- The unreachable branch is removed.
- I confirmed it was unreachable: the platform `xverse.argus.reader._reader` sets `assessed_status` only to `complete` or `incomplete`.
- The reader's `assessedStatus` is therefore `None` only on unavailable projections, which already make the native state unavailable.

## New findings

### T8R2-01 — Nit — The logs are tracked only through `git add -f`, so the T8-01 failure mode can recur in later bundles

- **Where:** `.gitignore:21` (`*.log`). `git check-ignore -v --no-index` still matches `stv-t008-r1/commands/a.stdout.log`.
- **Evidence:** the committed files are tracked and verify. However, any future evidence bundle written with `*.log` names and staged with a plain `git add` will silently omit its logs again. The README documents the procedure, but no mechanism enforces it.
- **Repair (optional):** with the owner's agreement, either:
  - add a scoped `!evidence/**/*.log` negation, or
  - require `sha256sum -c` on a `git archive` of the evidence commit as a standard closing step (STV-T010).

### T8R2-02 — Nit — The race safety of the new pre-lookup has no committed test

- **Where:** `tests/integration/test_hardware_comparison.py`. The T8-02 test is sequential only.
- **Evidence:** the reviewer's concurrency probe passed (see T8-02): there are no duplicates, and concurrent changed bodies give 409. However, the design depends on two separate transactions, `_replayed`, and then `Store.idempotent`'s atomic re-check. Nothing in the suite guards that property against a later refactor, for example one that skips `Store.idempotent` on a `_replayed` miss.
- **Repair (optional):** add a small threaded test of identical and changed bodies under one key that asserts a single record and a single `created`.

### T8R2-03 — Nit — `HardwareImportRequest` is appended after `VariantCreate`, which breaks the otherwise sorted component order

- **Where:**
  - `packages/contracts/openapi.json`: among 92 components, `HardwareImportRequest` is the only one out of order.
  - `packages/contracts/api.ts:94`.
- **Evidence:** the output is cosmetic and deterministic; regeneration reproduces it byte-identically. The cause is that `schemas.setdefault` appends after FastAPI's sorted set.
- **Repair (optional):** re-sort `components.schemas` in the `openapi()` wrapper after inserting.

### T8R2-04 — Nit — The T8-07 verification claim overstates its coverage: no test drives the paging buttons

- **Where:** the `stv-t008-r1/README.md` Repairs table, T8-07 row: "typecheck/build; covered by the browser flows".
- **Evidence:**
  - No e2e spec references "Next imports page" or "Previous imports page".
  - The browser flows exercise only the post-import refresh.
  - The fix is correct by inspection, but the paging buttons and their failure alert are verified only by typecheck.
- **Repair:** reword the claim to "inspection + typecheck; post-import refresh exercised by browser cases 1–4", or add a paging assertion.

## Verified (no finding)

- **Scope and allowlist:**
  - The range changes 10 non-evidence paths. Each is allowlisted for STV-T008 in `implementation-files.json` at `7b8234674`:
    - entries 48, 50, 51 and 52, which are shared with STV-T002/T006/T007;
    - entries 64, 65, 66, 76, 77 and 78, which belong to STV-T008 only.
  - The evidence falls under the `xverse-studio/evidence/studio/002-hardware-verification/**` glob.
  - `106ad99c` changes no non-evidence path relative to `f509e9a9`. It is docs-only, as the README states.
  - The pre-lookup reads the private `idempotency` table directly. Existing modules already follow this pattern: `api/advanced.py`, `api/reruns.py`, `lab/operations.py` and `lab/probes.py`. `storage/core.py` is not allowlisted for STV-T008, so this is the conforming choice.
- **Candidate identity:** all 13 `identities.candidateFiles` hashes in the r1 manifest match `git show f509e9a9:<path>`.
- **Tests re-run by the reviewer:** at `106ad99c`, with `env.sh` and the worktree `.venv`, I ran `pytest tests/integration/test_hardware_external_import.py tests/integration/test_hardware_comparison.py`. Result: **81 passed**, which matches evidence command `a`.
- **Contract conformance of the repair:**
  - `comparison-result.md` §2: an identical retry gives 200 with the same `comparisonId`, record and `recordDigest`, and a rechecked `current`. A changed body under the same key gives a conflict. The idempotency result is the immutable reference, and `current` is computed afterwards.
  - Capacity: replays return before any capacity check.
- **Indeterminate handling:**
  - Native invalid or unavailable sources give null values and a native `indeterminate` case assessment.
  - Unsupported retained native schemas are retained indeterminate.
  - `current.status` is indeterminate whenever current integrity is not valid.
  - Original reasons are merged into `current` only when it is valid.
- **Sanitization:**
  - The archived bundles contain no `/media/`, `/home/`, user, host, volume-UUID or `/tmp/` strings, and no credential patterns.
  - Paths appear only as `${…}` placeholders and relative `../../scratch/tmp/...` artifact names.
- **Regression:** the code changes are confined to the three STV-T008 modules, the STV-T008 panel, the one-line removal of the hand-written type in `types.ts`, and the generated contracts. The OpenAPI change converts the two inline request bodies into `$ref`s and adds one component; no other path or schema changed.
- **Not re-run by the reviewer:**
  - the browser suite `g`, which relies on the retained log (4 passed);
  - command `b`, which relies on the retained log (355 passed, including fresh native Renode + Verilator);
  - `d` and `e`, the typecheck and build.

  The README states that the Linux regression selection (`c`, `h2`, `i2`) was not repeated and assigns the whole-candidate regression to STV-T010. A live Palladium comparison remains NOT_RUN (M3b).

## Counts

Blocker 0 · Major 0 · Nit 4 (T8R2-01 to T8R2-04).

Round-1 dispositions:

- Resolved: T8-01, T8-02, T8-04, T8-05, T8-06, T8-07, T8-08, T8-09 and T8-10.
- Deferred and still open on the integration line: T8-03 (owner STV-T007/STV-T010).
