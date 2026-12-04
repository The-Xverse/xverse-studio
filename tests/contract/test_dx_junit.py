"""DX-T010: `xverse-dx test` and its JUnit projection (platform 025 contracts/junit-mapping.md section 6).

JU-01...JU-10: the outcome mapping and the XML over closed `HardwareResult` fixtures (validated with Studio's own
model). JU-07, JU-08, JU-09 and JU-12...JU-17 drive the real `xverse-dx` binary against a fake Studio (the "fake run
service" of section 6): a loopback HTTP/1.1 server that proves the launcher identity like the real one
(`local-client-credential.md`), keeps projects with If-Match revisions, answers formal preflights, idempotent starts
and hardware results, and records every request. JU-11 (DX-AC15) and LC-15 run the real formal lane: a fresh data root
launched with the formal trio, `--local-client` and `--formal-disposable-root` (no dev options); they need
`RENODE_ROOT`, `RTL_BUNDLE` and `RTL_TRUST_CANDIDATE` and fail when one is missing.
"""

from __future__ import annotations

import hashlib
import hmac
import http.server
import inspect
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
import pytest

import dx_native as N
import xverse_studio_dx
from xverse_studio.blueprints import rtl_cosim
from xverse_studio.hardware_verification.models import HardwareResult
from xverse_studio_dx.cli import client as cli_client
from xverse_studio_dx.cli import junit
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

XDX = N.BIN / "xverse-dx"
SCHEMAS = Path(xverse_studio_dx.__file__).parent / "schemas"
CASES = ("poll-and-irq", "irq-disconnected")
NAME = "xverse-dx formal regression"
NOT_DISPOSABLE = ("xverse-dx test consumes formal claims; after the next Studio restart this data root's formal lane is "
                  "fenced until a formal retirement surface exists (FU-1). Run it only against a disposable data root "
                  "started with --formal-disposable-root.")


def _validator():
    output = json.loads((SCHEMAS / "cli-output.schema.json").read_text())
    readiness = json.loads((SCHEMAS / "debug-readiness.schema.json").read_text())
    registry = Registry().with_resources([(output["$id"], Resource.from_contents(output)),
                                          (readiness["$id"], Resource.from_contents(readiness))])
    return Draft202012Validator(output, registry=registry)


VALIDATOR = _validator()


def D(tag: str) -> str:
    return "sha256:" + hashlib.sha256(tag.encode()).hexdigest()


# -- closed HardwareResult fixtures ----------------------------------------------------------------------

def hardware_result(case_id, run_id="run-1", snapshot_id="snap-1", *, verdict=None, assessment="pass",
                    cleanup="released", lifecycle_integrity="valid", hardware_assessed="complete"):
    """A closed `xverse.hardware-result/1.0` (validated by Studio's model) for the mapping rows."""
    verdict = verdict or ("pass" if case_id == "poll-and-irq" else "fail")
    raw = ({"verdictWord": 0x600D600D, "irqCount": 1, "mailboxResult": 0x23456789, "stage": 8, "ipStatus": 0,
            "ipResult": 0, "pending": 0} if verdict == "pass" else
           {"verdictWord": 0xBAD00008, "irqCount": 0, "mailboxResult": 1, "stage": 6, "ipStatus": 0, "ipResult": 0,
            "pending": 0})
    run_hex = hashlib.sha256(run_id.encode()).hexdigest()[:32]
    capture = {"byteDigest": D("capture-" + run_id), "data": {
        "schemaVersion": "xverse.hardware-capture/1.0", "runId": run_id, "snapshotId": snapshot_id,
        "captureNonce": run_hex, "planDigest": D("plan-" + case_id), "inputSemanticDigest": D("input-" + case_id),
        "contractRef": "urn:xverse:verification:m55-apb3-reference:v1", "caseId": case_id,
        "firmwareDigest": D("firmware"), "modelDigest": D("model"), "installationDigest": D("installation"),
        "snapshots": [{"phase": "after-run", "requestedVirtualTimeNs": 100000000, "raw": raw},
                      {"phase": "after-settle", "requestedVirtualTimeNs": 110000000, "raw": raw}]}}
    value = {
        "schemaVersion": "xverse.hardware-result/1.0", "runId": run_id, "snapshotId": snapshot_id, "caseId": case_id,
        "contractRef": "urn:xverse:verification:m55-apb3-reference:v1", "planDigest": D("plan-" + case_id),
        "inputSemanticDigest": D("input-" + case_id), "firmwareDigest": D("firmware"), "modelDigest": D("model"),
        "installationDigest": D("installation"), "rtlSourceDigest": D("rtl"), "functionalConfigDigest": D("config"),
        "sources": [{"sourceId": "lc-" + run_hex, "role": "lifecycle", "availability": "available",
                     "integrity": lifecycle_integrity, "recordedStatus": "complete", "assessedStatus": "complete"},
                    {"sourceId": "hw-" + run_hex, "role": "hardware-verification", "availability": "available",
                     "integrity": "valid", "recordedStatus": "complete", "assessedStatus": hardware_assessed}],
        "expectedOutcome": junit.expected_outcome(case_id), "firmwareVerdict": verdict, "caseAssessment": assessment,
        "execution": {"studioState": "stopped", "maestroState": "stopped", "childState": "released",
                      "processExitCode": None, "exitCodeAvailability": "unsupported-by-public-handle",
                      "stopReason": "completed", "cleanup": cleanup},
        "capture": capture, "provenance": None, "clocks": None,
        "reasonCodes": [] if verdict == "pass" else ["RTL_FIRMWARE_FAILED"],
        "trace": {"status": "disabled", "artifactId": None, "bytes": 0, "lastCycle": None,
                  "clockDomain": "rtl-reference-rising-edges", "origin": "before-first-reset-tick",
                  "includesReset": True, "tickMeaning": "completed-rising-edge", "reason": None},
        "limitations": []}
    HardwareResult.model_validate(value)  # closed: an invalid fixture fails here, not in the mapping
    return value


def parse(data: bytes):
    root = ET.fromstring(data)
    cases = {}
    for case in root.iter("testcase"):
        children = [child for child in case if child.tag != "properties"]
        properties = {item.get("name"): item.get("value") for item in case.iter("property")}
        cases[case.get("name")] = {"element": children[0].tag if children else "passed",
                                   "attributes": dict(children[0].attrib) if children else {},
                                   "properties": properties}
    return root, cases


def suite_counts(root):
    return {key: root.get(key) for key in ("tests", "failures", "errors", "skipped")}


# -- JU-01...JU-10: mapping and XML ----------------------------------------------------------------------

