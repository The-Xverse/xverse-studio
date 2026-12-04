# Studio002 tasks

Status 2026-11-30: the user accepted the exact M2 candidate on 2026-11-30 (RV-T006; Studio `43a69008` / code `18e26bcb`, platform `1eff30a17` / F `6b8c5367`; every item of the acceptance request, see `acceptance-decision.md`). STV-T010 review round 4 (0/1/5) was addressed records-only in r6; closure review round 5 (0/0/5) closed r6; nits T10R5-01..05 are carried as disclosed items. The accepted head is not merged into Studio `main`; it is preserved as the local branch `accepted/002-hardware-verification-workbench` (rationale in `acceptance-decision.md`). Where the 2026-11-29 status below says that no user acceptance has occurred, it is superseded.

Status 2026-11-29: STV-T001..T009 are implemented (states per task below and in validation.md); STV-T010 is implemented with task-local verification passed and its review closure pending (successors r2–r4; A-008 in r3; round-2 repairs in r4; A-002 S-R re-pin to F `6b8c5367` done in `18e26bcb`, and its §9 repeat passed under E1/E2 (item-3 run 2; run 1 void)); no acceptance case is closed and no user acceptance has occurred. The original planning sentence follows unchanged: All tasks are **not_started** and all checkboxes remain unchecked. Definitions/dependencies originate in [canonical §11](../../../xverse-platform/specs/024-rtl-verification-studio/design_draft.md#11-detailed-implementation-plan); this file allocates only Studio work. RV-T identifiers are external platform-owned prerequisites. Studio001/T001–T100 are not renumbered or closed.

The [canonical allowlist](../../../xverse-platform/specs/024-rtl-verification-studio/implementation-files.json) is authoritative. The file lists below are its exact Studio/task projection at authoring. `create` means planned future creation; no implementation file is created by this package. Shared paths require serialized ownership. Case references denote contributions; a component task does not close every shared case or milestone by itself.

## M1 — mandatory actual Studio workflow

### STV-T001 — Bind the reference profile and authoring panels

- [x] STV-T001 — implemented; task-local PARTIAL (existing-test fallout of the static blueprint pending a re-measured amendment) (2026-11-28; see validation.md); formerly planned; owner: Studio authoring owner; milestone: M1.

Depends on: RV-T003. Requirements: RV-FR-002, RV-FR-006. Completion witnesses: RV-AC02, RV-AC03.

Register the canonical platform schema and exact resource bundle/substitution grammar from contracts/reference-xdl.md as the ordinary XDL blueprint. The static blueprint retains unresolved artifact tokens. Present fixed reference configuration, host-enrolled inventory, pre-run receipt/provenance inspection and explicit Apply preview through the hardware panels; no synthetic hashes become executable defaults. Keep unsupported values read-only with an explanation, preserve unknown source content, and verify semantic equivalence with the public compiler. Update all SDK pin witnesses together only for the assembled successor required by the canonical profile.

Done means: Static authoring/source round-trip, layout identity, unknown-semantic refusals and generated profile locks have exact-candidate evidence. This task alone cannot close the live Studio acceptance case.

Allocated files:

- `services/studio-api/src/xverse_studio/blueprints/rtl_cosim.py` — create.
- `services/studio-api/src/xverse_studio/xdl/__init__.py` — modify.
- `services/studio-api/src/xverse_studio/xdl/examples.py` — modify.
- `services/studio-api/src/xverse_studio/profiles/__init__.py` — modify.
- `services/studio-api/pyproject.toml` — modify.
- `uv.lock` — modify.
- `config/platform-compatibility.json` — modify.
- `apps/studio-web/src/features/hardware/HardwareVerificationPanel.tsx` — create.
- `apps/studio-web/src/features/hardware/HardwareResultsPanel.tsx` — create.
- `apps/studio-web/src/features/hardware/hardware.css` — create.
- `apps/studio-web/src/app/App.tsx` — modify.
- `apps/studio-web/src/features/results/ResultsView.tsx` — modify.
- `apps/studio-web/src/features/results/FrozenInputs.tsx` — modify.

### STV-T002 — Enroll and verify the native reference installation

- [x] STV-T002 — implemented; task-local PASS (2026-11-28; see validation.md); formerly planned; owner: Studio provider owner; milestone: M1.

Depends on: RV-T004. Requirements: RV-FR-003, RV-FR-007, RV-FR-017. Completion witnesses: RV-AC04, RV-AC05, RV-AC09.

Add native launcher options --renode-root, --rtl-reference-bundle and --rtl-trust-record. The independent operator-selected trust record supplies exact approved clean-source/build/tool/artifact identities; the bundle cannot authorize itself. Verify the current package, executable/library closure, ELF/ISA, source/tool/artifact hashes and finite host limits, then atomically publish private immutable staging. Register through the existing installed-provider map. Expose the bounded enrolled-build descriptor inventory and original pre-run receipt/provenance GET using the closed enrollment contract and already planned model/reader/API/generated-client files. This foundation precedes STV-T006 and depends on no run or evidence store. Validate the exact embedded verification object/canonical digest against independent host trust, including current source/build/artifact/trace identities and original direct witnesses; enrollment does not rerun qualification or adopt legacy result.json. Missing or changed enrollment remains unavailable without disabling authoring.

Done means: Actual reference bundle admission and wrong/missing/truncated/linked/mutated dependency refusals pass without executing imported metadata. No build or arbitrary path endpoint is added.

Allocated files:

- `services/studio-api/src/xverse_studio/providers/renode_verilator/__init__.py` — create.
- `services/studio-api/src/xverse_studio/providers/renode_verilator/installation.py` — create.
- `services/studio-api/src/xverse_studio/providers/renode_verilator/enrollment.py` — create.
- `services/studio-api/src/xverse_studio/host/launcher.py` — modify.
- `services/studio-api/src/xverse_studio/hardware_verification/__init__.py` — create.
- `services/studio-api/src/xverse_studio/hardware_verification/models.py` — create.
- `services/studio-api/src/xverse_studio/hardware_verification/reader.py` — create.
- `services/studio-api/src/xverse_studio/api/hardware_verification.py` — create.
- `services/studio-api/src/xverse_studio/api/app.py` — modify.
- `packages/contracts/openapi.json` — modify.
- `packages/contracts/api.ts` — modify.
- `apps/studio-web/src/api/types.ts` — modify.
- `apps/studio-web/src/api/client.ts` — modify.
- `tests/contract/test_renode_verilator_admission.py` — create.
- `tests/contract/test_renode_verilator_preparation.py` — create.
- `tests/integration/test_hardware_verification_evidence.py` — create.

### STV-T003 — Map frozen XDL into public Maestro preparation

- [x] STV-T003 — implemented; task-local PASS (2026-11-28; see validation.md); formerly planned; owner: Studio provider owner; milestone: M1.

Depends on: STV-T002. Requirements: RV-FR-004, RV-FR-005, RV-FR-007. Completion witnesses: RV-AC03, RV-AC05, RV-AC09.

Implement RenodeVerilatorProvider descriptor/readiness and exact effective-configuration mapping. Use CanonicalSubmission, InspectionHost, SchemaPin, prepare_execution and plan_lifecycle; issue host-bound permits only after authenticated current admission. Enforce the reference-only contract, nine lifecycle phases for three compiled units with CPU as sole native owner, one active run, cumulative128claims per root, existing preflight TTL, idempotency and immutable source/installation identities. Refuse claim129 without deleting or rotating claims.

Done means: Pure preparation and negative admission exercise every accepted executable field; stale, unsupported or changed inputs cause zero launch. Generic Runs dispatch is reused without an industry-specific branch.

Allocated files:

- `services/studio-api/src/xverse_studio/providers/renode_verilator/adapter.py` — create.
- `services/studio-api/src/xverse_studio/providers/renode_verilator/preparation.py` — create.
- `tests/contract/test_renode_verilator_admission.py` — create.
- `tests/contract/test_renode_verilator_preparation.py` — create.

### STV-T004 — Own the direct native process and capture lifecycle

- [x] STV-T004 — implemented; task-local PASS with native Renode runs (d2f11311) (2026-11-28; see validation.md); formerly planned; owner: Studio provider owner; milestone: M1.

Depends on: STV-T003. Requirements: RV-FR-004, RV-FR-008. Completion witnesses: RV-AC06, RV-AC10, RV-AC11.

Return the existing BackendTask and retain one persistent PublicExecutionService with original OwnedChild handles. Run only the qualified direct Renode apphost and installed no-listener script. Capture actual memory/IP reads into the bounded atomic file, then keep the child waiting until public stop/cleanup; premature exit is failure with raw capture preserved. Observe readiness independently of firmware outcome. Expose childState but processExitCode:null with unsupported-by-public-handle availability. Use one aggregate10second startup budget, short state locks, owner cancellation Event polling at most50ms and5second cooperative cleanup; report overrun/unknown and fence uncertainty.

Done means: Actual direct-process positive and expected-negative captures, startup/timeout/cancel, lost acknowledgement, absent pidfd/owner and unknown-cleanup cases are recorded. No Robot, runner, shell, compiler, process-group shortcut or invented memory value substitutes for the direct child.

Allocated files:

- `services/studio-api/src/xverse_studio/providers/renode_verilator/owner.py` — create.
- `services/studio-api/src/xverse_studio/providers/renode_verilator/execution.py` — create.
- `tests/contract/test_renode_verilator_owner.py` — create.
- `tests/integration/test_renode_verilator_execution.py` — create.

### STV-T006 — Write and read typed hardware evidence

- [x] STV-T006 — implemented; task-local PASS with fresh native runs (2026-11-28; see validation.md); formerly planned; owner: Evidence owner; milestone: M1.

Depends on: STV-T003. Live verification additionally depends on STV-T004. Requirements: RV-FR-009, RV-FR-010, RV-FR-011, RV-FR-013. Completion witnesses: RV-AC12, RV-AC13, RV-AC14, RV-AC15.

Create a separate provider-owned public Argus root <runId>.hardware.argus with the same run/plan and distinct source role from Maestro. Retain immutable provenance.json plus original portable build/source receipts and their hashes. Implement the exact closed result/capture-wrapper/annotation contracts, immutable reader and hardware-result API, including provenance and declared/observed clocks. Preserve inputSemanticDigest separately, current recorded/assessed integrity, missing/invalid capture and requestedVirtualTimeNs as requested duration only. Historical reading must not require installed simulator tools.

Done means: Actual dual-source and adverse reader/reducer tests prove original identities, no private writer access, faithful negative outcomes and absent clock mappings. Production result types and generated contracts agree. Live verification waits for STV-T004.

Allocated files:

- `services/studio-api/src/xverse_studio/providers/renode_verilator/evidence.py` — create.
- `services/studio-api/src/xverse_studio/hardware_verification/__init__.py` — create.
- `services/studio-api/src/xverse_studio/hardware_verification/models.py` — create.
- `services/studio-api/src/xverse_studio/hardware_verification/reader.py` — create.
- `services/studio-api/src/xverse_studio/api/hardware_verification.py` — create.
- `services/studio-api/src/xverse_studio/api/app.py` — modify.
- `packages/contracts/openapi.json` — modify.
- `packages/contracts/api.ts` — modify.
- `apps/studio-web/src/api/types.ts` — modify.
- `apps/studio-web/src/api/client.ts` — modify.
- `tests/integration/test_hardware_verification_evidence.py` — create.

### STV-T005 — Complete the actual Studio M1 workflow

- [x] STV-T005 — implemented; task-local PARTIAL (completed live resync during an active run NOT_RUN) (2026-11-28; see validation.md); formerly planned; owner: Studio UI owner; milestone: M1.

Depends on: STV-T001, STV-T004, STV-T006. Requirements: RV-FR-006, RV-FR-010. Completion witnesses: RV-AC08, RV-AC14.

Connect the hardware panels to existing preflight/run/command/events/resync and frozen-input flows plus the typed hardware-result reader. Show expected outcome, firmware verdict, case assessment, execution, cleanup and each evidence source independently. Show mailboxResult and ipResult separately. Apply typed source through existing document PUT: Deployment then Scenario, chaining returned revisions, preserving drafts/untouched documents and generation guards. A partial, ambiguous, stale or conflicting save requires reload/reconciliation and cannot claim atomic success. Verify first project and normal/disconnected-IRQ cases in the actual browser, including keyboard controls, reconnect and retained readback.

Done means: RV-AC08 has real browser-to-backend-to-Maestro-to-Renode/RTL-to-Argus-to-browser evidence on one exact pair. Static UI, screenshots or the earlier standalone proof cannot complete this task or M1.

Allocated files:

- `apps/studio-web/src/features/hardware/HardwareVerificationPanel.tsx` — create.
- `apps/studio-web/src/features/hardware/HardwareResultsPanel.tsx` — create.
- `apps/studio-web/src/features/hardware/hardware.css` — create.
- `apps/studio-web/src/app/App.tsx` — modify.
- `apps/studio-web/src/features/results/ResultsView.tsx` — modify.
- `apps/studio-web/src/features/results/FrozenInputs.tsx` — modify.
- `tests/e2e/hardware-verification.spec.ts` — create.

## M2 — diagnostics, comparison and handoff

### STV-T007 — Expose bounded trace artifacts and retention

- [x] STV-T007 — implemented; task-local PASS (repairs r1–r4 after review rounds 1–4; round 5 0/0/3; nit T7R5-01 repaired in `a0dcd109`; STV-T010 re-verified artifacts 4/4 in the browser and the full suite) (2026-11-29; see validation.md); formerly planned; owner: Evidence/UI owner; milestone: M2.

Depends on: RV-T005, M1 checkpoint. Requirements: RV-FR-012, RV-FR-017. Completion witnesses: RV-AC17, RV-AC18.

Expose admitted VCD metadata, fixed trace-control/status protocol, local cycle/reset origin, coverage and safe attachment download. Resolve opaque artifact IDs through the immutable manifest, recheck bytes and enforce the canonical limits. Include new owned roots and records in backup/restore/retention while preserving active/unresolved ownership. Do not add a waveform editor, executable preview or external tool launch.

Done means: Real trace metadata plus traversal/link/type/size/hash failures, retained readback, backup/restore and retention boundaries pass. Trace-off remains the default; partial trace coverage remains explicit.

Allocated files:

- `services/studio-api/src/xverse_studio/hardware_verification/models.py` — create.
- `services/studio-api/src/xverse_studio/hardware_verification/reader.py` — create.
- `services/studio-api/src/xverse_studio/api/hardware_verification.py` — create.
- `services/studio-api/src/xverse_studio/api/app.py` — modify.
- `packages/contracts/openapi.json` — modify.
- `packages/contracts/api.ts` — modify.
- `apps/studio-web/src/api/types.ts` — modify.
- `apps/studio-web/src/api/client.ts` — modify.
- `apps/studio-web/src/features/hardware/HardwareResultsPanel.tsx` — create.
- `apps/studio-web/src/features/hardware/HardwareArtifactsPanel.tsx` — create.
- `services/studio-api/src/xverse_studio/retention/service.py` — modify.
- `services/studio-api/src/xverse_studio/retention/files.py` — modify.
- `services/studio-api/src/xverse_studio/host/recovery.py` — modify.
- `tests/integration/test_hardware_artifacts.py` — create.
- `tests/integration/test_hardware_retention.py` — create.

### STV-T008 — Import normalized external evidence and compare functionally

- [x] STV-T008 — implemented; task-local PASS with labeled synthetic external evidence (repair r1; review round 2 0/0/4, nits T8R2-01..04 open); real Palladium comparison NOT_RUN (M3b) (2026-11-29; see validation.md); formerly planned; owner: Evidence/UI owner; milestone: M2.

Depends on: M1 checkpoint. Requirements: RV-FR-011, RV-FR-014, RV-FR-015, RV-FR-017. Completion witnesses: RV-AC19, RV-AC20, RV-AC21.

Add strict inert external report/original-byte import and typed functional comparison using existing Store/idempotency/authentication conventions. Label user-normalized provenance, preserve original hashes and unknowns, and compare only the exact fields and identity conditions frozen in the canonical comparison contract. Admit one canonical case with exactly two phase records per import; compare firmwareVerdict separately from derived caseAssessment. Unknown verdict is indeterminate; equal negative signatures preserve firmware failure, and renamed/multi-case reports reject. Use closed HardwareImportView: immutable record plus fresh current integrity, with private storage excluded. Identical retries retain the record reference and recheck originals after idempotency lookup; never cache current as the durable result. Keep generic numeric comparison admission intact.

Done means: Clearly labeled synthetic fixtures exercise equal/different/incompatible/indeterminate outcomes, corruption, unsupported schemas, limits and no execution on import. Actual user Palladium comparison remains NOT_RUN until M3b inputs and reviewed normalization exist.

Allocated files:

- `services/studio-api/src/xverse_studio/hardware_verification/models.py` — create.
- `services/studio-api/src/xverse_studio/hardware_verification/reader.py` — create.
- `services/studio-api/src/xverse_studio/api/hardware_verification.py` — create.
- `services/studio-api/src/xverse_studio/api/app.py` — modify.
- `packages/contracts/openapi.json` — modify.
- `packages/contracts/api.ts` — modify.
- `apps/studio-web/src/api/types.ts` — modify.
- `apps/studio-web/src/api/client.ts` — modify.
- `apps/studio-web/src/features/hardware/HardwareResultsPanel.tsx` — create.
- `services/studio-api/src/xverse_studio/hardware_verification/exchange.py` — create.
- `services/studio-api/src/xverse_studio/hardware_verification/comparison.py` — create.
- `apps/studio-web/src/features/hardware/HardwareComparisonPanel.tsx` — create.
- `apps/studio-web/src/features/comparison/ComparisonWorkspace.tsx` — modify.
- `tests/integration/test_hardware_external_import.py` — create.
- `tests/integration/test_hardware_comparison.py` — create.
- `tests/e2e/hardware-comparison.spec.ts` — create.

### STV-T009 — Admit frozen reruns without replaying ownership

- [x] STV-T009 — implemented; task-local PASS (repair r2 after review round 2 0/0/4; T9R2-04 repaired in `a0dcd109`; separate review of repair r2 and `a0dcd109` pending) (2026-11-29; see validation.md); formerly planned; owner: Studio provider owner; milestone: M2.

Depends on: M1 checkpoint. Requirements: RV-FR-013. Completion witnesses: RV-AC18.

Enable frozen rerun only after the original snapshot/artifact identities are verified against fresh current enrollment. Allocate a new run, permit and original child handle; preserve old evidence. Reconnect, idempotency retries and backend restart cannot replay an uncertain start. Keep retained evidence playback read-only even with tools absent.

Done means: Original retained reads have no effects; fresh rerun identities and stale/missing artifact, lost-acknowledgement and restart fences are verified through the public APIs.

Allocated files:

- `services/studio-api/src/xverse_studio/providers/renode_verilator/owner.py` — create.
- `services/studio-api/src/xverse_studio/providers/renode_verilator/execution.py` — create.
- `tests/integration/test_hardware_rerun.py` — create.

### STV-T010 — Retain regressions, exact-pair evidence and review disposition

- [x] STV-T010 — implemented; verification task-local PASS pending closure of its review (round 1 0/1/7 repaired in successor r2 `026f1f68`; A-008 in successor r3 `ed78dd1f`; review round 2 (0/1/3) repaired in r4 `81a03184`; A-002 §9 item 3 passed on r1 `831282f8` under A-002 erratum E1, pending user acceptance) (2026-11-29; see validation.md, `evidence/studio/002-hardware-verification/stv-t010-r4/`; r0–r3 bundles superseded). Later on 2026-11-29: A-002 S-R re-pin to F `6b8c5367` (`18e26bcb`); §9 repeat on the final pair passed under E1/E2 (`a002-s-r/`); RV-AC22 exact-pair browser clause run (`rv-ac22-browser/`); closure review round 3 (0/1/5) repaired in successor r5 (fresh base classification `rv-ac22-base/`, E2a, `acceptance-request.md` draft); formerly planned; owner: Review/QA owner; milestone: M2. 2026-11-30: review round 4 (0/1/5) addressed records-only in r6; closure review round 5 (0/0/5) closed r6 (nits T10R5-01..05 carried); the exact candidate was accepted by the user (RV-T006, `acceptance-decision.md`).

Depends on: STV-T007, STV-T008, STV-T009. Requirements: RV-FR-016, RV-FR-018. Completion witnesses: RV-AC22, RV-AC23.

Run the exact existing Linux node/file selection and exclusions in canonical contracts/linux-regression-selection.md and its JSON ledger; do not execute frozen Windows-policy functions or use the earlier whole-file inventory unfiltered. Record actual browser/native candidate evidence, source/configuration identity, limitations, original findings, repairs and affected re-verification. Cross-reference additive002 in001 only as allowed, preserving every old ID/status/history. Supply the Studio portion of RV-T006's acceptance handoff.

Done means: The exact pair has the required scoped regression and review records. Unavailable live environments remain NOT_RUN. No author self-acceptance, automatic main merge or publication occurs.

Allocated files:

- `specs/001-industry-agnostic-studio/tasks.md` — modify.
- `specs/001-industry-agnostic-studio/traceability.json` — modify.

## Completion records

Retain exact Studio/platform source SHAs, dirty-state/diff identity, selected requirement/task/case IDs, commands and exit status, tool/install/source hashes, native run IDs, browser traces, original logs, review findings and repairs under canonical evidence paths. Update this task status and traceability together only after the component evidence exists. A milestone still requires its full canonical exit gate and separate review; no task can self-accept the pair or authorize main integration/publication.

M3a/M3b have no implementation task here. Platform RV-T007 owns separately reviewed public GPIO/UART admission, then private target intake and its later contract amendment. The absence of user HAL/IP facts does not block reference M0–M2 or M3a source evaluation. Public source availability is not compatibility evidence.


Control receipt is asynchronous: the5second cooperative stop budget starts at the provider's verified receipt/terminal-intent selection; HTTP acceptance alone has no cancellation priority over undelivered completion. The canonical contract fixes late-operation reconciliation and independent clock measurements.

The protocol-only synthetic Argus check does not implement any task or close RV-AC12. Enrollment witnesses use AC02/03/04/05/08/17; AC20 covers import mutation/retry; AC24 remains M3 intake.

Native qualification is RV-T004 work, with RV-T005 adding the vcd group. It precedes Studio M1. STV-T002 contributes exact receipt/admission witnesses to AC04/05/06/23; no component parser/admission result closes the whole live or acceptance case. See the canonical verification-receipt contract; eight package members and the84-path allowlist remain fixed.


## Task-local completion and aggregate acceptance

The canonical task table now defines exact local exit conditions required before dependents start and identifies coverage that closes later. The AC links in this adapter are scoped contributions, never full-case completion gates for an earlier task. RV-T004 exits on native qualification/package checks before Studio enrollment; STV-T002 exits on enrollment/projection/reader component checks before provider dispatch and active-run verification. Full RV-AC09 closes only after STV-T003/004 and browser/reconnect checks. Record task-local evidence and keep aggregate cases partial/NOT_RUN until all applicable clauses are verified. User acceptance and main integration remain separate. The traceability task_local_exit objects copy the canonical conditions; they introduce no new task/case IDs.
