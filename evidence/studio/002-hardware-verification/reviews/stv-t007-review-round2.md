# STV-T007 independent implementation review, round 2 (repair successor r1)

- **Target:** Studio `feature/002-hardware-verification-workbench`, range `bf6a0b1a..65b57709`.
  Code commits `6fd6a51c` (T7-02, T7-05, T7-06, T7-08 test) and `436cc9b7` (T7-03/T8-03, T7-07). Evidence commit
  `65b57709` (`evidence/studio/002-hardware-verification/stv-t007-r1/`, plus `stv-t007/SUPERSEDED.md`).
- **Repairs reviewed:** `stv-t007-review-round1.md` T7-01..T7-08 and `stv-t008-review-round1.md` T8-03.
- **Normative inputs:** platform `6debe242d`, read through `git show`: `design_draft.md` §5/§9/§10/§11/§12
  (RV-AC16..18), `contracts/runtime-and-evidence.md` (A-003..A-006 state), `contracts/comparison-result.md`,
  `implementation-files.json`, `egm/amendments/A-006.md`.
- **Mode:** read-only. Only committed content was reviewed (`git show`/`git diff`/`git archive`). No repository file
  was modified. Scratch work was done in an extraction of `git archive 65b57709`, then deleted.
- **Reviewer:** independent agent with no prior context. Date 2026-11-29.

## Counts

| Severity | Count |
| --- | --- |
| Blocker | 0 |
| Major | 2 |
| Nit | 5 |

## Verdicts on the round-1 findings

| ID | Round-1 severity | Verdict |
| --- | --- | --- |
| T7-01 | Major | **Resolved.** `b077a208` (an ancestor of `65b57709`) force-added the 20 logs. On a clean `git archive 65b57709`, `stv-t007/SHA256SUMS` checks 24/24 OK and `stv-t007-r1/SHA256SUMS` checks 24/24 OK. The r1 bundle retains every log it cites. |
| T7-02 | Major | **Partially resolved.** The route and the result now share one evaluation, and the route refuses whenever the hardware source integrity is not `valid`. The byte serving is pinned to the evaluated manifest digest, so there is no TOCTOU. But the shared decision still omits the provider's recorded capture digest; see **T7R2-01**. |
| T7-03 | Major | **Resolved.** The guard reads the contract fields `record.sources.native.runId` and `record.request.runId`, and fails closed. The test fixture is created by the real STV-T008 routes. |
| T7-04 | Major | **Partially resolved.** A-006 records the six round-1 paths and the e2e spec (index update deferred, with a recorded order). The r1 repair adds a new deviation, `owner.py` for STV-T007, that A-006 does not record; see **T7R2-02**. |
| T7-05 | Nit | **Resolved.** The middleware overwrites any CSP not in the closed allowlist. `frame-ancestors 'none'` was added. Regression tests cover an API route, an error response, the SPA index and a reached weaker route. A residual remark is in **T7R2-04**. |
| T7-06 | Nit | **Resolved.** A recorded `verified` trace, or a non-null `statusDigest`, without a retained status is now `integrity-invalid` and downgrades the source. An honest `missing-status` is unchanged. Both are tested. |
| T7-07 | Nit | **Resolved.** `owner.parse_claim_record` is the one strict parser. Retention, recovery/backup and `ClaimLedger` use it. The dead helper was removed. No behavior is loosened and duplicate keys are refused (details under Verified). |
| T7-08 | Nit | **Resolved (accepted).** Start's own readiness recheck refuses a staging link that is introduced after a ready preflight. The FRESH NATIVE test is meaningful. A documentation remark is in **T7R2-07**. |
| T8-03 | Major (cross-task) | **Resolved.** Same fix as T7-03. The assembled-branch test creates a real comparison, then plans retention of its run. It expects exactly `HARDWARE_COMPARISON_DEPENDS_ON_RUN`, and the apply step removes nothing. |

## Findings

### T7R2-01 — Major — The shared integrity decision ignores the provider-recorded capture digest, so a capture that disagrees with the run record is served

- **Location:** `services/studio-api/src/xverse_studio/hardware_verification/reader.py`:
  - `_capture_state` (lines 442-469; line 465 is the digest check): `recorded.byteDigest != member.sha256` and an identity mismatch both
    return state `invalid`;
  - `evaluate_hardware_sources`, line 605: only state `unavailable` sets
    `hardware["integrity"] = "invalid"`;
  - `read_hardware_artifact` (line 725): refuses only when `hardware["integrity"] != "valid"`.
