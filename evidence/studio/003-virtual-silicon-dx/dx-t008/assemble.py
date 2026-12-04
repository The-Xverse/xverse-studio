"""Assemble results.json for the DX-T008 evidence run from the retained outputs in OUT (argv[1])."""
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

out = Path(sys.argv[1])


def text(name):
    path = out / name
    return path.read_text().strip() if path.exists() else None


def exit_of(name):
    value = text(name + ".exit")
    return int(value) if value is not None and value.lstrip("-").isdigit() else None


def playwright(name):
    path = out / name
    if not path.exists():
        return {"cases": [], "totals": None}
    report = json.loads(path.read_text())
    cases = []

    def walk(suite):
        for spec in suite.get("specs", []):
            for item in spec.get("tests", []):
                results = item.get("results", [])
                status = results[-1]["status"] if results else "notRun"
                cases.append({"id": spec["title"], "file": spec.get("file"), "status": status,
                              "seconds": round(sum(r.get("duration", 0) for r in results) / 1000, 3),
                              "retries": max(0, len(results) - 1)})
        for child in suite.get("suites", []):
            walk(child)

    for suite in report.get("suites", []):
        walk(suite)
    totals = {key: sum(1 for case in cases if case["status"] == key) for key in ("passed", "failed", "skipped",
                                                                               "timedOut", "interrupted", "notRun")}
    totals["tests"] = len(cases)
    return {"cases": cases, "totals": totals}


def junit(name):
    path = out / name
    if not path.exists():
        return {"cases": [], "totals": None}
    root = ET.parse(path).getroot()
    cases = []
    for case in root.iter("testcase"):
        status = "passed"
        if case.find("failure") is not None or case.find("error") is not None:
            status = "failed"
        elif case.find("skipped") is not None:
            status = "skipped"
        cases.append({"id": case.get("classname", "") + "::" + case.get("name", ""), "status": status,
                      "seconds": float(case.get("time", 0))})
    totals = {key: sum(1 for case in cases if case["status"] == key) for key in ("passed", "failed", "skipped")}
    totals["tests"] = len(cases)
    return {"cases": cases, "totals": totals}


samples = [line for line in (text("host-samples.log") or "").splitlines() if line.strip()]
busy = [line for line in samples if re.search(r"reserved=1|other=[1-9]", line)]
loads = [float(match.group(1)) for line in samples if (match := re.search(r"load=([0-9.]+)", line))]
survivors = dict(line.split("=", 1) for line in (text("survivors.txt") or "").splitlines() if "=" in line)
result = {
    "schemaVersion": "xverse.dx-evidence-results/1.0",
    "task": "DX-T008",
    "studioCandidate": text("studio-head.txt"),
    "studioTreeClean": text("studio-status.txt") == "",
    "studioTreeCleanAfter": text("studio-status-after.txt") == "",
    "platformDx": text("platform-dx-head.txt"),
    "platform024": text("platform-024-head.txt"),
    "startedAt": text("started.txt"),
    "finishedAt": text("finished.txt"),
    "quietBeforeExit": exit_of("quiet-before"),
    "quietAfterExit": exit_of("quiet-after"),
    "hostSamples": {"count": len(samples), "busySamples": len(busy), "load1Max": max(loads) if loads else None,
                    "load1Min": min(loads) if loads else None},
    "exits": {name: exit_of(name) for name in ("typecheck", "build", "ui10", "developer-session-e2e",
                                               "hardware-verification-e2e")},
    "ui10": junit("ui10-junit.xml"),
    "developerSession": playwright("developer-session-report.json"),
    "hardwareVerification": playwright("hardware-verification-report.json"),
    "survivors": {key: int(value) if value.isdigit() else value for key, value in survivors.items()},
    "removerCountAfterDeveloperSession": text("remover-count-after-dev.txt"),
}
(out / "results.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
print(json.dumps({key: result[key] for key in ("exits", "hostSamples", "survivors")}, sort_keys=True))
for key in ("ui10", "developerSession", "hardwareVerification"):
    print(key, result[key]["totals"])
