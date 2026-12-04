"""Check paired-main qualification against the exact predecessor and retained acceptance."""

import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


run, baseline = map(Path, sys.argv[1:3])
audit = json.loads(Path(sys.argv[3]).read_text())
assert not audit["findings"], audit["findings"]
parts = audit["parts"]
relays = parts["studio"]["result"]["relays"]
assert relays["foreignWithCredential"] == 0
assert relays["cliRequestsOnUnprovedConnections"] == relays["violations"] == 1
baseline_audit = json.loads((baseline / "provenance/terminal-audit.json").read_text())
baseline_run = baseline / "run"
for artifact in ("dist-SHA256SUMS", "vsix-sha256.txt"):
    assert (run / artifact).read_bytes() == (baseline_run / artifact).read_bytes(), artifact
assert parts["pa"]["pause"] == baseline_audit["parts"]["pa"]["pause"]
assert all(len(p["attempts"]) >= 1 for p in parts.values())
for name in parts:
    if name == "pa":
        continue
    expected = baseline_audit["parts"][name]
    if name in {"live", "live-vscode"}:
        assert parts[name]["result"]["live"] == expected["result"]["live"]
    else:
        test = "playwright" if name == "e2e" else "junit"
        assert parts[name]["result"][test] == expected["result"][test]

studio = run / "studio" / parts["studio"]["counted"]
predecessor = baseline_run / "studio" / baseline_audit["parts"]["studio"]["counted"]
assert (studio / "studio-selection.txt").read_bytes() == (predecessor / "studio-selection.txt").read_bytes()


def cases(path):
    rows = {}
    for case in ET.parse(path).iter("testcase"):
        identity = case.get("classname"), case.get("name")
        assert identity not in rows
        rows[identity] = case
    return rows


current_cases = cases(studio / "studio-junit.xml")
expected_cases = cases(predecessor / "studio-junit.xml")
assert set(current_cases) == set(expected_cases)
failed = {identity: case.find("failure") for identity, case in current_cases.items() if case.find("failure") is not None}
assert len(failed) == 1
identity, failure = next(iter(failed.items()))
assert identity == (
    "tests.integration.test_preflight",
    "test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan",
)
assert "Extra items in the left set:" in failure.text and "'observations'" in failure.text
assert not (studio / "unexpected-diagnostics.jsonl").exists()
for identity in (
    ("tests.contract.test_dx_cli", "test_r1_x5_02_impostor_on_the_port_receives_no_credential_and_runs_nothing"),
    ("tests.contract.test_dx_junit", "test_e36_a_cancellation_between_case_loop_and_settlement"),
    ("tests.integration.test_dx_pause_native", "test_pa08_step_with_an_enabled_pending_irq"),
):
    assert len(current_cases[identity]) == 0

for line in (run / "survivors.txt").read_text().splitlines():
    assert line.endswith("=0"), line
assert "host reservation marker present: no" in (run / "marker-after-exit.txt").read_text()
assert "child is leader of its own session and process group: yes" in (run / "start-command.txt").read_text()

results = {
    "acceptedResidual": "A2-K5: extra observations readiness fact",
    "studio": parts["studio"]["result"]["junit"]["totals"],
    "platform": parts["platform"]["result"]["junit"]["totals"],
    "browser": parts["e2e"]["result"]["playwright"]["totals"],
    "live": parts["live"]["result"]["live"],
    "liveVSCode": parts["live-vscode"]["result"]["live"],
    "pauseObservationsMatchOriginal": True,
    "studioTestIdentitiesMatchOriginal": True,
    "frontendAndVSIXDigestsMatchOriginal": True,
    "hostSamples": audit["hostSamples"],
    "relayDiagnostics": relays,
    "runWindowCounts": {
        outcome: sum(row[1] == outcome for part in parts.values() for row in part["attempts"])
        for outcome in ("valid", "void", "invalid")
    },
    "reservationReleased": True,
    "survivorCountsZero": True,
}
print(json.dumps(results, indent=2, sort_keys=True))
