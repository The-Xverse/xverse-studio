"""STV-T008 typed functional comparison through the real Studio HTTP boundary (RV-AC21, RV-AC15 portion).

Evidence classes, kept explicit in every test name/docstring:

- SYNTHETIC EXTERNAL: every external report is a hand-built, explicitly user-normalized synthetic
  fixture with synthetic original bytes. It asserts the native run's identities (or deliberately
  different ones). No Palladium or other simulator produced it; nothing proves vendor authenticity.
- STAND-IN LIFECYCLE native side: real launcher enrollment, existing preflight/run routes, the real
  persistent owner, public Maestro service (its lifecycle Argus source) and the provider hardware Argus
  source, with the STV-T004 protocol-equivalent stand-in child publishing SYNTHETIC oracle words.
- FRESH NATIVE native side: actual Studio runs of the enrolled Renode apphost + Verilator RTL model.

Comparison readback happens in a restarted backend with no provider/tools installed, so no
comparison or recheck can launch, enroll or contact a simulator.
"""

from __future__ import annotations

import base64
from contextlib import ExitStack
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

from xverse_studio.api.app import create_app
from xverse_studio.hardware_verification import comparison as hw_comparison
from xverse_studio.hardware_verification.exchange import decode_verdict
from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.providers.renode_verilator import evidence
from xverse_studio.storage.core import canonical

ENV = {name: os.environ.get(name) for name in ("RENODE_ROOT", "RTL_BUNDLE", "RTL_TRUST_CANDIDATE", "PLATFORM_WT")}
pytestmark = pytest.mark.skipif(not all(ENV.values()),
                                reason="Requires the enrolled RTL reference inputs and platform 024 (env.sh).")
PLATFORM = Path(ENV["PLATFORM_WT"] or "/nonexistent")
CONTRACTS = PLATFORM / "specs/024-rtl-verification-studio/contracts"
IMPORTS = "/api/v1/hardware-evidence/imports"
COMPARISONS = "/api/v1/hardware-comparisons"
RESULT = "/api/v1/runs/{}/hardware-result"
FIELDS = ["verdictWord", "irqCount", "mailboxResult", "stage", "ipStatus", "ipResult", "pending"]
PHASES = ("after-run", "after-settle")
ORACLE = {"poll-and-irq": {"verdictWord": 0x600D600D, "irqCount": 1, "mailboxResult": 0x23456789, "stage": 8,
                           "ipStatus": 2, "ipResult": 0x23456789, "pending": 0},
          "irq-disconnected": {"verdictWord": 0xBAD00008, "irqCount": 0, "mailboxResult": 1, "stage": 6,
                               "ipStatus": 2, "ipResult": 0x23456789, "pending": 1}}
QUALIFICATION = {"scope": "selected-functional-fields", "normalizationAuthority": "user-supplied",
                 "producerAuthenticity": "not-attested", "timing": "not-evaluated", "fullSystemEquivalence": "not-evaluated"}


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def validator(definition=None):
    document = json.loads((CONTRACTS / "comparison-result.schema.json").read_text())
    if definition:
        document = {"$schema": document["$schema"], "$defs": document["$defs"], "$ref": "#/$defs/" + definition}
    return Draft202012Validator(document, format_checker=FormatChecker())


def login(app):
    client = TestClient(app, base_url="http://testserver")
    client.headers["Origin"] = "http://testserver"
    client.__enter__()
    response = client.post("/api/v1/session", json={"bootstrapToken": "test-bootstrap"})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
    return client


@pytest.fixture(scope="module")
def stand_in(tmp_path_factory):
    """STAND-IN LIFECYCLE runs: positive and IRQ-negative completion, and a stop before any capture."""
    from test_renode_verilator_execution import (applied_project, control, fake_child, preflight, serving, start,
                                                 terminal, wait_run)

    tmp = tmp_path_factory.mktemp("comparison-stand-in")
    with pytest.MonkeyPatch.context() as patch:
        fake_child(tmp, patch, delay="0")

        def body(app, client):
            binding = app.state.studio.runs.installed_providers["renode.verilator"]
            build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
            runs = {}
            for name, case_id in (("positive", "poll-and-irq"), ("negative", "irq-disconnected")):
                accepted = start(client, preflight(client, applied_project(client, build, case_id)), "cmp-" + name)
                wait_run(client, accepted["runId"], terminal)
                runs[name] = accepted["runId"]
            fake_child(tmp, patch, delay="30")
            accepted = start(client, preflight(client, applied_project(client, build, "poll-and-irq")), "cmp-stop")
            running = wait_run(client, accepted["runId"], lambda r: r["state"] == "running")
            assert control(client, accepted["runId"], "stop", running["stateVersion"], "cmp-stop-1").status_code == 202
            wait_run(client, accepted["runId"], terminal)
            runs["stopped"] = accepted["runId"]
            return runs

        runs = serving(tmp, patch, body)
    return {"data": tmp / "data", "runs": runs}


