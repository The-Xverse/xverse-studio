# Studio002 implementation allocation plan

Status: **plan only; no feature implementation or independent review claimed**. The authoritative architecture, numerical limits, capture/oracle semantics and cross-repository dependencies remain in [platform024 design](../../../xverse-platform/specs/024-rtl-verification-studio/design_draft.md). Its [exact file allowlist](../../../xverse-platform/specs/024-rtl-verification-studio/implementation-files.json) controls edits; the paths in this companion are a task-indexed projection, not an expanded permission.

## 1. Baseline and milestone integration

Start from Studio `00569aaef5bf5a52de5199cd6ffa947656af7989` paired with SDK `7e6f91e385f836f0f0e944b8c830aee930f5c771`. M0 is platform-owned: inventory instructions/locks, reconcile missing platform Spec Kit files, port only the enumerated70ca421 reference assets under024, qualify the package/no-listener direct apphost and preserve the022 collision history. Studio001 and T001–T100 are retained unchanged by this plan.

| Milestone | Studio allocation | Exit rule |
| --- | --- | --- |
| M0 | Consume platform-owned source, schema, package and direct-child qualification; record the actual Studio environment separately from the old proof environment. | Dependency evidence exists at the exact candidate; no Studio execution claim yet. |
| M1 | STV-T001–T006: actual authoring, enrollment, preparation, original owner, dual evidence and browser results. | Actual normal and expected-negative runs complete through Studio, with stop/readback and scoped review. The GUI is mandatory. |
| M2 | STV-T007–T010: bounded trace artifacts, normalized external import/comparison, frozen rerun, retained regressions and review handoff. | Canonical diagnostic/comparison cases have exact-pair evidence, preserving unknowns and historical facts. |
| M3a / M3b | Platform RV-T007 first reviews public GPIO/UART contracts, then the private target intake. | Public source inspection is NOT_RUN; M3b requires actual HAL/IP/Palladium facts/evidence. Each target needs a reviewed contract/allowlist. |

Use the existing Python3.13.13/uv0.12.17/Node24.22.1/Playwright1.64.1 pins as source witnesses and record actual resolutions in M0. Update pyproject/uv.lock/compatibility/PLATFORM_REVISION together only when consuming the exact assembled successor SDK. No unrelated dependency refresh is allocated.

## 2. Existing seams and native ownership

`api/app.py::create_app(..., installed_providers=...)` already passes registered integrations to `runs/service.py::Runs`; `providers/descriptors.py::validate_installed_binding` checks their shape. Add `providers/renode_verilator/` through this boundary. The callback shape, private installation/descriptor bounds and frozen admission checks are existing behavior, not a new generic dispatch design.

`prepare_backend_task(root)` returns the existing BackendTask and invokes a persistent owner retaining one public PublicExecutionService and original OwnedChild. Pure mapping produces actual EffectiveConfiguration from the exact reference resources and substitution grammar in canonical contracts/reference-xdl.md. Three compiled units have nine covered lifecycle phases; only CPU start acquires the child. Unsupported fields, provider/installation mutation, stale preflight or extra runtime targets fail before acquisition. Host permits remain backend-owned. Enrollment compares the bundle to an independently operator-selected host trust record; new clean M0/M2 build identities require distinct admitted entries and full runtime-closure verification. Preflight/start check both one active run and the cumulative128claim root cap; claim129 is refused without root replacement.

Use only the canonical qualified direct Renode apphost command/script. Do not run the standalone Python runner, Robot, a shell or compiler as a Studio child. The original pidfd/child handle supplies authority; a saved PID or process name does not. Cancellation, timeouts, missing capture, unknown cleanup and lost owner retain separate outcomes and block unsafe reuse. The fixed script reads actual mailbox and IP registers; no constants or behavioral model replace observations. It remains alive after capture until public stop triggers the owned cleanup marker. Premature exit is a failed lifecycle even when observed firmware facts remain available. processExitCode stays null with explicit unsupported-by-public-handle availability. Owner locks cover short state transitions, never blocking start/stop/observe; an owner Event enables cancellation polling at most50ms. Startup has one aggregate10second budget, cleanup5seconds with measured cooperative overrun behavior.

