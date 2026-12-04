# Implementation Tasks: Industry-Agnostic X-Verse Studio

**User resumed the goal on 2026-11-05 (ADR-0069).** Continue independently
authorized Linux/Autoverse work. The separate Windows freeze remains active until
explicitly lifted; no Windows implementation or tests are resumed.

**Active user hold (2026-11-04, ADR-0069): all Windows-related work is frozen until
the user explicitly lifts it.** Preserve current code/evidence. Skip Windows
implementation, testing (including portable Windows policy/ABI checks), provisioning,
packaging and acceptance activity. Continue independent Linux/Autoverse work.
The hold does not remove requirements or complete any task; counts remain71/19/10.

Current host-requirement amendment (2026-11-04, ADR-0063): the supplied engineering
rules require native Linux and Windows installation, start/stop, browser operation,
persistence, paths and process ownership. This takes precedence over historical
ADR-0036 Linux-only scope statements below. Preserve all original IDs/dependencies
and recorded component evidence. Windows remains unverified; Linux-only evidence
does not close Windows or milestone acceptance. Provider admission stays separate.

T002/T039 progress (2026-11-04, ADR-0067): a native Windows managed-file
implementation candidate now acquires individual components through held directory
handles and implements private creation, replacement/publication and checked
deletion. Portable path/ABI checks and Linux regressions have separate evidence in
`evidence/studio/M1-windows-managed-files-20261104/`. Windows execution is NOT_RUN;
process/root ownership, recovery and complete installed/browser verification remain
open. Counts remain71 completed/19 in_progress/10 blocked, zero accepted milestones.

T002/T039 progress (2026-11-04, ADR-0068): workspace ownership now acquires the
original root and lock through native directory handles, separates contention from
unavailable primitives, and preserves existing lock bytes. Startup retains its
prepared root and checks interrupted-restore markers after taking ownership;
recovery passes existing anchors directly. Linux regressions and original
Autoverse recorded browser checks are scoped in
`evidence/studio/M1-native-root-ownership-20261104/`. Windows native execution,
recovery inventory/SQLite and broader installed/process acceptance remain open.
No task closes; counts71/19/10 and zero accepted milestones are unchanged.


**Feature:** `001-industry-agnostic-studio`\
**Status:** implementation in progress. Checked tasks have the component evidence recorded in traceability.json; milestone acceptance and unverified native/live lanes remain open.\
**Inputs:** [specification](spec.md), [architecture plan](plan.md), [data model](data-model.md), [contracts](contracts/studio-api.md), [acceptance cases](acceptance.md), [roadmap](roadmap.md), [machine-readable traceability](traceability.json).

## Execution rules

- Read the repository engineering rules and constitution first. Follow these tasks in dependency order; task numbering is a convenient ordering, not an excuse to ignore dependencies.
- `[P]` identifies work that can run in parallel only after its dependencies pass and when file ownership does not overlap. Tests establish behaviour and failure cases before the corresponding implementation. A path below is an intended implementation/evidence artifact, not a claim that it already exists.
- Implement M0–M4; M5 is an explicitly excluded successor backlog. Do not expand scope to fill an unavailable backend capability with fake UI behaviour.
- The product is a browser UI with a native Linux backend. Record supported distribution/release, architecture, browsers and runtimes. M1 requires the recorded native Linux core smoke lane; an undeclared VM/container/remote layer cannot substitute. Windows is outside scope under ADR-0036. Optional Spec Kit Bash helpers are contributor tooling, not implicit product dependencies. Provider capabilities are admitted separately.
- A task is complete only when its described work and appropriate verification are recorded. Check its task box and update its `status` to `completed` in `traceability.json` together; keep intermediate work `in_progress` with an unchecked box. Do not mark live/device work complete from fixture success.
- Record missing dependencies with exact operation/provider/version, evidence, affected tasks and next technical action. T012, T034–T035, T064–T066 and T071/T080 have genuine external/environment prerequisites. Continue independent work rather than blocking the entire program. Milestone release claims still require their applicable gates.
- The runtime adapter must use an admitted supported contract; neither the browser nor Studio handlers may bypass it through private Lite classes, arbitrary commands or weakened permits. Existing repositories remain read-only unless separately authorized for the exact change.
- Acceptance in [acceptance.md](acceptance.md) is execution evidence, not a pre-implementation checklist gate. All cases begin **NOT_RUN**. A missing physical asset or live adapter is **BLOCKED** for that lane, never PASS.
- Retain commands/procedures, candidate and input identities, tool/environment versions, exit status, bounded sanitized output and hashes under the planned evidence path or a stable referenced evidence bundle. Re-run affected checks after repairs; do not repeatedly run unrelated suites without a changed risk.
- Use [traceability.json](traceability.json) for the complete dependency graph and bidirectional requirement/task/acceptance mapping. User-derived requirements can proceed despite unavailable normative SADS text; keep source dispositions accurate.

## Independent work branches

After M0 owned contracts pass, guided operation (T015–T033), visual authoring (T041–T063), and documented dependency preparation can progress according to their actual task dependencies. The M2 release review retains M1 gates, but authoring implementation does not need to wait for a missing live host. Physical-provider fixture work similarly precedes actual hardware admission. Final release verification depends on actual completed earlier obligations.

## M0 — Foundation and integration contracts

- [x] T001 [SETUP] Inspect and pin the actual platform/compat/blueprints revisions, API/profile surface, dependency identities, runtime limits and execution boundary; record missing supported-wrapper work without importing private classes. Record applicability and source dispositions for public SADS allocations XVE-SYS-0159–0178; absent normative text is an evidence gap, not permission to invent detailed matches or a blocker to user-derived requirements. Establish the native platform-support matrix: exact supported Linux distribution/release, architecture, browser and Python/Node versions. Separate Studio backend support from each provider/driver/runtime OS capability. Paths: `docs/implementation/baseline.md`, `docs/implementation/dependencies.md`, `docs/implementation/sads-dispositions.md`, `docs/implementation/platform-support.md`. Depends on: none. (FR-006; FR-007; NFR-002; NFR-009; NFR-010; NFR-003; NFR-012; AC-001)
- [ ] T002 [P] [SETUP] Create the planned frontend/backend workspace and exact dependency locks; select supported versions from verified package sources and record the reference environment rather than inventing version pins. Make dependency resolution, build tooling and CI run on the recorded native Linux host; do not make Bash, WSL, a VM, Docker or a remote Linux machine an undeclared core dependency. Paths: `apps/studio-web/package.json`, `services/studio-api/pyproject.toml`, `package-lock.json`, `uv.lock`, `.github/workflows/ci.yml`. Depends on: T001. (NFR-001; NFR-003; NFR-010; NFR-009; AC-001; AC-032)
- [x] T003 [P] [SETUP] Specify failing contract tests for capability/version negotiation, unsupported operations, error envelopes and frontend/backend schema compatibility. Paths: `tests/contract/test_capabilities.py`, `tests/contract/test_api_versions.py`. Depends on: T001. (FR-006; FR-007; NFR-009; AC-001)
- [x] T004 [SETUP] Implement versioned API models, capability registry and generated frontend contracts; preserve ownership boundaries and reject incompatible providers before operations. Advertise host OS/architecture and provider-specific OS support separately; unsupported simulator/device providers remain unavailable without disabling the native Studio application. Paths: `services/studio-api/src/xverse_studio/api/`, `services/studio-api/src/xverse_studio/providers/`, `packages/contracts/`. Depends on: T002, T003. (FR-006; FR-007; NFR-009; FR-008; AC-001)
- [x] T005 [P] [SETUP] Build the minimal supported XDL corpus and CLI/library equivalence tests, including explicit dependencies, invalid inputs and semantic/source identity distinctions. Run authoritative validation/compilation fixtures through the selected native platform-library installation on the recorded native Linux host. Paths: `tests/contract/test_xdl_adapter.py`, `tests/fixtures/xdl/`. Depends on: T001. (FR-001; NFR-002; NFR-009; AC-002)
- [x] T006 [SETUP] Implement the pinned platform validation/normalization/compilation adapter and source-location diagnostics without recreating XDL rules in the frontend. Paths: `services/studio-api/src/xverse_studio/xdl/`. Depends on: T002, T005. (FR-001; FR-007; NFR-002; AC-002)
- [x] T007 [P] [SETUP] Specify project revision, atomic persistence, stable references and backup-preserving migration tests using isolated project roots. Cover spaces/non-ASCII paths, drive/UNC paths, case collisions, reserved names, locks, replacement semantics and line endings; portable project identity must survive export/import between isolated native Linux workspaces. Paths: `tests/integration/test_project_store.py`, `tests/fixtures/projects/`, `tests/platform/test_metadata_migration.py`, `tests/platform/test_metadata_schema_wal.py`. Depends on: T001. (FR-001; NFR-009; AC-002)
- [x] T008 [SETUP] Implement project metadata storage, XDL resource ownership and separate layout/binding sidecars, with atomic revision-checked writes and explicit migration versions. Use host-correct atomic/locking behaviour and a portable path representation for project data; preserve environment-specific paths only in the appropriate local binding. Paths: `services/studio-api/src/xverse_studio/projects/`, `services/studio-api/src/xverse_studio/storage/`. Depends on: T002, T006, T007. (FR-001; NFR-009; AC-002)
- [x] T009 [P] [SETUP] Add negative API/import tests for untrusted origins, unauthorized mutations, traversal, symlink escapes, unsafe archives, oversized input, secrets and script-like profile content. Exercise Windows drive/UNC/device-path and junction escapes, case collisions and reserved-name attacks as well as Linux path/symlink cases. Paths: `tests/contract/test_security_boundary.py`, `tests/fixtures/imports/`. Depends on: T001. (FR-007; NFR-003; NFR-004; AC-003; AC-032)
- [x] T010 [SETUP] Implement local binding/session/origin controls, bounded project-file access, inert import and redaction; only installed admitted provider operations can cross the execution boundary. Enforce these boundaries on the recorded native Linux host using anchored native path APIs and explicit ownership. Paths: `services/studio-api/src/xverse_studio/security/`, `services/studio-api/src/xverse_studio/projects/service.py`, `services/studio-api/src/xverse_studio/api/app.py`, `services/studio-api/src/xverse_studio/api/exchange.py`, `services/studio-api/src/xverse_studio/api/evidence_exchange.py`, `services/studio-api/src/xverse_studio/api/reruns.py`, `services/studio-api/src/xverse_studio/runs/service.py` (ADR-0046; original proposed import path retained in traceability). Depends on: T004, T008, T009. (FR-007; NFR-003; NFR-004; AC-003; AC-032)
- [x] T011 [P] [SETUP] Create an owned executable reference provider plus separate fake-provider and recorded-evidence fixtures, with deterministic lifecycle failure points, clocks, capability versions and explicit scope labels. The executable reference must produce its own observations under native Linux ownership; replayed/mock data cannot substitute for executing that reference. Paths: `tests/fixtures/providers/`, `tests/fixtures/runs/`. Depends on: T004. (FR-006; FR-007; NFR-010; AC-001)
- [ ] T012 [SETUP] Define and implement the supported Lite-wrapper binding only when its public contract/admission is established; otherwise record the exact blocked external dependency and keep the binding unavailable. For a wrapper that generates XDL internally, expose and compare the effective generated model/plan to the requested immutable inputs before admission; reject unsupported edits instead of claiming a fixed harness executed them. Paths: `services/studio-api/src/xverse_studio/integrations/lite/`, `docs/implementation/dependencies.md`. Depends on: T001, T004. (FR-006; FR-007; NFR-002; NFR-009; AC-001)
- [x] T013 [P] [SETUP] Add architecture-boundary checks preventing core imports or industry branches on profile/provider/blueprint packages while allowing declared extension contracts. Paths: `tests/contract/test_architecture_boundaries.py`, `scripts/check_architecture.py`. Depends on: T002. (NFR-001; NFR-010; AC-001; AC-019; AC-020)
- [x] T014 [SETUP] Run M0 contract/security/project checks, record candidate/environment identities, and classify the real Lite binding as available or blocked; fixture completion must not imply T012/live completion. Paths: `evidence/studio/M0/`, `docs/implementation/dependencies.md`. Depends on: T004, T006, T008, T010, T011, T013. (FR-001; FR-006; FR-007; NFR-001; NFR-002; NFR-009; NFR-010; AC-001; AC-002; AC-003)

## M1 — Guided operation / Studio 0.1

- [x] T015 [P] [US1] Add prepared-example onboarding, import, unknown-extension preservation and parameter-validation scenarios before UI implementation. Paths: `tests/e2e/project-onboarding.spec.ts`, `tests/integration/test_project_import.py`. Depends on: T014. (FR-002; FR-003; FR-004; FR-005; AC-002; AC-003; AC-004)
- [x] T016 [US1] Implement create/open/recent/example journeys, explicit dependency import and unresolved-content inspection with clearly scoped example claims. Paths: `apps/studio-web/src/features/projects/`, `services/studio-api/src/xverse_studio/projects/`. Depends on: T015. (FR-002; FR-003; FR-004; AC-002; AC-003; AC-004)
- [x] T017 [P] [US1] Implement guided schema-backed parameter forms, units/constraints/provenance, actionable errors and advanced read-only XDL display with accessible controls. Paths: `apps/studio-web/src/features/inspector/`, `apps/studio-web/src/features/source/`. Depends on: T015. (FR-005; NFR-006; AC-004; AC-031)
- [x] T018 [P] [US2] Add admission tests for stale inputs/capabilities, missing artifacts, unknown limits, exceeded budgets, missing clock mappings and ownership conflicts. Paths: `tests/integration/test_preflight.py`. Depends on: T014. (FR-008; FR-009; FR-010; NFR-011; AC-005)
- [x] T019 [US2] Implement digest-bound plan previews and immediate pre-Start re-admission of mutable target/capability/resource/authority facts. Require the adapter to confirm its effective configuration/plan matches the selected snapshot; unavailable input injection leaves unsupported authoring changes unexecutable. Paths: `services/studio-api/src/xverse_studio/preflight/`. Depends on: T018, T006, T004. (FR-008; FR-009; FR-010; AC-005)
- [x] T020 [US2] Implement separate readiness dimensions, exact blocked elements, advertised limits and supported remediation without a misleading aggregate health badge. Paths: `apps/studio-web/src/features/preflight/`. Depends on: T019, T016. (FR-008; FR-009; FR-010; NFR-011; AC-005)
- [x] T021 [P] [US3] Add lifecycle, immutable-snapshot, idempotency, optional-control, partial-start, cancellation and backend-restart conformance tests against the owned provider. Run owned-process lifecycle and service-restart cases on native Linux; process ownership and termination must use original verified native Linux handles/identities. Paths: `tests/contract/test_runtime_lifecycle.py`, `tests/platform/test_native_recovery.py`, `tests/live/autoverse_lifecycle_conformance.py` (ADR-0048; original proposed paths retained in traceability). Depends on: T014. (FR-011; FR-012; FR-013; FR-014; FR-015; FR-016; NFR-005; AC-006; AC-007; AC-008; AC-009; AC-027)
- [x] T022 [US3] Implement persistent immutable run snapshots, scoped request fingerprints and durable idempotent dispatch through admitted provider bindings. Bind dispatch to the adapter-confirmed effective input/plan identity, not merely the requested GUI document. Paths: `services/studio-api/src/xverse_studio/runs/`, `services/studio-api/src/xverse_studio/commands/`. Depends on: T021, T019. (FR-011; FR-012; FR-015; AC-006; AC-008; AC-027)
- [x] T023 [US3] Implement restart reconciliation and ownership-verified cleanup; keep uncertain ownership and cleanup outcome separate from run termination and never blindly respawn. Reconcile native Linux owned process handles/identities, including PID reuse and lost handles; uncertain ownership stays blocked instead of inferring a process match. Paths: `services/studio-api/src/xverse_studio/runs/service.py`, `services/studio-api/src/xverse_studio/providers/worker.py`, `services/studio-api/src/xverse_studio/host/launcher.py` (ADR-0037; original planned paths retained in traceability). Depends on: T022. (FR-013; FR-014; NFR-005; AC-007; AC-008; AC-009)
- [x] T024 [US3] Enforce optional-operation capability/authority checks in the API and record permitted live mutations with original/new value and outcome provenance. Paths: `services/studio-api/src/xverse_studio/runs/controls.py`. Depends on: T022. (FR-016; AC-018; AC-027)
- [x] T025 [P] [US3] Add duplicate-Start, two-tab retry, UI-disconnect, event-order, cursor-expiry and resynchronization tests; test changed-payload idempotency conflicts. Verify command.failed events, command acceptance versus execution failure, and browser reconnection on the supported native Linux backend/browser matrix. Paths: `tests/e2e/run-reconnect.spec.ts`, `tests/contract/test_run_events.py`. Depends on: T021. (FR-012; FR-013; FR-021; AC-008; AC-010)
- [x] T026 [US3] Implement resumable cursor events, explicit gap/resync responses and session reconnection independent of backend run ownership. Paths: `services/studio-api/src/xverse_studio/events/`, `apps/studio-web/src/features/runs/session.ts`. Depends on: T022, T023, T025. (FR-013; FR-021; AC-008; AC-010)
- [x] T027 [US3] Implement run-plan/start/control views with startup, stop, cleanup, evidence and optional-operation states, clearly identifying current immutable inputs. Paths: `apps/studio-web/src/features/runs/`. Depends on: T020, T024, T026. (FR-011; FR-014; FR-015; FR-016; FR-020; AC-006; AC-007; AC-027)
- [x] T028 [P] [US4] Add verified-prefix/read-only evidence fixtures with gaps, redaction restrictions, differing clocks, measured zero versus missing data and a slow UI consumer. Paths: `tests/integration/test_evidence_projection.py`, `tests/fixtures/evidence/`. Depends on: T014. (FR-017; FR-018; FR-020; FR-021; FR-022; NFR-008; AC-010; AC-011)
- [x] T029 [US4] Implement admitted Argus/evidence projections, bounded filtering/pagination and cursor delivery without reading private provider streams or changing authoritative evidence. Paths: `services/studio-api/src/xverse_studio/evidence/`. Depends on: T028. (FR-017; FR-018; FR-021; FR-022; NFR-008; AC-010; AC-011)
- [x] T030 [US4] Implement selected-element logs/signals/events, source/severity/time filters, clock/quality markers and explicit display gaps with bounded rendering. Paths: `apps/studio-web/src/features/results/`. Depends on: T029, T026. (FR-017; FR-018; FR-020; FR-021; AC-010; AC-011)
- [x] T031 [P] [US4] Specify evidence-linked explanation tests for every required diagnostic class, facts versus hypotheses, no-traffic ambiguity and liveness-only health. Paths: `tests/contract/test_diagnostics.py`, `tests/e2e/diagnostics.spec.ts`. Depends on: T028. (FR-019; FR-020; NFR-011; AC-005; AC-007; AC-011)
- [x] T032 [US4] Implement structured diagnostic codes, affected references, evidence sources and supported next actions; root causes remain unknown unless evidenced. Paths: `services/studio-api/src/xverse_studio/diagnostics/`, `apps/studio-web/src/features/diagnostics/`. Depends on: T031, T029. (FR-019; FR-020; NFR-011; AC-005; AC-007; AC-011)
- [ ] T033 [SETUP] Run the owned-fixture guided vertical slice and lifecycle fault matrix; keep fixture results explicitly separate from the live integration lane. Paths: `evidence/studio/M1-fixture/`. Depends on: T016, T017, T020, T027, T030, T032. (FR-011; FR-012; FR-013; FR-014; FR-015; FR-016; FR-017; FR-018; FR-019; FR-020; FR-021; FR-022; NFR-005; NFR-011; AC-005; AC-006; AC-007; AC-008; AC-009; AC-010; AC-011; AC-027)
- [ ] T034 [US3] Prepare actual installed-wrapper conformance and permitted nominal/failure scenarios using pinned environment inputs; record blocked state if T012 or the runtime environment is unavailable. Include a fixed-wrapper negative that ignores a requested edit and must be rejected, plus a supported edit whose actual generated XDL/plan equals the requested snapshot. Treat the historical run-live.sh candidate as Linux-only unless separately verified otherwise. Verify explicit unavailable-provider responses on the selected Linux host; rejection tests never count as simulator execution. Paths: `tests/integration/test_lite_live_adapter.py`, `docs/implementation/live-lane.md`. Depends on: T012, T021, T033. (FR-011; FR-014; FR-022; AC-006; AC-007)
- [ ] T035 [US3] Execute only the admitted Lite live scenarios and retain exact provider/input/evidence identities; do not count fixture or dry-run output as live evidence. Record the actual host OS for every live provider and test only native Linux live lanes with separate compatible admission. Paths: `evidence/studio/M1-live/`. Depends on: T034. (FR-008; FR-009; FR-010; FR-011; FR-012; FR-013; FR-014; FR-020; FR-022; NFR-010; AC-005; AC-006; AC-007; AC-008)
- [x] T036 [P] [US1] Write prepared-example setup/operation/recovery documentation and the scripted first-time-user study with explicit prerequisites, prompts and assistance accounting. Paths: `docs/user/getting-started.md`, `docs/user/troubleshooting.md`, `docs/user/recovery.md`. Depends on: T016, T017, T027, T032. (FR-002; FR-005; NFR-012; AC-004; AC-012; AC-032)
- [ ] T037 [US1] Run SC-001 with five first-time users on the prepared environment and retain anonymized timing/completion/assistance records; address failures and rerun affected checks. Record each participant's native platform; the five-user usability cohort is distinct from the mandatory automated native Linux smoke matrix. Paths: `evidence/studio/M1-usability/`. Depends on: T035, T036. (FR-002; FR-005; NFR-012; AC-012)
- [ ] T038 [P] [SETUP] Verify keyboard/focus/status alternatives at 1024×768 and 1440×900 and measure the 50,000-event/200-row workload over the specified repetitions. Execute the supported browser/accessibility and event-query matrix on the recorded native Linux host, retaining each platform's results independently. Paths: `tests/e2e/accessibility.spec.ts`, `tests/performance/evidence-query.spec.ts`, `evidence/studio/M1-operability/`. Depends on: T030, T032. (NFR-006; NFR-008; NFR-011; NFR-003; AC-010; AC-011; AC-031)
- [ ] T039 [P] [SETUP] Add native launcher/install/start/stop/restart tests first, then package the web UI and local backend for Linux with a native launcher and documented offline, backup, migration and retention procedures. Support foreground or launcher-managed background operation without requiring WSL, a VM, Docker or a remote Linux host. OS service-manager registration/autostart is optional, explicit and separately tested if offered. Execute AC-032 natively on Linux and report provider-specific limits separately. Paths: `docs/user/installation.md`, `docs/user/retention.md`, `scripts/package_studio.py`, `services/studio-api/src/xverse_studio/launcher.py`, `tests/integration/test_native_launcher.py`. Depends on: T010, T023, T036. (NFR-003; NFR-004; NFR-009; NFR-012; AC-003; AC-009; AC-032)
- [ ] T040 [SETUP] Review M1 against its requirements and actual fixture/live/usability evidence; record gaps and accurate release scope instead of marking unavailable lanes passed. Require SC-008 native Linux platform smoke evidence; virtualized or fixture-only provider results cannot replace required installed-core acceptance. Paths: `evidence/studio/M1-review/`. Depends on: T033, T035, T037, T038, T039. (NFR-010; NFR-012; AC-004; AC-005; AC-006; AC-007; AC-008; AC-009; AC-010; AC-011; AC-012; AC-027; AC-031; AC-032)

## M2 — Visual composition / Studio 0.2