def test_ju01_ju02_positive_and_expected_negative_pass_exit_0():
    first = junit.from_result("poll-and-irq", hardware_result("poll-and-irq"))
    second = junit.from_result("irq-disconnected", hardware_result("irq-disconnected", "run-2", "snap-2"))
    assert first["outcome"] == "passed" and second["outcome"] == "passed"
    assert junit.exit_code([first, second]) == 0
    root, cases = parse(junit.render([first, second]))
    assert suite_counts(root) == {"tests": "2", "failures": "0", "errors": "0", "skipped": "0"}
    assert cases["poll-and-irq"]["element"] == "passed" and cases["irq-disconnected"]["element"] == "passed"
    # JU-02: the deliberate expected-negative keeps its firmware verdict as a property
    negative = cases["irq-disconnected"]["properties"]
    assert negative["firmwareVerdict"] == "fail" and negative["caseAssessment"] == "pass"
    assert negative["expectedOutcome"] == "missing-irq-failure" and negative["evidenceScope"] == "firmware_rtl_reference"
    assert sorted(negative) == sorted(junit.PROPERTY_NAMES)


def test_ju03_case_assessment_fail_is_a_failure_exit_1():
    failed = junit.from_result("poll-and-irq", hardware_result("poll-and-irq", verdict="fail", assessment="fail"))
    other = junit.from_result("irq-disconnected", hardware_result("irq-disconnected", "run-2", "snap-2"))
    assert (failed["outcome"], failed["reason"]) == ("failure", "CASE_ASSESSMENT_FAIL")
    assert junit.exit_code([failed, other]) == 1
    _root, cases = parse(junit.render([failed, other]))
    assert cases["poll-and-irq"]["element"] == "failure"
    assert cases["poll-and-irq"]["attributes"]["type"] == "CASE_ASSESSMENT_FAIL"


def test_ju04_indeterminate_is_an_error_exit_4():
    case = junit.from_result("poll-and-irq", hardware_result("poll-and-irq", assessment="indeterminate"))
    assert (case["outcome"], case["reason"]) == ("error", "CASE_ASSESSMENT_INDETERMINATE")
    assert junit.exit_code([case, junit.from_result("irq-disconnected", hardware_result("irq-disconnected"))]) == 4
    _root, cases = parse(junit.render([case]))
    assert cases["poll-and-irq"]["attributes"]["type"] == "CASE_ASSESSMENT_INDETERMINATE"


def test_ju05_cleanup_unknown_with_assessment_pass_is_an_error():
    case = junit.from_result("poll-and-irq", hardware_result("poll-and-irq", cleanup="unknown"))
    assert (case["outcome"], case["reason"]) == ("error", "CLEANUP_UNKNOWN")
    assert case["caseAssessment"] == "pass"  # the assessment is kept, the row decides
    assert junit.exit_code([case, case]) == 4


def test_ju06_lifecycle_source_invalid_is_evidence_incomplete():
    case = junit.from_result("poll-and-irq", hardware_result("poll-and-irq", lifecycle_integrity="invalid"))
    assert (case["outcome"], case["reason"]) == ("error", "EVIDENCE_INCOMPLETE")
    other = junit.from_result("poll-and-irq", hardware_result("poll-and-irq", hardware_assessed="incomplete"))
    assert other["reason"] == "EVIDENCE_INCOMPLETE"
    assert junit.exit_code([case, other]) == 4


def test_ju10_property_with_markup_characters_is_escaped_and_parses():
    result = hardware_result("poll-and-irq")
    case = junit.from_result("poll-and-irq", result)
    case["properties"]["snapshotId"] = 'snap<&"x'
    data = junit.render([case])
    assert b"snap&lt;&amp;&quot;x" in data
    _root, cases = parse(data)
    assert cases["poll-and-irq"]["properties"]["snapshotId"] == 'snap<&"x'


def test_xml_form_is_deterministic_and_bounded():
    cases = [junit.from_result(case, hardware_result(case)) for case in CASES]
    data = junit.render(cases)
    assert data.startswith(b'<?xml version="1.0" encoding="UTF-8"?>\n<testsuites name="xverse-dx" tests="2" '
                           b'failures="0" errors="0" skipped="0">\n  <testsuite name="xverse-dx.reference-formal"')
    assert data.endswith(b"</testsuites>\n") and b"\r" not in data and b"time=" not in data
    assert b'<testcase classname="xverse-dx.reference-formal" name="poll-and-irq">' in data
    assert len(data) <= 64 * 1024 and data == junit.render(cases)
    long = junit.not_started("poll-and-irq", "X" * 10)
    long["message"] = junit._message("m" * 2000)
    assert len(long["message"]) == 512


# -- the fake Studio ("fake run service") -----------------------------------------------------------------