- **Evidence (reviewer probe on the `git archive 65b57709` extraction, FRESH NATIVE m2r1-vcd runs):**
  - The probe rewrote the hardware root with the round-1 helper `_rewrite_root` (public writer, consistent manifest
    and annotations).
  - The new `capture.json` has the same identity and values but different bytes (re-indented), so it no longer
    matches `runtimeStatus.execution.capture.byteDigest`.
  - **Trace-off run:**
    - `GET hardware-result` returned 200 with `sources[1].integrity == "valid"`, `capture: null` and
      `reasonCodes == ["RTL_RESULT_IDENTITY_MISMATCH"]`.
    - `GET hardware-artifacts/{captureId}` returned **200 with the forged bytes**.
  - **VCD-positive run:**
    - The result was the same, plus `RTL_TRACE_PARTIAL`.
    - The forged capture, the trace status and the waveform were all served with 200.
    - The capture-nonce binding of the trace is skipped because `capture=None` is passed to `trace_projection` when
      the capture state is not `verified`.
- **Why this is the T7-02 class:**
  - For the trace, the same disagreement (the recorded `traceDigest`/`statusDigest` differs from the manifest)
    downgrades integrity and blocks every download.
  - For the capture it does not.
  - The `evaluate_hardware_sources` docstring and the commit message say that the integrity decision "covers
    manifest, annotations, capture, provenance and trace checks".
  - The README states "Downloads are refused for the whole hardware source whenever its current integrity is not
    valid".
  - The result itself declares that the retained capture is not the provider's original (identity mismatch), yet the
    route serves it as a verified original.
  - runtime-and-evidence.md: "If current originals are changed/missing, preserve recorded identities and show
    invalid/unavailable".
  - The panel offers no capture row, so the UI exposure is limited to the trace and provenance rows of such a root.
    The API exposure is direct.
  - As in round 1, reaching this state needs write access to the data root. **Major, not Blocker.**
- **Repair:**
  1. When a retained capture exists and its state is `invalid` (recorded `byteDigest` mismatch or identity
     mismatch), set the hardware source integrity to `invalid` with `RTL_ARTIFACT_UNAVAILABLE`, as the trace path
     does.
  2. Alternatively, make `read_hardware_artifact` refuse whenever the capture state is `invalid`. Keep one shared
     predicate either way.
  3. Add the probe case to `test_hardware_artifacts.py` for a trace-off run and a VCD run: a consistently rewritten
     capture makes the result report invalid and every member return 409.

### T7R2-02 — Major — The r1 repair adds an unrecorded allowlist deviation (`owner.py` for STV-T007)

- **Location:** `436cc9b7` modifies `services/studio-api/src/xverse_studio/providers/renode_verilator/owner.py`.
  Platform `implementation-files.json` at `6debe242d` allowlists that file to `STV-T004` and `STV-T009` only.
  `egm/amendments/A-006.md` (committed 2026-11-28 23:45, before the repair) does not list `owner.py`.
- **Evidence:**
  - The amendment policy reads "Additional source/test paths require recorded design amendment and affected fresh
    review before implementation".
  - The r1 README adds an `owner.py` row to its own deviation table and says "amendment A-006 will record these
    deviations". The commit `436cc9b7` says "amendment A-006 records the deviations". Neither statement is true for
    `owner.py`.
  - This is the same process gate as round-1 T7-04, which was rated Major.
  - **Substance is judged justified and minimal:**
    - `parse_claim_record` is a behavior-identical extraction of `ClaimLedger._load`. The review requested a single
      parser.
    - This review counts as the affected fresh review.
- **Repair:**
  - Extend A-006 (or record A-007) with `owner.py` for STV-T007, with reason "T7-07 single strict claim parser".
  - Correct the README and manifest wording. No code change is implied.

### T7R2-03 — Nit — The comparison guard rescans every stored comparison once per selected hardware run

- **Location:** `retention/service.py` `_comparison_dependencies`, called from `_hardware_run_proofs` for each
  selected run.
- **Evidence:**
  - The removed SQL filter read only the matching rows. The new guard reads all `hardwareComparison` rows for each
    selected run, and each read is charged to the shared `ProofBudget`.
  - The worst case is 128 selected hardware runs and 128 comparisons: 16,384 record reads, which exceeds
    `MAX_DEPENDENCY_RECORDS = 10_000` (as do wrappers of up to 32 KiB against `MAX_PROOF_BYTES = 64 MiB`).
    `RETENTION_PROOF_LIMIT` then refuses the whole plan.
  - This fails closed, so no protection is lost, but a large legitimate selection becomes unplannable.
- **Repair:** Scan and classify the comparisons once per `state()` call: build the pinned run IDs plus an
  "unresolved" flag, then look up each selected run.

### T7R2-04 — Nit — `ATTACHMENT_CSP` is not a strict superset of `DEFAULT_CSP`