## 3. Profile, UI and existing API integration

New `blueprints/rtl_cosim.py` supplies ordinary XDL; XDLAdapter and ProfileRegistry register the identical platform schema. New `features/hardware/HardwareVerificationPanel.tsx` and HardwareResultsPanel.tsx attach through the named App/ResultsView/FrozenInputs hooks and admitted contracts. Preserve shared navigation, generic control logic, existing providers, source editing and layout independence.

The panel displays source/artifact digests, build receipt, fixed reference configuration, case selection and actionable enrollment diagnostics. Unsupported parameters are read-only with reasons. Use existing `POST /api/v1/projects/{projectId}/preflights`, `POST /api/v1/runs`, run commands, operations, events/resync and frozen inputs. Do not create a second start/preflight endpoint.

The planned typed routes are the canonical hardware-result/artifact routes and M2 hardware-evidence/hardware-comparison routes. Reuse authentication, CSRF/origin/host checks, Problem diagnostics, Store.idempotent and bounded strict models. Use `scripts/generate_contracts.py` for packages/contracts/openapi.json and api.ts; keep client types aligned rather than hand-editing generated output.

## 4. Two evidence sources and truthful results

Maestro keeps its existing lifecycle root. The provider creates a fresh `<runId>.hardware.argus` through public EvidenceStore with the same run/compiled-plan identity, distinct `lc-<h>` / `hw-<h>` source IDs and roles `lifecycle` / `hardware-verification`; h is the first32 lowercase SHA-256 hex characters of UTF8 runId, within the128character grammar. The root and IDs are host-selected, never imported paths. The provider's platform_evidence_binding continues to bind Maestro for the existing PlatformViews; hardware-result is a separate typed projection.

Hardware EvidenceRun indexes settled capture, immutable provenance/build/source receipts and optional trace files via record_artifact, then closes under the canonical completeness policy. Hardware reader uses public EvidenceStore/EvidenceReader and manifest artifact identity. It does not import private _Run.evidence, reopen a lifecycle writer, pass raw arbitrary captures to the browser or reinterpret APB as native X-COM messages.

Show firmwareVerdict, caseAssessment, execution/child state, explicitly unavailable exit code, cleanup and each source's recorded/assessed integrity independently. The negative IRQ case is a case PASS only for the full canonical expected failure signature; firmware FAIL remains visible. Keep mailboxResult and ipResult separate, because the negative mailbox retains the earlier polling result. Missing/malformed/late-inconsistent evidence cannot produce a global PASS.

Requested virtual durations, any actual source-clock samples, host acquisition time and RTL edge counters remain distinct. Requested duration is not observed time. Use decimal-string ticks in HTTP where required to avoid JavaScript precision loss. Do not infer a cross-domain mapping or simulation speed from UI timing.

## 5. M2 readback, traces and external evidence

M1 is trace-off. M2's HardwareArtifactsPanel shows bounded opt-in VCD identity/coverage and a safe attachment download, not a waveform editor. Manifest-bound opaque artifact IDs, fixed media types and hash/size checks protect reads; no path traversal, executable preview or external tool launch. Optional trace truncation stays partial even when functional capture completes.

`hardware_verification/{exchange,comparison}.py` and HardwareComparisonPanel add the explicit normalized external format and functional-only comparison from the canonical contract. Preserve original raw bytes/hash, normalizer description and producer assertions; label imported user-normalized evidence. Imports have one canonical case and exactly after-run/after-settle records, with explicit firmwareVerdict. Unknown verdict, missing/incomplete observations or invalid integrity are indeterminate; verified identity/configuration mismatch is incompatible. Equal negative signatures agree while firmware FAIL remains visible; renamed/multi-case imports are rejected. Keep generic reference/numeric comparison admission unchanged. Synthetic test reports prove parser/comparator behavior only.