class Fake:
    """Loopback fake of the Studio routes `xverse-dx test` uses; knobs select the fixture of each case."""

    def __init__(self, base: Path, *, disposable=True, capacity=128, fenced=False, block_case_preflights=None,
                 result_status=None, drop_first_start=False, projects=(), run_status=None, never_terminal=(),
                 auth_fail=(), block_case=None, result_patch=None, drop_run_reads=0, garbage_scenario=None,
                 hold_status=False, hold_put_leaf=None, on_result=None, bad_identity_after_runs=False):
        self.base = Path(base)
        self.data = self.base / "data"
        self.data.mkdir(parents=True)
        self.credential = self.base / "cred"
        self.credential.mkdir(mode=0o700)
        self.disposable, self.capacity, self.fenced = disposable, capacity, fenced
        self.block_case_preflights = block_case_preflights
        self.result_status = result_status or {}
        self.drop_first_start = drop_first_start
        # E-35 knobs: HTTP status of the run read per case; cases that never end; routes answering 401 ("start",
        # "result"); a case whose run stays running until `release` is set; fields replaced in a case's result.
        self.run_status = run_status or {}
        self.never_terminal = set(never_terminal)
        self.auth_fail = set(auth_fail)
        self.block_case = block_case
        self.release = threading.Event()
        self.result_patch = result_patch or {}
        # E-36 knobs: GET run reads whose connection is dropped (transport errors); a project whose Scenario content is
        # not JSON ("early": from the first read; "after-preflight": once the first preflight was answered); a
        # /dx/status that waits for `release_status`; a Scenario PUT (setting the given case leaf) that waits for
        # `release_put`; a callback run when a case's hardware result is served; an identity route that fails once a run
        # exists.
        self.drop_run_reads = drop_run_reads
        self.garbage_scenario = garbage_scenario
        self.hold_status, self.hold_put_leaf = hold_status, hold_put_leaf
        self.status_waiting, self.release_status = threading.Event(), threading.Event()
        self.put_waiting, self.release_put = threading.Event(), threading.Event()
        self.on_result = on_result
        self.bad_identity_after_runs = bad_identity_after_runs
        self.lock = threading.Lock()
        self.requests: list[tuple[str, str, dict | None, dict]] = []
        self.projects: dict[str, dict] = {}
        self.snapshots: dict[str, str] = {}
        self.runs: dict[str, dict] = {}
        self.keys: dict[str, str] = {}
        self.preflights = 0
        self.dropped = 0
        self.build = {"enrollmentId": "enr-" + "a" * 32,
                      "firmwareArtifact": {"uri": "urn:xverse:artifact:sha256:" + "1" * 64, "sha256": "sha256:" + "1" * 64},
                      "modelArtifact": {"uri": "urn:xverse:artifact:sha256:" + "2" * 64, "sha256": "sha256:" + "2" * 64},
                      "buildReceipt": {"uri": "urn:xverse:artifact:sha256:" + "3" * 64, "sha256": "sha256:" + "3" * 64}}
        for project in projects:
            self.projects[project["projectId"]] = project
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.instance = secrets.token_hex(16)
        self.key = secrets.token_hex(32)
        self.cookie, self.csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        credential = {"schemaVersion": cli_client.CREDENTIAL_SCHEMA, "baseUrl": f"http://127.0.0.1:{self.port}",
                      "host": f"127.0.0.1:{self.port}", "sessionCookie": self.cookie, "csrfToken": self.csrf,
                      "expiresAt": time.time() + 3600, "dataRootKey": cli_client.data_root_key(self.data),
                      "launcherInstanceId": self.instance, "serverKey": self.key}
        descriptor = os.open(self.credential / "local-client.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(credential, stream)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    # -- state helpers --

    def new_project(self, name=NAME, case_id="poll-and-irq", substituted=False):
        resources = rtl_cosim.static_resources()
        if case_id != "poll-and-irq":
            resources = {key: rtl_cosim.substitute(value, rtl_cosim.case_values(case_id))
                         for key, value in rtl_cosim.templates().items()}
        if substituted:
            values = rtl_cosim.artifact_values(self.build["firmwareArtifact"], self.build["modelArtifact"],
                                               self.build["buildReceipt"])
            resources = {key: rtl_cosim.substitute(value, values) for key, value in resources.items()}
        project_id = f"prj-{len(self.projects) + 1}"
        documents = {f"doc-{key}": {"documentId": f"doc-{key}", "path": "xdl/" + rtl_cosim.FILENAMES[key],
                                    "format": "json", "content": rtl_cosim.serialize(value)}
                     for key, value in resources.items()}
        project = {"projectId": project_id, "name": name, "revision": 1, "documents": documents}
        self.projects[project_id] = project
        return project

    def scenario(self, project_id):
        for document in self.projects[project_id]["documents"].values():
            if document["path"].endswith("scenario.xdl.json"):
                return json.loads(document["content"])
        raise AssertionError("no scenario")

    def leaves(self, project_id):
        scenario = self.scenario(project_id)
        rtl = scenario["extensions"]["io.xverse.verification.rtl"]
        return (scenario["spec"]["initialConditions"]["caseId"], rtl["caseId"], rtl["irq"]["connected"])

    def calls(self, method, prefix):
        return [item for item in self.requests if item[0] == method and item[1].startswith(prefix)]

    # -- HTTP --

    def handler(self):
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args):
                pass

            def reply(self, status, value=None, headers=None):
                data = b"" if value is None else json.dumps(value).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for key, item in (headers or {}).items():
                    self.send_header(key, item)
                self.end_headers()
                self.wfile.write(data)

            def problem(self, status, code):
                self.reply(status, {"code": code, "title": code, "status": status})

            def body(self):
                length = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(length)) if length else None

            def authorised(self):
                cookie = self.headers.get("Cookie") == "studio_session=" + fake.cookie
                csrf = self.command == "GET" or self.headers.get("x-csrf-token") == fake.csrf
                return cookie and csrf

            def do_GET(self):
                self.route("GET")

            def do_POST(self):
                self.route("POST")

            def do_PUT(self):
                self.route("PUT")

            def route(self, method):
                url = urllib.parse.urlsplit(self.path)
                body = self.body() if method != "GET" else None
                with fake.lock:
                    fake.requests.append((method, url.path, body, dict(self.headers)))
                if url.path == "/dx/identity":
                    challenge = urllib.parse.parse_qs(url.query)["challenge"][0]
                    message = f"{cli_client.IDENTITY_SCHEMA}\n{challenge}\n{fake.port}\n{fake.instance}".encode()
                    proof = hmac.new(bytes.fromhex(fake.key), message, hashlib.sha256).hexdigest()
                    if fake.bad_identity_after_runs and fake.runs:
                        proof = "0" * 64
                    return self.reply(200, {"schemaVersion": cli_client.IDENTITY_SCHEMA,
                                            "launcherInstanceId": fake.instance, "proof": proof})
                if not self.authorised():
                    return self.problem(401, "AUTH_REQUIRED")
                if url.path == "/api/v1/dx/status" and fake.hold_status:
                    fake.status_waiting.set()
                    fake.release_status.wait(60)
                if method == "PUT" and fake.hold_put_leaf and body and (
                        '"caseId": "' + fake.hold_put_leaf + '"') in str(body.get("content")):
                    fake.put_waiting.set()
                    fake.release_put.wait(60)
                with fake.lock:
                    return self.api(method, url, body)

            def api(self, method, url, body):
                parts = url.path.strip("/").split("/")
                if url.path == "/api/v1/dx/status" and method == "GET":
                    return self.reply(200, {"schemaVersion": "xverse.dx-status/1.0", "available": False,
                                            "unavailableCode": "DX_NOT_CONFIGURED", "formalClaims": 0,
                                            "formalDataRoot": "disposable" if fake.disposable else "retained"})
                if url.path == "/api/v1/providers" and method == "GET":
                    return self.reply(200, {"items": [{"providerId": "renode.verilator", "hardwareVerification": {
                        "enrolledBuilds": [fake.build]}}], "nextCursor": None})
                if url.path == "/api/v1/projects" and method == "GET":
                    query = urllib.parse.parse_qs(url.query)
                    offset, limit = int(query.get("cursor", ["0"])[0]), int(query.get("limit", ["200"])[0])
                    items = [{k: v for k, v in p.items() if k != "documents"} for p in fake.projects.values()]
                    return self.reply(200, {"items": items[offset:offset + limit],
                                            "nextCursor": str(offset + limit) if len(items) > offset + limit else None})
                if url.path == "/api/v1/projects" and method == "POST":
                    assert body == {"name": NAME, "blueprintRef": "m55-rtl-reference"}, body
                    return self.reply(201, fake.new_project())
                if parts[:3] == ["api", "v1", "projects"] and len(parts) >= 4:
                    project = fake.projects.get(parts[3])
                    if project is None:
                        return self.problem(404, "NOT_FOUND")
                    if len(parts) == 4 and method == "GET":
                        if fake.garbage_scenario and (fake.garbage_scenario == "early" or fake.preflights >= 1):
                            copy = json.loads(json.dumps(project))
                            for document in copy["documents"].values():
                                if document["path"].endswith("scenario.xdl.json"):
                                    document["content"] = "{not json"
                            return self.reply(200, copy)
                        return self.reply(200, project)
                    if len(parts) == 6 and parts[4] == "documents" and method == "PUT":
                        if self.headers.get("If-Match") != f'"{project["revision"]}"':
                            return self.problem(412, "REVISION_CONFLICT")
                        project["documents"][parts[5]]["content"] = body["content"]
                        project["revision"] += 1
                        return self.reply(200, project)
                    if len(parts) == 5 and parts[4] == "preflights" and method == "POST":
                        return self.preflight(project, body)
                if url.path == "/api/v1/runs" and method == "POST":
                    return self.start(body)
                if parts[:3] == ["api", "v1", "runs"] and len(parts) == 4 and method == "GET":
                    run = fake.runs[parts[3]]
                    if "run" in fake.auth_fail:
                        return self.problem(401, "AUTH_REQUIRED")
                    if fake.drop_run_reads > 0:
                        fake.drop_run_reads -= 1
                        self.close_connection = True
                        self.connection.shutdown(2)
                        return None
                    if run["caseId"] in fake.run_status:
                        return self.problem(fake.run_status[run["caseId"]], "RUN_UNAVAILABLE")
                    running = run["caseId"] in fake.never_terminal or (
                        run["caseId"] == fake.block_case and not fake.release.is_set())
                    return self.reply(200, {"runId": run["runId"], "state": "running" if running else "stopped",
                                            "stateVersion": 3})
                if parts[:3] == ["api", "v1", "runs"] and len(parts) == 5 and parts[4] == "hardware-result":
                    run = fake.runs[parts[3]]
                    if "result" in fake.auth_fail:
                        return self.problem(401, "AUTH_REQUIRED")
                    status = fake.result_status.get(run["caseId"])
                    if status:
                        return self.problem(status, "HARDWARE_RESULT_UNAVAILABLE")
                    value = hardware_result(run["caseId"], run["runId"], run["snapshotId"])
                    value.update(fake.result_patch.get(run["caseId"], {}))
                    if fake.on_result is not None:
                        fake.on_result(run["caseId"])
                    return self.reply(200, value)
                return self.problem(404, "NOT_FOUND")

            def preflight(self, project, body):
                if body != {"revision": project["revision"], "providerId": "renode.verilator"}:
                    return self.problem(412, "REVISION_CONFLICT")
                fake.preflights += 1
                number = fake.preflights
                case_id = fake.leaves(project["projectId"])[0]
                snapshot = f"snap-{number}"
                fake.snapshots[snapshot] = case_id
                resources = {"status": "available", "message": "ok",
                             "facts": {"executionCapacity": {"maximum": 128, "used": 128 - fake.capacity,
                                                             "remaining": fake.capacity}}}
                ownership = {"status": "blocked" if fake.fenced else "available", "message": "owner"}
                status, diagnostics = "ready", []
                if fake.fenced:
                    status = "blocked"
                    diagnostics = [{"code": "PRIOR_CLAIMS_NOT_RETIRED", "severity": "error", "message": "fenced"}]
                elif number > 1 and fake.block_case_preflights:
                    status = "blocked"
                    diagnostics = [{"code": fake.block_case_preflights, "severity": "error", "message": "blocked"}]
                return self.reply(200, {"preflightId": f"pf-{number}", "snapshotId": snapshot, "status": status,
                                        "diagnostics": diagnostics,
                                        "readiness": {"resources": resources, "ownership": ownership}})

            def start(self, body):
                if "start" in fake.auth_fail:
                    return self.problem(401, "AUTH_REQUIRED")
                key = self.headers.get("Idempotency-Key")
                assert key and key.startswith("dx-test-"), key
                if key in fake.keys:
                    run = fake.runs[fake.keys[key]]
                    return self.reply(202, {"runId": run["runId"], "state": "running"})
                case_id = fake.snapshots[body["snapshotId"]]
                run_id = f"run-{len(fake.runs) + 1}"
                fake.runs[run_id] = {"runId": run_id, "caseId": case_id, "snapshotId": body["snapshotId"], "key": key}
                fake.keys[key] = run_id
                if fake.drop_first_start and fake.dropped == 0:
                    fake.dropped += 1
                    self.close_connection = True  # the run exists; its answer is lost (transport error)
                    self.connection.shutdown(2)
                    return None
                return self.reply(202, {"runId": run_id, "state": "running"})

        return Handler


