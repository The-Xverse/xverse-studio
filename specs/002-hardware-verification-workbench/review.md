# Studio 002 review record (M1 2026-11-28; M2 2026-11-29)

Separate, read-only reviews by fresh reviewers; findings recorded before repairs; repairs re-verified. Counts are Blocker/Major/Nit.

| Review | Target | Result | Report |
| --- | --- | --- | --- |
| M1 implementation, round 1 | `d1bfbe04..4201de94` | 0/2/10 | `evidence/studio/002-hardware-verification/reviews/m1-studio-review-round1.md` |
| M1 implementation, round 2 | successor `d2f11311` | 0/0/7 | `evidence/studio/002-hardware-verification/reviews/m1-studio-review-round2.md` |
| STV-T007, round 1 | `ed193be7..fe7b455f` | 0/4/4 | `evidence/studio/002-hardware-verification/reviews/stv-t007-review-round1.md` |
| STV-T007, round 2 | repair r1 `bf6a0b1a..65b57709` (also STV-T008 T8-03) | 0/2/5 | `…/reviews/stv-t007-review-round2.md` |
| STV-T007, round 3 | repair r2 `1868d4e1..034e9c6f` | 0/2/3 | `…/reviews/stv-t007-review-round3.md` |
| STV-T007, round 4 | repair r3 `034e9c6f..1464291c` | 0/2/3 | `…/reviews/stv-t007-review-round4.md` |
| STV-T007, round 5 | repair r4 `1464291c..16faac5a` | 0/0/3 | `…/reviews/stv-t007-review-round5.md` |
| STV-T008, round 1 | `feature/002-stv-t008` `ed193be7..3fc18fe3` | 0/3/7 | `…/reviews/stv-t008-review-round1.md` |
| STV-T008, round 2 | repair r1 `3fc18fe3..106ad99c` | 0/0/4 | `…/reviews/stv-t008-review-round2.md` |
| STV-T009, round 1 | `b077a208..e88c6e4c` | 0/1/8 | `…/reviews/stv-t009-review-round1.md` |
| STV-T009, round 2 | repair r1 `1825436b..14e56c4f` | 0/0/4 | `…/reviews/stv-t009-review-round2.md` |
| STV-T010, round 5 (records check of r6) | Studio `894911a5..43a69008`, platform `30e4a218f..1eff30a17` | 0/0/5 | `…/reviews/stv-t010-review-round5.md` |
| STV-T010, round 4 (re-check of r5) | Studio `3b96509a..894911a5`, platform `5f005e01d..30e4a218f` | 0/1/5 | `…/reviews/stv-t010-review-round4.md` |
| STV-T010, round 3 (closure of r4, S-R/§9, browser clause) | Studio `76528f36..475fd78e`, platform `6b8c53671..97063d5fd` | 0/1/5 | `…/reviews/stv-t010-review-round3.md` |
| STV-T010, round 2 (closure of r2/r3) | Studio `65b37f90..7bcc0650`, platform `6a61d7d27..f84d51767` | 0/1/3 | `…/reviews/stv-t010-review-round2.md` |
| STV-T010, round 1 | `65b37f90` (STV-T009 r2, `a0dcd109`, A-007 `831282f8`, STV-T010 r0/r1 evidence and records; platform `6a61d7d27`, `12d53f2fb`) | 0/1/7 | `…/reviews/stv-t010-review-round1.md` |

The M2 reports were produced outside the repository (DX build area `evidence/reviews/`) and are retained here as redacted copies. Only `stv-t007-review-round5.md` changed under redaction (one private build-area path fragment quoted from finding T7R5-03); original and retained hashes are in `evidence/studio/002-hardware-verification/reviews/reports.sha256` and in the STV-T010 manifest.

## Disposition of the last-round findings