- [x] T041 [P] [US5] Extend the supported XDL corpus with graph/source-equivalent edits, layout-only changes, unknown payload preservation and explicit comment/format normalization disclosure. Paths: `tests/integration/test_model_roundtrip.py`, `tests/fixtures/xdl/roundtrip/`. Depends on: T014. (FR-023; FR-024; FR-025; NFR-002; AC-013)
- [x] T042 [US5] Implement typed model edits through the authoritative XDL service and separate stable-ID layout updates; validate before promoting an executable revision. Paths: `services/studio-api/src/xverse_studio/models/`. Depends on: T041, T008. (FR-023; FR-024; FR-025; AC-013)
- [x] T043 [US5] Build the system canvas and structured keyboard editor with named ports, subsystem navigation, search, grouping, zoom and automatic layout mapped to supported XDL semantics. Paths: `apps/studio-web/src/features/model/`, `apps/studio-web/src/features/model/tree/`. Depends on: T042, T017. (FR-023; FR-027; NFR-006; AC-013; AC-031)
- [x] T044 [US5] Enable source authoring and synchronized selection/diagnostics; retain invalid drafts and unsupported extension content without dropping data or overwriting active run inputs. Paths: `apps/studio-web/src/features/source/`, `apps/studio-web/src/features/inspector/`. Depends on: T042, T043. (FR-023; FR-025; AC-013)
- [x] T045 [P] [US5] Add external-write races, interrupted saves, undo/redo reference integrity and simultaneous draft/run inspection cases. Paths: `tests/integration/test_edit_conflicts.py`, `tests/e2e/draft-run-isolation.spec.ts`. Depends on: T041. (FR-026; FR-028; NFR-009; AC-014)
- [x] T046 [US5] Implement bounded autosave/recovery, undo/redo transactions and revision conflict resolution with recoverable source backups. Paths: `services/studio-api/src/xverse_studio/projects/revisions.py`, `apps/studio-web/src/features/model/history.ts`. Depends on: T042, T045. (FR-026; NFR-009; AC-014)
- [x] T047 [US5] Show the editable draft revision and immutable selected run snapshot distinctly, including divergence badges and evidence navigation to snapshot identities. Paths: `apps/studio-web/src/features/model/run-overlay.tsx`. Depends on: T027, T044, T046. (FR-028; FR-015; AC-014; AC-027)
- [x] T048 [US5] Execute round-trip/layout/conflict scenarios against the pinned CLI/library and inspect resulting source/digest differences, including failed-edit recovery. Execute project exchange between isolated native Linux workspaces with spaces, non-ASCII names, line-ending changes and host-specific bindings, preserving executable semantic identity. Paths: `evidence/studio/M2-roundtrip/`. Depends on: T043, T044, T046, T047. (FR-023; FR-024; FR-025; FR-026; FR-027; FR-028; NFR-002; NFR-009; AC-013; AC-014)
- [x] T049 [P] [US6] Specify catalog/wizard contract tests for versions, role-realization-placement independence, definition/instance identity, inert artifacts and untrusted form metadata. Paths: `tests/contract/test_catalog.py`, `tests/fixtures/catalog/`. Depends on: T014. (FR-029; FR-030; FR-031; FR-032; FR-033; NFR-004; AC-015)
- [x] T050 [US6] Implement local catalog admission/filtering with immutable artifact references, schema/provenance/maturity records and explicit unavailable versions. Expose admitted catalog discovery through the specified API so the UI and external contract tests consume the same versioned entries. Paths: `services/studio-api/src/xverse_studio/catalog/`. Depends on: T049, T004, T008. (FR-029; FR-031; FR-033; AC-015)
- [x] T051 [US6] Build Add element and instance wizards for generic roles/devices/model references, separate realization/placement and schema-backed configuration without hard-coded ECU core entities. Paths: `apps/studio-web/src/features/catalog/`, `apps/studio-web/src/features/elements/`. Depends on: T050, T043. (FR-030; FR-032; FR-033; AC-015)
- [x] T052 [US6] Verify representative controller/sensor/actuator/service/model/observer creation, invalid versions and implementation registration without build/flash/execute side effects. Paths: `tests/e2e/catalog-wizard.spec.ts`, `evidence/studio/M2-catalog/`. Depends on: T051. (FR-029; FR-030; FR-031; FR-032; FR-033; NFR-004; AC-015)
- [x] T053 [P] [US7] Add compatible/mismatched port, explicit converter, multiplicity, timing/QoS, physical-coupling and valid/invalid feedback fixtures with declared expected semantics. Paths: `tests/contract/test_connections.py`, `tests/fixtures/connections/`. Depends on: T014. (FR-034; FR-035; FR-037; FR-038; AC-016; AC-017)
- [x] T054 [US7] Implement connection admission using platform/profile/provider contracts; require explicit conversions and validate supported feedback causality without a universal acyclic-graph rule. Paths: `services/studio-api/src/xverse_studio/connections/`. Depends on: T053, T042, T050. (FR-034; FR-035; FR-038; AC-016)
- [x] T055 [US7] Implement compatible-target guidance, inspectable mapping forms and distinct relation styles/actions for communication, model coupling, deployment and traceability. Paths: `apps/studio-web/src/features/connections/`. Depends on: T054, T043. (FR-034; FR-035; FR-037; FR-038; AC-016; AC-017)
- [x] T056 [US7] Implement declared/resolved/observed communication projections with provider scope, freshness and limitation labels; preserve Lite/native X-COM distinction. Paths: `services/studio-api/src/xverse_studio/connections/projections.py`, `apps/studio-web/src/features/connections/projections.tsx`. Depends on: T055, T030. (FR-036; FR-037; AC-017)
- [x] T057 [P] [US8] Add compatible/incompatible rebinding, logical identity preservation, resource/time/network constraints, effective-value precedence and portable/private binding tests. Paths: `tests/integration/test_deployment_variants.py`. Depends on: T014. (FR-039; FR-040; FR-041; FR-042; AC-018)
- [x] T058 [US8] Implement named deployment variants and authoritative compatibility/effective-value resolution; reject undefined override precedence and keep environment addresses/secret handles separate. Resolve host-specific paths/resources against the selected provider OS contract while keeping portable deployment intent and secret references separate. Paths: `services/studio-api/src/xverse_studio/deployments/`. Depends on: T057, T042, T054. (FR-039; FR-040; FR-041; FR-042; AC-018)
- [x] T059 [US8] Build realization/placement comparison, binding and resource/time forms with visible provenance/fidelity limits and provider-supported controls. Paths: `apps/studio-web/src/features/deployments/`. Depends on: T058, T051. (FR-039; FR-040; FR-041; FR-042; FR-016; AC-018)
- [x] T060 [P] [US9] Add compatible mixed-profile, namespace collision, core-semantic redefinition, malicious presentation and unsupported-version cases. Paths: `tests/contract/test_profiles.py`, `tests/fixtures/profiles/`. Depends on: T014. (FR-043; FR-044; FR-045; FR-047; NFR-001; NFR-009; AC-019)
- [x] T061 [US9] Implement profile admission and composition independently from provider execution and blueprint composition; retain exact namespace/version/maturity/limitation metadata. Expose admitted profile discovery through the versioned API; OS compatibility comes from provider bindings rather than from the industry name. Paths: `services/studio-api/src/xverse_studio/profiles/`. Depends on: T060, T050. (FR-043; FR-044; FR-047; NFR-001; NFR-009; AC-019)
- [x] T062 [US9] Render sanitized profile-provided terminology/forms/icons/documentation through shared workflows and allow compatible cross-industry selections. Paths: `apps/studio-web/src/features/profiles/`. Depends on: T061, T051, T059. (FR-045; NFR-004; AC-019)
- [x] T063 [US9] Run profile conflict/security/architecture checks and inspect dependency direction; reject domain conditionals or executable presentation hooks in core modules. Paths: `evidence/studio/M2-profiles/`. Depends on: T062, T013. (FR-043; FR-044; FR-045; FR-047; NFR-001; NFR-009; AC-019)
- [ ] T064 [US9] Nominate exact automotive and independent process-control blueprint/provider artifacts; prepare a minimal reference process model and contract fixtures, and record any missing companion capability as external work before real admission. Paths: `docs/implementation/blueprint-admission.md`, `tests/fixtures/blueprints/process-control/`. Depends on: T001, T004, T061. (FR-046; FR-047; NFR-001; AC-020)
- [ ] T065 [US9] Integrate the admitted example bundles and their declared observations/fidelity into the catalog; fixtures may demonstrate only their explicit scope and cannot masquerade as unavailable live providers. Paths: `tests/fixtures/blueprints/automotive/`, `tests/fixtures/blueprints/process-control/`, `apps/studio-web/src/features/projects/examples.ts`. Depends on: T064, T059, T062. (FR-046; FR-047; AC-020)
- [ ] T066 [US9] Execute author/validate/deploy/run/inspect for both independent blueprints using their admitted implementations, recording provider scope and proving the core needs no domain-specific branch. Paths: `tests/e2e/cross-industry.spec.ts`, `evidence/studio/M2-domains/`. Depends on: T065, T035, T048, T052, T056. (FR-046; FR-047; NFR-001; AC-020)
- [x] T067 [P] [SETUP] Measure the 200-element/400-connection workload and retained evidence-query target over 30 repetitions after one warm-up; verify keyboard alternatives and the required viewports. Run the declared reference workloads and keyboard/browser checks on the recorded native Linux reference environment; retain each workload measurement independently. Paths: `tests/performance/model-canvas.spec.ts`, `tests/e2e/accessibility.spec.ts`, `evidence/studio/M2-operability/`. Depends on: T043, T044, T059, T062. (FR-027; NFR-006; NFR-007; NFR-008; NFR-011; NFR-003; NFR-009; AC-030; AC-031)
- [x] T068 [SETUP] Run combined authoring/deployment/connection regression and direct API negatives, including unsupported physical coupling and version migration without semantic loss. Paths: `evidence/studio/M2-integration/`. Depends on: T048, T052, T056, T059, T063. (FR-034; FR-035; FR-036; FR-037; FR-038; FR-039; FR-040; FR-041; FR-042; NFR-002; NFR-009; AC-013; AC-014; AC-015; AC-016; AC-017; AC-018; AC-019)
- [ ] T069 [SETUP] Review M2 and retained M1 evidence, record measured SC-002/SC-004/SC-008 and publish only the demonstrated profile/provider compatibility envelope. Paths: `evidence/studio/M2-review/`. Depends on: T040, T066, T067, T068. (NFR-001; NFR-010; AC-013; AC-014; AC-015; AC-016; AC-017; AC-018; AC-019; AC-020; AC-030; AC-031)

## M3 — Hybrid laboratory / Studio 0.3

- [x] T070 [P] [US10] Add physical-provider fixtures for identity/metadata, unresolved assets, exclusivity, leases, observe-only access, denied stimulation, disconnect and unknown cleanup. Paths: `tests/contract/test_physical_provider.py`, `tests/fixtures/providers/physical/`. Depends on: T063. (FR-048; FR-049; FR-050; FR-051; AC-021; AC-022; AC-023)
- [ ] T071 [US10] Nominate one actual device/provider, exact identities, permitted nonhazardous test actions, reservation/clock/stop contract and required external capability work; record unavailable inputs as blockers. Record the provider's supported native OS/architecture and driver requirements; unsupported host/provider combinations remain explicit and do not disable core authoring. Paths: `docs/implementation/physical-provider-admission.md`. Depends on: T001, T070. (FR-048; FR-050; FR-052; AC-021; AC-024)
- [x] T072 [US10] Implement lab inventory and logical-device-to-asset binding with explicit identity, metadata availability and active-operation readiness checks. Paths: `services/studio-api/src/xverse_studio/lab/assets.py`, `services/studio-api/src/xverse_studio/lab/bindings.py`. Depends on: T070, T058, T061. (FR-048; AC-021)
- [ ] T073 [P] [US10] Exercise concurrent claims, lease renewal/expiry, stale handles, interruption and repeated release; verify API-level observe/stimulate/destructive-action distinctions. Paths: `tests/integration/test_lab_reservations.py`. Depends on: T070. (FR-049; FR-050; NFR-005; AC-022; AC-023)
- [ ] T074 [US10] Implement provider-backed reservations/reconciliation and action authority checks; expired or uncertain ownership cannot enable active commands. Paths: `services/studio-api/src/xverse_studio/lab/reservations.py`, `services/studio-api/src/xverse_studio/lab/authority.py`. Depends on: T073, T072, T023. (FR-049; FR-050; AC-022; AC-023)
- [ ] T075 [US10] Build inventory, binding, reservation and connection-test views with simulation/hardware indication, observe-only default and explicit unsupported-operation explanations. Paths: `apps/studio-web/src/features/lab/`. Depends on: T072, T074, T059. (FR-048; FR-049; FR-050; AC-021; AC-022)
- [x] T076 [P] [US10] Specify virtual/physical substitution, mismatched interfaces, missing clock evidence, unplug, refused stop and failed restore outcomes without assuming physical pause or rewind. Paths: `tests/integration/test_hybrid_time_and_loss.py`. Depends on: T070. (FR-051; FR-052; FR-040; AC-023; AC-024)
- [ ] T077 [US10] Implement provider-declared disconnect/recovery/stop integration and expose physical-state uncertainty and original timestamp/synchronization evidence. Paths: `services/studio-api/src/xverse_studio/lab/recovery.py`, `services/studio-api/src/xverse_studio/lab/time_quality.py`. Depends on: T076, T029, T074. (FR-051; AC-023; AC-024)
- [ ] T078 [US10] Show compatible substitution, unchanged logical topology, changed time/control/fidelity capabilities and uncertain physical/cleanup outcomes. Paths: `apps/studio-web/src/features/lab/hybrid-inspector.tsx`, `apps/studio-web/src/features/results/`. Depends on: T075, T077, T030. (FR-051; FR-052; FR-040; AC-023; AC-024)
- [ ] T079 [US10] Run physical contract and failure-path fixtures, label results as fixtures and confirm that absent device access cannot pass the actual hardware case. Paths: `evidence/studio/M3-fixture/`. Depends on: T075, T077, T078. (FR-048; FR-049; FR-050; FR-051; NFR-005; AC-021; AC-022; AC-023; AC-024)
- [ ] T080 [US10] Execute the admitted physical inventory/reservation/substitution/loss cases on the identified device, retaining permission scope, clocks, actions and actual shutdown outcomes. Bind physical evidence to the actual supported host OS and driver. Unsupported hardware/provider combinations must not be advertised as universal device support or confused with native Linux core acceptance. Paths: `evidence/studio/M3-physical/`. Depends on: T071, T079. (FR-048; FR-049; FR-050; FR-051; FR-052; AC-021; AC-022; AC-023; AC-024)
- [ ] T081 [SETUP] Document the demonstrated physical provider and limits, review SC-005 and retain explicit gaps; do not release a hardware-support claim from fixture-only results. Paths: `docs/user/hybrid-lab.md`, `evidence/studio/M3-review/`. Depends on: T069, T080. (FR-052; NFR-010; NFR-012; AC-021; AC-022; AC-023; AC-024)

## M4 — Experiment management / Studio 1.0

- [x] T082 [P] [US11] Specify scenario/observer/fault tests for target references, typed time/stimuli, bounds, conflicting schedules, unsupported operations and intended versus observed effects. Paths: `tests/contract/test_scenarios.py`, `tests/fixtures/scenarios/`. Depends on: T068. (FR-053; FR-054; FR-055; FR-057; AC-025)
- [x] T083 [US11] Implement scenario authoring/compilation using admitted XDL/profile semantics and provider checks for stimuli, observation cost and activation/recovery schedules. Paths: `services/studio-api/src/xverse_studio/experiments/`. Depends on: T082, T042, T019. (FR-053; FR-054; FR-055; AC-025)
- [x] T084 [US11] Build scenario/stimulus/fault/observer forms and timeline with explicit clock selection, intent/observation markers and unavailable-capability explanations. Paths: `apps/studio-web/src/features/experiments/`. Depends on: T083, T044, T030. (FR-053; FR-054; FR-055; FR-057; AC-025)
- [x] T085 [P] [US11] Refine the existing contracts/experiment-evaluation.md bounded typed/temporal JSON-AST contract into implementation schemas and detailed design, preserving its versioned operators, half-open run-relative windows, full-data coverage, resource caps, units/time rules and pass/fail/indeterminate outcomes. Record a versioned contract decision before any necessary semantic change; define the admitted XDL/profile mapping without inventing a competing language. Paths: `docs/architecture/assertion-language.md`, `packages/contracts/assertions/`. Depends on: T082. (FR-056; NFR-004; AC-026)
- [x] T086 [US11] Add evaluator examples and adversarial negatives for missing/gapped/stale inputs, clock incompatibility, unit errors, unknown operators, nested limits and attempted arbitrary execution. Paths: `tests/contract/test_assertions.py`, `tests/fixtures/assertions/`. Depends on: T085. (FR-056; NFR-004; AC-026)
- [x] T087 [US11] Implement or integrate the compatible bounded evaluator and explicit expression-to-contract mapping; preserve opaque unsupported expressions unevaluated and never call eval or execute arbitrary code. Implement the contract's evaluation create/result operations with separate evaluation-execution status and assertion verdict. Paths: `services/studio-api/src/xverse_studio/assertions/`. Depends on: T086, T083. (FR-056; AC-026)
- [x] T088 [US11] Display assertion definitions/results with input provenance, clock assumptions, indeterminate reasons and correlated scenario/fault markers. Paths: `apps/studio-web/src/features/experiments/assertions.tsx`, `apps/studio-web/src/features/results/`. Depends on: T087, T084. (FR-056; FR-057; AC-025; AC-026)
- [x] T089 [P] [US12] Specify bounded matrix/cardinality, per-run snapshots, reservations/concurrency, retry deduplication, cancellation and crash/reconciliation cases. Paths: `tests/integration/test_campaigns.py`. Depends on: T023, T027. (FR-058; AC-028)
- [x] T090 [US12] Implement finite campaign preview/scheduling/history with explicit budgets, immutable child identities and pending-only recovery under current admission limits. Paths: `services/studio-api/src/xverse_studio/campaigns/`, `apps/studio-web/src/features/campaigns/`. Depends on: T089, T083, T022, T023. (FR-058; AC-028)
- [x] T091 [US12] Add incompatible-quantity, gap, clock and replay/rerun regression cases first, then implement baseline comparison with configuration/clock/quantity compatibility and distinguish recorded observation playback from freshly admitted rerun. Paths: `tests/integration/test_comparison.py`, `services/studio-api/src/xverse_studio/comparison/`, `apps/studio-web/src/features/comparison/`. Depends on: T030, T059, T088. (FR-059; FR-060; AC-029)
- [x] T092 [P] [US12] Add export/import integrity, missing/restricted dependency, malicious archive, credentials, revisioned trace links, annotation separation and dependency-aware retention tests. Paths: `tests/integration/test_exchange_and_retention.py`, `tests/fixtures/bundles/`. Depends on: T068. (FR-061; FR-062; FR-063; NFR-004; AC-029; AC-032)
- [x] T093 [US12] Implement sanitized manifests and project/evidence/report exchange with exact identities, unavailable references and integrity status; imports remain inert and local by explicit selection. Test portable package import/export between isolated native Linux workspaces and refuse incompatible host-local bindings without rewriting portable model identity. Paths: `services/studio-api/src/xverse_studio/exchange/`, `apps/studio-web/src/features/exchange/`. Depends on: T092, T008, T029. (FR-061; NFR-004; NFR-009; AC-029)
- [x] T094 [US12] Implement revisioned external requirement/test references, separate annotations/derived reports and explicit dependency-aware retention/deletion without rewriting historical evidence. Enforce revision-checked annotation updates and the contract's retention dry-run/apply sequence, rechecking dependencies before a destructive retention action. Paths: `services/studio-api/src/xverse_studio/annotations/`, `services/studio-api/src/xverse_studio/retention/`, `apps/studio-web/src/features/results/`. Depends on: T092, T029, T091. (FR-062; FR-063; AC-029)
- [ ] T095 [SETUP] Run positive/negative assertion and supported fault cases, bounded campaign recovery, baseline comparison and clean-environment exchange; record actual provider scope and SC-006/SC-007. Run owned experiment/campaign/exchange lanes on native Linux; record live-provider lanes separately by actual OS support. Paths: `tests/e2e/experiment-campaign.spec.ts`, `evidence/studio/M4-experiments/`. Depends on: T088, T090, T091, T093, T094, T035. (FR-053; FR-054; FR-055; FR-056; FR-057; FR-058; FR-059; FR-060; FR-061; FR-062; FR-063; NFR-004; NFR-003; NFR-009; AC-025; AC-026; AC-027; AC-028; AC-029)
- [ ] T096 [P] [SETUP] Repeat declared canvas/history/event workloads with campaign/analysis features enabled, preserving bounded queues and meaningful control responsiveness evidence. Retain separate native Linux reference measurements and verify that queue/control behaviour is independent of POSIX-specific process assumptions. Paths: `tests/performance/`, `evidence/studio/M4-performance/`. Depends on: T090, T091, T093, T094. (NFR-007; NFR-008; NFR-011; NFR-003; AC-010; AC-011; AC-030)
- [ ] T097 [P] [SETUP] Verify all added authoring/lab/campaign/export flows with keyboard, focus, labelled diagnostics, status alternatives and both required desktop viewports. Use the declared supported browser matrix on the recorded native Linux host backends. Paths: `tests/e2e/accessibility.spec.ts`, `evidence/studio/M4-accessibility/`. Depends on: T084, T088, T090, T091, T093, T094. (NFR-006; NFR-012; AC-031)
- [ ] T098 [SETUP] Complete clean-host packaging, upgrade/backup/retention/provider guides and release compatibility/evidence manifest; preserve unsupported/M5 limitations and exact dependency identities. Document and smoke-test native installation, start, browser connection, stop, update, backup and recovery on the recorded native Linux host. Declare optional Linux service-manager installation separately; package the native launcher and explain OS-specific provider gaps without silently recommending WSL as required. Paths: `docs/user/`, `docs/providers/`, `docs/releases/studio-1.0.md`, `scripts/package_studio.py`. Depends on: T095, T096, T097, T081. (NFR-003; NFR-004; NFR-009; NFR-010; NFR-012; AC-029; AC-032)
- [ ] T099 [SETUP] Perform a separate read-only architecture/requirements/security/evidence review; record findings before repairs, then retest only affected behaviour and dependencies on the successor candidate. Audit the native Linux evidence matrix, platform path/process/security cases, package locks and provider-specific OS claims. Paths: `evidence/studio/M4-review/`. Depends on: T098. (NFR-001; NFR-002; NFR-003; NFR-004; NFR-005; NFR-006; NFR-007; NFR-008; NFR-009; NFR-010; NFR-011; NFR-012; AC-001; AC-002; AC-003; AC-006; AC-007; AC-008; AC-009; AC-010; AC-011; AC-013; AC-014; AC-019; AC-020; AC-021; AC-022; AC-023; AC-024; AC-025; AC-026; AC-027; AC-028; AC-029; AC-030; AC-031; AC-032)
- [ ] T100 [SETUP] Assemble the exact-candidate M0–M4 acceptance dossier with all measured success criteria, tasks/evidence traceability and remaining dependencies; report truthful completion and release scope for review. Require native Linux core smoke/packaging results and explicit per-host provider availability in the release dossier; an undeclared virtualized or remote layer cannot replace required native results. Paths: `evidence/studio/release/`, `docs/releases/studio-1.0.md`. Depends on: T040, T069, T081, T095, T096, T097, T098, T099. (NFR-010; NFR-012; AC-001; AC-002; AC-003; AC-004; AC-005; AC-006; AC-007; AC-008; AC-009; AC-010; AC-011; AC-012; AC-013; AC-014; AC-015; AC-016; AC-017; AC-018; AC-019; AC-020; AC-021; AC-022; AC-023; AC-024; AC-025; AC-026; AC-027; AC-028; AC-029; AC-030; AC-031; AC-032)

## Completion and handoff

Run the repository specification validator whenever IDs, mappings or dependencies change. At the end of each implementation session, record completed task IDs, exact changed files, executed verification, actual outcomes, pending dependencies and the next ready task. Preserve the complete plan rather than regenerating a new specification from a shortened prompt.

The final task assembles a reviewable release dossier; it does not authorize unsupported hardware actions, publish a service, mutate another repository or claim external standards compliance. The existing user-authorized scope and actual provider permissions determine permitted actions.


Host scope amended by user-approved ADR-0036: native Linux is required; Windows delivery is outside scope. Historical evidence below retains its original qualifications. No task is automatically completed by scope removal.

## Current implementation evidence

See [current status](../../docs/implementation/STATUS.md) and each task’s `implementation_evidence` / `implementation_note` in traceability.json. Component completion does not imply a milestone release. Hardware, live providers and first-time-user measurements retain their own gates. Windows is outside current scope under ADR-0036.

Historical checkpoints below retain their original Windows-held qualifications. ADR-0036 supersedes those host gates: Windows is outside the current release scope; original failed/NOT_RUN evidence remains unchanged.

T039/T098 progress: private stopped-root full backup/verify/restore preserves original source, snapshots
and journals, refuses unsettled execution/corruption/overwrite, and invalidates restored sessions.
Twenty-three Linux component/native subprocess checks passed; see
`evidence/studio/M0-full-recovery/focused-verification.json` and ADR-0006. Independent review and final
candidate checks remain open. Both task checkboxes remain unchecked; this does not close AC-032.

T044 reopened after the selected-resource navigation review finding: source inspection exists, but the
selected declaration is not yet opened reliably. Repair and browser verification are in progress; see
`evidence/studio/M2-neutral-assets/root-review.md`.

Further Linux component progress (checkboxes retain their full task scope): T049/T051/T052 now have
neutral Device/Sensor/Actuator/Model source and browser authoring evidence; T082/T083/T084 include
typed Scenario conditions/steps/fault intent/observers/metrics with independent profile-reference and
deep-input repairs. T092/T094 include explicit project/run/artifact-registration retention: 50 focused
tests and separate dependency/bounded-I/O/commit/recovery probes passed. Exact evidence paths and
remaining gates are recorded in traceability.json. Shared secure file acquisition is under repair after
the full-backup and project-reader ancestor-race findings; full candidate verification is pending.

Current cohort verification: 350 backend tests and nine Playwright checks passed, including 30-repetition
performance workloads. Prepared-cache offline fresh-package provisioning/start/persistence/compiler
smoke passed. T022 and T092 are component-complete after independent literal-scope audits; T044
review repairs are verified and its checkbox is restored. T094 remains open for FR-062 claim-status
preservation, not optional campaign/snapshot garbage collection. All M0–M4 acceptance gates retain
their unmet native/live/hardware/usability obligations. See `evidence/studio/release/linux-cohort-2026-10-25/`.

T020 component completion: readiness 1.0 now renders independent dimensions, exact affected refs,
limits and remediation plus frozen compiled-plan inspection. Four final native Linux browser/display
checks passed after the visual disclosure repair; see `evidence/studio/M1-readiness/final/verification.json`.
T018/T019 retain explicit remaining admission-matrix and integration gates in traceability.json.

T094 component completion: annotation sidecar 1.1 preserves reported claim status and exact frozen
subjects without changing the assertion v1 contract. Twenty-nine focused backend checks, native
trace exchange and the two-check context-switch/delayed-refresh successor passed. The snapshot display
route now reuses bounded canonical acquisition (13 reader/rerun checks plus independent successor).
Retention evidence remains applicable. Full M4 and native/live acceptance remain open; see
`evidence/studio/M4-trace-claims/` and traceability.json.

Final readiness/claim candidate 180d026: 393 backend tests and 15 combined browser checks passed
on unchanged source, with 30-repetition performance checks and a clean committed-package offline
installation/startup/persistence/compilation smoke. Seventeen task components are complete; all five
milestone acceptance gates remain open. See `evidence/studio/release/linux-readiness-claims-2026-10-25/cohort-summary.json`.

T018/T019 component completion: the complete owned admission file passed 30 checks after the partial
artifact-binding fact repair. Independent literal review confirms the specified matrix and immediate
effective-input readmission. Evidence: `evidence/studio/M1-readiness/T018-successor/`. This raises
component completion to 19/100; Windows, admitted live integrations and all milestone gates stay open.

T029/T030 owned components are complete after the 466-test backend and 21-check browser/performance
cohort on unchanged source, with independent reader/UI review. Component completion is 21/100.
T028 remains open for explicit restriction/private-log and advancing-producer/slow-consumer gap
fixtures; T026 expired-cursor resynchronization remains open. These concrete software obligations
are not hidden behind Windows/hardware blockers. See `evidence/studio/release/linux-evidence-query-2026-10-25/`.

Clean product candidate 829d428 additionally passed prepared-cache offline package installation,
startup, browser-index serving, Unicode persistence and public compilation. Its 86-file clean manifest
and archive digest are retained with the final466/21 cohort; publication/CI outcomes are separate.

T028 owned fixture component is complete after explicit private-log exclusion and advancing-producer/
slow-consumer evidence, 28 focused stream cases and 493 full backend tests on unchanged backend source,
with independent literal review. Component completion is 22/100. T026 remains open: current focused
browser successor is 18 passed/4 failed; the full browser/performance gate has not passed. Both early
modal-input cases and reserved-control-slot boundaries have successor proof; creation/input/screenshot
latencies and the native expiry timing window remain recorded failures under observed host I/O stalls.
T025/T027 retain their concrete pending receipt/control-operation/failure-view obligations. See
`evidence/studio/release/linux-stream-recovery-2026-10-25/candidate-verification.json`. No milestone
or Windows/physical/live-provider acceptance is claimed.

Control receipts successor: fresh-host push CI for fb8ddb6 failed the native expiry check because one
history read raced a journal append; bounded reader re-acquisition repairs it. Durable Start/Stop/Cancel
receipts, two-tab/lost-ack/close-reopen browser cases, a canonical accepted-command `command.failed`
producer, capability-aware controls and operation/ownership views are implemented with independent
review. 499 backend tests and the 44-check Linux browser/performance gate pass. T025/T026/T027 stay
open (both-native repetition, T025 dependency, AC environment clauses); completion remains 22/100. See
`evidence/studio/M1-control-receipts/`.

T031/T032 owned components are complete: evidence-linked explanation 1.0 for runs and preflights keeps
facts, consequences, unconfirmed hypotheses, unknowns and closed next actions separate, with no-traffic
ambiguity and liveness-only health. Independent review found nine defects, all repaired; 531 backend
tests and 47 browser/performance checks pass on an unchanged candidate. Component completion is 24/100.
Live failure repetition, communication-link loss from an admitted provider and AC environment clauses
remain open. See `evidence/studio/M1-diagnostics/`.

