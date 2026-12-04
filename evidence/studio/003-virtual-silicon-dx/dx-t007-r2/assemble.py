"""Assemble results.json for the combined DX-T005 r4 / DX-T007 r2 / DX-T008 r1 evidence run from OUT (argv[1])."""
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

out = Path(sys.argv[1])


def text(name):
    path = out / name
    return path.read_text().strip() if path.exists() else None


def number(name):
    value = text(name)
    return int(value) if value is not None and value.lstrip("-").isdigit() else None


def group_of(name):
    for prefix, group in (("test_r1_x7", "X7-R1"), ("test_r2_x7r2", "X7-R2"), ("test_r4_x5r4", "X5-R4"),
                          ("test_r2_", "R2")):
        if name.startswith(prefix):
            return group
    match = re.match(r"test_([a-z]+)\d*", name)
    return match.group(1).upper() if match else "OTHER"


cases = []
junit = out / "junit.xml"
if junit.exists():
    for case in ET.parse(junit).getroot().iter("testcase"):
        status = "passed"
        if case.find("failure") is not None or case.find("error") is not None:
            status = "failed"
        elif case.find("skipped") is not None:
            status = "skipped"
        cases.append({"id": case.get("classname", "") + "::" + case.get("name", ""), "status": status,
                      "seconds": float(case.get("time", 0))})
groups, files = {}, {}
for case in cases:
    module, name = case["id"].split("::", 1)
    for table, key in ((groups, group_of(name)), (files, module)):
        entry = table.setdefault(key, {"tests": 0, "passed": 0, "failed": 0, "skipped": 0})
        entry["tests"] += 1
        entry[case["status"]] += 1
totals = {key: sum(1 for case in cases if case["status"] == key) for key in ("passed", "failed", "skipped")}
totals["tests"] = len(cases)


def playwright(name):
    path = out / name
    found = []
    if not path.exists():
        return {"cases": found, "totals": None}

    def walk(suite):
        for spec in suite.get("specs", []):
            for item in spec.get("tests", []):
                results = item.get("results", [])
                found.append({"id": spec["title"], "status": results[-1]["status"] if results else "notRun",
                              "retries": max(0, len(results) - 1)})
        for child in suite.get("suites", []):
            walk(child)

    for suite in json.loads(path.read_text()).get("suites", []):
        walk(suite)
    summary = {key: sum(1 for case in found if case["status"] == key) for key in ("passed", "failed", "skipped",
                                                                                 "timedOut", "interrupted")}
    summary["tests"] = len(found)
    return {"cases": found, "totals": summary}


samples = [line for line in (text("host-samples.log") or "").splitlines() if line.strip()]
busy = [line for line in samples if "busy=1" in line]
loads = [float(m.group(1)) for line in samples if (m := re.search(r"load=([0-9.]+)", line))]
survivors = dict(line.split("=", 1) for line in (text("survivors.txt") or "").splitlines() if "=" in line)
result = {
    "schemaVersion": "xverse.dx-evidence-results/1.0",
    "task": "DX-T005 successor r4 + DX-T007 successor r2 + DX-T008 successor r1",
    "studioCandidate": text("studio-head.txt"), "studioTreeClean": text("studio-status.txt") == "",
    "studioTreeCleanAfter": text("studio-status-after.txt") == "",
    "platformDx": text("platform-dx-head.txt"), "platform024": text("platform-024-head.txt"),
    "startedAt": text("started.txt"), "finishedAt": text("finished.txt"),
    "exits": {name: number(name + ".exit") for name in ("quiet-before", "uv-lock-check", "typecheck", "build", "pytest",
                                                       "developer-session-e2e", "hardware-verification-e2e",
                                                       "quiet-after")},
    "pytest": {"totals": totals, "groups": dict(sorted(groups.items())), "files": dict(sorted(files.items())),
               "cases": cases},
    "developerSession": playwright("developer-session-report.json"),
    "hardwareVerification": playwright("hardware-verification-report.json"),
    "hostSamples": {"count": len(samples), "busySamples": len(busy), "firstBusy": busy[0][:20] if busy else None,
                    "reservationsObserved": len(list(out.glob("reservation-*.txt"))),
                    "load1Max": max(loads) if loads else None, "load1Min": min(loads) if loads else None},
    "overlapped": bool(busy),
    "survivors": {key: int(value) if value.isdigit() else value for key, value in survivors.items()},
}
(out / "results.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
print(json.dumps({key: result[key] for key in ("exits", "hostSamples", "overlapped", "survivors")}, sort_keys=True))
print("pytest", totals, "dev", result["developerSession"]["totals"], "hw", result["hardwareVerification"]["totals"])
for case in cases + result["developerSession"]["cases"] + result["hardwareVerification"]["cases"]:
    if case["status"] != "passed":
        print(case["status"], case["id"])
