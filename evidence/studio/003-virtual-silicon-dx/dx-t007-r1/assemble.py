"""Assemble results.json for the DX-T005 r3 / DX-T007 r1 evidence run from the retained outputs in OUT (argv[1])."""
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
    match = re.match(r"test_([a-z]+)\d*", name)
    if name.startswith("test_r1_x7"):
        return "X7-R1"
    if name.startswith("test_r2_"):
        return "R2"
    return match.group(1).upper() if match else "OTHER"


cases = []
root = ET.parse(out / "junit.xml").getroot()
for case in root.iter("testcase"):
    status = "passed"
    if case.find("failure") is not None or case.find("error") is not None:
        status = "failed"
    elif case.find("skipped") is not None:
        status = "skipped"
    cases.append({"id": case.get("classname", "") + "::" + case.get("name", ""), "status": status,
                  "seconds": float(case.get("time", 0))})
groups = {}
for case in cases:
    name = case["id"].split("::", 1)[1]
    group = groups.setdefault(group_of(name), {"tests": 0, "passed": 0, "failed": 0, "skipped": 0})
    group["tests"] += 1
    group[case["status"]] += 1
totals = {key: sum(1 for case in cases if case["status"] == key) for key in ("passed", "failed", "skipped")}
totals["tests"] = len(cases)
e2e = []
report = out / "developer-session-report.json"
if report.exists():
    def walk(suite):
        for spec in suite.get("specs", []):
            for item in spec.get("tests", []):
                results = item.get("results", [])
                e2e.append({"id": spec["title"], "status": results[-1]["status"] if results else "notRun"})
        for child in suite.get("suites", []):
            walk(child)
    for suite in json.loads(report.read_text()).get("suites", []):
        walk(suite)
samples = [line for line in (text("host-samples.log") or "").splitlines() if line.strip()]
busy = [line for line in samples if re.search(r"reserved=1|other=[1-9]", line)]
loads = [float(m.group(1)) for line in samples if (m := re.search(r"load=([0-9.]+)", line))]
survivors = dict(line.split("=", 1) for line in (text("survivors.txt") or "").splitlines() if "=" in line)
result = {
    "schemaVersion": "xverse.dx-evidence-results/1.0",
    "task": "DX-T005 successor r3 + DX-T007 successor r1",
    "studioCandidate": text("studio-head.txt"), "studioTreeClean": text("studio-status.txt") == "",
    "studioTreeCleanAfter": text("studio-status-after.txt") == "",
    "platformDx": text("platform-dx-head.txt"), "platform024": text("platform-024-head.txt"),
    "startedAt": text("started.txt"), "finishedAt": text("finished.txt"),
    "quietBeforeExit": number("quiet-before.exit"), "quietAfterExit": number("quiet-after.exit"),
    "uvLockCheckExit": number("uv-lock-check.exit"), "pytestExit": number("pytest.exit"),
    "buildExit": number("build.exit"), "developerSessionE2eExit": number("developer-session-e2e.exit"),
    "totals": totals, "groups": dict(sorted(groups.items())), "cases": cases, "developerSessionE2e": e2e,
    "hostSamples": {"count": len(samples), "busySamples": len(busy), "firstBusy": busy[0][:20] if busy else None,
                    "load1Max": max(loads) if loads else None, "load1Min": min(loads) if loads else None},
    "survivors": {key: int(value) if value.isdigit() else value for key, value in survivors.items()},
    "removerCountBefore": number("remover-count-before.txt"),
    "removerCountAfterPytest": number("remover-count-after-pytest.txt"),
}
(out / "results.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
print(json.dumps({k: result[k] for k in ("pytestExit", "totals", "developerSessionE2eExit", "hostSamples", "survivors",
                                          "removerCountAfterPytest")}, sort_keys=True))
for case in cases:
    if case["status"] != "passed":
        print(case["status"], case["id"])
