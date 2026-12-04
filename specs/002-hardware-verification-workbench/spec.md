# Studio002 scope and requirement allocation

Status: **planned**. Canonical shared specification: [platform024 design, §4](../../../xverse-platform/specs/024-rtl-verification-studio/design_draft.md#4-requirements-and-acceptance-allocation). This companion defines Studio responsibilities and evidence contributions; it creates no competing RV-FR requirements or independent M0 architecture.

## User workflow

The engineer selects the M55 + RTL reference, inspects the enrolled firmware/model/build identities and fixed bus/memory/IRQ contract, preflights actual host capability, and starts through the existing Studio controls. Results distinguish expected outcome, firmware verdict, case assessment, lifecycle, cleanup and original evidence integrity. The expected disconnected-IRQ case must keep firmware FAIL visible while showing that the test detected the intended failure. Frozen inputs and retained evidence remain readable after reload and when execution tools are absent.

Studio is mandatory in the first functional milestone, M1. Its positive claim requires an actual browser/backend/provider/native-process/evidence journey; no static panel, behavioral surrogate, old standalone receipt or screenshot can substitute. M0's direct-process recipe must be qualified first. M2 adds explicitly bounded diagnostics and comparison; M3a admits public GPIO/UART first; M3b alone admits the user's real target.

## Allocation to canonical requirements

IDs and acceptance definitions remain owned by platform024. Empty Studio ownership below identifies an upstream or future target dependency, not an omitted requirement.

| Canonical requirement | Studio implementation tasks | Canonical verification |
| --- | --- | --- |
| RV-FR-001 | Platform-owned dependency / future target | RV-AC01 |
| RV-FR-002 | STV-T001 | RV-AC02, RV-AC03 |
| RV-FR-003 | STV-T002 | RV-AC04, RV-AC05 |
| RV-FR-004 | STV-T003, STV-T004 | RV-AC06 |
| RV-FR-005 | STV-T003 | RV-AC03, RV-AC07 |
| RV-FR-006 | STV-T001, STV-T005 | RV-AC08 |
| RV-FR-007 | STV-T002, STV-T003 | RV-AC05, RV-AC09 |
| RV-FR-008 | STV-T004 | RV-AC10, RV-AC11 |
| RV-FR-009 | STV-T006 | RV-AC12, RV-AC13 |
| RV-FR-010 | STV-T006, STV-T005 | RV-AC06, RV-AC08, RV-AC14 |
| RV-FR-011 | STV-T006, STV-T008 | RV-AC15 |
| RV-FR-012 | STV-T007 | RV-AC16, RV-AC17 |
| RV-FR-013 | STV-T006, STV-T009 | RV-AC18 |
| RV-FR-014 | STV-T008 | RV-AC19, RV-AC20 |
| RV-FR-015 | STV-T008 | RV-AC21 |
| RV-FR-016 | STV-T010 | RV-AC22 |
| RV-FR-017 | STV-T002, STV-T007, STV-T008 | RV-AC04, RV-AC17, RV-AC20 |
| RV-FR-018 | STV-T010 | RV-AC23 |
| RV-FR-019 | Platform-owned dependency / future target | RV-AC24 |

## Preserved boundaries

- Authoritative XDL remains the only executable model. Use the exact canonical reference resource bundle, including experiment and RTL Profiles, and ordinary five resource kinds; no IP resource or second configuration language.
- The first contract is `m55-apb3-reference-v1` under provider `renode.verilator`. It is a bounded reference, not arbitrary ELF/RTL admission or Palladium parity.
- Builds remain an explicit fixed native reference recipe. Studio selects and verifies immutable outputs against an independently host-selected trust record; self-consistent bundle metadata cannot admit successor executable hashes; it adds no browser build server, compiler flags, arbitrary commands, path-based execution endpoint or debugger exposure.
- Use the current installed-provider seam and original public Maestro owner. Start/stop/cancel are the admitted controls. Capture publication keeps the child alive until public stop; premature exit is failure. The selected public handle exposes child state but no exit code. Startup shares10seconds, cancellation wakes cooperatively within50ms and cleanup uses5seconds; overruns remain failure/unknown. Browser liveness does not govern process or simulation time.
- Maestro lifecycle and provider hardware evidence use separate public Argus roots/source roles with matching run/plan identities. Preserve input-semantic identity separately and retain original immutable provenance/build/source receipts for tool-free historical reading. Do not fabricate native X-COM communication for APB or access a private lifecycle writer.
- `requestedVirtualTimeNs` reports a requested RunFor duration, not a sampled simulator clock. Show mailboxResult separately from ipResult. Unknown timing mappings and incomplete traces remain explicit.
- External evidence is imported as original bytes plus a strict user-normalized report. File integrity does not prove its producer or the normalizer's semantic accuracy. One canonical case with two phases is admitted per import; compare firmwareVerdict, not expected-negative caseAssessment. Live user Palladium comparison remains future M3b evidence.

## Out of implementation scope

Windows work is frozen, including portable policy tests; existing Windows obligations remain open. No physical hardware/FPGA service, full SoC timing, arbitrary bus/DMA, M55 feature coverage, waveform editor, reverse execution, checkpointing, cloud scheduler, full vendor-log parser or universal Palladium replacement is admitted by this companion. The actual HAL/IP, bus/map/IRQ/ISA features and selected Palladium output must be supplied and reviewed for M3b, after M3a public-IP admission.

The service root has a cumulative128claim limit, including completed runs. Readiness and start expose remaining capacity/refuse claim129 independently of the one-active-run limit; restart and root rotation do not evade the bound.

## Traceability and current maturity

All local tasks are not_started; every acceptance case is NOT_RUN. Public REF-002 IDs XVE-SYS-0159–0178 remain allocated to UI/SDK, with statement applicability and satisfaction needs_clarification while normative source text is unavailable. The broader024 allocation register stays canonical. No requirement is marked implemented from this plan, source inspection or the prior standalone reference.


Control receipt is asynchronous: the5second cooperative stop budget starts at the provider's verified receipt/terminal-intent selection; HTTP acceptance alone has no cancellation priority over undelivered completion. The canonical contract fixes late-operation reconciliation and independent clock measurements.

## Enrollment and immutable import projection

The pre-run path is fixed by [enrollment-authoring.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/enrollment-authoring.md) and [enrollment.schema.json](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/enrollment.schema.json): existing provider/capabilities descriptors expose the bounded enrolled-build inventory, while the new read-only provider enrollment artifact GET returns only original build-receipt/source-provenance bytes. STV-T002 owns that reader/API and generated-client foundation before STV-T006 runtime evidence; no run, permit or evidence-store dependency is introduced. The static project begins with unresolved artifact tokens. Apply enrolled build previews typed source changes, then uses existing document PUT for Deployment followed by Scenario with the returned revision/ETag. Saves are per-document, not a transaction. Mixed identities, stale sets, failed/ambiguous second saves and concurrent edits keep readiness closed until explicit reload/reconciliation; existing source drafts and untouched documents are preserved.

The closed import contract is [import-result.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/import-result.md) with [import-result.schema.json](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/import-result.schema.json). POST/detail return immutable record plus freshly checked current integrity; the private storage wrapper is not a public response. Idempotency stores only the original record reference. An identical retry keeps that record but rechecks current bytes after lookup, so changed/missing sources remain visible without rewriting the original. Comparison consumes this qualified view under [comparison-result.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/comparison-result.md), not a flat cached import result.

The author [Argus protocol check](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/argus-protocol-probe.md) establishes only public annotation/storage behavior for synthetic nonexecutable fixtures. Corrected envelopes omit causation_id and use correlation_id=None. It is not provider, firmware, Studio or hardware-result proof and does not close RV-AC12, which remains NOT_RUN.

## Exact qualification binding

The exact verificationReceiptDigest is defined in [verification-receipt.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/verification-receipt.md): canonical bytes of the complete embedded build-receipt.json.verification object, compared to independent host trust. RV-T004 produces native qualify proof before M1; STV-T002 validates the selected clean source/build/tool/artifact/trace identities and original direct-capture witnesses. No extra package member, implicit latest receipt, stale legacy proof or Studio-runtime prerequisite is introduced. The example/schema checks are not executed qualification or acceptance.
