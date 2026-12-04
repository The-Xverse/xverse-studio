# Studio 003 tasks (allocation only)

See the per-task status and recorded acceptance outcomes below and in the canonical platform records. Definitions, steps, test cases and done conditions are canonical in `xverse-platform/specs/025-virtual-silicon-dx/tasks.md` (successor 5); this file is the Studio projection of the canonical allowlist. Studio 001 (T001–T100) and 002 (STV-T001–T010) are not renumbered or closed. `SDX/` = `services/studio-api/src/xverse_studio_dx/`; `DEV/` = `SDX/provider/`.

**Base:** DX code starts only after canonical DX-T003 step 0 rebases Studio `feature/virtual-silicon-dx` onto `ed193be7bfc261cb9b9dd70bedd66e8786f447ed` (final M1 records on code commit `d2f11311cf6058de34a0d9e4f2f7fb9376d305d3`).

**Boundary rule:** `services/studio-api/src/xverse_studio/**` (the formal implementation inventory), existing tests, scripts, `uv.lock`, `config/platform-compatibility.json` and `packages/contracts/*` are not modified. The only existing files edited are `services/studio-api/pyproject.toml` (DX-T004) and `apps/studio-web/src/features/hardware/{HardwareVerificationPanel.tsx,hardware.css}`, `apps/studio-web/src/app/App.tsx` (DX-T008); these edits are additive, serialized with any 002 work and rebased, never force-pushed.

## Order
DX-T004 → DX-T006 → DX-T005 → DX-T007; DX-T008 after DX-T004, DX-T005 and DX-T006; DX-T009 after DX-T005, DX-T007, DX-T008; DX-T010 after DX-T009 and the accepted, integrated 024 M2; DX-T011 last.

## DX-T004 — DX package: launcher, router, credential, browser sign-in, enrollment, admission, projection
Status: **successor r3 implemented, pending focused re-review** (Studio `7d5c8d25`, `5696d47c`, `b8041983`, r1 `0a572cdd` with platform erratum E-3 `99cc13e6d`; review round 1 0/3/8 repaired in r2 `3c992fc6`, `3b3dcbac` with errata E-4..E-8; review round 2 0/1/7 repaired in r3 `827cd358`, `865c6cae`, `d3ff1c84` with erratum E-14 `d6d62e38b`; on `d3ff1c84` (shared with DX-T006 r1): 335 passed, 0 failed, 0 skipped; evidence `evidence/studio/003-virtual-silicon-dx/dx-t004-r3/README.md`, r2/r1/r0 superseded).
- [x] evidence `evidence/studio/003-virtual-silicon-dx/dx-t004-pre-dx-formal-identity.json` (step 0, before any DX file exists)
- [x] modify `services/studio-api/pyproject.toml` (wheel packages, scripts `xverse-studio-dx`, `xverse-dx`), then `uv sync --frozen`; `uv lock --check` unchanged
- [x] create `SDX/__init__.py`, `SDX/launcher.py` (shared DX-T006), `SDX/api.py` (shared DX-T006), `SDX/local_client.py`, `SDX/reference_contract.py`, `SDX/schemas/{dev-policy,hdk-trust,hdk-manifest,dev-session-parameters,debug-readiness,cli-output}.schema.json`
- [x] create `DEV/{__init__,policy,hdk,firmware,dev_xdl,preparation}.py`, `DEV/roots.py` (shared DX-T006), `DEV/adapter.py` (shared DX-T006), `DEV/evidence.py` (projection; shared DX-T006)
- [x] create tests `tests/contract/test_dx_launcher.py` (shared DX-T006), `tests/contract/test_dx_boundaries.py`, `tests/contract/test_dx_studio_seams.py`, `tests/contract/test_dx_reference_contract.py`, `tests/contract/test_dx_router.py`, `tests/contract/test_dx_local_client.py`, `tests/contract/test_dx_policy_hdk.py`, `tests/contract/test_dx_elf_admission.py`, `tests/contract/test_dx_firmware_retention.py`, `tests/contract/test_dx_preparation.py`, `tests/integration/test_dx_formal_preservation.py` (shared DX-T006, DX-T009)