class Backend:
    """A restarted backend on a private copy of the retained data root: no provider, no tools."""

    def __init__(self, source, target):
        shutil.copytree(source, target, symlinks=True)
        self.data = target
        self.stack = ExitStack()
        prepared = self.stack.enter_context(prepare_root(target))
        self.stack.enter_context(own_root(prepared))
        self.app = create_app(target, allowed_hosts=["testserver"], bootstrap_token="test-bootstrap")
        self.client = login(self.app)
        self.stack.callback(self.client.__exit__, None, None, None)
        self.store = self.app.state.studio.store
        self.keys = 0

    def result(self, run_id):
        response = self.client.get(RESULT.format(run_id))
        assert response.status_code == 200, response.text
        return response.json()

    def key(self):
        self.keys += 1
        return f"key-{self.keys}"

    def import_report(self, body, key=None):
        response = self.client.post(IMPORTS, json=body, headers={"Idempotency-Key": key or self.key()})
        assert response.status_code == 201, response.text
        return response.json()

    def compare(self, run_id, bundle_id, *, run_case, external_case=None, phases=PHASES, fields=FIELDS, key=None,
                status=201):
        body = {"runId": run_id, "bundleId": bundle_id, "fields": list(fields),
                "mappings": [{"runCaseId": run_case, "externalCaseId": external_case or run_case, "phase": phase}
                             for phase in phases]}
        response = self.client.post(COMPARISONS, json=body, headers={"Idempotency-Key": key or self.key()})
        assert response.status_code == status, response.text
        view = response.json()
        if status in (200, 201):
            validator().validate(view)
            assert len(response.content) <= 65536 and b": " not in response.content
            assert view["record"]["qualification"] == QUALIFICATION
        return view

    def get(self, comparison_id, status=200):
        response = self.client.get(f"{COMPARISONS}/{comparison_id}")
        assert response.status_code == status, response.text
        return response.json()

    def close(self):
        self.stack.close()


@pytest.fixture
def backend(stand_in, tmp_path):
    instance = Backend(stand_in["data"], tmp_path / "copy")
    yield instance
    instance.close()


def external(result, case_id=None, words=None, *, raw=None, completeness=("complete", "complete"), clock=None,
             **identity):
    """SYNTHETIC EXTERNAL report asserting `result`'s compatibility identities unless overridden."""
    case_id = case_id or result["caseId"]
    words = words or ORACLE[case_id]
    raw = raw if raw is not None else ("SYNTHETIC normalized external fixture for " + case_id + "\n").encode()
    phases = []
    for phase, state in zip(PHASES, completeness):
        values = dict(words[phase] if "after-run" in words else words)
        phases.append({"caseId": case_id, "phase": phase, "raw": values,
                       "firmwareVerdict": decode_verdict(values["verdictWord"]), "completeness": state,
                       "clock": clock, "unknowns": []})
    report = {"schemaVersion": "xverse.external-hardware-result/1.0", "producer": "palladium",
              "toolVersion": "synthetic-fixture-1", "originalName": "synthetic-" + case_id + ".log",
              "rawSha256": H(raw),
              "normalization": {"kind": "user-supplied", "version": "1.0",
                                "description": "SYNTHETIC comparison fixture; not produced by any simulator."},
              "firmwareDigest": result["firmwareDigest"], "rtlSourceDigest": result["rtlSourceDigest"],
              "functionalConfigDigest": result["functionalConfigDigest"],
              "contractRef": "urn:xverse:verification:m55-apb3-reference:v1", "caseId": case_id, "cases": phases}
    report.update(identity)
    return {"report": report, "rawBase64": base64.b64encode(raw).decode()}


def statuses(view):
    return [row["status"] for row in view["record"]["rows"]]


def field_statuses(row):
    return {item["name"]: item["status"] for item in row["fields"]}


# ----------------------------------------------------------------------- RV-AC21 outcome matrix

def test_equal_positive_fields_against_stand_in_native_observations(backend, stand_in):
    """STAND-IN LIFECYCLE vs SYNTHETIC EXTERNAL: all selected fields and firmware verdicts equal."""
    run_id = stand_in["runs"]["positive"]
    result = backend.result(run_id)
    bundle = backend.import_report(external(result))
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="poll-and-irq")
    record = view["record"]
    assert record["overallStatus"] == "equal-for-selected-functional-fields" and record["reasonCodes"] == []
    assert view["current"] == {**view["current"], "integrity": "valid",
                               "status": "equal-for-selected-functional-fields", "reasonCodes": []}
    for row, snapshot in zip(record["rows"], result["capture"]["data"]["snapshots"]):
        assert row["mapping"]["phase"] == snapshot["phase"]
        assert {item["name"]: item["native"] for item in row["fields"]} == snapshot["raw"]
        assert set(field_statuses(row).values()) == {"equal"}
        assert row["firmwareVerdicts"] == {"native": "pass", "external": "pass", "status": "equal"}
        assert row["caseAssessments"] == {"native": "pass", "external": "pass"}
    native = record["sources"]["native"]
    hardware = evidence.hardware_root(backend.data, run_id)
    lifecycle = evidence.lifecycle_root(backend.data, run_id)
    assert native["captureDigest"] == H((hardware / "capture.json").read_bytes()) == result["capture"]["byteDigest"]
    assert native["provenanceDigest"] == H((hardware / "provenance.json").read_bytes()) == result["provenance"]["digest"]
    assert native["hardwareManifestDigest"] == H((hardware / "manifest.json").read_bytes())
    assert native["lifecycleManifestDigest"] == H((lifecycle / "manifest.json").read_bytes())
    assert (native["lifecycleSourceId"], native["hardwareSourceId"]) == tuple(s["sourceId"] for s in result["sources"])
    assert native["planDigest"] == result["planDigest"] != native["inputSemanticDigest"] == result["inputSemanticDigest"]
    stored = backend.store.get("hardwareComparison", record["comparisonId"])
    validator("storage").validate(stored)
    assert stored == {"schemaVersion": "xverse.hardware-comparison-storage/1.0", "recordDigest": view["recordDigest"],
                      "record": record}
    assert view["recordDigest"] == H(canonical(record).encode())
    assert record["requestDigest"] == H(canonical(record["request"]).encode())
    assert str(backend.data) not in json.dumps(view)


