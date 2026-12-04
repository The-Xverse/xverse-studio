# M1 Studio implementation review — round 1 (read-only)

- **Reviewer:** independent read-only reviewer (Claude Opus 5.5), no prior context. No repository file was modified.
- **Repository / worktree:** xverse-studio `worktrees/studio-002`, branch `feature/002-hardware-verification-workbench`, HEAD `4201de94449f7634d8017da877b967876cd5371b`, clean working tree.
- **Change range:** `git diff d1bfbe04 4201de94` (613fed7c STV-T001, 213616ca STV-T002, 01b0794d STV-T003, 59fea081 STV-T004, 8dea33bf STV-T006, 8a2d038d STV-T005, 4201de94 S1/A-001). 37 files, +15336/−27.
- **Normative target:** platform `worktrees/platform-024/specs/024-rtl-verification-studio/`: `design_draft.md` §5–§12; `implementation-files.json`; `contracts/runtime-and-evidence.md` (including "Closed child environment (amendment A-001)"), `enrollment-authoring.md`, `enrollment.schema.json`, `installation-identity.md`, `trust-record.md`, `build-receipt.md`, `verification-receipt.md` (+ examples roster), `qualification-identities.md`, `rtl-source-identity.md` (by reference), `provenance.schema.json`, `capture.schema.json` (by reference), `reference-xdl.md` + `reference-xdl/*.template.json`, `argus-protocol-probe.md` (by reference); `egm/amendments/A-001.md` (incl. Erratum E-1/E-2).
- **Studio files read in full or in their relevant parts:** `providers/renode_verilator/{__init__,installation,enrollment,adapter,preparation,owner,execution,evidence}.py`, `blueprints/rtl_cosim.py`, `hardware_verification/{reader,models}.py`, `api/hardware_verification.py`, the diffs of `host/launcher.py`, `api/app.py`, `profiles/__init__.py`, `xdl/{__init__,examples}.py`, `config/platform-compatibility.json`, `pyproject.toml`, `apps/studio-web/src/{app/App.tsx,api/client.ts,features/hardware/*.tsx,features/results/*.tsx}`. Tests: `tests/contract/test_renode_verilator_{admission,owner,preparation}.py`, `tests/integration/{test_renode_verilator_execution,test_hardware_verification_evidence}.py`, `tests/e2e/hardware-verification.spec.ts` (the relevant parts). Also the installed SDK's `xverse/maestro/execution/runtime.py` (`start`, `_claim`, `read`, `recovery_status`, `_failure_code`) to check owner assumptions, and the m0-final bundle templates `capture.py.in` / `run.resc.in`.

## Verification executed (read-only)

```
source $VSDX_ROOT/env.sh && cd $STUDIO_WT
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider -rs \
  tests/contract/test_renode_verilator_owner.py tests/integration/test_renode_verilator_execution.py \
  tests/contract/test_renode_verilator_admission.py tests/integration/test_hardware_verification_evidence.py \
  tests/contract/test_renode_verilator_preparation.py
```
Result: **1 failed, 270 passed, 0 skipped** in 299.67 s, exit 1. The failure is
`tests/integration/test_renode_verilator_execution.py::test_native_stop_during_run_for_releases_through_the_owned_path`
(`AssertionError: stopping` at line 471). See M1-01. Playwright and the full suite were not run, as instructed.

An independent check loaded the six platform `reference-xdl/*.template.json` files (wrapping the bare `{{IRQ_CONNECTED}}`/`{{TRACE}}` tokens as strings) and compared them with `rtl_cosim.templates()`. All six are **equal**. A scripted allowlist check confirmed that all 37 changed paths are in the xverse-studio entries of `implementation-files.json`.

## Findings

