#!/usr/bin/env python3
"""STV-T010 r5 records: RV-AC22 restatement with the fresh base classification.

Usage: records_r5.py <studio root> <platform spec dir> <comparison.json>
"""
import json
import sys
from pathlib import Path

studio, pspec = Path(sys.argv[1]), Path(sys.argv[2])
C = json.loads(Path(sys.argv[3]).read_text())
sspec = studio / "specs/002-hardware-verification-workbench"
E = "evidence/studio/002-hardware-verification/"
TITLES = ("`frozen-input-inspection.spec.ts` \"new run\", \"back\", \"superseded\" at 1024 and 1440 (6); "
          "`recorded-comparison.spec.ts` \"held real report preserves deliberate focus\" and \"bounded paging, empty and "
          "unavailable transport fixtures\" at 1024 and 1440 (4, comparison suite)")
same = C["sameFailedSet"]
outcome = ("**identical** to the 10 failures on the exact pair (compared by test title and project; `diff` empty)" if same else
           f"**different** from the exact pair: only on base {C['onlyBase']}; only on the exact pair {C['onlyCandidate']}")

SECTION = f"""

## STV-T010 closure review round 3 and successor r5 — RV-AC22 restated, 2026-11-29

**Review:** `{{ev}}reviews/stv-t010-review-round3.md` (0/1/5; all round-2 findings resolved).

**T10R3-01 (Major) — fresh base classification.** The earlier base run (`stv-t010/commands/e1-base-browser/`) had a disclosed limitation that later records dropped. It used the candidate `.venv` (SDK `ba3439a7`), and its children started with `-I` imported the candidate's editable install. That limitation is restored here.

A fresh base run now replaces it as the classification basis (`{{ev}}rv-ac22-base/`):
- **Base:** a separate detached worktree of Studio `00569aa`, removed afterwards.
- **Its own environment:** `uv sync --frozen --offline` from its own `uv.lock` (installed SDK `7e6f91e3`, the base pin), `npm ci --offline` from its own `package-lock.json`, and its own `npm run build`. Nothing was fetched beyond the existing caches.
- **Command:** the same six-file selection command, on a reference launcher run from the base `.venv` with `-I`.
- **Gate:** A-002 E1/E2/E2a, with a `HOST-RESERVED` marker.

Result: **{C['passed']} passed, {C['failed']} failed**; the failed set is {outcome}.

**RV-AC22 status (both repositories):** PARTIAL.
- Live Autoverse and Windows: NOT_RUN.
- **Residuals pending the user's explicit disposition at RV-T006:**
  - the 10 browser failures on the exact pair: {TITLES}. They are classified as pre-existing at Studio base `00569aa` by the fresh base run above. **No rule pre-accepts them.** RV-AC22 asks affected comparison suites to remain passing.
  - A2-K5 (with K1–K9 under A-002).
- **Substitution:** the 81-selector Studio Linux selection was not run as its own command on the exact pair. It is covered by the passing A-002 §9 full suite: 129 mapped testcases, 128 passed, 1 failed = A2-K5, none missing.
- **The acceptance request** is drafted in `specs/002-hardware-verification-workbench/acceptance-request.md`. No acceptance is claimed.

**Other r5 repairs:**
- T10R3-02/03: A-002 erratum note E2a (platform `5f005e01d`) covers the browser sets, the check scope, caps, waits and verdict fields as implemented.
- T10R3-04: A-008 wording erratum "bounds the flake only at low load (load1 2–4 observed); at load1 ≥ 8 it does not", applied in these records.
- T10R3-05: per-task entries and review rows updated; forward note on the superseded NOT_RUN line.
- T10R3-06: the r0/r1 disclosure now names three PIDs and two process create times each. The new bundle records the base import identity, installed SDK and git states inside itself.
"""
for path, ev in ((sspec / "validation.md", E), (pspec / "validation.md", "Studio " + E)):
    path.write_text(path.read_text().rstrip("\n") + SECTION.replace("{ev}", ev) + "\n")

note = ("PARTIAL: live Autoverse and Windows NOT_RUN; residuals pending the user's explicit disposition at RV-T006 (no rule pre-accepts them): "
        "10 browser failures on the exact pair (frozen-input-inspection new run/back/superseded x2; recorded-comparison deliberate focus/bounded paging x2 "
        f"in the comparison suite), {'identical to' if same else 'compared with'} a fresh base 00569aa run with its own environment (rv-ac22-base: "
        f"{C['passed']} passed, {C['failed']} failed); A2-K5 with K1-K9. The 81 Studio selectors are covered by the passing section 9 full suite "
        "(128 passed + A2-K5). SDK selection 128 passed; hardware 13/4/4, frozen-rerun 34, probe 1 passed. No acceptance claimed.")
d = json.loads((sspec / "traceability.json").read_text())
for a in d["acceptance_cases"]:
    if a["id"] == "RV-AC22":
        a["status_20261129"] = note
        a["evidence"] = sorted(set(a["evidence"]) | {E + "rv-ac22-base/"})
for t in d["tasks"]:
    if t["id"] == "STV-T010":
        t["evidence"] = sorted(set(t["evidence"]) | {E + "rv-ac22-base/"})
(sspec / "traceability.json").write_text(json.dumps(d, indent=2, ensure_ascii=True) + "\n")
d = json.loads((pspec / "traceability.json").read_text())
for a in d["acceptance_cases"]:
    if a["id"] == "RV-AC22":
        a["status_note_20261129"] = note
for t in d["tasks"]:
    if t["id"] == "RV-T006":
        t["status_note_20261129"] = ("Not started: waits for the narrow re-check of STV-T010 r5 (rv-ac22-base, records) after review rounds 1-3, "
            "and the user's explicit decisions listed in Studio specs/002-hardware-verification-workbench/acceptance-request.md (A-002 with E1, E2, E2a; "
            "A-003..A-008; residuals incl. the 10 browser failures and K1-K9; NOT_RUN items; the exact pair Studio 18e26bcb descendant + platform F "
            "6b8c5367 specs-only descendant).")
(pspec / "traceability.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")

# The browser bundle README is hash-locked; its restatement is recorded here and in the base bundle.
print("r5 records updated; sameFailedSet =", same)
