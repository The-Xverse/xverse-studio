# STV-T007 independent implementation review, round 1

- **Target:** Studio `feature/002-hardware-verification-workbench`, range `ed193be7..fe7b455f`.
  Code commits `1c421098`, `e380a176` and `0a00ba66`. Evidence commit `fe7b455f`
  (`evidence/studio/002-hardware-verification/stv-t007/`).
- **Normative inputs:** platform `7b8234674`, read through `git archive`:
  - `specs/024-rtl-verification-studio/design_draft.md` §5, §9, §10, §11 (STV-T007 row) and §12 (RV-AC16/17/18);
  - `contracts/runtime-and-evidence.md`, including A-001, A-003, A-004 and R5R2-03;
  - `contracts/comparison-result.md` and `contracts/enrollment-authoring.md`;
  - `implementation-files.json` and `egm/amendments/A-002..A-004`;
  - both `AGENTS.md` files.
- **Mode:** read-only. Only committed content was reviewed. The Studio worktree has since advanced to `4bb9ac00`
  (STV-T008 merged) and STV-T009; those commits are out of scope. No repository file was modified.
- **Reviewer:** independent agent with no prior context. Date 2026-11-28.

## Counts

| Severity | Count |
| --- | --- |
| Blocker | 0 |
| Major | 4 |
| Nit | 4 |

## Findings

### T7-01 — Major — The committed evidence bundle omits the 20 command logs that it hashes and cites

- **Location:** `evidence/studio/002-hardware-verification/stv-t007/SHA256SUMS` (lines 2–21);
  `candidate-evidence-manifest.json` `commands[*].stdout/stderr.retained`; `README.md` "Files"; `.gitignore:21` (`*.log`).
- **Evidence:** `git ls-tree -r fe7b455f evidence/.../stv-t007` lists only five files: the README, SHA256SUMS, the
  manifest and the two browser reports. The `commands/{a,b,c0,c,d,e,f,g,h,i}.{stdout,stderr}.log` files that
  SHA256SUMS and the manifest reference are ignored by `*.log`, so they are not in the commit.
  - Ignored local copies exist in the worktree, and `sha256sum -c` passed on them at review time.
  - They are not repository-owned evidence. A clone of `fe7b455f` cannot verify the bounded logs.
  - AGENTS.md and ADR-0020: missing evidence cannot support acceptance.
- **Repair:**
  1. Add the logs with `git add -f`, or rename them to a non-ignored extension and update SHA256SUMS and the manifest.
  2. In a fresh clone, verify that `sha256sum -c SHA256SUMS` passes for every listed file.

### T7-02 — Major — The download route serves members that the typed result reports as integrity-invalid

- **Location:** `services/studio-api/src/xverse_studio/hardware_verification/reader.py:682-745`
  (`read_hardware_artifact`) compared with `reader.py:503-560` (`trace_projection`).
  Also `apps/studio-web/src/features/hardware/HardwareArtifactsPanel.tsx:47` (`sha256: null` for the trace row).
- **Evidence (inspection; not executed):**
  - `build_hardware_result` sets `hardware.integrity = "invalid"` when `trace_projection` finds a disagreement:
    - the Studio run record's `execution.trace.statusDigest` or `traceDigest` differs from the manifest;
    - the status `runId` or `captureNonce` differs from the run;
    - the status `sizeBytes` differs from the waveform length;
    - a waveform is retained beside an `unavailable` status;
    - a waveform is retained without a status.
  - `read_hardware_artifact` checks only `_source_projection` and `_hardware_facts`, which are manifest and annotation
    consistency checks. It never calls `trace_projection`. A consistently rewritten hardware Argus root therefore
    makes `/hardware-result` report invalid integrity while `/hardware-artifacts/{id}` still returns 200 for every
    member, including the waveform.
  - This contradicts decision D6 and README item 4: "valid current source integrity for the whole hardware source".
  - The UI then reports "verified against the original retained identity". The trace row passes no expected
    digest, so the client cannot detect the problem.
  - Reaching this state requires write access to the data root, so this is Major, not Blocker.
