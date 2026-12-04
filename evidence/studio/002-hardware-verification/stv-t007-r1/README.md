# STV-T007 repair r1 evidence

This bundle is the successor verification for STV-T007 after the independent review
`stv-t007-review-round1.md`, which found 0 Blocker, 4 Major and 4 Nit. It supersedes `../stv-t007/`
(see `../stv-t007/SUPERSEDED.md`). It does not close an acceptance case and does not imply user
acceptance. The record files (`validation.md`, `review.md`, `tasks.md`, `traceability.json`) are
intentionally unchanged.

## Candidate identity

| Item | Value |
| --- | --- |
| Branch | `feature/002-hardware-verification-workbench` |
| Base head | `bf6a0b1a` (STV-T008 merged and repaired; STV-T009 and its repairs) |
| Verified revision | `436cc9b71ff0f6f31f424cdc5397496ee92610c7` (clean tree before and after every command) |
| Repair commits | `6fd6a51c` (T7-02, T7-05, T7-06, T7-08 tests), `436cc9b7` (T7-03, T7-07) |
| Platform SDK pin | `ba3439a7fe110c818aa370f5477dd4f07aeae45c` (unchanged) |
| Bundles | `m2r1-vcd` (`20261128T153234Z-0c06d6f8`) and `m2r1-none` (`20261128T153039Z-82bbca34`) are read only. `m0-final` is the default for the existing suites. No bundle was modified. |

## Finding dispositions

| ID | Severity | Disposition |
| --- | --- | --- |
| T7-01 | Major | Repaired by the orchestrator in `b077a208` (the 20 logs were force-added). **Verified:** a clean `git archive` of `bf6a0b1a` checks 24 of 24 `SHA256SUMS` entries OK. This bundle's logs are force-added in the same commit as its `SHA256SUMS`, and the archive check is repeated after the commit. |
| T7-02 | Major | `reader.evaluate_hardware_sources` is now the single current-integrity evaluation (manifest, annotations, capture, provenance, trace). The result and the artifact route both use it, and the route returns 409 `RTL_ARTIFACT_MISMATCH` whenever the result reports the hardware source as not valid. **Client side:** each download is bound to its opaque ID by recomputing the contract artifact ID from the downloaded SHA-256 (decision R1-D1). **Tests:** a consistent public-writer rewrite of the whole hardware root makes the result invalid and every member return 409; so does a changed recorded trace digest; a forged type-spoof root serves none of its members. |
| T7-03 | Major | The retention guard reads every retained `hardwareComparison` (at most 128) at `record.sources.native.runId` and `record.request.runId`. Unsupported versions, malformed records or disagreeing IDs protect the run (`HARDWARE_COMPARISON_UNRESOLVED`). **Tests:** a comparison created by the real STV-T008 import and comparison routes protects the run; synthetic unreadable wrappers fail closed. |
| T7-04 | Major | Recorded below. `implementation-files.json` is **not** edited; amendment A-006 will record these deviations after A-002's index update. |
| T7-05 | Nit | `app.DEFAULT_CSP` plus a closed `STRICTER_ROUTE_CSP = {ATTACHMENT_CSP}`. The middleware keeps only that allowlisted stricter policy and overwrites anything else. `ATTACHMENT_CSP` is now `default-src 'none'; frame-ancestors 'none'; sandbox`. **Tests:** the default policy holds on an API route, an error response and the SPA index; a reachable weaker route policy is overwritten. |
| T7-06 | Nit | A recorded verified trace (or a non-null `statusDigest`) without a retained status is now `integrity-invalid` and downgrades the source. An honest provider `missing-status` is unchanged. Test added. |
| T7-07 | Nit | `owner.parse_claim_record` is the one strict parser, used by `ClaimLedger`, the retention proofs and backup/restore. The dead `unresolved_provider_claims` was removed. **Tests:** duplicate released run IDs, and duplicate JSON keys, now protect the run and refuse backup. |
| T7-08 | Nit | **No code change needed:** Start re-evaluates current readiness. A FRESH NATIVE test introduces a staging link after a ready VCD preflight. Start returns 422 `ADMISSION_REJECTED` / `TRACE_STAGING_PATH_UNSAFE`; no run is created and nothing is staged. |

