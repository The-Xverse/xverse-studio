"""Hardware verification evidence readers through the real Studio HTTP boundary.

Section STV-T002 (below): the pre-run original enrolled build receipt / source provenance
GET, on an actual enrollment of the qualified reference bundle. No project, run, permit or
evidence store participates.

Section STV-T006 (after it): the separate provider hardware Argus source, the typed
`xverse.hardware-result/1.0` reducer and GET /api/v1/runs/{runId}/hardware-result. Evidence classes
are kept explicit in every test name/docstring:

- REAL NATIVE BYTES: the original capture.json files retained by the platform native direct
  qualification (actual Renode + Verilator runs), read unchanged from
  `$RTL_QUALIFICATION_DIR/direct/<case>/` (interim fallback `$RTL_BUNDLE/../qualification`). Their
  digests are computed at run time and must equal that qualification's own verification receipt;
  the test source contains no digest literal.
- STAND-IN LIFECYCLE: real launcher enrollment, existing preflight/run/command routes, the real
  persistent owner, public Maestro service (its real lifecycle Argus root) and OwnedChild, with the
  STV-T004 protocol-equivalent Python stand-in child publishing SYNTHETIC oracle capture words.
- SYNTHETIC: hand-built or mutated documents; each says so.
- FRESH NATIVE: actual Studio runs of the enrolled Renode apphost (amendment A-001 environment)
  through the real routes, owner, public Maestro and both Argus sources.
"""

from __future__ import annotations

import base64
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import time

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from xverse.argus import EvidenceLimits, EvidenceStore

from xverse_studio.api.app import create_app
from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.providers.descriptors import UnavailableProvider
from xverse_studio.providers.renode_verilator import installed_binding
from xverse_studio.hardware_verification import reader as hw_reader
from xverse_studio.hardware_verification.models import HardwareClocks, HardwareResult
from xverse_studio.providers.renode_verilator import evidence, execution
from xverse_studio.providers.renode_verilator.enrollment import derive_native_identities, enroll
from xverse_studio.storage.core import Problem

ENV = {name: os.environ.get(name) for name in ("RENODE_ROOT", "RTL_BUNDLE", "RTL_TRUST_CANDIDATE", "PLATFORM_WT")}
pytestmark = pytest.mark.skipif(
    not all(ENV.values()), reason="Requires the qualified RTL bundle, trust candidate, Renode root and platform 024 (env.sh)."
)
RENODE = Path(ENV["RENODE_ROOT"] or "/nonexistent")
BUNDLE = Path(ENV["RTL_BUNDLE"] or "/nonexistent")
TRUST = Path(ENV["RTL_TRUST_CANDIDATE"] or "/nonexistent")
CONTRACTS = Path(ENV["PLATFORM_WT"] or "/nonexistent") / "specs/024-rtl-verification-studio/contracts"
ROUTE = "/api/v1/providers/renode.verilator/enrollments/{}/artifacts/{}"
FILES = {"build-receipt": "build-receipt.json", "source-provenance": "reference-provenance.json"}


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def login(app):
    client = TestClient(app, base_url="http://testserver")
    client.headers["Origin"] = "http://testserver"
    client.__enter__()
    response = client.post("/api/v1/session", json={"bootstrapToken": "test-bootstrap"})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
    return client


@pytest.fixture
def studio(tmp_path):
    """Actual enrollment installed through the provider seam, plus an authenticated client."""
    trust = tmp_path / "operator" / "trust.json"
    trust.parent.mkdir()
    shutil.copyfile(TRUST, trust)
    with ExitStack() as stack:
        prepared = stack.enter_context(prepare_root(tmp_path / "data"))
        anchor = stack.enter_context(own_root(prepared))
        enrollment = enroll(anchor, renode_root=RENODE, bundle_root=BUNDLE, trust_record=trust)
        app = create_app(tmp_path / "data", allowed_hosts=["testserver"], bootstrap_token="test-bootstrap",
                         installed_providers={"renode.verilator": installed_binding(enrollment)})
        client = login(app)
        stack.callback(client.__exit__, None, None, None)
        build = enrollment.hardware_verification()["enrolledBuilds"][0]
        yield {"client": client, "enrollment": enrollment, "build": build, "trust": trust, "tmp": tmp_path,
               "set": enrollment.enrollment_set_digest}


def read(studio, kind, **query):
    params = {"enrollmentSetDigest": studio["set"], **query}
    return studio["client"].get(ROUTE.format(studio["build"]["enrollmentId"], kind), params=params)


def schema():
    document = json.loads((CONTRACTS / "enrollment.schema.json").read_text())
    return Draft202012Validator({"$schema": document["$schema"], "$defs": document["$defs"],
                                 "$ref": "#/$defs/artifactReadResponse"})


# ===================================================================================
# STV-T002 — pre-run original enrolled receipt / provenance read
# ===================================================================================

@pytest.mark.parametrize("kind,member", [("build-receipt", "buildReceipt"), ("source-provenance", "sourceProvenance")])
def test_returns_only_original_member_bytes_in_the_bounded_envelope(studio, kind, member):
    response = read(studio, kind)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert len(response.content) <= 1_400_000
    body = response.json()
    schema().validate(body)
    original = (BUNDLE / FILES[kind]).read_bytes()
    assert base64.b64decode(body["contentBase64"], validate=True) == original
    assert base64.b64encode(original).decode() == body["contentBase64"]
    assert body == {
        "schemaVersion": "xverse.rtl-enrollment-artifact/1.0", "providerId": "renode.verilator",
        "enrollmentId": studio["build"]["enrollmentId"], "enrollmentSetDigest": studio["set"], "artifactKind": kind,
        "artifact": {**studio["build"][member], "fileName": FILES[kind], "mediaType": "application/json"},
        "encoding": "base64", "contentBase64": body["contentBase64"]}
    assert body["artifact"]["sha256"] == H(original) and body["artifact"]["sizeBytes"] == len(original)
    for private in (studio["tmp"], RENODE, BUNDLE, TRUST):
        assert str(private) not in response.text


@pytest.mark.parametrize("kind", ["firmware", "model", "firmware.elf", "libVtop.so", "trust-record", "bundle-manifest",
                                  "runtime", "Build-Receipt", "build-receipt.json"])
def test_executable_trust_and_unknown_kinds_are_refused(studio, kind):
    response = read(studio, kind)
    assert response.status_code == 422 and response.json()["code"] == "REQUEST_INVALID"
    assert "contentBase64" not in response.text


@pytest.mark.parametrize("path", [
    "/api/v1/providers/renode.verilator/enrollments/{id}/artifacts/..%2Ffirmware.elf",
    "/api/v1/providers/renode.verilator/enrollments/{id}/artifacts/build-receipt/../../firmware.elf",
    "/api/v1/providers/renode.verilator/enrollments/{id}/artifacts/%2Fetc%2Fpasswd",
    "/api/v1/providers/autoverse/enrollments/{id}/artifacts/build-receipt",
])
def test_host_paths_and_other_providers_never_resolve(studio, path):
    response = studio["client"].get(path.format(id=studio["build"]["enrollmentId"]),
                                    params={"enrollmentSetDigest": studio["set"]})
    assert response.status_code in (404, 422)
    assert "contentBase64" not in response.text and "root:" not in response.text


def test_stale_or_unknown_selection_and_malformed_queries(studio):
    stale = read(studio, "build-receipt", enrollmentSetDigest="sha256:" + "1" * 64)
    assert (stale.status_code, stale.json()["code"]) == (409, "RTL_INSTALLATION_CHANGED")
    unknown = studio["client"].get(ROUTE.format("rtl-enrollment-" + "2" * 64, "build-receipt"),
                                   params={"enrollmentSetDigest": studio["set"]})
    assert (unknown.status_code, unknown.json()["code"]) == (404, "RTL_ARTIFACT_UNAVAILABLE")
    base = ROUTE.format(studio["build"]["enrollmentId"], "build-receipt")
    for query in ("", f"?enrollmentSetDigest={studio['set']}&enrollmentSetDigest={studio['set']}",
                  f"?enrollmentSetDigest={studio['set']}&path=/etc/passwd", "?enrollmentSetDigest=sha256:abc",
                  f"?enrollmentsetdigest={studio['set']}"):
        response = studio["client"].get(base + query)
        assert (response.status_code, response.json()["code"]) == (422, "REQUEST_INVALID"), query
    malformed = studio["client"].get(ROUTE.format("rtl-enrollment-XYZ", "build-receipt"),
                                     params={"enrollmentSetDigest": studio["set"]})
    assert (malformed.status_code, malformed.json()["code"]) == (422, "REQUEST_INVALID")