@pytest.fixture
def fake(tmp_path):
    made = []

    def make(**knobs):
        made.append(Fake(tmp_path / f"fake-{len(made)}", **knobs))
        return made[-1]
    yield make
    for item in made:
        item.close()


class Out:
    def __init__(self, completed, path: Path):
        self.code, self.stderr, self.path = completed.returncode, completed.stderr, path
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        assert len(lines) == 1, (completed.stdout, completed.stderr)
        self.value = json.loads(lines[0])
        errors = sorted(error.message for error in VALIDATOR.iter_errors(self.value))
        assert not errors, (errors, self.value)
        assert self.value["exitCode"] == self.code and self.value["command"] == "test"
        self.data = path.read_bytes() if path.exists() else None

    @property
    def cases(self):
        return parse(self.data)[1]

    @property
    def counts(self):
        return suite_counts(parse(self.data)[0])


def run_test(fake: Fake, *extra, name="junit.xml") -> Out:
    path = fake.base / name
    argv = [str(XDX), "test", "--suite", "reference-formal", "--junit", str(path), "--data-dir", str(fake.data),
            "--local-client-dir", str(fake.credential), "--json", *extra]
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=240, env=environment)
    return Out(completed, path)


def all_skipped(out: Out, code: str):
    assert out.counts == {"tests": "2", "failures": "0", "errors": "0", "skipped": "2"}, out.data
    for case in CASES:
        assert out.cases[case]["element"] == "skipped"
        assert out.cases[case]["attributes"] == {"message": f"NOT_RUN: {code}"}
    assert [case["outcome"] for case in out.value["result"]["cases"]] == ["skipped", "skipped"]


# -- JU-17, JU-15, JU-09: the CLI end to end ------------------------------------------------------------

def test_ju17_fresh_disposable_root_creates_the_project_through_public_routes(fake):
    studio = fake()
    out = run_test(studio)
    assert out.code == 0 and out.value["ok"], (out.value, out.stderr)
    assert out.counts == {"tests": "2", "failures": "0", "errors": "0", "skipped": "0"}
    created = studio.calls("POST", "/api/v1/projects")
    created = [item for item in created if item[1] == "/api/v1/projects"]
    assert len(created) == 1 and created[0][2] == {"name": NAME, "blueprintRef": "m55-rtl-reference"}
    # Documents equal the blueprint substitution (computed here with Studio's own module), case leaves restored.
    (project,) = studio.projects.values()
    values = rtl_cosim.artifact_values(studio.build["firmwareArtifact"], studio.build["modelArtifact"],
                                       studio.build["buildReceipt"])
    expected = {"xdl/" + name: content for name, content in rtl_cosim.documents(
        {key: rtl_cosim.substitute(value, values) for key, value in rtl_cosim.static_resources().items()}).items()}
    assert {document["path"]: document["content"] for document in project["documents"].values()} == expected
    # Deployment, then Scenario (chained revisions); one formal preflight before the cases; exactly two runs.
    puts = [item[1].rsplit("/", 1)[1] for item in studio.calls("PUT", f"/api/v1/projects/{project['projectId']}/")]
    assert puts[:2] == ["doc-deployment", "doc-scenario"]
    assert studio.preflights == 3 and len(studio.runs) == 2
    assert [run["caseId"] for run in studio.runs.values()] == list(CASES)
    assert out.cases["irq-disconnected"]["properties"]["firmwareVerdict"] == "fail"


