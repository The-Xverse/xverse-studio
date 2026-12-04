"""Retain bounded outcome and terminal-event data from the owned two-run test fixture."""

import json
from pathlib import Path
import sys


fixture = Path(sys.argv[1])
record = {"node": "tests/contract/test_platform_owner.py::test_two_normal_stop_runs_keep_same_core_with_owned_children_only"}
for label in ("normal-first", "normal-second"):
    root = fixture / label
    state = json.loads((root / "state.json").read_text())
    core = json.loads((root / "maestro.private.json").read_text())
    argus = fixture / "maestro" / f"{label}.argus"
    manifest = json.loads((argus / "manifest.json").read_text())
    argus_rows = [json.loads(line) for line in (argus / "events.jsonl").read_text().splitlines()]
    argus_events = [
        {"ordinal": event["ingestionOrdinal"], "eventKind": event["eventKind"]} | {
            key: extension[key] for key in ("kind", "operation", "outcome", "phaseId") if key in extension
        }
        for event in argus_rows
        for extension in (event.get("extensions", {}).get("io.xverse.maestro.execution", {}),)
        if event["ingestionOrdinal"] > len(argus_rows) - 24 or extension.get("kind") in {
            "runtime-observation", "runtime-observe-intent", "stop-intent",
        }
    ]
    public = [
        {key: event[key] for key in ("sequence", "type", "recordedAt")} | {
            "payload": {key: event["payload"][key] for key in
                        ("state", "cleanup", "platformState", "stateVersion", "severity")
                        if key in event["payload"]}
        }
        for event in map(json.loads, (root / "evidence.jsonl").read_text().splitlines())
    ]
    record[label] = {
        "studio": {key: state[key] for key in ("state", "cleanup", "cleanupResources", "startedAt", "endedAt")},
        "core": {key: core[key] for key in ("state", "cleanup", "evidenceWriter", "failureCode", "stateVersion")},
        "argus": {key: manifest[key] for key in ("writerState", "evidenceStatus", "evidenceReasons", "eventCount")},
        "argusTail": argus_events,
        "studioEvents": public,
    }
print(json.dumps(record, indent=2, sort_keys=True))
