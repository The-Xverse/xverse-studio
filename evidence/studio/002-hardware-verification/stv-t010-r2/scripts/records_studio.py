#!/usr/bin/env python3
"""Apply the STV-T010 r2 Studio record updates. Usage: records_studio.py <studio root> <results.json>"""
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
R = json.loads(Path(sys.argv[2]).read_text())
spec = root / "specs/002-hardware-verification-workbench"
E = "evidence/studio/002-hardware-verification/"


def rep(path, old, new):
    s = path.read_text()
    assert s.count(old) == 1, (path, old[:80])
    path.write_text(s.replace(old, new))


# tasks.md (T10-07): implemented; verification pass task-local pending review closure; unchecked in both repos.
rep(spec / "tasks.md",
    "- [x] STV-T010 — implemented; successor r1 `831282f8` (A-007 test fix) verified: A-002 §9 item 3 PASS, required Linux/browser checks pass or are recorded pre-existing/NOT_RUN; task-local PASS pending the separate review of this candidate (2026-11-29; see validation.md and `evidence/studio/002-hardware-verification/stv-t010-r1/`; r0 `stv-t010/` superseded); formerly planned; owner: Review/QA owner; milestone: M2.",
    "- [ ] STV-T010 — implemented; verification task-local PASS pending closure of its review (round 1 0/1/7 repaired in successor r2 `" + R["candidate"][:8] + "`; A-002 §9 item 3 passed on r1 `831282f8` under A-002 erratum E1, pending user acceptance) (2026-11-29; see validation.md, `" + E + "stv-t010-r2/`; r0 `stv-t010/` and r1 `stv-t010-r1/` superseded); formerly planned; owner: Review/QA owner; milestone: M2.")
rep(spec / "tasks.md", "STV-T010 is implemented (successor r1, A-002 item 3 passed; separate review pending);",
    "STV-T010 is implemented with task-local verification passed and its review closure pending (successor r2);")

v = (spec / "validation.md").read_text().rstrip("\n")
v += f"""

## STV-T010 review round 1 and successor r2, 2026-11-29

**Review:** `{E}reviews/stv-t010-review-round1.md` (0/1/7), target Studio `65b37f90` / platform `6a61d7d27`.

**T10-01 (Major) — A-002 item-3 precondition.** The r1 item-3 run (Studio `831282f8`) did not meet A-002 §9's literal precondition "no other pytest process on the host": an external pytest (outside this work) overlapped 24 of 148 samples, none of this work's processes did. Platform **A-002 erratum E1** (`601acd017`) scopes the precondition to this work's processes and other acceptance runs and records foreign load with the run. **Under E1 the r1 item-3 run is a pass (`check` exit 0, K1–K9 matched, nothing unmatched); E1 is pending explicit user acceptance with A-002.** Without E1, the run would be "precondition not met; validity pending decision". The r1 records that said "PASS" without citing E1 are corrected by this entry.

**Successor r2** (Studio `{R['candidate']}`; platform `{R['platform']}`):

| Finding | Repair |
| --- | --- |
| T10-02 | A-007 test: the cancel timestamp is taken before the cancel-command write (Studio `026f1f68`; A-007 addendum, platform `f00552dd3`). |
| T10-03 | Quarantine keeps the refusal reason; maintenance closes only a `CHILD_REGISTRATION_FAILED` handle (this run's own child) after an observed exit; a reused/already-bound handle is `held-refused`, never observed, stopped or closed (no double close). |
| T10-04 | Run failure reason token = the registry's own reason (= owner refusal/fence reason); result code stays `RTL_SOURCE_CHANGED`; registry fault recorded as `RTL_OWNER_RECOVERY_REQUIRED`. New test for the five `prepare_task` refusal records. |
| T10-05 | A-006 adapter.py row names `request_digest` (platform `f00552dd3`, allowlist SHA-256 `2c92ebd6…8866`). |
| T10-06 | 001 cross-reference updated additively (A-007; node classification). |
| T10-07 | STV-T010 unchecked in both repositories: implemented, task-local verification passed, review closure pending. Executed revisions are stated per result below. |
| T10-08 | A-007 wording (separate index commit); r1 README errata (load1 median 5.09, not 5.2; no a3 import-identity witness in r1) recorded in `stv-t010-r1/SUPERSEDED.md`; `12d53f2fb` was checked by review round 1. |

**r2 verification** (`{E}stv-t010-r2/`, clean checkout `{R['candidate'][:8]}`, waited until no process of this work ran):
A-007 node {R['node']}; `test_hardware_rerun.py` {R['rerun']}; `test_renode_verilator_owner.py` + `test_renode_verilator_execution.py` {R['owner']}; ruff exit {R['ruff']}. No full suite (A-002 item 3 repeats after S-R on the final pair).

**Executed revisions per result:**

| Result | Studio | Platform |
| --- | --- | --- |
| A-002 items 1/2/4; SDK, Studio and browser Linux selections; base browser classification; m55-apb3 56; hardware/frozen-rerun browser specs | `a0dcd109` | `db3f533fb` |
| A-002 item 3 (pass under E1); A-007 node 20/20 vs base 20/20; RV-T003 profile 72 | `831282f8` | `1f3c4c75c` |
| A-007 node ×5; rerun, owner and execution tests; ruff | `{R['candidate'][:8]}` | `{R['platform'][:9]}` |

Differences between these Studio revisions outside `evidence/` and `specs/` are only the A-007 test file and the r2 repairs (`owner.py`, `execution.py`, `test_hardware_rerun.py`, A-007 test); none of the carried commands selects them except where re-run here. RV-AC22 "at the exact pair" is satisfied only after S-R re-executes item 3 on the final pair.

**Remaining before RV-T006:** closure of STV-T010 review (re-review of r2); A-002 S-R and its §9 repeat; explicit user acceptance of A-002 (with erratum E1)..A-007 and of the exact candidate.
"""
(spec / "validation.md").write_text(v + "\n")

