import sys
from pathlib import Path
S = Path(sys.argv[1]); P = Path(sys.argv[2])
def rep(path, old, new):
    s = path.read_text(); assert s.count(old) == 1, (path, old[:70]); path.write_text(s.replace(old, new))
rep(S/'tasks.md', "`evidence/studio/002-hardware-verification/stv-t010-r4/`; r0–r3 bundles superseded)",
    "`evidence/studio/002-hardware-verification/stv-t010-r4/`; r0–r3 bundles superseded). Later on 2026-11-29: A-002 S-R re-pin to F `6b8c5367` (`18e26bcb`); §9 repeat on the final pair passed under E1/E2 (`a002-s-r/`); RV-AC22 exact-pair browser clause run (`rv-ac22-browser/`); closure review round 3 (0/1/5) repaired in successor r5 (fresh base classification `rv-ac22-base/`, E2a, `acceptance-request.md` draft)")
old = "review round 2 (0/1/3) repaired in r4 (Studio `81a03184`; A-002 erratum E2 `a4374839a`/`34eaab0bf`)."
rep(P/'tasks.md', old, old + " A-002 S-R re-pin to F `6b8c5367` (Studio `18e26bcb`); §9 repeat on the final pair passed under E1/E2; RV-AC22 exact-pair browser clause run; closure review round 3 (0/1/5) repaired in r5 (fresh base classification, erratum note E2a, RV-T006 acceptance-request draft).")
rep(S/'review.md', "| STV-T010, round 2 (closure of r2/r3) | ",
    "| STV-T010, round 3 (closure of r4, S-R/§9, browser clause) | Studio `76528f36..475fd78e`, platform `6b8c53671..97063d5fd` | 0/1/5 | `…/reviews/stv-t010-review-round3.md` |\n| STV-T010, round 2 (closure of r2/r3) | ")
p = S/'review.md'
p.write_text(p.read_text().rstrip("\n") + "\n\nSTV-T010 round 3 (0/1/5): all round-2 findings resolved; the S-R re-pin, the §9 repeat on the final pair (A-002 errata E1/E2) and the RV-AC22 browser clause were reviewed. T10R3-01 (Major: the 10 browser failures need an explicit user disposition) and T10R3-02..06 (Nits) are addressed in successor r5 (`rv-ac22-base/`, A-002 erratum note E2a, A-008 wording erratum, records, `acceptance-request.md`). A narrow re-check of r5 is pending.\n")
rep(P/'review.md', "| STV-T010, round 2 (closure of r2/r3) | ",
    "| STV-T010, round 3 (closure of r4, S-R/§9, browser clause) | Studio `76528f36..475fd78e`, platform `6b8c53671..97063d5fd` | 0/1/5 | `xverse-studio:…/reviews/stv-t010-review-round3.md` |\n| STV-T010, round 2 (closure of r2/r3) | ")
p = P/'review.md'
p.write_text(p.read_text().rstrip("\n") + "\n\nSTV-T010 round 3 (0/1/5): addressed in successor r5 (fresh base browser classification, E2a `5f005e01d`, A-008 wording erratum, RV-T006 acceptance-request draft). A narrow re-check of r5 is pending.\n")
print("ok")
