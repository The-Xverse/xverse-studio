#!/usr/bin/env python3
"""Apply the STV-T010 r2 platform record updates. Usage: records_platform.py <spec dir> <results.json>"""
import json
import sys
from pathlib import Path

spec = Path(sys.argv[1])
R = json.loads(Path(sys.argv[2]).read_text())
c8 = R["candidate"][:8]


def rep(path, old, new):
    s = path.read_text()
    assert s.count(old) == 1, (path, old[:80])
    path.write_text(s.replace(old, new))


rep(spec / "tasks.md",
    "**State:** IMPLEMENTED / PASS_TASK_LOCAL pending separate review (2026-11-29, successor r1: Studio `831282f8` with A-007, platform `1f3c4c75c`; A-002 §9 item 3 PASS; RV-T003 profile 72 passed; see validation.md). Superseded r0 state: IMPLEMENTED / BLOCKED.",
    f"**State:** IMPLEMENTED; verification task-local PASS pending closure of its review (2026-11-29). Review round 1 0/1/7: T10-01 resolved by A-002 erratum E1 (`601acd017`, pending user acceptance), under which the r1 A-002 §9 item-3 run (Studio `831282f8`, platform `1f3c4c75c`) passes; T10-02..08 repaired in successor r2 (Studio `{c8}`, platform `f00552dd3`). Superseded states: r0 IMPLEMENTED / BLOCKED; r1 PASS_TASK_LOCAL. See validation.md.")
rep(spec / "tasks.md", "STV-T010 is implemented (successor r1 verified; separate review pending);",
    "STV-T010 is implemented (task-local verification passed; review closure pending, successor r2);")

v = (spec / "validation.md").read_text().rstrip("\n")
v += f"""

## STV-T010 review round 1 and successor r2 (2026-11-29)

Review: Studio `evidence/studio/002-hardware-verification/reviews/stv-t010-review-round1.md` (0/1/7).

- **T10-01 (Major):** the r1 item-3 run did not meet §9's literal "no other pytest process on the host" (an external pytest overlapped 24 of 148 samples; none of this work's processes). **A-002 erratum E1** (`601acd017`) scopes the precondition to this work's processes and other acceptance runs. **Under E1, the r1 item-3 run passes (`check` exit 0; K1–K9 matched; nothing unmatched). E1 is pending explicit user acceptance with A-002.** The r1 entry above that says "PASS" is to be read with this qualification.
- **T10-02..T10-08:** repaired in successor r2. Studio `{c8}` (A-007 timestamp before the write; quarantine closes only registration-fault handles, reused/bound handles held; run reason token = registry reason; tests for the five `prepare_task` refusal records); platform `f00552dd3` (A-006 adapter row names `request_digest`; A-007 wording and addendum; allowlist SHA-256 `2c92ebd695459ea5483ad6b19af04728e7e9edfea704a967eddae893769f8866`, consistency ok); Studio records (001 cross-reference, STV-T010 state, per-result executed revisions, r1 errata).
- **r2 verification** (Studio `stv-t010-r2/`, clean `{c8}`, no process of this work running): A-007 node {R['node']}; `test_hardware_rerun.py` {R['rerun']}; owner + native execution tests {R['owner']}; ruff exit {R['ruff']}. No full suite: item 3 repeats after S-R on the final pair.

| Result | Studio | Platform |
| --- | --- | --- |
| A-002 items 1/2/4; SDK, Studio, browser selections; base browser classification; m55-apb3; hardware/frozen-rerun browser specs | `a0dcd109` | `db3f533fb` |
| A-002 item 3 (pass under E1); A-007 node 20/20 vs base 20/20; RV-T003 profile 72 | `831282f8` | `1f3c4c75c` |
| A-007 node ×5; rerun, owner, execution tests; ruff | `{c8}` | `{R['platform'][:9]}` |

**Remaining before RV-T006:** review closure of r2; A-002 S-R and its §9 repeat on the final pair; explicit user acceptance of A-002 (with E1)..A-007 and of the exact candidate.
"""
(spec / "validation.md").write_text(v + "\n")

rep(spec / "review.md",
    "| Studio STV-T009, rounds 1–2 | `b077a208..e88c6e4c`; repair r1 `14e56c4f` | 0/1/8, 0/0/4 | `xverse-studio:…/reviews/stv-t009-review-round{1,2}.md` |",
    "| Studio STV-T009, rounds 1–2 | `b077a208..e88c6e4c`; repair r1 `14e56c4f` | 0/1/8, 0/0/4 | `xverse-studio:…/reviews/stv-t009-review-round{1,2}.md` |\n"
    "| STV-T010, round 1 | Studio `65b37f90`, platform `6a61d7d27` (incl. `12d53f2fb`) | 0/1/7 | `xverse-studio:…/reviews/stv-t010-review-round1.md` |")
s = (spec / "review.md").read_text().rstrip("\n")
s += f"\n\nSTV-T010 round 1: T10-01 resolved by A-002 erratum E1 (`601acd017`, pending user acceptance); T10-02..08 repaired in successor r2 (Studio `{c8}`, platform `f00552dd3`). A review closure of r2 is required before RV-T006.\n"
(spec / "review.md").write_text(s)

p = spec / "traceability.json"
d = json.loads(p.read_text())
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["verification_status"] = "PASS_TASK_LOCAL_PENDING_REVIEW_CLOSURE"
        t["status_note_20261129"] = (
            f"Review round 1 0/1/7. T10-01 resolved by A-002 erratum E1 (601acd017, pending user acceptance): the r1 item-3 run "
            f"(Studio 831282f8, platform 1f3c4c75c) passes under E1. T10-02..08 repaired in r2 (Studio {c8}, platform f00552dd3); "
            f"r2 tests: A-007 node {R['node']}, rerun {R['rerun']}, owner/execution {R['owner']}. Selections ran on a0dcd109/db3f533fb. "
            "Review closure pending. Superseded: r0 BLOCKED, r1 PASS_TASK_LOCAL. No Windows.")
    if t["id"] == "RV-T006":
        t["status_note_20261129"] = ("Not started: waits for STV-T010 review closure, A-002 S-R and its section 9 repeat, and explicit user "
                                     "acceptance of A-002 (with erratum E1)..A-007 and the exact candidate.")
for a in d["acceptance_cases"]:
    if a["id"] == "RV-AC22":
        a["status_note_20261129"] = ("Partial: selections ran on Studio a0dcd109 / platform db3f533fb (SDK 128; Studio 128 + pre-existing A2-K5; "
                                     "browser 67, 10 pre-existing at base 00569aa); A-002 item 3 on 831282f8 passes under erratum E1 (pending "
                                     "user acceptance); exact-pair repeat after S-R; live Autoverse NOT_RUN; no Windows.")
p.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
print("platform records updated")