T045/T046 owned components are complete: revision records with verified content copies, graph undo/redo
as continuity-checked restore transactions, explicit recovery that preserves changed or unreadable
sources and sidecars first, and bounded per-tab autosave. Independent review found six defects, all
repaired; 547 backend tests and 51 browser/performance checks pass on an unchanged candidate. Component
completion is 26/100. Per-platform locking/case behavior and Windows exchange remain T048. See
`evidence/studio/M2-revisions/`.

T043 owned component is complete: node-placement grouping as a keyboard tree, presentation-only canvas
frames and node-aware layout, named ports, and System › node › element › definition drill-down.
Independent review found eight defects and the first full run two browser regressions, all repaired;
547 backend tests and 54 browser/performance checks pass. Component completion is 27/100. See
`evidence/studio/M2-structure/`.

T051 owned component is complete: an instance wizard keeps definition, identity, role/placement, typed
configuration and realization separate and commits existing XDL kinds atomically through `add_element`
and the new `add_binding` edit. Independent review found seven defects, all repaired; 567 backend tests
and 56 browser/performance checks pass. Component completion is 28/100. See `evidence/studio/M2-wizard/`.

T052 owned verification is complete: representative controller, neutral service, device/sensor/
actuator/model and observer creation; malformed artifact versions and non-admitted XDL versions; and
inert implementation registration without build, flash, execution, file changes or origin requests.
Four silently ignored HTML input patterns were repaired with a guard test. 575 backend tests and 60
browser/performance checks pass. Component completion is 29/100. See `evidence/studio/M2-catalog/`.

T047 owned component is complete: the draft revision and the selected run's immutable snapshot are
shown together with a divergence comparison of the executed run inputs, navigation to elements, draft
sources and verified frozen inputs, and canvas badges. Independent review found six defects, all
repaired; 575 backend tests and 64 browser/performance checks pass. Component completion is 30/100.
See `evidence/studio/M2-run-overlay/`.

T053 is complete: connection fixtures with declared expected semantics and contract tests. Connection
admission 1.0 (ADR-0014) and the Connections view progress T054/T055, which stay open because no
provider or profile admits converter, causality or coupling contracts. 599 backend tests and 66
browser/performance checks pass. Component completion is 31/100. See `evidence/studio/M2-connections/`.

Later completions (2026-10-26):
- **T015, T061:** onboarding/import/parameter scenarios and exact profile discovery
  (`evidence/studio/M1-onboarding/`).
- **T016:** project dependency and unresolved-content inspection (`evidence/studio/M1-projects/`).
- **T057:** deployment resolution 1.0 (ADR-0015; `evidence/studio/M2-deployments/`).
- **T054:** owned connection contracts with real execution (ADR-0016;
  `evidence/studio/M2-connection-contracts/`). This supersedes the T053 note above: the reference
  provider now admits a declared linear converter and unit-delay causality that it executes. Coupling
  contracts stay unadmitted.
- **T058, T059:** closed after T054 (`evidence/studio/M2-deployments/`,
  `evidence/studio/M2-deployment-forms/`).
- **T055:** flow-contract form and relations by kind (`evidence/studio/M2-relations/`).
- **T056:** declared, resolved and observed communication projections
  (`evidence/studio/M2-communication/`).
- **T062:** owned inert domain presentation (ADR-0017; `evidence/studio/M2-profile-presentation/`).
- **T063:** profile and architecture checks with dependency direction (`evidence/studio/M2-profiles/`).
- **T070:** physical-provider contract fixtures, independently audited with six detected mutations
  and passing controls (`evidence/studio/M3-physical-contracts/`); 776 backend and 75 browser/performance
  checks pass. Fixture task complete; live physical acceptance remains blocked.

The current count is in `traceability.json`.

T049 and T060 are complete: catalog/wizard and profile contract cases with fixtures. Review found
several first-draft tests passing for unrelated reasons; they were rewritten, and preflight now
reports unadmitted (`PROFILE_UNRESOLVED`) and redefined (`PROFILE_CONFLICT`) authored profiles.
618 backend tests and 66 browser/performance checks pass. Component completion is 33/100. See
`evidence/studio/M2-profiles-catalog/`.

Linux-only partial checkpoint (2026-10-26): T038/T067 now retain separate 1024×768 and 1440×900
keyboard/focus/status journeys and passing 30-repetition canvas/history distributions
(`evidence/studio/M1-operability/`, `M2-operability/`). T023's executed Linux recovery cases and
remaining direct regression gaps are mapped in `M1-linux-reconciliation/`; T001's installed XDL
checksums match the selected baseline (`M0-linux-baseline/`). All four tasks stay unchecked; native
Windows remains held and no acceptance gate is inferred from these partial results.

M3 owned successor (2026-10-26): T072's read-only canonical inventory/binding observations
(ADR-0018) and T076's hybrid substitution/loss fixtures are complete. Independent reviews,
mutation controls and the unchanged 851-backend / 77-browser-performance cohort are retained in
`evidence/studio/M3-assets/`, `M3-hybrid-contracts/`. T073 has stronger registry failure/restart
fixtures but stays open for positive HTTP authority; T074 is behind Windows-held T023. T023's
three direct identity/shutdown fixture gaps are repaired, with native Windows still open.
Both CI failures on abd5acc are retained: duplicate project names exposed a retention-test selector
assumption; the successor scopes actions by exact project ID and passes the full regression.
Component completion is 47/100; no milestone is accepted.

Committed b2cf71a passed both native Ubuntu 24.04 CI jobs and a clean local package extraction smoke.
The latter uses resolved physical cache/tool/temp paths; failed logical-symlink-path attempts and
successful controls with both Python interpreter choices are retained in `M3-assets/package/`.

Linux diagnostic operability successor (2026-10-26): T038/T067 remain unchecked. Eight native
Tab/Enter journeys at both required viewports now verify real source-error recovery, recorded
clock/gap/partial-evidence diagnostics, actual stale-plan Recheck and held-response navigation;
artifact/lost-ownership/failed-cleanup transport fixtures are explicitly labeled. Repaired contrast,
lost diagnostic focus, stale Start/Recheck and obsolete readiness response handling. All 26 selected
text pairs pass the scoped 4.5:1 check (minimum 4.5919), and the final full 85-check browser successor
passes with unchanged source. Backend/services/scripts/Python tests are byte-identical to the passing
851-test b2cf71a cohort, not rerun here. Separate final-source viewport performance refresh and
independent review are retained in `evidence/studio/M1-accessible-diagnostics/`. Native Windows,
assistive-technology and complete accessibility acceptance remain open; component count stays 47/100.
Clean product commit e6c9de0 passed a fresh offline Linux package extraction with the tested frontend,
native startup/UI, Unicode persistence and authoritative compilation; receipt and clean 98-file
manifest are under `M1-accessible-diagnostics/package/`. Fresh-host CI remains a separate outcome.

Linux shell operability successor (2026-10-26): T038/T067 stay unchecked. Four native keyboard
journeys at both required viewports verify actual login HTTP 401 feedback/association and edit recovery,
all navigation destinations/current state, labelled project creation/Escape focus return and real
busy-response observation. Fixed 18/24 initial selected text contrast failures, navigation semantics,
login descriptions/invalid state and a real layout defect that pushed focused Settings below the
viewport on tall Environment content. All 24 selected shell text pairs pass (minimum 4.5204), and the
full 89-check browser successor passes unchanged source. Independent review and original failures
are retained in `evidence/studio/M1-shell-operability/`. Backend 851 is inherited byte-identically,
not rerun here. Windows, actual assistive-technology and full accessibility acceptance remain open.
Final shell-source performance refresh passed: 30 repetitions after one warm-up per viewport,
selection p95 27.9/27.1 ms, open-validation 1679.4/1780.1 ms and history 446.6/447.1 ms. Raw distributions
and authoritative model validation outcomes are retained separately. Both earlier e6c9de0 product
CI jobs and c4e31f6 metadata CI jobs passed; they predate this shell source.
Clean shell product 944a875 passed fresh offline native Linux package extraction, startup/UI, Unicode
persistence, authoritative compilation and owned shutdown; receipt/clean 98-file manifest and tested
frontend byte comparison are in `M1-shell-operability/package/`. Fresh-host CI is recorded separately.

T001 descriptive baseline successor (2026-10-26): added the plan-required
`config/platform-compatibility.json`, with selected immutable source/package/schema/lock identities,
actual limits and separate descriptor/native-host evidence. The live compatibility set stays null;
Windows is held, its owned I/O gap is source-inspected, and SADS allocation claims no satisfaction.
The contributor gate now checks recorded facts against fixed installed/source/evidence inputs without
provider operations or runtime authority. Independent review's missing/failed-receipt guard was repaired;
18 controlled rejections and 18 restored controls pass. Evidence: `M0-compatibility-manifest/`. T001
remains unchecked and component completion remains 47/100, with no milestone accepted.
The fresh unchanged-source contributor gate passed 851 backend tests plus baseline consistency,
architecture and spec structure. Prior 89 browser checks and compiled UI bytes remain applicable by
exact unchanged-source comparison; no browser rerun is claimed for this descriptive artifact.
Clean 13ff409 passed fresh offline native Linux package extraction, startup/UI, Unicode persistence,
authoritative compilation and owned shutdown. Its clean 100-file manifest includes the descriptive
baseline and checker; archive hashes and tested UI bytes were verified. See the dossier's package/.

Linux wizard/history successor (2026-10-26): T038/T067 stay unchecked. Eight native keyboard
journeys at both viewports verify definition/identity/placement/realization choices, one atomic
instance+binding transaction, unchanged reusable definition bytes, exact source Undo/Redo through
Enter and toolbar shortcuts, and authoritative validation without a run. Repaired focus loss and
late history completion reopening a departed project or replacing a newer tab head; counterchecks
retain deliberately moved focus and a newer same-project edit. ADR-0013 documents the client
completion amendment. All 97 full browser checks and the separate final-source performance refresh
pass unchanged source; 851 backend tests are inherited through exact unchanged-source comparison,
not rerun here. Raw results/reviews/failures are in `evidence/studio/M2-keyboard-instance/`. Native
Windows and complete accessibility/assistive-technology acceptance remain open; count stays 47/100.
Clean 70a13a1 passed the fresh offline native Linux package smoke: startup/UI, Unicode persistence,
public compilation and owned shutdown. All archive/file hashes, clean 100-file manifest and tested
frontend bytes are verified under `M2-keyboard-instance/package/`. Fresh-host CI remains separate.

Linux keyboard connection successor (2026-10-26): T038/T067 stay unchecked. Two keyboard journeys
at both required viewports reproduce and repair browser/backend flow-ID grammar drift, with
associated instructions/native constraint focus, independent backend HTTP 422 rejection, exact
successful edit/revision, complete topology and other-document preservation, authoritative
validation and unchanged project run set. Full 99 browser checks pass unchanged runtime; the
review-added complete-flow assertion passes both final focused checks, with exact test-only
equivalence proof. Final-source two-viewport performance refresh passes. Windows, actual
assistive-technology assessment and full acceptance stay open.
Evidence: `evidence/studio/M2-keyboard-connections/`; component count 47/100, no milestone accepted.
Clean e76b969 package smoke also passes; clean 100-file manifest, archive/file hashes and tested UI
bytes are verified under `M2-keyboard-connections/package/`. Native Windows remains held.

Linux keyboard deployment successor (2026-10-26): T038/T067 stay unchecked. Eighteen keyboard
journeys at both viewports verify clone/resource/time-mapping authoring and removal, exact four
successful revisions/requests, complete intended clone spec and unchanged original document
bytes, authoritative validation and no new run. Repairs stop late Home reopening/selection
replacement, restore removal focus and preserve newer heads, moved focus and changed variants.
Review-reproduced explicit-selection fallback and same-revision readiness dismissal are repaired.
Final 117 browser checks and separate performance refresh pass unchanged source; backend 851 is
inherited by exact unchanged-input proof. Extra declaration fixtures establish no runtime,
reservation or clock-accuracy support; the ready lane uses the exact admitted reference. Windows,
actual assistive-technology assessment and full acceptance remain open.
Evidence: `evidence/studio/M2-keyboard-deployment/`; count 47/100, no milestone accepted.
T057/T058/T059 component traces also retain the ADR-0015 client-completion amendment and final
regression; their completed component status is unchanged.
Clean 1c8e937 package smoke passes; clean 100-file manifest, archive/file hashes and tested UI
bytes are verified under `M2-keyboard-deployment/package/`. Native Windows remains held.

Linux parameter completion successor (2026-10-26): T038/T067 stay unchecked. Twenty-eight keyboard
checks at both required viewports verify native range recovery, typed authoritative save,
current acknowledgement/focus, newer/reverted/other-field draft preservation, current/departed
real stale failures, same-value numeric normalization, project isolation, delayed presentation
regrouping/focus, exact newer readiness ID and unchanged newer history. Full 145-check browser
and separate performance pass unchanged application/test source. ADR-0013 records generic
completion and field generations. Backend 851 is inherited by exact unchanged-input proof.
No live mutation/Start; Windows, actual assistive-technology and full acceptance remain open.
Evidence: `evidence/studio/M1-keyboard-parameters/`; count 47/100, no milestone accepted.
T015/T017/T042/T045/T062 component traces retain the ADR-0013 amendment without changing their
completed statuses.
Clean f04f6cd package smoke passes; clean 100-file manifest, archive/file hashes and tested UI
bytes are verified under `M1-keyboard-parameters/package/`. Native Windows remains held.

Linux source completion successor (2026-10-26): T038/T067 stay unchecked. Native source successor: 26 keyboard checks at both viewports verify exact authored PUT/Undo/Redo, associated guidance and focus, held real completion preserving navigation/newer history/drafts/readiness, current/departed actual 412 conflicts with explicit comparison/retry, UTF-8 recovery bound and actual 413 refusal, and scoped browser-storage read failures preserving unread cache. Full 171 browser and separate performance pass unchanged application/test inputs; backend 851 inherited by exact unchanged-input proof. ADR-0013 records source completion/recovery. No Start/external-file adoption/live mutation in the focused slice; Windows/actual AT/full acceptance remain open.
Evidence: `evidence/studio/M2-keyboard-source/`; count 47/100, no milestone accepted.
T017/T042/T045/T046 traces retain the source amendment with completed component statuses unchanged.
Clean 7ec222b package smoke passes; clean 100-file manifest, archive/file hashes and tested UI
bytes are verified under `M2-keyboard-source/package/`. Native Windows remains held.

Linux source-recovery successor (2026-10-26): T038/T067 remain unchecked. Native source-recovery successor: 38 native keyboard cases at both viewports verify real adopt/restore/unreadable recovery, exact requests/canonical and preserved backup bytes/digests, focus and project identity initialization, held completion preserving navigation/newer history/readiness/deliberate focus, repeated pending Enter and actual current/departed stale refusals. History HTTP/shape/window/absence fixtures distinguish unknown from observed absence and retry the actual history endpoint. Full 209 browser and separate performance pass frozen source/compiled/fixed inputs; backend 851 inherited by exact unchanged 164-input proof for the UI candidate. ADR-0013 records recovery completion. No Start/live/physical action; Windows/actual AT/milestone gates remain open.
Evidence: `evidence/studio/M2-keyboard-source-recovery/`;47/100, no milestone accepted.
T016/T045/T046 component traces amended without changing completed statuses.
Clean 21460a3 package smoke passes, with clean 100-file hash/manifest, archive and tested UI-byte
proof under `M2-keyboard-source-recovery/package/`; native Windows remains held.

T002 CI scheduling amendment: actual 25-minute cancellations motivate 45-minute native Ubuntu24 job budget.
All other parsed workflow semantics and 100 packaged files are identical; no per-test limit changes.
Evidence: `evidence/studio/native-ci/ci-budget-amendment/`. T002 stays in_progress; Windows held.

Linux project-context successor: 24 new native keyboard cases plus 38 recovery counters and full 233 browser checks pass; separate performance/type/build/architecture/compat/spec pass. Application/compiled/runtime/performance inputs match, all inputs stayed frozen within each run, and one unrelated display-test setup difference has exact file/diff control plus affected retest. The prior full 232/1 remains failed. Active rendered identity stays distinct from requested load/recovery target; newer source/parameter drafts and actual save acknowledgements survive foreign recovery and late reads, creation and startup. Latest creation intent wins; actual backups/documents/run sets preserved. Delayed import is source-reviewed only. Backend 851 inherited via 163 exact unchanged inputs plus unchanged-command CI scheduling control; no local backend rerun. Evidence evidence/studio/M2-project-context/. T038/T067 stay partial; Windows/actual AT/milestone gates remain open.

Clean e82b511 native Linux offline prepared-cache package smoke passed; all 100 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Linux profile-binding successor: 24 native keyboard cases at both required viewports, full 257 browser and separate performance 2 pass all 268 identical frozen source/compiled/fixed inputs. Discovery failures/malformed/duplicate/incomplete responses stay unknown with retry; empty success is a labelled observation. Additive exact lock submission uses synchronous pending protection and direct authoritative Project acknowledgement; normal Workspace/exact-notice focus, newer selection/focus/Home/head/history/readiness, actual current/departed412 and foreign recovery preserving a newer profile draft are verified. Exact canonical documents/locks/sidecars/compiled plan/provider/run scope retained. Scoped onIntent changes interaction sequence only. ADR0013/17 amended; all reds/fixture corrections/review retained at evidence/studio/M2-keyboard-profile-bindings/. Backend 851 inherited by 163 unchanged inputs plus CI scheduling control; no local backend rerun. T038/T067 remain partial, 47 completed, no milestone accepted; Windows/actual AT/live/hardware gates stay open.

Clean 2ea4ec5 native Linux offline prepared-cache package smoke passed; all 100 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Linux read-only inventory successor: partial T075 consumes T072 public observations through the preserved LabView export. Final 36 native keyboard journeys, full 293 browser and separate two-viewport performance pass all 272 identical frozen source/compiled/fixed inputs. Inventory completeness/diagnostics, actual firmware/identity, declared OS/scope, availability/permission/readiness, bounded independent pages, actual empty refresh, labelled HTTP/shape failures, departed read suppression and guarded focus are verified. Missing physical declarations remain unconfirmed and Unicode code-point bounds match the backend. Focused checks perform zero mutative requests and preserve actual inventory/project/run lists. Reservation response UI remains behind unchanged unavailable backend admission; no physical provider, durable reservation integration or device operation is admitted. ADR0018 amended; initial four reds, two physical-declaration reds, two Unicode reds, the interrupted full run, earlier passing cohorts, root implementation review and measurements retained in evidence/studio/M3-inventory-observations/. Backend 851 inherited by 163 exact unchanged inputs plus CI scheduling control. T075/T038/T067/T097 remain partial; 47 completed, no milestones; Windows/actual AT/live-device gates remain open.

Clean 443b895 native Linux offline prepared-cache package smoke passed; all 100 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Linux physical-placement successor: partial T075 adds revision/Deployment-scoped authoritative read-only inspection. Final 118 targeted journeys (46 placement, 36 inventory, 20 deployment and 16 source), full 339 browser and separate performance 2 pass all 276 identical frozen source/compiled/fixed inputs. Actual invalid/empty/unreadable/stale source observations, explicit reopen, obsolete project/variant/revision/Home replies, pending repeats and focus/dialog guards are verified. Labelled matched Unicode metadata, malformed contexts/authority and 1000-binding/50-row pages cannot grant admission. Invalid-source inspection uses only a unique authored display identity; execution/authoring remain on validated variants. Scoped resolution-table wrapping repairs reproduced 1024 overflow. Canonical Projects/run sets remain unchanged during inspection; one newer-revision case performs its expected source save before monitoring the late GET. All failures, the project-local document-ID fixture correction and first-full 338/1 source-setup timeout are retained at evidence/studio/M3-physical-placement-ui/. The bounded real-PUT observation helper keeps every focus/source assertion unchanged; no application or performance threshold changed. Backend 851 inherited via 163 exact unchanged inputs plus CI control; no local backend rerun. T075 remains partial, 47 completed, no milestones accepted; Windows/AT/physical/reservation gates remain open.

Clean 6d21e8f native Linux offline prepared-cache package smoke passed; all 100 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Linux scenario/evidence timeline component: fresh 878 backend tests, 27 targeted browser checks, full 365 browser and separate two-viewport performance 2 pass. All 270 selected source/test/build/lock/config/ADR inputs are identical across and within final browser stages. Current-draft clock/unit authoring and selected frozen-run intent/recorded/evaluation inspection remain separate. Frozen typed definitions are readable before evaluation with no jobs created; actual pass/fail/indeterminate and numeric metric results retain definition/evidence/evaluator pins. Valid unfinished/interrupted null coverage stays unknown without hiding verified recorded rows; completed-result and verdict rules remain strict. Exact large ticks, gaps, unsupported clocks, real 210-sample pages/stale cursors, late read/focus and newer conditions/item/removal drafts plus actual412 are verified. All red/interrupted cohorts, required-height correction, pending-state repair, labelled fixtures and37-assertion readiness-fixture proof are retained at evidence/studio/M4-scenario-timeline/. This does not admit broader provider fault/recovery schedules, native Windows, actual AT or complete M0–M4 acceptance. T084/T088/T097 remain partial;47 tasks complete, no milestones accepted.

Clean 08022a4 native Linux offline prepared-cache package smoke passed; all 101 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Linux finite campaign component: fresh 881 backend, 42 focused native browser, full 379 and separate two-viewport performance 2 pass with 276 selected source/test/build/lock/config/ADR and compiled assets identical across/within final browser stages. Authoritative preview without allocation, explicit budgets/policy, immutable child inputs, retained history, actual failure policy/pending cancellation and delayed real acknowledgements preserve canonical inputs and newer intent. Versioned verified frozen provenance remains separate from unknown/invalid snapshots and child observations. Supplemental actual native known-active campaign backend crash/restart preserves worker PID/birth and immutable child/snapshot identities with no duplicate runs; a separate durable-claim/no-Start-receipt crash stays unknown/pending without replay. All historical failures and labelled history/provenance fixtures are retained in evidence/studio/M4-campaign-workflow/. This is partial Linux owned-reference progress, not native Windows, actual AT, seed/physical provider or full M0–M4 acceptance; statuses remain 47/43/10 and zero milestones accepted.

Independent T091 public-API probe on the frozen campaign candidate reproduced HTTP200/compatible true for an unverified stored snapshot after controlled metadata tampering; canonical journals/managed files remain unchanged and metadata is restored. A one-call managed-verification repair is now applied and passes29 focused main checks plus the fresh881 suite. Full comparison/replay scope remains pending; a subsequent labelled fixture-only window/observer probe has1 control pass and7 failures for missing/different/invalid bounds or absent observer identity. An actual three-run API probe also fails for unequal complete windows; the reviewed signed-tick isolated successor passes12 API/fixture cases but is not applied to main. Evidence: evidence/studio/M4-campaign-workflow/follow-on-comparison/.

Clean 86d6647 native Linux offline prepared-cache package smoke passed; all 102 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Linux recorded comparison component: fresh 932 backend,48 focused native browser, full397 and separate performance 2 pass with286 identical selected source/test/build/lock/config/ADR and compiled UI inputs. Frozen model/deployment/parameter/artifact/profile/provider/capability/clock/compiler facts and original numeric results remain separate from lifecycle/cleanup/verdict, current drafts and unavailable facts. Compiled observer identity, canonical integrity, quantity/clock/uncertainty/resolution, original gap counts and exact signed complete windows gate pairing. Actual equal/unequal/running reference cases and native keyboard report/playback/preflight boundaries are distinct from labelled post-reader/transport fixtures. Owned native launch and bounded identity-matched terminal reacquisition, page-before-reconciliation and exact-input admission caching retain strict denied/reused/mismatched identity refusals and independent run verdicts. Late real reads preserve newer baseline/Home/focus. Evidence: evidence/studio/M4-recorded-comparison/. Complete task dependencies, native Windows, live provider, actual AT/human and full M0–M4 acceptance remain open; counts47/43/10 and zero accepted milestones unchanged.

CI job scheduling budget amended45→75minutes after both82c7f86 jobs were cancelled at their45-minute limit during browser checks; package stages did not run. Parsed workflow proof preserves all other semantics and283 source/compiled plus215 backend inputs at the original scheduling amendment; later product repairs require the new286/218 maps and fresh checks. The affected compatibility checker passes. New candidate CI remains pending. Evidence: evidence/studio/M4-recorded-comparison/ci-budget-amendment/control.json.

Clean 9a0f189 native Linux offline prepared-cache package smoke passed; all 104 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Frozen rerun UI successor: actual delayed native acknowledgements no longer override newer Model/results-tab/focus/run selection or annotation intent. Existing15-second acknowledgement budget bounds POST/operation/child reads; exact source/operation/snapshot/child/project/scope checks and same-key retry preserve one owned child. Fresh37 affected browser and performance2 pass with289 identical inputs; backend932 inherited through217 unchanged inputs plus ADR-only amendment. Previous full397 is historical9a0f189; full413 is collected but NOT_RUN here. Original red, isolated proposal/errors and main proof remain retained in evidence/studio/M4-frozen-rerun-context/ and prior follow-on-rerun history. T091/native Windows/AT/human/provider/full milestone gates remain open; counts47/43/10 unchanged.

Clean 2405087 native Linux offline prepared-cache package smoke passed; all 104 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Frozen-input inspection successor: actual delayed native snapshot replies preserve newer run/view/tab/focus/dialog and run-selection round trips. Exact selected snapshot/project and known revision/digests, verified source maps, bounded30-second read and explicit unavailable complete authored inputs keep inspection read-only. Fresh69 affected browser and performance2 pass with292 identical inputs; backend932 is inherited via217 unchanged inputs plus ADR-only amendment. Prior7dd8 push/PR CI freshly passed932 backend/full413 browser/package smoke; current444 is collected NOT_RUN locally. Original red, failed/precondition cohorts and corrected31 probe retained at evidence/studio/M4-frozen-input-inspection/. T091/Windows/AT/human/provider/full milestone gates remain open; counts47/43/10 unchanged.

Clean b38a5a6 native Linux offline prepared-cache package smoke passed; all 104 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Rejected rerun recovery successor: actual owned capacity rejection previously trapped later requests on the same terminal operation after capacity release. Verified context/scope/no-child/non-retryable rejection now settles only its own stored key; a later explicit click requests fresh admission. Newer-tab keys and failed/unknown/malformed/contradictory receipts retain their identity. Fresh 69 affected browser checks and performance2 pass with 294 identical inputs:18 new rejection,31 inspection,16 prior rerun and4 shared workflows. Backend932 is inherited via217 unchanged inputs plus ADR-only amendment; prior7dd8 full413 CI is historical and current462 is collected NOT_RUN locally. Original red and separate2/18 successors retained at evidence/studio/M4-rerun-rejection-recovery/. T091/Windows/AT/human/provider/full milestone gates remain open; counts47/43/10 unchanged.

Clean 3d99287 native Linux offline prepared-cache package smoke passed; all 104 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Native campaign worker-failure successor: fresh934 backend tests pass with296 unchanged inputs, including two actual Linux worker failures at an owner/PID/birth/argv-verified kernel sleep point. stop_on_failure cancels the pending child; continue admits and executes the next child. Worker exit1, failed lifecycle, unknown cleanup, partial prefix-verified evidence and null verdict remain distinct. Canonical snapshots/journal and same-key retry identities are preserved. Application/UI code is unchanged; prior69/performance2 is inherited via293 unchanged inputs plus ADR-only change, with a backend test and guide added. Known4c CI push443/1 wizard failure, matching focus red and isolated proposal remain separate; no fullGUI/nativeWindows/launcher-restart/delegation/physical/milestone acceptance. Evidence: evidence/studio/M4-campaign-worker-failure/. Counts47/43/10 unchanged.

