# Studio 002 validation record (M1 2026-11-28; M2 2026-11-29)

Canonical requirements and aggregate acceptance status are in `xverse-platform:specs/024-rtl-verification-studio/validation.md`; this record covers the Studio allocation. Windows: NOT_RUN (ADR-0069).

Status 2026-11-30: **the user accepted the exact M2 candidate (RV-T006)**; see the last section.

## Candidate

Branch `feature/002-hardware-verification-workbench`; M1 successor `d2f11311` (on S1 `4201de94` and STV-T001..T006 commits `613fed7c`, `213616ca`, `01b0794d`, `59fea081`, `8dea33bf`, `8a2d038d`). SDK pin: platform `ba3439a7` (interim; final re-pin under RV-T001/STV-T010). Native inputs: platform final M0 qualification `20261128T101923Z-db0316dd` (bundle `m0-final`, provenance commit `0f7a50b3b`).

## Evidence

| Run | Location | Result |
| --- | --- | --- |
| S1 native re-verification | `evidence/studio/002-hardware-verification/stv-t004/` | (a) 226 passed, 0 skipped; (b) 13 passed, 0 skipped |
| M1 successor re-verification | `evidence/studio/002-hardware-verification/m1-successor-d2f11311/` | (a) 229 passed, 0 skipped; (b) 13 passed, 0 skipped; 13 + 9 native runs recorded |
| Independent review round 1 | `evidence/studio/002-hardware-verification/reviews/m1-studio-review-round1.md` | 0/2/10 |
| Independent review round 2 | `evidence/studio/002-hardware-verification/reviews/m1-studio-review-round2.md` | 0/0/7 |

## Recorded decisions, NOT_RUN clauses and deferrals

- NOT_RUN: completion of a live event-stream resync for a run that is still active. Reason: the fixed native recipe reaches a terminal state within about 0.35 s of `running`; a browser-only test cannot hold a run open without a product change. The verified reconnect path is: transport lost during `preparing`, resync attempted, recovery through run-state read and retained history, no duplicate run, no navigation.
- NOT_RUN (RV-AC04/05 clauses, M1-12): trust-file change between preflight and start; enrollment of a second clean build.
- Covered only by the stand-in child (M1R2-01): the stop path that needs SIGTERM during a blocked RunFor.
- Deferred with reasons: M1-05 (hardware evidence stages written at settlement; needs writer restructuring; settlement-time clocks are disclosed), M1-09 (tool-version bound 512 vs 128 differs between two platform contracts; needs a contract alignment), M1-11 (cross-task edits are attributed per file in commit messages; a traceability-record item). Round-2 nits M1R2-02..07 are recorded in the round-2 report.
- Limitation (M1-04): claims from a previous backend run fence new runs until explicit host maintenance through the public SDK; no Studio surface; capacity is never restored.
- No public SDK claim listing: the owner counts only claims it created; the SDK's own 129th-claim refusal is the backstop.
- Existing tests broken by the static blueprint and by STV-T002's launcher signature (withdrawn amendment A-002 set and `tests/platform/test_root_ownership.py`) still fail and need a re-measured amendment before the final candidate.

## Amendment A-002 S-A (interim pin)

- Applied: `xverse-platform:specs/024-rtl-verification-studio/egm/amendments/A-002/candidate-edits.diff` (SHA-256 `53129e33a84965c0d60a3237059b33ff171f2912c59e0a2a0ec4955f6139ca29`, A-002 successor 3 accepted in its review closure), unchanged, on descendant `65b57709645077049a0cd9737c6fb51fecc96b09` of `ed193be7bfc261cb9b9dd70bedd66e8786f447ed`. All nine A-002 §5.1 pre-edit hashes matched at `65b57709`; the five `studio.reference` descriptor inputs, `pyproject.toml` and `uv.lock` are unchanged since `ed193be7`. The resulting blobs equal the patch's post-image blob IDs.
- Interim SDK pin recorded by S-A: platform `ba3439a7fe110c818aa370f5477dd4f07aeae45c` (installed `direct_url.json` `commit_id` equal). The final re-pin S-R (A-002 §7, RV-T001) has not been performed.
- Ownership: `tests/platform/test_root_ownership.py` STV-T002 (A2-E6); the other eight files STV-T001 (A2-E1..E5, A2-E7..E9).
- The previous deferral line about tests broken by the static blueprint and the launcher signature is superseded by this S-A; its §9 acceptance result is recorded in the next records commit.

## M2 (STV-T007..T010), 2026-11-29

**Candidate:** Studio `a0dcd10909994ac73ca1cf3d410b86b39ef6be7f` (STV-T010 cleanup on `16faac5a`; evidence `d16dd6ba` and this records commit are docs-only successors). Platform `db3f533fb` (clean). Installed SDK: interim pin `ba3439a7` (S-R not performed). M2 code commits: STV-T007 `1c421098`, `e380a176`, `0a00ba66`, repairs `6fd6a51c`, `436cc9b7` (r1), `e172925b` (r2), `9818fd58`, `67b758ad` (r3), `3c79ff0b` (r4); STV-T008 `eaae4c33`, `0d935c03`, `1cdaf134`, repairs `46d3fda3`, `f509e9a9` (merged `4bb9ac00`, `1825436b`); STV-T009 `91bb2199`, `f32be015`, probe `3a481111`, repairs `4b974be2`, `659e4500` (r1), `19593d80`, `2474d15c` (r2); STV-T010 cleanup `a0dcd109` (T7R5-01, T9R2-04).