### M1-01 — Major — Native "stop during RunFor" test is flaky and does not reliably exercise a native user stop after readiness
- **Where:** `tests/integration/test_renode_verilator_execution.py:461-472` (`_native_run` control loop), `:508-515` (`test_native_stop_during_run_for_releases_through_the_owned_path`), `:518-525` (`test_native_cancel_before_ready_keeps_cancellation`); `tests/e2e/hardware-verification.spec.ts:833-898`.
- **Contract:** design §12 RV-AC10: "stop/cancel before/after readiness releases the actual child within the cooperative budget … test delayed command publication after HTTP acceptance, delayed readiness, capture/observe/stop races". §12: "Tests must exercise real semantics and failure boundaries". A-001: "(a) … → all pass, none skipped".
- **Evidence:** In this review's run the test failed. The first Stop was refused with `STATE_CONFLICT` because normal completion had already moved the run to `stopping`. The retry loop then asserts `control_when(current)` (`state == "running"`) and aborts:
  ```
  current = client.get(f"/api/v1/runs/{accepted['runId']}").json()
  >   assert control_when(current), current["state"]
  E   AssertionError: stopping
  ```
  The fixed recipe completes in well under a second, so whether Stop arrives before completion is a race. When the test does pass, it accepts either outcome: `assert … facts["stopReason"] in ("user-stop", "completed")`. The cancel test also accepts `"completed"`. The e2e "keyboard Stop as soon as the native run is running" accepts four branches, three of them completion. As a result, a native user stop or cancel **after readiness**, with the actual Renode child released, is never shown deterministically. Only the fake-child tests (`test_renode_verilator_owner.py:590`) and the e2e startup-window cases (before readiness) are deterministic. The S1 commit message claims "(a) … 226 passed, 0 skipped" for these files. This run did not reproduce that.
- **Repair:** Make the native after-readiness stop deterministic without a product hook. One way is to issue the command only after a test-observed `ready.json`/`running` but before capture, using a test-side delay of capture recognition: monkeypatch `RenodeRun.poll_capture` to return `None` until the supervisor has selected the user intent. Then assert `stopReason == "user-stop"`, `childState == "released"` and `intentToReleaseNs <= 5e9`. Make the retry loop tolerate a legitimate completion by ending the test as NOT_RUN/explicitly-branched rather than asserting. Alternatively, record the native after-readiness stop clause as NOT_RUN in the M1 evidence. Re-run the A-001 command (a) on the successor and retain the result.

### M1-02 — Major — The "reconnect during a real native run" browser test does not establish a live run at disconnect and does not exercise SSE resync
- **Where:** `tests/e2e/hardware-verification.spec.ts:901-918`.
- **Contract:** design §10 step 6: "a lost SSE connection recovers through existing resync without duplicate execution". RV-AC09: "lost acknowledgement/reconnect does not start again". STV-T005 exit: "… reconnect … pass on the exact pair".
- **Evidence:** The test calls `startApplied`, which returns when `studio.lastRun.<id>` is set, then `context.setOffline(true)`, waits 2 s, goes online and calls `page.reload()`. It asserts neither that the run was `preparing|running` when the connection dropped nor that the existing resync path (not a full page reload) recovered the stream. The native run normally finishes in under 1 s, so the "disconnect" almost always happens after the run is terminal. The test then only checks that one run exists. The browser part of RV-AC08/09 for reconnect is therefore not actually demonstrated.
- **Repair:** Assert the run state is non-terminal at the moment of disconnect. If the fixed native recipe is too short for a live window, do the disconnect during the startup window (as the startup-control tests already do) or report the clause NOT_RUN. Verify recovery through the existing SSE/resync path (event or resync request observed) without a full reload, then assert there is a single run and a single owner claim (`claims_used() == 1` via the API/log).

### M1-03 — Nit — `RTL_CLEANUP_FAILED` is emitted while `cleanup == "released"` for a completed run whose child exited before the stop marker or needed SIGTERM
- **Where:** `services/studio-api/src/xverse_studio/providers/renode_verilator/execution.py:1091-1095` (with `_release_child` at `:880-903`).
- **Contract:** runtime-and-evidence.md: "If exit is first observed after stop/completion intent was selected, cleanup releases the original handle and records the actual observed state, with exit cause/code unknown." The result shape says `cleanup released|failed|unknown`, and `RTL_CLEANUP_FAILED` is a cleanup reason.
- **Evidence:** `if stop_reason == "completed" and cleanup == "released" and (escalated or not stopMarkerPublished or exitObserved != "after-stop-marker"): add("RTL_CLEANUP_FAILED")`. The run becomes `failed` (safe; it is never a false PASS), but the result reports `execution.cleanup: "released"` together with `reasonCodes: ["RTL_CLEANUP_FAILED"]`, and the code names a cleanup failure that did not happen.
- **Repair:** Keep the delivery failure, but express it with a non-contradictory code. For example, `RTL_PROCESS_EXITED_UNEXPECTEDLY` only when the exit precedes intent, and otherwise a documented non-cleanup reason or limitation. Alternatively, record a contract amendment saying that escalation or a pre-marker exit on the normal path is reported as `RTL_CLEANUP_FAILED`.