Clean b355c4c native Linux offline prepared-cache package smoke passed; all 104 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Supplemental campaign delegation recovery: two actual native Linux backend crash/restart probes pass with298 selected inputs unchanged. An explicitly labelled test-only pause holds campaign acknowledgement after real Start and worker launch; durable Start receipt, exact PID/birth/argv/owner and original snapshot are verified before killing only the owned backend. Normal launcher restart recovers the same child/run while active or already terminal, schedules only pending work, preserves canonical project/snapshot and creates no duplicate run. Terminal-lane worker files/journal are unchanged across restart. Initial wrong fixture parameter is correctly rejected and retained separately. These two probes are separate from934 pytest and the still-running browser pipeline; no worker-failure/arbitrary crash/Windows/provider/full-matrix or milestone acceptance. Evidence: evidence/studio/M4-campaign-delegation-recovery/. Counts47/43/10 unchanged.

Further native campaign delegation recovery: two failed-worker policy lanes pass after the owned backend crash. Exact PID/birth/argv/owner and actual Linux sleep-point checks precede SIGINT to only its original worker; normal launcher restart retains the failed child and durable Start receipt. Continue executes one pending successor; stop_on_failure cancels pending work without another run. Reader verified_prefix, independent journal hash-chain/error checks, unknown cleanup, partial evidence and null verdict remain distinct; terminal files/journal and canonical Project/snapshot are unchanged. Four final supplemental native subprocess lanes total, separate from934 pytest and the running browser pipeline; initial pause fixture and scope remain explicit. Evidence: evidence/studio/M4-campaign-delegation-recovery/. Counts47/43/10 and milestones unchanged.

Parameter presentation focus successor: late actual inert metadata now preserves the focused enabled Apply button as well as its value control through regrouping, using the same semantic identity and guarded BODY/no-modal restoration. Newer focus/dialog/Home takes precedence. Fresh48 affected/full474/separate performance2 pass on298 identical inputs; original wizard/history assertions stay unchanged. Twelve new native-keyboard cases use unmodified actual HTTP200 metadata, verify exactly one canonical edit or unchanged original documents, and create no run. Backend934 is inherited through exact unchanged backend/Python inputs; prior39d8 CI932/full462/package and failed4c push443/1 remain separate historical outcomes. Evidence: evidence/studio/M1-parameter-presentation-focus/. Windows/actual AT/human/provider/full gates remain open; counts47/43/10 and zero accepted milestones unchanged.

Clean 5736276 native Linux offline prepared-cache package smoke passed; all 104 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Permanent native delegation-recovery regression: baseline full938 backend tests pass, followed by final4 affected cases after broadening the existing final PID/birth assertion from failed-only handling to all modes. Every prior assertion and exact fault-fixture string remain; all other934 tests and runtime inputs are byte-identical. No final single-command full938 rerun is claimed. Actual unchanged native workers and ordinary launcher restart preserve original child/run/worker identities, base/child snapshots, Project, terminal journal and same-key deduplication across active/terminal and both failed-worker policies. Initial backend pause and Linux sleep-point fault scope are explicit. All299 final inputs stay unchanged. Prior48/full474/performance2 is inherited via297 identical of298 inputs plus non-executable ADR20 change and one backend-only test. Evidence: evidence/studio/M4-campaign-delegation-conformance/. Windows/AT/human/provider/full matrix and milestone gates stay open; counts47/43/10 unchanged.

Clean be4d7e1 native Linux offline prepared-cache package smoke passed; all 104 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Lab lease-knowledge repair: confirmed released/expired records survive restoration; typed uncertain reservation acknowledgements retain durable unknown intent; unknown/terminal authority refuses before provider inventory contact. Six added registry-only cases preserve all existing test AST nodes. Original six-case red is five failures plus one definite-busy control; final fresh944 backend and83 affected browser checks pass with300 identical selected inputs. Older full474/performance2 results are historical, not new full GUI/performance coverage for changed backend source. Production provider inventory remains empty and physical mutations unadmitted; positive HTTP reservation authorization and durable production backing remain unfinished. Evidence: evidence/studio/M3-lab-lease-knowledge/. Counts47/43/10 and zero accepted milestones unchanged; Windows/AT/human/live-provider gates remain open.

Clean cc12f94 native Linux offline prepared-cache package smoke passed; all 104 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Configured reservation API foundation: typed native-host installation and independent exact principal/asset observe/stimulate/destructive grants use durable SQLite intent, pre-delegation operation/key identity, bounded provider callbacks, descriptor/asset pins and explicit fence inspection without reacquisition. Actual configured app routes/session/Origin/CSRF verify positive fixture scopes, concurrent clients, renewal/expiry, restart without replay, replacement refusal and persistence failures. Failed acknowledgement persistence disables in-memory owned authority; uncertain final recording retains operation identity. Private backup/restore refuses owned/unknown/corrupt/oversized lease state and preserves terminal history. Fresh full1055 backend/83 affected default browser/performance2 pass on316 frozen baseline inputs; then only generated static OpenAPI/TypeScript contracts change, with full build/affected API checks and all other314/Python/test/compiled bytes unchanged. Amendment and all reds/interrupted history retained in evidence/studio/M3-reservation-api/. No new full474 browser execution or new lab native-process-crash proof. Stock launcher remains unconfigured, physical runtime/commands/active-run renewal/reservation UI and actual provider/hardware/Windows/AT/human/SADS/full milestone gates remain unfinished or blocked. Counts47/43/10 and zero accepted milestones unchanged.

Clean e441980 native Linux offline prepared-cache package smoke passed; all 110 file/archive/manifest hashes and tested UI bytes verified with exact committed input binding. No Windows or milestone acceptance claim.

Prior f985eb3 CI is mixed: PR passed944 backend/full474 browser/package104; push passed944 backend but full browser failed472/2 in parameter-presentation response reads and its package was NOT_RUN. Exact outcomes are retained in evidence/studio/native-ci/ubuntu-24.04-f985eb3-mixed-runs.json. The disposed-response handler lifetime is under investigation; these prior results do not verify the new configured reservation API.

Presentation response-lifetime fixture repair: old f985 push CI failed two disposed response body reads (472 passed), while its PR passed474; both had944 backend and push did not package. A controlled owned native HTTP200 probe gates later actual bodies through finally and reproduces both disposal failures after the unchanged application assertions. Changing only cleanup to unrouteAll with behavior wait makes both controlled cases pass; the main test changes the same single line and fresh48 parameter/wizard browser checks pass with no skip/unexpected/flaky. All original focus/document/no-run assertions, status checks and thresholds remain byte-identical. No ignoreErrors or blanket catch is added. All other315 selected inputs and110 API product payloads match the verified e441 runtime; backend1055/previous default83/performance2/package110 are inherited through that exact unchanged executable evidence. Exact original CI callback timing was not captured; no current full474 is claimed. Evidence: evidence/studio/M1-presentation-route-lifetime/. Counts47/43/10 and zero accepted milestones unchanged; Windows/AT/human/provider/hardware/full gates remain open.


Reservation workspace successor: authenticated versioned request eligibility and owner-filtered local lease history keep grants, provider binding and physical runtime readiness separate. The browser defaults to observe and explicitly requests independently granted scopes, bounded renewal, release and original-fence reconciliation. It persists one pending identity per tab, retains same-key recovery across navigation/reload and refused retries, catches storage cleanup failure and guards late replies/focus. History expiry commits once; the actual20-asset counterexample performed20 writes before repair. Fresh full1068 backend/117 affected native browser (34 configured in-memory fixture plus83 existing default)/performance2 pass315 unchanged selected inputs, including313 source/compiled and2 inert ignored historical report controls. Existing inventory assertions/values/thresholds reconstruct exactly with only labelled-region locator scoping. History setup still executes51 actual reserve/release pairs; its preparation budget alone changed15 to60s after a retained setup timeout, with interaction/performance limits unchanged. Optional fixture shutdown call/timing observations were absent, so no raw callback trace or preparation timing is claimed;34 read-only SQLite snapshots privately retain actual durable outcomes instead. All development failures and qualifications are retained in evidence/studio/M3-reservation-workspace/ Current candidate remains uncommitted; clean package/full508 browser/push are not run for this UI. Connection tests, physical commands, automatic run renewal, actual hardware, held Windows, human/AT/SADS and independent milestone gates remain open. User requested stop after current verification; no new implementation/publishing activity started. Task states47completed/43in_progress/10blocked and zero accepted milestones remain unchanged.


Prior a12 CI terminal result: push passed1055 backend/full474 browser/package110; PR passed1055 backend but full browser failed473/1 in source-recovery-accessibility.spec.ts:770 (1440 unreadable-target context; expected Process control reference heading absent at10000ms), so PR package was not run. Exact mixed outcomes and failure are retained under evidence/studio/native-ci/ubuntu-24.04-a12c7c0-runs.json and ubuntu-24.04-a12c7c0-pr-failure.json. Root cause is not established; no new investigation or repair began after the user requested stopping. These older results do not verify the newer uncommitted UI or full508.


Clean reservation-workspace package successor on2026-10-28: product f921d52330a65db41cefff0f6981e10247fd6b18 passes fresh native Linux prepared-cache offline extraction/provision/start/UI/Unicode persistence/public compile/owned stop. All110 manifest/archive/file hashes and6 tested UI assets match;307 tracked inputs plus6 compiled inputs bind the1068/117/performance2 candidate, with2 inert ignored historical controls separately disclosed. ArchiveSHA42ddbc3d7a0bcab31381bbd0c6fbf52f992278ae2a8ed3794dbadcd5fcce01ab. Evidence evidence/studio/M3-reservation-workspace/package/. No new full508 browser, raw fixture callback/timing observation, Windows or hardware acceptance. Task states47/43/10 and zero accepted milestones unchanged.


Native fixture shutdown observation successor: pinned Uvicorn0.41.0 signal replay explains why an outer Server.run finally can lose the optional record. Requiring it reproduces2 native teardown failures after application assertions. The fixture preserves/wraps original ASGI lifespan, records after original shutdown before replay, and requires closed/bounded callback observations; setup failures propagate. Fresh34 configured native journeys pass with34 actual raw fixture records, including51 real history acquisitions in each pagination case. Only tests/e2e/lab-fixture.ts and tests/fixtures/providers/physical/browser_host.py change; all110 customer payloads and production/backend/UI/performance bytes remain identical, preserving1068/default83/performance2 and clean f921 package scope. No new full508/hardware/Windows/AT/milestone acceptance. Old absent records remain qualified. Existing a12 recovery CI failure remains unexplained despite its2 unchanged current native cases passing. Evidence evidence/studio/M3-fixture-shutdown-observation/. Counts47/43/10 and zero accepted milestones unchanged.

T073/T074 native restart supplement: two actual Linux backend SIGKILL/restart probes and
two permanent pytest cases pass with unchanged159 published backend/fixture/lock inputs.
Confirmed and lost-ack leases remain unknown after volatile provider-state loss; same-key
receipts preserve identity, renewal refuses and explicit inspection never reacquires.
The new Python-only test changes none of the315 frozen browser inputs. Evidence:
`evidence/studio/M3-native-reservation-restart/`. External-provider persistence, in-flight
delegation crashes, active-run renewal/loss, actual hardware and held Windows remain
open. T073/T074 stay unchecked; counts47/43/10 and zero accepted milestones are unchanged.

T073/T074 in-flight native interruption supplement:107 focused contract/registry/HTTP/native
tests pass on319 inputs frozen before/after, including3 new boundary crashes and2 prior
volatile-provider crashes. Exact original operation/reservation identity survives; retries
never reacquire and only explicit original recorded-fence inspection can restore ownership.
Provider continuity is a durable JSON fixture. Physical-command API distinctions, automatic
run renewal/loss, actual hardware and held Windows remain open; no task/milestone closes.
See `evidence/studio/M3-native-reservation-interruption/`. Publishedaf45890 PR CI reported
508 browser passes, then its75-minute job budget cancelled cleanup and skipped package;
the successor job budget is120 minutes with unchanged application thresholds, not yet run.


Current recovery-successor full516 verification ends515passed/1trace-claims UI failure;
performance is NOT_RUN. Backend annotationrevision2 committed while the row stayedrevision1.
Investigation is open; no failed run is represented as a pass and all task states remain.

Failure evidence retained at `evidence/studio/M2-recovery-default-followup-failure/`;
isolated observer-only1PASS is a countercheck, not closure. Original response timing
is uncaptured; performance/package successor remain NOT_RUN and all task states unchanged.

Run-read persistence repair: actual200 stable recorded-run reads performed421 unchanged SQL writes; canonical before/after comparisons now suppress all421 while preserving returned bodies and managed files. Every read still observes ownership, worker state, command outcomes, journal integrity and assessments; changed facts persist and changed-write errors still propagate. Five new regressions plus20 existing lifecycle/history/identity checks pass; original4red and passing persistence-failure control retained. Cold verification remainsabout5.34s and no broad latency or original trace-failure cause is inferred. The trace test adds only512-bounded metadata diagnostics with exact inverse to original assertions. Full1078 backend/73 affected/full516 browser/performance2 are pending on321 frozen inputs, so earlier515/1 stays failed and no fresh full1078 pass or package is claimed. Evidence: evidence/studio/M1-run-read-persistence/; ADR-0026.47/43/10 and zero accepted milestones unchanged; Windows/live/hardware/human/AT/SADS gates remain open.

Fresh run-read successor full backend1078 passes with321 inputs unchanged;
73 affected browser cases are running and full516/performance2 remain queued.
See `evidence/studio/M1-run-read-persistence/full-backend-verification.json`.
This does not close the historical515/1 UI failure, any task or milestone.

Fresh run-read successor affected-browser73 passes on321 unchanged inputs,
including trace-claims, annotation context and the full Studio workflow. Full516
is running and performance2 is queued. The older515/1 result remains historical
failed evidence; all task/milestone states remain unchanged.

Current implementation metadata now identifies the321-input working-tree successor,
fresh1078 backend/73 affected-browser passes and pending full516/performance/package.
Earlier code/package descriptions and the515/1 local failure remain historical
records. No task definition, dependency, status or checkbox changed.


Recovery-order controls are now retained as sanitized text: original controlled2 fail before/2 pass after; first six4pass/2fail before then6pass; both newer closed-Home-dialog viewport cases fail before modal tracking; current8 pass in fresh73 affected/1078 backend successor. Two-block App inverse exactly restoresaf45890 and the complete original source-recovery test file is unchanged. Full516/performance2 remain pending; original CI timing, interrupted235/279 and failed515/1 stay qualified. Evidence: evidence/studio/M2-recovery-default-initialization/. No task/milestone closure;47/43/10 unchanged.

Fresh combined successor verification passes1078 backend/73 affected browser/full516 browser/performance2 with321 source/config/compiled inputs unchanged across all stages. It covers App recovery/default/Home intent, current native reservation tests and changed-run-only persistence. Current full trace workflow passes with bounded metadata diagnostics; historical515/1 and exact original scheduling cause remain qualified. No individual timeout/assertion/performance threshold changed. Source is not yet a clean packaged commit. Evidence: evidence/studio/M1-run-read-persistence/final/ and evidence/studio/M2-recovery-default-initialization/. Counts47/43/10 and zero accepted milestones unchanged; native Windows/hardware/human/AT/SADS/full gates remain open.

Clean native Linux package verification for source 60291f4c986ec25bdafb510bf9ced8b6b01a351e passes prepared-cache offline extraction/provisioning, startup/UI, Unicode project persistence, public compilation and owned shutdown. All 110 payload hashes, archive digest and six tested UI assets match; 321 selected source/compiled inputs bind the fresh 1078/73/516/2 verification. Evidence: evidence/studio/M1-run-read-persistence/candidate-binding.json. Native Windows remains held, fixtures grant no hardware authority, and counts 47/43/10 with zero accepted milestones remain unchanged.

T075 observation backend foundation: separately installed native probes and exact observation grants, unchanged original lease descriptors/permissions, strict observe-only HTTP requests, durable same-key identity before delegation, bounded callback/late-result handling and owner-only closed results. All 307 focused Lab checks (67 new) pass with 328 selected inputs unchanged. One actual owned Linux backend SIGKILL after a fixture JSON contact and before acknowledgement preserves the original unknown receipt through configured and uninstalled restart without replay; a new explicit key remains distinct. The durable JSON counter is fixture evidence, not a surviving physical provider/device. Full backend1145 is running separately, UI/browser/current package are unfinished or NOT_RUN. Evidence: evidence/studio/M3-explicit-lab-observations/; ADR-0027. Task dependencies/statuses and counts47/43/10 with zero accepted milestones remain unchanged. Native Windows/hardware/driver/permission/clocks/stop and independent acceptance remain open.

Observation follow-up: the full1145 backend run finishes1144pass/1existing campaign terminal-file hash failure with328 unchanged inputs. Original sampled hashes were not retained. A controlled wrapper proves terminal state can be visible before a second updatedAt save; it does not identify the exact old differing bytes. Additive exact-worker exit/owner/state preconditions and retained before/after hashes preserve every original assertion/GATE_SOURCE/threshold; all four affected native campaign cases pass on328 successor inputs. Production worker/lifecycle source is unchanged; no fresh single-command1145 pass is claimed. Two native browser cases fail at the absent connection-options control; actual collection518/53 is not a full browser execution. Evidence: evidence/studio/M4-campaign-terminal-writer-precondition/ and evidence/studio/M3-explicit-lab-observations/followup-verification.json. UI/configured positive flows, current full browser/performance/clean package and independent/hardware/Windows gates remain open. Task counts47/43/10 and zero accepted milestones unchanged.

Published6183e5e push CI40681027149 succeeds:1078 backend/516 browser/package110 in45m12s; exact receipt evidence/studio/native-ci/ubuntu-24.04-6183e5e-push.json. This executes the120-minute whole-job configuration with original application thresholds. PR40681035414 is separately last observed in_progress; no pass inferred. These results precede the uncommitted observation API and campaign test precondition repair and cannot verify them. Counts47/43/10 and zero accepted milestones unchanged.

Connection-observation workspace implementation: authenticated principal and separately permitted binding checks, explicit observe-only requests, saved original identity across navigation/reload/storage faults, read-only owner operation inspection, bounded tab references and preserved clocks/unknowns/physical uncertainty.68 probe Python cases pass.46 final native browser checks pass with335 inputs unchanged;44 new and2 old required native shutdown witnesses retain28 fixture callback invocations andzero lease mutations. All original tests/thresholds unchanged. Development15/1result focus,70/94wrong-launcher/capitalization and163/1error-focus results remain retained; conditional result/error focus now follows DOM commit with all intent guards. Current full backend1146=PASSED, browser562=RUNNING, performance2=QUEUED; no current clean package or milestone accepted. Evidence: evidence/studio/M3-connection-observation-workspace/. Published6183e5e push andPR separately pass1078/full516/package110; PR mergeca944ca has the identical Git tree tohead but distinct archive identity. These earlier CI outcomes do not verify new335 source. Counts47/43/10 unchanged; native Windows/hardware/human/AT/SADS/full gates remain open.

Observation evidence correction (2026-10-28): current backend pointer now names the actual1146-pass XML; current browser46/0 is explicitly focused, full562 remains running and current performance2 remains queued. Older328-input foundation/initial UI2red and prior321-input performance2 retain historical scope. Two supplementary actual native browser checks preserve an existing Project response and complete frozen preflight snapshot bytes through explicit observation, with one fixture callback each and no run. These2 are separate from the unchanged main562 collection. Evidence: evidence/studio/M3-connection-observation-workspace/canonical-preservation/. Task statuses/dependencies and counts47/43/10 with zero accepted milestones are unchanged; Windows/hardware/independent gates stay open.


Fresh combined observation successor verification passes1146 backend/full562 browser/performance2 with335 source/config/compiled inputs unchanged across lint, collection and every execution stage. Zero failures/errors/skips/flaky outcomes. Focused46 and supplementary canonical2 retain separate reports and are not added to562. Actual native fixture permission/idempotency/owner/clock/navigation/focus/storage boundaries pass; original1144/1backend and15/1,70/94,163/1GUI failures remain retained. Evidence: evidence/studio/M3-connection-observation-workspace/final/. Source commit and actual clean113-file native Linux package remain pending. Counts47/43/10 andzero accepted milestones unchanged; nativeWindows held, actualhardware/human/AT/SADS/independent gates open.


Clean native Linux observation successor source 974c783ee602d18e597bbe66a5b55d734dcdc7f7 passes prepared-cache offline extraction/provisioning, startup/UI, Unicode project persistence, public compilation and owned shutdown. All113 payload hashes, archive digest and six tested UI assets match;335 inputs bind1146 backend/46 focused/full562 browser/performance2. Supplementary canonical2 is separate from562. Evidence: evidence/studio/M3-connection-observation-workspace/candidate-binding.json. Native Windows held; actual hardware and independent gates remain open;47/43/10 andzero accepted milestones unchanged.


2026-10-28 closure audit: task statuses and dependencies remain unchanged. Coherent comparison captures one revision/provider descriptor and preserves actual Scenario mapping shapes.77 affected backend plus supplementary admission1,38 focused and overlapping110 affected browser cases pass on their recorded inputs. Current full browser/performance/package remain pending after the separately reproduced reservation precommit-focus repair. T077 production disconnect/stop callers and T073 physical-command conformance are real software gaps; actual hardware/nativeWindows acceptance is separate. See docs/implementation/TASK_CLOSURE_AUDIT.md and evidence/studio/M3-coherent-deployment-comparison/.


2026-10-28 verification checkpoint: full1164 backend passes on188 unchanged backend/fixed metadata inputs. The old341 aggregate controller then fails on a deliberately replaced compiled filename and never runs its browser/performance stages; this is retained separately. Reservation focus repair passes controlled2red/2green and36 affected browser cases. Successor full602 browser is running on341 frozen inputs; performance/package pending. No task status/dependency changes;47/43/10 andzero accepted milestones.


Clean source43aea45 passes native Linux prepared-cache offline package extraction/provision/start/UI/Unicode persistence/public compile/owned stop:114 payloads, all archive/file hashes and6 tested UI assets match341 successor inputs. ArchiveSHA1209088c225918206489a50c43896777907d23ee8e69ea3095007e194aca267e. Full602 browser remains running and performance queued. Evidence:evidence/studio/M3-coherent-deployment-comparison/candidate-binding.json. Counts47/43/10 andzero accepted milestones unchanged; nativeWindows/hardware/human/AT/full independent gates remain open.


Closure-frontier audit: dependency-ready tasks areT001/T023/T038/T048/T067/T073. Five retain nativeWindows clauses; T073 retains physical-command authority conformance beyond leases. T077 additionally lacks production runtime disconnect/stop integration. These are explicit unfinished obligations; no status, dependency or acceptance wording changes. See docs/implementation/TASK_CLOSURE_AUDIT.md.


T026 closure amendment2026-10-28: the complete resumable-event/gap/resync/reconnection implementation closes with33 current backend and21 Playwright cases, exact unchanged source and clause-level evidence in evidence/studio/M1-session-component-closure/. This applies the existing component-completion standard; descriptions/dependencies and AC-008/010 are unchanged. T023/T025 nativeWindows conformance remains open/held. Counts48completed/42in_progress/10blocked; zero accepted milestones. Earlier47-task and initial keep-open audit snapshots retain historical scope.


Parameter-selection successor: the source43 full602 run ends601pass/1late-parameter/newer-head1440 failure on341 fixed inputs; performanceNOT_RUN. Controlled actual metadata arrival replaces the native input and yields67instead7 at both viewports. Deferred group membership preserves selection; controlled2 and focused4 actual native cases now pass. Broader parameter/profile checks run on342 frozen inputs. The focused4 helper declared336 inputs after previously untracked comparison files became tracked; the fresh342 cohort restores all341 prior paths plus the new regression source. No current full604/performance/package pass inferred. T026 separately closes its33backend/21Playwright component criteria;48/42/10 andzero accepted milestones.


Parameter-selection successor passes71 affected native browser and separate performance2 on342 unchanged inputs;1164 backend remains bound through188 identical backend inputs. The original source43 full602 stays601pass/1fail;604/57 is collection, not a fresh full execution. Exact production inverse, unchanged original newer-head body and preserved original assertion/literal tokens record the grouping-after-blur amendment. Source commit/clean successor package pending. Evidence:evidence/studio/M2-parameter-selection-identity/. T026 component closes separately with33backend/21Playwright evidence;48/42/10 andzero accepted milestones, nativeWindows and actual physical/human/AT/SADS/independent gates remain open.


Clean parameter-selection source60b668ab49a01e6179f94f57e463b0058a89438e passes native Linux prepared-cache offline package provision/start/UI/Unicode persistence/public compile/owned shutdown. All114 payload/archive hashes and6 tested UI assets match342 verification inputs;108 non-UI payloads exactly match43aea45, preserving1164-backend/188-input inheritance.71 affected browser and performance2 pass. Priorfull602601/1 staysfailed; current604 is not locally rerun. Evidence:evidence/studio/M2-parameter-selection-identity/candidate-binding.json.48completed/42in_progress/10blocked; zero accepted milestones; Windows/physical/human/AT/SADS/independent gates remain open.


T027 startup-failure successor: early effective-input rejection now preserves the existing native PID/birth/owner identity without a fictitious start or journal. Two actual worker cases and eight actual native browser startup/active-failure/Stop cases pass; the broader30 lifecycle/diagnostic/isolation cohort and fresh full1166 backend pass.372 input hashes are unchanged within each phase, with only the descriptive reference implementation digest refreshed between browser/backend phases. Original red/fixture errors remain retained at evidence/studio/M1-startup-failure-views/. Separate performance2 also passes on the same372 backend inputs; current612 browser cases are collected, not fully run locally. Clean native Linux source685603a package114 passes all payload/archive hashes and six identical tested UI assets; candidate-binding.json retains exact source. T027 stays in_progress: admitted optional-operation transitions, full failure/environment matrix and native Windows/live clauses remain. Counts48/42/10; zero accepted milestones.


T027 owned optional-control successor under verification: reference1.1 now executes cooperative nonphysical Pause/Resume with signed state/version checks, scoped frozen capabilities and a cumulative30s wall budget.14 native controls pass in their serial phase; separate paused-campaign cancellation red/green retains the active slot and pending-only cancellation. Two stronger keyboard/reload/frozen-input browser journeys pass at both viewports. Final affected/backend/performance/package verification and component review remain pending; task stays in_progress and counts48/42/10, zero accepted milestones. All original failures retain their outcomes and scopes at evidence/studio/M1-reference-optional-controls/. Step/reset/live mutation and external/nativeWindows/physical acceptance remain unavailable or unproven.


T027 follow-up review: full1185 backend ends1181pass/4clock/freshness failures on376 unchanged inputs. Explicit known1.0/1.1 codec admission and updated native1.1 provenance expectation pass13 focused checks; unknown/malformed versions remain unresolved. The prior60 affected browser/performance2 stay source-scoped successes, not a new full pass. Actual mergeRun execution also proves equal worker-version ownership observations retain stale UI lifecycle/reason; that software repair and native/browser conformance are required before component closure. Source, failures and review finding remain at evidence/studio/M1-reference-optional-controls/. No fresh full successor, package, source commit or publication; T027 stillin_progress,48/42/10, zero accepted milestones.


