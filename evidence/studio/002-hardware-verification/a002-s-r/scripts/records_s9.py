#!/usr/bin/env python3
"""Record the A-002 section 9 repeat after S-R. Usage: records_s9.py <studio root> <platform spec dir>"""
import json, sys
from pathlib import Path
studio, pspec = Path(sys.argv[1]), Path(sys.argv[2])
sspec = studio / "specs/002-hardware-verification-workbench"
E = "evidence/studio/002-hardware-verification/"
F = "6b8c536715af8a978615fcfba9638855fc137e21"

def rep(path, old, new):
    s = path.read_text(); assert s.count(old) == 1, (path, old[:80]); path.write_text(s.replace(old, new))

SECTION = f"""

## A-002 §9 repeat after S-R on the final pair (errata E1 and E2), 2026-11-29

**Pair:** Studio `18e26bcb` (S-R) with platform F = `{F}`. The installed SDK commit is F. Evidence: `{{ev}}a002-s-r/`.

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
- **Not re-run on this exact pair:** the browser selections and the hardware browser specs. They last ran on `a0dcd109`/`db3f533fb`; no frontend or browser-test source changed since. Their RV-AC22 exact-pair clause is NOT_RUN. Fresh HTTPS-only installation is NOT_RUN until F is published.
- **Redaction:** the full-suite JUnit reports carry existing tests' testsuite properties with ephemeral test-process PIDs. They are redacted in `a002-s-r/`. The hash-locked `stv-t010/` and `stv-t010-r1/` reports still contain three each; this is disclosed, not rewritten.

**Remaining before RV-T006:** a review closure of r4 and of the S-R/§9 evidence; explicit user acceptance of A-002 (with E1 and E2) through A-008, and of the exact pair (Studio candidate on `feature/002-hardware-verification-workbench`, platform F or a specs-only descendant).
"""
for path, ev in ((sspec / "validation.md", E), (pspec / "validation.md", "Studio " + E)):
    path.write_text(path.read_text().rstrip("\n") + SECTION.replace("{ev}", ev) + "\n")

rep(sspec / "tasks.md", "the A-002 S-R §9 repeat under E1/E2 follows);",
    "A-002 S-R re-pin to F `6b8c5367` done in `18e26bcb`, and its §9 repeat passed under E1/E2 (item-3 run 2; run 1 void));")
rep(pspec / "tasks.md", "A-002 S-R §9 repeat under E1/E2 follows);",
    "A-002 S-R re-pin to F `6b8c5367` (Studio `18e26bcb`) done, and its §9 repeat passed under E1/E2 (item-3 run 2; run 1 void));")

d = json.loads((sspec / "traceability.json").read_text())
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["status_20261129"] += ("; A-002 S-R re-pin to F 6b8c5367 (Studio 18e26bcb) and section 9 repeat on the final pair passed under errata E1/E2 "
                                 "(item 3 run 2: check exit 0, K1-K9 matched, 2265 testcases, skip set 16; run 1 void at load1 9.81)")
        t["evidence"] = sorted(set(t["evidence"]) | {E + "a002-s-r/"})
d["baselines"]["assembled_pair_runtime_verification_20261129"] = ("final pair Studio 18e26bcb (S-R) + platform F 6b8c536715af8a978615fcfba9638855fc137e21: "
    "A-002 section 9 items 1-4 pass under errata E1/E2 (item 3 run 2; run 1 void); browser selections last ran on a0dcd109/db3f533fb (exact-pair NOT_RUN)")
d["validation_scope"]["runtime_tests_20261129"] += "; final pair 18e26bcb + F: A-002 section 9 items 1-4 pass under E1/E2 (a002-s-r)"
for a in d["acceptance_cases"]:
    if a["id"] in ("RV-AC22", "RV-AC23"):
        a["evidence"] = sorted(set(a["evidence"]) | {E + "a002-s-r/"})
    if a["id"] == "RV-AC22":
        a["status_20261129"] = ("PARTIAL: on the final pair (Studio 18e26bcb, platform F) the A-002 section 9 full suite passes under errata E1/E2 "
            "(K1-K9 only); SDK/Studio/browser selections last ran on a0dcd109/db3f533fb (SDK 128; Studio 128 + A2-K5; browser 67 + 10 pre-existing at base 00569aa); "
            "browser exact-pair NOT_RUN; live Autoverse NOT_RUN; no Windows.")
(sspec / "traceability.json").write_text(json.dumps(d, indent=2, ensure_ascii=True) + "\n")

d = json.loads((pspec / "traceability.json").read_text())
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["status_note_20261129"] += (" A-002 S-R: F = 6b8c536715af8a978615fcfba9638855fc137e21 (Studio 18e26bcb); section 9 repeat on the final pair "
                                      "passed under E1/E2 (item 3 run 2 counts: check exit 0, K1-K9 matched, 2265 testcases; run 1 void).")
    if t["id"] == "RV-T001":
        t["status_note_20261129"] = (t.get("status_note_20261129") or "") + (" 2026-11-29: S-R re-pin to F = 6b8c536715af8a978615fcfba9638855fc137e21 "
                                     "performed (A-002, Studio 18e26bcb); task-local PASS retained.")
    if t["id"] == "RV-T006":
        t["status_note_20261129"] = ("Not started: waits for review closure of STV-T010 r4 and the S-R/section 9 evidence, and explicit user acceptance of "
            "A-002 (with E1, E2)..A-008 and the exact pair (Studio on feature/002 from 18e26bcb; platform F 6b8c5367 or a specs-only descendant).")
for a in d["acceptance_cases"]:
    if a["id"] == "RV-AC22":
        a["status_note_20261129"] = ("Partial: final pair (Studio 18e26bcb, platform F): A-002 section 9 full suite passes under errata E1/E2; "
            "selections last ran on a0dcd109/db3f533fb; browser exact-pair NOT_RUN; live Autoverse NOT_RUN; no Windows.")
(pspec / "traceability.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
print("section 9 records updated")