### M1-04 — Nit — Every backend restart fences the provider until public retirement, and M1 has no maintenance path
- **Where:** `providers/renode_verilator/owner.py:199-238`.
- **Contract:** design §7: "Preserve the original root; public released-claim recovery is allowed only for records the existing 023 contract can verify"; §9: "Restart/recovery does not restore capacity."
- **Evidence:** After any restart whose ledger holds only `released` claims, `_recognize_retirements` requires `recovery_status(...) == "verified"` for every prior claim. Otherwise it sets `PRIOR_CLAIMS_NOT_RETIRED`, which blocks all further runs (`test_renode_verilator_owner.py:803`). This matches SDK `start` (foreign claims need a verified retirement) and the autoverse precedent. However, no Studio surface performs `retire_released`, so a single restart disables RTL execution on that data root until manual maintenance.
- **Repair:** State this as an explicit M1 limitation in the 002 docs, acceptance and readiness text, with the exact maintenance procedure, or defer it to STV-T009 explicitly.

### M1-05 — Nit — The hardware Argus source is opened and annotated only at settlement
- **Where:** `execution.py:1371-1372`; `evidence.py:838-916`.
- **Contract:** runtime-and-evidence.md "Hardware Argus source": stages `initialized|control-observed|capture-retained|run-finalized` with `clocks.source` = measured elapsed time.
- **Evidence:** All four annotations are appended in one burst during `_settle`. The `initialized` and `control-observed` events carry settlement-time host clocks (the control instant is kept separately in `controlObservedElapsedNs`). A backend crash mid-run leaves no hardware source at all. The reader shows it as `unavailable`, which is acceptable.
- **Repair:** Either open the writer at backend-task entry and emit `initialized` and `control-observed` at those instants, or document that the event clocks are write-time and not stage-time.

### M1-06 — Nit — The pre-start full re-verification is not deadline-bounded inside the 10 s startup budget
- **Where:** `adapter.py:359-368` (`host_permit` → `verify_installation`); `enrollment.py:801-810` (`verify_current(deadline=None)`); `execution.py:1195-1248`.
- **Contract:** design §7 / runtime-and-evidence.md: "Hash/copy loops check the aggregate deadline between bounded chunks".
- **Evidence:** `startup_deadline` is set at task entry, then `host_permit` re-hashes the complete Renode closure (~1.9k files, ~187 MB) and the implementation inventory with no deadline callback. The same full hash also runs at preflight and in `prepare_backend_task`. An overrun fails later as `RTL_STARTUP_TIMEOUT`, so this is never a false success.
- **Repair:** Pass `deadline=` into `verify_current` from the startup path, or document that the pre-start recheck consumes part of the budget and measure it.

### M1-07 — Nit — A fault before any claim permanently fences the owner
- **Where:** `execution.py:1192-1244` (`execute` → `_abandon` → `release_run(claimed=True, released=False)`).
- **Evidence:** If `report.open()`, the `owner.key` read or similar fails before `_start`, `_abandon` records the run as `unresolved` and fences `RUN_OWNERSHIP_UNRESOLVED`, even though no SDK claim and no child exist. This is conservative but over-fences.
- **Repair:** In `_abandon`, use the same `service.read(run_id) == MPX-RUN-NOT-FOUND` proof as `release_run(claimed=False)` before fencing.

### M1-08 — Nit — The descriptor stays `available: true` with its inventory after an observed enrollment mutation latches
- **Where:** `adapter.py:143-157`.
- **Evidence:** After `Enrollment._latch(...)`, preflight correctly blocks, but `/capabilities` still publishes `available: True` and `enrolledBuilds`. The panel therefore still offers **Apply enrolled build** for an installation that cannot run until restart.
- **Repair:** Reflect the latched state in the descriptor (unavailable / blocked reason) or in the panel inventory status.

### M1-09 — Nit — Tool-version bounds are inconsistent between the enrollment receipt and the retained provenance
- **Where:** `enrollment.py:493` (≤512, per build-receipt.md) vs `evidence.py:590` and `models.py:275` (≤128, per provenance.schema.json).
- **Evidence:** An admissible build with a tool version string of 129–512 characters would make provenance `unavailable` for every run.
- **Repair:** Refuse such versions at enrollment with a recorded reason, or raise a platform contract issue to align the two schemas.