T027 current successor: independent backend observation ordering repairs same-worker-version unknown/recovery display while preserving lifecycle/CAS. Native browser2 + Node contract1, backend recovery/persistence12, and broader affected browser80 pass (377 unchanged inputs, no skips/flaky). Fresh full backend is running; final performance/package and component closure review remain pending. Earlier full1185 retains1181pass/4fail and focused clock repair13pass. T027 remains in_progress; counts48/42/10 and zero accepted milestones. Evidence: evidence/studio/M1-reference-optional-controls/observation-ordering/.


T027 final source verification: Current source passes fresh full1199 backend, affected browser80, native frozen-intent timeline2 and separate performance2 on the same377 unchanged inputs, no skips/flaky. Owned reference1.1 bounded Pause/Resume and paused campaign cancellation retain frozen inputs, signed authority and worker CAS. Independently ordered backend observations repair actual same-worker-version ownership loss/recovery in both browser viewports. Original full1181/4, clock13 and observation red3 remain retained. Clean package/source binding and T027 clause-closure amendment pending; task remains in_progress. NativeWindows/live/fault/tune acceptance remains open. Counts48/42/10, zero accepted milestones. Evidence: evidence/studio/M1-reference-optional-controls/observation-ordering/.


T027 component closure amendment: Closed2026-10-28 as the complete run-plan/start/control view component after clause/source review and current native Linux verification: fresh full1199 backend,80 affected browser,2 native frozen-intent timeline and2 separate performance pass on377 identical inputs. Source 08d379cc1687e7e0388a643ee62876aee2f99178 passes clean prepared-cache offline Linux package115, all archive/payload hashes and6 tested UI assets. Actual bounded nonphysical Pause/Resume, paused campaign Cancel, durable receipts, frozen-input review, startup/failure/Stop and same-worker-version ownership loss/recovery are distinguished from labelled fault/diagnostic projections. Independent observationVersion preserves worker CAS and existing PID/birth/owner checks. Original failures remain retained. T021/T023/T025 and T033/T035 full nativeWindows/live/fault lanes and AC006/007/027 live tuning remain open; no milestone acceptance. This is primary-agent component review, not independent milestone approval. Task wording, dependencies and acceptance unchanged. Current counts49completed/41in_progress/10blocked. Evidence: evidence/studio/M1-reference-optional-controls/candidate-binding.json and task027-component-review.md.


T033 preparation-boundary successor: accepted directory/owner/request/temp I/O failures now settle the original run/Start atomically before launch; retry and frozen inputs remain. Dispatch merges only its own facts into the latest observation. Original native3/expanded4/browser2 failures remain retained;19 backend and2 actual native browser checks pass, with all Python hashes identical across phases. Broader affected browser is running; fresh full/backend/package pending. Complete cleanup/evidence-finalization/live-tune fixture matrix remains open. No task status or acceptance changes;49/41/10 and zero accepted milestones. Evidence: evidence/studio/M1-fixture/.


T033 journal-I/O successor: two actual native faults reproduce stale running/open failure and lost cleanup facts at finalization. Three native successors and four actual native browser cases pass; original/existing bytes and worker identity are verified, and lifecycle/cleanup remain independent from partial or invalid evidence. The prior preparation82 cohort retains its378-input scope. Fresh combined full backend is running on379 inputs; no current full/browser/performance/package pass is inferred. Cleanup-failure/live-tune fixture gaps remain; T033 stays in_progress,49/41/10, zero accepted milestones. Evidence: evidence/studio/M1-fixture/.


T033 combined verification retains1207pass/2fail from the first full1209 on379 unchanged inputs. Controlled native probes reproduce stale auxiliary cleanup Cancel after normal completion and a held genuine preparing response followed by a later journal sample. Test-only repairs preserve every production/compiled byte, original negative/ownership guards and deadlines; capability cases now verify natural complete coverage/no control effects, and journal fault delivery requires both running API state and an actual sample. Both controlled successors pass independently. Fresh full successor is running; no current full/package pass or task closure inferred.49/41/10, zero accepted milestones. Evidence: evidence/studio/M1-fixture/full-original/ and controls/.


T033 full successor passes1209 with379 inputs unchanged; original1207/2 retained. Later source review exposes confirmed Start/terminal regression on a late parent lost-ack update. Two reviewed actual-native cases reproduce it and pass after preserving historical receipt and same-child terminal facts; a live denied observation remains unknown and Pause409. All original seven preparation tests are restored after an initial test insertion mistake. Fresh combined full1211 is running; no current full/browser/performance/package pass inferred. T033 stillin_progress,49/41/10, zero accepted milestones. Evidence: evidence/studio/M1-fixture/full-before-late-ack/, late-ack-native-red/ and late-ack-native-green/.

Published8f6 CI observation: both Ubuntu runs passed1199 backend; PR identical-tree merge passed617 browser/package115. Push failed the graph keyboard Undo expectation (616pass/1fail), so packaging was skipped. Retained actual report/context show Duration active at failure; original key/focus timing and cause are not established. This is prior source, not current T033 proof. No task statuses or milestone gates change. Evidence: evidence/studio/native-ci/ubuntu-24.04-8f6efc4-mixed-runs.json.

T033 combined late-ack successor: fresh full1211 backend passes with zero failures/errors/skips,379 inputs unchanged and1028.94s. The current86-case affected browser execution is active; performance/package remain pending. Original full1207/2, pre-late full1209 and scoped native reds/greens retain their original source identities. Counts49/41/10 and zero accepted milestones remain; cleanup-failure/live-tune obligations keep T033 open. Evidence: evidence/studio/M1-fixture/full-after-late-ack/verification.json.

T033 verified source amendment: full1211 backend,86 affected browser and2 separate standard performance checks pass on the same379 unchanged inputs, with zero failures/errors/skips/flaky outcomes in applicable phases. The full guided native reference journey and six added browser storage-failure cases pass. Clean native Linux packaging remains pending. Prior mixed8f6 CI and all original failures remain recorded; the current keyboard Undo pass does not establish the old intermittent failure cause or resolution. T033 stays open for actual cleanup-failure/live-tune coverage;49/41/10, zero milestones. Evidence: evidence/studio/M1-fixture/verification.json.

T033 source/package binding: committed source0bc939d3c3021e663742b1b14e612c82726a8241 passes clean native Linux prepared-cache offline package115, all manifest/archive/payload hashes and6 tested UI assets. Fresh1211 backend/86 affected browser/2 performance use identical379 inputs. Product source and package identities are recorded in evidence/studio/M1-fixture/candidate-binding.json. Full623 browser remains collection only locally; prior8f6 mixed CI retains its source scope. Full lifecycle fault-matrix/cleanup-failure/live-tune/nativeWindows/live/human/AT/SADS/independent gates remain open. No task statuses change;49/41/10, zero accepted milestones.

Owned-cleanup successor: actual native8 and browser2 pass; affected native48 also passes on its380-input map. The worker attempts one release of its observed empty temporary directory, preserves contents, and separates failed release from unknown identity. Backend/browser identify the unresolved resource; stopped execution and complete journal do not imply successful cleanup. A final diagnostic-only code/expectation/digest clarification is inverse-verified; fresh full backend is running, and no current full/broader-browser/performance/package result is inferred.625 browser declarations/60files are collection only. T033 remains open for the full lifecycle matrix/live-tune and separate nativeWindows/live/physical/human/AT/SADS/independent obligations.49/41/10 and zero accepted milestones unchanged. Evidence: evidence/studio/M1-fixture/cleanup/.

Cleanup full successor: the final identity-code source passes a fresh1219-test backend suite with0 failures/errors/skips,380 unchanged inputs and1078.60s. Current88-case affected browser is running; performance/package remain pending. Prior focused phases and original reds remain retained. T033 stays open for its complete lifecycle matrix/live-tune and separate nativeWindows/live/physical/human/AT/SADS/independent obligations.49/41/10, zero accepted milestones. Evidence: evidence/studio/M1-fixture/cleanup/full-successor/verification.json.

Cleanup verified-source amendment: fresh1219 backend/88 affected browser/2 separate performance cases pass on the same380 inputs, with zero failures/errors/skips/flaky outcomes in applicable phases. The complete native guided journey and actual cleanup resource/identity failures are covered. Clean native Linux packaging remains pending. Original failures and prior-source evidence remain retained; no task status, dependency or acceptance requirement changes. T033 still requires its full lifecycle matrix/live-tune and separate nativeWindows/live/physical/human/AT/SADS/independent gates.49/41/10, zero accepted milestones. Evidence: evidence/studio/M1-fixture/cleanup/verification.json.

Cleanup source/package binding: sourcecc65590eb2fb78c62488ce20967a57c7ad24f67f passes clean native Linux prepared-cache offline package115, all archive/file hashes and6 identical tested UI assets. Fresh1219 backend/88 affected browser/2 performance use the same380 inputs.625/60 browser collection remains separate from full execution. Actual release failure/unknown identity is owned Linux fixture proof; complete lifecycle/live-tune/nativeWindows/live/physical/human/AT/SADS/independent gates remain open. No task definitions/statuses change;49/41/10, zero accepted milestones. Evidence: evidence/studio/M1-fixture/cleanup/candidate-binding.json.

Owned live-target successor (uncommitted): 163 affected backend checks and four actual native browser journeys pass on the same387 unchanged inputs. Seventeen new native/contract cases cover explicit namespaced model-input admission, inert schema binding, scoped/worker refusals, running/paused effects, actual model evolution, immutable snapshots/draft isolation, pending-command serialization, same-key payload binding, provenance and the32-change budget. Browser checks at1024/1440 cover lost acknowledgement/reload exact retry, stale proposal review and later observed changes. Public XDL mutability remains unchanged; owned provider1.2 is opt-in. Full backend is running (1239 collection only); broader browser/performance/clean package remain pending. Original failures remain retained. T033 stays in_progress;49/41/10, zero milestones. Evidence: evidence/studio/M1-fixture/live-target/.

Live-target first full retains1237passed/2failed of1239 on387 unchanged inputs. Exact failed traces/source snapshots remain retained. Reviewed test-only repairs add the actual sixth profile to inspection expectations and gate early native rejection on the original owned input until actual PID/birth/argv are observed, preserving every production guard/byte. Ten repair checks pass, including an additional real parent scheduling delay. All385 other inputs remain identical. Broader affected browser is running; fresh1240 full is collected but not run, and performance/clean package remain pending. Original163 backend/4 browser focused proof retains its source scope. T033 remains in_progress;49/41/10 and zero accepted milestones. Evidence: evidence/studio/M1-fixture/live-target/full-original/ and full-repair/.

Live-target reviewed successor:92 affected browser and2 separate standard performance cases pass, with0skips/unexpected/flaky, on the same387 inputs as the10-case native/inspection repair. Fresh full1240 backend is running on those exact inputs; its count is actual collection only, not a pass. Original full1237pass/2fail and initial163backend/4browser source scopes remain retained. Current source remains uncommitted; clean package pending. T033 stays in_progress,49/41/10 and zero milestones. Evidence: evidence/studio/M1-fixture/live-target/.

Finite-JSON successor: actual authenticated requests against a private copy of a completed native run reproduce500 for NaN/Infinity/overflow1e999 before fingerprint admission. Command body validation now rejects nonfinite nested values and unencodable strings as422 before lookup/ledger work, preserves valid opaque JSON and finite409, and leaves operations/snapshots unchanged. Nine contract negatives first fail; current40 affected checks pass on388 unchanged inputs. The1240 full run was intentionally interrupted after952passing cases for this concrete repair; it is not a full result. Fresh1250 full is running on the40-case map. Prior92browser/2performance are explicitly before this guard; fresh broader browser/performance/clean package remain pending. T033 stays in_progress,49/41/10, zero milestones. Evidence: evidence/studio/M1-fixture/live-target/finite-json/.

Finite-JSON full successor passes1250 backend tests with0failures/errors/skips in1157.90s,388 inputs unchanged. Current92-case affected browser is running on that exact map; performance/clean package remain pending. Original full1237pass/2fail, intentional952prefix and pre-guard92/2 retain their scopes. T033 remains in_progress,49/41/10 and zero milestones. Evidence: evidence/studio/M1-fixture/live-target/full-finite-successor/.

Verified live-target/finite-JSON source: fresh1250 backend/92 affected browser/2 separate standard performance pass on the same388 unchanged inputs, with0failures/errors/skips/flaky outcomes in applicable phases. Actual guided native journey, target changes, lost acknowledgements/review, input rejection and repaired native early-fault capture pass.629browser cases/61files are collected, not a current full browser execution. Clean native Linux package remains pending. Original failures/prefixes retain their scopes. T033 stays in_progress for complete lifecycle/fault/recovery review;49/41/10 and zero accepted milestones. Evidence: evidence/studio/M1-fixture/live-target/final-verification.json.

Live-target source/package binding: committed sourced67624a76af4f34138c5befcdb361d595307558f passes clean native Linux prepared-cache offline package116 with all manifest/archive/payload hashes and6 identical tested UI assets. Additional actual installed-model smoke verifies original native ownership, nonfinite1e999422 with no mutation, target1→2 with real control/next-state evolution, exact frozen/effective inputs, Stop/cleanup/evidencevalid and original worker exit. Fresh1250backend/92affectedbrowser/2performance use identical388 inputs. The initial extra-smoke receipt helper failed on a missing Start-receipt snapshotId after functional assertions; corrected helper rerun with fresh data passes, with original receipt/source retained.629/61 browser collection remains separate from full execution. T033 remains open for full lifecycle/fault/recovery clauses; nativeWindows/live/physical/human/AT/SADS/independent gates remain open.49/41/10, zero milestones. Evidence: evidence/studio/M1-fixture/live-target/candidate-binding.json.


Native command-terminal verification adds10 actual owned Linux Stop/Cancel cases plus8 related existing regressions:18passed/0failures/errors/skips in75.21s on389 unchanged inputs. Actual final-poll/exit delivery, original-child interruption, recorded ownership loss/restoration and real reconciliation before delegation preserve exact receipts, immutable inputs and no replay/respawn; uncertainty staysunknown. All prior388 tested inputs and116 packaged payloads remain byte-identical to published91e81bd/productd67624a. Prior1250backend/92affectedbrowser/2performance and package116 retain original execution scope; no expanded full/browser/package rerun claimed. Native cleanup-interruption timing and complete T033 clause review remain open. No statuses/dependencies change;49/41/10, zero accepted milestones. Evidence: evidence/studio/M1-fixture/command-terminal/


Native cleanup-interruption successor:37 affected checks pass with0failures/errors/skips in181.28s on391 unchanged inputs. Three actual Linux x86-64 rmdir/SIGINT witnesses preserve known stopped lifecycle, unknown cleanup/resource identity and partial evidence. All three stronger log checks first fail because the original branch says workload failed; the worker now gives a cleanup-specific explanation. Two native active-workload SIGINT cases fail pending Stop/Cancel truthfully before application. Exact insertion inverse proves all other worker bytes unchanged; only its descriptive implementation digest changes. Prior389 inputs retain387 identical paths, two new tests are added, and114 prior package payloads/six UI assets are unchanged. Fresh full backend and affected browser are running; clean successor package not yet run. No task/milestone closure inferred;49/41/10, zero milestones. Evidence: evidence/studio/M1-fixture/cleanup-interruption/


Cleanup-interruption final checkpoint: sourcecb65206 passes37 affected native/contract checks and98 unique affected browser cases (92main+9supplemental−3overlap) on391 identical inputs; clean nativeLinux package116/all archive/payload hashes/6 UI assets passes. Full1265 retains1264passed/1failed,0errors/skips,1242.02s on391 unchanged inputs. Late-Stop operation read returned RUN_TERMINAL_BEFORE_COMMAND while canonical worker reported RUN_COMPLETED_BEFORE_COMMAND; later stored result matched the worker. Cause remains unestablished; original assertion/source/result retained. One initial and eight subsequently instrumented repeats pass but do not establish resolution; first repeated-node selection actually executed one case, and first supplemental browser selector executed zero. Two additional actual native backend-crash-before-launch cases pass on392 unchanged inputs with all prior391 hashes identical: durable receipts/immutable files survive, ownership staysunknown, controls409, no worker launch or blind dispatch. No expanded full execution after these2, new full browser or performance rerun is claimed. T033 staysin_progress;49/41/10, zero accepted milestones. Evidence: evidence/studio/M1-fixture/cleanup-interruption/candidate-binding.json.


Original late-Stop full-failure evidence qualification: exact XML/assertion/source/input maps are retained. The worker directory was inspected read-only but not copied before pytest retention removed it. Later worker/journal/stored-operation codes are transcribed as tool observations, not raw original records or an atomic assertion-time witness; original journal integrity/interleaving remain unverified. Cause staysunestablished; no task status changes. Evidence: evidence/studio/M1-fixture/cleanup-interruption/full-original/observation-limitations.json.


Failure-retention successor: a fresh full1267 backend execution passes0failures/errors/skips in1302.20s on392 unchanged inputs with bounded read-only observations of the four original late-command cases. All four pass; zero trace omissions. Observer timing effects remain possible; the original1264pass/1fail and original temporary-data loss stayqualified, causeunestablished. Repository pytest now retains bounded allowlisted diagnostics for explicitly marked owned native failures before fixture teardown, outside disposable pytest data. Owner keys, signed mailboxes, requests, snapshots and auth DB are excluded; original failure survives capture-write errors. Current14 focused checks pass on394 unchanged inputs (ten original native functions/assertions unchanged plus four capture controls/safety cases). Initial2pass/1fixturefail retained; budget trigger and accidental child collection corrected. All116 product payloads/six UI assets remain identical; no expanded full/browser/performance/package rerun after this test-only change. Counts49/41/10 and zero milestones; T033 remainsin_progress. Evidence: evidence/studio/M1-fixture/failure-retention/candidate-binding.json.

Prior91e81bd push40809550411 and PR40809556858 CI are both terminalSUCCESS with actual1250backend/full629browser/package116 smoke from decoded logs. PR checkoutc7a66dcf1847bd38ae928f99a099b1e75cefaa56 and published91 have identical Git tree9775430403370c034c7958364658d2cd6a239d32 and environment sourceDigest. Artifact metadata retained without archive download/payload re-verification. These jobs predate ddc native terminal tests and later cleanup/recovery; they do not establish resolution or passing full current source. Evidence: evidence/studio/native-ci/ubuntu-24.04-91e81bd-runs.json.

Owned fault-intent checkpoint: 127 affected checks pass (56 new offline contract cases) on 399 unchanged inputs. The selected public XDL compiler requires existing experiment-lite fault-intent trigger/duration; new Profile binds only the measured field. Pure compilation preserves authoritative identities and exact plan/source ticks, enforces clocks, targets, bounds, attachment, nonoverlap and legacy-mix refusal. It always returns executionAllowed false; runtime, provider admission, forms and observed activation/recovery remain unimplemented. T082/T083 and their dependencies remain open; counts49/41/10, zero milestones. Evidence: evidence/studio/M4-fault-intent/candidate-binding.json.

Autoverse native prototype amendment (ADR-0033): the user's separately scoped goal
loads, starts, drives and stops the complete installed demo through Studio. T004,
T010, T019 and T020–T024 gain scoped Linux evidence for installed-provider admission,
backend ownership, browser input leases, actual vehicle/cruise/Android observations
and immutable canonical evidence. The source and clean isolated installed copy each
pass the full live browser workflow;147 final contracts pass on380 unchanged source
inputs. Existing reference regressions retain their separately qualified scope.
No task checkbox/status or milestone acceptance changes: broader Windows/live
integration/independent gates remain open. Source pins, preserved failures, review
and exact evidence are in `evidence/studio/autoverse-linux/`. The earlier scheduled
fault-runtime work remains separately preserved and is not part of this goal.

Autoverse control-window regression: explicit owned synchronous bootstrap replaces
the failed asynchronous frame prerequisite, and a visible button opens the driving
controls dialog. Three real simulator starts,104 affected contracts and the complete
1024x768 native browser workflow pass. T020/T021/T023/T024 gain scoped evidence only;
no task states or milestone acceptance change. Evidence: `evidence/studio/autoverse-control-window/`.


Autoverse Pygame amendment: the user's requested original manual-control window
now replaces browser input for new examples. Native Linux complete startup, owned
660x530 Pygame window, actual keyboard driving, cruise engagement and whole-stack
cleanup on Escape pass.67 affected contracts and1 presentation browser check pass;
30 shared regression checks passed before the final declarative route/contract
clarification. The installed101-payload copy matches source and is running with
existing projects/sessions preserved. Earlier CARLA sensor stall and overlong-input
assertion failure remain qualified in evidence/studio/autoverse-pygame/.
T020/T021/T023/T024 gain scoped evidence only; no task states or milestones close.


Existing-project/native-sensor repair: the active legacy project's canonical source
was migrated from browser input to native-pygame at revision2 with old revisions and
snapshots unchanged. Recurrent GNSS subscription stalls are addressed by one bounded,
acknowledged preparation frame for each of the five initial public sensor subscriptions
in the owned vehicle process; the original method is restored for later camera changes.
69 affected contracts and the complete original Pygame keyboard/cruise/Escape cleanup
check pass on the final source. Unsuccessful asynchronous and bounded-thread experiments
were reverted and retained privately. T020/T021/T023/T024 gain scoped Linux evidence
only; no statuses or milestones close. Evidence: evidence/studio/autoverse-sensor-startup/.


Platform-observability goal started under ADR-0034: user separately authorized
capability022 public Maestro execution-interface work in xverse-platform, retaining
platform review and user acceptance. Studio now has an internal host-bound adapter
to the actual Argus reader with9 passing focused checks. The separate platform
worktree has18 public static/effective-input inspection checks, including installed
CLI identity; lifecycle execution, native X-COM integration and all three linked
views remain unfinished. T001/T004/T010/T012/T020–T024/T027–T030/T034–T035 gain
scoped work/evidence only; all existing statuses/dependencies and milestone gates
are unchanged. Evidence: evidence/studio/platform-observability-foundation/.


Public Maestro runtime checkpoint: upstream local candidatec58c889bf passes167
checks (59new +108baseline). It verifies exact host/installation grants, real owned
Linux children, two-element dependency/rollback, actual Argus lifecycle records and
failure/ownership/cancellation handling. Two existing native C++ tests pass separately.
Studio has not admitted or pinned this unaccepted candidate; native shared-run
integration, actual Autoverse adapter, all three views and platform acceptance/main
integration remain open. Existing task statuses/dependencies and milestones remain
unchanged. Evidence: evidence/studio/platform-observability-foundation/maestro-runtime-checkpoint.json.


Accepted public Maestro SDK admission — 2026-10-29: the user accepted the exact
platform boundary; accepted code merge f0e57c844 and metadata successor ce2d5558c
are integrated into local platform main. Assembled platform verification passed
190 Python and three native CTest cases, with identical accepted source and native
artifact bytes. Studio candidate 6a80067 now pins/installs ce2d5558c with exact
canonical Git provenance; all nine installed public implementation files match.
185 scoped Studio compiler/Argus/Autoverse/admission/lifecycle/security-boundary
checks pass without failures, errors or skips. Descriptive baseline and package
structure checks pass. Provisioning used the accepted local Git source; no push
or remote-only installation claim. Public runtime availability in Studio remains
closed pending the concrete per-binding Autoverse provider, actual native X-COM
payload route and three linked views. T001/T004/T010/T012/T020–T024/T027–T030/
T034–T035 retain their existing states and dependencies; 49 completed, 41 in
progress, 10 blocked, zero accepted milestones. Evidence:
`evidence/studio/platform-observability-foundation/sdk-admission.json`.


Autoverse public Maestro adapter foundation — 2026-10-29: candidate 73de5cf
prepares the original canonical source bytes through the accepted SDK, expands
21 phases over the six existing bindings and delegates actual fixed startup
actions individually. It retains acquisition handles before ownership inspection
and supports scoped, deadline-bound cleanup. An actual public-service conformance
case verifies failure after three owned fixture-child acquisitions, reverse
rollback and original Argus records; external installation/actions are explicitly
substituted and do not satisfy live Autoverse acceptance. The initial snapshot
key-order comparison failure was retained, diagnosed and repaired without changing
source bodies or semantic identities. Fresh scoped verification: 196 passed,
zero failed/errors/skipped. New runtime callbacks remain unregistered pending
concrete admission/supervision, actual native payload forwarding and the three
linked views. Existing task statuses and milestone gates remain unchanged. Evidence:
`evidence/studio/platform-observability-foundation/autoverse-phases.json`.


Native payload bridge checkpoint — 2026-10-29: Studio candidate 81aaf79 builds
its own bounded bridge using the accepted public C++ X-COM interfaces and verified
native SDK libraries. Eleven VCU-boundary routes carry actual bytes through native
submit/receive before public Zenoh publication; three configured native taps retain
original coalescing counters, clocks and ingress causes. Twelve explicit native
contracts pass, including actual Argus imports and honest incomplete coverage.
An actual two-router isolated network case verifies bidirectional payload receipt,
native child exit and no forwarding after closure. The affected suite passed 142
cases; exact candidate/source/build scopes and original failures are retained.
This is controlled native/transport verification, not complete Autoverse acceptance.
The new bridge remains unregistered pending source-mode/installation admission,
full per-binding worker supervision and the three linked views. Task states and
milestone gates remain unchanged. Evidence:
`evidence/studio/platform-observability-foundation/native-bridge.json`.


Complete platform backend experiment — 2026-10-29: candidate99669a8 ran the actual
complete Autoverse simulation through public Maestro's22 phases and six logical
bindings, native C++ FIFO bridge and actual Argus. The30-second manual window was
idle. Worker exited0, all six original readiness facts were recorded, cleanup was
released, and independent post-run inspection confirms19 original processes absent
and three registered containers stopped. Argus retains237 original unique records,
including39 native observations across13 batches. Both original verdicts remain
incomplete due known native coalescing; no packet loss, driving/cruise or browser
acceptance is inferred. Metadata successorf0561e5 repairs derived status and native
input-surface display without rewriting that experiment. Linked HTTP/browser views
are now being implemented and require live verification. Tasks and milestone states
remain49completed/41in_progress/10blocked, zero accepted milestones. Evidence:
`evidence/studio/platform-observability-foundation/complete-backend-experiment.json`.


Linked platform read views — 2026-10-29: backend6327b82 and bounded-table/helper
successor80cea9f and final reader guard0e39680 implement host-bound original Argus capture, immutable shared paging,
closed scalar payload policy and linked Orchestration/Communications/Evidence tabs.
75 affected backend checks pass after the native-input metadata guard; pinned Node24.22.1 typecheck/build, baseline and
spec checks pass. Actual historical browser verification at1440x900 and1024x768
passes original cause/correlation links, shared snapshot/witness, view changes after
paging, keyboard links and bounded keyboard table scrolling on the complete237-row
experiment (120Maestro,117native rows). This is a read projection over actual original
evidence with a reconstructed Studio metadata envelope, not GUI execution acceptance.
Actual GUI Start attempts exposed the per-run-worker/public-owner lifetime mismatch:
a preceding released run's claim is unknown to a new Core owner, which correctly
refuses further activation. Claims and root remain intact. A persistent Studio
Maestro owner and complete browser Start/Stop/driving/cruise acceptance remain open.
No task/milestone state changes;49completed/41in_progress/10blocked, zero accepted
milestones. Evidence:`evidence/studio/platform-observability-foundation/linked-views.json`.