- **Location:** `api/app.py` `ATTACHMENT_CSP = "default-src 'none'; frame-ancestors 'none'; sandbox"`.
- **Evidence:**
  - `base-uri` does not fall back to `default-src`. The default sets `base-uri 'none'` and the attachment policy
    leaves it unrestricted.
  - In practice this is inert:
    - `sandbox` blocks scripts;
    - the media types are `application/json` and `text/vnd.xverse.vcd` with `nosniff`;
    - the response is `Content-Disposition: attachment`.
  - The comment "stricter than DEFAULT_CSP" is therefore slightly overstated.
- **Repair:** Append `; base-uri 'none'; form-action 'none'` to `ATTACHMENT_CSP`, and update the header assertion in
  the test.

### T7R2-05 — Nit — The evidence does not run STV-T009's own suite, although an STV-T009-owned file changed

- **Location:** `stv-t007-r1/candidate-evidence-manifest.json` commands `a`..`j`.
- **Evidence:**
  - `owner.py` (STV-T004/STV-T009) changed.
  - `tests/contract/test_renode_verilator_owner.py` ran (in `b`/`d`), but `tests/integration/test_hardware_rerun.py`
    (STV-T009) is not in any command.
  - The reviewer ran it; the result is under Verified. The candidate evidence alone does not show the absence of an
    STV-T009 regression.
- **Repair:** Add `tests/integration/test_hardware_rerun.py` to the successor's affected-regression commands.

### T7R2-06 — Nit — Test gaps in the T7-03 repair

- **Location:** `tests/integration/test_hardware_retention.py::test_real_stored_hardware_comparison_of_the_run_protects_it`.
- **Evidence:**
  - The docstring says "an unrelated retention selection is unaffected", but the test no longer asserts any
    unrelated selection.
  - No test shows that a valid comparison of another run does not protect the selected run, which is the negative
    (no over-blocking) case.
  - No client-side test exercises the refusal path of the new browser artifact-ID binding. Its positive path is
    exercised by the Playwright downloads of `trace.vcd` and `build-receipt.json`.
- **Repair:**
  - Add the other-run negative case, or drop the docstring claim.
  - Optionally, add a unit check of `artifactIdOf` against `evidence.artifact_id` vectors.

### T7R2-07 — Nit — T7-08's residual window is not stated

- **Location:** `stv-t007-r1/README.md` T7-08 row.
- **Evidence:**
  - Start's readiness recheck narrows the window, but a link introduced between Start admission and `cpu-prepare`
    still yields the silent native "tracing unavailable" outcome. That outcome is safe, per round 1.
  - Round 1 offered "state the limit in the evidence README" as the alternative to a `cpu-prepare` recheck. The
    README says only "No code change needed".
- **Repair:** Add one sentence to the r1 README's limitations, or recheck the staging path in `cpu-prepare`.

## Verified (no finding)

### Shared integrity decision and byte serving (T7-02)

- `build_hardware_result` and `read_hardware_artifact` both call `evaluate_hardware_sources`. The route refuses with
  409 whenever `sources[1].integrity != "valid"`, and with 404 or 409 when the source is unavailable or has no
  verified roles.
- The ID is resolved only among the evaluated roles, whose IDs the server recomputes from
  (runId, fixed name, manifest digest).
- **No TOCTOU between evaluation and byte serving:**
  - The bytes are read once more with no-follow and `st_nlink == 1`.
  - Their size and SHA-256 are compared against the same evaluated manifest member, and the fixed type check
    (strict JSON object or VCD header) is repeated.
  - A change after evaluation yields 409. A served response is always the original manifest-digest bytes.
- **Lifecycle-source invalidity does not block hardware-member downloads.** This is consistent with the contract's
  two-source model.
- Problem mapping from the evaluation:
  - 404 maps to `RTL_ARTIFACT_UNAVAILABLE` and 422 to `RTL_PROFILE_UNSUPPORTED`;
  - everything else maps to 409 `RTL_ARTIFACT_MISMATCH`, which is fail closed.
- The new tests cover three cases:
  - a consistent rewrite of the trace status;
  - a changed recorded trace digest (using the real reader with a stub run);
  - a forged type-spoof root, where every member now returns 409.

### Browser artifact-ID binding (R1-D1)

- `artifactIdOf` uses `JSON.stringify([runId, memberName, sha256])`. Studio `canonical` produces the same bytes for
  ASCII ID, name and digest strings: compact separators, and no keys in an array.
- The reviewer checked parity with Node 24 against `evidence.artifact_id`; both gave the same 32 hex characters.
- Each panel row maps to the server's fixed member name, matching `evidence.FILES`:
  - trace → `trace.vcd`;
  - provenance → `provenance.json`;
  - receipt → `build-receipt.json`;
  - sourceProvenance → `reference-provenance.json`.
- The recomputed ID is compared with the requested ID for every row. Rows with a known digest also compare it
  directly.

### Retention comparison guard (T7-03/T8-03)

