# RV-T006 acceptance request — draft (platform 024 / Studio 002)

**Status: DRAFT. No acceptance is claimed or implied.** This file lists exactly what the user is asked to decide at
RV-T006. Nothing here is accepted until the user states it explicitly. No rule in this feature pre-accepts any residual.
Evidence and per-result revisions are in `validation.md` (Studio and platform) and in
`evidence/studio/002-hardware-verification/`.

## 1. The exact pair

| Side | Identity | Presented head rule |
| --- | --- | --- |
| Studio | last code commit `18e26bcb8b67c4ed910be87074672d2ce8d3864f` (A-002 S-R) on `feature/002-hardware-verification-workbench` | The presented head may differ from `18e26bcb` only under `evidence/` and `specs/`. Check: `git diff --name-only 18e26bcb <head> -- . ':!evidence' ':!specs'` must be empty. |
| Platform | F = `6b8c536715af8a978615fcfba9638855fc137e21` on `feature/024-rtl-verification-studio` (pinned by S-R; installed SDK commit = F) | The presented head may differ from F only under `specs/024-rtl-verification-studio/` (A-002 §7.1). Check: `git diff --name-only F <head>`. |

**Concrete heads to be presented (as of successor r6):**
- Studio `8c63f1aa879d6c6ed93015210d8daf6c2d83f97e`, plus the commit that adds these lines. That commit changes only `specs/`; it is the presented Studio head unless a later records-only commit follows.
- Platform `1eff30a173b26b69beb3fa3c06abcbc006bf8281`. It is a specs-only descendant of F, which the head rule above checks.

Both heads differ from the reviewed code (`18e26bcb`, F) only in records and evidence.

## 2. Amendments and errata to accept

| Item | Content | Earlier basis | User decision needed |
| --- | --- | --- | --- |
| A-001 | closed child environment | **accepted by the user** 2026-11-28 | — |
| A-001 errata E-1, E-2 | contract errata folded into A-001 after the user's acceptance; they change normative behaviour | author-accepted only | **yes — ratify?** |
| A-002 | edits to existing Studio checks (S-A applied, S-R done) | author-accepted (review closure, round 4) | **yes** |
| A-002 erratum E1 | §9 isolation scoped to this work's processes | author decision | **yes** |
| A-002 erratum E2 + note E2a (with its isolation correction) | numeric load gate (start ≤ 6.0, void above 8.0); its implemented scope, caps and verdict fields; E1 overlap with any process of another worktree or the build-root toolchains makes a run invalid | author decision on the orchestrator's decisions | **yes** |
| A-003 | trace output directory | author-accepted | **yes** |
| A-004 | accepted partial reference traces (110000-cycle cap) and the gated trace probe | author-accepted | **yes** |
| A-005 | `RTL_FRESH_RUN_REQUIRED` refusal code | author decision | **yes** |
| A-006 | M2 Studio allowlist deviations (incl. `request_digest`) | author decision | **yes** |
| A-007 | robust timing in the existing Autoverse cancellation test | author decision | **yes** |
| A-008 (with its errata: the test edit preceded its allowlist row by 19 s; wording "low load") | sampling-quality retry for the native capture test. **It bounds the flake only at low load:** at observed load1 2–4, 0 of 12 attempts missed; at load1 ≥ 8 the flake is not bounded (17 of 33 attempts missed). | author decision | **yes** |

## 3. Residuals that need an explicit disposition