## DX-T006 — owner, per-launch roots (prune), session, sandbox, templates, evidence writer
Status: **successor r1 implemented, pending focused re-review** (Studio `c163c933`, `b73be711`, `1f61197f`, `62fbc180`; review round 1 0/1/9 repaired in r1 `3361f9e9`, `43c1cd52`, `e18af7bc` with erratum E-15 and the `test_dx_preparation.py` allowlist amendment `d6d62e38b`; on `d3ff1c84`: 335 passed, 0 failed, 0 skipped — every DX-T004 and DX-T006 case, natively where native; evidence `evidence/studio/003-virtual-silicon-dx/dx-t006-r1/README.md`, `dx-t006/` superseded).
- [x] create `DEV/{owner,session,sandbox,session_templates,qualification}.py`; complete `DEV/roots.py` (inventory, prune), `DEV/adapter.py`, `DEV/evidence.py`, `SDX/api.py`, `SDX/launcher.py` (`--dx-prune-runtime-roots`, `--dx-settle-dead-dev-runs`, `dx_close`)
- [x] create tests `tests/contract/test_dx_owner.py`, `tests/contract/test_dx_roots.py`, `tests/contract/test_dx_session_templates.py`, `tests/integration/test_dx_session_native.py`, `tests/integration/test_dx_isolation_native.py`, `tests/integration/test_dx_pause_native.py`, `tests/integration/test_dx_mmio_native.py`, `tests/integration/test_dx_evidence.py`; complete `tests/integration/test_dx_formal_preservation.py`; shared harness `tests/dx_native.py` (amendment E-9)