- **Guard scope:** it runs for every selected `renode.verilator` run.
- **Version checks:** the wrapper must be `xverse.hardware-comparison-storage/1.0` and the record
  `xverse.hardware-comparison/1.0`, matching comparison-result.md §2.
- **Run ID check:** `sources.native.runId` must be a string equal to `request.runId`.
- **Fail closed:**
  - A non-dict wrapper or record, missing keys, a disagreement, or an unsupported version gives
    `HARDWARE_COMPARISON_UNRESOLVED`.
  - A non-JSON row body makes `_all` raise `ValueError`, which `state()` records as
    `SOURCE_DEPENDENCIES_UNRESOLVED` and the plan honors.
  - A proof-limit overflow refuses the plan.
- **No false protection loss:** a record is ignored only when it is a fully admitted version whose two run IDs agree
  and name a different run.

### CSP mechanism (T7-05)

- A route CSP survives only if it equals the allowlisted constant; otherwise the default overwrites it.
- If several CSP headers are present, browsers enforce all of them, so an extra header could only tighten the
  policy.
- Problem and error responses and the SPA keep `DEFAULT_CSP`. The test asserts this.
- `X-Frame-Options: DENY` is unchanged.

### Claim-record parser (T7-07)

- `parse_claim_record` is a line-for-line extraction of the former `ClaimLedger._load` checks:
  - `strict_json` refuses duplicate keys, a BOM, floats, nonfinite numbers, lone surrogates and oversize input;
  - exact key sets, schema and provider;
  - at most 128 claims;
  - nonempty string run IDs that are unique;
  - closed states (a tuple, so an unhashable status cannot raise `TypeError`).
- `ClaimLedger` now catches only `ValueError`. Every failure path of the parser raises `ValueError` or a subclass
  (`InstallationError` is converted; an over-long integer raises `ValueError`).
- **Retention:** the old parser returned on the first matching entry and accepted duplicate keys. The new one is
  strictly tighter. The new `duplicate-key` test case would have been unprotected before.
- **Recovery/backup:** a record is settled only if it parses strictly and every status is `released`, and the size
  limit is kept.
- **No loosening found.**

### T7-06 and T7-08

- **T7-06:** verified by inspection and by the new test.
- **T7-08:**
  - The test uses a FRESH NATIVE enrollment and the real `POST /runs` route.
  - It swaps the staging directory for a symlink after a `ready` preflight.
  - It asserts 422 `ADMISSION_REJECTED` with exactly `RTL_INSTALLATION_UNAVAILABLE`/`TRACE_STAGING_PATH_UNSAFE`, the
    readiness fact `STAGING_PATH_SYMLINK`, an empty real staging directory and no run.

### Evidence

- **Clean archive:** both bundles verify from a clean `git archive 65b57709` (24/24 and 24/24 `sha256sum -c`). Every
  manifest stdout/stderr `retained` hash matches its log.
- **Arithmetic:** the README totals add up: 79 + 274 + 143 + 81 + 274 = 851.
- **Sanitization:** the reviewer found no host paths, account or e-mail names, PIDs, tokens or secrets in the
  committed bundle (pattern search). Prefixes are placeholder-substituted.
- **Known failures:** the 2 failures in `c` are the pre-existing A-002 A2-E6 `test_root_ownership` items.
- **Supersession:** `stv-t007/SUPERSEDED.md` correctly limits the original bundle to `0a00ba66` and leaves its bytes
  unchanged.

### Reviewer test execution (on a `git archive 65b57709` extraction, `git init` + commit, worktree `.venv`, `env.sh`)

- `tests/integration/test_hardware_artifacts.py` and `tests/integration/test_hardware_retention.py`: **79 passed,
  exit 0** (78.8 s). This matches evidence command `a`.
- STV-T008/STV-T009 regression: `test_hardware_rerun.py`, `test_hardware_external_import.py`,
  `test_hardware_comparison.py` and `tests/contract/test_renode_verilator_owner.py`: **152 passed, 0 failed, exit 0** (291 s). No STV-T008/STV-T009 regression observed.
- Reviewer probe for T7R2-01 (scratch-only test file, removed): 2 cases, trace-off and vcd-positive. Both confirmed
  that a consistently rewritten capture is served with 200 while the result reports `RTL_RESULT_IDENTITY_MISMATCH`.

## Not reviewed / NOT_RUN by the reviewer

- Playwright specs `h` and `i`, typecheck, build and contract regeneration were not re-run. Their outcomes are taken
  from the evidence logs and reports.
- The provider suites `b`/`d` and the platform suites `c` were not re-run.
- Windows was not covered (ADR-0069 hold).

**Totals:** Blocker 0 · Major 2 (T7R2-01, T7R2-02) · Nit 5 (T7R2-03 to T7R2-07).