Persistent public Maestro owner — 2026-10-29: candidate1d13b7d keeps Core ownership
in the native backend across separate run tasks. Original run callback contexts,
frozen inputs, permits and resource handles remain distinct. Dead/missing task
handles cannot borrow backend PID liveness; startup grace, signed commands and
shutdown retain ownership checks. Unknown or contradictory cleanup preserves the
original context and fences activation. The original child cwd remains per run.
Fresh91 affected tests pass, including actual public Core/owned children/Argus and
HTTP handoff, sequential normal Stop/cancellation, active shutdown and lost-owner
fences. External simulation/native sampling is explicitly substituted in this
verification. The existing real lost-owner registration remains fenced; additional
public recovery is proposed in ADR-0035 and requires separately scoped companion
authorization/admission. Full same-candidate browser Start/Stop and driving/cruise
remain open. Task/milestone states unchanged:49completed/41in_progress/10blocked,
zero accepted milestones. Evidence:`evidence/studio/platform-observability-foundation/persistent-owner.json`.

### Accepted public recovery integration —2026-10-29

ADR-0035's reviewed platform candidate was explicitly accepted and integrated on local
main12615d402 after236/46/3 assembled checks. Studio now admits that exact SDK and
verified native build. The host inspection/explicit retirement tool and public-receipt
recognition preserve original claim/Argus bytes and owner-marker history. Verification
covers15 owner checks plus2 targeted durability/fixture checks,64 affected adapters/views,
152 other admission checks and12 actual native contracts. Reviews are retained before
and after repair. Complete live use on the original registration and full browser
Start/Stop/driving/cruise/linked views remain pending. Existing task/milestone states
unchanged. See recovery-integration.json in the platform-observability evidence folder.

### Complete linked platform demo —2026-10-29

The scoped ADR-0034 goal is implemented and verified on final runtime/frontend
candidatee1fb69f, using admitted platform12615d402. Two actual full browser runs
reuse the same backend, public Core owner and original registration. Final run
fad40cd5 completes22phases/6ready bindings, native Pygame driving/cruise, linked
Orchestration/Communications/Evidence views at both desktop sizes, GUI Stop and
independent19process/3container cleanup. Public Argus verifies128original records
and a closed writer. Coalescing retains the original incomplete evidence verdict;
unknown causes and simulator-clock mapping remain explicit. Separate original-root
retirement preserves the43record predecessor unchanged. The final review and
completion audit are in live-review-02.md; exact evidence is in
evidence/studio/platform-observability-foundation/live-browser-experiment.json.
This completes the scoped goal, not the broader product tasks or milestones.
States remain49completed/41in_progress/10blocked and0accepted milestones.

### Live-follow communication viewing —2026-10-29

The user requested automatic live communication viewing. ADR-0034 adds bounded
foreground polling, newest-first order, snapshot-pinned inspection, source retention
on failures and final capture on termination.65 backend checks and5controlled
browser cases pass before actual native verification. These are not a live acceptance
claim. Existing task IDs/states remain unchanged; exact evidence will be recorded
under evidence/studio/platform-observability-foundation/live-follow.json.

### Linux-only delivery amendment and live following —2026-10-29

User-approved ADR-0036/constitution1.1.0 remove Windows requirements and retain
all existing IDs. The Linux scope review is docs/implementation/LINUX_SCOPE_REVIEW.md.
Task states are unchanged until their complete amended Linux requirements are audited.
Live following is now verified against actual approved native observations:3fresh
newest captures/3changed original witnesses, advancing records, driving/cruise and
full Stop/independent cleanup. Exact proof: live-follow.json; final review: live-follow-review-04.md.
The stale-active-count preflight finding is the next independent T023 repair.

### Linux T001 inventory closure —2026-10-29

T001 closes after its full amended Linux source/contract/version/limit/disposition
audit, not automatically from scope removal. Three actual immutable heads, all10
installed public execution modules, selected XDL/profile/lock checks and20SADS
allocation dispositions are verified. Evidence: evidence/studio/linux-scope-baseline/verification.json
and its separate review. Counts now50completed/40in_progress/10blocked. No milestone
is accepted; unsupported standalone bindings and external prerequisites stay explicit.

ADR-0036 residual scope correction: AC-003/AC-009 procedures and matching traces
now name native Linux explicitly. Package and operator/provider guidance use the
out-of-scope Windows disposition; historical candidate results remain unchanged.
No task status or acceptance outcome changes follow from this correction.

Linux foundation reassessment2026-10-30: T005 andT009 close after complete clause
review and205unique final passing checks (200affected plus33import,28overlap).
The original full1456pass/3fail and first successor116pass/2fail remain retained,
with exact input bindings and repairs documented in
`evidence/studio/linux-foundation-reassessment/`. Counts52completed/38in_progress/
10blocked; zero accepted milestones. T007migration and broaderT010/T023reviews
remain open. Windows delivery is outside scope; hostile foreign inputs remain tested.

T048 Linux exchange closure2026-10-30:19actual native/CLI cases pass; separate
Unicode workspaces retain source/plan identity, host-private sessions/material do
not transfer and unsupported physical declarations remain blocked. Original1/1
fixture-expectation failure is retained before repair. Component evidence:
`evidence/studio/M2-linux-workspace-exchange/`. Counts53completed/37in_progress/
10blocked, zero accepted milestones. Product6356007 also passes a separate fresh
160-payload prepared-cache offline native package smoke with exact hashes.

T023 Linux component closure2026-10-30: complete clause review on15e6b73 passes124
unique backend and22 unique browser cases on404 unchanged tracked inputs. Actual
native restart/cleanup interruption and original backend-task completion are
distinguished from synthetic corruption/PID reuse. Clean offline native package160
hashes and6 separately bound tested UI assets match. ADR-0037 records actual module
allocation without changing requirements/dependencies/acceptance; original paths
remain in traceability. Historical late-Stop mismatch stays unresolved, T033/full
runtime and independent gates remain open. Evidence: evidence/studio/M1-linux-observation-recovery/.
Counts54completed/36in_progress/10blocked; zero accepted milestones.

T007 Linux component closure2026-10-30: ADR-0038 implements the concrete existing
metadata0-to-1 copy transition, retaining original/private backup and a versioned
textual/stored-identity report before separate explicit activation. No predecessor
envelope or XDL version is invented. Candidate83f58fc passes139 unique affected
backend cases, actual migrated browser at1024x768/1440x900, and clean offline
package162. Installed CLI migration/native reopen preserve original source, same
project/plan/history and no replay.407 previous inputs remain identical; the added
WAL-startup file makes408;6 tested UI assets match. Failures and corrected fixture
isolation/connection injection remain retained. Complete clause mapping is in
evidence/studio/M0-linux-copy-migration/review.md. T008 and full AC-002/032, live,
human and independent gates remain open. Counts55completed/35in_progress/10blocked;
zero accepted milestones.

T008 partial storage repair2026-10-30: ADR-0039 verifies the generated revision
envelope against its sealed identity before new current-draft work; explicit
forward recovery preserves external bytes and uses recorded metadata. Layout,
prior metadata, original receipts and frozen reruns remain separate. Candidate
934cf16 passes187 affected backend/10 actual native browser cases on412 unchanged
tracked inputs plus6 UI assets, with clean installed package162 exact hashes and
actual refusal/recovery/unchanged-plan proof. T008 stays unchecked: generic private
local-binding sidecar storage/CAS/export exclusion/moved-root review is still a
software gap. Evidence: evidence/studio/M0-revision-manifest-integrity/. Counts
55completed/35in_progress/10blocked; zero accepted milestones.

T008 component closure2026-10-30: ADR-0040 and the complete storage clause review
in evidence/studio/M0-private-local-bindings/review.md map source metadata/XDL
ownership, separate layout/private binding sidecars, atomic revision CAS, native
Linux ownership, explicit migration versions and portable/local path boundaries.
Candidatee1f933666ecbc6a2cb08a2d8e8b5241da8f7633e passes310 affected backend and12 native
browser cases on420 unchanged inputs plus6 UI assets. Clean offline package164
verifies158 committed payloads,6 tested UI assets and SDK12615d402; installed CAS,
restart, portable exclusion/import, private backup/restore and context review retain
source/plan and grant no execution.56completed/34in_progress/10blocked; zero accepted
milestones. T002 distribution and complete acceptance/provider/hardware gates remain.

T004 progress2026-10-30: actual capability discovery and Environment now reflect
ADR-0036 Linux delivery and Windows out-of-scope rather than an obsolete hold.
Candidatebc80579f5640ceae36c345f4a6a79ade4c5e2357 passes69 affected backend and4 native
browser cases; clean installed package164 and all421 source/6 UI hashes match.
No task closure: pure no-contact descriptor validation probes expose malformed
identity/field acceptance and untyped null-capability failure for the next repair.
Evidence: evidence/studio/linux-capability-scope/. Counts remain56/34/10.

T004 admission progress2026-10-30: ADR-0041 candidate6ed6e9339d97d777330405512b45684a416e4f0f
repairs strict versioned descriptors, immutable capture, execution limits, unavailable
provider/authoring independence and post-accept refusal before acquisition.100 actual
enrolled Autoverse API cases and4 native browser cases pass on426 unchanged inputs
plus6 UI assets; clean installed package165 runs the complete classic demo with
Pygame driving/cruise and unsupported Pause refusal.17 original processes are absent,
3 exact container instances stopped and21 original platform files unchanged. Keep
T004 unchecked for its remaining active-control/callback compatibility and frozen
authority review.56/34/10; zero accepted milestones. Evidence M0-provider-admission.


T004 closure2026-10-30: Active-control and native-availability closure2026-10-30: candidate9cb445c5aa9c61e0fdc251b2dad198d86fd4ef76 verifies sealed frozen inputs and fresh exact installed provider compatibility before active input and non-cleanup command delegation, preserves original Stop/Cancel authority and historical receipts, rejects nonfinite/unencodable input before effects, verifies native binding shape, and keeps authoring available when optional enrollment fails.135 actual Autoverse API/native CLI and4 native browser checks pass on428 unchanged inputs and6 UI assets. Clean offline package165 matches159 committed payloads,6 tested UI assets and canonical SDK12615d402; its actual complete installed classic demo passes native publication,15 incompatible-input refusals,4 nonfinite refusals,corrupt-snapshot refusal,mailbox invariance,owned Stop and identical terminal receipt.16 original processes absent,3 exact containers stopped,root lock released and21 original platform files unchanged. Whole original T004 clauses reviewed in evidence/studio/M0-active-provider-controls/review.md; component complete. T002 remote provisioning and full AC-001/milestone gates remain separate.57/33/10; zero accepted milestones.


T010 progress2026-10-30: Anchored publication progress2026-10-30: candidatef754d1b81a2e747b292476beecb4a816ceff4bd0 repairs actual Autoverse parent-swap foreign writes and foreign empty-directory rollback deletion under ADR-0042. Shared atomic writes use native no-follow directory descriptors/private modes; revision publication refuses existing destinations and cleanup checks original device/inode. Original6 failures retained; expanded18 target cases pass, followed by153 API/native CLI and4 native browser checks on429 unchanged inputs and6 UI assets. Clean offline package165 matches159 committed payloads,6UI and SDK12615d402. Its complete installed Autoverse demo passes native publication and active refusal checks but overall fails terminal cleanup with Android/Stop receipt unknown. Later16original processes absent/3exact containers stopped/rootlockreleased/21platformfiles unchanged do not rewrite that result; same-key terminal retry not reached. Investigate bounded cleanup diagnostics and owner readback, then finish all T010 clauses. Evidence evidence/studio/M0-anchored-project-writes/. T010 stays in_progress;57/33/10, zero accepted milestones.


ADR-0036 trace reconciliation2026-10-30: current native Windows overview now explicitly OUT_OF_SCOPE_ADR0036; preserve its old BLOCKED description under historical_native_windows_before_ADR0036. AC-032 current platform_lanes contains Linux only; its original Windows NOT_RUN row is retained under historical_platform_lanes. This retires no Linux acceptance obligation, changes no task status and invents no Windows pass. Counts57/33/10, zero accepted milestones. Evidence evidence/studio/M1-owned-container-readback/windows-trace-retirement.json.


T010/T033 progress2026-10-30: Owned container readback progress2026-10-30: candidatec8336a296bd9daffb9d5404024d78698e0d6135a implements ADR-0043 with separate optional Android shutdown, one container Stop attempt and fresh exact configuration/start-identity readback, constant bounded codes and canonical terminal resource facts under unchanged budgets. A complete real Autoverse baseline loses acknowledgement after actual Docker Stop exit0 and reproduces unknown; preserve that and the prior uninstrumented failed cleanup.165 actual enrolled Autoverse API/native CLI and4 native browser checks pass on432 unchanged inputs/6UI. Clean offline package166 matches160 committed payloads,6 tested UI assets and canonical SDK12615d402. Three complete installed classic cases pass (Stop acknowledgement loss, optional Android shutdown acknowledgement loss, nominal original Docker), including native publication, active refusals, original completed Stop/same-key terminal retry and valid canonical cleanup facts. Each has16 original processes absent,3 exact container/config/start identities stopped,rootlockreleased;21 original platform files unchanged. This is component evidence, not the complete security/lifecycle matrix or new Maestro/Argus/physical acceptance. T010/T033 remain in_progress;57/33/10, zero accepted milestones. Evidence evidence/studio/M1-owned-container-readback/.


T010 progress2026-10-30: Session/portable-content progress2026-10-30: candidate90d6a452ed84cd93c9013ebb502a80e1bef0e94a implements ADR-0044 finite native-session authority, exact safe CSRF comparison, finite UTF8 opaque bodies/keys, common early-response security headers, bounded/redacted diagnostic locations and known credential/escaped-string screening across names/layouts/source/import/export. Original122 cases106fail/16pass and added22 cases18fail/4pass remain; an interim gridToken false positive is separately reproduced and repaired with exact-idToken/ordinary-name controls. Final317 enrolled Autoverse API/native CLI and8 native browser checks pass on435 unchanged inputs and6UI. Clean offline package167 matches161 committed payloads,6testedUI and SDK12615d402. Its complete installed actual demo refuses12 invalid-caller input/Stop attempts without mailbox/command/lifecycle/idempotency effects, then passes existing native publication/admission/integrity negatives, owned Stop and same-key receipt;16original processes absent,3exact containers stopped,rootlockreleased,21platformfiles unchanged. T010 stays in_progress for bounded exchange/imported-evidence/metadata reads and full security/import/execution review.57/33/10,zero accepted milestones. Evidence evidence/studio/M0-session-portable-boundary/.


T010 progress2026-10-30: Bounded exchange progress2026-10-30: candidate0dd2db26bc3d620ec778dae23ff8d901239f7c2f implements ADR-0045 anchored native download/export/imported reads, exact captured-journal verification, original source scope/status and stored imported-source digest/manifest checks. Precise20-case baseline retains15 failures/5 controls with other phase/test corrections qualified. Final337 enrolled/recorded Autoverse API/native CLI and8 native browser checks pass on436 unchanged inputs/6UI. Clean offline package167 matches161 committed payloads/6UI and SDK12615d402. Complete installed actual classic demo passes original snapshot/journal export, preserved external_demo/available, inert unsupported-reader import/detail and identical export receipt alongside native publication/authentication/admission/integrity refusals, owned Stop/same-key receipt.16original processes absent,3exact containers stopped,rootlockreleased,21platformfiles unchanged. T010 remains in_progress for remaining native metadata/inert import/full execution review;57/33/10,zero accepted milestones. Evidence evidence/studio/M0-bounded-evidence-exchange/.


T010 closure2026-10-30: Full Linux security clause closure2026-10-30: candidate911d26b7401fb54a3d739d2afa44e9b99745e024 completes original T010 sessions/origins, bounded native project/revision/private-sidecar/exchange/snapshot/report access, inert imports, redaction/known credential exclusion and admitted execution/explicit ownership. ADR-0046 repairs native report links/shared/oversize/duplicate keys with1MiB/four-attempt capture, bare/escaped executable profile metadata, unsupported archive kinds and self-export ratio mismatch without relaxing import limits. Original failures and test assertion corrections remain qualified. Final395 Autoverse API/native CLI and8 native browser checks pass on438 unchanged inputs/6UI. Clean offline package167 matches161 committed payloads/6UI and SDK12615d402. Complete installed actual demo runs from byte-exact imported source with same authoritative plan/semantic identity only after explicit preflight/Start, and passes native publication, unsupported Pause/rerun refusal, live invalid-caller/admission/integrity negatives, original Stop/receipt retry and immutable evidence exchange. Original/imported/frozen sources independently match;16original processes absent,3exact containers stopped,rootlockreleased,21platformfiles unchanged. Full source/trust-boundary clause audit separates private server protocol from untrusted portable projects and preserves unfinished lifecycle/hardware/human gates. T010 completed;58/32/10,zero accepted milestones. Evidence evidence/studio/M0-native-metadata-inert-imports/.


T011 full clause closure2026-10-30: runtime candidate918d2b09604650cc10bfe018c1eae94304c601d1; owned executable reference plus separate fake/recorded fixtures, nine controlled native failure boundaries, clock/version/scope catalogue and fresh locked root ownership. Final157 actual Autoverse API/native launcher and8 browser checks, plus user-approved T011-only reference10 cases (8 original workers/10 rootlocks), pass on447 unchanged inputs/6UI. Clean offline package167 matches161 committed payloads/6UI, SDK12615d402; installed reference normal/repeat and complete actual installed Autoverse imported-project demo pass.16original Autoverse processes absent,3exact containers stopped,21original platformfiles unchanged,rootlockreleased. Post-proof descriptive manifest reconciles only Linux/x86_64 support,checkerpasses; historical snapshots untouched. Original phases/failures remain qualified. T011 complete;59/31/10,zero accepted milestones. Evidence evidence/studio/M0-provider-fixtures/. T012 and full lifecycle/hardware/human/milestone gates remain separate.


T014 full foundation verification2026-10-30: source candidate5150e91df640a5dce242075af5dc660b5e155d50;427 actual Autoverse API/native CLI and8 native browser checks pass with zero skips/flakes on448 unchanged committed inputs/6UI. Six full public CLI/library/HTTP plans agree across original YAML, comments/CRLF and reordered renamed JSON; native reopen preserves source/layout separately under exclusive root ownership. Security/native writes/inert imports/provider contracts checked together. SDK12615d402 matches10 installed public execution modules. Exact selected blueprint0741e01 still generates its own XDL/private runtime; standalone xverse.lite remains blocked pending provider-specific public effective-input mapping and permitted environment, with direct refusal/no fallback. Existing installed actual Autoverse demo is inherited on166 matching payloads including runtime/UI, with one explicitly disclosed descriptive-only manifest difference; no new whole-package or Lite/reference execution claim. Self-review only, no independent milestone acceptance. T014 complete;60/30/10. Evidence evidence/studio/M0/foundation-20261030/.
T012 precise dependency classification2026-10-30: public Maestro exists at the selected pin; the standalone Lite provider-specific public effective-input mapping and permitted live environment remain missing. T012 stays blocked; no task IDs, requirements or authority changed.


T021 full native conformance2026-10-30: candidatef17b29482deac85ac576640a2bf55e5b72857b2c; three actual Autoverse cases pass on449 unchanged committed inputs/6UI/21original platform files. Complete demo uses frozen duration30 while a separate active duration31 draft changes authoritative plan/semantics. Concurrent initial/retried Start, changed-payload conflict, unsupported controls, ownership-unknown Stop refusal/restoration, original backend crash and same-worker/retry recovery, natural finish, startup Cancel/retry and actual original CARLA pidfd loss are verified.22recorded component instances+3workers exited,4nativebackend launches absent,3exact containers stopped,3rootlocks released; canonical snapshots/plan/journal/cleanup and ledger counts independently read back. Original driver-identity and inspector failures remain qualified; successor original-child guards pass. No new runtime/UI code or broadened reference exception; prior427API/8browser inherited via448 unchanged inputs, not rerun. T021 complete;61/29/10,zero accepted milestones. T025/T033/Lite/physical/human/whole acceptance remain separate. Evidence evidence/studio/M1-native-autoverse-lifecycle/.


T025 scoped progress2026-10-30, candidateed958f33a7111037f1babe911cad443922d07600: actual native/browser red demonstrates missing canonical command.failed for an accepted Autoverse Start that fails before running. Classic worker now emits the existing kind with original operation/run/snapshot/code before terminal state; later runtime failure cannot retroactively fail completed Start. Generic Results filter includes all six command outcome kinds. Final two actual Chromium/native cases pass on452 unchanged Git-bound inputs/6privateUI; startup partial execution and complete-demo runtime-failure guard remain distinct.19recorded component instances+2workers exited,2backends/2browser drivers absent,3exact containers stopped,2rootlocksreleased; independent source/ledger/journal/resource readback passes,6originalUI/21platformfiles unchanged. Original red/test-locator error retained. T025 remains in_progress for two-tab/duplicateStart, UI-loss, order, default1000-window expiry and resync. Counts61/29/10,zero accepted milestones. Evidence evidence/studio/M1-autoverse-start-failure-events/.


T025 completed2026-10-30: final candidate022794083415b45a099264e557e64b6f2d7946c0 passes actual complete native Autoverse browser double-click/two-tab lost-Start retry, changed-body409, duplicate/reversed original SSE delivery, all-page close/reopen without ownership loss or Start, and exact Stop key/body/receipt retry. Ordinary native telemetry crosses unchanged default1000 replay boundary: acknowledged59, real410 missing60–62/count3, recovery200/omitted862/original watermark1062; final valid1064-record journal and unchanged raw prefix. Final453Git-bound inputs/6UI; predecessor short cohort is explicitly qualified for2expiry-only test differences, all app/UI/locks unchanged. Original failed-Start/runtime guard cases inherited through450 unchanged inputs, not rerun. Separate same-agent source/ledger/plan/journal/resource readback passes;32recorded components+2workers exit,2backends/2browser drivers absent,6exact container Stop checks across3 legitimately reused containers,2rootlocksrelease,6operatorUI/21platformfiles unchanged. Initial uncommitted short pass and both failed expiry attempts remain qualified; reset and publication timing causes unestablished. No new control timing/package/whole-platform/physical/human/AC/milestone acceptance. Full literal clause audit closes T025 only;62/28/10,zero milestones. Evidence evidence/studio/M1-native-autoverse-session/.


T033 progress2026-10-30: candidate6847b974e8f71aadc614bb69562373597ea86ae4 repairs actual Autoverse exclusive-journal-create failure before resource acquisition under ADR-0050. Two real red cases expose unknown startup/cleanup; the worker now publishes existing EVIDENCE_OPEN_FAILED with original owner, no acquired resources and unavailable native evidence, preserving pre-existing objects and independent invalid-reader status. Failed report publication remains unknown. Three native/browser negatives and one complete nominal demo pass on456 unchanged Git-bound inputs/6UI; actual startup rejection/recovery text, protected private identity, original receipts/snapshots, no invented canonical events, two-tab/order/UI-loss/Stop retries and native release are verified. Separate same-agent source/ledger/journal/native readback passes;16nominal components+4workers exit,4backends/4browser drivers absent,3exact containers stopped,4rootlocksrelease,6operatorUI/21platformfiles unchanged. Early failures/test corrections/source archives retained; all other existing worker functions semantically unchanged. This actual integration supplement does not replace the original owned-fixture matrix or resolve its earlier late-Stop mismatch. T033 remains in_progress;62/28/10,zero milestones. Evidence evidence/studio/M1-autoverse-journal-opening/.

T068 completion (2026-10-30):54 actual classic/platform Autoverse API cases and one complete native browser/demo pass on 458 committed inputs/six new UI assets. Combined authoring/deployment/connection, direct coupling/deployment/capability negatives and supported copy migration verified; source/native cleanup readback agrees. Other99 task records and all acceptance/milestone gates remain unchanged. Counts63/27/10; see evidence/studio/M2-integration/{verification,clause-audit}.json and review.md.

T082 Autoverse matrix (2026-10-30): 77 passing API/library/actual-recording projection checks on 460 unchanged committed inputs; all source/evidence bytes preserved. This supplements target/time/observer/fault refusal, payload/count bounds and intent/observation separation. Positive scheduled activation/recovery/effect matrices remain incomplete; checkbox/status stay in_progress and counts 63/27/10 are unchanged. See evidence/studio/M4-autoverse-scenarios/{verification,clause-audit}.json and review.md.

T082/T083 positive input-loss component (2026-10-30): classic Autoverse 0.2.0 validates existing public fault timing and executes bounded browser-frame loss. 159 API cases / 10 causality-unit guards and a complete actual demo pass, including 2 recoveries / 1 active-Stop interruption, exact source/plan and owned shutdown. Original scheduled measurement-hold model, full stimulus/observation-cost authoring and forms/clock integration remain open; task statuses stay in_progress, counts 63/27/10 unchanged. Evidence: evidence/studio/M4-autoverse-input-loss/.

T082 completion audit (2026-10-30): all original test-specification clauses covered by169 actual Autoverse API/library cases and complete native positive fault execution;465 source inputs/canonical journal reverified unchanged. T083/T084/full AC025 remain open. Counts64/26/10; see evidence/studio/M4-scenario-test-closure/.

T083 backend completion (2026-10-30): 204 actual-enrolled Autoverse API/library checks and complete actual native demo on identical 468 source inputs. Added coherent read-only Scenario inspection, exact-unit declared observation budgets and frozen selection retention at Start; retained initial failures and verified immutable plan/canonical/native release. Literal backend clauses complete; T084/full AC025/conditional model admission remain separate. Counts 65/25/10; no milestones accepted. Evidence: evidence/studio/M4-scenario-admission/.

T084 Scenario support inspection (2026-10-30): two actual native Autoverse browser cases pass at 1024×768/1440×900 on 471 source inputs/private UI. Chosen provider/revision support and observer budgets/unknown costs, real-edit invalidation and keyboard focus verified after retained initial focus failures. Zero run/operation/snapshot/preflight allocation; original evidence/UI preserved. Guided fault timing and further timeline work remain; status stays in_progress, counts 65/25/10 unchanged. Evidence: evidence/studio/M4-scenario-inspection-ui/.

T084 guided fault timing (2026-10-30): 73 affected Autoverse checks, real browser authoring at both desktop sizes and a complete actual demo pass on 475 inputs. Three faults authored through forms; first activation 5000 ms/duration 3 s retained, unsupported metadata/profile/payload preserved. Two recoveries/one active Stop and immutable plan/canonical/native release verified. Timeline integration remains; all 100 statuses unchanged, 65/25/10, zero milestones accepted. Evidence: evidence/studio/M4-gui-fault-authoring/.