### M1-10 — Nit — Stale or misleading text after the A-001 gate removal
- `evidence.py:841-843`: "Intended call site (requires a change in execution.py, not owned by STV-T006)". The call site already exists.
- `adapter.py:11-13`: "until that module is installed, dispatch refuses after admission".
- `tests/contract/test_renode_verilator_admission.py:835`: `test_enrolled_tuple_preflights_ready_and_dispatch_refuses_before_acquisition` now performs a native run.
- The 613fed7c commit message attributes the `test_profiles` / `test_model_roundtrip` breakage to "pending amendment A-001" (it is the withdrawn A-002 set).
- **Repair:** Correct the docstrings and rename the test. Correct the commit-message history in the evidence and traceability notes, not by rewriting history.

### M1-11 — Nit — Per-task file ownership deviations (the file allowlist itself is satisfied)
- 8dea33bf (STV-T006) edits `execution.py` (allowlisted to STV-T004/T009 only).
- 01b0794d (STV-T003) edits `providers/renode_verilator/__init__.py` (STV-T002 only).
- 59fea081 (STV-T004) edits `tests/contract/test_renode_verilator_admission.py` (STV-T002/T003).
- **Repair:** Record these cross-task edits in the 002 traceability and validation records.

### M1-12 — Nit — trust-record.md acceptance items not exercised end to end
- **Where:** `tests/contract/test_renode_verilator_admission.py`, `test_renode_verilator_preparation.py`.
- **Contract:** trust-record.md: "Acceptance RV-AC04/05 includes: … changed trust bytes after preflight; … and an explicitly admitted clean successor. Test refusal by observing no native acquisition".
- **Evidence:** A trust-byte change is tested at the `Enrollment` level (`test_observed_mutation_latches_until_reenrollment`) and on the reader. It is not tested as preflight → trust edit → start refused, with no claim or child observed. The start path shares `verify_installation` with the tested artifact-mutation case, so the risk is low. No test enrolls an explicitly selected second clean build (for example the existing `m0-reference` bundle with its own trust entry).
- **Repair:** Add both cases, or record them as NOT_RUN clauses.

## Verified (no finding)