def test_ju17_an_existing_named_project_is_reused_and_two_are_ambiguous(fake):
    studio = fake()
    studio.new_project(substituted=True)
    out = run_test(studio)
    assert out.code == 0 and len(studio.projects) == 1
    assert not [item for item in studio.calls("POST", "/api/v1/projects") if item[1] == "/api/v1/projects"]
    twice = fake()
    twice.new_project()
    twice.new_project()
    out = run_test(twice)
    assert out.code == 3 and out.value["error"]["code"] == "DX_FORMAL_PROJECT_AMBIGUOUS"
    all_skipped(out, "DX_FORMAL_PROJECT_AMBIGUOUS")
    assert not twice.runs


def test_ju15_case_leaves_are_restored_after_the_test(fake):
    for original in CASES:
        studio = fake()
        project = studio.new_project(case_id=original, substituted=True)
        before = studio.leaves(project["projectId"])
        out = run_test(studio, "--project", project["projectId"])
        assert out.code == 0, out.value
        assert studio.leaves(project["projectId"]) == before == (original, original, original == "poll-and-irq")


def test_ju09_same_inputs_twice_give_byte_identical_xml(fake):
    first, second = fake(), fake()
    one, two = run_test(first), run_test(second)
    assert one.code == two.code == 0 and one.data == two.data


# -- JU-07, JU-08, JU-13: per-case outcomes -------------------------------------------------------------

def test_ju07_blocked_case_preflight_is_skipped_never_passed(fake):
    studio = fake(block_case_preflights="PROVIDER_UNAVAILABLE")
    out = run_test(studio)
    assert out.code == 4 and out.value["error"]["code"] == "DX_TEST_INCOMPLETE"
    all_skipped(out, "PROVIDER_UNAVAILABLE")
    assert not studio.runs


def test_ju08_hardware_result_404_is_an_error(fake):
    studio = fake(result_status={"poll-and-irq": 404})
    out = run_test(studio)
    assert out.code == 4
    assert out.cases["poll-and-irq"]["element"] == "error"
    assert out.cases["poll-and-irq"]["attributes"]["type"] == "HARDWARE_RESULT_404"
    assert out.cases["irq-disconnected"]["element"] == "passed"


def test_ju13_lost_start_answer_is_retried_with_the_same_key_one_run(fake):
    studio = fake(drop_first_start=True)
    out = run_test(studio)
    assert out.code == 0, (out.value, out.stderr)
    starts = studio.calls("POST", "/api/v1/runs")
    first_case = [item for item in starts if item[3].get("Idempotency-Key", "").endswith("-poll-and-irq")]
    assert len(first_case) == 2 and len({item[3]["Idempotency-Key"] for item in first_case}) == 1
    assert [run["caseId"] for run in studio.runs.values()] == list(CASES)  # exactly one run per case


# -- JU-12, JU-14, JU-16 and CL-26-like early refusals --------------------------------------------------

def test_ju12_capacity_one_starts_nothing(fake):
    studio = fake(capacity=1)
    out = run_test(studio)
    assert out.code == 4 and out.value["error"]["code"] == "DX_TEST_FORMAL_CAPACITY"
    all_skipped(out, "DX_TEST_FORMAL_CAPACITY")
    assert not studio.runs and studio.preflights == 1


def test_ju14_fenced_formal_owner_starts_nothing(fake):
    studio = fake(fenced=True, capacity=128)  # a fenced owner reports its default capacity: not trusted
    out = run_test(studio)
    assert out.code == 4 and out.value["error"]["code"] == "DX_TEST_FORMAL_UNAVAILABLE"
    all_skipped(out, "DX_TEST_FORMAL_UNAVAILABLE")
    assert not studio.runs


def test_ju16_launcher_without_formal_disposable_root_starts_nothing(fake):
    studio = fake(disposable=False)
    out = run_test(studio)
    assert out.code == 3 and out.value["error"]["code"] == "DX_TEST_ROOT_NOT_DISPOSABLE"
    all_skipped(out, "DX_TEST_ROOT_NOT_DISPOSABLE")
    assert NOT_DISPOSABLE in " ".join(out.stderr.split())
    assert not studio.runs and not studio.calls("POST", "/api/v1/projects") and studio.preflights == 0


def test_existing_junit_path_is_refused_before_any_request(fake):
    studio = fake()
    (studio.base / "junit.xml").write_bytes(b"keep")
    out = run_test(studio)
    assert out.code == 2 and out.value["error"]["code"] == "DX_OUTPUT_EXISTS"
    assert (studio.base / "junit.xml").read_bytes() == b"keep" and not studio.requests


# -- LC-15 and JU-11: the real formal lane ---------------------------------------------------------------

def formal_trio():
    return ["--renode-root", str(N.env_path("RENODE_ROOT")), "--rtl-reference-bundle", str(N.env_path("RTL_BUNDLE")),
            "--rtl-trust-record", str(N.env_path("RTL_TRUST_CANDIDATE"))]


@pytest.fixture(scope="module")
def formal_launch(tmp_path_factory):
    base = tmp_path_factory.mktemp("formal-launch")
    launcher = N.Launcher(base, dev=False, extra=formal_trio() + ["--formal-disposable-root"]).wait_up(timeout=120)
    yield launcher
    launcher.stop()


def test_lc15_formal_only_launch_credential_works_for_the_cli(formal_launch):
    client = cli_client.StudioClient(formal_launch.credential, formal_launch.data)
    try:
        status = client.json("GET", "/api/v1/dx/status")
    finally:
        client.close()
    assert client.proofs == 1  # the identity proof preceded the credential
    assert status["formalDataRoot"] == "disposable" and status["formalPriorClaimsAtLaunch"] == 0
    assert status["available"] is False and status["unavailableCode"] == "DX_NOT_CONFIGURED"  # no dev options
    assert status["localClient"]["enabled"] is True