T084 completion (2026-10-30):170 actual Autoverse checks, two browser cases across both desktop sizes and complete native demo verify original forms/clocks/intent/observed/unavailable clauses. Version1.1 scopes3intent intervals/11canonical fault rows; ordinary telemetry unmapped,1.0 preserved. Real draft edits preserve frozen timeline identity. Counts66/24/10, zero milestones accepted. User requested pause after current task. Evidence: evidence/studio/M4-fault-timeline/.

T088 progress2026-11-04: frozen assessment inspection now clears departed context,
validates exact run/snapshot/definition identities, distinguishes unavailable/empty,
cancels obsolete/sibling reads and exposes bounded history/provenance. Final14
scoped checks pass on494unchanged inputs/6privateUI, preserving original/copy
recordings and ledger counts. One result-card case is explicitly synthetic; actual
Autoverse evaluator-profile admission and remaining full acceptance are unverified.
See `evidence/studio/M4-frozen-assessments/`. T088 remains unchecked;66/24/10 and zero
accepted milestones. tasks.md and traceability.json are updated together.

T088 prerequisite2026-11-04: ADR0056/source1fdfb34 adds protected assessment
reader/mapping support and backend refusal before unsupported evaluation acceptance;
reference-shaped payloads cannot grant external coverage.32recording/Python and19
browser/guard checks pass on496unchanged inputs/6privateUI, with immutable original/
copy records and no new ledger/idempotency entries. Actual Autoverse definition and
measurement mapping remains unimplemented/unverified. Evidence:
`evidence/studio/M4-assessment-evidence-admission/`. T088 remains unchecked; statuses
and all original milestone/acceptance obligations are unchanged.


T088 component closure 2026-11-04: source `dfe5f094280bed3f5a8fd1eefd945d8fbb0648a0`
passes the complete native Linux Autoverse demo, three real browser journeys at both
required viewports and 71 affected guards on 503 unchanged Git-matching inputs and
six unchanged private UI files. Six actual frozen jobs display pass, intentional
fail, incomplete coverage, numeric metric, incompatible unit and unavailable clock,
with definition/evidence/evaluator/mapping provenance and correlated scenario/fault
markers. Actual lost-ack retry and draft edit/reload/restore preserve frozen identity.
The 93-record journal is valid; original run processes/backend/browser drivers exit,
three exact containers stop and root lock releases. New isolated resources reuse
existing Autoverse assets while preserving the original containers/network/sources.
See `evidence/studio/M4-recorded-assessments/` and ADR-0057. Literal T088 display
clauses complete: 67 completed / 23 in progress / 10 blocked; zero milestones accepted.
Mapping scope is recorded bridge acknowledgements; continuous/physical-state
coverage and broader AC025/AC026 remain open. Current supplied AGENTS requires
Windows verification; this Linux result does not establish it. Earlier scope notes
and all original failed attempts remain historical evidence.


T089 partial contracts 2026-11-04: source `89c973b` passes 46 checks on 504 unchanged
Git-matching inputs. Decoded actual Autoverse snapshot planner/state contracts,
separate real SQLite reopen and authenticated unsupported-provider refusal cover
bounded matrix/cardinality, stable keys, slots, rollback, cancellation and semantic
reconciliation. Four original numeric/stop-policy failures are repaired and retained.
Actual ready Autoverse snapshots still cannot acquire reference campaign authority;
refusals allocate no campaign/run/operation/idempotency and invoke no readiness or
dispatch. No workload, native crash, reservation or applied-seed result is claimed.
See `evidence/studio/M4-campaign-contracts/` and ADR-0058. T089 remains unchecked: live
child snapshots, provider parameter/seed admission, reservations and native
crash/cancellation/retry remain incomplete. Counts 67/23/10 and zero accepted
milestones stay unchanged. Latest supplied Windows verification remains unproven.


T089/T090 implementation and test-definition closure 2026-11-04: source `22a306b`
passes 145 affected guards and actual browser preview/history/frozen-child inspection
at both required viewports on 513 unchanged Git-matching inputs. Three real native
cases (natural, cancellation, post-ack backend restart) yield five complete-demo
children with Android/APK, vehicle speed, exact retry identity, immutable snapshots,
newer-draft preservation and owned cleanup. Original failures remain retained.
Private enrollment recovery rechecks identity without weakening full readiness;
Unicode provenance preserves the existing planner identity. The clause audit closes
the literal implementation/test-definition scope under current admitted limits.
Counts: 69 completed / 21 in progress / 10 blocked; zero accepted milestones.
See `evidence/studio/M4-installed-campaigns/`. T095/full AC-028 retain the broader
current-provider fault/pre-ack/failed-child/GUI-submission matrix and combined
acceptance. Physical reservations, applied seeds, Windows, hardware/human/AT and
other release gates are not established by these component closures.


T091 installed frozen-rerun progress 2026-11-04: backend `640169e` admits exact
historical classic Autoverse 0.3/0.4 inputs on the same installation through full
current preflight and independent Start. Forty-two actual-recording/native
read-only admission/publication guards pass. Current UI `8e2e597` passes one
recorded comparison journey at both viewports, including a labelled retained-
acknowledgement/foreign-child transport fixture; inspection creates no preflight,
run, operation or evaluation. Two actual new children fail CARLA readiness and
retain failed lifecycle/partial evidence despite completed child-creation receipts;
all six retained component owner instances, two workers and two backends are
absent, three enrolled containers stopped and roots released. A private authenticated
virtual display avoids changing the unresponsive desktop, but simulator/GPU readiness
remains unresolved. No successful full rerun, numeric telemetry pairing, deterministic
replay or Windows verification is claimed. T091 stays in_progress; 69 completed /
21 in progress / 10 blocked, zero accepted milestones. Evidence:
`evidence/studio/M4-installed-frozen-reruns/`; ADR-0061. Original 639 resolved payload
and 93 host-file hashes match; original system Docker stays inactive and host TAP
absent. Full acceptance and all other task statuses remain unchanged.

T093 component closure 2026-11-04: source `0bb5af6f726b2037b860b249445af16417e1974d`
passes 83 actual-recording guards, native exchange across three isolated Linux
workspaces and one real browser journey at both viewports with four actual uploads.
All 527 inputs match Git and final stages; six UI assets reproduce exactly.
Protected snapshot binding, sanitized inert project/evidence/report exchange,
exact dependency identities including compiled Profile pins, original 1.0 report
compatibility, invalid versus unavailable integrity and incompatible host-local
binding refusal are verified. Six recorded evaluations and two annotations preserve
identity/history. No new run, operation, evaluation or dependency fetch is created.
Original assets remain unchanged; four native backends exit and three roots release.
See `evidence/studio/M4-native-autoverse-exchange/` and ADR-0062 for the clause audit,
separate same-agent review and exact packages. Counts: **70 completed / 20 in progress
/ 10 blocked; zero accepted milestones**. T091/CARLA, full T095/AC-029, Windows and
broader release/human/AT/performance/package/independent milestone gates remain open.

T039/T098 installed recovery progress2026-11-04: source `96f4b9f41aaa3a2c9f4239e160a2e83b518c3eb3`
passes clean183-payload pinned prepared-cache offline installation, automatic package
UI discovery, Unicode ownership/restart/full backup/restore/corruption/non-overwrite
and controlled known-schema0 copy migration. All529 final inputs match Git;
three real browser checks pass across both viewports with four actual uploads.
No new run, operation or evaluation is created; original recording and639+93
asset hashes match. Four original backend instances exit and three roots release.
Three earlier focused Autoverse discovery/unavailability guards retain an explicit
driver-only source amendment. Current host reporting follows ADR-0063: native Linux
and Windows required, Linux recorded, Windows NOT_RUN; old ADR-0036 evidence retained.
See `evidence/studio/M1-installed-autoverse-recovery/`. T039/T098 stay unchecked;
all task statuses remain70 completed/20 in_progress/10 blocked, zero milestones.
Windows, clean-host/network provision, full acceptance and independent review remain
open. T091 CARLA readiness is unchanged; no simulator rerun was attempted.

T067 finite-reference verification closure2026-11-04: Autoverse-based inert fixtures
meet200visible Elements/400connections and50000events/200displayed rows. All30-sample
series after1documentedwarmup pass independently at1024x768/1440x900: open/validation
p951167.5/1285.7ms, selection47.0/45.9ms, history411.5/407.5ms against unchanged
3000/150/2000ms thresholds. Native keyboard structured alternatives/focus/paging,
actual200CSS/viewport-visible nodes/400edges, bounded rows and no overflow pass.
Source2e0c782 contributes534 exact tested inputs; current49d4c56 adds only two separately
verified preparation/visibility tools. Duplicate large-resource inspection parsing
is removed with8actual-source guards; all sources, original93-record journal and
639+93asset hashes remain unchanged. See `evidence/studio/M2-operability/autoverse-20261104/`
and ADR-0064 for every literal task clause, raw measurements and original failures.
Counts: **71 completed / 19 in progress / 10 blocked; zero accepted milestones**.
T038/full critical-workflow/a11y matrix, current Windows obligations, live producer/
control, other engines, hardware/human/AT, packaging and full AC030/031/SC008 remain
independent and unwaived. T091 CARLA readiness is unchanged; no new simulator run.

T033 terminal-capture verification progress (2026-11-04): three contributor test
files still injected delayed reports through Path.read_text after secure report
acquisition moved to the anchored bounded reader. The original 57 cases produce
16 failures / 41 passes; the corrected injection passes all 57 on baac6a7, with
all 83 original assertion ASTs unchanged and 536 Git-matching inputs stable.
Production/runtime/frontend inputs are unchanged. See
`evidence/studio/M1-terminal-capture-20261104/`. No executable reference workload,
simulator or physical action was run. T033 stays in progress; the historical
late-Stop cause, full matrix, Windows and milestone gates remain open. Counts
remain 71 completed / 19 in progress / 10 blocked, zero accepted milestones.

T091/T097 original-observation playback progress (2026-11-04): the actual completed
Autoverse journal supplies21 original telemetry receipt records for bounded native
keyboard record playback/paging, without inventing a signal or clock projection.
Source9895675 passes22 checks at both widths, the existing recorded comparison
journey and the original finite200/400 and50000/200 benchmark with30 samples after
one warm-up. Both page-focus failures are retained before repair. All541 selected
inputs and six reproduced UI assets bind final phases; backend/runtime sources,
original canonical bytes and execution ledger counts remain unchanged. Evidence:
`evidence/studio/M4-original-observation-playback-20261104/`; ADR-0065. No new live
execution. T091's fresh rerun/CARLA prerequisite, broader T097/Windows/full acceptance
remain open. Counts stay71 completed /19 in progress /10 blocked, zero milestones.

T091 numeric comparison admission repair (2026-11-04): an unknown-source inert
counterexample previously became compatible and actual Autoverse decoded-copy
fixtures acquired reference units from shape. Source73039ef gates that decoder
through existing admitted codec/context identity, preserves original integrity/
status/configuration and leaves unsupported source completeness uninterpreted.
Known reference partial evidence remains blocked. Final62 focused, one native
comparison case/both widths and22 playback checks pass on543 stable Git-bound
inputs and six unchanged UI assets. All84 original report assertion ASTs remain.
See `evidence/studio/M4-comparison-evidence-admission-20261104/` and ADR-0066.
No new reference/simulator/device workload; original canonical bytes and execution
counts stay unchanged. T091/T097/full rerun/Windows/acceptance remain open. Counts
stay71 completed /19 in progress /10 blocked, zero accepted milestones.

T075 observation clock repair (2026-11-05, ADR-0070): oversized backend/stored
clock integers use the existing typed refusal; malformed provider uncertainty
remains an invalid response and known clock unavailability survives delegation.
Authenticated Linux ASGI fixtures preserve original receipts/corrupt bytes and
refuse redelegation. No endpoint, physical command or runtime authority is added.
T073/T074 integration prerequisites and T075 remain open; no task closes. Evidence:
`evidence/studio/M3-probe-clock-overflow-20261105/`. Latest user instruction is to
finish this current repair/verification, then pause all work until explicit resume.
Final candidate a92f42e passes59 checks (18 new,41 unchanged), lint/format,
architecture and planning-package checks on551 unchanged Git-bound inputs. The
current task is finished; all work now stops. Windows remains independently
frozen. Counts71/19/10; zero accepted milestones.

T038 diagnostic recovery progress (2026-11-05, ADR-0071): the shared readiness/run
explanation now offers an explicit refresh/retry read. Its stable button preserves
keyboard focus through recovery and respects a newer focused action. Actual
copied Autoverse facts, keyboard event navigation, selected contrast, a labelled
HTTP503 followed by actual recovery, and delayed actual replies are verified at
both desktop sizes. Final committed source60afba9 passes six diagnostic checks
and the original unchanged22 playback checks on553 stable Git-bound inputs and
six reproduced UI assets. Build/typecheck, lint, architecture and planning pass.
Original two red failures and the initial six-case cohort are separately retained
at `evidence/studio/M1-diagnostic-keyboard-20261105/`. No provider/model starts and
no Windows work is resumed. T038/T097 stay open; counts71/19/10, zero milestones.

T038/T097 evidence-import navigation progress (2026-11-05, ADR-0072): native
keyboard file-choice handoff, actual valid/damaged Autoverse inspection, selected
contrast and malformed-ZIP recovery extend the Linux critical-flow matrix. Late
actual201/422 replies cannot replace Home/Catalog or a newer selection. The latest
busy label survives an older completion; accepted imports remain retained without
run authority. Initial14 browser checks pass with12 inert imports and unchanged
execution ledger/canonical evidence. The first legacy1.0 archive had four missing-
profile fixture failures, separate from eight actual UI-context counterexamples;
current prepared1.1 passes normal keyboard inspection on the original product.
Final source36861b2 passes14 new keyboard cases,1 original inspection case,
6 existing diagnostic cases and22 existing playback cases, on555 stable Git-bound
inputs and6 reproduced UI assets. Existing imported-file preservation is broadened;
14 prior canonical files match after final verification. Build/typecheck, helper
lint, architecture and planning pass. Qualified evidence/review is retained at
`evidence/studio/M4-evidence-import-keyboard-20261105/`. T038/T097 remain open;
Windows stays frozen; counts71/19/10 and zero accepted milestones are unchanged.

T091 post-reboot preparation (2026-11-05): the old namespace owner birth no longer
matches, so old native wrappers/enrollment are historical. A fresh private rootless
namespace/endpoint reuses the separate test environment's3 cached image IDs;8 test
containers stay stopped. Four approved virtual TAPs are recreated only inside that
namespace and KVM API12 is observed. System Docker identity/host interface names
remain unchanged. No guest/simulator/workload starts and no live admission is
claimed. Fresh native wrapper, CARLA overlay/private display, enrollment/readiness
and complete actual rerun observations/cleanup remain required. T091 stays open;
counts71/19/10,zero milestones; Windows remains frozen. Evidence:
`evidence/studio/M4-autoverse-postboot-environment-20261105/`. Goal stays active.

T091 fresh live verification progress (2026-11-05, ADR-0073): fresh native entry,
private X11 framebuffer, unchanged pinned CARLA overlay and exact current enrollment
are verified. Historical installation identity stays incompatible; no guard is
weakened. A new original full two-child campaign passes Android/APK, vehicle speed,
canonical integrity and cleanup. Its separately captured isolated ADB helper is
closed after ownership/private-network/empty-device checks. An actual fresh-source
rerun also reaches Android/speed and stops with complete cleanup, but its verifier
then fails stale provider-identity/diagnostic expectations. Those two contributor
expectations are repaired:29 original assertions remain unchanged and exact left/
right identity assertions are added. Actual retained-record comparator cases pass
both same/different provider relations. Full repaired rerun repeat and original
clause audit remain pending; no task closure. Evidence being retained at
`evidence/studio/M4-fresh-autoverse-rerun-20261105/`. Counts71/19/10,zero milestones;
Windows remains frozen; the full goal stays active.

T091 final fresh-source verification checkpoint: 2026-11-05 final fresh-source rerun checkpoint: complete actual native rerun passes on f96fe961dd21c8aba8f67df468c1e2a29c354e5f after ADR-0073 verifier repair. Original full rendered/sensor/Android/vehicle pipeline retained;81 valid canonical records/28 observations,16 original resource process instances exited,3 exact runtime containers stopped,18 captured driver descendant handles exited. Original/copy recording and current draft preserved; retries/admission/read-only ledger assertions pass;555 source inputs/6 UI assets unchanged. First failed verifier and campaign pending-helper observation retained separately; both isolated ADB helpers closed with verified ownership/private network/empty devices. Private display/overlay/rootless daemon stopped, all8 test containers stopped, host mount gone; system Docker identity/host interfaces unchanged. Original T091 quantity/gap/clock/playback/rerun clause audit remains open; no new task closure or numeric compatibility/determinism/Windows/milestone claim. Evidence evidence/studio/M4-fresh-autoverse-rerun-20261105/. Counts71/19/10,zero milestones. User explicitly requested stop after current task; current verification/evidence checkpoint finished and work paused until explicit resume. Windows remains separately frozen.

T091 completed after original clause/evidence audit: 2026-11-05 original T091 clause audit completed on d29b3b2:68 comparison guards (including six explicit FR-059 dimensions),30 no-native-contact refusal cases and12 labelled no-op installation-verification/publication cases pass. Actual successful frozen-rerun comparison/original28-payload playback and provider-reply matrix5 plus existing21-payload playback22 pass at1024x768/1440x900 on546b59c; product/6 UI assets unchanged on d29b3b2. The current audit fixes an enabled rerun control for an uninstalled recorded provider (ADR-0074), with accessible unavailable explanation; backend unchanged. Earlier complete actual fresh native rerun f96fe96 supplies Android/APK/speed/canonical/cleanup/fresh-admission proof through139 unchanged backend/contract/config/lock inputs. Inert fixtures are not live readiness; initial monitor interruption and3 actual UI failures retained. Canonical sources/copies and ledgers unchanged, captured browser handles exited; partial FD observation qualified. All literal clauses/dependencies proven; T091 completed. Windows, physical/human/AT, combined AC-029/package/performance/independent milestone gates remain open. Evidence evidence/studio/M4-comparison-rerun-closure-20261105/. Counts72/18/10,zero accepted milestones. User resumed goal; Linux/Autoverse work active and Windows freeze unchanged.

T096 current performance component progress: 2026-11-05 current finite/queue progress: current native Linux CPU/device-isolated Autoverse-derived benchmark passes all six declared30-sample series after1warmup on db236b2: open/validation p95 1152.9/1249.7ms,selection46.3/46.3ms,history363.6/374.8ms at1024x768/1440x900 under unchanged3000/150/2000ms limits. Initial1024open warmup3711.9ms retained,not a cold-start pass. Actual200visibleElements/400edges separately verified; synthetic50000events/200rows remain inert provenance-based load. Backend332800000byte peak RSS sampled;canonical originals/prepared/copies and execution ledgers preserved;all captured11/10 process handles exit. Original stream suite24pass/1fixture source-identity refusal retained; new synthetic fixtures get matching unavailable/no-operation snapshots without weakening export guard;53stream/reader cases then pass with native subprocesses forbidden on88b7b12. Only two contributor files differ after timing; current production/sixUI bytes unchanged, visibility/helper change independently verified. M4 global feature availability checked,not concurrent live analysis. Full T096 real producer/accepted control-cancel under slow/high-volume presentation and complete queue/control portability/linked acceptance remain pending; no task closure. Next live lane requires fresh ownership/namespace/readiness of the separate approved Autoverse test environment. Windows remains required/unverified/frozen;goal active,72/18/10,zero milestones. Evidence evidence/studio/M4-performance/autoverse-20261105/.


T096 live pressure checkpoint: 2026-11-05 live pressure checkpoint: two complete actual rendered/sensor/Android Autoverse attempts reach real speed but fail409 CONTROL_LEASE_EXPIRED while maintaining input under concurrent history/comparison/campaign and paused SSE reads. Both original failures retained; fresh post-setup lease in final f2d18ce does not resolve expiry. Cost-aware verified-capture retention keeps original2-entry/64MiB budgets; source-backed red1/3 becomes3/3pass,93 contact-forbidden reader/stream guards and68 nonexecuting comparison checks pass. No accepted pressure Stop/Cancel or current finite-repeat claim; T096 remains in_progress. Independent cleanup confirms16 original resource instances/3 exact runtime containers released for each case,65/62 valid journal records, source/copy preservation and16/15 observed descendants exited. Isolated ADB/display/FUSE/rootless owners shut down;8 test containers stopped,host mount gone,system Docker/interfaces unchanged. Verification checkpoint finished with failures retained; work paused until explicit user resume. Windows remains frozen;72/18/10,zero milestones. Evidence evidence/studio/M4-control-pressure-20261105/.


T096 current Linux control/presentation verification: 2026-11-05 current Linux control/presentation component: full uninstrumented rendered/sensor/Android/speed Autoverse Stop and Cancel pass on7c9589b under real advancing producer plus paused/disconnected streams and explicitly inert50000-record history/M4 reads. Acknowledgments85.9/46.9ms,terminal cleanup36.58/30.14s,45/37 driver frames max128.9/159.2ms under unchanged0.75s lease; original request/HMAC/producer receipts, exact retries, frozen/source/copy/synthetic bytes and expected ledger deltas pass. All16 original resource instances/3 containers per case release; captured19/17 descendant handles exit. Fresh six original30-sample/one-warmup finite series pass at1024/1440: open1181.3/1220.0ms,selection46.4/45.9ms,history138.6/140.4ms p95 against unchanged3000/150/2000 limits. First1024open warmup3694.7ms retained,no cold pass. Backend sampled peak537427968bytes/716samples exceeds prior332800000; no general memory/GPU-health guarantee.210 affected nonexecuting checks/zero native contact and68 comparison checks pass. Seven original whole live failures, diagnostic/earlier passes, fixture/setup failures and wrong81-record comparison source remain qualified; original93-record comparison assertion preserved. Bounded source retention, lifecycle/derived observation separation with exact-row CAS, awaited current session lookup, owned late-container readback within original budgets and verified terminal history cache retain authority/integrity/unknown clock semantics. All owned live services shut down;8 exact test containers stopped,overlay mount gone,system Docker/interfaces unchanged. T096 stays in_progress for remaining required-host portability/full linked acceptance; Windows separately frozen. Counts72/18/10,zero milestones;full goal remains active. Evidence evidence/studio/M4-performance/control-20261105/.

T038/T097 scenario authoring keyboard progress (2026-11-05): 2026-11-05 scenario authoring keyboard progress: cc981c0 passes8 new authoring,6 existing diagnosis and14 existing evidence-import native Linux Chromium journeys at1024x768/1440x900. All565 selected source inputs and6 exactly reproduced UI assets match across final cohorts. Original2pass/6fail deletion-focus cases remain retained; an optional disconnected-opener fallback restores the matching Add control while Escape/rejected removals restore Remove. Copy-local actual Autoverse draft edits preserve opaque source and canonical recordings/execution ledgers; no provider/workload starts. Build/typecheck, helper lint, architecture/planning pass. T097 stays open for full added-flow lab/campaign/export and actual AT/required-host acceptance; Windows remains frozen. Counts72/18/10,zero milestones; goal active. Evidence evidence/studio/M4-accessibility/authoring-20261105/

T038/T097 campaign/inventory keyboard progress (2026-11-05): 2026-11-05 campaign/inventory keyboard component: cc459ab passes8 actual-retained-campaign/labelled-error and36 unchanged actual-empty/labelled-inventory Chromium journeys at both required viewports, on568 stable Git-bound inputs and6 exactly reproduced UI assets. Six initial campaign failures retain the missing child-heading focus/older-error routing defect; two baseline moved-focus controls pass on the original UI. Original six callbacks are unchanged; the guarded child-heading target repairs focus without stealing newer focus. Both final cohorts preserve original databases/recordings, copied canonical bytes and execution counts; zero new provider/preflight/workload/campaign and zero inventory mutative requests. All17/45 captured pidfds exit,0 capture races; no complete process/GPU-health claim. Build/typecheck, helper lint, architecture/planning pass. Full lab reservation/probe/binding, fresh campaign operations, assessment/export and actual AT/required-host matrix remain open; coverage.json records scope. Windows stays frozen; counts72/18/10,zero milestones; goal active. Evidence evidence/studio/M4-accessibility/campaign-inventory-20261105/

T038/T097 lab software-fixture keyboard progress (2026-11-05): 2026-11-05 lab software-fixture keyboard progress: 48cee68 passes84 selected native Linux Chromium cases at both required viewports (82 unchanged reservation/probe/recovery bodies plus2 native field-entry journeys). All570 source inputs match Git and stay unchanged. Every84 fixture host verifies6 selected UI files via504 HTTP hashes, equal to reproducedcc459ab assets with unchanged production/build inputs. Trusted optional fixture static-dir preserves its old default; initial Lab navigation uses Tab/Enter. Native0/60/90-second field entry, labels/focus/contrast/bounds, exact fencing reserve/renew/release and actual negative API/recovery cases pass. All84 hosts retain shutdown witnesses;175 captured pidfds exit,0 capture races/unreadable capture-time FD sets/GPU observations, no extra driver descendant cleanup. In-memory uncertainty remains:66 witnesses retain0 leases,18 retain1; no physical release/safety claim. All84 run/snapshot/campaign/evaluation ledgers stay empty.252 private bootstrap/session values excluded,84 private markers owner-only. Current lint/typecheck, architecture/planning and unchanged original test/production bindings pass. Full binding/substitution, assessment/export/fresh campaign keyboard, actual AT/device/required-host acceptance remain open; Windows frozen, counts72/18/10,zero milestones, goal active. Evidence evidence/studio/M4-accessibility/lab-operations-20261105/

T038/T097 historical assessment keyboard/focus/contrast progress (2026-11-05): 2026-11-05 historical assessment keyboard/focus/contrast progress: 27faf83 passes12 new native keyboard journeys and19 unchanged older browser/response checks at both required viewports, on572 stable Git-bound inputs/6 reproduced UI assets. Explicit inspection/paging focus is guarded by request/intent/current focus/dialog ownership; the display-identity/schema function is unchanged. Six initial product focus failures remain separate from two source-dialog test assumptions; corrected6 controls pass original UI. Intermediate10/2 retains a self-imposed2px outline assumption; native visible bounded1px focus satisfies the original visible-focus requirement. Actual disclosure text3.3855 contrast fails4.5 at both sizes; one CSS colour repair yields5.9306 on the same test file/threshold. A zero-selection grep and unsupported-mapping prerequisite assumption remain separately retained. Actual6 historical definitions/results preserve pass/fail/indeterminate/metric/error; current missing provider mapping remains unsupported and evaluation disabled. No new provider/model/evaluation; original/copy bytes and ledgers stable, roots release, captured21/16pidfds exit. Current lint/typecheck, architecture/planning,572source/6asset/Git/reproduction and14private-session exclusions pass. Full registered-mapping evaluation submission, other flows/actual AT/required-host acceptance remain open; Windows frozen; counts72/18/10,zero milestones, goal active. Evidence evidence/studio/M4-accessibility/assessments-20261105/

