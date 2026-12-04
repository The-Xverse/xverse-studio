# STV-T007 evidence: safe hardware artifacts, trace coverage, backup and retention

Task-local evidence for Studio task STV-T007 (platform feature 024 / Studio feature 002, milestone M2).
**Status:** implemented and verified by the commands below. This bundle does not close an acceptance case
and does not imply user acceptance. The independent review has not run yet. The spec records
(`validation.md`, `review.md`, `tasks.md`, `traceability.json`) are intentionally unchanged.

## Candidate identity

| Item | Value |
| --- | --- |
| Studio branch | `feature/002-hardware-verification-workbench` |
| Base | `ed193be7bfc261cb9b9dd70bedd66e8786f447ed` |
| Verified revision | `0a00ba6614c1f945921229f518c95dfb7e07c31a` (clean tree before and after every command) |
| Code commits | `1c421098` (provider trace admission/retention), `e380a176` (download route, reader, UI, artifact tests), `0a00ba66` (retention/backup, retention tests) |
| Installed platform SDK pin | `ba3439a7fe110c818aa370f5477dd4f07aeae45c` (unchanged) |
| Trace bundle `m2r1-vcd` | qualification `20261128T153234Z-0c06d6f8`, manifest `sha256:c1857abb…62e97e2`, trust candidate `sha256:9e89d565…0eca8a` |
| Trace-off bundle `m2r1-none` | qualification `20261128T153039Z-82bbca34`, manifest `sha256:c399019f…bc66f3`, trust candidate `sha256:2c1f8fbf…5063f` |

No bundle was modified or deleted. `m0-final`, `m2-none` and `m2-vcd` were not touched. Each trust
candidate was copied into a test-private operator area before enrollment.

## What was implemented

1. **Admission of trace-capable bundles.** Both RV-T005 bundles enroll. The host advertises
   `traceFormats ["none","vcd"]` only when an enrolled build is `vcd`-qualified. Preparation admits only
   the exact closed `TRACE_VCD` object, and only for a `vcd` build. A `none` build still refuses with
   `TRACE_UNSUPPORTED`.
2. **Trace retention.** This runs after the original child is released. Studio reads only the final
   `trace-status.json` and `trace.vcd`, with no-follow bounded reads; `.tmp` files are never read.
   - It checks the closed native status, the `runId`/`captureNonce` binding, the file size and the VCD
     header (`1ns` timescale, all 20 `reference-public-v1` leaves).
   - Results are `verified`, `missing-status` or `integrity-invalid`.
   - Both files are indexed in the hardware Argus source. `trace-status` is counted in the 1.25 MiB
     metadata bound. `trace` is `text/vnd.xverse.vcd` with schema `VCD` and a separate 8 MiB cap.
   - Provenance `rtl.lastCycle`/`vcdTimescale` come only from a verified waveform.
3. **Typed result trace projection.** The states are `disabled`, `complete`, `partial` and `unavailable`
   (with a reason), derived from the retained originals only. Any disagreement downgrades the source
   integrity. Normal reference runs are honestly `partial / cycle-cap` with `lastCycle "110000"`
   (A-004).
4. **`GET /api/v1/runs/{runId}/hardware-artifacts/{artifactId}`.** The opaque ID resolves only through
   the immutable manifest and the closed annotations to one fixed member name. Before any byte is
   returned, the route requires:
   - valid current source integrity;
   - the fixed media type and schema per role;
   - the 8 MiB bound and a no-follow read;
   - the original size and SHA-256;
   - the fixed content type (a strict JSON object, or the VCD header).

   The response is an attachment with a fixed `Content-Type` and file name, `Content-Digest`,
   `no-store`, `nosniff` and a sandbox CSP. Error codes: 404 unknown or missing, 409 changed,
   integrity-invalid or type-spoofed, 413 over the bound, 422 malformed ID.