def test_ju11_live_reference_formal_suite_on_the_candidate(formal_launch):
    path = formal_launch.base / "ju11.xml"
    argv = [str(XDX), "test", "--suite", "reference-formal", "--junit", str(path), "--data-dir",
            str(formal_launch.data), "--local-client-dir", str(formal_launch.credential), "--json"]
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=600,
                               env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    out = Out(completed, path)
    if os.environ.get("DX_RELAY_DIAG_DIR") and out.data is not None:  # E-35 (6), X10-09: keep the live JUnit file
        keep = Path(os.environ["DX_RELAY_DIAG_DIR"])
        keep.mkdir(parents=True, exist_ok=True)
        (keep / "ju11-junit.xml").write_bytes(out.data)
    assert out.code == 0 and out.value["ok"], (out.value, out.stderr)
    assert out.counts == {"tests": "2", "failures": "0", "errors": "0", "skipped": "0"}
    negative = out.cases["irq-disconnected"]["properties"]
    assert negative["firmwareVerdict"] == "fail" and negative["caseAssessment"] == "pass"
    assert out.cases["poll-and-irq"]["properties"]["firmwareVerdict"] == "pass"
    for case in CASES:
        assert out.cases[case]["properties"]["cleanup"] == "released"
    # The headless project exists, its documents equal the blueprint substitution and its leaves are restored.
    code, page = formal_launch.get("/api/v1/projects?limit=200")
    assert code == 200
    (summary,) = [item for item in page["items"] if item["name"] == NAME]
    code, project = formal_launch.get(f"/api/v1/projects/{summary['projectId']}")
    assert code == 200
    code, providers = formal_launch.get("/api/v1/providers")
    (descriptor,) = [item for item in providers["items"] if item["providerId"] == "renode.verilator"]
    (build,) = descriptor["hardwareVerification"]["enrolledBuilds"]
    values = rtl_cosim.artifact_values(build["firmwareArtifact"], build["modelArtifact"], build["buildReceipt"])
    expected = {"xdl/" + name: content for name, content in rtl_cosim.documents(
        {key: rtl_cosim.substitute(value, values) for key, value in rtl_cosim.static_resources().items()}).items()}
    assert {document["path"]: document["content"] for document in project["documents"].values()} == expected
    code, runs = formal_launch.get(f"/api/v1/runs?projectId={summary['projectId']}&limit=200")
    assert code == 200 and len(runs["items"]) == 2
    print("JU-11-RESULT " + json.dumps({"counts": out.counts, "cases": out.value["result"]["cases"]}, sort_keys=True))


# == DX-T010 successor r1 (erratum E-35) ==============================================================================

def test_e35_run_read_error_is_reported_as_row_2_and_the_file_is_written(fake):
    """X10-01: an HTTP error while reading the run is row 2 `RUN_READ_<status>`; the file is written; exit 4."""
    studio = fake(run_status={"poll-and-irq": 503})
    out = run_test(studio)
    assert out.code == 4 and out.value["error"]["code"] == "DX_TEST_INCOMPLETE", (out.value, out.stderr)
    assert out.cases["poll-and-irq"]["element"] == "error"
    assert out.cases["poll-and-irq"]["attributes"]["type"] == "RUN_READ_503"
    assert out.cases["irq-disconnected"]["element"] == "passed"


@pytest.mark.parametrize("route, element, kind", [("start", "skipped", "NOT_RUN: DX_AUTH_FAILED"),
                                                   ("result", "error", "HARDWARE_RESULT_401")])
def test_e35_authentication_failure_on_start_or_result_still_writes_the_file(fake, route, element, kind):
    """X10-01: 401 after the credential re-read on the start (row 1) or on the hardware result (row 2)."""
    studio = fake(auth_fail={route})
    out = run_test(studio)
    assert out.code == 4, (out.value, out.stderr)
    for case in CASES:
        assert out.cases[case]["element"] == element
        assert (out.cases[case]["attributes"].get("message") if element == "skipped"
                else out.cases[case]["attributes"]["type"]) == kind


def test_e35_ninety_second_timeout_is_row_2_and_the_file_is_written(fake):
    """X10-01: a run that never ends within 90 s is row 2 `DX_TEST_INCOMPLETE` (real 90 s bound)."""
    studio = fake(never_terminal={"poll-and-irq"})
    started = time.monotonic()
    out = run_test(studio)
    assert time.monotonic() - started >= 90
    assert out.code == 4 and out.cases["poll-and-irq"]["attributes"]["type"] == "DX_TEST_INCOMPLETE"
    assert out.cases["irq-disconnected"]["element"] == "passed"


@pytest.mark.parametrize("variant", ["missing-directory", "read-only-directory"])
def test_e35_unwritable_output_path_starts_nothing(fake, variant):
    """X10-01: the output path is checked before any request: exit 2 `DX_OUTPUT_UNWRITABLE`, no claim used."""
    studio = fake()
    target = studio.base / "out"
    if variant == "read-only-directory":
        target.mkdir(mode=0o500)
    try:
        out = run_test(studio, name="out/junit.xml")
        # human mode: the documented stderr line (contracts/cli.md section 5)
        human = subprocess.run([str(XDX), "test", "--suite", "reference-formal", "--junit",
                                str(studio.base / "out/j.xml"), "--data-dir", str(studio.data), "--local-client-dir",
                                str(studio.credential)], capture_output=True, text=True, timeout=60)
    finally:
        if target.exists():
            target.chmod(0o700)
    assert out.code == 2 and out.value["error"]["code"] == "DX_OUTPUT_UNWRITABLE", out.value
    assert "cannot write the JUnit file" in out.value["error"]["message"]
    assert "nothing was started" in out.value["error"]["message"]
    assert out.data is None and not studio.requests and not studio.runs
    assert human.returncode == 2 and "xverse-dx: DX_OUTPUT_UNWRITABLE: cannot write the JUnit file" in human.stderr


def run_test_cancelled(studio: Fake, case_id: str, *extra) -> Out:
    """Start `xverse-dx test`, send SIGTERM while the run of `case_id` is in progress (the fake keeps it running)."""
    path = studio.base / "junit.xml"
    argv = [str(XDX), "test", "--suite", "reference-formal", "--junit", str(path), "--data-dir", str(studio.data),
            "--local-client-dir", str(studio.credential), "--json", *extra]
    process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                               env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    end = time.monotonic() + 60
    while time.monotonic() < end and not any(run["caseId"] == case_id for run in studio.runs.values()):
        time.sleep(0.05)
    assert any(run["caseId"] == case_id for run in studio.runs.values()), "the case's run did not start"
    time.sleep(0.5)  # the CLI is polling the run
    process.send_signal(signal.SIGTERM)
    stdout, stderr = process.communicate(timeout=60)
    return Out(subprocess.CompletedProcess(argv, process.returncode, stdout, stderr), path)


@pytest.mark.parametrize("case_id", CASES)
def test_e35_cancellation_during_a_case_restores_the_leaves_and_writes_the_file(fake, case_id):
    """X10-02: SIGTERM while a case's run is in progress: exit 5, the file is written (finished cases mapped, the rest
    `NOT_RUN: DX_CANCELLED`), the original leaves are restored and nobody is blamed."""
    studio = fake(block_case=case_id)
    original = "irq-disconnected" if case_id == "poll-and-irq" else "poll-and-irq"  # case 1 must change the leaves too
    project = studio.new_project(case_id=original, substituted=True)
    before = studio.leaves(project["projectId"])
    out = run_test_cancelled(studio, case_id, "--project", project["projectId"])
    assert out.code == 5 and out.value["error"]["code"] == "DX_CANCELLED", (out.value, out.stderr)
    assert studio.leaves(project["projectId"]) == before, "the original Scenario leaves were not restored"
    assert "changed by someone else" not in out.stderr, out.stderr
    assert out.cases[case_id]["attributes"] == {"message": "NOT_RUN: DX_CANCELLED"}
    if case_id == "irq-disconnected":
        assert out.cases["poll-and-irq"]["element"] == "passed"


