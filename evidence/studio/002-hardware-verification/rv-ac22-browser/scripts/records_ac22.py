#!/usr/bin/env python3
"""Record the RV-AC22 exact-pair browser clause. Usage: records_ac22.py <studio root> <platform spec dir>"""
import json, sys
from pathlib import Path
studio, pspec = Path(sys.argv[1]), Path(sys.argv[2])
sspec = studio / "specs/002-hardware-verification-workbench"
E = "evidence/studio/002-hardware-verification/"
SECTION = """

## RV-AC22 exact-pair browser clause, 2026-11-29

**Pair:** Studio `9baece30` (a specs/evidence-only descendant of the S-R commit `18e26bcb`) with platform `c3b6d7651` (a specs-only descendant of F `6b8c5367`). Evidence: `{ev}rv-ac22-browser/`. Gate: A-002 errata E1 and E2 (pending user acceptance). A `HOST-RESERVED` marker existed from 13:35:55Z to 14:36:12Z. Each set waited until nothing of this work and no `studio-dx` npm/node process ran, with load1 and load5 both ≤ 6.0. Load was sampled every 10 s.

- **Set 1: VOID.** load1 reached 17.11 (25 samples above 8.0 from external jobs, none of ours). Retained; not counted.
- **Set 2: counts.** load1 1.70–4.76, load5 ≤ 5.16, nothing of ours.
  - SDK Linux selection (78 selectors): **128 passed**.
  - `npm run build`: exit 0.
  - Six-file Linux browser selection: **67 passed, 10 failed**. The failed set is identical to the pre-existing failures at Studio base `00569aa`.
  - `hardware-verification` **13**, `hardware-artifacts` **4**, `hardware-comparison` **4**, frozen-rerun ×4 files **34**, STV-T009 hardware rerun probe **1**: all passed on real native runs.
- **Studio selection:** the 81 selectors are part of the A-002 §9 full suite that passed on this pair (`a002-s-r/`, item 3 run 2; only the pre-existing A2-K5 failed, and it was matched).
- **RV-AC22 is now partial only for live Autoverse** (no enrolled demo installation; provider unchanged) **and Windows** (ADR-0069), both NOT_RUN. No acceptance is claimed.
"""
for path, ev in ((sspec / "validation.md", E), (pspec / "validation.md", "Studio " + E)):
    path.write_text(path.read_text().rstrip("\n") + SECTION.replace("{ev}", ev) + "\n")
note = ("PARTIAL (live Autoverse and Windows NOT_RUN only): on the exact pair (Studio 9baece30 from S-R 18e26bcb, platform c3b6d7651 from F 6b8c5367), "
        "under errata E1/E2: SDK selection 128 passed; Studio selection within the passing A-002 section 9 full suite (A2-K5 only); browser selection "
        "67 passed + 10 failures identical at base 00569aa; hardware 13/4/4, frozen-rerun 34, probe 1 passed (rv-ac22-browser set 2; set 1 void). No acceptance claimed.")
d = json.loads((sspec / "traceability.json").read_text())
for a in d["acceptance_cases"]:
    if a["id"] == "RV-AC22":
        a["status_20261129"] = note
        a["evidence"] = sorted(set(a["evidence"]) | {E + "rv-ac22-browser/"})
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["evidence"] = sorted(set(t["evidence"]) | {E + "rv-ac22-browser/"})
        t["status_20261129"] += "; RV-AC22 exact-pair browser clause run under E1/E2 (rv-ac22-browser, set 2 counts)"
d["baselines"]["assembled_pair_runtime_verification_20261129"] = ("final pair Studio 18e26bcb (S-R; records descendant 9baece30) + platform F 6b8c5367 "
    "(specs-only descendant c3b6d7651): A-002 section 9 items 1-4 pass and the RV-AC22 selections/browser specs ran under errata E1/E2; live Autoverse and Windows NOT_RUN")
(sspec / "traceability.json").write_text(json.dumps(d, indent=2, ensure_ascii=True) + "\n")
d = json.loads((pspec / "traceability.json").read_text())
for a in d["acceptance_cases"]:
    if a["id"] == "RV-AC22":
        a["status_note_20261129"] = note
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["status_note_20261129"] += " RV-AC22 exact-pair browser clause run under E1/E2 (Studio rv-ac22-browser; set 2 counts, set 1 void)."
(pspec / "traceability.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
print("RV-AC22 records updated")