Existing Store records hold versioned hardwareEvidenceImport and hardwareComparison entries; no second run database or new SQL tables. Include owned roots/records in named retention/recovery inventories. Retained evidence must work without execution tools; a fresh rerun needs a new ID, current admission/permit and original new child handle. Rollback disables enrollment while preserving completed evidence and unresolved ownership fences.

## 6. Change discipline, review and holds

Serialize shared file ownership shown in implementation-files.json. STV-T001/005/007/008 share hardware panel/result hooks where allocated; STV-T006/007/008 share typed models/readers, API/client/generated contracts; STV-T004/009 share owner/execution. Parallel work is permitted only after dependencies and with disjoint active writes. A file outside the allowlist requires a recorded canonical amendment before implementation.

Use the exact node/file selectors and exclusions in canonical contracts/linux-regression-selection.md and its JSON ledger, plus actual new browser/native cases. Do not blanket-run Windows-specific policy/ABI tests while ADR-0069 is active. New code does not inherit Studio001 acceptance; touched Autoverse behavior needs its scoped authorized regression evidence, and absent live environments remain NOT_RUN.

Use Sol/high for bounded file-scoped implementation, Astra/high for lifecycle/evidence/source reconciliation and review, and Terra for browser interaction review after functional evidence exists. These are recommendations, not claimed model switches or cost measurements. A separate read-only reviewer records findings before repairs; each repair produces a successor candidate and repeated affected checks. The current companion was authored, not independently reviewed.

## 7. Author consistency disposition

The project-scoped preflight route and exact mailboxResult/ipResult comparison names are now reconciled in the canonical successor. `traceability.json.author_findings` retains both notes as author-resolved, pending the separate EGM disposition. This consistency refresh is neither independent review nor runtime proof. Final document hashes must be rebound after all canonical author changes finish.


Control timing follows the existing asynchronous signed-command channel: the5second cooperative stop budget starts at verified provider receipt/terminal-intent selection, not HTTP acceptance. Late delivery after normal completion settles through existing RUN_TERMINAL_BEFORE_COMMAND reconciliation. See the canonical runtime contract for the exact race and command-result rules.

## Enrollment and immutable import projection

The pre-run path is fixed by [enrollment-authoring.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/enrollment-authoring.md) and [enrollment.schema.json](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/enrollment.schema.json): existing provider/capabilities descriptors expose the bounded enrolled-build inventory, while the new read-only provider enrollment artifact GET returns only original build-receipt/source-provenance bytes. STV-T002 owns that reader/API and generated-client foundation before STV-T006 runtime evidence; no run, permit or evidence-store dependency is introduced. The static project begins with unresolved artifact tokens. Apply enrolled build previews typed source changes, then uses existing document PUT for Deployment followed by Scenario with the returned revision/ETag. Saves are per-document, not a transaction. Mixed identities, stale sets, failed/ambiguous second saves and concurrent edits keep readiness closed until explicit reload/reconciliation; existing source drafts and untouched documents are preserved.

The closed import contract is [import-result.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/import-result.md) with [import-result.schema.json](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/import-result.schema.json). POST/detail return immutable record plus freshly checked current integrity; the private storage wrapper is not a public response. Idempotency stores only the original record reference. An identical retry keeps that record but rechecks current bytes after lookup, so changed/missing sources remain visible without rewriting the original. Comparison consumes this qualified view under [comparison-result.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/comparison-result.md), not a flat cached import result.

The author [Argus protocol check](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/argus-protocol-probe.md) establishes only public annotation/storage behavior for synthetic nonexecutable fixtures. Corrected envelopes omit causation_id and use correlation_id=None. It is not provider, firmware, Studio or hardware-result proof and does not close RV-AC12, which remains NOT_RUN.

## Exact qualification binding

The exact verificationReceiptDigest is defined in [verification-receipt.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/verification-receipt.md): canonical bytes of the complete embedded build-receipt.json.verification object, compared to independent host trust. RV-T004 produces native qualify proof before M1; STV-T002 validates the selected clean source/build/tool/artifact/trace identities and original direct-capture witnesses. No extra package member, implicit latest receipt, stale legacy proof or Studio-runtime prerequisite is introduced. The example/schema checks are not executed qualification or acceptance.