| Finding | Disposition |
| --- | --- |
| STV-T007 rounds 1–4 Majors (T7-01..T7-04, T7R2-01/02, T7R3-01/02, T7R4-01/02) | Resolved in repairs r1–r4 (allowlist deviations T7-04/T7R2-02 by platform amendment A-006, pending user acceptance); each resolution verified by the following round. |
| T7R5-01 (Nit, reader wording) | Repaired in `a0dcd109` (STV-T010 cleanup) with a test that fails on the previous reader. |
| T7R5-02, T7R5-03 (Nits, r4 evidence text and one truncated host-path fragment) | Not repairable in place: `stv-t007-r4/README.md` and its logs are hash-locked by that bundle's `SHA256SUMS`. Errata recorded in `stv-t010/README.md`; the STV-T010 redaction handles truncated build-area fragments. |
| STV-T008 round 1 Majors T8-01, T8-02 | Resolved (round 2). T8-03 (cross-task) resolved in STV-T007 repair r1 (verified by STV-T007 round 2). |
| T8R2-01..T8R2-04 (Nits: logs tracked only by force-add; no committed race test for the comparison pre-lookup; OpenAPI component order; paging-button coverage claim) | Open, non-blocking. Recorded as residuals. |
| STV-T009 round 1 Major T9-01 | Resolved (round 2). |
| T9R2-01..T9R2-03 (Nits) | Repaired in repair r2 (`19593d80`, `2474d15c`; evidence `bf6a0b1a`). **That repair has not had a separate review.** |
| T9R2-04 (Nit, request re-read binding) | Repaired in `a0dcd109` (admission carries the admitted request digest) with a test that fails on the previous owner. **Not yet separately reviewed.** |

STV-T010 round 1: T10-01 (Major) resolved by A-002 erratum E1 (platform `601acd017`, pending user acceptance); T10-02..T10-08 repaired in successor r2 (see validation.md). The Autoverse investigation that A-007 relies on is retained as `…/reviews/autoverse-cancel-regression-investigation.md`.

## Open review obligation

STV-T010 review round 1 is recorded; its repairs (successor r2: Studio `026f1f68`, platform `f00552dd3`, evidence `stv-t010-r2/`) need a review closure before RV-T006 presents the final candidate.

Platform-side reviews (M0, amendments A-001/A-002, A-001 implementation, RV-T005) are recorded in `xverse-platform:specs/024-rtl-verification-studio/review.md`. No user acceptance of the M1 or M2 candidate has occurred; acceptance and main integration remain separate gates.

Successor r3 (Studio `ed78dd1f`, A-008) is covered by the same pending closure review as r2.

STV-T010 round 2: T10R2-01..04 addressed in successor r4 (Studio `81a03184`, evidence `stv-t010-r4/`; A-002 erratum E2). A review closure of r4 is still required.

STV-T010 round 3 (0/1/5): all round-2 findings resolved; the S-R re-pin, the §9 repeat on the final pair (A-002 errata E1/E2) and the RV-AC22 browser clause were reviewed. T10R3-01 (Major: the 10 browser failures need an explicit user disposition) and T10R3-02..06 (Nits) are addressed in successor r5 (`rv-ac22-base/`, A-002 erratum note E2a, A-008 wording erratum, records, `acceptance-request.md`). A narrow re-check of r5 is pending.

STV-T010 round 4 (0/1/5): addressed records-only in successor r6 (A-002 E2a clarification `dd19a6202`; `rv-ac22-base/successor-r6/`; acceptance-request updates). A narrow records check of r6 is pending.

STV-T010 round 5 (0/0/5): r6 closed with no Blocker or Major; the review copy is `evidence/studio/002-hardware-verification/reviews/stv-t010-review-round5.md` (byte-equal to the build-area report). The records-only nits T10R5-01..05 were disclosed at presentation as carried items and remain open.

**User acceptance (2026-11-30).** The user accepted the exact M2 candidate and every item of the acceptance request (`acceptance-decision.md`). The statements above that no user acceptance has occurred and that review obligations are pending are superseded for this candidate.
