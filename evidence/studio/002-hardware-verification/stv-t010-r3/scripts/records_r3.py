#!/usr/bin/env python3
"""Apply the STV-T010 r3 record updates. Usage: records_r3.py <studio root> <platform spec dir> <results.json>"""
import json
import sys
from pathlib import Path

studio, pspec = Path(sys.argv[1]), Path(sys.argv[2])
R = json.loads(Path(sys.argv[3]).read_text())
sspec = studio / "specs/002-hardware-verification-workbench"
E = "evidence/studio/002-hardware-verification/"


def rep(path, old, new):
    s = path.read_text()
    assert s.count(old) == 1, (path, old[:80])
    path.write_text(s.replace(old, new))


section = f"""

## STV-T010 successor r3 — amendment A-008, 2026-11-29

**Candidate:** Studio `ed78dd1fe04d748b6ff430100ee342dfc60c8f08` (A-008 applied to `tests/integration/test_renode_verilator_execution.py`, test only, in three commits: `9ca16354` retry; `a245886a` attempts as a JUnit testsuite property, because a testcase property is dropped under the default `xunit2` family; `ed78dd1f` every attempt recorded, including one that fails a non-gap assertion at once). Platform `a744e28e0` (A-008 `6993b6881`; FILE-072 gains owner STV-T010; allowlist SHA-256 `8a5ab62c16c392a6f5c1b47f3c47e05f61b21c736791ad51e056b74f7771e9fd`; consistency ok). Evidence: `{E}stv-t010-r3/` (supersedes `stv-t010-r2/`).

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

**Assessment:** A-008 removes the sampling-gap flake. Under external overload (load average about 35–48 on 32 CPUs), the provider's own 10 s startup budget and the owner test's wall-time bound can still fail. Those are product timing bounds, not sampling quality, and A-008 correctly does not retry them. At normal load everything passed. **Risk for the S-R item-3 repeat:** run it at moderate host load, and record the load as A-002 erratum E1 requires.

**Remaining before RV-T006:** one closure review over r2 and r3; A-002 S-R and its §9 repeat on the final pair; explicit user acceptance of A-002 (with E1)..A-008 and of the exact candidate.
"""

v = sspec / "validation.md"
v.write_text(v.read_text().rstrip("\n") + section + "\n")
p = pspec / "validation.md"
p.write_text(p.read_text().rstrip("\n") + section.replace(f"`{E}stv-t010-r3/`", "Studio `" + E + "stv-t010-r3/`")
             .replace("`stv-t010-r2/`", "Studio `stv-t010-r2/`") + "\n")

rep(sspec / "tasks.md", "(round 1 0/1/7 repaired in successor r2 `026f1f68`;",
    "(round 1 0/1/7 repaired in successor r2 `026f1f68`; A-008 in successor r3 `ed78dd1f`;")
rep(sspec / "tasks.md", "`" + E + "stv-t010-r2/`; r0 `stv-t010/` and r1 `stv-t010-r1/` superseded)",
    "`" + E + "stv-t010-r3/`; r0, r1 and r2 bundles superseded)")
rep(pspec / "tasks.md", "T10-02..08 repaired in successor r2 (Studio `026f1f68`, platform `f00552dd3`).",
    "T10-02..08 repaired in successor r2 (Studio `026f1f68`, platform `f00552dd3`); A-008 applied in successor r3 (Studio `ed78dd1f`, platform `a744e28e0`).")

d = json.loads((sspec / "traceability.json").read_text())
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["status_20261129"] += "; successor r3 ed78dd1f applies A-008 (native capture test retry on the sampling-gap bound only): " + R["short"]
        t["evidence"] = sorted(set(t["evidence"]) | {E + "stv-t010-r3/"})
for a in d["acceptance_cases"]:
    if a["id"] in ("RV-AC22", "RV-AC23"):
        a["evidence"] = sorted(set(a["evidence"]) | {E + "stv-t010-r3/"})
(sspec / "traceability.json").write_text(json.dumps(d, indent=2, ensure_ascii=True) + "\n")

d = json.loads((pspec / "traceability.json").read_text())
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["status_note_20261129"] += " Successor r3 (Studio ed78dd1f, platform a744e28e0) applies A-008: " + R["short"]
    if t["id"] == "RV-T006":
        t["status_note_20261129"] = t["status_note_20261129"].replace("A-002 (with erratum E1)..A-007", "A-002 (with erratum E1)..A-008")
(pspec / "traceability.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")

r = sspec / "review.md"
r.write_text(r.read_text().rstrip("\n") + "\n\nSuccessor r3 (Studio `ed78dd1f`, A-008) is covered by the same pending closure review as r2.\n")
r = pspec / "review.md"
r.write_text(r.read_text().rstrip("\n") + "\n\nSuccessor r3 (Studio `ed78dd1f`, platform `a744e28e0`, A-008) is included in the pending closure review over r2 and r3.\n")
print("r3 records updated")
