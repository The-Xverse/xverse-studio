# User acceptance — RV-T006 (platform 024 / Studio 002, M2 candidate)

**Decision:** accepted by the user on 2026-11-30.

**Source.** After being presented the RV-T006 acceptance request (`xverse-studio:specs/002-hardware-verification-workbench/acceptance-request.md` at Studio `43a69008b8378f24c94c59c456a28b9af4da1f81`, SHA-256 `00e30859dd65e5aafaa785381a9fab1b9c834174b7c890eee4aec1fc61d452f1`), the user wrote, verbatim:

> I accept

The orchestrator had offered "accept all of it, or decide item by item". The user gave no item-level exception. The decision is therefore recorded as acceptance of **all** items in that request:

| Request | Item | Decision |
| --- | --- | --- |
| §1 | Exact pair: Studio presented head `43a69008` (verified code tree `18e26bcb`); platform presented head `1eff30a17` (verified F `6b8c5367`) | accepted |
| §2 | A-001 errata E-1 and E-2 | ratified |
| §2 | A-002, with erratum E1, erratum E2 and erratum note E2a (with its isolation correction and its clarification, platform `dd19a6202`) | accepted |
| §2 | A-003 (trace output directory) | accepted |
| §2 | A-004 (accepted partial reference traces, 110000-cycle cap; gated trace probe) | accepted |
| §2 | A-005 (`RTL_FRESH_RUN_REQUIRED` refusal code) | accepted |
| §2 | A-006 (M2 Studio allowlist deviations, incl. `request_digest`) | accepted |
| §2 | A-007 (robust timing in the existing Autoverse cancellation test) | accepted |
| §2 | A-008 with its errata (test edit preceded its allowlist row by 19 s; wording "low load"); it bounds the flake only at low load | accepted |
| §3.1 | Known Python failures K1–K9, including A2-K5 | accepted as residuals |
| §3.2 | The 10 browser failures in the six-file Linux browser selection on the exact pair (6 `frozen-input-inspection.spec.ts`, 4 `recorded-comparison.spec.ts`) | accepted as residuals |
| §3.2 decision item | The post-run re-evaluation of fresh base set 2 (attempt 2), stored by the wrapper as `e1Invalid: true` on its own worktree's key only | accepted |
| §3.3 | Substitution of the 81-selector Studio Linux selection by the passing A-002 §9 full suite | accepted |
| §3.4 | Isolation audit, including the sub-second reservation-poll limitation | accepted as disclosed |
| §3.5 | Load qualification under E2 (results qualified for load1 ≤ 8) | accepted as disclosed |
| §3.6 | Other recorded limitations (staging-path window, whole-source download refusal, run record as trust root, quarantined handles, `RunDriver` third read, M1-04/05/09/11/12, nits T8R2-01..04) | accepted as disclosed |
| §3.7 | Retained PIDs in the hash-locked `stv-t010/` and `stv-t010-r1/` reports | accepted as disclosed |
| §4 | NOT_RUN items: live Autoverse; Windows (ADR-0069); fresh HTTPS-only SDK installation; real Palladium (M3b); live resync during an active hardware run, native cancel before trace close, natively complete trace coverage (A-004) | acknowledged; they remain NOT_RUN |

**Accepted pair.**

| Side | Presented head | Verified code identity | Head rule (checked 2026-11-30) |
| --- | --- | --- | --- |
| Studio `feature/002-hardware-verification-workbench` | `43a69008b8378f24c94c59c456a28b9af4da1f81` | `18e26bcb8b67c4ed910be87074672d2ce8d3864f` (A-002 S-R) | `git diff --name-only 18e26bcb 43a69008 -- . ':!evidence' ':!specs'` is empty |
| Platform `feature/024-rtl-verification-studio` | `1eff30a173b26b69beb3fa3c06abcbc006bf8281` | F = `6b8c536715af8a978615fcfba9638855fc137e21` | `git diff --name-only F 1eff30a17` lists only `specs/024-rtl-verification-studio/` |

**Carried review items.** The STV-T010 closure review round 5 (narrow records check of successor r6; 0/0/5; build-area report `evidence/reviews/stv-t010-review-round5.md`, SHA-256 `a44085cac0f4dce83d870953702bc8090b26e82bf0f5221935588e772dad4b0e`; retained copy `xverse-studio:evidence/studio/002-hardware-verification/reviews/stv-t010-review-round5.md`) closed r6 with no Blocker or Major. Its records-only nits T10R5-01..05 were disclosed as carried items at presentation. They are not repaired by this record and remain open.

**What this decision does not do.** It does not claim assembled verification (recorded separately after main integration), publish or push anything, run or authorize Windows work, change legacy repositories, close RV-T007/M3 or any NOT_RUN item, or turn the residuals into passing results.

**Platform acceptance record.** `xverse-platform:specs/024-rtl-verification-studio/acceptance-decision.md` (platform feature-branch commit `2b229f9f5957fff5c339f0685e2b8648aca63bf3`, a specs-only descendant of F).

## Studio integration decision: no merge into Studio `main`

**Decision.** The accepted Studio head is **not** merged into the Studio `main` branch. It is preserved as the local branch `accepted/002-hardware-verification-workbench`, created at the commit that adds this record. Nothing is pushed or published.

**Rationale (measured 2026-11-30).**
- Studio `main` holds only its initial commit (`9b1d5fe0`, 1 commit).
- The accepted head `43a69008` is 431 commits ahead of `main`. Only 72 of them are this feature (`d1bfbe04..43a69008`, base `d1bfbe04`, browser-classification base `00569aa`).
- The other 359 commits (`main..d1bfbe04`) are earlier Studio development that was never presented or accepted as a milestone: 357 commits up to `00569aa`, shared with `feat/autoverse-reproduction-guide` (114 of them also with `implement/studio-m0-m4`), and the 2 planning commits `00569aa..d1bfbe04`.
- A merge of the accepted head into Studio `main` would therefore integrate unaccepted work, which the repository rules forbid ("exclude unaccepted candidate tasks"). Re-basing the 72 feature commits onto `main` would create a different, unverified tree; it is not done.
- The platform side, whose accepted head is a specs-only descendant of F, is merged into `xverse-platform/main` in an isolated worktree and moved to `main` only after its assembled verification passes (recorded on platform `main`).

**Consequence.** Integration of the Studio M2 work into a Studio `main` needs a separate decision on the earlier Studio development (its own acceptance or an explicitly scoped integration branch). Until then `accepted/002-hardware-verification-workbench` is the accepted Studio delivery reference. Its SDK pin is F; once the verified platform merge is on `main`, F is an ancestor of platform `main` (checked and recorded there).

See `acceptance-decision.json`.