- **Repair:**
  1. Factor one current-integrity decision for the hardware source (manifest, annotations, provenance and
     `trace_projection`). Make the route refuse with 409 `RTL_ARTIFACT_MISMATCH` whenever the result would report
     `integrity: invalid`.
  2. Add a test that rewrites status and waveform consistently, through the public writer or by changing the recorded
     `execution.trace` digests. It must assert that the result reports invalid and that every download returns 409.

### T7-03 — Major — The retention fence for comparisons queries a field that contract records do not have

- **Location:** `services/studio-api/src/xverse_studio/retention/service.py:322-329`
  (`json_extract(body,'$.record.runId')`); test `tests/integration/test_hardware_retention.py:204-217`.
- **Evidence:**
  - `contracts/comparison-result.md` §2 and §3 define the stored `hardwareComparison` wrapper's record with exactly
    `schemaVersion, comparisonId, createdAt, request, requestDigest, sources, sourceStates, overallStatus, rows, qualification, reasonCodes`.
    The run ID is at `record.request.runId` and `record.sources.native.runId`. There is no `record.runId`.
  - The test stores a synthetic wrapper with a non-contract `record.runId`, so the test passes while the fence can
    never match a real comparison record. A run with a retained comparison is therefore not protected (RV-AC17).
  - This is the same root cause as the known merged-tree finding T8-03; it originates in `0a00ba66`.
- **Repair:**
  1. Query the contract fields (`$.record.sources.native.runId`, cross-checked with `$.record.request.runId`). Treat an
     unparseable or unsupported record as protecting the run.
  2. Build the test fixture from the contract's synthetic example or the real STV-T008 writer, not a hand-made shape.

### T7-04 — Major — Allowlist deviations were implemented without a recorded design amendment

- **Location:** `implementation-files.json` `amendmentPolicy`; design §11 "File boundary"; evidence `README.md`
  "Deviations".
- **Evidence:**
  - Policy: "Additional source/test paths require recorded design amendment and affected fresh review before
    implementation."
  - `tests/e2e/hardware-artifacts.spec.ts` is not on the allowlist.
  - `enrollment.py` (STV-T002), `preparation.py` and `adapter.py` (STV-T003), `execution.py` (STV-T004/T009) and
    `evidence.py` (STV-T006) are listed only for other tasks.
  - The deviations are recorded only in the Studio evidence README. The A-003 precedent recorded per-file
    attribution in a platform amendment.
  - **Substance: judged justified and minimal.**
    - Every hunk is confined to trace admission or retention, the R5R2-03 staging check, or trace indexing and
      provenance.
    - There is no unrelated refactoring.
    - `enrollment.py` (host formats) and `preparation.py` (exact `TRACE_VCD` admission) are necessary because no task
      owns M2 trace admission.
    - The contract explicitly assigns the staging-path preflight to STV-T007.
    - Post-release recheck (`execution.py`) and indexing (`evidence.py`) are required by runtime-and-evidence.md.
  - The process gate itself is missing.
- **Repair:** Record a platform amendment (for example A-005) with per-file and per-task attribution for these six
  paths and its review disposition, and add the new e2e path to the allowlist. No code change is implied.

### T7-05 — Nit — The CSP override mechanism does not enforce "stricter only", and no test guards the default CSP

- **Location:** `services/studio-api/src/xverse_studio/api/app.py:177-180`;
  `api/hardware_verification.py:83-91`.
- **Evidence:**
  - `setdefault` lets any route-supplied `Content-Security-Policy` replace the default, whether it is stricter or
    weaker. The comment says "a route may only supply a stricter policy", but nothing enforces that.
  - The rest of the tree was checked: no other code sets CSP. Every other route, Problem responses and error
    responses still get the default, so there is no weakening today.
  - The attachment policy `default-src 'none'; sandbox` omits `frame-ancestors`. Framing is still blocked by the
    middleware's unconditional `X-Frame-Options: DENY`.
  - No test asserts that a normal API route or the SPA still carries the default CSP after this change.