5. **UI.** `HardwareArtifactsPanel` sits inside the hardware result. It shows coverage, reason, the
   last captured edge, size against the cap, signal set, clock domain/origin/reset, timescale and that
   no time mapping is claimed. Downloads are explicit and keyboard-operable; the browser recomputes
   SHA-256 and size and discards any mismatch. There is no viewer, preview, new window or external
   tool.
6. **Preflight staging-path check (R5R2-03).** `resources.facts.stagingPath` records whether the path
   is symlink-free and portable. A `vcd` request is blocked with `TRACE_STAGING_PATH_UNSAFE` when it is
   not.
7. **Retention.** Both public Argus roots of a selected `renode.verilator` run are proved and
   fingerprinted (the plan goes stale on change) and are never deleted. The run is protected by:
   - an unresolved or unprovable provider claim;
   - an unsafe evidence path;
   - a stored `hardwareComparison` record naming the run.

   Removed runs report `providerEvidencePreserved`.
8. **Backup and restore.** These refuse a root, or a consistent backup, whose provider claim record
   holds a non-released or unprovable claim (`RECOVERY_EXECUTION_UNSETTLED`). Backups already copy all
   hardware roots, the service claims and the ledger byte-identically. A restored root keeps the claims
   and therefore the owner fence.

## Decisions

| ID | Decision | Rationale |
| --- | --- | --- |
| D1 | Host trace formats follow the enrolled qualified capability. `externalComparison` follows the existing closed relation (true with `[none,vcd]`). | enrollment-authoring.md §4: M2 formats "only after the required M2 qualification". The comparison routes remain STV-T008. |
| D2 | The native `1ns` timescale is recorded in provenance as the schema enum `1 ns`. | provenance.schema.json admits only `null` or `"1 ns"`. |
| D3 | Provenance `rtl.lastCycle` is the native `lastCycle` (last captured edge). `lastObservedCycle` stays in the retained status. | `lastCycle` is tied to the VCD timescale; there is no schema field for observed cycles. |
| D4 | Partial/cycle-cap is shown as measured. Trace facts never change lifecycle classification or the HAL capture. | A-004 and the contract's HAL-independence rule. |
| D5 | Retention never deletes provider-owned hardware sources. Restore keeps released claims, so the owner still requires public retirement. | Design §9: no deletion or rotation bypasses the 128-claim cap; historical facts survive. |
| D6 | Downloads require valid current source integrity for the whole hardware source, not only the requested file. | This is a conservative reading of "bounded verified attachment". Tampering with any member refuses all downloads until the bytes are restored. |
| D7 | The global security middleware uses `setdefault` for the CSP, so a route may set a stricter policy. | This lets the attachment carry `default-src 'none'; sandbox`. Every other response keeps the existing policy. |

## Deviations from `implementation-files.json` (STV-T007 allowlist)

| Path | Allowlisted to | Why STV-T007 changed it |
| --- | --- | --- |
| `providers/renode_verilator/enrollment.py` | STV-T002 | Host trace formats for trace-capable enrollments (D1). |
| `providers/renode_verilator/preparation.py` | STV-T003 | Admitting the closed VCD profile for `vcd` builds. |
| `providers/renode_verilator/adapter.py` | STV-T003 | Preflight staging-path check required of STV-T007 by contract note R5R2-03. |
| `providers/renode_verilator/execution.py` | STV-T004/T009 | Post-release trace status/waveform recheck and the runtime trace record. |
| `providers/renode_verilator/evidence.py` | STV-T006 | Indexing `trace`/`trace-status` and trace-derived provenance clocks. |
| `tests/e2e/hardware-artifacts.spec.ts` | not listed | No STV-T007 browser spec is allowlisted. The allowlisted `hardware-verification.spec.ts` belongs to STV-T005, so a separate file avoids touching STV-T005/T008 specs. |

All edits are additive and confined to trace, artifact or retention handling, following the A-003
precedent of per-file attribution. `models.py` and `hardware.css` were not changed.

## Commands and outcomes

Full argv, timestamps, exit status and sanitized log hashes are in `candidate-evidence-manifest.json`.