def test_existing_authentication_and_host_policy_apply(studio):
    path = ROUTE.format(studio["build"]["enrollmentId"], "build-receipt") + "?enrollmentSetDigest=" + studio["set"]
    client = studio["client"]
    anonymous = TestClient(client.app, base_url="http://testserver")
    assert anonymous.get(path).json()["code"] == "UNAUTHORIZED"
    assert client.get(path, headers={"Host": "evil.example"}).status_code == 403
    assert client.get(path, headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.post(path).status_code == 405


def test_changed_trust_record_latches_the_reader(studio):
    trust = studio["trust"]
    original = trust.read_bytes()
    trust.write_bytes(original + b" ")
    changed = read(studio, "build-receipt")
    assert (changed.status_code, changed.json()["code"]) == (409, "RTL_INSTALLATION_CHANGED")
    trust.write_bytes(original)
    assert read(studio, "source-provenance").json()["code"] == "RTL_INSTALLATION_CHANGED"
    trust.unlink()
    assert read(studio, "build-receipt").status_code == 409


def test_tampered_retained_member_is_a_mismatch_not_a_partial_read(studio):
    staged = studio["enrollment"].staged_directory / "reference-provenance.json"
    staged.write_bytes(staged.read_bytes().replace(b"{", b"{ ", 1))
    response = read(studio, "source-provenance")
    assert (response.status_code, response.json()["code"]) == (409, "RTL_ARTIFACT_MISMATCH")
    assert "contentBase64" not in response.text
    # The observed mutation latches every later read of this enrollment.
    assert read(studio, "build-receipt").json()["code"] == "RTL_ARTIFACT_MISMATCH"


def test_lost_retained_member_is_a_changed_installation(studio):
    (studio["enrollment"].staged_directory / "build-receipt.json").unlink()
    response = read(studio, "build-receipt")
    assert (response.status_code, response.json()["code"]) == (409, "RTL_INSTALLATION_CHANGED")


def test_envelope_limit_is_enforced_before_returning_bytes(studio, monkeypatch):
    enrollment = studio["enrollment"]
    reference = dict(studio["build"]["buildReceipt"])
    monkeypatch.setattr(enrollment, "read_original_member", lambda *_args: (reference, b"{}" * 600_000))
    response = read(studio, "build-receipt")
    assert (response.status_code, response.json()["code"]) == (413, "RTL_LIMIT_EXCEEDED")
    assert "contentBase64" not in response.text


def test_read_has_no_process_or_mutation_effect(studio, monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("the pre-run read attempted a process")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(os, "fork", forbidden)
    before = sorted(str(p.relative_to(studio["tmp"])) for p in (studio["tmp"] / "data").rglob("*")
                    if "studio.sqlite" not in p.name)
    assert read(studio, "build-receipt").status_code == 200
    after = sorted(str(p.relative_to(studio["tmp"])) for p in (studio["tmp"] / "data").rglob("*")
                   if "studio.sqlite" not in p.name)
    assert before == after


def test_unenrolled_or_unavailable_provider_has_no_fabricated_receipt(tmp_path):
    identifier = "rtl-enrollment-" + "3" * 64
    for installed in (None, {"renode.verilator": UnavailableProvider("renode.verilator", "RTL_ARTIFACT_MISMATCH")}):
        app = create_app(tmp_path / str(bool(installed)), allowed_hosts=["testserver"],
                         bootstrap_token="test-bootstrap", installed_providers=installed)
        client = login(app)
        try:
            response = client.get(ROUTE.format(identifier, "build-receipt"),
                                  params={"enrollmentSetDigest": "sha256:" + "4" * 64})
            assert (response.status_code, response.json()["code"]) == (404, "RTL_ARTIFACT_UNAVAILABLE")
        finally:
            client.__exit__(None, None, None)


def test_openapi_publishes_the_closed_read_contract(studio):
    spec = studio["client"].get("/api/v1/openapi.json").json()
    operation = spec["paths"]["/api/v1/providers/renode.verilator/enrollments/{enrollmentId}/artifacts/{artifactKind}"]
    assert list(operation) == ["get"]
    assert operation["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/EnrollmentArtifactResponse")
    response = spec["components"]["schemas"]["EnrollmentArtifactResponse"]
    assert response["additionalProperties"] is False
    assert set(response["required"]) == {"schemaVersion", "providerId", "enrollmentId", "enrollmentSetDigest",
                                         "artifactKind", "artifact", "encoding", "contentBase64"}


# ===================================================================================
# STV-T006 — hardware Argus source, typed reducer and GET hardware-result
# ===================================================================================

QUALIFICATION = Path(os.environ.get("RTL_QUALIFICATION_DIR") or BUNDLE.parent / "qualification")
RESULT_ROUTE = "/api/v1/runs/{}/hardware-result"
ORACLE = {"poll-and-irq": {"verdictWord": 0x600D600D, "irqCount": 1, "mailboxResult": 0x23456789, "stage": 8,
                           "ipStatus": 2, "ipResult": 0x23456789, "pending": 0},
          "irq-disconnected": {"verdictWord": 0xBAD00008, "irqCount": 0, "mailboxResult": 1, "stage": 6,
                               "ipStatus": 2, "ipResult": 0x23456789, "pending": 1}}


def qualification_receipt():
    receipt = json.loads((QUALIFICATION / "verification-receipt.json").read_bytes())
    if os.environ.get("RTL_QUALIFICATION_DIR"):
        assert receipt["qualificationId"] == QUALIFICATION.name  # evidence/<qid>
    return receipt


def real_capture(case_id):
    """Original native bytes; their run-time digest must equal the qualification receipt's witness."""
    data = (QUALIFICATION / "direct" / case_id / "capture.json").read_bytes()
    [witness] = [item["capture"] for item in qualification_receipt()["directCases"] if item["caseId"] == case_id]
    assert (H(data), len(data)) == (witness["sha256"], witness["sizeBytes"]), "the qualification capture changed"
    return data


def qualification_identity(case_id):
    """Frozen native-test identity rebuilt independently from the qualification context (not the capture)."""
    context = json.loads((QUALIFICATION / "direct/context.json").read_bytes())
    qualification_id = qualification_receipt()["qualificationId"]
    assert context["qualificationId"] == qualification_id
    identity = derive_native_identities(context["inputs"], qualification_id, case_id, context["nonces"][case_id])
    return {**identity, "caseId": case_id, "contractRef": hw_reader.CONTRACT_REF}


# -- pure reducer over REAL NATIVE BYTES ---------------------------------------------------------

@pytest.mark.parametrize("case_id,verdict", [("poll-and-irq", "pass"), ("irq-disconnected", "fail")])
def test_real_native_capture_reduces_to_the_fixed_case_oracle(case_id, verdict):
    """REAL NATIVE BYTES: exact positive pass; expected-negative is firmware FAIL with case PASS."""
    data = real_capture(case_id)
    value = execution.parse_capture(data)
    identity = qualification_identity(case_id)
    assert all(value[key] == identity[key] for key in hw_reader.IDENTITY_FIELDS)
    assert value["captureNonce"] == identity["captureNonce"]
    assert hw_reader.reduce_capture(case_id, "verified", value) == (verdict, "pass", [])
    assert [s["requestedVirtualTimeNs"] for s in value["snapshots"]] == [100000000, 110000000]


def test_real_native_capture_against_the_other_oracle_is_a_complete_mismatch():
    """REAL NATIVE BYTES judged by the other case's fixed oracle: complete unequal -> fail, never pass."""
    negative = execution.parse_capture(real_capture("irq-disconnected"))
    positive = execution.parse_capture(real_capture("poll-and-irq"))
    assert hw_reader.reduce_capture("poll-and-irq", "verified", negative) == (
        "fail", "fail", ["RTL_FIRMWARE_FAILED", "RTL_OBSERVATION_MISMATCH"])
    # An unexpected signature fails the negative test even though firmware reported PASS.
    assert hw_reader.reduce_capture("irq-disconnected", "verified", positive) == (
        "pass", "fail", ["RTL_OBSERVATION_MISMATCH"])


@pytest.mark.parametrize("field,value", [("pending", 0), ("mailboxResult", 0x23456789), ("irqCount", 1),
                                         ("stage", 8), ("ipResult", 0)])
def test_partial_negative_signature_is_not_an_expected_failure(field, value):
    """SYNTHETIC mutation of REAL NATIVE words: only the full negative signature passes the case."""
    capture = execution.parse_capture(real_capture("irq-disconnected"))
    capture["snapshots"][1]["raw"][field] = value
    verdict, assessment, codes = hw_reader.reduce_capture("irq-disconnected", "verified", capture)
    assert (verdict, assessment) == ("fail", "fail") and codes == ["RTL_OBSERVATION_MISMATCH"]


def test_verdict_word_decoding_and_run_level_precedence():
    """SYNTHETIC words: exact decode table; fail wins; pass only when both phases pass."""
    assert [hw_reader.decode_verdict(w) for w in (0x600D600D, 0xBAD00008, 0xBADFFFFF, 0xBAE00000, 0, 0x600D600C,
                                                  True, -1, 2 ** 32)] == [
        "pass", "fail", "fail", "unknown", "unknown", "unknown", "unknown", "unknown", "unknown"]
    def snap(word):
        return {"raw": {"verdictWord": word}}

    assert hw_reader.firmware_verdict([snap(0x600D600D), snap(0x600D600D)]) == "pass"
    assert hw_reader.firmware_verdict([snap(0x600D600D), snap(0)]) == "unknown"
    assert hw_reader.firmware_verdict([snap(0x600D600D), snap(0xBAD00001)]) == "fail"
    assert hw_reader.firmware_verdict([snap(0), snap(0xBAD00001)]) == "fail"


def test_invalid_missing_or_unavailable_capture_is_never_pass():
    """REAL NATIVE BYTES truncated/oversized (SYNTHETIC damage): decoding failure -> error, others indeterminate."""
    data = real_capture("poll-and-irq")
    for damaged in (data[:-7], data + b" " * 16384, data.replace(b'"verdictWord":1611489293', b'"verdictWord":1.0'),
                    data.replace(b"after-run", b"after-settle", 1), b'{"a":1,"a":2}'):
        with pytest.raises(execution.RunFailure) as error:
            execution.parse_capture(damaged)
        assert error.value.code == "RTL_RESULT_INVALID"
    assert hw_reader.reduce_capture("poll-and-irq", "malformed") == ("unknown", "error", ["RTL_RESULT_INVALID"])
    assert hw_reader.reduce_capture("poll-and-irq", "invalid") == ("unknown", "indeterminate",
                                                                   ["RTL_RESULT_IDENTITY_MISMATCH"])
    assert hw_reader.reduce_capture("poll-and-irq", "unavailable") == ("unknown", "indeterminate",
                                                                       ["RTL_ARTIFACT_UNAVAILABLE"])
    assert hw_reader.reduce_capture("irq-disconnected", "missing") == ("unknown", "indeterminate", [])


# -- pure identities, closed annotation and provenance shapes (SYNTHETIC) -------------------------

def test_source_and_artifact_identities_follow_the_contract_formulas():
    run_id = "run-0123"
    h = hashlib.sha256(run_id.encode()).hexdigest()[:32]
    assert evidence.source_id("lifecycle", run_id) == "lc-" + h
    assert evidence.source_id("hardware-verification", run_id) == "hw-" + h
    digest = "sha256:" + "a" * 64
    probe = hashlib.sha256(json.dumps([run_id, "capture.json", digest], sort_keys=True,
                                      separators=(",", ":")).encode()).hexdigest()[:32]
    assert evidence.artifact_id(run_id, "capture.json", digest) == "a-" + probe
    data = Path("/data")
    assert evidence.lifecycle_root(data, run_id) == data / "platform-runtime/renode.verilator/service/run-0123.argus"
    assert evidence.hardware_root(data, run_id) == data / "platform-runtime/renode.verilator/run-0123.hardware.argus"


def _extension(**changes):
    value = {"version": "1.0", "stage": "initialized", "runId": "run-1", "snapshotId": "snap-1",
             "planDigest": "sha256:" + "1" * 64, "inputSemanticDigest": "sha256:" + "2" * 64,
             "contractRef": hw_reader.CONTRACT_REF, "providerId": "renode.verilator", "providerVersion": "0.1.0",
             "implementationDigest": "sha256:" + "3" * 64, "installationDigest": "sha256:" + "4" * 64,
             "captureDigest": None, "provenanceDigest": None, "controlOperationId": None,
             "controlObservedElapsedNs": None, "artifacts": [], "reasonCodes": []}
    value.update(changes)
    return value


@pytest.mark.parametrize("changes,token", [
    ({"extra": 1}, "EXTENSION_FIELDS"), ({"version": "2.0"}, "EXTENSION_VERSION"),
    ({"stage": "finished"}, "EXTENSION_STAGE"), ({"controlOperationId": "op-1"}, "EXTENSION_CONTROL"),
    ({"controlOperationId": "op-1", "controlObservedElapsedNs": "012"}, "EXTENSION_CONTROL"),
    ({"reasonCodes": ["RTL_PASSED"]}, "EXTENSION_REASONS"),
    ({"reasonCodes": ["RTL_CANCELLED", "RTL_CANCELLED"]}, "EXTENSION_REASONS"),
    ({"artifacts": [{"artifactId": "a-" + "0" * 32, "sha256": "sha256:" + "0" * 64, "sizeBytes": True,
                     "role": "capture"}]}, "EXTENSION_ARTIFACTS"),
    ({"captureDigest": "sha256:0"}, "EXTENSION_DIGEST"), ({"providerVersion": "0.2.0"}, "EXTENSION_PROVIDER"),
    ({"snapshotId": "x" * 129}, "EXTENSION_IDENTIFIER"),
])
def test_closed_annotation_extension_rejects_unknown_or_malformed_content(changes, token):
    with pytest.raises(ValueError, match=token):
        evidence.validate_extension(_extension(**changes))


def test_annotation_extension_byte_bound():
    artifacts = [{"artifactId": "a-" + str(i) * 32, "sha256": "sha256:" + str(i) * 64, "sizeBytes": 1,
                  "role": role} for i, role in enumerate(evidence.ARTIFACT_ROLES)]
    full = _extension(artifacts=artifacts, reasonCodes=list(evidence.REASON_CODES[:16]),
                      controlOperationId="o" * 128, controlObservedElapsedNs="9" * 32)
    assert len(evidence.C(full)) <= 4096
    evidence.validate_extension(full)


def test_large_decimal_ticks_round_trip_exactly_and_requested_time_is_never_observed():
    """SYNTHETIC clocks: decimal strings survive the closed model; requested durations stay unobserved."""
    clocks = {"host": {"domain": "host-monotonic-elapsed", "unit": "ns", "origin": "backend-task-entry",
                       "finalObservationValue": "18446744073709551617"},
              "requestedVirtual": dict(evidence.REQUESTED_VIRTUAL),
              "rtl": {**evidence.RTL_CLOCK, "vcdTimescale": "1 ns", "lastCycle": "9007199254740993"}}
    model = HardwareClocks.model_validate(clocks, strict=True)
    assert json.loads(model.model_dump_json()) == clocks
    for bad in ({**clocks, "requestedVirtual": {**clocks["requestedVirtual"], "observed": True}},
                {**clocks, "requestedVirtual": {**clocks["requestedVirtual"], "afterRun": 100000000}},
                {**clocks, "rtl": {**clocks["rtl"], "vcdTimescale": None}},
                {**clocks, "rtl": {**clocks["rtl"], "lastCycle": "0100"}},
                {**clocks, "host": {**clocks["host"], "finalObservationValue": 5}}):
        with pytest.raises(Exception):
            HardwareClocks.model_validate(bad, strict=True)


def _provenance_inputs():
    receipt = (BUNDLE / "build-receipt.json").read_bytes()
    source = (BUNDLE / "reference-provenance.json").read_bytes()
    baselines = {"platform": evidence.Baseline("a" * 40), "studio": evidence.Baseline("b" * 40, "sha256:" + "c" * 64),
                 "reference": evidence.Baseline("d" * 40)}
    artifacts = {"firmwareDigest": "sha256:" + "1" * 64, "modelDigest": "sha256:" + "2" * 64,
                 "installationDigest": "sha256:" + "3" * 64, "rtlSourceDigest": "sha256:" + "4" * 64,
                 "functionalConfigDigest": "sha256:" + "5" * 64, "buildReceiptDigest": H(receipt),
                 "sourceProvenanceDigest": H(source)}
    return dict(run_id="run-1", snapshot_id="snap-1", implementation_digest="sha256:" + "6" * 64,
                baselines=baselines, receipt_bytes=receipt, source_provenance_bytes=source, artifacts=artifacts,
                generated_script_digest=None, launch_digest=None, host_final_elapsed_ns=None)


def test_provenance_document_is_closed_schema_exact_and_keeps_historical_nulls():
    """Original receipt/source-provenance bytes from the bundle; SYNTHETIC run identities."""
    from jsonschema import Draft202012Validator

    data = evidence.build_provenance(**_provenance_inputs())
    value = json.loads(data)
    Draft202012Validator(json.loads((CONTRACTS / "provenance.schema.json").read_text())).validate(value)
    assert data == evidence.C(value) and len(data) <= 65536
    # Never reached preparation/acquisition -> null, never a zero digest or regenerated value.
    assert value["generatedScriptDigest"] is None and value["launchDigest"] is None
    assert value["clocks"]["host"]["finalObservationValue"] is None
    assert value["clocks"]["requestedVirtual"] == {"unit": "ns", "afterRun": "100000000",
                                                   "afterSettle": "110000000", "observed": False}
    assert value["clocks"]["rtl"]["configuredHz"] == 1000000 and value["clocks"]["rtl"]["lastCycle"] is None
    receipt = json.loads((BUNDLE / "build-receipt.json").read_bytes())
    assert value["tools"] == receipt["tools"]
    changed = _provenance_inputs()
    changed["artifacts"]["buildReceiptDigest"] = "sha256:" + "9" * 64
    with pytest.raises(evidence.HardwareEvidenceError):
        evidence.build_provenance(**changed)


# -- Studio baseline from git metadata files only (SYNTHETIC repositories; git used as test oracle) --

def test_checkout_baseline_clean_dirty_staged_and_packed_follow_git(tmp_path):
    repo = git_repository(tmp_path / "repo")
    head = git("rev-parse", "HEAD", cwd=repo).decode().strip()
    assert evidence.checkout_baseline(repo) == evidence.Baseline(head, None)
    seen = set()
    for change in ("unstaged", "staged", "deleted", "mode", "link"):
        if change == "unstaged":
            (repo / "dir" / "b.py").write_bytes(b"print(2)\n")
        elif change == "staged":
            git("add", "dir/b.py", cwd=repo)
        elif change == "deleted":
            (repo / "a.txt").unlink()
        elif change == "mode":
            (repo / "run.sh").chmod(0o644)
        else:
            (repo / "link").unlink()
            (repo / "link").symlink_to("dir.txt")
        assert git("status", "--porcelain", "--untracked-files=no", cwd=repo) != b""
        baseline = evidence.checkout_baseline(repo)
        assert baseline.revision == head and baseline.dirty_diff_digest is not None
        assert baseline.dirty_diff_digest not in seen  # each distinct dirty state has its own identity
        seen.add(baseline.dirty_diff_digest)
    git("reset", "-q", "--hard", cwd=repo)
    (repo / "untracked.txt").write_bytes(b"outside the tracked baseline")
    assert evidence.checkout_baseline(repo) == evidence.Baseline(head, None)
    git("gc", "-q", cwd=repo)  # HEAD commit and refs now packed
    assert not (repo / ".git/refs/heads/main").exists()
    assert evidence.checkout_baseline(repo) == evidence.Baseline(head, None)
    worktree = tmp_path / "linked"
    git("worktree", "add", "-q", str(worktree), "HEAD", cwd=repo)  # `.git` is a gitdir file
    assert evidence.checkout_baseline(worktree) == evidence.Baseline(head, None)


def test_checkout_baseline_undetermined_is_explicit_never_invented(tmp_path, monkeypatch):
    repo = git_repository(tmp_path / "repo")
    (repo / ".git/HEAD").write_bytes(b"ref: refs/heads/missing\n")
    with pytest.raises(evidence.BaselineUndetermined, match="REF_UNRESOLVED"):
        evidence.checkout_baseline(repo)
    git("checkout", "-q", "-f", "main", cwd=repo)
    index = repo / ".git/index"
    index.write_bytes(index.read_bytes()[:-1] + b"\x00")
    with pytest.raises(evidence.BaselineUndetermined, match="INDEX_INVALID"):
        evidence.checkout_baseline(repo)
    # No revision source at all: (None, reason); provenance then stays unretained.
    import xverse_studio

    monkeypatch.setattr(evidence, "_STUDIO_CACHE", {})
    monkeypatch.setattr(xverse_studio, "__file__", str(tmp_path / "nowhere/xverse_studio/__init__.py"))
    assert evidence.studio_baseline() == (None, "STUDIO_BASELINE_NO_REVISION_SOURCE")


def test_studio_baseline_seam_overrides_derivation(monkeypatch):
    known = evidence.Baseline("e" * 40, "sha256:" + "f" * 64)
    monkeypatch.setattr(evidence, "_STUDIO_CACHE", {})
    with evidence.override_studio_baseline(known):
        assert evidence.studio_baseline() == (known, None)
    derived, reason = evidence.studio_baseline()
    assert reason is None and derived == evidence.checkout_baseline(STUDIO_ROOT)
    with pytest.raises(TypeError):
        with evidence.override_studio_baseline({"revision": "e" * 40}):
            pass


# -- STAND-IN LIFECYCLE: actual launcher, routes, owner, public Maestro, two Argus sources ---------

STUDIO_ROOT = Path(__file__).resolve().parents[2]


def git(*args, cwd):
    """Test-side ground truth only; the backend never executes git."""
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True).stdout


def git_repository(root):
    root.mkdir()
    git("init", "-q", "-b", "main", cwd=root)
    git("config", "user.email", "t@example.invalid", cwd=root)
    git("config", "user.name", "t", cwd=root)
    (root / "a.txt").write_bytes(b"alpha\n")
    (root / "dir").mkdir()
    (root / "dir" / "b.py").write_bytes(b"print(1)\n")
    (root / "dir" / "z-x").write_bytes(b"z\n")
    (root / "dir.txt").write_bytes(b"sorts after the dir/ tree\n")
    (root / "run.sh").write_bytes(b"#!/bin/sh\n")
    (root / "run.sh").chmod(0o755)
    (root / "link").symlink_to("a.txt")
    git("add", "-A", cwd=root)
    git("commit", "-q", "-m", "c1", cwd=root)
    return root


@pytest.fixture(scope="module")
def stand_in(tmp_path_factory):
    """Three STAND-IN LIFECYCLE runs: positive and IRQ-negative completion, and a user stop.

    The hardware source is written by the real `execution.RunDriver._settle` call to
    `evidence.record_settled_run`; nothing is emulated. The Studio baseline is derived by the
    backend from this checkout's git metadata files (no override seam in use).
    """
    from test_renode_verilator_execution import (applied_project, control, fake_child, preflight, serving, start,
                                                 terminal, wait_run)

    tmp = tmp_path_factory.mktemp("stand-in")
    # Expected baseline of this checkout from metadata files, sampled like the backend does.
    baseline = evidence.checkout_baseline(STUDIO_ROOT)
    with pytest.MonkeyPatch.context() as patch:
        fake_child(tmp, patch, delay="0")

        def body(app, client):
            runs = app.state.studio.runs
            binding = runs.installed_providers["renode.verilator"]
            build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
            out = {"build": build, "runs": {}}
            for name, case_id in (("positive", "poll-and-irq"), ("negative", "irq-disconnected")):
                accepted = start(client, preflight(client, applied_project(client, build, case_id)), "hw-" + name)
                final = wait_run(client, accepted["runId"], terminal)
                response = client.get(RESULT_ROUTE.format(accepted["runId"]))
                out["runs"][name] = {"runId": accepted["runId"], "final": final, "status": response.status_code,
                                     "result": response.json(), "text": response.text,
                                     "platform": client.get(f"/api/v1/runs/{accepted['runId']}/platform").status_code}
            fake_child(tmp, patch, delay="30")
            accepted = start(client, preflight(client, applied_project(client, build, "poll-and-irq")), "hw-stop")
            running = wait_run(client, accepted["runId"], lambda r: r["state"] == "running")
            during = client.get(RESULT_ROUTE.format(accepted["runId"]))
            response = control(client, accepted["runId"], "stop", running["stateVersion"], "hw-stop-1")
            assert response.status_code == 202, response.text
            final = wait_run(client, accepted["runId"], terminal)
            out["runs"]["stopped"] = {"runId": accepted["runId"], "final": final, "during": during.json(),
                                      "duringStatus": during.status_code,
                                      "result": client.get(RESULT_ROUTE.format(accepted["runId"])).json()}
            out["unknown"] = client.get(RESULT_ROUTE.format("run-does-not-exist"))
            out["openapi"] = client.get("/api/v1/openapi.json").json()
            return out

        out = serving(tmp, patch, body)
    statuses = {item["runId"]: item["final"]["runtimeStatus"]["execution"]["hardwareEvidence"]
                for item in out["runs"].values()}
    out.update(data=tmp / "data", statuses=statuses, baseline=baseline)
    return out


def copied(stand_in, tmp_path):
    """An independent copy of the retained data root (the original stays untouched)."""
    target = tmp_path / "copy"
    shutil.copytree(stand_in["data"], target, symlinks=True)
    return target


def readback(data, installed=None):
    """A restarted backend on retained data: no enrollment, no simulator tools are consulted."""
    stack = ExitStack()
    prepared = stack.enter_context(prepare_root(data))
    stack.enter_context(own_root(prepared))
    app = create_app(data, allowed_hosts=["testserver"], bootstrap_token="test-bootstrap",
                     installed_providers=installed)
    client = login(app)
    stack.callback(client.__exit__, None, None, None)
    return stack, client, app


def get_result(data, run_id, installed=None):
    stack, client, _app = readback(data, installed)
    with stack:
        response = client.get(RESULT_ROUTE.format(run_id))
        return response.status_code, response.json()


def unlock(path):
    path.chmod(0o600)
    return path


def test_dual_sources_share_run_and_plan_with_distinct_ids_and_roles(stand_in):
    """STAND-IN LIFECYCLE (synthetic oracle words): both public sources, original identities, exact clocks."""
    item = stand_in["runs"]["positive"]
    run_id, result, final = item["runId"], item["result"], item["final"]
    assert item["status"] == 200 and stand_in["statuses"][run_id]["state"] == "complete"
    assert stand_in["statuses"][run_id]["provenance"] == "retained"
    HardwareResult.model_validate(result, strict=True)
    assert len(item["text"].encode()) <= 64 * 1024
    h = hashlib.sha256(run_id.encode()).hexdigest()[:32]
    assert result["sources"] == [
        {"sourceId": "lc-" + h, "role": "lifecycle", "availability": "available", "integrity": "valid",
         "recordedStatus": "complete", "assessedStatus": "complete"},
        {"sourceId": "hw-" + h, "role": "hardware-verification", "availability": "available", "integrity": "valid",
         "recordedStatus": "complete", "assessedStatus": "complete"}]
    lifecycle = EvidenceStore.read_run(evidence.lifecycle_root(stand_in["data"], run_id),
                                       limits=EvidenceLimits(**hw_reader.LIFECYCLE_LIMITS))
    hardware = EvidenceStore.read_run(evidence.hardware_root(stand_in["data"], run_id), limits=evidence.LIMITS)
    assert lifecycle.manifest["runId"] == hardware.manifest["runId"] == run_id
    assert lifecycle.manifest["plan"]["semanticDigest"] == hardware.manifest["plan"]["semanticDigest"]
    assert "sha256:" + hardware.manifest["plan"]["semanticDigest"]["value"] == result["planDigest"]
    assert result["planDigest"] != result["inputSemanticDigest"] == final["semanticDigest"]
    assert (result["firmwareVerdict"], result["caseAssessment"], result["expectedOutcome"]) == (
        "pass", "pass", "firmware-pass")
    assert result["execution"] == {"studioState": "stopped", "maestroState": "stopped", "childState": "released",
                                   "processExitCode": None, "exitCodeAvailability": "unsupported-by-public-handle",
                                   "stopReason": "completed", "cleanup": "released"}
    assert result["reasonCodes"] == [] and result["trace"]["status"] == "disabled"
    retained = (stand_in["data"] / "runs" / run_id / "hardware-capture.json").read_bytes()
    assert result["capture"]["byteDigest"] == H(retained) == final["runtimeStatus"]["execution"]["capture"]["byteDigest"]
    assert result["capture"]["data"] == json.loads(retained)
    # Exact clock facts: requested durations as decimal strings, configured 1 MHz, host elapsed separate.
    clocks = result["clocks"]
    assert clocks["requestedVirtual"] == {"unit": "ns", "afterRun": "100000000", "afterSettle": "110000000",
                                          "observed": False}
    assert clocks["rtl"]["configuredHz"] == 1000000 and clocks["rtl"]["lastCycle"] is None
    assert clocks["rtl"]["timestampMapping"] == "no-cross-domain-mapping" and clocks["rtl"]["vcdTimescale"] is None
    assert clocks["host"]["origin"] == "backend-task-entry"
    assert type(clocks["host"]["finalObservationValue"]) is str and int(clocks["host"]["finalObservationValue"]) > 0
    # Original identities and provenance, with private paths omitted.
    build, provenance = stand_in["build"], result["provenance"]
    assert result["rtlSourceDigest"] == build["rtlSourceDigest"]
    assert result["firmwareDigest"] == build["firmwareArtifact"]["sha256"]
    assert provenance["build"]["receipt"]["sha256"] == build["buildReceipt"]["sha256"]
    assert provenance["build"]["sourceProvenance"]["sha256"] == build["sourceProvenance"]["sha256"]
    assert provenance["baselines"]["studio"] == stand_in["baseline"].data()
    assert provenance["baselines"]["studio"]["revision"] == git("rev-parse", "HEAD", cwd=STUDIO_ROOT).decode().strip()
    assert (provenance["baselines"]["studio"]["dirtyDiffDigest"] is None) == (
        git("status", "--porcelain", "--untracked-files=no", cwd=STUDIO_ROOT) == b"")
    assert provenance["baselines"]["reference"] == {"revision": build["sourceRevision"], "dirtyDiffDigest": None}
    execution_facts = final["runtimeStatus"]["execution"]
    assert provenance["generatedScriptDigest"] == execution_facts["generatedScriptDigest"] is not None
    assert provenance["launchDigest"] == execution_facts["launchDigest"] is not None
    assert provenance["tools"] == json.loads((BUNDLE / "build-receipt.json").read_bytes())["tools"]
    for private in (str(stand_in["data"]), str(RENODE), str(BUNDLE), "/staging/", "/proc/"):
        assert private not in item["text"]
    assert item["platform"] == 200  # the existing /platform route reads the Maestro lifecycle source


def test_cpu_clock_and_functional_configuration_come_from_the_frozen_profile(stand_in):
    """STAND-IN LIFECYCLE: functionalConfigDigest binds the frozen 100 MIPS / 1 MHz profile facts."""
    stack, client, app = readback(copied(stand_in, Path(stand_in["data"]).parent / "profile-check"))
    with stack:
        run_id = stand_in["runs"]["positive"]["runId"]
        run = app.state.studio.runs.store.get("run", run_id)
        snapshot = app.state.studio.runs.store.get("snapshot", run["snapshotId"])
        profile = snapshot["configuration"]["effectiveConfiguration"]["profile"]
        assert profile["cpu"] == {"model": "cortex-m55", "endian": "little", "performanceMips": 100}
        assert profile["clock"]["ipHz"] == 1000000
        result = client.get(RESULT_ROUTE.format(run_id)).json()
        assert result["functionalConfigDigest"] == evidence.functional_config_digest(profile)


def test_hardware_annotations_follow_the_qualified_public_writer_recipe(stand_in):
    """STAND-IN LIFECYCLE: exact public annotation sequence, finalized complete only after settled bytes."""
    run_id = stand_in["runs"]["positive"]["runId"]
    root = evidence.hardware_root(stand_in["data"], run_id)
    reader = EvidenceStore.read_run(root, limits=evidence.LIMITS)
    records, _checkpoint = EvidenceStore.read_records(root, limits=evidence.LIMITS)
    assert list(records) == reader.records()
    assert [r["eventId"] for r in records] == ["hw-event-1", "hw-event-2", "hw-event-3"]
    assert [r["producerSequence"] for r in records] == [1, 2, 3]
    assert all(r["producerId"] == "renode.verilator" and r["eventKind"] == "annotation"
               and r["annotation"] == {"text": "RTL verification observation"}
               and "correlationId" not in r and "causationId" not in r for r in records)
    stages = [r["extensions"][evidence.NAMESPACE]["stage"] for r in records]
    assert stages == ["initialized", "capture-retained", "run-finalized"]
    assert all(len(evidence.C(r["extensions"][evidence.NAMESPACE])) <= 4096 for r in records)
    assert all(r["clocks"]["source"]["domain"] == "host-monotonic-elapsed" for r in records)
    first, retained = (records[0]["extensions"][evidence.NAMESPACE], records[1]["extensions"][evidence.NAMESPACE])
    assert first["artifacts"] == [] and first["captureDigest"] is None
    assert {a["role"] for a in retained["artifacts"]} == {"capture", "provenance", "build-receipt",
                                                         "source-provenance"}
    manifest = reader.manifest
    assert manifest["writerState"] == "closed" and reader.assessed_evidence_status == "complete"
    assert {a["path"]: (a["mediaType"], a["schemaVersion"], a["role"]) for a in manifest["artifacts"]} == {
        name: ("application/json", "1.0", "evidence") for name in
        ("capture.json", "provenance.json", "build-receipt.json", "reference-provenance.json")}
    assert sum(a["bytes"] for a in manifest["artifacts"]) <= 1_310_720
    assert (root / "build-receipt.json").read_bytes() == (BUNDLE / "build-receipt.json").read_bytes()
    assert (root / "reference-provenance.json").read_bytes() == (BUNDLE / "reference-provenance.json").read_bytes()
    for name in ("capture.json", "provenance.json", "build-receipt.json", "reference-provenance.json"):
        assert stat.S_IMODE((root / name).stat().st_mode) == 0o400
    # Immutable root: the public API never reopens or overwrites an existing run root.
    with pytest.raises(Exception) as error:
        EvidenceStore.open_run(root, run_id=run_id, plan={}, limits=evidence.LIMITS)
    assert "ARGUS2" in str(error.value)


def test_expected_negative_is_firmware_fail_and_case_pass(stand_in):
    """STAND-IN LIFECYCLE (synthetic negative oracle words through the real lifecycle)."""
    result = stand_in["runs"]["negative"]["result"]
    assert (result["expectedOutcome"], result["firmwareVerdict"], result["caseAssessment"]) == (
        "missing-irq-failure", "fail", "pass")
    assert result["reasonCodes"] == [] and result["execution"]["cleanup"] == "released"
    assert result["capture"]["data"]["snapshots"][1]["raw"]["mailboxResult"] == 1
    assert result["capture"]["data"]["snapshots"][1]["raw"]["ipResult"] == 0x23456789


def test_stopped_run_keeps_cancellation_without_capture(stand_in):
    """STAND-IN LIFECYCLE: running read is 200 with null originals; a user stop records control once."""
    item = stand_in["runs"]["stopped"]
    during = item["during"]
    assert item["duringStatus"] == 200
    assert (during["capture"], during["provenance"], during["clocks"]) == (None, None, None)
    assert (during["firmwareVerdict"], during["caseAssessment"]) == ("unknown", "indeterminate")
    assert during["sources"][0]["availability"] == "available" and during["sources"][0]["recordedStatus"] == "unassessed"
    assert during["sources"][1]["availability"] == "unavailable" and during["execution"]["studioState"] == "running"
    result = item["result"]
    assert (result["capture"], result["firmwareVerdict"], result["caseAssessment"]) == (None, "unknown",
                                                                                       "indeterminate")
    assert result["execution"]["stopReason"] == "user-stop" and "RTL_CANCELLED" in result["reasonCodes"]
    assert result["provenance"] is not None and result["clocks"] is not None
    records = EvidenceStore.read_run(evidence.hardware_root(stand_in["data"], item["runId"]),
                                     limits=evidence.LIMITS).records()
    extensions = [r["extensions"][evidence.NAMESPACE] for r in records]
    assert [e["stage"] for e in extensions] == ["initialized", "control-observed", "capture-retained",
                                                "run-finalized"]
    assert extensions[0]["controlOperationId"] is None
    assert all(e["controlOperationId"] and e["controlObservedElapsedNs"] == extensions[1]["controlObservedElapsedNs"]
               for e in extensions[1:])
    assert extensions[-1]["reasonCodes"] == ["RTL_CANCELLED"] and extensions[1]["captureDigest"] is None


def test_unknown_run_and_route_contract(stand_in):
    assert stand_in["unknown"].status_code == 404
    operation = stand_in["openapi"]["paths"]["/api/v1/runs/{runId}/hardware-result"]
    assert list(operation) == ["get"]
    assert operation["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/HardwareResult")
    schema = stand_in["openapi"]["components"]["schemas"]["HardwareResult"]
    assert schema["additionalProperties"] is False and set(schema["required"]) == {
        "schemaVersion", "runId", "snapshotId", "caseId", "contractRef", "planDigest", "inputSemanticDigest",
        "firmwareDigest", "modelDigest", "installationDigest", "rtlSourceDigest", "functionalConfigDigest", "sources",
        "expectedOutcome", "firmwareVerdict", "caseAssessment", "execution", "capture", "provenance", "clocks",
        "reasonCodes", "trace", "limitations"}


def test_historical_readback_without_tools_or_enrollment(stand_in, tmp_path, monkeypatch):
    """STAND-IN LIFECYCLE data read by a restarted backend with no renode.verilator installed."""
    from xverse_studio.providers.renode_verilator import enrollment as enrollment_module, installation

    def forbidden(*_args, **_kwargs):
        raise AssertionError("historical readback consulted current tools or enrollment")

    patched = 0
    for module in (installation, enrollment_module):
        for name in ("runtime_closure", "read_bundle", "implementation_files", "installed_platform_revision",
                     "enroll", "read_file"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, forbidden)
                patched += 1
    for name in ("verify_current", "check_trust_record", "read_original_member"):
        monkeypatch.setattr(enrollment_module.Enrollment, name, forbidden)
    assert patched >= 8
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    data = copied(stand_in, tmp_path)
    for installed in (None, {"renode.verilator": UnavailableProvider("renode.verilator",
                                                                     "RTL_INSTALLATION_UNAVAILABLE")}):
        for name in ("positive", "negative"):
            status, result = get_result(data, stand_in["runs"][name]["runId"], installed)
            assert status == 200 and result == stand_in["runs"][name]["result"]


def test_tampered_capture_degrades_integrity_without_rewriting_originals(stand_in, tmp_path):
    """STAND-IN LIFECYCLE originals, SYNTHETIC tamper: invalid integrity, no PASS, originals unchanged."""
    data = copied(stand_in, tmp_path)
    run_id = stand_in["runs"]["positive"]["runId"]
    root = evidence.hardware_root(data, run_id)
    manifest_before = (root / "manifest.json").read_bytes()
    capture = unlock(root / "capture.json")
    original = capture.read_bytes()
    capture.write_bytes(original.replace(b"1611489293", b"1611489294"))
    status, result = get_result(data, run_id)
    assert status == 200
    assert result["sources"][1]["integrity"] == "invalid" and result["sources"][0]["integrity"] == "valid"
    assert (result["capture"], result["firmwareVerdict"], result["caseAssessment"]) == (None, "unknown",
                                                                                       "indeterminate")
    assert "RTL_ARTIFACT_UNAVAILABLE" in result["reasonCodes"]
    assert result["provenance"] is not None  # its own retained bytes still verify
    assert (root / "manifest.json").read_bytes() == manifest_before
    capture.write_bytes(original)  # restoring the exact original bytes restores current integrity
    assert get_result(data, run_id)[1] == stand_in["runs"]["positive"]["result"]


@pytest.mark.parametrize("member", ["capture.json", "provenance.json", "build-receipt.json", "manifest.json",
                                    "events.jsonl"])
def test_truncated_or_missing_members_degrade_and_never_pass(stand_in, tmp_path, member):
    """STAND-IN LIFECYCLE originals with SYNTHETIC truncation/removal of one retained member."""
    data = copied(stand_in, tmp_path)
    run_id = stand_in["runs"]["positive"]["runId"]
    root = evidence.hardware_root(data, run_id)
    path = root / member
    unlock(path)
    for damage in ("truncate", "remove"):
        if damage == "truncate":
            original = path.read_bytes()
            path.write_bytes(original[: len(original) // 2])
        else:
            path.unlink()
        status, result = get_result(data, run_id)
        assert status == 200
        hardware = result["sources"][1]
        assert hardware["integrity"] == "invalid" and hardware["assessedStatus"] == "incomplete"
        assert "RTL_ARTIFACT_UNAVAILABLE" in result["reasonCodes"]
        assert result["caseAssessment"] != "pass" or (member not in ("capture.json", "manifest.json")
                                                      and result["capture"] is not None)
        if member in ("capture.json", "manifest.json"):
            assert result["firmwareVerdict"] == "unknown" and result["capture"] is None
        if member in ("provenance.json", "build-receipt.json"):
            assert result["provenance"] is None and result["clocks"] is None
            # The observed PASS stays a visible fact; current integrity is what degraded.
            assert result["firmwareVerdict"] == "pass" and result["capture"] is not None
        if damage == "truncate":
            path.write_bytes(original)
            path.chmod(0o600)


def test_tampered_lifecycle_source_is_independent_of_the_hardware_source(stand_in, tmp_path):
    """STAND-IN LIFECYCLE originals, SYNTHETIC truncation of Maestro's own event stream."""
    data = copied(stand_in, tmp_path)
    run_id = stand_in["runs"]["positive"]["runId"]
    root = evidence.lifecycle_root(data, run_id)
    manifest = json.loads((root / "manifest.json").read_bytes())
    stream = root / manifest["eventStream"]["path"]
    unlock(stream).write_bytes(stream.read_bytes()[:-40])
    status, result = get_result(data, run_id)
    assert status == 200
    assert result["sources"][0]["integrity"] == "invalid" and result["sources"][1]["integrity"] == "valid"
    assert (result["firmwareVerdict"], result["caseAssessment"]) == ("pass", "pass")
    assert "RTL_ARTIFACT_UNAVAILABLE" in result["reasonCodes"]


def test_missing_sources_are_unavailable_not_fabricated(stand_in, tmp_path):
    data = copied(stand_in, tmp_path)
    run_id = stand_in["runs"]["negative"]["runId"]
    evidence.lifecycle_root(data, run_id).rename(data / "moved-lifecycle")
    status, result = get_result(data, run_id)
    assert status == 200 and result["sources"][0] == {
        "sourceId": evidence.source_id("lifecycle", run_id), "role": "lifecycle", "availability": "unavailable",
        "integrity": "unavailable", "recordedStatus": None, "assessedStatus": None}
    assert result["caseAssessment"] == "pass"  # the hardware source remains independently valid
    evidence.hardware_root(data, run_id).rename(data / "moved-hardware")
    status, result = get_result(data, run_id)
    assert status == 200 and result["sources"][1]["availability"] == "unavailable"
    assert (result["capture"], result["provenance"], result["clocks"]) == (None, None, None)
    assert (result["firmwareVerdict"], result["caseAssessment"]) == ("unknown", "indeterminate")


def test_source_naming_another_run_is_409(stand_in, tmp_path):
    data = copied(stand_in, tmp_path)
    positive, negative = stand_in["runs"]["positive"]["runId"], stand_in["runs"]["negative"]["runId"]
    target = evidence.hardware_root(data, positive)
    target.rename(data / "moved")
    shutil.copytree(evidence.hardware_root(data, negative), target, symlinks=True)
    status, result = get_result(data, positive)
    assert (status, result["code"]) == (409, "RTL_ARTIFACT_MISMATCH")
    shutil.rmtree(target)
    target.symlink_to(data / "moved", target_is_directory=True)
    status, result = get_result(data, positive)
    assert (status, result["code"]) == (409, "RTL_ARTIFACT_MISMATCH")


def _forged_hardware_root(data, run_id, snapshot, configuration, **changes):
    """SYNTHETIC hardware root through the public writer with the run's actual compiled plan."""
    target = evidence.hardware_root(data, run_id)
    target.rename(target.with_name(target.name + ".original"))
    writer = EvidenceStore.open_run(target, run_id=run_id, plan=snapshot["plan"], limits=evidence.LIMITS,
                                    clocks={"source": evidence.host_clock(1)})
    extension = {"version": "1.0", "stage": "initialized", "runId": run_id, "snapshotId": snapshot["snapshotId"],
                 "planDigest": snapshot["planDigest"], "inputSemanticDigest": snapshot["semanticDigest"],
                 "contractRef": hw_reader.CONTRACT_REF, "providerId": "renode.verilator", "providerVersion": "0.1.0",
                 "implementationDigest": configuration["implementationDigest"],
                 "installationDigest": configuration["installationDigest"], "captureDigest": None,
                 "provenanceDigest": None, "controlOperationId": None, "controlObservedElapsedNs": None,
                 "artifacts": [], "reasonCodes": [], **changes}
    writer.append_event(event_id="hw-event-1", producer_id="renode.verilator", producer_sequence=1,
                        event_kind="annotation", correlation_id=None, clocks={"source": evidence.host_clock(2)},
                        annotation={"text": "RTL verification observation"},
                        extensions={evidence.NAMESPACE: extension})
    writer.flush_buffer()
    writer.finalize(finalized_at=evidence.host_clock(3))


def _frozen(data, run_id):
    stack, _client, app = readback(data)
    with stack:
        store = app.state.studio.runs.store
        run = store.get("run", run_id)
        return run, store.get("snapshot", run["snapshotId"])


def test_unsupported_annotation_schema_is_422_and_foreign_identity_409(stand_in, tmp_path):
    data = copied(stand_in, tmp_path)
    run_id = stand_in["runs"]["positive"]["runId"]
    run, snapshot = _frozen(data, run_id)
    _forged_hardware_root(data, run_id, snapshot, snapshot["configuration"], version="2.0")
    status, result = get_result(data, run_id)
    assert (status, result["code"]) == (422, "RTL_PROFILE_UNSUPPORTED")
    shutil.rmtree(evidence.hardware_root(data, run_id))
    evidence.hardware_root(data, run_id).with_name(
        evidence.hardware_root(data, run_id).name + ".original").rename(evidence.hardware_root(data, run_id))
    _forged_hardware_root(data, run_id, snapshot, snapshot["configuration"], installationDigest="sha256:" + "7" * 64)
    status, result = get_result(data, run_id)
    assert (status, result["code"]) == (409, "RTL_ARTIFACT_MISMATCH")


def test_real_native_capture_retained_under_another_run_is_never_pass(stand_in, tmp_path):
    """REAL NATIVE BYTES retained unchanged by the public writer under a Studio run: identity mismatch."""
    data = copied(stand_in, tmp_path)
    run_id = stand_in["runs"]["positive"]["runId"]
    run, snapshot = _frozen(data, run_id)
    configuration = snapshot["configuration"]
    target = evidence.hardware_root(data, run_id)
    target.rename(target.with_name(target.name + ".original"))
    writer = evidence.HardwareEvidenceWriter(
        data, run_id=run_id, snapshot_id=snapshot["snapshotId"], plan_digest=snapshot["planDigest"],
        input_semantic_digest=snapshot["semanticDigest"], implementation_digest=configuration["implementationDigest"],
        installation_digest=configuration["installationDigest"], entry_monotonic_ns=time.monotonic_ns())
    writer.open(snapshot["plan"])
    native = real_capture("poll-and-irq")
    writer.retain(capture=native)
    assert writer.finalize(["RTL_RESULT_IDENTITY_MISMATCH"]) == "complete"
    assert (target / "capture.json").read_bytes() == native  # byte-identical original retention
    status, result = get_result(data, run_id)
    # STV-T007 T7R2-01/T7R3-05: the retained capture is not this run's provider-recorded original (its digest
    # and identity differ from the run record), so the shared decision marks the hardware source invalid.
    # An identity mismatch stays a pure result fact (source valid) only when the provider itself recorded that
    # capture as invalid with the same digest; see test_hardware_artifacts.py::
    # test_provider_recorded_invalid_capture_is_a_result_fact_not_an_integrity_change.
    assert status == 200 and result["sources"][1]["integrity"] == "invalid"
    assert "RTL_ARTIFACT_UNAVAILABLE" in result["reasonCodes"]
    assert (result["capture"], result["firmwareVerdict"], result["caseAssessment"]) == (None, "unknown",
                                                                                       "indeterminate")
    assert "RTL_RESULT_IDENTITY_MISMATCH" in result["reasonCodes"]
    # STV-T007 T7R3-02: the run record says provenance was retained, so its absence from this rewritten root is
    # a recorded binding violation (PROVENANCE_MISSING), not "Provenance is not retained".
    assert result["provenance"] is None and any("PROVENANCE_MISSING" in x for x in result["limitations"])
    assert not any("Provenance is not retained" in x for x in result["limitations"])


def test_delivery_failure_keeps_observed_pass_as_a_fact(stand_in, tmp_path):
    """STAND-IN LIFECYCLE sources with SYNTHETIC lifecycle facts: runtime/cleanup failures stay independent."""
    data = copied(stand_in, tmp_path)
    run_id = stand_in["runs"]["positive"]["runId"]
    run, snapshot = _frozen(data, run_id)
    for failure in ({"cleanup": "unknown", "childState": "unknown", "stopReason": "ownership-unknown",
                     "reasonCodes": ["RTL_CLEANUP_UNKNOWN"]},
                    {"cleanup": "released", "childState": "released", "stopReason": "unexpected-exit",
                     "reasonCodes": ["RTL_PROCESS_EXITED_UNEXPECTEDLY"]},
                    {"cleanup": "failed", "childState": "released", "stopReason": "completed",
                     "reasonCodes": ["RTL_CLEANUP_FAILED"]}):
        changed = json.loads(json.dumps(run))
        changed["state"] = "failed"
        changed["runtimeStatus"]["execution"].update(failure)
        result = hw_reader.build_hardware_result(changed, snapshot, data)
        assert (result["firmwareVerdict"], result["caseAssessment"]) == ("pass", "pass")
        assert result["execution"]["studioState"] == "failed"
        assert result["execution"]["cleanup"] == failure["cleanup"]
        assert result["reasonCodes"][0] == failure["reasonCodes"][0]


def test_result_bound_and_unsupported_provider(stand_in, tmp_path, monkeypatch):
    data = copied(stand_in, tmp_path)
    run_id = stand_in["runs"]["positive"]["runId"]
    run, snapshot = _frozen(data, run_id)
    monkeypatch.setattr(hw_reader, "MAX_RESULT_BYTES", 4096)
    with pytest.raises(Problem) as error:
        hw_reader.build_hardware_result(run, snapshot, data)
    assert (error.value.code, error.value.status) == ("RTL_LIMIT_EXCEEDED", 413)
    monkeypatch.undo()
    for change in ({"providerId": "autoverse"}, ):
        with pytest.raises(Problem) as error:
            hw_reader.build_hardware_result({**run, **change}, snapshot, data)
        assert (error.value.code, error.value.status) == ("RTL_ARTIFACT_UNAVAILABLE", 404)
    unsupported = json.loads(json.dumps(snapshot))
    unsupported["providerIdentity"]["hardwareVerification"]["resultSchema"] = "xverse.hardware-result/2.0"
    with pytest.raises(Problem) as error:
        hw_reader.build_hardware_result(run, unsupported, data)
    assert error.value.status == 404


def test_writer_refuses_over_limit_or_out_of_order_and_aborts(stand_in, tmp_path):
    """SYNTHETIC bytes through the public writer: refusals leave an aborted, never complete, source."""
    data = copied(stand_in, tmp_path)
    run_id = stand_in["runs"]["negative"]["runId"]
    run, snapshot = _frozen(data, run_id)
    configuration = snapshot["configuration"]
    target = evidence.hardware_root(data, run_id)
    target.rename(target.with_name(target.name + ".original"))

    def writer():
        return evidence.HardwareEvidenceWriter(
            data, run_id=run_id, snapshot_id=snapshot["snapshotId"], plan_digest=snapshot["planDigest"],
            input_semantic_digest=snapshot["semanticDigest"],
            implementation_digest=configuration["implementationDigest"],
            installation_digest=configuration["installationDigest"], entry_monotonic_ns=time.monotonic_ns())

    first = writer()
    with pytest.raises(evidence.HardwareEvidenceError):
        first.finalize()  # never finalized before open/retain
    with pytest.raises(evidence.HardwareEvidenceError):
        first.open({**snapshot["plan"], "digest": {"algorithm": "sha256", "value": "0" * 64}})
    first.open(snapshot["plan"])
    first.control_observed("op-1", 5)
    with pytest.raises(evidence.HardwareEvidenceError):
        first.control_observed("op-2", 6)
    with pytest.raises(evidence.HardwareEvidenceError) as error:
        first.retain(capture=b"{" + b" " * 16384 + b"}")
    assert error.value.code == "RTL_LIMIT_EXCEEDED"
    first.abort(error.value.reason)
    reader = EvidenceStore.read_run(target, limits=evidence.LIMITS)
    assert reader.manifest["writerState"] == "failed" and reader.assessed_evidence_status == "incomplete"
    with pytest.raises(evidence.HardwareEvidenceError):
        writer().open(snapshot["plan"])  # the existing root is never reused
    status, result = get_result(data, run_id)
    assert status == 200 and result["sources"][1]["assessedStatus"] == "incomplete"
    assert result["sources"][1]["recordedStatus"] in ("incomplete", "unassessed")
    assert (result["capture"], result["caseAssessment"]) == (None, "indeterminate")


@pytest.mark.parametrize("case_id", ["poll-and-irq", "irq-disconnected"])
def test_fresh_native_studio_run_writes_and_reads_both_sources(case_id, tmp_path, monkeypatch):
    """FRESH NATIVE: Studio route -> owner -> public Maestro -> direct Renode/RTL -> both Argus sources."""
    from test_renode_verilator_execution import applied_project, preflight, serving, start, terminal, wait_run

    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        ready = preflight(client, applied_project(client, build, case_id))
        assert ready["status"] == "ready", ready["diagnostics"]
        accepted = start(client, ready, "fresh-native-" + case_id)
        final = wait_run(client, accepted["runId"], terminal, timeout=60)
        response = client.get(RESULT_ROUTE.format(accepted["runId"]))
        return accepted["runId"], final, response.status_code, response.json(), response.text, build

    run_id, final, status, result, text, build = serving(tmp_path, monkeypatch, body)
    data = tmp_path / "data"
    assert status == 200 and final["state"] == "stopped" and final["cleanup"] == "complete", final
    HardwareResult.model_validate(result, strict=True)
    h = hashlib.sha256(run_id.encode()).hexdigest()[:32]
    assert result["sources"] == [
        {"sourceId": "lc-" + h, "role": "lifecycle", "availability": "available", "integrity": "valid",
         "recordedStatus": "complete", "assessedStatus": "complete"},
        {"sourceId": "hw-" + h, "role": "hardware-verification", "availability": "available", "integrity": "valid",
         "recordedStatus": "complete", "assessedStatus": "complete"}]
    lifecycle = EvidenceStore.read_run(evidence.lifecycle_root(data, run_id),
                                       limits=EvidenceLimits(**hw_reader.LIFECYCLE_LIMITS))
    hardware = EvidenceStore.read_run(evidence.hardware_root(data, run_id), limits=evidence.LIMITS)
    assert lifecycle.assessed_evidence_status == hardware.assessed_evidence_status == "complete"
    assert lifecycle.manifest["runId"] == hardware.manifest["runId"] == run_id
    assert lifecycle.manifest["plan"]["semanticDigest"] == hardware.manifest["plan"]["semanticDigest"]
    assert "sha256:" + hardware.manifest["plan"]["semanticDigest"]["value"] == result["planDigest"]
    assert result["inputSemanticDigest"] == final["semanticDigest"] != result["planDigest"]
    expected = {"poll-and-irq": ("firmware-pass", "pass", "pass"),
                "irq-disconnected": ("missing-irq-failure", "fail", "pass")}[case_id]
    assert (result["expectedOutcome"], result["firmwareVerdict"], result["caseAssessment"]) == expected
    assert result["execution"] == {"studioState": "stopped", "maestroState": "stopped", "childState": "released",
                                   "processExitCode": None, "exitCodeAvailability": "unsupported-by-public-handle",
                                   "stopReason": "completed", "cleanup": "released"}
    assert result["reasonCodes"] == [] and result["trace"]["status"] == "disabled"
    # Actual Renode + Verilator memory/IP reads, retained byte-identically in the hardware source.
    retained = (data / "runs" / run_id / "hardware-capture.json").read_bytes()
    assert result["capture"]["byteDigest"] == H(retained) == H((evidence.hardware_root(data, run_id)
                                                                 / "capture.json").read_bytes())
    assert [s["raw"] for s in result["capture"]["data"]["snapshots"]] == [ORACLE[case_id], ORACLE[case_id]]
    assert result["capture"]["data"]["runId"] == run_id and result["capture"]["data"]["caseId"] == case_id
    execution_facts = final["runtimeStatus"]["execution"]
    assert execution_facts["exitObserved"] == "after-stop-marker" and execution_facts["signalledByPublicStop"] is False
    assert result["provenance"]["generatedScriptDigest"] == execution_facts["generatedScriptDigest"] is not None
    assert result["provenance"]["launchDigest"] == execution_facts["launchDigest"] is not None
    assert result["firmwareDigest"] == build["firmwareArtifact"]["sha256"]
    assert result["clocks"]["requestedVirtual"] == {"unit": "ns", "afterRun": "100000000", "afterSettle": "110000000",
                                                    "observed": False}
    for private in (str(data), str(RENODE), str(BUNDLE), "/staging/", "/proc/", "child-env"):
        assert private not in text