def test_equal_expected_negative_keeps_both_firmware_failures_visible(backend, stand_in):
    """STAND-IN LIFECYCLE vs SYNTHETIC EXTERNAL: equal negative signatures; firmware FAIL on both sides."""
    run_id = stand_in["runs"]["negative"]
    result = backend.result(run_id)
    bundle = backend.import_report(external(result))
    assert bundle["record"]["assessment"]["firmwareVerdict"] == "fail"
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="irq-disconnected")
    assert view["record"]["overallStatus"] == "equal-for-selected-functional-fields"
    for row in view["record"]["rows"]:
        assert row["firmwareVerdicts"] == {"native": "fail", "external": "fail", "status": "equal"}
        assert row["caseAssessments"] == {"native": "pass", "external": "pass"}


def test_differing_field_is_different_with_the_external_case_failing(backend, stand_in):
    run_id = stand_in["runs"]["negative"]
    result = backend.result(run_id)
    words = {**ORACLE["irq-disconnected"], "mailboxResult": 2}
    bundle = backend.import_report(external(result, words=words))
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="irq-disconnected")
    record = view["record"]
    assert record["overallStatus"] == "different" and record["reasonCodes"] == ["FIELD_DIFFERENCE"]
    for row in record["rows"]:
        assert field_statuses(row)["mailboxResult"] == "different"
        assert [item for item in row["fields"] if item["name"] == "mailboxResult"][0] == {
            "name": "mailboxResult", "native": 1, "external": 2, "status": "different"}
        assert row["firmwareVerdicts"]["status"] == "equal"
        assert row["caseAssessments"] == {"native": "pass", "external": "fail"}
    assert view["current"]["status"] == "different" and view["current"]["reasonCodes"] == ["FIELD_DIFFERENCE"]


def test_firmware_verdict_difference_is_compared_even_when_its_word_is_not_selected(backend, stand_in):
    run_id = stand_in["runs"]["positive"]
    result = backend.result(run_id)
    words = {**ORACLE["poll-and-irq"], "verdictWord": 0xBAD00001}
    bundle = backend.import_report(external(result, words=words))
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="poll-and-irq", fields=["ipResult", "stage"],
                           phases=("after-settle",))
    [row] = view["record"]["rows"]
    assert [item["name"] for item in row["fields"]] == ["ipResult", "stage"]
    assert set(field_statuses(row).values()) == {"equal"}
    assert row["firmwareVerdicts"] == {"native": "pass", "external": "fail", "status": "different"}
    assert row["reasonCodes"] == ["FIRMWARE_VERDICT_DIFFERENCE"] and row["status"] == "different"


@pytest.mark.parametrize("change,reasons", [
    ({"firmwareDigest": H(b"synthetic other firmware ELF")}, ["FIRMWARE_IDENTITY_MISMATCH"]),
    ("raw-rtl-leaf", ["RTL_IDENTITY_MISMATCH"]),
    ("ip-clock-2mhz", ["FUNCTIONAL_CONFIG_MISMATCH"]),
], ids=["firmware", "rtl-raw-leaf", "configured-clock"])
def test_verified_identity_or_configuration_mismatch_is_incompatible(backend, stand_in, change, reasons):
    """Different firmware, a raw RTL leaf hash instead of the composite, or a different configured IP clock."""
    run_id = stand_in["runs"]["positive"]
    result = backend.result(run_id)
    if change == "raw-rtl-leaf":
        top = PLATFORM / "examples/rtl-cosim/m55-apb3/rtl/top.sv"
        change = {"rtlSourceDigest": H(top.read_bytes())}  # the actual raw member hash, not the composite
        assert change["rtlSourceDigest"] != result["rtlSourceDigest"]
    elif change == "ip-clock-2mhz":
        run = backend.store.get("run", run_id)
        snapshot = backend.store.get("snapshot", run["snapshotId"])
        profile = copy.deepcopy(snapshot["configuration"]["effectiveConfiguration"]["profile"])
        assert evidence.functional_config_digest(profile) == result["functionalConfigDigest"]
        profile["clock"]["ipHz"] = 2000000
        change = {"functionalConfigDigest": evidence.functional_config_digest(profile)}
    bundle = backend.import_report(external(result, **change))
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="poll-and-irq")
    assert view["record"]["overallStatus"] == "incompatible" and view["record"]["reasonCodes"] == reasons
    for row in view["record"]["rows"]:
        assert set(field_statuses(row).values()) == {"not-compared"}  # even though every value matches
        assert row["firmwareVerdicts"]["status"] == "not-compared"
        assert [item["native"] for item in row["fields"]] == [item["external"] for item in row["fields"]]


