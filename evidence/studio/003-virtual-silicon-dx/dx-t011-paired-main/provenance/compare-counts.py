"""Produce a bounded comparison of paired-main and accepted qualification."""

from collections import Counter
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


run, baseline, terminal = map(Path, sys.argv[1:])
current = json.loads(terminal.read_text())
prior = json.loads((baseline / "provenance/terminal-audit.json").read_text())


def selection(bundle, report, part):
    root = bundle / part / report["parts"][part]["counted"]
    path = root / f"{part}-junit.xml"
    cases = list(ET.parse(path).iter("testcase"))
    failures = {}
    for case in cases:
        failure = case.find("failure")
        if failure is not None:
            identity = f"{case.get('classname')}::{case.get('name')}"
            failures[identity] = failure.text
    names = Counter((row.get("classname"), row.get("name")) for row in cases)
    return names, failures


assert current["parts"]["pa"]["pause"] == prior["parts"]["pa"]["pause"]
assert current["parts"]["e2e"]["result"]["playwright"] == prior["parts"]["e2e"]["result"]["playwright"]
for part in ("live", "live-vscode"):
    assert current["parts"][part]["result"]["live"] == prior["parts"][part]["result"]["live"]
for artifact in ("dist-SHA256SUMS", "vsix-sha256.txt"):
    assert (run / artifact).read_bytes() == (baseline / "run" / artifact).read_bytes(), artifact

studio_names, studio_failures = selection(run, current, "studio")
prior_studio_names, _ = selection(baseline / "run", prior, "studio")
assert studio_names == prior_studio_names
assert set(studio_failures) == {
    "tests.integration.test_preflight::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan",
    "tests.contract.test_platform_owner::test_two_normal_stop_runs_keep_same_core_with_owned_children_only",
}
assert any("Extra items in the left set:" in text and "'observations'" in text for text in studio_failures.values())
assert any("assert task.wait(10) == 0" in text and "assert 1 == 0" in text for text in studio_failures.values())
platform_names, platform_failures = selection(run, current, "platform")
prior_platform_names, _ = selection(baseline / "run", prior, "platform")
assert platform_names == prior_platform_names
assert list(platform_failures) == ["tests.maestro_public.test_runtime::test_stop_during_launch_never_advances_to_running_or_replays"]
assert "launched.wait(timeout=3)" in next(iter(platform_failures.values()))

results = {
    "acceptedResidualReproduced": "A2-K5: extra observations readiness fact",
    "studio": current["parts"]["studio"]["result"]["junit"]["totals"],
    "studioFailures": sorted(studio_failures),
    "platform": current["parts"]["platform"]["result"]["junit"]["totals"],
    "platformFailures": sorted(platform_failures),
    "browser": current["parts"]["e2e"]["result"]["playwright"]["totals"],
    "sameStudioAndPlatformTestIdentities": True,
    "samePauseObservations": True,
    "sameFrontendAndVSIXDigests": True,
    "sameBrowserAndLiveCaseOutcomes": True,
    "hostSamples": current["hostSamples"],
    "auditFindings": current["findings"],
}
print(json.dumps(results, indent=2, sort_keys=True))
