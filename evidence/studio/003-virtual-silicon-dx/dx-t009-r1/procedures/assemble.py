"""Assemble results.json for the DX-T009 successor r1 run from OUT (argv[1])."""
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


def junit(name):
    path = out / name
    if not path.exists():
        return {"totals": None, "notPassed": []}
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


def playwright(name):
    path = out / name
    found = []
    if path.exists():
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


def relays():
    """Review X9-02: every test relay of the Studio part (per-connection records)."""
    files = sorted((out / "relays").glob("relay-*.json"))
    total = {"relays": len(files), "connections": 0, "violations": 0, "foreignRequests": 0, "foreignWithCredential": 0,
             "foreignAgents": {}, "cliRequestsOnUnprovedConnections": 0}
    for path in files:
        value = json.loads(path.read_text())
        identities = set(value["identities"])
        total["connections"] += len(value["connections"])
        total["violations"] += len(value["violations"])
        total["foreignRequests"] += len(value["foreign"])
        total["foreignWithCredential"] += sum(1 for item in value["foreign"] if item.get("cookie") or item.get("csrf"))
        for item in value["foreign"]:
            agent = item.get("agent") or "none"
            total["foreignAgents"][agent] = total["foreignAgents"].get(agent, 0) + 1
        total["cliRequestsOnUnprovedConnections"] += sum(1 for entry in value["log"] if entry["peer"] not in identities)
    return total


samples = [line for line in (text("host-samples.log") or "").splitlines() if line.strip()]
busy = [line for line in samples if "busy=1" in line]
loads = [float(m.group(1)) for line in samples if (m := re.search(r"load=([0-9.]+)", line))]
live = {}
for path in sorted(list((out / "live").glob("*.json")) + list((out / "live-vscode").glob("*.json"))):
    value = json.loads(path.read_text())
    if isinstance(value, dict) and "procedure" in value:
        live[value["procedure"]] = {"pass": value["pass"], "failedChecks": [c["check"] for c in value["checks"]
                                                                          if not c["pass"]]}
result = {
    "schemaVersion": "xverse.dx-evidence-results/1.0", "task": "DX-T009 successor r1",
    "studioCandidate": text("studio-head.txt"), "studioTreeClean": text("studio-status.txt") == "",
    "studioTreeCleanAfter": text("studio-status-after.txt") == "",
    "platformDx": text("platform-dx-head.txt"), "platformDxTreeClean": text("platform-dx-status.txt") == "",
    "platform024": text("platform-024-head.txt"), "startedAt": text("started.txt"), "finishedAt": text("finished.txt"),
    "exits": {name: number(name + ".exit") for name in ("quiet-before", "uv-lock-check", "typecheck", "build",
                                                       "studio-pytest", "native-configure", "native-build",
                                                       "platform-pytest", "e2e", "live", "live-vscode", "pa-1", "pa-2",
                                                       "pa-3", "quiet-after")},
    "pauseMeasurements": {f"pa-{n}": junit(f"pa-{n}-junit.xml") for n in (1, 2, 3)},
    "relays": relays(),
    "studioPytest": junit("studio-junit.xml"), "platformPytest": junit("platform-junit.xml"),
    "e2e": playwright("e2e-report.json"), "live": live,
    "hostSamples": {"count": len(samples), "busySamples": len(busy), "firstBusy": busy[0][:20] if busy else None,
                    "reservationsObserved": len(list(out.glob("reservation-*.txt"))),
                    "load1Max": max(loads) if loads else None, "load1Min": min(loads) if loads else None},
    "overlapped": bool(busy),
    "survivors": dict(line.split("=", 1) for line in (text("survivors.txt") or "").splitlines() if "=" in line),
}
(out / "results.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
print(json.dumps({k: result[k] for k in ("exits", "overlapped", "hostSamples", "live", "survivors")}, sort_keys=True))
for key in ("studioPytest", "platformPytest", "e2e"):
    print(key, result[key]["totals"], result[key]["notPassed"][:20])
