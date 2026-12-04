"""Recompute the evidence gates and report the exact counted outcomes before bundle assembly."""
import argparse
import collections
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET


def record(path):
    return path.read_text().strip()


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def audit(out, kit):
    expected = dict(line.split("=", 1) for line in (kit / "candidate.env").read_text().splitlines())
    problems = []
    summary = {}

    def check(condition, message):
        if not condition:
            problems.append(message)

    for name in ("sanitize-self-test", "reservation-check", "quiet-before", "uv-lock-check", "typecheck",
                 "build", "candidate-after", "quiet-after"):
        check(record(out / f"{name}.exit") == "0", f"{name} did not exit zero")
    for side, label in (("STUDIO_CAND", "Studio"), ("PLATFORM_CAND", "Platform DX")):
        for phase in ("before", "after"):
            identity = (out / f"candidate-{phase}.txt").read_text()
            expected_line = f"{label} HEAD: {expected[side]}\ncandidate: {expected[side]}\nstatus: \n"
            check(expected_line in identity, f"{label} candidate identity or clean status disagrees {phase}")
    check("run exit status: 0" in record(out / "marker-after-exit.txt"), "wrapper exit status was nonzero")
    check("host reservation marker present: no" in record(out / "marker-after-exit.txt"), "reservation remains")
    for phase in ("before", "after"):
        for line in (out / f"runtime-dirs-{phase}.txt").read_text().splitlines():
            check(line.endswith("=0"), f"{phase} runtime accounting: {line}")

    gates = {}
    for line in (out / "gate-log.txt").read_text().splitlines():
        stamp, part, outcome, load1, load5, quiet = line.split()
        gates[part] = (stamp, outcome, float(load1.split("=")[1]), float(load5.split("=")[1]), quiet)
    samples = []
    for line in (out / "host-samples.log").read_text().splitlines():
        match = re.fullmatch(r"(\S+) load=(\S+) (\S+) (\S+) reserved=[01] foreign=\d+ procs=(\S+) external=(\S+) busy=([01])", line)
        if match is None:
            problems.append("host sampler contains an unparsable record")
            continue
        stamp, load, _, _, foreign, external, busy = match.groups()
        samples.append((timestamp(stamp), float(load), foreign, external, int(busy)))
    for left, right in zip(samples, samples[1:]):
        check(timedelta(0) < right[0] - left[0] <= timedelta(seconds=12), f"sampler gap after {left[0]}")

    outcomes = json.loads((out / "results.json").read_text())
    summary["hostSamples"] = outcomes["hostSamples"]
    parts = outcomes["parts"]
    caps = {"pa": 9, "studio": 6, "platform": 3, "e2e": 3, "live": 3, "live-vscode": 3}
    check(set(record(out / "parts-selected.txt").split()) == set(caps), "not all required parts were selected")
    report = summary.setdefault("parts", {})
    for part, cap in caps.items():
        data = parts[part]
        attempts = data["attempts"]
        check(0 < len(attempts) <= cap, f"{part}: attempt count {len(attempts)} outside 1..{cap}")
        ordered = sorted(attempts, key=lambda a: int(a.rsplit("-", 1)[1]))
        candidate_track = []
        rejected = 0
        for key in ordered:
            attempt = attempts[key]
            if attempt["verdict"] == "gate-timeout":
                problems.append(f"{part}/{key}: load gate timed out")
                continue
            gate = attempt["gate"]
            gate_label = f"{part}-{key.rsplit('-', 1)[1]}"
            _, state, load1, load5, quiet = gates[gate_label]
            check(state == "start" and load1 <= 6.0 and load5 <= 6.0 and quiet == "quiet=1",
                  f"{gate_label}: invalid start gate")
            end = timestamp(gate["end"]) + timedelta(seconds=10)
            window = [row for row in samples if timestamp(gate["start"]) <= row[0] <= end]
            above = sum(load > 8.0 for _, load, _, _, _ in window)
            busy = sum(row[4] for row in window)
            foreign_counts, external_counts = collections.Counter(), collections.Counter()
            for _, _, foreign, external, _ in window:
                for listing, counter in ((foreign, foreign_counts), (external, external_counts)):
                    if listing != "-":
                        counter.update(word.rsplit(":", 1)[0] for word in listing.split(","))
            verdict = "void" if not window or above else "invalid" if busy else "valid"
            want = {"verdict": verdict, "windowEnd": end, "samples": len(window), "busySamples": busy,
                    "samplesAbove8": above, "load1Max": max((row[1] for row in window), default=None),
                    "foreignProcessSamples": dict(foreign_counts), "externalProcessSamples": dict(external_counts)}
            for field, value in want.items():
                stored = timestamp(gate[field]) if field == "windowEnd" else gate[field]
                check(stored == value, f"{part}/{key}: inconsistent gate field {field}")
            check(record(out / part / key / "verdict.txt") == verdict == attempt["verdict"],
                  f"{part}/{key}: verdict disagrees")
            check(record(out / part / key / "tests-ended.txt") == gate["end"], f"{part}/{key}: test-end disagrees")
            if verdict != "valid":
                rejected += 1
            candidate_track.append([key, verdict, attempt["exit"]])
        report[part] = {"attempts": candidate_track, "counted": data["counted"]}
        if part == "pa":
            check(data["consecutiveValid"] == "3" and len(ordered) >= 3, "PA needs three consecutive valid successes")
            last = [attempts[key] for key in ordered[-3:]]
            check(all(a["verdict"] == "valid" and a["exit"] == "0" and a["junit"]["totals"] ==
                      {"passed": 8, "tests": 8, "failed": 0, "skipped": 0} for a in last), "PA totals or validity disagree")
            check(rejected < 6, "PA exceeded its reject cap")
            reports = [(out / "pa" / key / "pytest.log").read_text() for key in ordered[-3:]]
            pa = [[line.strip() for line in log.splitlines() if "PA-RESULT" in line] for log in reports]
            check(bool(pa[0]) and all(current == pa[0] for current in pa), "PA measurements differ or are absent")
            report[part]["pause"] = pa[0]
            continue
        counted = data["counted"]
        valid = [item[0] for item in candidate_track if item[1] == "valid"]
        check(bool(valid) and valid[0] == counted and len(valid) == 1, f"{part}: first valid attempt was not counted")
        if counted not in attempts:
            continue
        row = attempts[counted]
        report[part]["result"] = {key: value for key, value in row.items() if key != "gate"}
        if part == "studio":
            cases = row["junit"]
            check(cases["totals"]["skipped"] == 0, "Studio skipped cases")
            expected_failure = "tests.integration.test_preflight::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan"
            check(all(case == {"id": expected_failure, "status": "failed"} for case in cases["notPassed"]),
                  "Studio has an unexpected failing test")
            check(row["exit"] == ("1" if cases["notPassed"] else "0"), "Studio exit disagrees with JUnit")
            junit_dir = out / part / counted
            native = ET.parse(junit_dir / "relays/ju11-junit.xml").getroot()
            check(all(native.get(field) == value for field, value in
                      {"tests": "2", "failures": "0", "errors": "0", "skipped": "0"}.items()), "JU-11 total disagrees")
            negative = native.find(".//testcase[@name='irq-disconnected']")
            check(negative is not None and
                  negative.find("./properties/property[@name='firmwareVerdict']").get("value") == "fail" and
                  negative.find("./properties/property[@name='caseAssessment']").get("value") == "pass",
                  "JU-11 expected-negative witness disagrees")
        elif part in ("platform", "e2e"):
            tests = row["junit" if part == "platform" else "playwright"]
            check(row["exit"] == "0" and not tests["notPassed"] and tests["totals"]["tests"] ==
                  tests["totals"]["passed"] == {"platform": 207, "e2e": 30}[part], f"{part}: suite was not fully green")
        else:
            required = {"live": {"l01-l16b", "l12", "l17"}, "live-vscode": {"l07", "l11h"}}[part]
            check(row["exit"] == "0" and set(row["live"]) == required and
                  all(result["pass"] and not result["failedChecks"] for result in row["live"].values()),
                  f"{part}: live procedure coverage or status disagrees")
    summary["findings"] = problems
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("kit", type=Path)
    args = parser.parse_args()
    evidence = audit(args.out, args.kit)
    print(json.dumps(evidence, indent=2, sort_keys=True))
    sys.exit(bool(evidence["findings"]))