- **Allowlist:** all 37 changed paths are in `implementation-files.json` (xverse-studio files + records). No platform `src/` change. SDK pin witnesses (pyproject, uv.lock, compatibility JSON, `PLATFORM_REVISION`) moved together.
- **Trust record:** closed format, sorted unique builds (1–4), clean-only, digest grammar, the renode files/links closure and `closureDigest = J({files,links})`, the 1 MiB bound, and strict JSON (BOM, duplicate keys, floats, surrogates). The trust file must lie outside the bundle, and bundle and runtime must not overlap.
- **Bundle:** exact 9-entry directory, no-follow lone regular non-sparse members, per-member limits, manifest closed and ordered, roles exact, size and hash per member, and `buildReceiptDigest`. Selection is by the original manifest-byte digest against exactly one trust entry, followed by cross-binding of source revision and receipt.
- **Build receipt / verification receipt:** canonical bytes required. Closed fields, tool set ⊇ recipe tools, helper revision, IntegrationLibrary manifest equal to both the trusted and the actual closure subset, the compatibility patch reproduced in memory, four artifacts, template mapping and `templateDigest`, identical command arrays, `rtlTestDigest` outer equality, `verificationReceiptDigest = J(verification)`, the exact check roster (matches `verification-receipt-examples.json` `requiredCaseIds`, trace group only for vcd), and the stop witness (`aliveAfterCapture`, no escalation, ≤1 s).
- **Native qualification identities:** the preimages in `derive_native_identities` match qualification-identities.md §4 exactly (recipe R, case K, run/snapshot ID formats). Distinct nonces, and ready/capture identity equality including the fixed oracle.
- **Source provenance and RTL composite:** `rtlSourceDigest = J([[path, sha256]])` for exactly `rtl/top.sv`, never the raw hash. Inventory equals source files minus the provenance file.
- **Installation identity:** host binding (Linux/x86_64, anchored fstat dev/ino/uid, private 0700 data root, lexical no-`..` paths, named-path re-identification). Implementation inventory (`studio/`, `platform-xverse/`, `platform-xdl/` .py/.json, bounds, no links, bytecode-only refused). Installed SDK revision equals `PLATFORM_REVISION`. Preimage keys, whole trust-byte digest, complete selected build, runtime triple and four sorted template pins, with a ≤16 KiB bound.
- **Enrollment projection:** `enrollmentId` = SHA-256 of the canonical trust build entry; references `{uri,sha256,sizeBytes}`; set digest preimage; uniqueness and ambiguity refusal; null installation iff empty; M1 `traceFormats ["none"]`, `externalComparison false`; 16 KiB bound. Publication into the private content-addressed installation happens only after validation, and an existing target is reused only after a byte-equal recheck.
- **Pre-run read endpoint:** route, `enrollmentId` and kind grammar, a single `enrollmentSetDigest` query (repeated or unknown → 422), only build receipt and source provenance, original bytes in base64, 1,400,000-byte envelope, codes 404/409/413/422, latching on trust change, tamper or loss, and existing auth/Host/Origin policy (tested).
- **Finite mapper:** exact six-resource comparison against the templates (equal to the platform templates); only description and documented variable leaves vary; all repeated leaves must agree; unresolved, mixed, forged or not-enrolled tuples are refused with `RTL_ARTIFACT_MISMATCH`; VCD in M1 is refused; the IRQ/case relation is enforced. Public `prepare_execution` / `plan_lifecycle` produce the exact nine-phase graph. Generated-script manifest freeze and recheck per contract.
- **Adapter:** descriptor shape and limits, controls `stop`/`cancel`. Readiness facts are separate (capacity 128 used/remaining, owner state, clocks). Dispatch re-admission rechecks the request, snapshot digest, configuration and frozen identities. The host permit is single-use, bound to admission, and has a 30 s window.
- **Owner:** one persistent service; per-run router; busy/duplicate/capacity checks before acquisition; claim ledger (the known limitation applies); unresolved/unknown fencing that retains original contexts; lost backend task fences; no PID or name signalling anywhere.
- **Execution:** the A-001 Studio paragraph is implemented: 0700 `child-env/{home,tmp}` created through anchored I/O in cpu-prepare and re-verified (empty, owned, 0700, no symlink) immediately before launch; the exact 4- or 6-entry closed environment passed as a sorted tuple; child-env failures map to `RTL_ARTIFACT_UNAVAILABLE`; child-env is removed with the CPU staging only after release and kept under unknown. The interim gate and its tests are removed and `test_child_environment_table` is present. The fake child reads `fake-child.json`. The native tests perform live-child inspection (subreaper, apphost exe, environ = table after E-2 publication, no socket, no extra descendant, ≥5 samples ≤10 ms). Other execution behaviour checked:
  - fixed command shape;
  - template token set equals the bundle templates;
  - stale-marker refusal;
  - ready/capture validation (closed, identity-bound);
  - signed `command.json` HMAC reader (≤8192 B, no-follow, change detection);
  - first-wins terminal intent with no deadline renewal;
  - completion only after a final control check and an observed-running child;
  - unexpected exit before intent goes through public observe;
  - stop marker, then ≤1 s cooperative exit, then the original `OwnedChild.stop`;
  - `processExitCode` null;
  - `commandResults` written only for selected user intents (completed only when released);
  - late commands left to `RUN_TERMINAL_BEFORE_COMMAND`.
- **Hardware evidence:** `lc-`/`hw-` source IDs, `a-` artifact IDs, the closed `io.xverse.rtl.verification` extension (≤4096 B), producer sequence and event IDs, `correlation_id=None` and no causation, the `EvidenceLimits` exactly as specified, artifact and metadata bounds, finalization after settlement, and provenance bytes validated against `provenance.schema.json` in tests.
- **Reader and reducer:** verdict decoding (`0x600d600d` / `0xbad0_____`), run-level precedence (fail wins), case assessment over both phases, invalid → indeterminate and malformed → error (never PASS), expected-negative = firmware FAIL with case PASS, and delivery failure kept separate from the observed PASS. Route codes are 404/409/422/413. A supported run without capture returns 200 with nulls. Readback works without tools or enrollment (also covered by e2e restart). Source root replacement gives 409, and annotation/artifact disagreement downgrades integrity.
- **UI authoring:** Deployment-then-Scenario PUTs with `If-Match` chained from each returned revision. Capabilities are re-fetched and the project revision checked before writing. The draft (sessionStorage key equals the existing editor key) and source-modal deferral are in place. Generation (`isCurrent`) guards are present. Any failure leads to "Source update incomplete; reload and compare" and blocks preflight/start in this client. Reconciliation compares per document with no rollback or retry. A JSON-only typed edit; no auto-selection of a build; trace choices are the intersection of host formats and build capability. The e2e 412 test genuinely produces a backend 412.
- **Known items not re-reported:** the A-002-set test failures, the `test_root_ownership` / compatibility-checker breakage, the pre-existing base failures, the claim count owned by the owner, and the file-derived Studio baseline.

## Counts

- Blocker: **0**
- Major: **2** (M1-01, M1-02)
- Nit: **10** (M1-03 … M1-12)