def test_e35_result_of_another_case_is_a_mismatch(fake):
    """X10-08: a hardware result naming another case than the started one is row 2 `RESULT_MISMATCH`."""
    studio = fake(result_patch={"irq-disconnected": {"caseId": "poll-and-irq"}})
    out = run_test(studio)
    assert out.code == 4 and out.cases["irq-disconnected"]["attributes"]["type"] == "RESULT_MISMATCH"
    assert junit.from_result("poll-and-irq", hardware_result("poll-and-irq"), "run-other")["reason"] == "RESULT_MISMATCH"


def test_e35_hostile_text_keeps_the_xml_valid_and_bounded():
    """X10-08: control characters, lone surrogates and U+FFFE in server strings, an ill-formed or overlong code and an
    overlong message: the file parses, codes fall back, every message is at most 512 characters."""
    case = junit.from_result("poll-and-irq", hardware_result("poll-and-irq"))
    case["properties"]["snapshotId"] = "snap\x00\x01\x08\x0b\x1f\ud800￾<&\"end"
    case["message"] = "m\x07" * 2000
    skipped = junit.not_started("irq-disconnected", "lower_case code\x00" + "X" * 900, "detail")
    assert skipped["reason"] == "DX_TEST_NOT_STARTED"
    long_code = junit.not_started("irq-disconnected", "A" * 64)
    assert len(long_code["message"]) <= 512
    data = junit.render([case, skipped])
    root, cases = parse(data)
    value = cases["poll-and-irq"]["properties"]["snapshotId"]
    assert value.startswith("snap") and value.endswith('<&"end') and "\x00" not in value
    for element in root.iter():
        for attribute in element.attrib.values():
            assert len(attribute) <= 512
    single = hardware_result("poll-and-irq")
    single["sources"] = single["sources"][:1]  # not a valid closed result: exactly two sources are required (row 4)
    assert junit.from_result("poll-and-irq", single)["reason"] == "EVIDENCE_INCOMPLETE"


# == DX-T011 (erratum E-36): the carried Nits of the DX-T010 round-2 review ==========================================
# Each test names its finding. Tests that pass on 789df803 only close an outcome that had no test (X10R2-03); the
# others fail on it (evidence: `predecessor-checks/` of the DX-T011 bundle).

def run_signalled(studio: Fake, wait_for, *extra, name="junit.xml", after_signal=None, delay=0.3) -> Out:
    """Start `xverse-dx test`, wait until `wait_for()` is true, send SIGTERM, run `after_signal` (it may release a held
    request) and collect the one JSON object."""
    path = studio.base / name
    argv = [str(XDX), "test", "--suite", "reference-formal", "--junit", str(path), "--data-dir", str(studio.data),
            "--local-client-dir", str(studio.credential), "--json", *extra]
    process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                               env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    end = time.monotonic() + 90
    while time.monotonic() < end and not wait_for():
        time.sleep(0.05)
    assert wait_for(), "the awaited request did not arrive"
    time.sleep(delay)
    process.send_signal(signal.SIGTERM)
    if after_signal is not None:
        time.sleep(0.5)
        after_signal()
    stdout, stderr = process.communicate(timeout=90)
    return Out(subprocess.CompletedProcess(argv, process.returncode, stdout, stderr), path)


def test_e36_run_read_401_after_the_credential_reread_is_row_2_run_read_401(fake):
    """X10R2-03: the run read answering 401 after the re-read is row 2 `RUN_READ_401` for both cases."""
    studio = fake(auth_fail={"run"})
    out = run_test(studio)
    assert out.code == 4 and out.value["error"]["code"] == "DX_TEST_INCOMPLETE", (out.value, out.stderr)
    for case in CASES:
        assert out.cases[case]["element"] == "error" and out.cases[case]["attributes"]["type"] == "RUN_READ_401"


def test_e36_a_transport_error_while_polling_is_retried(fake):
    """X10R2-03: dropped run reads are retried until the bound; both cases pass and the exit is 0."""
    studio = fake(drop_run_reads=3)
    out = run_test(studio)
    assert out.code == 0 and out.counts == {"tests": "2", "failures": "0", "errors": "0", "skipped": "0"}, (out.value, out.stderr)
    assert studio.drop_run_reads == 0


def test_e36_an_unexpected_error_in_the_case_loop_is_internal_error_and_the_restore_cannot_hide_it(fake):
    """X10R2-02 (2), X10R2-03: a Scenario that stops being JSON after the readiness preflight raises a non-CliError in
    the case loop and again in the restore: both cases `NOT_RUN: DX_INTERNAL_ERROR`, the file is written, exit 4."""
    studio = fake(garbage_scenario="after-preflight")
    out = run_test(studio)
    assert out.code == 4 and out.value["error"]["code"] == "DX_INTERNAL_ERROR", (out.value, out.stderr)
    all_skipped(out, "DX_INTERNAL_ERROR")
    assert out.value["result"]["counts"]["skipped"] == 2


def test_e36_an_unexpected_error_in_steps_1_to_3_still_writes_the_file(fake):
    """X10R2-02 (1): a Scenario that is not JSON on the first project read: a skipped suite `DX_INTERNAL_ERROR`."""
    studio = fake(garbage_scenario="early")
    out = run_test(studio)
    assert out.code == 4 and out.value["error"]["code"] == "DX_INTERNAL_ERROR", (out.value, out.stderr)
    all_skipped(out, "DX_INTERNAL_ERROR")
    assert not studio.runs


def test_e36_a_write_failure_after_the_cases_is_exit_4_with_the_result_in_the_json(fake):
    """X10R2-03: the output directory loses write permission while the second case's result is served."""
    studio = fake()
    target = studio.base / "out"
    target.mkdir(mode=0o700)
    studio.on_result = lambda case: target.chmod(0o500) if case == "irq-disconnected" else None
    try:
        out = run_test(studio, name="out/junit.xml")
    finally:
        target.chmod(0o700)
    assert out.code == 4 and out.value["error"]["code"] == "DX_TEST_INCOMPLETE", (out.value, out.stderr)
    assert "could not be written" in out.value["error"]["message"] and out.data is None
    assert out.value["result"]["counts"] == {"tests": 2, "failures": 0, "errors": 0, "skipped": 0}


def test_e36_a_cancellation_before_any_case_writes_a_skipped_suite_exit_5(fake):
    """X10R2-03: SIGTERM while the first request (the disposable-root check) is in flight."""
    studio = fake(hold_status=True)
    out = run_signalled(studio, studio.status_waiting.is_set, after_signal=studio.release_status.set)
    assert out.code == 5 and out.value["error"]["code"] == "DX_CANCELLED", (out.value, out.stderr)
    assert out.counts == {"tests": "2", "failures": "0", "errors": "0", "skipped": "2"}, out.data
    assert [out.cases[case]["attributes"] for case in CASES] == [{"message": "NOT_RUN: DX_CANCELLED"}] * 2
    assert not studio.runs


