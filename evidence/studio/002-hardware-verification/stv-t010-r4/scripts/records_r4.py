#!/usr/bin/env python3
"""STV-T010 r4 record updates. Usage: records_r4.py <studio root> <platform spec dir>"""
import json, sys
from pathlib import Path
studio, pspec = Path(sys.argv[1]), Path(sys.argv[2])
sspec = studio / "specs/002-hardware-verification-workbench"
E = "evidence/studio/002-hardware-verification/"

def rep(path, old, new):
    s = path.read_text(); assert s.count(old) == 1, (path, old[:80]); path.write_text(s.replace(old, new))

SECTION = """

## STV-T010 closure review round 2 and successor r4, 2026-11-29

**Review:** `{ev}reviews/stv-t010-review-round2.md` (0/1/3), over r2 and r3. All round-1 findings are confirmed resolved (T10-01 pending acceptance of E1).

- **T10R2-01 (Major) — disclosure.** The aborted r3 run on Studio `9ca16354` (platform `a744e28e0`, load1 11–15, external pytest present) was not merely "partial". In runs n2 and n3, `poll-and-irq` of the A-008 node missed 10 ms on all three attempts and **the test failed**. Recount over all retained r3 attempts (gap-evaluated only; attempts that failed another assertion were unrecorded before `ed78dd1f`): **load1 ≥ 8: 17 of 33 attempts missed**; in the aborted run **2 of 6 variant executions exhausted all three attempts**; **load1 2–4: 0 of 12 missed**. **The r3 statement "A-008 removes the sampling-gap flake" is withdrawn.** A-008 bounds the flake only at moderate load. The r3 "moderate host load" advice is replaced by **A-002 erratum E2** (platform `a4374839a`, corrected `34eaab0bf`; pending user acceptance with A-002 and E1). E2 lets item 3 (and the STV-T010 owner/native set) start only when load1 and load5 are both ≤ 6.0 and no process of this work's other worktrees runs. A host reservation marker is present during the run. Load is sampled every 10 s into a retained, hashed log. A run with any load1 sample > 8.0 is void (retained, repeated). Otherwise every failure counts.
- **T10R2-02 — corrections.** In the `a245886a` set run `o`, the owner startup-budget test failed on `childState` (None), not on its wall-time bound. The wall-time bound failed only in the isolated reruns (`o2-1` 17.1 s, `o2-2` 9.99 s, each against 9.5 s; "12 s" was the testcase duration). The native failure cause "`RTL_STARTUP_TIMEOUT`" is **unconfirmed** (reason codes not retained). Repair: Studio `81a03184` makes the A-008 failed-attempt record carry `state`, `stopReason` and `reasonCodes` (test only). A probe bound to clean `81a03184` records them.
- **T10R2-03:** top status lines and project-level traceability notes now name r3/r4 and the `ed78dd1f` + `a744e28e0` results.
- **T10R2-04 — errata.** The A-008 test edit (`9ca16354`, 10:21:57Z) preceded its allowlist row (`a744e28e0`, 10:22:16Z) by 19 s. No run happened in between. History is not rewritten. The r3 probes were not bound to a git state; the r4 probe is.

Evidence: `{ev}stv-t010-r4/` (supersedes `stv-t010-r3/`, see its `SUPERSEDED.md`).

**Executed revisions (cumulative):** selections and browser on `a0dcd109`/`db3f533fb`; item 3 (pass under E1) on `831282f8`/`1f3c4c75c`; r2 tests on `026f1f68`/`f00552dd3`; A-008 node 5/5 and owner/native 54 on `ed78dd1f`/`a744e28e0`; r4 probe on `81a03184`. **Next:** the A-002 S-R re-pin to the final platform commit, then the §9 repeat under E1 and E2 on the final pair.
"""

for path, ev in ((sspec / "validation.md", E), (pspec / "validation.md", "Studio " + E)):
    path.write_text(path.read_text().rstrip("\n") + SECTION.format(ev=ev) + "\n")

rep(sspec / "tasks.md", "STV-T010 is implemented with task-local verification passed and its review closure pending (successor r2);",
    "STV-T010 is implemented with task-local verification passed and its review closure pending (successors r2–r4; A-008 in r3; round-2 repairs in r4; the A-002 S-R §9 repeat under E1/E2 follows);")
rep(pspec / "tasks.md", "STV-T010 is implemented (task-local verification passed; review closure pending, successor r2);",
    "STV-T010 is implemented (task-local verification passed; review closure pending; successors r2–r4, A-008 in r3, round-2 repairs in r4; A-002 S-R §9 repeat under E1/E2 follows);")
rep(sspec / "tasks.md", "A-008 in successor r3 `ed78dd1f`;", "A-008 in successor r3 `ed78dd1f`; review round 2 (0/1/3) repaired in r4 `81a03184`;")
rep(sspec / "tasks.md", "`" + E + "stv-t010-r3/`; r0, r1 and r2 bundles superseded)", "`" + E + "stv-t010-r4/`; r0–r3 bundles superseded)")
rep(pspec / "tasks.md", "A-008 applied in successor r3 (Studio `ed78dd1f`, platform `a744e28e0`).",
    "A-008 applied in successor r3 (Studio `ed78dd1f`, platform `a744e28e0`); review round 2 (0/1/3) repaired in r4 (Studio `81a03184`; A-002 erratum E2 `a4374839a`/`34eaab0bf`).")