T038/T097 native export keyboard progress (2026-11-05): 2026-11-05 native export keyboard component: ff52456 passes8 distinct native Linux Chromium journeys at1024x768/1440x900, plus bounded readback of8 actual ZIPs. Project imports retain exact authored/layout bytes, distinct identities, empty private bindings and actual200/valid compiler semantic/plan digests; frozen evidence retains original snapshot/journal/6 recorded evaluations and inert authority. Labelled503 refusals preserve focus and actual retry yields one download. Copied ledger gains exactly8 export operations/8 idempotency receipts and2 project/2 importedEvidence records; original recordings/database/copied canonical bytes preserved. All575 selected inputs match Git;6 UI assets match previously reproduced27faf83 with unchanged production/build inputs. All17 captured pidfds exit,0 capture races/GPU observations where sampled; no complete short-lived coverage claim. Initial descriptor-content verifier assumption and stale outer read-only accounting failure remain qualified, not product failures; no unsaved raw traceback claimed. Lint/typecheck/architecture/planning and6 private-session exclusions pass. No provider/model/evaluation/campaign starts. T038/T097/full original acceptance remain open; counts72/18/10,zero milestones. Current verification checkpoint finished; work paused under user stop-after-current-work instruction until explicit resume. Windows independently frozen. Evidence evidence/studio/M4-accessibility/exports-20261105/

2026-11-05 work-state correction: user explicitly reactivated keep going without interruption after the export checkpoint. Continue the complete original plan; checkpoints do not authorize pauses. T038/T097 statuses and counts72/18/10 remain unchanged. Windows remains independently frozen.

T038/T057-T059/T097 offline binding progress: 2026-11-05 offline binding authoring repair (ADR-0080): source5ebd81c permits valid copied Autoverse binding edits without an installed runtime descriptor, retains blocked PROVIDER_UNAVAILABLE/null resolution and never substitutes a reference descriptor/configuration. Strict resolution/comparison/admission remains unchanged. Six new authoring/refusal cases plus26 affected backend checks pass;14 native keyboard journeys pass at1024x768/1440x900 on578 Git-bound inputs/6 unchanged previously reproduced UI files. Logical/opaque source, missing-asset422, exact physical compiler rejection, stale412/reopen and held actual-reply intent boundaries are verified. Initial locator/fixture/diagnostic assumptions and concurrent12pass/2timing failures remain distinct; isolated14pass with identical inputs/unchanged limits does not erase timing failures or prove contention performance. Original/copy canonical bytes and execution ledgers preserved, original handles/root released; final23 captured pidfds exit, incomplete short-lived coverage qualified. Lint/typecheck/architecture/planning pass; credentials redacted from failure headers/decoded attachments. No provider/model/device/evaluation/campaign starts. Counts72/18/10,zero milestones; full remaining matrix/AT/required-host/fresh mapping/campaign and hardcoded header-scope issue stay open. Goal ACTIVE without checkpoint pauses; Windows independently frozen. Evidence evidence/studio/M4-accessibility/bindings-20261105/

T038/T097 selected-provider scope progress: 2026-11-05 truthful selected-provider header: source06d8931 replaces hardcoded draft reference scope with selected provider identity/current declared scope or explicit unavailability, using strict Boolean availability and named status; historical run branch/admission unchanged. Four native cases (actual absent Autoverse and real core descriptor with inert source-only projects) plus14 unchanged binding journeys pass at both required viewports on580 identical Git-bound inputs/6 exactly reproduced UI assets. Twelve selected contrast measurements pass4.5 (label/id5.7174,warning5.4650,info5.2558). Same final tests fail4 on retained original UI; initial two header/two stale-list setup failures and first repair2pass/2setupfail remain distinct. Explicit fixture reload changes no product polling/timeouts. Backend32 inherited from5ebd81c through575 unchanged prior inputs including all backend/contract/test bytes, not rerun. Originals/copycanonical/executionledgers unchanged; scope cohorts add2 inert project records, no workload. Roots release, captured13/23pidfds exit; sampled coverage qualified. Seventy retained source/derivative hashes and10session-value exclusions; lint/typecheck/build/reproduction/architecture/planning pass. Earlier concurrent binding12/2 timing failures remain open; no general performance claim. Counts72/18/10,zero milestones; full fresh mapping/evaluation/campaign/AT/browser/required-host gates remain. Goal ACTIVE without checkpoint pauses; Windows independently frozen. Evidence evidence/studio/M4-accessibility/provider-scope-20261105/

T038/T097 genuine historical evaluation submission progress: 2026-11-05 actual evaluation submission keyboard component: source3f81c46 passes14 new native journeys and12 unchanged unsupported/read-only journeys at both viewports on583 identical Git-bound inputs/6 reproduced UI assets. Fresh normal launcher enrollment verifies94 files/3 stopped native containers in the newly owned private namespace; current provider0.4.0 genuinely admits historical producer0.3.0 mapping. Cached assets reused, all8 containers stopped, no model/guest/device/new runtime. Capture origin/intent/immutable context/read sequence repairs2 reproduced submission-focus failures; assessmentReport guard unchanged and newer Home/focus/dialog intent preserved. All6 outcome types match actual historical semantics, reasons, input digests and evaluator identity. Before/after-acceptance503 retries keep key/body; actual digest corruption refused before acceptance. Exactly24 new eval/operation/idempotency rows, old rows/canonical/originalDB/lifecycle preserved; only verified latest derived IDs/observationVersion+24 change. Direct authenticated unregistered API422 EVALUATION_EVIDENCE_UNSUPPORTED accepts nothing. FD-observation permission failure and over-strict copied-run equality/secondary wrapper failure remain separate retained harness history, not erased product failures. Lint/typecheck/build/reproduction/architecture/planning/independent readback pass;69 source/derivative hashes,9 session/control values excluded. Captured34/21 test pidfds exit and roots release; sampled coverage qualified. Private daemon/overlay/display intentionally live for immediate fresh campaign verification; all8 containers stopped, host Docker/interfaces unchanged. Prior binding12/2 timing failures remain open. Counts72/18/10,zero milestones; full campaign/AT/browser/required-host and original gates remain. Goal ACTIVE without checkpoint pauses; Windows independently frozen. Evidence evidence/studio/M4-accessibility/evaluation-submission-20261105/

T038/T097 evaluation component closeout and user hold: 2026-11-05 current evaluation keyboard component finished and evidence retained; user instruction to finish current work then stop is honored. No fresh campaign started. All three owned private infrastructure children exited through revalidated original supervisors; eight containers were stopped, original CARLA markers/host Docker/interfaces unchanged, private environment lock released. Shutdown retains overlay exit1 with empty diagnostics; verified original child exit is distinct from successful exit status. Seventy retained source/derivative pairs include final shutdown. Work waits for explicit resume; Windows remains independently frozen. No task status or milestone acceptance change.

2026-11-05 work-state correction after evaluation closeout: user explicitly reactivated keep going without interruption. Continue the complete existing plan; no automatic checkpoint pauses. Windows independently frozen; all task statuses and counts72/18/10 unchanged.

T038/T097 actual campaign creation/cancellation keyboard progress: 2026-11-05 actual campaign creation/cancellation keyboard component: source70b1982 passes8 new preview,2 full native campaign and8 unchanged retained-history journeys at both required viewports on586 identical Git-bound inputs/6 exactly reproduced UI assets. Three actual defects repaired:6.25px clipped matrix focus, diagnostic contrast4.368, missing accepted-cancellation report focus. Explicit origin reads supersede polls; origin supplied only for current intent and existing context/current-focus/dialog guards remain. Actual preflight/budget refusal, native keys, before/after-acceptance creation503 same-key/body retry, cancellation503/newer focus/dialog and actual retry verified. Two final actual campaigns each startone complete renderer/sensors/Android/APK child, observe nonzero simulated speed, verify frozen inputs, stop it and cancelone unallocated pending child. Six snapshot rows/files/digests and requested/effective identities agree; original projects/base snapshots unchanged. Each16 original component instances exit/3canonical container releases, latest3exactstopped; no contributor cancellation needed in final success. Original focus and harness/timeout/budget/readback failures retained; historical release versus latest reused StartedAt separated. Preflight setup30s matches existing nativeAPI bound; focus10s/workflow budgets unchanged; priorbinding12/2 timing failures unresolved. Read-only history preserves originals/canonical/database/ledgers; all test handles/roots release, all8cachedcontainers stopped, hostDocker/interfaces/CARLAmarkers unchanged. Four originalprivateinfrachildren remain owned/live for continuinggoal, no model/guest active.163sourceDerivativePairs/25sessionControlExclusions includingdecodedJSON. Component self-review only; full browser/AT/required-host/originalgates remain. Counts72/18/10,zero milestones, no task closure. GoalACTIVE/noautopause; Windows independentlyfrozen. Evidence evidence/studio/M4-accessibility/campaign-creation-20261105/

T042/T057-T059/T038/T096/T097 semantic validation-context amendment: 2026-11-05 ADR0081 semantic validation-context correction: source2c92117 passes2 actual admitted-schema rollback cases,8 immediate schema/cache cases (included in broader65),65 source/SDK/CLI/semantic contracts,32 deployment/backend regressions and14 native source-only binding journeys at both viewports. Fresh-default semantic helper lost configured schema: original semanticAPI200 and bindingrevision1->2 before listRuntimeError retained. Optional trusted adapter now carries application/project/rebinding/genericcampaign context through both validation checks; source/revision/history preserved on422 MODEL_INVALID. Existing exact cache identity/bounds/copies/failurepolicy and fresh public compiler unchanged; no descriptor fallback or runtime authority.588 finalGit/native/backend sourceinputs;83 frontend/build inputs and6 reproduced assets exactly inherited. Current23capturednativepidfdsexit, rootsrelease, originals/canonical/DB/executionledgers preserved; no new model/guest/referenceworkload/provider/device. Bounded fullprofile14 andlight14+32 diagnostic cohorts identify repeatedvalidation but do not explain earlier12/2 timeouts; current14/65 and separate32 backgrounds differ, no controlledspeedup/SLOclaim.31privateprofilehashes,76sourceDerivativePairs/9sessionControlExclusions;0newlint/20unchangedappfindings,4context-onlyASTchanges. All privateADB/display/overlay/daemon originalchildren stopped, overlayexit1retained,8cachedcontainers stopped/environmentlockreleased/hostDocker/interfaces/CARLAmarkersunchanged. Component self-review only; full original browser/AT/requiredhost/externalgates remain. Counts72/18/10,zero milestones/no taskstatuschanges; goalACTIVE, Windows independentlyfrozen. Evidence evidence/studio/M4-accessibility/semantic-context-20261105/

T038/T097 global shell scope progress: 2026-11-05 global shell scope correction: source808dc18 removesoneunconditional REFERENCE PREVIEW JSXbadge. Same4extendedactualprovider-scope keyboard journeys pass atbothviewports; original4fail onoldmarkup (compact1024CSS hidesit visually,1440 exposesit). Existing selected-provider/historicalscope remainscontextual; no newmaturity/readiness claim.6unchangeddiagnosticjourneys and12existingcontrastobservations pass.588Git/finalcohortinputs/6reproducedUIassets; onlyApp.tsx/scope-test differfrom2c92117,586otherinputs includingallbackend/tests identical, prior65/32 inheritednotrerun. Sourcefixtureprojectcounts1->3perScopecohort,1->1diagnostics; no model/provider/guest/evaluation/campaign/physicalaction. Originalrecording+DB/copiedcanonical/executionledgers preserved;31/13/15capturedpidfdsexit,rootsrelease, sampledcoveragequalified,infrastructureoff.43sourceDerivativePairs/6sessionExclusions includingdecodedJSON; typecheck/architecture/planningpass. Component self-reviewonly; fullbrowser/AT/requiredhost/externalgates andold12/2timingfailures remain. Counts72/18/10,zeromilestones,no taskclosure; goalACTIVE/nopause,Windowsfrozen. Evidence evidence/studio/M4-accessibility/shell-scope-20261105/

T030/T038/T097 retained-results and actual AT progress: 2026-11-06 retained-run selection and actual Linux AT progress (work begun 2026-11-05): source 240778b repairs fresh-browser missing selection and stale-list status precedence. Two original missing-control reds and two stale-metadata reds precede 16 passing selector journeys; unchanged six diagnosis and 22 playback journeys pass on the final six exactly reproduced assets. Two actual Chromium156/Orca42/AT-SPI2.44/SpeechD0.11.1/eSpeak NG->ALSA null journeys use 73 native XTest keys each through real retained Autoverse selection, Diagnosis and evidence navigation. 595 identical source inputs bind all final cohorts to Git; nine actual AT snapshots and 407 events per viewport have zero errors/drops/truncation. Original recording+DB/canonical/ledger guards pass; AT also checks copied project files and all non-session SQL records. Owned handles exit and roots release; process capture gaps are qualified, not full coverage. No workload/provider registration/guest/evaluation/campaign/physical operation. Typecheck/Ruff/syntax/architecture/planning pass; previous65/32 backend checks inherited through unchanged backend bytes. 510 retained pairs and 75 session/control exclusions include decoded JSON checks; historical exploratory/tool failures retained with source limitations. Actual automated AT scope is retained results/diagnostic navigation only: no auditory/human, full added-flow, Windows or milestone acceptance. Counts72/18/10, zero accepted milestones, no task closure. Goal ACTIVE without checkpoint pauses; Windows independently FROZEN. Evidence evidence/studio/M4-accessibility/retained-selection-orca-20261105/.

T038/T075/T084/T097 actual authoring/inventory AT progress: 2026-11-06 actual AT authoring/inventory progress: candidateee3b174 passes six real Orca/AT-SPI journeys (conditions, actual empty inventory, retained-results regression at both required widths). All599source inputs match Git/cohorts; six UI assets and earlier44native browser results inherited through exact unchanged production/test bytes. Conditions use actual XTest Ctrl+A/Shift/native keys, real invalid JSON announcement and AT editable-text readback, one normal SDK-validated semantic edit, persisted reopen/cancel and restored focus. Independent readback permits only selected project revision16->17, one revision seal and11new files; all previous bytes/other records/frozen inputs/ledgers/originalDB preserved. Empty actual inventory has2reads/zero writes and real completion focus/speech; no physical claim. AT acquisition waits independently of DOM within10seconds, retains each observation, no test retry. Sampled process captures qualified; all captured handles exit/rootsrelease. 395 retained pairs/48known session-control exclusions; exploratory instrumentation failures preserved, no product bug claimed. No workload/guest/evaluation/physical operation or human/auditory acceptance. Task counts72/18/10,zero milestones/no statuschanges. Windows frozen; goalACTIVE. Evidence evidence/studio/M4-accessibility/orca-authoring-inventory-20261106/.

T038/T097 stimulus actual AT progress: 2026-11-06 stimulus actual AT progress: candidate3ccd39a passes8 real Orca/AT-SPI journeys (stimulus via keyboard Close button plus conditions/inventory/retained regressions, both widths) on600 Git-identical inputs and6 unchanged reproduced UI assets. Native invalid-JSON speech, selected-source AT text, edited schedule AT value and create/update/remove focus/speech verified. Independent readback admits exactly3 selected-project revisions16->19 and expected files, restores original Scenario semantics and preserves all previous bytes/other records/unknown payloads/frozen evidence/originalDB/ledgers. Guard audit3 actual positives+28 corruption refusals is read-only. Two final direct-Escape source cases FAIL missing SSIP return-button utterance despite DOM/AT focus; installed Orca42 trace shows hidden select-menu context then silent locus update and duplicate-focus suppression. No hang/UI defect/fix claimed; Close alternative does not resolve that gap. Installed Orca unmodified; owned wrapper adds diagnostic line buffering/stack dump only. All captured handles exit/roots release, sampling gaps qualified. 554 retained pairs/54 known session-control exclusions; earlier failed probes retained. No provider/workload/guest/evaluation/physical operation or human/auditory/milestone acceptance. Counts72/18/10/no statuschanges; Windows frozen; goal active. Evidence evidence/studio/M4-accessibility/orca-stimulus-20261106/.

T038/T097 observer/metric actual AT progress: 2026-11-06 observer/metric actual AT progress: candidatedfaef4e passes6 real Orca/AT-SPI journeys (observer/metric authoring plus stimulus keyboard-Close and retained-results regressions at both widths), on601 Git-identical inputs/6 unchanged UI assets. Native sampling/acceptance Text values and checked observer verified. Actual422 referenced-observer removal is announced with project unchanged; Escape restores focus/speech. Dependency-ordered removal yields4 revisions16->20,42 expected files, original Scenario semantics and unchanged previous bytes/other records/unknown payloads/frozen evidence/originalDB/ledgers. New-path audit3 actual positives+27 corruption refusals is read-only; all4 prior verifier function ASTs identical. Each observer case30 snapshots, zero observation errors/drops/truncation. All captured handles exit/roots release, sampled gaps qualified. Prior direct-Escape source speech failures remain unresolved, not rerun or promoted; no production change. 289 retained pairs/21 session-control exclusions. No provider/workload/guest/evaluation/physical operation or human/auditory/milestone acceptance. Counts72/18/10/no statuschanges; Windows frozen; goal active. Evidence evidence/studio/M4-accessibility/orca-observers-20261106/.

T038/T097 initial-source focus repair: 2026-11-06 selected-source initial-focus repair (ADR0083): candidate2391af4 passes4 actual XTest/Orca/AT-SPI stimulus journeys (directEscape and keyboardClose,both widths) plus14 final native-browser cases (8 unchanged authoring+6 explicitlyinstrumented earlyResource/caret/Escape counters). Samecurrent601-input backend/testtools with old240778b UI reproduces missingSSIPutterance at1440; current6newUIassets reproduce exactly. OnlyViews initialeffect andauthoringTS change; other599inputs/backend/ATtools identical. Two browserframes, cleanupcancel, exactCloseorigin/currentfocus/connectededitor/topmodal guard coordinateinitialanchor without stealing newerintent; manualsource/ranges/bytes/persistence/authority unchanged. New counters exactprojectequal/zero writes. ActualAT independentlychecks3 revisions16->19/32newfiles, intermediateScenario states/unknownpayloads/allpreviousbytes/otherrecords/frozeninputs/originalDB/ledgers unchanged. AllcapturedATpidfdsexit withsamplegapsqualified; nativeoriginalhandlesSIGTERM-15/rootrelease retained, noalldescendantclaim. 295 pairs/22 knowncontrolstrings/8DBs includingnative locators; decodedJSONattachments sanitized. Exporterzeroexit/taggedhash assumptions correctedwithoutproduct/test changes. SpecificrecordedsourceEscape gapresolvedforthiscandidate; priorfailureshistorical. No workloads/guests/providerregistration/physicalaction/human/auditory/Windows/milestone acceptance. Counts72/18/10/no statuschanges, goalactive. Evidence evidence/studio/M4-accessibility/source-initial-focus-20261106/.

T038/T097 fault intent actual AT progress: 2026-11-06 fault intent actual AT progress: candidate5fd02bc passes6 real XTest/Orca/AT-SPI journeys (fault edit, fault source and stimulus regression,both widths) on602 Git-identical inputs/6 unchanged2391af4 UI assets. Timed Profile controls/actualAT numeric+opaque values, unavailableproviderchoice text, zero-duration clienterror speech/zeroPOST/projectunchanged, correction, Recoveryedit and removalcancel/remove verified. Source pair reads fullselected fault extension mapping and directEscapefocus/speech. Independentmain3revisions16->19/32files andsource2revisions16->18/21files preserveallpreviousbytes/otherrecords/unknownpayloads/frozeninputs/originalDB/ledgers andrestoreScenariosemantics. FivepreviousverifierASTsidentical. Audit6actualpositives+54record/file+12hash-consistentsemanticcorruptionrefusals leavesfixturesreadonly. Main29/source25snapshotsstaywithin32/115s bounds;allobservationerrors/drops/truncation0. Allcapturedoriginalhandlesexit/rootsrelease,samplinggapsqualified. 358 pairs/24 controlstrings/8DBs; exporterClosevsEscapeassumptioncorrectedwithouttestchanges/reruns. No production/providerregistration/workload/guest/physical/human/auditory/milestoneclaim. Counts72/18/10/no statuschanges. Userrequestedfinishcurrentworkandstop; workPAUSEDaftercomponent,Windows separatelyFROZEN. Evidence evidence/studio/M4-accessibility/orca-faults-20261106/.


Existing Autoverse blueprint reproduction progress (2026-11-10): user explicitly
requires reuse of the existing development blueprint, not a new Lite-only variant.
The unchanged autoverse-platform eight-file/six-binding System passes24 targeted
contracts,12 actual cached-Release native bridge contracts and2 native Studio /
Chromium journeys at1024x768/1440x900. Export/import preserves exact document
objects and both compiled digests; absent enrollment blocks Start and zero runs
are created. New from-scratch guide records actual host prerequisites, Android
router setup, complete rendered/sensor/drive/Stop checks and recovery. Fresh npm
install/build passes; fresh Python install fails because the configured remote
does not supply pinned SDK12615d4. Full live verification remains NOT_RUN with
8.7GiB available versus previous11GiB workload plus6GiB reserve; capacity question
is pending. Lite flow execution/fault scheduling are not wired into the existing
provider and are not claimed. No factory/provider/topology changes, original
project/history preserved, no task closures; counts72/18/10,zero milestones.
Original implementation hold and independent Windows freeze remain. Evidence:
`evidence/studio/autoverse-reproduction-20261110/`.


Existing Autoverse full local verification after capacity recovery (2026-11-10):
The earlier RAM block is resolved by the user. Fresh ownership/enrollment of the
separate prepared cache runs the unchanged default600-second autoverse-platform
System on93ef1d9. Actual rendered camera/radar/GNSS, owned native Pygame throttle/
brake, observed vehicle speed and Android APK/WebRTC/visible speed are verified.
Orchestration/Communications/Evidence tabs and one shared identity-verified capture
with426/1134/1560 records pass; requested/effective semantic and plan digests match.
Public Stop reaches stopped/aggregate cleanup complete,22 provider components
released;19 recorded process instances no longer live by exactPID/birth readback,
8 cached containers stopped. Original supervisor/infrastructure children exit,
overlay unmounted, host Docker/interfaces/originalCARLA markers unchanged. About
26GiB RAM available afterwards;435MiB unreclaimable and233MiB vmalloc show no
recurrence of earlier multi-GiB allocations. Two preparation-only helper failures
and a contributor cleanup-enum assertion error are retained and qualified; no
all-resource pidfd exit proof is claimed. Final recorded/assessed Argus verdict
remains incomplete for known drops/degraded intervals; live-writer corruption
diagnostics clear after sealing. Fresh Python source-distribution and missing
Lite flow/fault integrations remain open. Full original implementation hold and
Windows freeze preserved; no task closes,72/18/10,zero milestones. Evidence:
`evidence/studio/autoverse-reproduction-20261110/live-verification.json`.

Repository-based teammate handoff (2026-11-10): README links the existing guide
and its branch checkout, independent PASS/FAIL/BLOCKED procedure, actual clean
installation/live/Stop/memory observations and sanitized report requirements.
No new blueprint or handoff ZIP is created. The Studio handoff branch is local;
publication is not authorized and exact pinned platform SDK source distribution
remains blocked. No runtime is restarted, no task closes and counts72/18/10 stay
unchanged; original implementation hold and Windows freeze remain.

Studio teammate handoff publication (2026-11-10): user explicitly said push.
Branch feat/autoverse-reproduction-guide was pushed to origin; remote readback
verified initial handoff commit8bfab872d1d1615574827f06ee8d94b1f168b1eb.
Publication scope is this Studio branch only; no companion publication, broader
AGENTS authorization change, runtime restart or task closure. SDK source access
and missing Lite flow/fault integration remain open; counts72/18/10 unchanged.

Autoverse teammate dependency handoff (2026-11-11): user requested publication
of exact missingSDK12615d4 and exact Autoverse source pins. Existing SDK commit
is published unchanged on platform studio/autoverse-sdk-12615d4; remote readback
matches. Fresh c8e05dd consumer/empty uv cache passes frozen sync, public Maestro
imports and unchanged six-binding/digest compilation. Literal nested VCS export
contains12 repositories; corrected fresh remote clones check out all12 exactpins,
re-export identically and have clean tracked trees. Root no-checkout sequence
avoids recorded first-import legacyAPK/LFS dirty checkout failure. Cuttlefish is
aaos_cuttlefish b86e0de01ec21fee5417ad396eb4c507f5f1c963; trackedZIP contains
actual testedAPK. 19 enrolled sourcefiles plus92 S-CORE/10VCU/10CARLA/159bridge
inputs match; groups overlap. Existing S-CORE make.sh dirty check adjustment and
Androidruntime link are preserved/excluded, not silently published as commits.
No runtime/VM/GPU/Windows activity, no acceptance or task closure;72/18/10 remain.
Full native/assets provisioning and missing Liteflow/fault integration remain
open. Evidence: evidence/studio/autoverse-dependency-handoff-20261111/.

Autoverse native dependency maintenance (2026-11-11): teammate-reported c-ares
archive404, thirteen-package reconstruction count, missing T025 prefix and S-CORE
Bazel launcher library check are repaired in scoped published companion branches.
Studio selects metadata-only platform successor7e6f91e and S-COREa4d610f; runtime
source trees are unchanged. Verified independent .4 archive/prefix reconstruction,
39 preflight self-tests, missing-T025 negative control and positive offline
admission, root Release native SDK/four-library build, fresh frozen Python sync,
57 Studio contracts,12 actual native bridge contracts and2 S-CORE ELF regression
tests; zero skips. Bridge receipt records companionSourceChanged:false.
Compatibility/architecture pass; original source WIP preserved. No new full demo,
VM/GPU or Windows activity, main merge, task closure or milestone acceptance.
Teammate section5/6 remains pending; original work hold and Windows freeze stay.
Counts72/18/10 unchanged. Evidence:
`evidence/studio/autoverse-native-dependencies-20261111/`.

Additive feature 002 cross-reference (2026-11-29, STV-T010): the separate Studio
feature `specs/002-hardware-verification-workbench` (platform 024, M55/RTL
hardware verification workbench) is implemented on branch
`feature/002-hardware-verification-workbench` and is recorded only in its own
records (`specs/002-hardware-verification-workbench/{tasks,validation,review}.md`,
`traceability.json`) and in platform 024. It adds the `renode.verilator`
provider, the `m55-rtl-reference` example and the eighth registered profile
`io.xverse.verification.rtl`; existing 001 tests changed by that design were
edited only under platform amendment A-002. No 001 task ID, status, count,
requirement, acceptance case, history entry or Windows hold (ADR-0069) is
changed or closed by 002. 002 is not accepted by the user and is not merged.

Additive feature 002 cross-reference update (2026-11-29, STV-T010 r2): besides A-002, platform amendment
A-007 (pending user acceptance) edits the existing 001 test
`tests/contract/test_autoverse_platform_mode.py` (timing only: 60 s phase-entry wait, 10 s bound from the
cancel-command write, bounded wait loop; assertions on release and ownership unchanged). The platform
investigation classifies its former failure as a pre-existing, host-sensitive flake that reproduces at
Studio base `00569aa`. No 001 task ID, status, count, acceptance case or Windows hold is changed.


## Owned-child stability maintenance (T010 and T021, 2026-12-03)

DX11-AM-01 binds observation and cleanup to the originally captured child across
wall-clock adjustments. The [owning amendment](amendments/owned-child-clock.md)
records the affected provider contract, scope, red regression and repeated
verification obligations. The Studio 002 successor's formal byte inventory
also needs the independently recorded 024 identity comparison.