def test_valid_mapping_between_different_real_cases_is_retained_incompatible(backend, stand_in):
    """Native positive run vs a SYNTHETIC EXTERNAL report of the negative case with its own configuration."""
    run_id = stand_in["runs"]["positive"]
    negative = backend.result(stand_in["runs"]["negative"])
    bundle = backend.import_report(external(negative))
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="poll-and-irq",
                           external_case="irq-disconnected")
    assert view["record"]["overallStatus"] == "incompatible"
    assert view["record"]["reasonCodes"] == ["CASE_MISMATCH", "FUNCTIONAL_CONFIG_MISMATCH"]
    row = view["record"]["rows"][0]
    assert row["firmwareVerdicts"] == {"native": "pass", "external": "fail", "status": "not-compared"}


def test_differing_observed_clock_domains_do_not_block_value_comparison(backend, stand_in):
    """RV-AC15: an external clock in its own domain keeps its exact decimal string; timing is not evaluated."""
    run_id = stand_in["runs"]["positive"]
    result = backend.result(run_id)
    clock = {"domain": "external-emulator-cycles", "unit": "cycle", "value": "340282366920938463463374607431768211457"}
    bundle = backend.import_report(external(result, clock=clock))
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="poll-and-irq")
    assert view["record"]["overallStatus"] == "equal-for-selected-functional-fields"
    assert view["record"]["qualification"]["timing"] == "not-evaluated"
    detail = backend.client.get(f"{IMPORTS}/{bundle['record']['bundleId']}")
    assert b'"value":"340282366920938463463374607431768211457"' in detail.content
    assert result["clocks"]["requestedVirtual"]["observed"] is False
    assert result["clocks"]["rtl"]["timestampMapping"] == "no-cross-domain-mapping"


@pytest.mark.parametrize("variant,reasons,row_reasons", [
    ("missing-value", ["EXTERNAL_OBSERVATION_MISSING", "PARTIAL_COVERAGE"],
     [["PARTIAL_COVERAGE"], ["EXTERNAL_OBSERVATION_MISSING", "PARTIAL_COVERAGE"]]),
    ("coverage-unknown", ["COVERAGE_UNKNOWN"], [["COVERAGE_UNKNOWN"], ["COVERAGE_UNKNOWN"]]),
    ("unknown-verdict", ["UNKNOWN_FIRMWARE_VERDICT"], [["UNKNOWN_FIRMWARE_VERDICT"], ["UNKNOWN_FIRMWARE_VERDICT"]]),
], ids=["missing-value", "incomplete-evidence", "unknown-firmware-verdict"])
def test_missing_incomplete_or_unknown_external_data_is_indeterminate(backend, stand_in, variant, reasons, row_reasons):
    """A missing value is never zero or a match; unknown coverage or verdict never compares."""
    run_id = stand_in["runs"]["positive"]
    result = backend.result(run_id)
    if variant == "missing-value":
        words = {"after-run": ORACLE["poll-and-irq"], "after-settle": {**ORACLE["poll-and-irq"], "pending": None}}
        body = external(result, words=words, completeness=("complete", "partial"))
    elif variant == "coverage-unknown":
        body = external(result, completeness=("complete", "unknown"))
    else:
        body = external(result, words={**ORACLE["poll-and-irq"], "verdictWord": 0x12345678})
    bundle = backend.import_report(body)
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="poll-and-irq")
    record = view["record"]
    assert record["overallStatus"] == "indeterminate" and record["reasonCodes"] == reasons
    assert [row["reasonCodes"] for row in record["rows"]] == row_reasons
    for row in record["rows"]:
        assert set(field_statuses(row).values()) == {"indeterminate"}
        assert row["firmwareVerdicts"]["status"] == "indeterminate"
    if variant == "missing-value":
        settle = record["rows"][1]
        assert [item for item in settle["fields"] if item["name"] == "pending"][0] == {
            "name": "pending", "native": 0, "external": None, "status": "indeterminate"}
        assert record["sourceStates"]["external"]["completeness"] == "partial"
    assert view["current"]["status"] == "indeterminate"