- **Repair:**
  - In the middleware, accept a route CSP only from a fixed allowlisted constant; otherwise overwrite it.
  - Add `frame-ancestors 'none'` to the attachment policy.
  - Add a regression test for the default CSP on one API route and on the SPA index.

### T7-06 — Nit — A recorded verified trace with no retained status is shown as `missing-status`, not as integrity-invalid

- **Location:** `reader.py:521-525`.
- **Evidence:**
  - If the run record says `trace.verification == "verified"` with a `statusDigest`, but the hardware source has no
    `trace-status` member, the projection returns `unavailable/missing-status` without downgrading integrity.
  - That is a disagreement between the record and the evidence. It is not an honest native absence.
- **Repair:**
  - Treat `recorded.verification == "verified"` (or a non-null `statusDigest`) without a retained status as
    `integrity-invalid` with `invalid=True`.
  - Add a case to the tamper tests.

### T7-07 — Nit — Dead code, and three diverging parsers for the claim record

- **Location:** `retention/files.py:256` `unresolved_provider_claims` (no caller);
  `retention/files.py` `provider_claim_status`; `host/recovery.py` `_settled_provider_claims`;
  the authoritative parser `owner.py` `ClaimLedger._load`.
- **Evidence:**
  - The two new parsers use plain `json.loads`, which accepts duplicate keys. They do not check the exact key sets of
    the record or its items, and their tolerance differs from `ClaimLedger._load` (`strict_json`, exact keys, unique
    run IDs, at most 128 entries).
  - Both currently fail closed for unreleased or malformed records, so there is no fence bypass. A record that the
    owner rejects (for example, duplicate run IDs that are all `released`) is accepted as settled by recovery and
    retention. The owner fences it again on load.
- **Repair:**
  - Remove `unresolved_provider_claims`.
  - Reuse one strict parser that mirrors `ClaimLedger._load`.

### T7-08 — Nit — The staging-path check runs only at preflight

- **Location:** `providers/renode_verilator/adapter.py:98-133` and `:310-318`.
- **Evidence:**
  - Existing components of `<data>/platform-runtime/renode.verilator/staging` are checked with `lstat` during
    preflight only. Start does not recheck before the run directory is created.
  - A symlink introduced between preflight and start yields the native "tracing unavailable" outcome. That outcome is
    honest and safe, because the adapter refuses symlinked components, but it is silent.
  - The trace-off case records the fact as specified.
- **Repair:** Recheck in `cpu-prepare`, which already uses anchored I/O, and refuse a `vcd` run with
  `TRACE_STAGING_PATH_UNSAFE`. Otherwise, state the limit in the evidence README.

## Verified (no finding)

### Download route

- The artifact ID is pattern-bound (`^a-[0-9a-f]{32}$`) at both the route and the reader. Malformed and traversal
  IDs return 422 or 404 and are never used as paths.
- The ID resolves only through the run's own manifest and closed annotations to a fixed role and member name.
  `artifact_id` is recomputed from (runId, name, digest). The ID of another run, or of an unknown run, returns 404.
- The index entry's media type, schema version and role are checked against the fixed per-role table. Type spoofing
  returns 409.
- The bound is applied before any read (413). The read uses no-follow, a regular file and `st_nlink == 1`.
- Size and SHA-256 are rechecked against the original. The content is checked as a strict JSON object or a VCD
  header before bytes are returned.
- Response headers:
  - fixed `Content-Type` with no charset, and an attachment with a sanitized `filename`;
  - `Content-Digest`, `no-store`, `nosniff` and `X-XVerse-Artifact-Id`;
  - `X-Frame-Options: DENY` and `Referrer-Policy` from the middleware.
- Problem responses keep the default CSP.
- No host path appears in headers or bodies. This is asserted by the test and confirmed by inspection.

### Trace retention

- Retention runs only after the original child is released (`cpu-prepare` reverse cleanup) and is skipped when the
  child is uncertain.
- Only the final `trace-status.json` and `trace.vcd` are read; `.tmp` files are never read. Reads use
  `read_file` (lone, no-follow, regular, not world-writable).