## DX-T005 — CLI core
Status: **successor r5 implemented, pending focused re-review** (review round 5 (0/0/2) repaired in r5 `288f9f5f`, tests `0c40de57`, erratum E-26 (platform `9a2dd1132`); r4 `5355dc49`, `f821e078` (E-25, `d3450e9c5`; evidence `dx-t005-r4/` on `9932f314`: DX pytest 430/0/0); earlier successors as recorded in `dx-t005-r4/README.md`; evidence of r5: DX-T009's runs on the final candidate; `evidence/studio/003-virtual-silicon-dx/dx-t005-r5/README.md`).
- [x] create `SDX/cli/__init__.py`, `SDX/cli/client.py`, `SDX/cli/main.py` (shared DX-T007, DX-T010), `SDX/cli/workspace.py` (shared DX-T007)
- [x] create test `tests/contract/test_dx_cli.py` (shared DX-T007, DX-T010)

## DX-T007 — IDE templates, `ide-init` and `retarget`
Status: **successor r3 implemented, pending focused re-review** (review round 3 (0/1/6) repaired in r3 `8e528c6e`, tests `0c40de57`, erratum E-26 (`9a2dd1132`); r2 `2cca210d`, `7297f797`, `f821e078` (E-25; evidence `dx-t007-r2/`); r1 (E-23), r0 (E-20); evidence of r3: DX-T009's runs; `evidence/studio/003-virtual-silicon-dx/dx-t007-r3/README.md`).
- [x] create `SDX/cli/ide.py`, `tests/contract/test_dx_ide_templates.py`; extend `SDX/cli/main.py`, `SDX/cli/workspace.py` (`ide-init`, `retarget`), `tests/contract/test_dx_cli.py` (CL-31, CL-32)

## DX-T008 — UI (frontend only)
Status: **successor r7 (in DX-T010, `60024325`, `b7c0172d`, `f079818f`; VR5-01…04) implemented, pending visual re-review of the `dx-t010/` screenshots**; r6: visual review round 5 0/0/4 (visual re-review round 4 (0/0/4) repaired in r6 `e401f8f5`, erratum E-32; evidence: DX-T009 r4's run, `evidence/studio/003-virtual-silicon-dx/dx-t009-r4/README.md`; r5 `5ee4afdf` (E-31); r4 `9cadbb8d` (E-30); r3 (E-29); r2 (E-26); r1 (E-24); r0 (E-21)).
- [x] create `apps/studio-web/src/features/hardware/DeveloperSessionPanel.tsx`, `apps/studio-web/src/features/hardware/dxApi.ts`, `tests/e2e/developer-session.spec.ts`, `tests/contract/test_dx_ui_types.py`
- [x] modify `apps/studio-web/src/features/hardware/HardwareVerificationPanel.tsx`, `…/hardware.css`, `apps/studio-web/src/app/App.tsx`

## DX-T009 — integration QA (M1-DX)
Status: **Closed by the coordinator (2026-12-01)** after independent review rounds 1–5 (`dx-t009-review-round1…5.md`: 0/2/7, 0/2/6, 0/3/5, 0/1/6, final **0/0/7**; visual `dx-t008-visual-review-round5.md` final 0/0/4); the round-5 nits X9R5-01…07 and VR5-01…04 are carried into DX-T010. M1-DX evidence basis before the M2 rebase: `dx-t009-r4/` (Studio `eec56291`, platform `fe864a066`); reviewed heads tagged locally `dx-m1-reviewed-studio` (`6222a74f`) and `dx-m1-reviewed-platform` (`782d34808`). M1-DX is not closed on this basis; DX-T010 step 0 re-runs every M1-DX case. Last successor r4 (errata E-27, E-28, E-30, E-31, E-32; r4 Studio `b15a5006` (forwarder deduplication withdrawn, byte-transparent relay; GDB `remotetimeout` 30 in every DX launch path), `eec56291` (r1/r3 superseded notes) and DX-T008 r6; one counted run 2026-12-01T08:40–12:47Z on `eec56291` with platform `fe864a066`, every counted attempt valid under the E-30/E-32 gate (exact `gate_v2` rule, 0 busy samples; two void Studio attempts repeated; an aborted first run disclosed): PA attempts 1–3 8/8 identical (`PAUSE_QUALIFICATION` unchanged); R-1 Studio 849 passed, 1 failed (A2-K5 base), 0 skipped; platform 207; browser 22; L-01, L-16b, L-12, L-17, L-07 (a, b; GDB with `remotetimeout` 30), L-11h passed; AC: PASS AC01–08, 10–14, 16b, 16c, 17; UNSUPPORTED AC09 (to the user); FAIL AC16a; AC16d NOT_RUN (expected); AC16e pending; evidence `evidence/studio/003-virtual-silicon-dx/dx-t009-r4/README.md`; supersedes `dx-t009-r3/`).
- [x] set `PAUSE_QUALIFICATION` in `DEV/qualification.py` from the measurements and re-run the affected cases; live procedures L-01, L-12, L-16b, L-17 and regression R-1; evidence under `evidence/studio/003-virtual-silicon-dx/`
- [x] L-07, L-11h (E-28 (1): the four Cortex-Debug dependency VSIX admitted by the coordinator and pinned in platform `sources.md` §4)
- [x] successor r1 product and test edits admitted by E-28 (`SDX/cli/main.py`, `SDX/cli/workspace.py`, `DEV/__init__.py`, `DEV/sandbox.py`, `DEV/session_templates.py`; tests `test_dx_cli.py`, `test_dx_session_templates.py`, `test_dx_isolation_native.py`, `test_dx_session_native.py`, `test_dx_pause_native.py`, `dx_native.py`)
- [x] successor r4 edits of the DX-T007 files `SDX/cli/ide.py` and `tests/contract/test_dx_ide_templates.py` (`remotetimeout` in the generated launch configuration, E-32 (1); the admission for DX-T009 was recorded in E-32 (10) after the edit)

## DX-T010 — JUnit (DX4)
Status: **Closed by the coordinator (2026-12-02)** after independent review rounds 1–2 (`dx-t010-review-round1.md` 0/2/10, `dx-t010-review-round2.md` final **0/0/9**; visual `dx-t008-visual-review-round7.md` final **0/0/2**; evidence basis `dx-t010-r1/`); the round-2 Nits X10R2-01…09 and VR7-02/03 are carried into DX-T011 (E-36). Successor r1 (errata E-33, E-34, **E-35**; reviews `dx-t010-review-round1.md` 0/2/10 and `dx-t008-visual-review-round6.md` 0/0/3 repaired). Code `2403dc00`, `31ff2bd7`, `fca8140d`, records `789df803` (candidate `789df8035031b9cedc692fb4339eebfa92a67573`, platform worktree `fd14eb83f`). One complete counted run `dx-t010-r1/` (2026-12-02T08:59–10:58Z; E-30/E-32 gate, E-34 window rule for every part; every part valid at its first attempt; 0 samples above 8.0, 0 busy): PA attempts 1–3 8/8 consecutive valid, `PAUSE_QUALIFICATION` unchanged; R-1 Studio 1213 passed, 1 failed (A2-K5, accepted 024 M2 residual), 0 skipped; relays 17, 1 violation (the X9R2-05 control); R-1 platform 207 passed; browser 30 passed; L-01, L-16b, L-12, L-17, L-07, L-11h passed; live JU-11 file retained. AC: PASS AC01–08, 10–15, 16b, 16c, 17; UNSUPPORTED AC09 (to the user); FAIL AC16a on A2-K5 only (accepted 024 M2 residual; the user's decision); AC16d NOT_RUN (expected); AC16e, AC16f pending. Evidence `evidence/studio/003-virtual-silicon-dx/dx-t010-r1/` supersedes, for the verdict, `dx-t010/` and `dx-t010-r1-studio-repeat/` (hash-locked; correction notes `CORRECTIONS.md`).
- [x] step 0 (merge, E-33 (1)): integrate the accepted 024 M2 pair; re-record the formal identity baseline; rebuild the HDK from `m2r1-none`; re-run every M1-DX case; may update `PAUSE_QUALIFICATION` (canonical DX-T010)
- [x] create `SDX/cli/junit.py`, `tests/contract/test_dx_junit.py`; extend `SDX/cli/main.py`, `tests/contract/test_dx_cli.py`
- [x] counted R-1 Studio part: `dx-t010-r1-studio-repeat/` (E-34; `dx-t010/` attempts 1–3 void as stored)
- [x] successor r1 (E-35): `2403dc00` (JUnit in every outcome, leaves restore, mapping robustness), `31ff2bd7` (runtime isolation, AST scan), `fca8140d` (DX-T008 r8, VR6), `789df803` (correction notes); counted run `dx-t010-r1/`

## DX-T011 — release guide, rollback, acceptance request
Status: **counted r2 verification and separate read-only review recorded; user acceptance pending** (platform E-36, E-36a and E-36b).
- [x] Prepare the release guide, carried code and test repairs, and the DX-T010 correction note.
- [x] Retain the final counted run in `evidence/studio/003-virtual-silicon-dx/dx-t011-r2/` at `21025302b3f8a92c87d861491346a750626ce1a9` and complete the canonical platform read-only review. Counted Studio `ac13e8d72f6d12d5362f4bf0ced1266468cc5f85` recorded 1,237 passes and one failure (A2-K5). DX-AC16f's all-pass condition remains unmet.
- [x] Present the exact pair and residuals in platform 025's `acceptance-request.md`.

**Paired main record, 2026-12-02.** The user accepted the exact pair with the recorded residuals and separately authorized Studio `main` to adopt the accepted 002 lineage. The isolated Studio merge `e43895e6563a1fd1fe637efccb7bf8e2acd87d2b` and platform main `ba1f2e845008b8f4449e6baad88b4fc96a074393` completed paired verification. The Studio owner fixture and the platform launch-witness timeout require disposition. Studio `main` remained at `9b1d5fe0772feb8bf6110eae5eddb2c1d393588d`. Evidence `3a18a7f62c7816eaa140369f4913b467d08c902b`, `evidence/studio/003-virtual-silicon-dx/dx-t011-paired-main/`. The disposition and review are canonical in platform 025.

**E-37 paired successor, 2026-12-03.** The isolated Studio candidate adopts the separately amended Studio 001 ownership repair from the Studio 002 predecessor. FP-02 uses the independent E-37 installed identity under the 024 contract. The original candidate and its verification remain in the history above. The successor requires a repeated paired run, read-only review and exact-head acceptance.

**E-37a witness correction.** BD-01 and FP-01 use the same independently recorded predecessor. The first E-37 count ended after the old BD-01 pin failed. The exact predecessor and partial observations remain in the verification record.

**E-37b inherited argv follow-up.** The recovery fixture recorded its parent command line as the child's launch identity in the next paired attempt. The owning Studio 001 repair now waits past that inherited observation under the same phase bound. The independently repaired predecessor's formal identity was re-recorded for BD-01, FP-01 and FP-02.

**E-38 CLI recovery, 2026-12-03.** The exact E-37b Linux pair observed
CL-13's unanswered replacement Start. An immediate controlled retry also
cleared the pending record and attempted another Start while the original
was still preparing. The same test with a later retry adopted the original
replacement. The adverse count and both comparisons are preserved in
`evidence/studio/003-virtual-silicon-dx/dx-t011-paired-e37b/` at
`9b89e3ae34a938e3eb0d27b93282d2a547307fa5`. Implement the narrow
current-launch pending rule in platform 025's CLI contract and verify it
through the real loopback path in CL-36. This is DX11-AM-05 under DX-T011.
Run the unchanged CL-13 and prior pending cases on the successor.

**E-38 qualification.** Exact Studio `a55f73fb0e1322e20213c4573b227aef0cdf5475`
and platform `9b471a35d855413649aee0b05f3d98491e9bcdd2` completed all required
Linux qualification parts. Studio recorded 1,238 passes and the A2-K5
failure, with zero skips. Platform recorded 207 passes and browser 30.
All live procedures and dedicated pause attempts passed. The evidence
commit is `910f17061682d9c0e5350e079c4f324c22cfedaf`. The canonical
platform acceptance request and review bind that evidence to the exact
pair and its proposed residuals. On 2026-12-04 the user accepted that pair. The local Studio main delivery carries the admitted Studio 002 lineage and passed six focused checks on the assembled revision. Platform commit 01f265e3b9695d6bf00925f0adc2f60155a59979 records the decision, rebuilt HDK and verification in specs/025-virtual-silicon-dx/evidence/dx-t011-e38-delivery/.

## Public E-38 assembly

The local E-38 verification and decision retain their original scope. The
public candidate uses the byte-equivalent public 024 SDK release. The
changed SDK revision appears in the frozen lock, compatibility record
and installed package identity. The DX boundary witnesses compare the
formal package to the independently installed public predecessor with
the accepted Studio owner repair. Verify the changed binding and review
the exact pair before public acceptance. See the SDK transition record
under Studio 002.