def test_missing_native_capture_is_indeterminate_with_null_pins(backend, stand_in):
    """A run stopped before any capture: no zeros, success or capture hash are invented."""
    run_id = stand_in["runs"]["stopped"]
    result = backend.result(run_id)
    assert result["capture"] is None
    bundle = backend.import_report(external(result))
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="poll-and-irq")
    record = view["record"]
    assert record["sources"]["native"]["captureDigest"] is None
    assert record["sourceStates"]["native"]["reasonCodes"] == ["NATIVE_OBSERVATION_MISSING", "NATIVE_SOURCE_UNAVAILABLE"]
    assert (record["sourceStates"]["native"]["availability"], record["sourceStates"]["native"]["integrity"]) == (
        "unavailable", "unavailable")
    assert record["overallStatus"] == "indeterminate"
    for row in record["rows"]:
        assert all(item["native"] is None and item["external"] is not None for item in row["fields"])
        assert row["firmwareVerdicts"] == {"native": "unknown", "external": "pass", "status": "indeterminate"}
        assert row["caseAssessments"]["native"] == "indeterminate"
    assert view["current"]["integrity"] == "unavailable" and view["current"]["status"] == "indeterminate"


def test_tampered_native_capture_at_creation_is_indeterminate_without_its_values(backend, stand_in):
    run_id = stand_in["runs"]["positive"]
    result = backend.result(run_id)
    bundle = backend.import_report(external(result))
    capture = evidence.hardware_root(backend.data, run_id) / "capture.json"
    capture.chmod(0o600)
    capture.write_bytes(capture.read_bytes().replace(b'"stage":8', b'"stage":9'))
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="poll-and-irq")
    record = view["record"]
    assert record["sourceStates"]["native"]["integrity"] == "invalid"
    assert record["reasonCodes"] == ["NATIVE_SOURCE_INTEGRITY_INVALID"] and record["overallStatus"] == "indeterminate"
    assert record["sources"]["native"]["captureDigest"] is None
    assert all(item["native"] is None for row in record["rows"] for item in row["fields"])
    assert all(item["external"] is not None for row in record["rows"] for item in row["fields"])
    # T8-05 repair: no case assessment is presented from a native source that is not valid.
    assert {row["caseAssessments"]["native"] for row in record["rows"]} == {"indeterminate"}
    assert {row["caseAssessments"]["external"] for row in record["rows"]} == {"pass"}


def test_changed_external_bytes_before_creation_are_indeterminate(backend, stand_in):
    run_id = stand_in["runs"]["positive"]
    bundle = backend.import_report(external(backend.result(run_id)))
    raw = backend.data / "hardware-evidence-imports" / bundle["record"]["bundleId"] / "raw.bin"
    raw.chmod(0o600)
    raw.write_bytes(b"changed")
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="poll-and-irq")
    assert view["record"]["sourceStates"]["external"]["reasonCodes"] == ["EXTERNAL_SOURCE_INTEGRITY_INVALID"]
    assert view["record"]["overallStatus"] == "indeterminate"
    assert all(item["external"] is None for row in view["record"]["rows"] for item in row["fields"])


# ----------------------------------------------------------------------- immutable history, current integrity

def test_later_source_changes_keep_the_original_record_and_qualify_current(backend, stand_in):
    run_id = stand_in["runs"]["negative"]
    bundle = backend.import_report(external(backend.result(run_id)))
    original = backend.compare(run_id, bundle["record"]["bundleId"], run_case="irq-disconnected")
    comparison_id = original["record"]["comparisonId"]
    raw = backend.data / "hardware-evidence-imports" / bundle["record"]["bundleId"] / "raw.bin"
    report = raw.with_name("report.json")
    capture = evidence.hardware_root(backend.data, run_id) / "capture.json"
    for path in (raw, report, capture):
        path.chmod(0o600)
    saved = {path: path.read_bytes() for path in (raw, report, capture)}

    def current(expected_integrity, expected_reasons):
        view = backend.get(comparison_id)
        validator().validate(view)
        assert view["record"] == original["record"] and view["recordDigest"] == original["recordDigest"]
        assert view["current"]["integrity"] == expected_integrity
        assert view["current"]["reasonCodes"] == expected_reasons
        assert view["current"]["status"] == ("equal-for-selected-functional-fields" if expected_integrity == "valid"
                                             else "indeterminate")
        return view

    current("valid", [])
    raw.write_bytes(b"changed external bytes")
    view = current("invalid", ["EXTERNAL_SOURCE_CHANGED"])
    assert view["current"]["sources"]["external"]["completeness"] == "unknown"
    assert view["record"]["rows"][0]["firmwareVerdicts"]["native"] == "fail"  # original facts stay visible
    raw.write_bytes(saved[raw])
    report.unlink()
    current("unavailable", ["EXTERNAL_SOURCE_UNAVAILABLE"])
    report.write_bytes(saved[report])
    capture.write_bytes(saved[capture].replace(b'"pending":1', b'"pending":0'))
    view = current("invalid", ["NATIVE_SOURCE_CHANGED"])
    assert view["current"]["sources"]["external"]["integrity"] == "valid"
    capture.write_bytes(saved[capture])
    current("valid", [])
    # An identical idempotent retry returns the same original with a freshly rechecked current projection.
    raw.write_bytes(b"changed again")
    retry = backend.client.post(COMPARISONS, json=original["record"]["request"], headers={"Idempotency-Key": "key-2"})
    assert retry.status_code == 200, retry.text
    assert retry.json()["record"] == original["record"]
    assert retry.json()["current"]["reasonCodes"] == ["EXTERNAL_SOURCE_CHANGED"]