- The checks cover the closed status grammar, the runId and captureNonce binding, the size equality, and the
  `1ns` timescale with all 20 leaves of `reference-public-v1` in the VCD header.
- Outcomes are `verified`, `missing-status` or `integrity-invalid`. None of them changes the lifecycle or the HAL
  capture.
- The trace is excluded from the 1.25 MiB metadata total and has its own 8 MiB cap. `trace-status` counts toward
  the metadata total.

### Coverage display and VCD gating

- Partial coverage is displayed honestly (A-004 `partial / cycle-cap`). The UI shows "Captured rising edges 0–N
  only" and the cap reason, and infers no later samples. `disabled`, `complete` and `unavailable` are distinct.
  The no-time-mapping disclaimer is present.
- VCD is offered only for `vcd`-qualified builds:
  - `global_trace_formats` drives the host formats;
  - preparation intersects host, build and admitted formats;
  - a `none` build refuses with `TRACE_UNSUPPORTED`;
  - the UI offers `vcd` only when the host and the build both allow it.
- For a `none`-only installation, the host extension stays `["none"]`/`false`, so the M1 enrollment-set digest is
  unchanged.

### Backup, restore and retention

- `_backup_full` refuses unreleased or unprovable claims before the inventory.
- `_verified_manifest`, used by verify and restore, refuses a consistent backup that names an unreleased claim. This
  is consistent with the existing `_settled_leases` fence.
- Restore keeps claims byte-identically, so the owner fence and capacity travel with the root. Nothing is deleted.
- Retention never removes hardware Argus roots. Unsafe or linked roots and unresolved claims protect the run.
  A change in the hardware root after planning makes the plan stale (test present).
- Historical readback and download after run retention, and after restore, work without tools or enrollment
  (tests present).

### UI panel safety

- There is no viewer, preview, `innerHTML` or new window.
- Downloads go through a Blob and an `a[download]` element, and the object URL is revoked.
- The client recomputes SHA-256 and size against `Content-Digest`, the artifact ID and any expected identity. A
  mismatch is discarded.
- Buttons are keyboard-operable with labels. Earlier requests are aborted.

### Evidence sanitization and M1 regression

- **Sanitization:** the committed and local evidence contains no host paths, account name, PIDs, tokens or secrets.
  The only match was the literal test fixture string `bootstrap_token="test-bootstrap"` in the local log `c0`.
- **M1 regression:** the evidence records the existing provider suites (274 passed, against m0-final and against
  m2r1-none) and the existing STV-T005 browser spec (13 passed). The two `test_root_ownership` failures are the
  pre-existing A-002 A2-E6 items. The reviewer did not re-run these suites.

### Reviewer test execution

- **Suite:** `tests/integration/test_hardware_artifacts.py` and `tests/integration/test_hardware_retention.py`, real
  Renode 1.17.0 and Verilator against bundles m2r1-vcd and m2r1-none, run on a scratch clone of `fe7b455f`.
- **Attempt 1 (environmental, not a product defect): 63 passed, 5 failed.**
  - The `git archive` copy has no `.git` directory, so `studio_baseline()` returns `STUDIO_BASELINE_OBJECT_NOT_FOUND`
    and provenance is not retained.
  - The provenance-dependent assertions failed as a result.
- **Attempt 2:** a self-contained clone (with the alternates removed and the baseline probe resolving
  `fe7b455f`). Its result is in the addendum below.

## Not reviewed / NOT_RUN by the reviewer

- Playwright specs `h` and `i`, typecheck, build and contract regeneration were not re-run. Their outcomes are taken
  from the evidence only.
- Windows was not covered (ADR-0069 hold).

## Addendum — reviewer test result

- Attempt 2, on the self-contained scratch clone of `fe7b455f` with real native m2r1-vcd and m2r1-none runs:
  **68 passed, 0 failed, exit 0**, in 57.9 s.
- This matches evidence command `a`.
- The passing suite does not cover T7-02, T7-03 or T7-05; see those findings.