r = (spec / "review.md").read_text()
rep(spec / "review.md", "| STV-T009, round 2 | repair r1 `1825436b..14e56c4f` | 0/0/4 | `…/reviews/stv-t009-review-round2.md` |",
    "| STV-T009, round 2 | repair r1 `1825436b..14e56c4f` | 0/0/4 | `…/reviews/stv-t009-review-round2.md` |\n"
    "| STV-T010, round 1 | `65b37f90` (STV-T009 r2, `a0dcd109`, A-007 `831282f8`, STV-T010 r0/r1 evidence and records; platform `6a61d7d27`, `12d53f2fb`) | 0/1/7 | `…/reviews/stv-t010-review-round1.md` |")
rep(spec / "review.md", "## Open review obligation\n",
    "STV-T010 round 1: T10-01 (Major) resolved by A-002 erratum E1 (platform `601acd017`, pending user acceptance); T10-02..T10-08 repaired in successor r2 (see validation.md). The Autoverse investigation that A-007 relies on is retained as `…/reviews/autoverse-cancel-regression-investigation.md`.\n\n## Open review obligation\n")
rep(spec / "review.md", "The STV-T010 candidate has not had a separate read-only review. That review must cover STV-T009 repair r2, the `a0dcd109` cleanup, the A-007 test edit `831282f8` and the STV-T010 evidence (`stv-t010/`, `stv-t010-r1/`) and records before RV-T006 presents the final candidate.",
    "STV-T010 review round 1 is recorded; its repairs (successor r2: Studio `" + R["candidate"][:8] + "`, platform `f00552dd3`, evidence `stv-t010-r2/`) need a review closure before RV-T006 presents the final candidate.")

p = spec / "traceability.json"
d = json.loads(p.read_text())
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["status_20261129"] = ("implemented; verification task-local PASS pending review closure (round 1 0/1/7 repaired in r2 "
                                + R["candidate"][:8] + "); A-002 item 3 passed on 831282f8 under A-002 erratum E1 (pending user acceptance)")
        t["evidence"] = sorted(set(t["evidence"]) | {E + "stv-t010-r2/"})
d["validation_scope"]["runtime_tests_20261129"] = ("A-002 item 3 on 831282f8: check exit 0, pass under A-002 erratum E1 (external pytest 24/148 samples; "
    "none of this work); r2 " + R["candidate"][:8] + ": A-007 node " + R["node"] + ", rerun " + R["rerun"] + ", owner/execution " + R["owner"]
    + "; selections ran on a0dcd109/db3f533fb; see validation.md")
d["baselines"]["assembled_pair_runtime_verification_20261129"] = ("partial: checks executed on three Studio revisions (a0dcd109, 831282f8, "
    + R["candidate"][:8] + ") as listed in validation.md; S-R not performed; item 3 to be repeated on the final pair")
for a in d["acceptance_cases"]:
    if a["id"] == "RV-AC22":
        a["status_20261129"] = ("PARTIAL: selections ran on Studio a0dcd109/platform db3f533fb (SDK 128; Studio 128 + pre-existing A2-K5; browser 67 + 10 pre-existing at base 00569aa); "
                                "A-002 item 3 on 831282f8 passes under A-002 erratum E1 (pending user acceptance); live Autoverse NOT_RUN; no Windows; exact-pair repeat after S-R.")
    if a["id"] in ("RV-AC22", "RV-AC23"):
        a["evidence"] = sorted(set(a["evidence"]) | {E + "stv-t010-r2/"})
p.write_text(json.dumps(d, indent=2, ensure_ascii=True) + "\n")

# 001 cross-reference (T10-06), additive.
t001 = root / "specs/001-industry-agnostic-studio/tasks.md"
s = t001.read_text().rstrip("\n")
s += """

Additive feature 002 cross-reference update (2026-11-29, STV-T010 r2): besides A-002, platform amendment
A-007 (pending user acceptance) edits the existing 001 test
`tests/contract/test_autoverse_platform_mode.py` (timing only: 60 s phase-entry wait, 10 s bound from the
cancel-command write, bounded wait loop; assertions on release and ownership unchanged). The platform
investigation classifies its former failure as a pre-existing, host-sensitive flake that reproduces at
Studio base `00569aa`. No 001 task ID, status, count, acceptance case or Windows hold is changed.
"""
t001.write_text(s + "\n")
p = root / "specs/001-industry-agnostic-studio/traceability.json"
d = json.loads(p.read_text())
x = d["implementation_record"]["additive_feature_002_cross_reference"]
x["existing_001_tests_edited_by_002"] = ("A-002 (A2-E1..E6) and A-007 (tests/contract/test_autoverse_platform_mode.py, timing only); "
                                         "both pending user acceptance")
x["observed_pre_existing_001_failures"] = ("STV-T010 browser selection: frozen-input-inspection new run/back/superseded and recorded-comparison "
    "deliberate focus/bounded paging fail identically at Studio base 00569aa; full suite K1-K9 (A-002); "
    "test_autoverse_platform_mode cancellation node: pre-existing host-sensitive flake reproducing at base 00569aa (platform investigation), "
    "made robust by A-007")
x["updated"] = "2026-11-29 (STV-T010 r2, review T10-06)"
p.write_text(json.dumps(d, indent=2) + "\n")
print("studio records updated")