def test_capture_appearing_after_an_originally_missing_observation_is_not_pinned(backend, stand_in):
    """A null original pin is never filled by later bytes; a new comparison is required."""
    run_id = stand_in["runs"]["stopped"]
    bundle = backend.import_report(external(backend.result(run_id)))
    original = backend.compare(run_id, bundle["record"]["bundleId"], run_case="poll-and-irq")
    capture = evidence.hardware_root(backend.data, run_id) / "capture.json"
    assert not capture.exists()
    capture.write_bytes(b'{"forged":"capture"}')
    view = backend.get(original["record"]["comparisonId"])
    assert view["record"] == original["record"]
    assert "SOURCE_NOT_PINNED" in view["current"]["sources"]["native"]["reasonCodes"]
    assert view["current"]["sources"]["native"]["integrity"] != "valid"
    assert view["current"]["status"] == "indeterminate"


# ----------------------------------------------------------------------- request admission and storage

def test_request_rejections_create_no_record(backend, stand_in):
    run_id = stand_in["runs"]["positive"]
    bundle_id = backend.import_report(external(backend.result(run_id)))["record"]["bundleId"]
    mapping = {"runCaseId": "poll-and-irq", "externalCaseId": "poll-and-irq", "phase": "after-run"}
    base = {"runId": run_id, "bundleId": bundle_id, "mappings": [mapping], "fields": ["ipResult"]}
    cases = [
        ({**base, "fields": ["ipResult", "hostElapsedNs"]}, 422, "HARDWARE_COMPARISON_UNSUPPORTED"),
        ({**base, "timing": {"alignment": "auto"}}, 422, "HARDWARE_COMPARISON_UNSUPPORTED"),
        ({**base, "mappings": [mapping, mapping]}, 422, "HARDWARE_COMPARISON_UNSUPPORTED"),
        ({**base, "mappings": [{**mapping, "phase": "latest"}]}, 422, "HARDWARE_COMPARISON_UNSUPPORTED"),
        ({**base, "mappings": [{**mapping, "runCaseId": "irq-disconnected"}]}, 422, "HARDWARE_COMPARISON_UNSUPPORTED"),
        ({**base, "mappings": [{**mapping, "externalCaseId": "irq-disconnected"}]}, 422,
         "HARDWARE_COMPARISON_UNSUPPORTED"),
        ({**base, "mappings": [{**mapping, "externalCaseId": "poll"}]}, 422, "REQUEST_INVALID"),
        ({**base, "fields": []}, 422, "REQUEST_INVALID"),
        ({**base, "fields": ["ipResult", "ipResult"]}, 422, "REQUEST_INVALID"),
        ({**base, "mappings": []}, 422, "REQUEST_INVALID"),
        ({**base, "runId": "run-does-not-exist"}, 404, "NOT_FOUND"),
        ({**base, "bundleId": "hwimp-00000000-0000-4000-8000-000000000000"}, 404, "NOT_FOUND"),
    ]
    for body, status, code in cases:
        response = backend.client.post(COMPARISONS, json=body, headers={"Idempotency-Key": backend.key()})
        assert (response.status_code, response.json()["code"]) == (status, code), (body, response.text)
    duplicate = json.dumps(base).replace('"fields"', '"fields": ["stage"], "fields"', 1).encode()
    response = backend.client.post(COMPARISONS, content=duplicate, headers={"Idempotency-Key": backend.key(),
                                                                            "Content-Type": "application/json"})
    assert (response.status_code, response.json()["code"]) == (422, "REQUEST_INVALID")
    assert backend.store.all("hardwareComparison") == []
    missing_key = backend.client.post(COMPARISONS, json=base)
    assert missing_key.status_code == 428


