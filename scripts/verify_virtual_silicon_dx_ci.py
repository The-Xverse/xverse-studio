#!/usr/bin/env python3
"""Run the E-38 Studio Linux selection and verify the recorded A2-K5 signature."""

import argparse
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / (
    "evidence/studio/003-virtual-silicon-dx/dx-t011-paired-e38/"
    "run/studio/attempt-1/studio-selection.txt"
)
EXPECTED_CASES = 1239
RESIDUAL = "A2-K5"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", type=Path, help="Exact paired platform checkout")
    parser.add_argument("output", type=Path, help="New directory for JUnit and command evidence")
    args = parser.parse_args()
    platform = args.platform.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(mode=0o700)
    signatures = platform / "specs/024-rtl-verification-studio/egm/amendments/A-002"
    sys.path.insert(0, str(signatures))
    from failure_signatures import signature, testcases

    roster = SELECTION.read_text(encoding="utf-8").splitlines()
    if len(roster) != 103 or any(not node.startswith("tests/") for node in roster):
        raise SystemExit("The retained E-38 selection differs from the accepted Linux roster")
    for folder in ("contract", "integration"):
        roster.extend(str(path.relative_to(ROOT)) for path in sorted((ROOT / "tests" / folder).glob("test_dx_*.py")))
    junit = output / "studio-junit.xml"
    argv = [
        sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-rA", "-v",
        f"--basetemp={output / 'pytest'}", f"--junitxml={junit}", *roster,
    ]
    (output / "studio-argv.json").write_text(json.dumps(argv, indent=2) + "\n", encoding="utf-8")
    with (output / "studio-tests.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(argv, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, timeout=21600)
    (output / "studio-pytest.exit").write_text(f"{result.returncode}\n", encoding="utf-8")
    cases = testcases(junit)
    expected = json.loads((signatures / "failure-signatures.json").read_text(encoding="utf-8"))["junit"]["known"][RESIDUAL]
    failures = [node for node, case in cases.items() if case["outcome"] != "passed"]
    residual = None
    if result.returncode == 1 and failures == [expected["id"]]:
        case = cases[expected["id"]]
        if case["outcome"] == "failed":
            observed = signature(expected["id"], case["child"])
            if (
                observed["key"] == expected["key"]
                and observed["location"] == expected["location"]
                and "Extra items in the left set:\nE         'observations'" in (case["child"].text or "")
            ):
                residual = RESIDUAL
    passed = len(cases) == EXPECTED_CASES and expected["id"] in cases and (
        (result.returncode == 0 and not failures) or residual == RESIDUAL
    )
    report = {
        "passesVerificationGate": passed,
        "caseCount": len(cases),
        "expectedCaseCount": EXPECTED_CASES,
        "pytestExit": result.returncode,
        "observedResidual": residual,
        "nonPassingCaseIds": failures,
    }
    result_json = json.dumps(report, indent=2) + "\n"
    (output / "studio-verdict.json").write_text(result_json, encoding="utf-8")
    print(result_json, end="")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