1. **Known Python failures K1–K9** (A-002 §4.1). These fail identically at Studio base `d1bfbe04`/`00569aa` and are matched by the A-002 tool. **A2-K5** (`test_preflight` readiness `observations`) is also the one failing node of the 81-selector Linux selection.
2. **Ten browser failures in the six-file Linux browser selection**, failing on the exact pair:
   - `frozen-input-inspection.spec.ts`: "new run", "back" and "superseded", each at 1024 and 1440 (6 failures; the recorded-run picker lists the newer run first);
   - `recorded-comparison.spec.ts`: "held real report preserves deliberate focus" and "bounded paging, empty and unavailable transport fixtures", each at 1024 and 1440 (4 failures in the comparison suite; the label "Refresh recorded runs" matches two buttons).

   **Decision item — post-run re-evaluation:** the only counted fresh-base set (attempt 2 set 2) was stored by the wrapper as `e1Invalid: true`, on its own worktree's key only. It was counted by re-applying the own-worktree exclusion after the outcome was known; the exclusion was added to the wrapper at 16:23:01Z, after set 2 ended. Every base execution gave the identical 10-ID classification (`rv-ac22-base/successor-r6/README.md`; A-002 E2a clarification). Please accept or reject this re-evaluation explicitly.
   A fresh base run of Studio `00569aa` with its **own** environment (own `.venv` with SDK `7e6f91e3`, own `node_modules` and build, separate worktree) fails exactly the same 10 test IDs (67 passed, 10 failed; `rv-ac22-base/`, counted set under E1/E2/E2a). An earlier base run that shared the candidate install had a disclosed `-I` import limitation; it is superseded as the basis. RV-AC22 requires affected comparison suites to remain passing, so **this classification needs your explicit acceptance**.
3. **Substitution in the Studio Linux selection.** The 81 selectors were not run as a separate command on the exact pair. They are covered by the passing A-002 §9 full suite: 129 testcases, 128 passed, plus A2-K5.
4. **Isolation audit.** The earlier wrappers missed non-test processes of other worktrees. An audit against the other agent's own run records found no overlap for the two counted runs (§9 item 3 run 2; browser set 2). Two base sets were invalid under the corrected rule. The third (attempt 2 set 2) was counted only by the post-run re-evaluation in item 2, and a fourth was aborted at its start (`rv-ac22-base/README.md`, `successor-r6/README.md`). The other agent's sub-second reservation polls are a known, unobservable E1 limitation.
5. **Load qualification.** All acceptance runs on the final pair count only under E2: start at load1 ≤ 6.0 and void above 8.0. Two runs were void and were repeated; the void runs had the same outcomes as the counting runs. Results on this shared host are qualified for load1 ≤ 8.
6. **Other recorded limitations:**
   - the staging-path window between Start admission and `cpu-prepare`;
   - downloads are refused for the whole source when its integrity is not valid;
   - the run record is the trust root;
   - quarantined refused child handles live until their own watchdog;
   - `RunDriver`'s plain third read of `request.json`;
   - M1 items M1-04/05/09/11/12;
   - open nits T8R2-01..04.
7. **Retained PIDs.** The hash-locked `stv-t010/` and `stv-t010-r1/` full-suite reports each still contain three short-lived test-process PIDs and two process create times. They are disclosed, not rewritten.

## 4. NOT_RUN items

- Live Autoverse: there is no enrolled demo installation, and the provider is unchanged.
- Windows: held under ADR-0069.
- Fresh HTTPS-only installation of the pinned SDK: blocked until F is published.
- Real Palladium comparison: M3b; all external evidence so far is synthetic.
- Completed live resync during an active hardware run, native cancel before the trace closes, and natively complete trace coverage (A-004).

## 5. Integration plan (only after explicit acceptance)

1. Record the user's decision on every item in §2 and §3.
2. In an **isolated worktree** for each repository, merge the exact accepted Studio and platform heads into their `main`
   branches. Exclude unaccepted candidate tasks. Preserve existing local files.
3. Re-pin, if needed, only as A-002 §7 permits. The platform side presented is F or its specs-only descendant.
4. Run the **assembled verification** on the merged trees:
   - A-002 §9 items 1–4 under E1/E2/E2a;
   - the RV-AC22 selections and browser specs;
   - the native hardware tests.
5. Record the resulting main commits and verification evidence before reporting delivery complete.
6. No push, publication or Windows work happens without a separate instruction.