**Decision R1-D1.** The closed `HardwareResult` exposes no trace SHA-256, so the panel cannot pass one.
Instead the client recomputes `a-` + the first 32 hex of SHA-256 over `[runId, fixed member name,
downloaded sha256]` and requires it to equal the requested ID. That ID comes from the verified result.
This binds the bytes to the original digest for every row; rows with a known digest also compare it
directly.

## Paths outside the STV-T007 allowlist (T7-04)

| Path | Allowlisted to | Reason |
| --- | --- | --- |
| `services/studio-api/src/xverse_studio/providers/renode_verilator/enrollment.py` | STV-T002 | Host trace formats for `vcd`-qualified enrollments; no task owns M2 trace admission. |
| `services/studio-api/src/xverse_studio/providers/renode_verilator/preparation.py` | STV-T003 | Admits the exact closed `TRACE_VCD` profile, only for `vcd` builds. |
| `services/studio-api/src/xverse_studio/providers/renode_verilator/adapter.py` | STV-T003 | Staging-path preflight that contract note R5R2-03 assigns to STV-T007. |
| `services/studio-api/src/xverse_studio/providers/renode_verilator/execution.py` | STV-T004, STV-T009 | Post-release trace status/waveform recheck and the runtime trace record (runtime-and-evidence.md). |
| `services/studio-api/src/xverse_studio/providers/renode_verilator/evidence.py` | STV-T006 | Indexing `trace` and `trace-status` and trace-derived provenance clocks. |
| `services/studio-api/src/xverse_studio/providers/renode_verilator/owner.py` | STV-T004, STV-T009 | r1, T7-07: `parse_claim_record` extracted unchanged from `ClaimLedger._load`, so the single strict parser is the owner's own. |
| `tests/e2e/hardware-artifacts.spec.ts` | none | There is no STV-T007 browser spec on the allowlist. The allowlisted `hardware-verification.spec.ts` belongs to STV-T005. |

## Commands and outcomes

Argv, times, exit status and log hashes are in `candidate-evidence-manifest.json`.

| ID | Command | Result |
| --- | --- | --- |
| a | pytest `test_hardware_artifacts.py`, `test_hardware_retention.py` | exit 0: **79 passed** (FRESH NATIVE m2r1-vcd/m2r1-none) |
| b | pytest the five existing provider/evidence files (m0-final) | exit 0: **274 passed** |
| c | pytest the nine retention/backup/recovery/advanced API files | exit 1: **143 passed, 2 failed**, only the pre-existing A-002 A2-E6 `test_root_ownership` cases (untouched) |
| j | pytest the STV-T008 import/comparison files | exit 0: **81 passed** |
| d | b against m2r1-none | exit 0: **274 passed** |
| e | `npm run typecheck` | exit 0 |
| f | `npm run build` | exit 0 |
| g | contract regeneration plus `git diff --exit-code -- packages/contracts` | exit 0 (byte-stable) |
| h | Playwright `hardware-artifacts.spec.ts` (m2r1-vcd) | exit 0: **3 passed** |
| i | Playwright `hardware-verification.spec.ts` (STV-T005, m0-final) | exit 0: **13 passed** |

**Totals:** 851 pytest passed, 2 failed (known, pre-existing), 0 skipped; 16 browser cases passed,
0 skipped.

## NOT_RUN and limitations

Carried over unchanged from `../stv-t007/README.md`:
- native cancel-before-trace-close through Studio;
- natively complete trace coverage (prevented by the A-004 cycle cap);
- Windows (ADR-0069);
- the full linux-regression-selection (STV-T010).

Not yet run: the independent review of this successor (orchestrator scope).

**Limitation.** Downloads are refused for the whole hardware source whenever its current integrity is
not valid. A single tampered member therefore blocks every download until the original bytes are
restored. This is intended, under one shared decision.

## Files

`candidate-evidence-manifest.json`, `commands/<id>.{stdout,stderr}.log` (sanitized, bounded,
force-added despite the `*.log` ignore rule), `h.browser-report.json`, `i.browser-report.json`,
`SHA256SUMS`.