| Task | Task-local evidence | State |
| --- | --- | --- |
| STV-T007 | `evidence/studio/002-hardware-verification/stv-t007-r4/` (supersedes r3, r2, r1, original): 104 + 81 + 23 passed, provider set 273 + 1 load-sensitive STV-T004 node (passed 2/2 alone); `stv-t007-r3/` for retention/backup 145, provider (none) 274, typecheck/build/contracts, `hardware-artifacts.spec.ts` 4 | IMPLEMENTED / PASS_TASK_LOCAL |
| STV-T008 | `stv-t008-r1/` (supersedes `stv-t008/`): 81 import/comparison, 355 hardware selection, browser 4 (synthetic external evidence, native runs) | IMPLEMENTED / PASS_TASK_LOCAL (synthetic only) |
| STV-T009 | `stv-t009-r2/` (supersedes r1, original): rerun 23, ten affected files 446, browser results of r1 (13, 3, 4, 34, probe 1) | IMPLEMENTED / PASS_TASK_LOCAL; separate review of r2 pending |
| STV-T010 | `stv-t010/` (this candidate, idle-host rule applied to each stage) | IMPLEMENTED / verification exit BLOCKED (below) |

**STV-T010 results** (details, argv, logs and reports in `stv-t010/README.md`):

- **A-002 §9 on the final candidate:** item 1 (six A2-E files) 113 passed; item 2 checker `valid: true`; item 4 typecheck exit 0. **Item 3 not passed:** exact argv + JUnit, exit 1 with 10 failed, 2238 passed, 16 skipped, 2 deselected (2264 testcases = 2235 + 29 new `test_hardware_artifacts` cases; skip set the recorded 16; xfail none; errors 0). `failure_signatures.py check` exit 1, `UNMATCHED_FAILURES`: K1–K9 matched; unmatched `tests/contract/test_autoverse_platform_mode.py::test_public_service_start_cancellation_releases_actual_owned_children` (166 s against its 10-s bound; the run did not reach `carla-server-prepare` within the test's 5-s wait). The node ran while no foreign pytest/Playwright/Renode process existed. Isolated reruns: 3 of 8 candidate runs failed, 4 of 4 base (`00569aa`) runs passed; the Autoverse code and test are unchanged since base. Cause undetermined. The check result stands; S-R stays blocked pending a successor amendment or decision (A-002 §8 rule 7).
- **Linux selection (RV-AC22):** SDK 78 selectors: 128 passed (after building the test-owned native exchange; the first attempt was a setup error). Studio 81 selectors: 128 passed + A2-K5 (pre-existing, as at RV-T001). Browser 6 files: 67 passed, 10 failed (`frozen-input-inspection` new run/back/superseded ×2, `recorded-comparison` deliberate focus/bounded paging ×2); **the identical 10 fail at Studio base `00569aa`** (pre-existing; recorded owners needed in 001). A first browser attempt used a data root outside `.studio-local/browser-tests/` (setup error, 3 extra `run-reconnect` failures; retained).
- **Platform:** m55-apb3 fixture tests 56 passed. RV-T003 `tests/test_rtl_verification_profile.py` 71 passed, 1 failed (`test_reset_sequence_matches_pinned_integration_library_and_fixture`: stale literal after RV-T005 changed `bus->prst` to `bus.prst`); platform finding.
- **Browser candidate on real native runs:** `hardware-verification` 13, `hardware-artifacts` 4, `hardware-comparison` 4, four `frozen-rerun-*` 34, STV-T009 hardware rerun probe 1 — all passed.

**A-002 S-A acceptance result:** the S-A run (`1868d4e1`) was invalid (host not idle); its repeat here on the final candidate does **not** pass item 3 (above). This record therefore does not claim an A-002 §9 pass.

## M2 NOT_RUN, residuals and open items

- NOT_RUN: Windows (ADR-0069); live Autoverse (provider unchanged; no enrolled demo installation in this environment); real Palladium comparison (M3b); completed live resync during an active hardware run; native cancel-before-trace-close; natively complete trace coverage (A-004 cap, accepted partial).
- Open review nits: T8R2-01..04. Errata T7R5-02/03 recorded in `stv-t010/README.md` (hash-locked bundle).
- Residuals: STV-T007 staging-path window between Start admission and `cpu-prepare`; downloads refused for a whole source whenever its integrity is not valid; the run record is the trust root (an actor able to rewrite it consistently is out of scope); quarantined refused child handles live until their 30-s owner watchdog; `RunDriver` still re-reads `request.json` with plain `json.loads` (pre-existing, after the owner's digest-bound read). M1 limitations (M1-04/05/09/11/12) unchanged.
- Amendments pending explicit user acceptance: A-002 (S-A applied; S-R not done), A-003, A-004, A-005, A-006.
- Blocking the final candidate: A-002 item 3; the platform RV-T003 test failure; the separate review of STV-T009 repair r2, `a0dcd109` and the STV-T010 records; the A-002 S-R re-pin and its §9 repeat. RV-T006 (final candidate and explicit user acceptance) remains.

## STV-T010 successor r1, 2026-11-29

**Candidate:** Studio `831282f82942f4b02ca1f4545b1f65f9973b1e72` (amendment A-007 applied to `tests/contract/test_autoverse_platform_mode.py`, test only; on `32de24a2`), platform `1f3c4c75c` (RV-T003 test fix `12d53f2fb`, A-007 `d20c2cb56`, A-007 allowlist row `1f3c4c75c`, allowlist 95 entries). Evidence: `evidence/studio/002-hardware-verification/stv-t010-r1/` (supersedes `stv-t010/`, see its `SUPERSEDED.md`).

- **Why:** the platform investigation (`autoverse-cancel-regression-investigation.md`, DX build area) found the r0 unmatched node to be a pre-existing host-sensitive flake (5 s phase-entry window against 4–11 s of CPU setup on this hybrid host; base `00569aa` fails at the same rate). A-007 makes the test wait 60 s for phase entry, measure the 10 s bound from the cancel-command write and fail fast after 60 s; release/ownership assertions unchanged.
- **A-007 node, 20 alternating runs:** candidate 20/20, base `00569aa` + the same patch (temporary detached worktree) 20/20; 7.0–9.1 s each; load1 4.3–10.3.
- **A-002 §9 item 3 (exact argv, unchanged JUnit check): PASS.** pytest exit 1, 9 failed, 2239 passed, 16 skipped, 2 deselected (2264 testcases); `failure_signatures.py check` exit 0, `pass: true`: K1–K9 matched, nothing unmatched, skip set the recorded 16, no xfail, no errors. Idle rule: no pytest/Playwright/Renode process of ours during the run (0 of 148 samples); external processes outside our build area (pytest and/or Renode) in 68 samples and unrelated Bazel jobs; load1 1.9–18.4.
- **Platform RV-T003 profile tests** at `1f3c4c75c`: 72 passed (the r0 failure is repaired by `12d53f2fb`).
- **Carried from r0** (commands that do not select the A-007 file): A-002 items 1/2/4 pass; SDK selection 128 passed; Studio selection 128 + pre-existing A2-K5; browser selection 67 passed with the 10 pre-existing failures (identical at base `00569aa`); m55-apb3 56 passed; hardware-verification 13, hardware-artifacts 4, hardware-comparison 4, frozen-rerun 34, STV-T009 probe 1.

**A-002 S-A acceptance:** item 3 now passes on the final Studio candidate (`831282f8`) with the interim pin. The S-R re-pin and its §9 repeat are not done (orchestrator-sequenced).

**Still blocking the final candidate (RV-T006):** the separate read-only review of STV-T009 repair r2, `a0dcd109`, `831282f8` and the STV-T010 evidence/records; A-002 S-R and its §9 repeat; explicit user acceptance of amendments A-002..A-007 and of the exact candidate. The earlier blockers "A-002 item 3" and "RV-T003 profile test" are resolved.

## STV-T010 review round 1 and successor r2, 2026-11-29

**Review:** `evidence/studio/002-hardware-verification/reviews/stv-t010-review-round1.md` (0/1/7), target Studio `65b37f90` / platform `6a61d7d27`.

**T10-01 (Major) — A-002 item-3 precondition.** The r1 item-3 run (Studio `831282f8`) did not meet A-002 §9's literal precondition "no other pytest process on the host": an external pytest (outside this work) overlapped 24 of 148 samples, none of this work's processes did. Platform **A-002 erratum E1** (`601acd017`) scopes the precondition to this work's processes and other acceptance runs and records foreign load with the run. **Under E1 the r1 item-3 run is a pass (`check` exit 0, K1–K9 matched, nothing unmatched); E1 is pending explicit user acceptance with A-002.** Without E1, the run would be "precondition not met; validity pending decision". The r1 records that said "PASS" without citing E1 are corrected by this entry.

**Successor r2** (Studio `026f1f686c47f3e2093b830d25f1018fa91a092f`; platform `f00552dd3f7796e5879c5da45b22ce1b88b8bf54`):

| Finding | Repair |
| --- | --- |
| T10-02 | A-007 test: the cancel timestamp is taken before the cancel-command write (Studio `026f1f68`; A-007 addendum, platform `f00552dd3`). |
| T10-03 | Quarantine keeps the refusal reason; maintenance closes only a `CHILD_REGISTRATION_FAILED` handle (this run's own child) after an observed exit; a reused/already-bound handle is `held-refused`, never observed, stopped or closed (no double close). |
| T10-04 | Run failure reason token = the registry's own reason (= owner refusal/fence reason); result code stays `RTL_SOURCE_CHANGED`; registry fault recorded as `RTL_OWNER_RECOVERY_REQUIRED`. New test for the five `prepare_task` refusal records. |
| T10-05 | A-006 adapter.py row names `request_digest` (platform `f00552dd3`, allowlist SHA-256 `2c92ebd6…8866`). |
| T10-06 | 001 cross-reference updated additively (A-007; node classification). |
| T10-07 | STV-T010 unchecked in both repositories: implemented, task-local verification passed, review closure pending. Executed revisions are stated per result below. |
| T10-08 | A-007 wording (separate index commit); r1 README errata (load1 median 5.09, not 5.2; no a3 import-identity witness in r1) recorded in `stv-t010-r1/SUPERSEDED.md`; `12d53f2fb` was checked by review round 1. |

**r2 verification** (`evidence/studio/002-hardware-verification/stv-t010-r2/`, clean checkout `026f1f68`, waited until no process of this work ran):
A-007 node 5/5 passed (5.2-5.5 s); `test_hardware_rerun.py` 24 passed; `test_renode_verilator_owner.py` + `test_renode_verilator_execution.py` 53 passed, 1 failed (load-sensitive STV-T004 /proc sampler node, max_gap 18.0 ms > 10 ms under external load; rerun alone 3x: 2/2, 2/2, 1 of 2 failed at 10.7 ms); ruff exit 0. No full suite (A-002 item 3 repeats after S-R on the final pair).

**Executed revisions per result:**

| Result | Studio | Platform |
| --- | --- | --- |
| A-002 items 1/2/4; SDK, Studio and browser Linux selections; base browser classification; m55-apb3 56; hardware/frozen-rerun browser specs | `a0dcd109` | `db3f533fb` |
| A-002 item 3 (pass under E1); A-007 node 20/20 vs base 20/20; RV-T003 profile 72 | `831282f8` | `1f3c4c75c` |
| A-007 node ×5; rerun, owner and execution tests; ruff | `026f1f68` | `f00552dd3` |

Differences between these Studio revisions outside `evidence/` and `specs/` are only the A-007 test file and the r2 repairs (`owner.py`, `execution.py`, `test_hardware_rerun.py`, A-007 test); none of the carried commands selects them except where re-run here. RV-AC22 "at the exact pair" is satisfied only after S-R re-executes item 3 on the final pair.

**Remaining before RV-T006:** closure of STV-T010 review (re-review of r2); A-002 S-R and its §9 repeat; explicit user acceptance of A-002 (with erratum E1)..A-007 and of the exact candidate.

**Risk for the S-R item-3 repeat:** the STV-T004 native node `test_native_direct_renode_run_retains_actual_two_phase_capture` asserts a 10 ms `/proc` sampler gap and fails intermittently under host load (r2: 18.0 ms in `o`, 10.7 ms in one of three isolated reruns; earlier in `stv-t007-r4` b and the S-A run). It is not a K entry, so a failure in the S-R repeat would be unmatched; an A-007-style decision may be needed. r2 does not touch the launch or sampling path.

## STV-T010 successor r3 — amendment A-008, 2026-11-29

**Candidate:** Studio `ed78dd1fe04d748b6ff430100ee342dfc60c8f08` (A-008 applied to `tests/integration/test_renode_verilator_execution.py`, test only, in three commits: `9ca16354` retry; `a245886a` attempts as a JUnit testsuite property, because a testcase property is dropped under the default `xunit2` family; `ed78dd1f` every attempt recorded, including one that fails a non-gap assertion at once). Platform `a744e28e0` (A-008 `6993b6881`; FILE-072 gains owner STV-T010; allowlist SHA-256 `8a5ab62c16c392a6f5c1b47f3c47e05f61b21c736791ad51e056b74f7771e9fd`; consistency ok). Evidence: `evidence/studio/002-hardware-verification/stv-t010-r3/` (supersedes `stv-t010-r2/`).

**A-008 behavior:** the 10 ms `/proc` sampling-gap bound is unchanged. An attempt that fails only that bound repeats the native run, at most 3 attempts, each in its own data root. Any other assertion fails at once. The passing attempt meets the bound. Every attempt's gap, load and outcome is printed and recorded as the JUnit testsuite property `a008SamplingAttempts[<case>]`. Synthetic probes: a 1e-9 s bound gives three recorded misses and a failure; a wrong oracle gives one recorded `failed:AssertionError` attempt and an immediate failure.

| Run | Studio | Result | Host load1 |
| --- | --- | --- | --- |
| A-008 node ×5 (both variants) | `ed78dd1f` | **5/5 passed** (10/10 variants on the first attempt) | 2–4 |
| Owner + native execution set, once | `ed78dd1f` | **54 passed** | 2–4 |
| ruff | `ed78dd1f` | exit 0 | — |
| A-008 node ×5 | `a245886a` | 5/5 passed (one variant on attempt 3 after 18.9 ms and 10.1 ms gaps) | 8–14 |
| Owner + native execution set | `a245886a` | 51 passed, 3 failed: two native runs ended `RTL_STARTUP_TIMEOUT` (10 s startup budget) and one owner startup-budget test exceeded its time bound | 9 → 48 (external jobs) |
| The three nodes alone, ×2 | `a245886a` | run 1: 3 failed (same causes); run 2: both capture variants passed (one on attempt 2), startup-budget test failed (12 s against 9.5 s) | 33–44 |

`prior-a245886a/` and `prior-aborted-9ca16354/` retain those earlier runs. A low-load repeat on `a245886a` was cancelled before it started, so that it would not overlap a DX run of this work. The A-008 change between `a245886a` and `ed78dd1f` only records failed attempts; the retry rule is the same.

**Assessment (r3; withdrawn in r4, see below):** A-008 removes the sampling-gap flake. Under external overload (load average about 35–48 on 32 CPUs), the provider's own 10 s startup budget and the owner test's wall-time bound can still fail. Those are product timing bounds, not sampling quality, and A-008 correctly does not retry them. At normal load everything passed. **Risk for the S-R item-3 repeat:** run it at moderate host load, and record the load as A-002 erratum E1 requires.

**Remaining before RV-T006:** one closure review over r2 and r3; A-002 S-R and its §9 repeat on the final pair; explicit user acceptance of A-002 (with E1)..A-008 and of the exact candidate.

## STV-T010 closure review round 2 and successor r4, 2026-11-29

**Review:** `evidence/studio/002-hardware-verification/reviews/stv-t010-review-round2.md` (0/1/3), over r2 and r3. All round-1 findings are confirmed resolved (T10-01 pending acceptance of E1).

- **T10R2-01 (Major) — disclosure.** The aborted r3 run on Studio `9ca16354` (platform `a744e28e0`, load1 11–15, external pytest present) was not merely "partial". In runs n2 and n3, `poll-and-irq` of the A-008 node missed 10 ms on all three attempts and **the test failed**. Recount over all retained r3 attempts (gap-evaluated only; attempts that failed another assertion were unrecorded before `ed78dd1f`): **load1 ≥ 8: 17 of 33 attempts missed**; in the aborted run **2 of 6 variant executions exhausted all three attempts**; **load1 2–4: 0 of 12 missed**. **The r3 statement "A-008 removes the sampling-gap flake" is withdrawn.** A-008 bounds the flake only at low load (load1 2–4 observed); at load1 ≥ 8 it does not. The r3 "moderate host load" advice is replaced by **A-002 erratum E2** (platform `a4374839a`, corrected `34eaab0bf`; pending user acceptance with A-002 and E1). E2 lets item 3 (and the STV-T010 owner/native set) start only when load1 and load5 are both ≤ 6.0 and no process of this work's other worktrees runs. A host reservation marker is present during the run. Load is sampled every 10 s into a retained, hashed log. A run with any load1 sample > 8.0 is void (retained, repeated). Otherwise every failure counts.
- **T10R2-02 — corrections.** In the `a245886a` set run `o`, the owner startup-budget test failed on `childState` (None), not on its wall-time bound. The wall-time bound failed only in the isolated reruns (`o2-1` 17.1 s, `o2-2` 9.99 s, each against 9.5 s; "12 s" was the testcase duration). The native failure cause "`RTL_STARTUP_TIMEOUT`" is **unconfirmed** (reason codes not retained). Repair: Studio `81a03184` makes the A-008 failed-attempt record carry `state`, `stopReason` and `reasonCodes` (test only). A probe bound to clean `81a03184` records them.
- **T10R2-03:** top status lines and project-level traceability notes now name r3/r4 and the `ed78dd1f` + `a744e28e0` results.
- **T10R2-04 — errata.** The A-008 test edit (`9ca16354`, 10:21:57Z) preceded its allowlist row (`a744e28e0`, 10:22:16Z) by 19 s. No run happened in between. History is not rewritten. The r3 probes were not bound to a git state; the r4 probe is.

Evidence: `evidence/studio/002-hardware-verification/stv-t010-r4/` (supersedes `stv-t010-r3/`, see its `SUPERSEDED.md`).

**Executed revisions (cumulative):** selections and browser on `a0dcd109`/`db3f533fb`; item 3 (pass under E1) on `831282f8`/`1f3c4c75c`; r2 tests on `026f1f68`/`f00552dd3`; A-008 node 5/5 and owner/native 54 on `ed78dd1f`/`a744e28e0`; r4 probe on `81a03184`. **Next:** the A-002 S-R re-pin to the final platform commit, then the §9 repeat under E1 and E2 on the final pair.

## Amendment A-002 S-R (final re-pin), 2026-11-29

- **F** = platform `6b8c536715af8a978615fcfba9638855fc137e21` (`feature/024-rtl-verification-studio`). It is the platform commit after the STV-T010 r4 records. The last platform commit that changes anything outside `specs/024-rtl-verification-studio/` is `12d53f2fb` (RV-T003 test), an ancestor of F. RV-T006 must present this F; later platform commits may only touch `specs/024-rtl-verification-studio/` (A-002 §7.1).
- **§7.3 guards** (platform, read-only): `git merge-base --is-ancestor 7e6f91e385f836f0f0e944b8c830aee930f5c771 F` exit 0; `git merge-base --is-ancestor ba3439a7fe110c818aa370f5477dd4f07aeae45c F` exit 0; `git diff --quiet 7e6f91e385f836f0f0e944b8c830aee930f5c771 F -- src cmake CMakeLists.txt proto` exit 0; `git diff --quiet ba3439a7fe110c818aa370f5477dd4f07aeae45c F -- src xdl pyproject.toml` exit 0. A-002 `SHA256SUMS` verified.
- **Stop-rule pre-checks:** `docs/user/autoverse-from-scratch.md` pre-S-R SHA-256 `89211a31bcc9a4e9b083407e91e7c12e5fb6daf5ab48564b9a666de9291c55e5`; each `sr/guide-g<n>.old` occurs exactly once.
- **Rows 1, 3, 4, 6** applied mechanically with F (`pyproject.toml` pin, `PLATFORM_REVISION`, the two occurrences in `baseline.md` line 15, guide blocks G1–G5 from `sr/guide-g<n>.new` with `<F>` substituted).
- **§7.4 argv** (Studio root; the rewrite is per command only, so the canonical URL stays in `uv.lock`):
  - `env GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="url.file://<platform checkout>.insteadOf" GIT_CONFIG_VALUE_0="https://github.com/The-Xverse/xverse-platform.git" uv lock --offline --python .venv/bin/python`: exit 0;
  - the same environment with `uv sync --frozen --offline --python .venv/bin/python`: exit 0.
  - uv 0.12.17. Installed `direct_url.json` `commit_id` = F (row 7).
- **Row 5:** `uv.lock` `sha256:2ccd34a8ed42b9232366f873042978dc823dfe92c932b5113b05ed8bcdb99dc2`; `providerDescriptorSnapshots[0].implementationDigest` `sha256:16fed82d01516dc442693b798f6876677cafce27c18c6d8a930dd47fe13812d8`; both revisions = F.
- **Numstat** (equal to the §7.5 dry run): `config/platform-compatibility.json` 4/4; `docs/implementation/baseline.md` 1/1; `docs/user/autoverse-from-scratch.md` 48/26; `services/studio-api/pyproject.toml` 1/1; `xdl/__init__.py` 1/1; `uv.lock` 2/2. No other path changed.
- **Checker** `scripts/check_platform_compatibility.py`: exit 0, `"valid": true`.
- Fresh HTTPS-only installation: NOT_RUN until F is published (A-002 §7.4).
- **Next:** the A-002 §9 repeat on this S-R tree (items 1–4; item 3 under errata E1 and E2). Its result is recorded in the next records commit.

## A-002 §9 repeat after S-R on the final pair (errata E1 and E2), 2026-11-29

**Pair:** Studio `18e26bcb` (S-R) with platform F = `6b8c536715af8a978615fcfba9638855fc137e21`. The installed SDK commit is F. Evidence: `evidence/studio/002-hardware-verification/a002-s-r/`.

- **Host reservation:** a `HOST-RESERVED` marker (purpose and start time only) existed from 12:03:31Z to 13:31:57Z. Each gated start waited until no pytest/Playwright/Renode process of this work and no `studio-dx` npm/node process was running.
- **Items 1, 2, 4:** 113 passed; checker `"valid": true`; typecheck exit 0.
- **Item 3, run 1: VOID under E2.** load1 reached 9.81 (three samples above 8.0, 12:30:14–12:30:34Z, with no process of ours). It is retained and is neither a pass nor a fail. For the record only, its `check` exited 0.
- **Item 3, run 2: counts under E2, and PASSES.**
  - Start gate: load1 4.34 and load5 3.64.
  - Load during the run: 254 samples at 10 s; load1 1.50–5.23, load5 at most 4.17. Log SHA-256 `88fb1b933dbbb99a6f41cb5ffca93bd8afd4fdc72696933fee2382fe00656f3d`.
  - No process of ours ran. External processes appeared in 156 samples (recorded under E1).
  - pytest: exit 1, 9 failed, 2240 passed, 16 skipped, 2 deselected, with the exact §9 argv.
  - `failure_signatures.py check`: exit 0, `pass: true`. K1–K9 matched by ID, type, message and location; nothing unmatched. 2265 testcases (2264 + the T10-04 test). The skip set is the recorded 16. No errors and no xfails.
  - The A-008 node passed both variants on attempt 1 (4.9 ms and 3.9 ms).
- **A-002 §9 therefore passes after S-R**, under E1 and E2. Both errata are pending explicit user acceptance with A-002.
- **Not re-run on this exact pair:** the browser selections and the hardware browser specs. They last ran on `a0dcd109`/`db3f533fb`; no frontend or browser-test source changed since. Their RV-AC22 exact-pair clause is NOT_RUN. *(Superseded: run on the exact pair in the next section, "RV-AC22 exact-pair browser clause".)* Fresh HTTPS-only installation is NOT_RUN until F is published.
- **Redaction:** the full-suite JUnit reports carry existing tests' testsuite properties with ephemeral test-process PIDs. They are redacted in `a002-s-r/`. The hash-locked `stv-t010/` and `stv-t010-r1/` reports still contain three PIDs and two process create times each; this is disclosed, not rewritten.

**Remaining before RV-T006:** a review closure of r4 and of the S-R/§9 evidence; explicit user acceptance of A-002 (with E1 and E2) through A-008, and of the exact pair (Studio candidate on `feature/002-hardware-verification-workbench`, platform F or a specs-only descendant).

## RV-AC22 exact-pair browser clause, 2026-11-29

**Pair:** Studio `9baece30` (a specs/evidence-only descendant of the S-R commit `18e26bcb`) with platform `c3b6d7651` (a specs-only descendant of F `6b8c5367`). Evidence: `evidence/studio/002-hardware-verification/rv-ac22-browser/`. Gate: A-002 errata E1 and E2 (pending user acceptance). A `HOST-RESERVED` marker existed from 13:35:55Z to 14:36:12Z. Each set waited until nothing of this work and no `studio-dx` npm/node process ran, with load1 and load5 both ≤ 6.0. Load was sampled every 10 s.

- **Set 1: VOID.** load1 reached 17.11 (25 samples above 8.0 from external jobs, none of ours). Retained; not counted.
- **Set 2: counts.** load1 1.70–4.76, load5 ≤ 5.16, nothing of ours.
  - SDK Linux selection (78 selectors): **128 passed**.
  - `npm run build`: exit 0.
  - Six-file Linux browser selection: **67 passed, 10 failed**. The failed set is identical to the pre-existing failures at Studio base `00569aa`.
  - `hardware-verification` **13**, `hardware-artifacts` **4**, `hardware-comparison` **4**, frozen-rerun ×4 files **34**, STV-T009 hardware rerun probe **1**: all passed on real native runs.
- **Studio selection:** the 81 selectors are part of the A-002 §9 full suite that passed on this pair (`a002-s-r/`, item 3 run 2; only the pre-existing A2-K5 failed, and it was matched).
- *(Superseded in the r5 section below: RV-AC22 is PARTIAL with residuals pending the user's disposition.)* **RV-AC22 is now partial only for live Autoverse** (no enrolled demo installation; provider unchanged) **and Windows** (ADR-0069), both NOT_RUN. No acceptance is claimed.

## STV-T010 closure review round 3 and successor r5 — RV-AC22 restated, 2026-11-29

**Review:** `evidence/studio/002-hardware-verification/reviews/stv-t010-review-round3.md` (0/1/5; all round-2 findings resolved).

**T10R3-01 (Major) — fresh base classification.** The earlier base run (`stv-t010/commands/e1-base-browser/`) had a disclosed limitation that later records dropped. It used the candidate `.venv` (SDK `ba3439a7`), and its children started with `-I` imported the candidate's editable install. That limitation is restored here.

A fresh base run now replaces it as the classification basis (`evidence/studio/002-hardware-verification/rv-ac22-base/`):
- **Base:** a separate detached worktree of Studio `00569aa`, removed afterwards.
- **Its own environment:** `uv sync --frozen --offline` from its own `uv.lock` (installed SDK `7e6f91e3`, the base pin), `npm ci --offline` from its own `package-lock.json`, and its own `npm run build`. Nothing was fetched beyond the existing caches.
- **Command:** the same six-file selection command, on a reference launcher run from the base `.venv` with `-I`.
- **Gate:** A-002 E1/E2/E2a, with a `HOST-RESERVED` marker.

Result: **67 passed, 10 failed**; the failed set is **identical** to the 10 failures on the exact pair (compared by test ID (file, line, title); `diff` empty).

**RV-AC22 status (both repositories):** PARTIAL.
- Live Autoverse and Windows: NOT_RUN.
- **Residuals pending the user's explicit disposition at RV-T006:**
  - the 10 browser failures on the exact pair: `frozen-input-inspection.spec.ts` "new run", "back", "superseded" at 1024 and 1440 (6); `recorded-comparison.spec.ts` "held real report preserves deliberate focus" and "bounded paging, empty and unavailable transport fixtures" at 1024 and 1440 (4, comparison suite). They are classified as pre-existing at Studio base `00569aa` by the fresh base run above. **No rule pre-accepts them.** RV-AC22 asks affected comparison suites to remain passing.
  - A2-K5 (with K1–K9 under A-002).
- **Substitution:** the 81-selector Studio Linux selection was not run as its own command on the exact pair. It is covered by the passing A-002 §9 full suite: 129 mapped testcases, 128 passed, 1 failed = A2-K5, none missing.
- **The acceptance request** is drafted in `specs/002-hardware-verification-workbench/acceptance-request.md`. No acceptance is claimed.

**Other r5 repairs:**
- T10R3-02/03: A-002 erratum note E2a (platform `5f005e01d`) covers the browser sets, the check scope, caps, waits and verdict fields as implemented.
- T10R3-04: A-008 wording erratum "bounds the flake only at low load (load1 2–4 observed); at load1 ≥ 8 it does not", applied in these records.
- T10R3-05: per-task entries and review rows updated; forward note on the superseded NOT_RUN line.
- T10R3-06: the r0/r1 disclosure now names three PIDs and two process create times each. The new bundle records the base import identity, installed SDK and git states inside itself.

**Isolation audit (orchestrator alert, 2026-11-29).** The earlier gate wrappers only recognised pytest, Playwright and Renode processes of other worktrees, plus npm/node of `studio-dx`. The audit therefore compares the counted runs with the other agent's own run records (start, finish and host-sample files):
- §9 item 3 run 2 (12:49:26–13:31:57Z): no overlap.
- RV-AC22 browser set 2 (14:08:06–14:36:12Z): no overlap. The other agent was waiting on `HOST-RESERVED`.
- Browser set 1 (already void): overlapped for 5 s (13:39:07–13:39:12Z).
- The first fresh base attempt (from 15:38:45Z): overlapped the other agent's run tail until 15:38:58Z. It was labelled invalid and repeated.

The corrected wrapper (`gate_v2.py`, A-002 E2a correction) checks and samples every process of other worktrees and the build-root toolchains. Any overlap makes a run invalid under E1. A second base set was invalid as well (a read-only `ugrep` in `studio-dx`). The counted base set had no other-worktree overlap. Its only sampled key was the run's own worktree. The wrapper had nevertheless stored `e1Invalid: true` for it, and it was counted by a re-evaluation after the run (see the r6 section). Details: `rv-ac22-base/README.md`.

## STV-T010 successor r6 (records only), 2026-11-29

**Review:** `evidence/studio/002-hardware-verification/reviews/stv-t010-review-round4.md` (0/1/5).

- **T10R4-01 (Major) — disclosure and user decision item.** The fresh base set 2 is not a clean pass of the gate as the wrapper ran it:
  - the wrapper stored `"e1Invalid": true` for it, because its only key was `python@studio-base-00569aa` (the run's own worktree), sampled at 16:14:34 and 16:17:04;
  - the own-worktree exclusion was added to the wrapper at 16:23:01Z, after set 2 ended at 16:22:18;
  - set 2 was then counted by re-applying the "other worktrees only" rule to its retained samples after the outcome was known.

  The A-002 E2a clarification (platform `dd19a6202`) now states the exclusion and the matching rule, pending user acceptance. Every base execution gave the identical 10-ID classification (attempt 1 set 1, attempt 2 sets 1 and 2; set 3 aborted at start), so there is no selection effect. **The re-evaluation is an explicit user decision item** (`acceptance-request.md` §3).
- **T10R4-02:** the attempt-1 `base_gate.py` and attempt-2 `gate_v2.py` are reconstructed and retained (`evidence/studio/002-hardware-verification/rv-ac22-base/successor-r6/scripts-reconstructed/`), each differing from the retained version only by the recorded edits. The base environment commands are recorded in `env-commands.txt`; their argv was not saved at the time, so the offline claim is not independently verifiable.
- **T10R4-03:** the complete overlap listing includes `git@platform-dx` at 15:55:00 (attempt 2 set 1) and the 16:14:34 own-worktree sample.
- **T10R4-04:** the audit sources (the other agent's run records) are retained in redacted form with hashes. Browser set 1's overlap ended at or after 13:39:39. Sub-second reservation polls are a known E1 limitation.
- **T10R4-05:** the acceptance request now has an A-001 errata row, the A-008 ordering erratum and the concrete presented heads.
- **T10R4-06:**
  - stale "partial only" lines are marked superseded;
  - "moderate load" is corrected in `stv-t010-r3/SUPERSEDED.md` and noted for the hash-locked r4 files in `stv-t010-r4/ERRATA.md`;
  - the STV-T010 notes are updated;
  - the browser `ERRATA.md` witness claim is corrected;
  - the comparison key is "(file, line, title)".

## RV-T006 user acceptance, 2026-11-30

- **Decision:** after being presented `acceptance-request.md` (this branch, `43a69008`), the user wrote verbatim "I accept". With no item-level exception, it is recorded as acceptance of every item (§1 exact pair; §2 A-001 errata E-1/E-2 ratified, A-002 with E1, E2 and E2a, A-003..A-008 including the A-008 errata; §3 residuals including the post-run re-evaluation of base set 2 and the 10 browser failures; §4 NOT_RUN items acknowledged). Record: `acceptance-decision.md` / `.json`.
- **Review:** STV-T010 closure review round 5 (0/0/5) closed r6; nits T10R5-01..05 carried as disclosed items.
- **Status:** RV-AC22 and RV-AC23 keep their recorded partial states; the residuals are accepted as residuals, not as passes. NOT_RUN items stay NOT_RUN.
- **Integration:** not merged into Studio `main`; local branch `accepted/002-hardware-verification-workbench` at the commit that adds this section (rationale in `acceptance-decision.md`). The platform side is moved to `xverse-platform/main` only after its assembled verification passes; that result is recorded there.