def test_e36_a_signal_inside_the_restore_still_restores_and_writes_the_file(fake):
    """X10R2-01 (1), (2): both cases are finished and the restore PUT is in flight when SIGTERM arrives: the restore
    completes, the report is written (both cases passed), the exit is 5."""
    studio = fake(hold_put_leaf="poll-and-irq")
    project = studio.new_project(case_id="poll-and-irq", substituted=True)
    before = studio.leaves(project["projectId"])
    out = run_signalled(studio, studio.put_waiting.is_set, "--project", project["projectId"],
                        after_signal=studio.release_put.set, delay=0.0)
    assert out.code == 5 and out.value["error"]["code"] == "DX_CANCELLED", (out.value, out.stderr)
    assert out.counts == {"tests": "2", "failures": "0", "errors": "0", "skipped": "0"}, out.data
    assert studio.leaves(project["projectId"]) == before, "the original leaves were not restored"


def test_e36_a_signal_during_the_reports_own_write_does_not_double_write(fake, monkeypatch, capsys):
    """X10R2-01 (4): in-process; SIGTERM arrives while the early refusal's report is written. The report is written
    once, the exit is 5 and nothing claims that the path appeared during the run."""
    from xverse_studio_dx.cli import main as cli_main
    studio = fake(disposable=False)
    path = studio.base / "junit.xml"
    real_write = junit.write
    sent = []

    def write_and_signal(target, data):
        if not sent:
            sent.append(True)
            signal.raise_signal(signal.SIGTERM)  # the CLI's handler records it (inside the deferred section)
        return real_write(target, data)

    monkeypatch.setattr(junit, "write", write_and_signal)
    code = cli_main.main(["test", "--suite", "reference-formal", "--junit", str(path), "--data-dir", str(studio.data),
                          "--local-client-dir", str(studio.credential), "--json"])
    value = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert code == 5 and value["error"]["code"] == "DX_CANCELLED", value
    assert sent == [True] and path.exists()
    _root, cases = parse(path.read_bytes())
    assert [cases[case]["attributes"]["message"] for case in CASES] == ["NOT_RUN: DX_TEST_ROOT_NOT_DISPOSABLE"] * 2


def test_e36_a_cancellation_between_case_loop_and_settlement(fake, capsys):
    """DX11-R1-01: deliver a real SIGTERM at the transition after both cases completed."""
    from xverse_studio_dx.cli import main as cli_main
    studio = fake()
    project = studio.new_project(case_id="poll-and-irq", substituted=True)
    before = studio.leaves(project["projectId"])
    path = studio.base / "junit.xml"
    source, first = inspect.getsourcelines(cli_main.cmd_test)
    boundary, = [first + i for i, line in enumerate(source)
                 if line.strip() in {"def settle() -> dict:", "if written:  # settle completed cases"}]
    sent = False

    def trace(frame, event, _arg):
        nonlocal sent
        if event == "line" and frame.f_code is cli_main.cmd_test.__code__ and frame.f_lineno == boundary:
            sent = True
            signal.raise_signal(signal.SIGTERM)
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        code = cli_main.main(["test", "--suite", "reference-formal", "--junit", str(path), "--data-dir", str(studio.data),
                              "--local-client-dir", str(studio.credential), "--project", project["projectId"], "--json"])
    finally:
        sys.settrace(previous)
    value = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert sent and code == 5 and value["error"]["code"] == "DX_CANCELLED", value
    assert path.is_file(), "the cancellation lost the completed report"
    root, _cases = parse(path.read_bytes())
    assert root.get("skipped") == "0"
    assert studio.leaves(project["projectId"]) == before


def test_e36_an_oversize_document_is_bounded_by_truncation_never_by_raising():
    """X10R2-02 (3): twelve property values and a message of 512 double quotes per case (six bytes each once escaped)
    exceed 64 KiB; the document is truncated deterministically and parses."""
    cases = []
    for case_id in CASES:
        case = junit.from_result(case_id, hardware_result(case_id))
        for name in ("firmwareDigest", "installationDigest", "modelDigest", "planDigest", "expectedOutcome", "snapshotId"):
            case["properties"][name] = '"' * 512
        case["properties"]["cleanup"] = '"' * 512
        case["properties"]["caseAssessment"] = '"' * 512
        case["properties"]["firmwareVerdict"] = '"' * 512
        case["properties"]["runId"] = '"' * 512
        case["outcome"], case["reason"], case["message"] = "error", "EVIDENCE_INCOMPLETE", '"' * 512
        cases.append(case)
    assert len(junit._render(cases, 512, True)) > 64 * 1024  # without the bound the document would not fit
    data = junit.render(cases)
    assert len(data) <= 64 * 1024 and data == junit.render(cases)
    root, parsed = parse(data)
    assert set(parsed) == set(CASES) and suite_counts(root)["errors"] == "2"


@pytest.mark.parametrize("value, expected", [("released", None), ("unknown", "CLEANUP_UNKNOWN"),
                                             ("not-released", "CLEANUP_NOT_RELEASED"),
                                             pytest.param("x" * 5000, "CLEANUP_INVALID", id="overlong"),
                                             pytest.param("a b<&>", "CLEANUP_INVALID", id="markup"),
                                             ("", "CLEANUP_MISSING")])
def test_e36_the_cleanup_type_is_bounded_and_code_shaped(value, expected):
    """X10R2-02 (3): `CLEANUP_<value>` is code-shaped or `CLEANUP_INVALID`; the rendered type is at most 64 characters."""
    result = hardware_result("poll-and-irq", cleanup="released")
    result["execution"]["cleanup"] = value
    case = junit.from_result("poll-and-irq", result)
    if expected is None:
        assert case["outcome"] == "passed"
        return
    assert case["reason"] == expected and junit.CODE.fullmatch(case["reason"])
    _root, cases = parse(junit.render([case]))
    assert len(cases["poll-and-irq"]["attributes"]["type"]) <= 64


def test_e36_a_result_mismatch_keeps_the_known_snapshot_id():
    """X10R2-02 (5): `RESULT_MISMATCH` keeps the started case's snapshot."""
    case = junit.from_result("poll-and-irq", hardware_result("irq-disconnected"), "run-1", "snap-9")
    assert case["reason"] == "RESULT_MISMATCH" and case["properties"]["snapshotId"] == "snap-9"


def test_e36_the_row_2_label_names_a_status_only_when_one_was_answered(fake):
    """X10R2-02 (4): an identity proof that fails while polling (no HTTP answer for the run read) is `RUN_READ_ERROR`,
    not the identity route's status; the CLI code is in the exit message path, not in the type."""
    studio = fake(drop_run_reads=1, bad_identity_after_runs=True)
    out = run_test(studio)
    assert out.code == 4, (out.value, out.stderr)
    types = [out.cases[case]["attributes"].get("type") or out.cases[case]["attributes"].get("message") for case in CASES]
    assert types[0] == "RUN_READ_ERROR", (types, out.data)
    assert not any((t or "").startswith("RUN_READ_2") for t in types), types
