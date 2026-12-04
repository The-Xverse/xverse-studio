"""JUnit projection of the `reference-formal` suite (platform 025 contracts/junit-mapping.md; DX-T010).

Pure functions: the outcome mapping of section 3 over a closed `HardwareResult` (or the reason a case has none), the
deterministic XML of section 4 and the exit code of section 5. The HTTP sequence lives in `main.cmd_test`. Standard
library only.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET

SUITE = "reference-formal"
CLASSNAME = "xverse-dx.reference-formal"
# Section 1: the two required cases in order, with their expected outcomes.
CASES = (("poll-and-irq", "firmware-pass"), ("irq-disconnected", "missing-irq-failure"))
EVIDENCE_SCOPE = "firmware_rtl_reference"
MAX_MESSAGE = 512
MAX_BYTES = 64 * 1024
MAX_TYPE = 64
# E-36 (1): the lengths tried in turn when the escaped document exceeds MAX_BYTES (escaping can grow a value six-fold)
LIMITS = (MAX_MESSAGE, 256, 128, 64, 32, 16, 8)
PROPERTY_NAMES = ("caseAssessment", "caseId", "cleanup", "evidenceScope", "expectedOutcome", "firmwareDigest",
                  "firmwareVerdict", "installationDigest", "modelDigest", "planDigest", "runId", "snapshotId")
DECLARATION = '<?xml version="1.0" encoding="UTF-8"?>\n'
CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
CLEANUP_VALUE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,47}$")
# E-35 (3): characters outside XML 1.0 (control characters except tab/LF/CR, surrogates, U+FFFE/U+FFFF) never reach the file.
XML_INVALID = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def xml_text(value) -> str:
    return XML_INVALID.sub("\ufffd", str(value))


class OutputExists(Exception):
    """The JUnit path exists (exit 2 `DX_OUTPUT_EXISTS`)."""


def expected_outcome(case_id: str) -> str:
    return dict(CASES)[case_id]


def _message(text: str, limit: int = MAX_MESSAGE) -> str:
    text = " ".join(xml_text(text).split())
    return text if len(text) <= limit else text[:max(limit - 3, 0)] + "..."


def _type(value) -> str:
    """E-36 (1): a `type` attribute is at most 64 characters (a code, or the reduced text of a label)."""
    text = " ".join(xml_text(value).split())
    return text if len(text) <= MAX_TYPE else text[:MAX_TYPE]


def _known(case_id: str, run_id=None, snapshot_id=None) -> dict:
    """The properties known without a hardware result (row 1 and row 2 keep these; the rest are omitted)."""
    known = {"caseId": case_id, "evidenceScope": EVIDENCE_SCOPE, "expectedOutcome": expected_outcome(case_id)}
    if run_id:
        known["runId"] = run_id
    if snapshot_id:
        known["snapshotId"] = snapshot_id
    return known


def not_started(case_id: str, code: str, message: str = "", *, run_id=None, snapshot_id=None) -> dict:
    """Row 1: `<skipped message="NOT_RUN: <code>"/>`; never counted as passed."""
    code = code if isinstance(code, str) and CODE.fullmatch(code) else "DX_TEST_NOT_STARTED"  # E-35 (3)
    return {"caseId": case_id, "runId": run_id, "outcome": "skipped", "reason": code, "message": _message(f"NOT_RUN: {code}"),
            "detail": _message(message), "firmwareVerdict": None, "caseAssessment": None,
            "properties": _known(case_id, run_id, snapshot_id)}


def incomplete(case_id: str, type_: str, message: str, *, run_id=None, snapshot_id=None) -> dict:
    """Row 2: the run did not end in time (`DX_TEST_INCOMPLETE`) or the hardware result could not be read
    (`HARDWARE_RESULT_<status>` / `HARDWARE_RESULT_TRANSPORT`)."""
    return {"caseId": case_id, "runId": run_id, "outcome": "error", "reason": type_, "message": _message(message),
            "detail": "", "firmwareVerdict": None, "caseAssessment": None,
            "properties": _known(case_id, run_id, snapshot_id)}


def from_result(case_id: str, result: dict, run_id: str | None = None, snapshot_id: str | None = None) -> dict:
    """Rows 3-7 over a closed `HardwareResult` (first matching row wins); E-35 (3): a result of another case or run
    than the one started is row 2 `RESULT_MISMATCH`."""
    if result.get("caseId") != case_id or (run_id is not None and result.get("runId") != run_id):
        return incomplete(case_id, "RESULT_MISMATCH", f"The hardware result names case {result.get('caseId')!r} and run "
                          f"{result.get('runId')!r}, not the started case.", run_id=run_id, snapshot_id=snapshot_id)
    execution = result.get("execution") if isinstance(result.get("execution"), dict) else {}
    cleanup = execution.get("cleanup")
    assessment = result.get("caseAssessment")
    verdict = result.get("firmwareVerdict")
    sources = result.get("sources") if isinstance(result.get("sources"), list) else []
    properties = _known(case_id, result.get("runId"), result.get("snapshotId"))
    for name, value in (("caseAssessment", assessment), ("cleanup", cleanup), ("firmwareVerdict", verdict),
                        ("expectedOutcome", result.get("expectedOutcome")),
                        ("firmwareDigest", result.get("firmwareDigest")),
                        ("installationDigest", result.get("installationDigest")),
                        ("modelDigest", result.get("modelDigest")), ("planDigest", result.get("planDigest"))):
        if isinstance(value, str) and value:
            properties[name] = value
    outcome = {"caseId": case_id, "runId": result.get("runId"), "outcome": "passed", "reason": None, "message": "",
               "detail": "", "firmwareVerdict": verdict if verdict in ("pass", "fail", "unknown") else None,
               "caseAssessment": assessment if assessment in ("pass", "fail", "indeterminate", "error") else None,
               "properties": properties}
    if cleanup != "released":  # row 3
        value = cleanup if isinstance(cleanup, str) and cleanup else "missing"
        # E-36 (1): code-shaped or CLEANUP_INVALID (a server value is never an unbounded attribute)
        reason = "CLEANUP_" + value.upper().replace("-", "_") if CLEANUP_VALUE.fullmatch(value) else "CLEANUP_INVALID"
        return {**outcome, "outcome": "error", "reason": reason,
                "message": _message(f"Run cleanup is {value}, not released.")}
    # Row 4, E-35 (3): exactly the two sources (lifecycle, hardware-verification), each valid and complete.
    if len(sources) != 2 or any(not isinstance(source, dict) or source.get("integrity") != "valid"
                                or source.get("assessedStatus") != "complete" for source in sources):  # row 4
        return {**outcome, "outcome": "error", "reason": "EVIDENCE_INCOMPLETE",
                "message": "A lifecycle or hardware-verification source is not valid and complete."}
    if assessment in ("indeterminate", "error"):  # row 5
        return {**outcome, "outcome": "error", "reason": "CASE_ASSESSMENT_" + assessment.upper(),
                "message": f"The case assessment is {assessment}."}
    if assessment == "fail":  # row 6
        return {**outcome, "outcome": "failure", "reason": "CASE_ASSESSMENT_FAIL",
                "message": _message(f"The case assessment is fail (expected {expected_outcome(case_id)}, firmware "
                                    f"verdict {verdict}).")}
    if assessment == "pass":  # row 7
        return outcome
    return {**outcome, "outcome": "error", "reason": "CASE_ASSESSMENT_ERROR",  # not in the closed set: never passed
            "message": "The case assessment is missing or not recognised."}


def counts(cases: list[dict]) -> dict:
    return {"tests": len(cases), "failures": sum(case["outcome"] == "failure" for case in cases),
            "errors": sum(case["outcome"] == "error" for case in cases),
            "skipped": sum(case["outcome"] == "skipped" for case in cases)}


def exit_code(cases: list[dict]) -> int:
    """Section 5: 0 both passed; 1 at least one failure and no error/skipped; 4 any error or skipped."""
    total = counts(cases)
    if total["errors"] or total["skipped"]:
        return 4
    return 1 if total["failures"] else 0


def _render(cases: list[dict], limit: int, with_properties: bool) -> bytes:
    total = {key: str(value) for key, value in counts(cases).items()}
    root = ET.Element("testsuites", {"name": "xverse-dx", "tests": total["tests"], "failures": total["failures"],
                                     "errors": total["errors"], "skipped": total["skipped"]})
    suite = ET.SubElement(root, "testsuite", {"name": CLASSNAME, "tests": total["tests"],
                                              "failures": total["failures"], "errors": total["errors"],
                                              "skipped": total["skipped"]})
    for case in cases:
        element = ET.SubElement(suite, "testcase", {"classname": CLASSNAME, "name": _type(case["caseId"])})
        properties = case.get("properties") or {}
        if properties and with_properties:
            holder = ET.SubElement(element, "properties")
            for name in sorted(properties):
                assert name in PROPERTY_NAMES, name
                ET.SubElement(holder, "property", {"name": name, "value": _message(properties[name], limit)})
        if case["outcome"] == "skipped":
            ET.SubElement(element, "skipped", {"message": _message(case["message"], limit)})
        elif case["outcome"] in ("failure", "error"):
            ET.SubElement(element, case["outcome"], {"type": _type(case["reason"]),
                                                     "message": _message(case["message"], limit)})
    ET.indent(root, space="  ")
    return (DECLARATION + ET.tostring(root, encoding="unicode") + "\n").encode("utf-8")


def render(cases: list[dict]) -> bytes:
    """Section 4: deterministic XML (attribute order as shown, no time attributes, LF, two-space indent). E-36 (1): never
    raises for size; a document above 64 KiB is rendered again with property values and messages truncated to the next
    shorter length of LIMITS (and, past the last, without properties) until it fits."""
    for limit in LIMITS:
        data = _render(cases, limit, True)
        if len(data) <= MAX_BYTES:
            return data
    return _render(cases, LIMITS[-1], False)


class OutputUnwritable(Exception):
    """The JUnit path cannot be written (exit 2 `DX_OUTPUT_UNWRITABLE`, E-35 (1))."""


def reserve(path: Path) -> None:
    """Checked before any request (E-35 (1)): the path must not exist (the write itself is O_EXCL) and its parent must
    be an existing directory this user can write into."""
    if os.path.lexists(path):
        raise OutputExists(str(path))
    parent = Path(path).parent
    if not parent.is_dir():
        raise OutputUnwritable("its directory does not exist")
    if not os.access(parent, os.W_OK | os.X_OK):
        raise OutputUnwritable("its directory is not writable")


def write(path: Path, data: bytes) -> None:
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        raise OutputExists(str(path)) from None
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def skipped_suite(code: str, message: str = "") -> list[dict]:
    """Section 0: an early refusal reports both cases skipped with the refusal code."""
    return [not_started(case_id, code, message) for case_id, _expected in CASES]
