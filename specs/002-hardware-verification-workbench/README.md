# Studio002 — Hardware verification workbench

**Status: authored implementation allocation; implementation not started; all acceptance NOT_RUN.** This is the Studio companion to platform024. The [canonical design](../../../xverse-platform/specs/024-rtl-verification-studio/design_draft.md) owns shared requirements, architecture, data contracts, milestone gates and target scope. This directory allocates Studio work without replacing Studio001 or duplicating canonical M0.

## Read in order

1. Existing [AGENTS.md](../../AGENTS.md), [constitution](../../.specify/memory/constitution.md), and [Studio001 provider contract](../001-industry-agnostic-studio/contracts/provider-contract.md). Preserve all001 requirements and T001–T100 histories.
2. Platform024 [design](../../../xverse-platform/specs/024-rtl-verification-studio/design_draft.md), [sources](../../../xverse-platform/specs/024-rtl-verification-studio/sources.md), [baseline inventory](../../../xverse-platform/specs/024-rtl-verification-studio/baseline-inventory.json), and [implementation allowlist](../../../xverse-platform/specs/024-rtl-verification-studio/implementation-files.json). Read its entire contracts directory and referenced resource/ledger files: exact XDL, independent host trust, runtime/capture/provenance, and exact Linux regressions. Read the handoff prompt and actual review status before implementation; the observed canonical convergence is recorded there with exact hashes.
3. This companion's [scope allocation](spec.md), [plan](plan.md), [tasks](tasks.md), [acceptance witnesses](acceptance.md), and [traceability](traceability.json).

## What this feature delivers

M1 must include the actual existing Studio browser, installed provider, public Maestro lifecycle, direct Renode process, real reference firmware/RTL, separate Argus sources, and visible results for both normal and expected disconnected-IRQ cases. Studio cannot be deferred to a later milestone. M2 adds bounded optional VCD metadata/download, inert user-normalized external evidence, qualified functional comparison, and frozen reruns. M3a separately admits public GPIO then UART from the pinned source annex, before M3b admits the user IP/HAL with actual private target inputs. Neither extends the M0–M2 reference allowlist implicitly.

The baseline pair is Studio `00569aaef5bf5a52de5199cd6ffa947656af7989` and platform SDK `7e6f91e385f836f0f0e944b8c830aee930f5c771`. They are selected candidates, not acceptance of this feature. The earlier standalone source70ca421 is provenance only and has not run through this Studio integration.

## Portable links and source identity

The package layout places repositories side by side as `xverse-platform/` and `xverse-studio/`. From this directory, `../../../xverse-platform/specs/024-rtl-verification-studio/` locates the canonical records. If local checkout names differ, resolve that repository-relative path against the platform checkout named in the package manifest; do not rewrite source IDs to host paths. The new024 design is carried by the plan/package revision. The SDK baseline hash identifies existing code and does not imply that newly authored024 documents existed at that old commit.

## Execution boundaries

Windows remains **FROZEN** under [ADR-0069](../../docs/architecture/ADR-0069-windows-work-hold.md); preserve its requirements and evidence without new implementation, tests, provisioning, packaging or gates. No portable Windows-policy suite is authorized here. Current runtime/Argus-reader availability is separately Linux-only.

The current request authorizes plan artifacts only. The canonical Codex handoff defines later M0–M2 implementation scope when submitted by the user. Real-IP execution, main acceptance/merge and publication retain their separate gates. A profile or imported project never grants execution authority.

Select002 explicitly for any optional Spec Kit helper; never regenerate001 through the existing default. `scripts/validate_spec_package.py` at the selected baseline hardcodes001 and is not a002 validator. Do not report its result as validation of this companion. Authored consistency checks are distinct from independent EGM review and from runtime acceptance.


## Enrollment and immutable import projection

The pre-run path is fixed by [enrollment-authoring.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/enrollment-authoring.md) and [enrollment.schema.json](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/enrollment.schema.json): existing provider/capabilities descriptors expose the bounded enrolled-build inventory, while the new read-only provider enrollment artifact GET returns only original build-receipt/source-provenance bytes. STV-T002 owns that reader/API and generated-client foundation before STV-T006 runtime evidence; no run, permit or evidence-store dependency is introduced. The static project begins with unresolved artifact tokens. Apply enrolled build previews typed source changes, then uses existing document PUT for Deployment followed by Scenario with the returned revision/ETag. Saves are per-document, not a transaction. Mixed identities, stale sets, failed/ambiguous second saves and concurrent edits keep readiness closed until explicit reload/reconciliation; existing source drafts and untouched documents are preserved.

The closed import contract is [import-result.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/import-result.md) with [import-result.schema.json](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/import-result.schema.json). POST/detail return immutable record plus freshly checked current integrity; the private storage wrapper is not a public response. Idempotency stores only the original record reference. An identical retry keeps that record but rechecks current bytes after lookup, so changed/missing sources remain visible without rewriting the original. Comparison consumes this qualified view under [comparison-result.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/comparison-result.md), not a flat cached import result.

The author [Argus protocol check](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/argus-protocol-probe.md) establishes only public annotation/storage behavior for synthetic nonexecutable fixtures. Corrected envelopes omit causation_id and use correlation_id=None. It is not provider, firmware, Studio or hardware-result proof and does not close RV-AC12, which remains NOT_RUN.

## Before implementation

The canonical EGM review is CONVERGED after two consecutive complete clean rounds on the same content set. Read egm/review-status.md and verify the plan/contract hashes against its final manifest, then proceed through M0 and M1–M2. Repeat affected review when the design changes. This is design readiness, not implemented capability, product acceptance or authorization for main merge/publication. All 24 acceptance cases remain NOT_RUN.

## Exact qualification binding

The exact verificationReceiptDigest is defined in [verification-receipt.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/verification-receipt.md): canonical bytes of the complete embedded build-receipt.json.verification object, compared to independent host trust. RV-T004 produces native qualify proof before M1; STV-T002 validates the selected clean source/build/tool/artifact/trace identities and original direct-capture witnesses. No extra package member, implicit latest receipt, stale legacy proof or Studio-runtime prerequisite is introduced. The example/schema checks are not executed qualification or acceptance.

## Mandatory post-cap contract reads

Read [installation-identity.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/installation-identity.md) and its installation-identity-examples.json; [qualification-identities.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/qualification-identities.md) and its qualification-identity-examples.json; and [build-receipt.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/build-receipt.md), build-receipt.schema.json and build-receipt-examples.json. Stable provider installation identity is distinct from the native qualification identity domain. The closed outer build receipt embeds the verified qualification proof and enforces its exact equalities. These contracts and the subsequent rtl-source-identity.md/examples and generated-script identity definition were included in the converged frozen target. Read the exact source composite, acyclic provenance and rendered-script manifest rules; raw file, fixed-template, stable-installation and dynamic-launch identities remain distinct. The scope remains 84 permitted production paths and 24 NOT_RUN cases, with Studio M1 mandatory, Windows frozen and no remote publication.