def test_idempotency_conflict_capacity_and_stored_history_errors(backend, stand_in, monkeypatch):
    run_id = stand_in["runs"]["positive"]
    bundle_id = backend.import_report(external(backend.result(run_id)))["record"]["bundleId"]
    first = backend.compare(run_id, bundle_id, run_case="poll-and-irq", key="same")
    again = backend.compare(run_id, bundle_id, run_case="poll-and-irq", key="same", status=200)
    assert again["record"] == first["record"]
    conflict = backend.compare(run_id, bundle_id, run_case="poll-and-irq", key="same", fields=["stage"], status=409)
    assert conflict["code"] == "IDEMPOTENCY_CONFLICT"
    for index in range(hw_comparison.MAX_COMPARISONS - 1):
        backend.compare(run_id, bundle_id, run_case="poll-and-irq", fields=["stage"], key=f"cap-{index}")
    refused = backend.compare(run_id, bundle_id, run_case="poll-and-irq", key="cap-over", status=413)
    assert refused["code"] == "RTL_LIMIT_EXCEEDED"
    assert backend.compare(run_id, bundle_id, run_case="poll-and-irq", key="same", status=200)["record"] == first["record"]
    # Stored history: corrupt -> 409, unsupported version -> 422, unknown -> 404; never rewritten.
    comparison_id = first["record"]["comparisonId"]
    stored = backend.store.get("hardwareComparison", comparison_id)
    corrupt = copy.deepcopy(stored)
    corrupt["record"]["rows"][0]["status"] = "different"
    backend.store.put("hardwareComparison", comparison_id, corrupt)
    assert backend.get(comparison_id, status=409)["code"] == "HARDWARE_COMPARISON_RECORD_INVALID"
    corrupt["recordDigest"] = H(canonical(corrupt["record"]).encode())
    backend.store.put("hardwareComparison", comparison_id, corrupt)
    assert backend.get(comparison_id, status=409)["code"] == "HARDWARE_COMPARISON_RECORD_INVALID"
    newer = copy.deepcopy(stored)
    newer["record"]["schemaVersion"] = "xverse.hardware-comparison/2.0"
    backend.store.put("hardwareComparison", comparison_id, newer)
    assert backend.get(comparison_id, status=422)["code"] == "HARDWARE_COMPARISON_UNSUPPORTED"
    backend.store.put("hardwareComparison", comparison_id, stored)
    assert backend.get(comparison_id)["record"] == first["record"]
    assert backend.get("hwcmp-unknown", status=404)["code"] == "NOT_FOUND"


def test_comparison_and_recheck_never_execute_or_reach_tools(backend, stand_in, monkeypatch):
    calls = []
    for name in ("Popen", "run", "call", "check_call", "check_output"):
        monkeypatch.setattr(subprocess, name, lambda *a, _n=name, **k: calls.append(_n) or pytest.fail("process"))
    for name in ("system", "execv", "execve", "posix_spawn", "fork"):
        if hasattr(os, name):
            monkeypatch.setattr(os, name, lambda *a, _n=name, **k: calls.append(_n) or pytest.fail("process"))
    run_id = stand_in["runs"]["negative"]
    bundle = backend.import_report(external(backend.result(run_id)))
    view = backend.compare(run_id, bundle["record"]["bundleId"], run_case="irq-disconnected")
    backend.get(view["record"]["comparisonId"])
    assert calls == [] and backend.app.state.studio.runs.installed_providers in (None, {})


def test_openapi_publishes_the_closed_comparison_routes(backend):
    spec = backend.client.get("/api/v1/openapi.json").json()
    post = spec["paths"][COMPARISONS]["post"]
    assert post["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/HardwareComparisonRequest"}
    body = spec["components"]["schemas"]["HardwareComparisonRequest"]
    assert body["additionalProperties"] is False and set(body["required"]) == {"runId", "bundleId", "mappings", "fields"}
    assert spec["paths"][COMPARISONS + "/{comparisonId}"]["get"]["responses"]["200"]["content"]["application/json"][
        "schema"] == {"$ref": "#/components/schemas/HardwareComparisonView"}
    text = json.dumps(spec)
    refs = {item.split('"')[0] for item in text.split('"$ref": "#/components/schemas/')[1:]}
    assert refs <= set(spec["components"]["schemas"])


# ----------------------------------------------------------------------- FRESH NATIVE

def test_fresh_native_runs_compare_equal_to_synthetic_normalized_reports(tmp_path, monkeypatch):
    """FRESH NATIVE (actual Renode + Verilator RTL) vs SYNTHETIC EXTERNAL reports asserting the same
    identities: both reference cases compare equal for all seven fields, and a one-word synthetic
    difference is detected against the real RTL observation."""
    from test_renode_verilator_execution import applied_project, preflight, serving, start, terminal, wait_run

    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        out = {}
        for case_id in ("poll-and-irq", "irq-disconnected"):
            ready = preflight(client, applied_project(client, build, case_id))
            assert ready["status"] == "ready", ready["diagnostics"]
            accepted = start(client, ready, "fresh-cmp-" + case_id)
            final = wait_run(client, accepted["runId"], terminal, timeout=60)
            assert final["state"] == "stopped" and final["cleanup"] == "complete", final
            result = client.get(RESULT.format(accepted["runId"])).json()
            assert [s["raw"] for s in result["capture"]["data"]["snapshots"]] == [ORACLE[case_id]] * 2
            views = []
            for index, words in enumerate((ORACLE[case_id], {**ORACLE[case_id], "ipStatus": 3})):
                imported = client.post(IMPORTS, json=external(result, words=words),
                                       headers={"Idempotency-Key": f"fresh-import-{case_id}-{index}"})
                assert imported.status_code == 201, imported.text
                response = client.post(COMPARISONS, headers={"Idempotency-Key": f"fresh-cmp-{case_id}-{index}"},
                                       json={"runId": accepted["runId"], "bundleId": imported.json()["record"]["bundleId"],
                                             "fields": FIELDS,
                                             "mappings": [{"runCaseId": case_id, "externalCaseId": case_id, "phase": p}
                                                          for p in PHASES]})
                assert response.status_code == 201, response.text
                views.append(response.json())
            out[case_id] = (accepted["runId"], result, views)
        return out

    out = serving(tmp_path, monkeypatch, body)
    for case_id, (run_id, result, (equal, different)) in out.items():
        validator().validate(equal)
        validator().validate(different)
        assert equal["record"]["overallStatus"] == "equal-for-selected-functional-fields", case_id
        assert equal["record"]["sources"]["native"]["captureDigest"] == result["capture"]["byteDigest"]
        assert equal["record"]["sourceStates"]["native"] == {"availability": "available", "integrity": "valid",
                                                             "completeness": "complete", "reasonCodes": []}
        expected_verdict = "pass" if case_id == "poll-and-irq" else "fail"
        for row in equal["record"]["rows"]:
            assert row["firmwareVerdicts"] == {"native": expected_verdict, "external": expected_verdict,
                                               "status": "equal"}
            assert row["caseAssessments"] == {"native": "pass", "external": "pass"}
        assert different["record"]["overallStatus"] == "different"
        assert different["record"]["reasonCodes"] == ["FIELD_DIFFERENCE"]
        assert {item["name"]: item["native"] for item in different["record"]["rows"][1]["fields"]} == ORACLE[case_id]


