# STV-T008 independent read-only implementation review — round 1

**Target:** Studio `feature/002-stv-t008`, range `ed193be7..3fc18fe3` (code `eaae4c33`, tests `0d935c03`, UI/e2e `1cdaf134`, evidence `3fc18fe3`). Later merged into `feature/002` as `4bb9ac00`; one cross-task observation below is taken from that merge.
**Normative:** platform `7b8234674` (`specs/024-rtl-verification-studio/design_draft.md` §10/§11/§12, `contracts/import-result.*`, `contracts/comparison-result.*`, `contracts/runtime-and-evidence.md`, `implementation-files.json`, `egm/amendments/A-001..A-004`), Studio `specs/002-hardware-verification-workbench/tasks.md` STV-T008, and both AGENTS.md files.
**Mode:** read-only. No repository file was modified. Scratch was used only under `scratch/rev-stv-t008/` and was removed afterwards.
**Date:** 2026-11-28.

## Summary

| Severity | Count |
| --- | --- |
| Blocker | 0 |
| Major | 3 |
| Nit | 7 |

Two Majors are in the STV-T008 range: T8-01 (the committed evidence is incomplete) and T8-02 (the comparison's identical-retry ordering). T8-03 is a cross-task interface defect that appeared when STV-T008 was merged with STV-T007 in `4bb9ac00`. The import and comparison semantics otherwise match the contracts closely.

## Findings

### T8-01 — Major — The committed evidence bundle omits every log that its SHA256SUMS and manifest reference

- **Where:**
  - `evidence/studio/002-hardware-verification/stv-t008/SHA256SUMS:1-41` lists `commands/*.stdout.log`, `commands/*.stderr.log` and `base-check/recorded-comparison-at-ed193be7.log`.
  - `commands/*.json` and `candidate-evidence-manifest.json` name these logs as `retained`.
  - `README.md` cites `base-check/recorded-comparison-at-ed193be7.log` as the proof that the 4 `i2` failures are pre-existing.
- **Evidence:**
  - `git ls-tree -r 3fc18fe3 evidence/.../stv-t008` contains only the README, SHA256SUMS, the manifest, 11 `commands/*.json` and 5 browser reports. It contains no `.log` file.
  - The merge `4bb9ac00` has none either.
  - The files exist only as untracked, ignored files in the worktree. `.gitignore:21` has `*.log` (`git check-ignore -v` confirms it).
  - As committed, the bundle therefore cannot be re-verified against its own SHA256SUMS. The "pre-existing failure" claims for `c` (`test_preflight.py::test_ready_preflight_…`) and `i2` rest on logs that are not in the repository.
  - AGENTS.md requires retained bounded logs and hashes, and says that missing evidence cannot support acceptance.
- **Repair:** Retain the logs under a name `.gitignore` does not exclude, for example `*.stdout.txt`, or use a scoped `!evidence/**/*.log` negation if the owner agrees. Regenerate SHA256SUMS and the manifest `retained` paths. Commit as an evidence successor and confirm the bundle with `sha256sum -c`.

### T8-02 — Major — An identical comparison retry reads both sources before the idempotency lookup, so it can be refused instead of returning the stored record

- **Where:** `services/studio-api/src/xverse_studio/hardware_verification/comparison.py:662-688`.
  - `native_source(...)`, `external_source(self.imports.view(...))` and the mapping/case checks all run before `self.store.idempotent(...)`.
  - The decision is then built inside the callback from facts captured earlier, outside the transaction.
- **Contract:**
  - `comparison-result.md` §2: "Repeating an identical idempotent request returns 200 with the same comparisonId, record and recordDigest; the `current` projection is rechecked."
  - Studio `tasks.md` STV-T008: "recheck originals after idempotency lookup."
  - The import path follows this rule correctly: pure admission, then the lookup, then the view.
- **Evidence (reproduced):**
  - Probe: seed the idempotency row for key `K` with an admitted request, then make the run unresolvable and call `HardwareComparisons.create(principal, "K", same body)`. Result: `404 NOT_FOUND`, not `200` with the stored record.
  - The same ordering turns a retry into an HTTP error in other cases: a later snapshot-integrity failure, a retained `RTL_PROFILE_UNSUPPORTED` (which becomes 422), or an import record that becomes invalid (409).
  - By contrast, GET on the same comparison returns 200 with a qualified `current` (`native_current` catches these errors).
  - Secondary effect: `createdAt` and the decision are recorded after, and outside, the read of the source facts.
- **Repair:**
  - Perform the strict structural admission first, then the idempotency lookup.
  - Resolve the sources (404 for unknown sources, case-mapping 422, 409/422 for import history) only inside the new-record callback.
  - A replayed reference then returns 200 with a fresh `current_projection`.
  - Add a test: identical retry after the source run or import becomes unreadable gives 200 with the same record and a degraded `current`.

### T8-03 — Major (cross-task, observed at merge `4bb9ac00`; owner STV-T007/STV-T010) — Retention's "comparison depends on run" protection queries a JSON path the STV-T008 record does not have

- **Where:** `services/studio-api/src/xverse_studio/retention/service.py:326` at `4bb9ac00`: `json_extract(body,'$.record.runId')=?` over `hardwareComparison` rows.
- **Evidence:** STV-T008 stores the closed wrapper `{schemaVersion, recordDigest, record}`. Inside it, the run is at `record.request.runId` and `record.sources.native.runId` (`comparison.py:542-544`, `comparison-result.schema.json`). `$.record.runId` is therefore always NULL. `HARDWARE_COMPARISON_DEPENDS_ON_RUN` can never be raised, and a run referenced by a retained comparison is not protected from retention as STV-T007 intends. Neither task's tests cover the combination.
- **Repair:**
  - Query `$.record.sources.native.runId`, the pinned original identity.
  - Add an assembled-branch test: create a comparison, plan retention of its run, and expect the block.
  - Record the fix as an STV-T007 successor, or under STV-T010 integration, and re-run the affected retention tests.

### T8-04 — Nit — The second raw read in `current_projection` can turn a file-change race into 409, and it doubles I/O

- **Where:** `exchange.py:610-614, 626-633`.
- **Evidence:**
  - After both files check `valid`, `_read_base64` reads `raw.bin` a second time (up to 4 MiB). If the bytes change between the two reads, it returns None and the view raises `HARDWARE_IMPORT_RECORD_INVALID` 409. The contract expects a changed source to produce `RAW_CHANGED` or invalid current integrity, not a history error: a "changed-read race cannot produce a valid check", and history remains valid.
  - A 100-item list page can read up to about 800 MiB.
- **Repair:** Return the bytes from the first verified read in `_file_state` and reuse them to rebuild the request digest. On a mismatch caused by a race, degrade the file state instead of raising.

### T8-05 — Nit — The native `caseAssessment` is copied from the reader even when the comparison marks the native source invalid

- **Where:** `comparison.py:365-377, 425`.
- **Evidence:**
  - When `before != after`, a capture/provenance digest disagrees, or the lifecycle source is invalid while the capture itself was verified, the native state is `invalid` and the values are nulled. `caseAssessments.native` can still show `pass`.
  - The external side uses `indeterminate` whenever integrity is not valid (`comparison.py:460`).
  - `comparison-result.md` §4 says that values from invalid original bytes must not be presented, and the two sides should be treated alike.
- **Repair:** Use `"indeterminate"` whenever the native integrity is not `valid`.

### T8-06 — Nit — A retained native source with an unsupported schema is refused with 422 instead of being retained as indeterminate

- **Where:** `comparison.py:357-359, 664-668`.
- **Evidence:** `RTL_PROFILE_UNSUPPORTED` from `build_hardware_result` is mapped to `NativeUnsupported` and then to `HARDWARE_COMPARISON_UNSUPPORTED` 422 at creation. The design §10 table lists source-integrity and schema problems of a known source under "retain indeterminate". The 422 is reserved for a malformed or unsupported request. This is defensible as "not this contract" but ambiguous.
- **Repair:** Record the decision in the task records, or retain an indeterminate decision with `NATIVE_SOURCE_INTEGRITY_INVALID`.

### T8-07 — Nit — The import paging buttons bypass `guarded()`

- **Where:** `apps/studio-web/src/features/hardware/HardwareComparisonPanel.tsx:283-308`.
- **Evidence:** "Previous" and "Next imports page" call `listHardwareImports(...).then(...)` directly. A failure becomes an unhandled rejection with no `role="alert"` message, and the busy state is not set.
- **Repair:** Route both buttons through `guarded("Reading retained imports", …)`, as `loadPage` does.

### T8-08 — Nit — Normalizer `unknowns` are retained but never shown, and no browser test asserts that imported markup is inert

- **Where:** `HardwareComparisonPanel.tsx:413-511` (ImportDetails); `tests/e2e/hardware-comparison.spec.ts`.
- **Evidence:**
  - Studio `tasks.md` STV-T008 asks the UI to "preserve original hashes and unknowns". The API preserves them, but the panel omits the per-phase `unknowns`, which are the normalizer's own stated caveats.
  - All imported strings are rendered as React text, with no `dangerouslySetInnerHTML`, so this is safe.
  - However, the only markup-like content (`<script>` and `javascript:` in `unknowns`) appears in a Python API test, and that field is never rendered.
- **Repair:**
  - Render `unknowns` per phase as plain text.
  - Add one e2e assertion that a description or unknown containing `<img onerror>` or `<script>` appears as literal text and creates no element.

### T8-09 — Nit — Hand-written client request type, plus a stale platform pin in the evidence

- **Where:**
  - `apps/studio-web/src/api/types.ts:125` defines `HardwareImportRequest` by hand, because the OpenAPI request body is supplied inline through `openapi_extra` and so is not generated.
  - `evidence/.../stv-t008/README.md` and `candidate-evidence-manifest.json` record the platform as `fe7809dd5` / `67ae3c52b`, not `7b8234674`.
- **Evidence:**
  - The design §13 says "never hand-edit types". The type is a small composition of generated types, so the risk is low.
  - The platform inputs are byte-identical: `git diff --stat 67ae3c52b 7b8234674` over `design_draft.md`, `contracts/` and `implementation-files.json` is empty. The reviewer re-ran command `a` with the platform worktree at `7b8234674` (see Verified).
- **Repair:**
  - Register `HardwareImportRequest` as a component so the type is generated, or note the exception.
  - Add a note in the evidence that `7b8234674` is content-identical for these inputs.

### T8-10 — Nit — Native compatibility completeness depends on fields `assessedStatus` cannot report, so `COVERAGE_UNKNOWN` is unreachable for native sources

- **Where:** `comparison.py:391-399`.
- **Evidence:** `_source_projection` sets `assessedStatus` to `complete`, `incomplete` or `None`. `None` appears only when a source is unavailable, which already makes the native state `unavailable`. The `COVERAGE_UNKNOWN` branch for native sources is therefore unreachable. This is harmless, but it is dead logic and has no test.
- **Repair:** Remove the branch or document it; optional.

## Verified (no finding)

- **Allowlist:** each of the 14 code, test and contract paths changed by the range is allowlisted to STV-T008 in `implementation-files.json`. The evidence is under the `xverse-studio/evidence/studio/002-hardware-verification/**` glob. No amendment is needed; A-002 is proposed and does not touch these files.
- **Inert import:**
  - The raw request body is admitted by `strict_json`: duplicate keys at any depth, NaN, Infinity, overflow to inf, and deep nesting are refused. Strict pydantic allows no coercion, and `model_dump == value` guards against coercion surviving admission.
  - No subprocess or exec is used. The test patches `subprocess`/`os` and asserts that nothing is called, even for shell-like content. The retained files are not executable.
  - `originalName` matches `^[A-Za-z0-9][A-Za-z0-9._-]*$`, is displayed only and is never used as a path. The private names are fixed (`raw.bin`, `report.json`) under `hardware-evidence-imports/<uid>`.
- **Base64:**
  - Strict padded standard alphabet with a re-encode round-trip.
  - Whitespace, URL-safe characters and noncanonical unused bits are rejected.
  - Empty input means zero bytes.
  - The 5,592,408-character cap (413) is checked before decoding, and the 4 MiB cap on decoded bytes after decoding.
  - The SHA is computed over the exact decoded bytes, and a mismatch gives `HARDWARE_IMPORT_HASH_MISMATCH`.
- **Bounds:**
  - 6 MiB request.
  - 16 KiB canonical UTF-8 report, conjunctive with the code-point limits (tested with emoji).
  - 24 KiB record, 32 KiB wrapper, and 64 KiB compact response bytes.
  - 128 imports and 128 comparisons, with no eviction. An identical retry bypasses the capacity check.
- **Reviewer probes, all 422 `HARDWARE_IMPORT_INVALID` and none 500:** lone surrogates, a 5,000-digit integer, `8e0` in an integer field, nesting 100,000 deep, an integer `schemaVersion`, and a UTF-8 BOM. The cursor follows the contract's literal `int(cursor or "0")`.
- **Assessment from the fixed oracle:**
  - `assess()` derives `{expectedOutcome, firmwareVerdict, caseAssessment, completeness}` from `ORACLES` and the decoded words only. Any caller `assessment` field is rejected.
  - The verdict decoder is exact (`0x600d600d`, the `0xbad0_0000` mask, otherwise unknown).
  - A label that contradicts its word is rejected.
  - The negative signature gives firmware fail and case pass; partial coverage keeps the observed pass.
  - `verify_stored` recomputes the assessment and qualification and rejects rewritten history (409).
- **Immutability and integrity recheck:**
  - `current` is recomputed on every GET, list item and identical retry, after the lookup, and is never cached in the idempotency result.
  - Changed, missing, symlinked, hard-linked, over-cap and restored originals map to the exact `RAW_*`/`REPORT_*` reasons.
  - The `requestDigest` is reconstructed when both files are valid.
  - 404, 409 and 422 for stored records follow the contract, and the list never skips a corrupt row.
  - Publication is exclusive, verified and rollback-owned (tested).
- **Comparison:**
  - Rows follow the gate order (indeterminate, then incompatible, then different, then equal).
  - The overall status is the highest-precedence row status.
  - `not-compared` and `indeterminate` value statuses are correct.
  - Firmware verdicts are per phase from the raw word, independent of `caseAssessment`.
  - A null value is never treated as a match.
  - `current` follows the contract: null pins give `SOURCE_NOT_PINNED`, changed bytes give `*_SOURCE_CHANGED`, and the original reasons are merged only when `current` is valid.
  - The reviewer checked all five `comparison-examples.json` decisions (status, row/overall reasons, source states, current) against the code paths. The integration tests reproduce the same status and reason sets for the equal-negative, different, missing-capture, changed-external and different-case incompatible examples, and validate every view against `comparison-result.schema.json`.
- **Error codes:** `HARDWARE_IMPORT_{INVALID,HASH_MISMATCH,UNSUPPORTED}` 422, `HARDWARE_IMPORT_RECORD_INVALID` 409, `RTL_LIMIT_EXCEEDED` 413, `HARDWARE_COMPARISON_{UNSUPPORTED 422, RECORD_INVALID 409}`, and the inherited `REQUEST_INVALID`, `NOT_FOUND`, `IDEMPOTENCY_*`, `CURSOR_INVALID` and `LIMIT_EXCEEDED` all match `runtime-and-evidence.md` Errors and the contracts.
- **UI safety:**
  - All imported text is React-escaped.
  - The "Imported, user-normalized evidence" badge, the asserted-producer labels and the full qualification are shown.
  - The original decision and the current status are separate, and a stale warning appears when current integrity is not valid.
  - "Timing not evaluated" is stated, with no equivalence or authenticity claim.
  - The browser sends the report text verbatim, so the server still sees duplicate keys.
  - The generic numeric comparison admission is unchanged; the panel is additive and limited to hardware runs.
- **Generated contracts:** the `openapi.json` change is purely additive: 4 paths added, and no existing path or schema removed or changed (the 486 deleted lines are diff alignment). Command `f` showed the generated contracts reproduce.
- **Tests:**
  - Every external fixture is named and documented as SYNTHETIC, and the native evidence classes (stand-in versus fresh native) are labeled.
  - Coverage meets the §11 done condition and RV-AC19, RV-AC20 and RV-AC21, plus the clock clause of RV-AC15.
  - The reviewer re-ran command `a` at `3fc18fe3` with the platform worktree at `7b8234674`: **78 passed** (the evidence reported 78).
- **Evidence sanitization:** the committed evidence contains no absolute host paths or user names, only relative scratch paths and `${…}` placeholders.
- **Regression:**
  - The changed product files are limited to the new modules, an appended route installer, 3 lines in `app.py` and an additive panel mount.
  - The reviewer reproduced the `test_preflight.py::test_ready_preflight_…` failure at HEAD. It is in code STV-T008 does not touch, which is consistent with the pre-existing claim, but the base log is not committed (T8-01).
- **Not re-run by the reviewer:**
  - The browser suites (`g`, `h2`, `i2`) and command `b` (fresh native Renode). These rely on the retained JSON reports (`g`: 3 expected, 0 unexpected).
  - A live Palladium comparison, which remains NOT_RUN (M3b).

## Counts

Blocker 0 · Major 3 (T8-01, T8-02, T8-03) · Nit 7 (T8-04 to T8-10).
