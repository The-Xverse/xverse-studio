"""Assemble results.json for the DX-T009 successor r2 run from OUT (argv[1]): per part every attempt with its E-30
verdict (from the samples only) and outcome, and the counted attempt's results."""
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

out = Path(sys.argv[1])


def text(path):
    return path.read_text().strip() if path.exists() else None


def junit(path):
    if not path.exists():
        return None
    cases = []
    for case in ET.parse(path).getroot().iter("testcase"):
        status = "passed"
        if case.find("failure") is not None or case.find("error") is not None:
            status = "failed"
        elif case.find("skipped") is not None:
            status = "skipped"
        cases.append((case.get("classname", "") + "::" + case.get("name", ""), status))
    totals = {key: sum(1 for _id, status in cases if status == key) for key in ("passed", "failed", "skipped")}
    totals["tests"] = len(cases)
    return {"totals": totals, "notPassed": [{"id": i, "status": s} for i, s in cases if s != "passed"]}


def playwright(path):
    if not path.exists():
        return None
    found = []

    def walk(suite):
        for spec in suite.get("specs", []):
            for item in spec.get("tests", []):
                results = item.get("results", [])
                found.append({"file": spec.get("file"), "id": spec["title"],
                              "status": results[-1]["status"] if results else "notRun"})
        for child in suite.get("suites", []):
            walk(child)
    for suite in json.loads(path.read_text()).get("suites", []):
        walk(suite)
    totals = {key: sum(1 for case in found if case["status"] == key) for key in ("passed", "failed", "skipped",
                                                                               "timedOut", "interrupted")}
    totals["tests"] = len(found)
    return {"totals": totals, "notPassed": [case for case in found if case["status"] != "passed"]}


def live(directory):
    result = {}
    for path in sorted(directory.glob("*.json")):
        value = json.loads(path.read_text())
        if isinstance(value, dict) and "procedure" in value:
            result[value["procedure"]] = {"pass": value["pass"],
                                          "failedChecks": [c["check"] for c in value["checks"] if not c["pass"]]}
    return result


def relays(directory):
    files = sorted(directory.glob("relay-*.json"))
    total = {"relays": len(files), "connections": 0, "violations": 0, "foreignRequests": 0, "foreignWithCredential": 0,
             "cliRequestsOnUnprovedConnections": 0}
    for path in files:
        value = json.loads(path.read_text())
        identities = set(value["identities"])
        total["connections"] += len(value["connections"])
        total["violations"] += len(value["violations"])
        total["foreignRequests"] += len(value["foreign"])
        total["foreignWithCredential"] += sum(1 for item in value["foreign"] if item.get("cookie") or item.get("csrf"))
        total["cliRequestsOnUnprovedConnections"] += sum(1 for entry in value["log"] if entry["peer"] not in identities)
    return total


def attempt_result(part, attempt):
    value = {"verdict": text(attempt / "verdict.txt"), "exit": text(attempt / "exit")}
    if (attempt / "verdict.json").exists():
        value["gate"] = json.loads((attempt / "verdict.json").read_text())
    if part == "pa":
        value["junit"] = junit(attempt / "junit.xml")
    elif part == "studio":
        value["junit"] = junit(attempt / "studio-junit.xml")
        value["relays"] = relays(attempt / "relays")
    elif part == "platform":
        value["junit"] = junit(attempt / "platform-junit.xml")
    elif part == "e2e":
        value["playwright"] = playwright(attempt / "e2e-report.json")
    elif part == "live":
        value["live"] = live(attempt / "live")
    elif part == "live-vscode":
        value["live"] = live(attempt / "live-vscode")
    return value


parts = {}
for part in ("pa", "studio", "platform", "e2e", "live", "live-vscode"):
    directory = out / part
    attempts = {path.name: attempt_result(part, path) for path in sorted(directory.glob("attempt-*"),
                                                                        key=lambda p: int(p.name.split("-")[1]))}
    parts[part] = {"attempts": attempts, "counted": text(directory / "counted.txt"),
                   "consecutiveValid": text(directory / "consecutive-valid.txt")}
samples = [line for line in (text(out / "host-samples.log") or "").splitlines() if line.strip()]
loads = [float(m.group(1)) for line in samples if (m := re.search(r"load=([0-9.]+)", line))]
result = {
    "schemaVersion": "xverse.dx-evidence-results/1.0", "task": "DX-T009 successor r2",
    "studioCandidate": text(out / "studio-head.txt"), "studioTreeClean": text(out / "studio-status.txt") == "",
    "studioTreeCleanAfter": text(out / "studio-status-after.txt") == "",
    "platformDx": text(out / "platform-dx-head.txt"), "platformDxTreeClean": text(out / "platform-dx-status.txt") == "",
    "platform024": text(out / "platform-024-head.txt"), "startedAt": text(out / "started.txt"),
    "finishedAt": text(out / "finished.txt"),
    "exits": {name: text(out / f"{name}.exit") for name in ("sanitize-self-test", "quiet-before", "uv-lock-check",
                                                            "typecheck", "build", "quiet-after")},
    "parts": parts,
    "hostSamples": {"count": len(samples), "busySamples": sum(1 for line in samples if "busy=1" in line),
                    "load1Max": max(loads) if loads else None, "load1Min": min(loads) if loads else None,
                    "samplesAbove8": sum(1 for value in loads if value > 8.0)},
    "survivors": dict(line.split("=", 1) for line in (text(out / "survivors.txt") or "").splitlines() if "=" in line),
}
(out / "results.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
print(json.dumps({part: {"counted": value["counted"], "attempts": {k: (a["verdict"], a["exit"])
                                                                for k, a in value["attempts"].items()}}
                  for part, value in parts.items()}, sort_keys=True))