def test_identical_retry_returns_the_stored_record_even_when_sources_became_unresolvable(backend, stand_in):
    """T8-02 repair, the reproduced case: the idempotency lookup precedes any source read. An identical
    retry returns 200 with the same original and a freshly degraded current projection, never 404/409."""
    run_id = stand_in["runs"]["negative"]
    bundle_id = backend.import_report(external(backend.result(run_id)))["record"]["bundleId"]
    original = backend.compare(run_id, bundle_id, run_case="irq-disconnected", key="K")
    # The source run becomes unresolvable: its run record is gone.
    with backend.store.tx() as db:
        db.execute("DELETE FROM records WHERE kind='run' AND id=?", (run_id,))
    assert backend.client.get(RESULT.format(run_id)).status_code == 404
    retry = backend.compare(run_id, bundle_id, run_case="irq-disconnected", key="K", status=200)
    assert retry["record"] == original["record"] and retry["recordDigest"] == original["recordDigest"]
    assert retry["current"]["sources"]["native"] == {"availability": "unavailable", "integrity": "unavailable",
                                                     "completeness": "unknown",
                                                     "reasonCodes": ["NATIVE_SOURCE_UNAVAILABLE"]}
    assert retry["current"]["status"] == "indeterminate"
    # The import record also becomes invalid history: the identical retry still answers 200.
    stored = backend.store.get("hardwareEvidenceImport", bundle_id)
    stored["recordDigest"] = "sha256:" + "1" * 64
    backend.store.put("hardwareEvidenceImport", bundle_id, stored)
    retry = backend.compare(run_id, bundle_id, run_case="irq-disconnected", key="K", status=200)
    assert retry["record"] == original["record"]
    assert retry["current"]["integrity"] == "invalid"
    assert retry["current"]["sources"]["external"]["reasonCodes"] == ["EXTERNAL_SOURCE_INTEGRITY_INVALID"]
    # A changed body under the same key still conflicts; a NEW request needs resolvable sources (404).
    assert backend.compare(run_id, bundle_id, run_case="irq-disconnected", key="K", fields=["stage"],
                           status=409)["code"] == "IDEMPOTENCY_CONFLICT"
    assert backend.compare(run_id, bundle_id, run_case="irq-disconnected", key="new", status=404)["code"] == "NOT_FOUND"


def test_unsupported_retained_native_schema_is_retained_indeterminate(backend, stand_in, monkeypatch):
    """T8-06 decision: a known hardware run whose retained evidence declares a schema version this Studio
    cannot read is a source-integrity condition (indeterminate), not a malformed request (422). The
    reader's RTL_PROFILE_UNSUPPORTED refusal is injected (SYNTHETIC fault) because forging an unsupported
    annotation version requires rewriting the hash-chained Argus stream."""
    from xverse_studio.hardware_verification import reader as hw_reader

    run_id = stand_in["runs"]["positive"]
    bundle_id = backend.import_report(external(backend.result(run_id)))["record"]["bundleId"]
    monkeypatch.setattr(hw_reader, "build_hardware_result",
                        lambda *a, **k: (_ for _ in ()).throw(hw_reader.result_problem("RTL_PROFILE_UNSUPPORTED")))
    view = backend.compare(run_id, bundle_id, run_case="poll-and-irq")
    record = view["record"]
    assert record["overallStatus"] == "indeterminate"
    assert record["sourceStates"]["native"]["reasonCodes"] == ["NATIVE_SOURCE_INTEGRITY_INVALID"]
    assert record["sources"]["native"]["captureDigest"] is None and record["sources"]["native"]["caseId"] == "poll-and-irq"
    assert {row["caseAssessments"]["native"] for row in record["rows"]} == {"indeterminate"}