d = json.loads((sspec / "traceability.json").read_text())
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["status_20261129"] = ("implemented; verification task-local PASS pending review closure. Round 1 (0/1/7) repaired in r2 026f1f68; "
            "A-008 in r3 ed78dd1f (node 5/5 and owner/native 54 at load1 2-4; at load1 >= 8, 17 of 33 attempts missed and the node "
            "failed in 2 of 6 variant executions of the aborted 9ca16354 run; A-008 bounds the flake only at moderate load); round 2 "
            "(0/1/3) repaired in r4 81a03184. A-002 item 3 passed on 831282f8 under erratum E1; the S-R repeat runs under E1 and the "
            "numeric load gate E2 (both pending user acceptance)")
        t["evidence"] = sorted(set(t["evidence"]) | {E + "stv-t010-r4/"})
d["validation_scope"]["runtime_tests_20261129"] = ("A-002 item 3 on 831282f8: pass under erratum E1; r2 026f1f68: A-007 node 5/5, rerun 24, "
    "owner/native 53 + 1 sampling-gap miss (superseded); r3 ed78dd1f: A-008 node 5/5 and owner/native 54 passed at load1 2-4 "
    "(earlier a245886a/9ca16354 runs at load1 8-48 retained, with node failures in the aborted run); r4 81a03184: bound probe; "
    "selections ran on a0dcd109/db3f533fb; see validation.md")
d["baselines"]["assembled_pair_runtime_verification_20261129"] = ("partial: checks executed on five Studio revisions (a0dcd109, 831282f8, "
    "026f1f68, ed78dd1f, 81a03184) as listed in validation.md; the S-R re-pin and the section 9 repeat on the final pair under E1/E2 follow")
for a in d["acceptance_cases"]:
    if a["id"] in ("RV-AC22", "RV-AC23"):
        a["evidence"] = sorted(set(a["evidence"]) | {E + "stv-t010-r4/"})
(sspec / "traceability.json").write_text(json.dumps(d, indent=2, ensure_ascii=True) + "\n")

d = json.loads((pspec / "traceability.json").read_text())
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["status_note_20261129"] = ("Review round 1 0/1/7 (T10-01 resolved by A-002 erratum E1; T10-02..08 repaired in r2 Studio 026f1f68). "
            "A-008 in r3 (Studio ed78dd1f, platform a744e28e0): node 5/5 and owner/native 54 at load1 2-4; A-008 bounds the sampling-gap "
            "flake only at moderate load (load1 >= 8: 17 of 33 attempts missed; the aborted 9ca16354 run failed the node in 2 of 6 variant "
            "executions). Round 2 0/1/3 repaired in r4 (Studio 81a03184; erratum E2 a4374839a/34eaab0bf numeric load gate). Item 3 passed "
            "on 831282f8 under E1; S-R repeat under E1+E2 follows. Review closure pending. No Windows.")
    if t["id"] == "RV-T006":
        t["status_note_20261129"] = ("Not started: waits for STV-T010 review closure, the A-002 S-R re-pin and its section 9 repeat under "
            "errata E1/E2, and explicit user acceptance of A-002 (with E1, E2)..A-008 and the exact candidate.")
(pspec / "traceability.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")

for path in (sspec / "review.md",):
    rep(path, "| STV-T010, round 1 | ", "| STV-T010, round 2 (closure of r2/r3) | Studio `65b37f90..7bcc0650`, platform `6a61d7d27..f84d51767` | 0/1/3 | `…/reviews/stv-t010-review-round2.md` |\n| STV-T010, round 1 | ")
    path.write_text(path.read_text().rstrip("\n") + "\n\nSTV-T010 round 2: T10R2-01..04 addressed in successor r4 (Studio `81a03184`, evidence `stv-t010-r4/`; A-002 erratum E2). A review closure of r4 is still required.\n")
rep(pspec / "review.md", "| STV-T010, round 1 | ", "| STV-T010, round 2 (closure of r2/r3) | Studio `65b37f90..7bcc0650`, platform `6a61d7d27..f84d51767` | 0/1/3 | `xverse-studio:…/reviews/stv-t010-review-round2.md` |\n| STV-T010, round 1 | ")
p = pspec / "review.md"
p.write_text(p.read_text().rstrip("\n") + "\n\nSTV-T010 round 2 (0/1/3): addressed in successor r4 (Studio `81a03184`; A-002 erratum E2 `a4374839a`/`34eaab0bf`). A review closure of r4 is still required.\n")

a8 = pspec / "egm/amendments/A-008.md"
a8.write_text(a8.read_text().rstrip("\n") + "\n\n**Erratum (2026-11-29, STV-T010 review T10R2-04):** the Studio test edit `9ca16354` (10:21:57Z) was committed 19 s before this row was applied to the indexes (`a744e28e0`, 10:22:16Z). No run happened in between. History is not rewritten. **Scope note (T10R2-01):** A-008 bounds the sampling-gap flake only at moderate load (load1 ≥ 8: 17 of 33 gap-evaluated attempts missed); the §9 run is therefore gated by A-002 erratum E2.\n")
print("r4 records updated")