| ID | Command | Result |
| --- | --- | --- |
| a | pytest `tests/integration/test_hardware_artifacts.py tests/integration/test_hardware_retention.py` | exit 0: **68 passed** (fresh native runs of m2r1-vcd and m2r1-none) |
| b | pytest the five existing hardware provider/evidence files (default m0-final) | exit 0: **274 passed** |
| c0 | pytest the retention/backup/recovery/advanced API files, attempt 1 | **invalidated**: the shared disk hit ENOSPC; retained, superseded by c |
| c | the same nine files, attempt 2 | exit 1: **143 passed, 2 failed**; both failures are the pre-existing A-002 A2-E6 (`test_root_ownership.py::test_launcher_prepares_a_private_root_and_holds_it_before_application[False/True]`), not touched by STV-T007 |
| d | the same five files as b against m2r1-none | exit 0: **274 passed** |
| e | `npm run typecheck` | exit 0 |
| f | `npm run build` | exit 0 |
| g | `scripts/generate_contracts.py` then `git diff --exit-code -- packages/contracts` | exit 0 (byte-stable) |
| h | Playwright `hardware-artifacts.spec.ts` (real launcher, Chromium headless shell, m2r1-vcd) | exit 0: **3 passed** |
| i | Playwright `hardware-verification.spec.ts` (existing STV-T005, m0-final) | exit 0: **13 passed** |

Totals on the verified revision: 759 pytest passed, 2 failed (known, pre-existing), 0 skipped;
16 browser cases passed, 0 skipped.

**Native runs (actual Renode 1.17.0 + Verilator model):**

- a (m2r1-vcd): 5 runs (VCD positive, VCD IRQ-negative, trace-off, VCD user stop, and the retention
  fixture's VCD run). The symlinked-staging preflight and restored-root cases enroll for real but
  launch nothing.
- a (m2r1-none): 1 trace-off run.
- b and d: the existing M1 native cases.
- h: 3 runs.
- i: the existing native browser runs.

## Observed facts

- The VCD run returned trace `partial / cycle-cap`, `lastCycle "110000"`, `lastObservedCycle` above
  110000, 2,861,415 bytes. The seven HAL words equal the oracle in both cases, and firmware/case
  outcomes are unchanged.
- A user stop observed at `running` still had a closed, verified trace at the reference timing.
  Cancellation is recorded separately (`RTL_CANCELLED`).

## NOT_RUN and limitations

- Independent read-only review of STV-T007 and the record updates: orchestrator scope.
- **Native cancel-before-trace-close through Studio: NOT_RUN.** At the reference timing the fixed
  script closes the trace before a user stop takes effect. RV-T005 case `trace-cancel-before-close`
  covers it natively. In Studio it is covered by the component test of `_retain_trace` and by the
  synthetic reader tests.
- **Windows: NOT_RUN** (ADR-0069 hold).
- **Complete `trace` coverage: NOT_RUN natively.** It is not reachable with the accepted cycle cap
  (A-004); only parser and synthetic checks cover it.
- **The full linux-regression-selection is not run here.** It belongs to STV-T010.
- **The download recheck is integrity-based, not authenticity-based.** A consistent rewrite of the
  whole hardware Argus root through the public writer is detectable only through the provider's own
  runtime record (status/trace digests) kept in the Studio run record.
- **The UI does not show `lastObservedCycle` or link the capture/trace-status downloads.** The closed
  `HardwareResult` exposes no artifact IDs for them; they are downloadable through the route by their
  manifest-derived IDs.
- **`externalComparison` is `true` for `vcd` enrollments by the existing closed relation**, before the
  STV-T008 comparison routes are merged.
- **The shared build disk was at 100% during verification** because of concurrent agents. Attempt c0
  was lost to ENOSPC. Only finished pytest temporary directories and this task's own scratch probes were
  removed to recover space.

## Files

`candidate-evidence-manifest.json`, `commands/<id>.{stdout,stderr}.log` (sanitized, bounded),
`h.browser-report.json`, `i.browser-report.json` (sanitized Playwright JSON reports), `SHA256SUMS`.
