"""STV-T007: bounded trace coverage and safe, manifest-bound original artifact download.

Platform 024 design section 9 ("Argus, traces, and immutable readback"), contracts/runtime-and-evidence.md
("M2 native trace configuration and closure", "Result model and reducer", "Hardware Argus source"),
amendments A-003/A-004 and contract note R5R2-03. Acceptance links: RV-AC16 (Studio portion), RV-AC17,
RV-AC18 (historical readback portion). Evidence classes are explicit in every test name/docstring:

- FRESH NATIVE: actual Studio runs of the enrolled Renode apphost with the RV-T005 trace-capable
  qualified bundles (`m2r1-vcd`, `m2r1-none`) through the real launcher, existing preflight/run/command
  routes, persistent owner, public Maestro and both public Argus sources.
- RETAINED NATIVE COPY: an independent copy of that retained data root, read by a restarted backend
  without enrollment or tools, then deliberately damaged (SYNTHETIC tamper) where stated.
- SYNTHETIC: hand-built status/VCD bytes or forged roots through the public writer; each says so.

Inputs: env.sh (RENODE_ROOT, PLATFORM_WT). The trace bundles default to
`$PLATFORM_WT/build/rtl-verification/bundles/m2r1-{vcd,none}` with their `.trust-candidate.json` files;
`STUDIO_RTL_TRACE_BUNDLE`/`STUDIO_RTL_TRACE_TRUST` and `STUDIO_RTL_NONE_BUNDLE`/`STUDIO_RTL_NONE_TRUST`
override them. No bundle is modified; each trust candidate is copied into the test's operator area.
"""

from __future__ import annotations

from contextlib import ExitStack
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

import pytest
from fastapi.testclient import TestClient
from xverse.argus import EvidenceStore

from xverse_studio.api.app import create_app
from xverse_studio.blueprints import rtl_cosim
from xverse_studio.hardware_verification import reader as hw_reader
from xverse_studio.hardware_verification.models import HardwareResult
from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.providers.descriptors import UnavailableProvider
from xverse_studio.providers.renode_verilator import adapter as rtl_adapter
from xverse_studio.providers.renode_verilator import evidence, execution
from xverse_studio.providers.renode_verilator.enrollment import enroll, global_trace_formats
from xverse_studio.providers.renode_verilator.preparation import AdmissionRefusal, map_sources
from xverse_studio.storage.core import Problem

PLATFORM = Path(os.environ.get("PLATFORM_WT") or "/nonexistent")
RENODE = Path(os.environ.get("RENODE_ROOT") or "/nonexistent")
BUNDLES = PLATFORM / "build/rtl-verification/bundles"
TRACE_BUNDLE = Path(os.environ.get("STUDIO_RTL_TRACE_BUNDLE") or BUNDLES / "m2r1-vcd")
TRACE_TRUST = Path(os.environ.get("STUDIO_RTL_TRACE_TRUST") or BUNDLES / "m2r1-vcd.trust-candidate.json")
NONE_BUNDLE = Path(os.environ.get("STUDIO_RTL_NONE_BUNDLE") or BUNDLES / "m2r1-none")
NONE_TRUST = Path(os.environ.get("STUDIO_RTL_NONE_TRUST") or BUNDLES / "m2r1-none.trust-candidate.json")
pytestmark = pytest.mark.skipif(
    not (RENODE.is_dir() and TRACE_BUNDLE.is_dir() and TRACE_TRUST.is_file() and NONE_BUNDLE.is_dir()
         and NONE_TRUST.is_file()),
    reason="Requires the RV-T005 trace-capable qualified bundles, trust candidates and Renode root (env.sh).")
RESULT_ROUTE = "/api/v1/runs/{}/hardware-result"
ARTIFACT_ROUTE = "/api/v1/runs/{}/hardware-artifacts/{}"
ORACLE = {"poll-and-irq": {"verdictWord": 0x600D600D, "irqCount": 1, "mailboxResult": 0x23456789, "stage": 8,
                           "ipStatus": 2, "ipResult": 0x23456789, "pending": 0},
          "irq-disconnected": {"verdictWord": 0xBAD00008, "irqCount": 0, "mailboxResult": 1, "stage": 6,
                               "ipStatus": 2, "ipResult": 0x23456789, "pending": 1}}
MEDIA = {"capture": "application/json", "provenance": "application/json", "build-receipt": "application/json",
         "source-provenance": "application/json", "trace-status": "application/json", "trace": "text/vnd.xverse.vcd"}


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


# -- real launcher with an explicitly selected bundle ---------------------------------------------

def serving(tmp, monkeypatch, bundle, trust_source, body, data_name="data"):
    """Run `body(app, client)` inside the real launcher while it holds the data-root anchor."""
    from xverse_studio.host import launcher

    trust = tmp / "operator" / (bundle.name + ".trust.json")
    trust.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(trust_source, trust)
    data = tmp / data_name
    result = {}
    monkeypatch.setattr(sys, "argv", ["xverse-studio", "--data-dir", str(data), "--port", "8765",
                                      "--renode-root", str(RENODE), "--rtl-reference-bundle", str(bundle),
                                      "--rtl-trust-record", str(trust)])

    def serve(app, **_options):
        token = json.loads((data / "bootstrap.json").read_text())["bootstrapToken"]
        client = TestClient(app, base_url="http://127.0.0.1:8765")
        client.headers["Origin"] = "http://127.0.0.1:8765"
        response = client.post("/api/v1/session", json={"bootstrapToken": token})
        assert response.status_code == 200, response.text
        client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
        with client:
            result["value"] = body(app, client)

    monkeypatch.setattr(launcher.uvicorn, "run", serve)
    launcher.main()
    return result["value"]


def documents_of(project):
    return {d["path"]: (doc_id, d) for doc_id, d in project["documents"].items()}


def put(client, project, key, value):
    doc_id, _document = documents_of(project)["xdl/" + rtl_cosim.FILENAMES[key]]
    response = client.put(f"/api/v1/projects/{project['projectId']}/documents/{doc_id}",
                          json={"content": rtl_cosim.serialize(value), "format": "json"},
                          headers={"If-Match": f'"{project["revision"]}"'})
    assert response.status_code == 200, response.text
    return response.json()


def applied_project(client, build, case_id, trace):
    response = client.post("/api/v1/projects", json={"name": "rtl trace", "blueprintRef": "m55-rtl-reference"})
    assert response.status_code == 201, response.text
    project = response.json()
    resources = {key: json.loads(documents_of(project)["xdl/" + name][1]["content"])
                 for key, name in rtl_cosim.FILENAMES.items()}
    applied = rtl_cosim.apply_enrolled_build(resources, build, case_id, trace)
    project = put(client, project, "deployment", applied["deployment"])
    return put(client, project, "scenario", applied["scenario"])


def preflight(client, project):
    response = client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                           json={"revision": project["revision"], "providerId": "renode.verilator"})
    assert response.status_code == 200, response.text
    return response.json()


def start(client, ready, key):
    response = client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"], "preflightId": ready["preflightId"]},
                           headers={"Idempotency-Key": key})
    assert response.status_code == 202, response.text
    return response.json()


def wait_run(client, run_id, predicate, timeout=90):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        run = client.get(f"/api/v1/runs/{run_id}").json()
        if predicate(run):
            return run
        time.sleep(0.05)
    raise AssertionError(f"run did not reach the expected state: {run}")


def terminal(run):
    return run["state"] in ("stopped", "failed")


def manifest_entries(data, run_id):
    root = evidence.hardware_root(data, run_id)
    manifest = json.loads((root / "manifest.json").read_bytes())
    return {entry["path"]: entry for entry in manifest["artifacts"]}


def artifact_ids(data, run_id):
    """role -> opaque ID, computed from the retained manifest with the contract formula (test-side)."""
    names = {name: role for role, (name, _limit) in evidence.FILES.items()}
    return {names[path]: evidence.artifact_id(run_id, path, "sha256:" + entry["sha256"])
            for path, entry in manifest_entries(data, run_id).items()}


@pytest.fixture(scope="module")
def native(tmp_path_factory):
    """FRESH NATIVE runs on the trace-capable `m2r1-vcd` installation and on `m2r1-none`.

    vcd installation: positive and IRQ-negative VCD runs, a trace-off run (default) and a VCD run
    stopped by the user before the trace closed. none installation: one trace-off run, and the VCD
    authoring choice refused for that build. All downloads are read in process before shutdown.
    """
    tmp = tmp_path_factory.mktemp("stv-t007-native")
    out = {"runs": {}}
    with pytest.MonkeyPatch.context() as patch:
        def body(app, client):
            binding = app.state.studio.runs.installed_providers["renode.verilator"]
            extension = binding.enrollment.hardware_verification()
            build = extension["enrolledBuilds"][0]
            out["extension"] = extension
            for name, case_id, trace in (("vcd-positive", "poll-and-irq", rtl_cosim.TRACE_VCD),
                                         ("vcd-negative", "irq-disconnected", rtl_cosim.TRACE_VCD),
                                         ("trace-off", "poll-and-irq", rtl_cosim.TRACE_NONE)):
                ready = preflight(client, applied_project(client, build, case_id, trace))
                assert ready["status"] == "ready", ready["diagnostics"]
                accepted = start(client, ready, "stv-t007-" + name)
                started = time.monotonic()
                final = wait_run(client, accepted["runId"], terminal)
                run_id = accepted["runId"]
                result = client.get(RESULT_ROUTE.format(run_id))
                out["runs"][name] = {"runId": run_id, "final": final, "elapsed": time.monotonic() - started,
                                     "readiness": ready["readiness"], "status": result.status_code,
                                     "result": result.json(), "text": result.text}
            # User stop before the trace closes: no finalized native status exists.
            ready = preflight(client, applied_project(client, build, "poll-and-irq", rtl_cosim.TRACE_VCD))
            accepted = start(client, ready, "stv-t007-stop")
            running = wait_run(client, accepted["runId"], lambda r: r["state"] in ("running", "stopped", "failed"))
            response = client.post(f"/api/v1/runs/{accepted['runId']}/commands",
                                   json={"kind": "stop", "expectedStateVersion": running["stateVersion"]},
                                   headers={"Idempotency-Key": "stv-t007-stop-1"})
            final = wait_run(client, accepted["runId"], terminal)
            out["runs"]["vcd-stopped"] = {"runId": accepted["runId"], "final": final, "command": response.status_code,
                                          "runningState": running["state"],
                                          "result": client.get(RESULT_ROUTE.format(accepted["runId"])).json()}
            # Every retained original of the positive VCD run, downloaded through the route.
            run_id = out["runs"]["vcd-positive"]["runId"]
            data = tmp / "vcd"
            out["downloads"] = {}
            for role, identifier in artifact_ids(data, run_id).items():
                response = client.get(ARTIFACT_ROUTE.format(run_id, identifier))
                out["downloads"][role] = {"id": identifier, "status": response.status_code,
                                          "headers": dict(response.headers), "content": response.content}
            out["openapi"] = client.get("/api/v1/openapi.json").json()
            out["unauthenticated"] = TestClient(app, base_url="http://127.0.0.1:8765").get(
                ARTIFACT_ROUTE.format(run_id, out["downloads"]["trace"]["id"])).status_code
            return out

        serving(tmp, patch, TRACE_BUNDLE, TRACE_TRUST, body, data_name="vcd")

        def none_body(app, client):
            binding = app.state.studio.runs.installed_providers["renode.verilator"]
            extension = binding.enrollment.hardware_verification()
            build = extension["enrolledBuilds"][0]
            refused = preflight(client, applied_project(client, build, "poll-and-irq", rtl_cosim.TRACE_VCD))
            ready = preflight(client, applied_project(client, build, "poll-and-irq", rtl_cosim.TRACE_NONE))
            assert ready["status"] == "ready", ready["diagnostics"]
            accepted = start(client, ready, "stv-t007-none")
            final = wait_run(client, accepted["runId"], terminal)
            return {"extension": extension, "refused": refused, "runId": accepted["runId"], "final": final,
                    "result": client.get(RESULT_ROUTE.format(accepted["runId"])).json()}

        out["none"] = serving(tmp, patch, NONE_BUNDLE, NONE_TRUST, none_body, data_name="none")
    out.update(data=tmp / "vcd", none_data=tmp / "none", tmp=tmp)
    return out


def copied(native, tmp_path, name="data"):
    target = tmp_path / "copy"
    shutil.copytree(native[name], target, symlinks=True)
    return target


def readback(data, installed=None):
    """A restarted backend on retained data: no enrollment and no simulator tools are consulted."""
    stack = ExitStack()
    prepared = stack.enter_context(prepare_root(data))
    stack.enter_context(own_root(prepared))
    app = create_app(data, allowed_hosts=["testserver"], bootstrap_token="test-bootstrap",
                     installed_providers=installed)
    client = TestClient(app, base_url="http://testserver")
    client.headers["Origin"] = "http://testserver"
    client.__enter__()
    response = client.post("/api/v1/session", json={"bootstrapToken": "test-bootstrap"})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
    stack.callback(client.__exit__, None, None, None)
    return stack, client, app


def fetch(data, run_id, artifact_id):
    stack, client, _app = readback(data)
    with stack:
        response = client.get(ARTIFACT_ROUTE.format(run_id, artifact_id))
        return response.status_code, response.headers, response.content


def get_result(data, run_id, installed=None):
    stack, client, _app = readback(data, installed)
    with stack:
        response = client.get(RESULT_ROUTE.format(run_id))
        return response.status_code, response.json()


def unlock(path):
    path.chmod(0o600)
    return path


# =====================================================================================
# Admission of the trace-capable bundles (enrollment, descriptor, preparation)
# =====================================================================================

def test_trace_capable_bundle_advertises_m2_formats_and_none_bundle_stays_m1(native):
    """FRESH NATIVE enrollment: host formats follow the enrolled qualified capability."""
    vcd, none = native["extension"], native["none"]["extension"]
    assert vcd["enrolledBuilds"][0]["traceCapability"] == "vcd"
    assert (vcd["traceFormats"], vcd["externalComparison"]) == (["none", "vcd"], True)
    assert none["enrolledBuilds"][0]["traceCapability"] == "none"
    assert (none["traceFormats"], none["externalComparison"]) == (["none"], False)
    assert global_trace_formats([{"traceCapability": "none"}]) == ("none",)
    assert global_trace_formats([{"traceCapability": "none"}, {"traceCapability": "vcd"}]) == ("none", "vcd")


def test_vcd_authoring_is_refused_for_a_none_build_before_any_run(native):
    """FRESH NATIVE m2r1-none installation: a `vcd` choice cannot upgrade a trace-off build."""
    refused = native["none"]["refused"]
    assert refused["status"] != "ready"
    assert any((d.get("code"), d.get("reason")) == ("RTL_PROFILE_UNSUPPORTED", "TRACE_UNSUPPORTED")
               for d in refused["diagnostics"]), refused["diagnostics"]
    final = native["none"]["final"]
    assert final["state"] == "stopped" and final["cleanup"] == "complete", final
    result = native["none"]["result"]
    assert result["trace"]["status"] == "disabled" and (result["firmwareVerdict"], result["caseAssessment"]) == (
        "pass", "pass")


def test_preparation_maps_only_the_two_exact_trace_objects(tmp_path):
    """Real enrollment of the trace-capable bundle; SYNTHETIC trace-object edits refuse before any launch."""
    trust = tmp_path / "vcd.json"
    shutil.copyfile(TRACE_TRUST, trust)
    with prepare_root(tmp_path / "data") as prepared, own_root(prepared) as anchor:
        enrollment = enroll(anchor, renode_root=RENODE, bundle_root=TRACE_BUNDLE, trust_record=trust)
        build = enrollment.hardware_verification()["enrolledBuilds"][0]

        def documents(trace):
            resources = rtl_cosim.static_resources()
            resources.update(rtl_cosim.apply_enrolled_build(resources, build, "poll-and-irq"))
            resources["scenario"]["extensions"]["io.xverse.verification.rtl"]["trace"] = trace
            return {"xdl/" + rtl_cosim.FILENAMES[key]: rtl_cosim.serialize(value) for key, value in resources.items()}

        mapped = map_sources(documents(dict(rtl_cosim.TRACE_VCD)), enrollment)
        assert mapped.private_config["profile"]["trace"] == rtl_cosim.TRACE_VCD
        assert map_sources(documents({"format": "none"}), enrollment).private_config["profile"]["trace"] == {
            "format": "none"}
        for trace in ({**rtl_cosim.TRACE_VCD, "maxBytes": 8388609}, {**rtl_cosim.TRACE_VCD, "maxCycles": 110001},
                      {**rtl_cosim.TRACE_VCD, "signalSet": "all"}, {"format": "vcd"}, {"format": "fst"},
                      {**rtl_cosim.TRACE_VCD, "maxBytes": 8388608.0}):
            with pytest.raises(AdmissionRefusal) as error:
                map_sources(documents(trace), enrollment)
            assert (error.value.code, error.value.reason) == ("RTL_PROFILE_UNSUPPORTED", "TRACE_INVALID")


# =====================================================================================
# FRESH NATIVE trace runs: honest partial coverage, unchanged HAL capture
# =====================================================================================

@pytest.mark.parametrize("name,case_id", [("vcd-positive", "poll-and-irq"), ("vcd-negative", "irq-disconnected")])
def test_native_vcd_run_reports_partial_cycle_cap_coverage_without_changing_hal(native, name, case_id):
    """FRESH NATIVE: A-004 accepted partial/cycle-cap coverage; the seven HAL words equal the oracle."""
    item = native["runs"][name]
    final, result = item["final"], item["result"]
    assert item["status"] == 200 and final["state"] == "stopped" and final["cleanup"] == "complete", final
    HardwareResult.model_validate(result, strict=True)
    assert item["readiness"]["resources"]["facts"]["stagingPath"] == {"symlinkFree": True, "reason": None,
                                                                      "requiredForTrace": True}
    assert [s["raw"] for s in result["capture"]["data"]["snapshots"]] == [ORACLE[case_id]] * 2
    expected = {"poll-and-irq": ("pass", "pass"), "irq-disconnected": ("fail", "pass")}[case_id]
    assert (result["firmwareVerdict"], result["caseAssessment"]) == expected
    data = native["data"]
    root = evidence.hardware_root(data, item["runId"])
    status = json.loads((root / "trace-status.json").read_bytes())
    waveform = (root / "trace.vcd").read_bytes()
    trace = result["trace"]
    assert trace == {"status": "partial", "artifactId": artifact_ids(data, item["runId"])["trace"],
                     "bytes": len(waveform), "lastCycle": "110000", "clockDomain": "rtl-reference-rising-edges",
                     "origin": "before-first-reset-tick", "includesReset": True, "tickMeaning": "completed-rising-edge",
                     "reason": "cycle-cap"}
    # Native facts: the requested interval exceeded the reviewed cap; no sample past it is claimed.
    assert (status["status"], status["reason"], status["lastCycle"]) == ("partial", "cycle-cap", "110000")
    assert int(status["lastObservedCycle"]) > 110000 and status["sizeBytes"] == len(waveform) <= 8 * 1024 * 1024
    assert status["runId"] == item["runId"] and status["captureNonce"] == result["capture"]["data"]["captureNonce"]
    assert "RTL_TRACE_PARTIAL" in result["reasonCodes"] and "RTL_TRACE_UNAVAILABLE" not in result["reasonCodes"]
    assert result["clocks"]["rtl"]["lastCycle"] == "110000" and result["clocks"]["rtl"]["vcdTimescale"] == "1 ns"
    assert result["clocks"]["rtl"]["timestampMapping"] == "no-cross-domain-mapping"
    assert any("partial means the waveform stopped" in line for line in result["limitations"])
    provenance = json.loads((root / "provenance.json").read_bytes())
    assert evidence.TRACE_PROVENANCE_LIMITATION in provenance["limitations"]
    execution_trace = final["runtimeStatus"]["execution"]["trace"]
    assert execution_trace["verification"] == "verified" and execution_trace["traceDigest"] == H(waveform)
    assert final["runtimeStatus"]["execution"]["hardwareEvidence"]["trace"] == "retained"
    # The VCD is the bounded public signal set at a local 1 ns scale.
    execution.check_vcd_header(waveform)
    assert waveform.startswith(b"$") and b"$timescale 1ns $end" in waveform[:4096]


def test_native_trace_off_run_on_trace_capable_installation_is_disabled_by_default(native):
    """FRESH NATIVE: trace `none` retains no waveform/status and claims no RTL cycle."""
    item = native["runs"]["trace-off"]
    result = item["result"]
    assert item["final"]["state"] == "stopped" and result["trace"] == {
        "status": "disabled", "artifactId": None, "bytes": 0, "lastCycle": None,
        "clockDomain": "rtl-reference-rising-edges", "origin": "before-first-reset-tick", "includesReset": True,
        "tickMeaning": "completed-rising-edge", "reason": None}
    assert [s["raw"] for s in result["capture"]["data"]["snapshots"]] == [ORACLE["poll-and-irq"]] * 2
    assert result["clocks"]["rtl"]["lastCycle"] is None and result["clocks"]["rtl"]["vcdTimescale"] is None
    assert set(manifest_entries(native["data"], item["runId"])) == {"capture.json", "provenance.json",
                                                                    "build-receipt.json", "reference-provenance.json"}
    assert "trace" not in item["final"]["runtimeStatus"]["execution"] or \
        item["final"]["runtimeStatus"]["execution"]["trace"] is None
    assert item["readiness"]["resources"]["facts"]["stagingPath"]["requiredForTrace"] is False


def test_native_user_stop_keeps_cancellation_and_trace_facts_independent(native):
    """FRESH NATIVE user stop of a VCD run at `running`.

    At the reference timing the fixed script has normally already closed the trace when the stop marker
    is observed, so the measured status is retained and the cancellation stays a separate lifecycle fact.
    If the stop wins before the close, no finalized status exists and the trace is `missing-status`;
    `.tmp` bytes are never admitted. (Native cancel-before-close itself is qualified by RV-T005 case
    `trace-cancel-before-close`; the Studio missing-status mapping is covered by the component test below.)
    """
    item = native["runs"]["vcd-stopped"]
    assert item["command"] == 202 and item["runningState"] == "running", item
    result, final = item["result"], item["final"]
    execution_facts = final["runtimeStatus"]["execution"]
    assert final["state"] == "stopped" and execution_facts["stopReason"] == "user-stop"
    assert "RTL_CANCELLED" in result["reasonCodes"] and result["execution"]["stopReason"] == "user-stop"
    entries = manifest_entries(native["data"], item["runId"])
    recorded = execution_facts["trace"]
    if recorded["verification"] == "verified":
        assert (result["trace"]["status"], result["trace"]["reason"]) == ("partial", "cycle-cap")
        assert result["trace"]["artifactId"] == artifact_ids(native["data"], item["runId"])["trace"]
        assert {"trace.vcd", "trace-status.json"} <= set(entries)
    else:
        assert recorded["verification"] == "missing-status"
        assert (result["trace"]["status"], result["trace"]["reason"]) == ("unavailable", "missing-status")
        assert {"trace.vcd", "trace-status.json"}.isdisjoint(entries)
    assert not any(path.endswith(".tmp") for path in entries)


# =====================================================================================
# Manifest-bound original download (route, headers, bounds)
# =====================================================================================

def test_every_retained_original_downloads_byte_identically_with_fixed_headers(native):
    """FRESH NATIVE: six retained roles, exact bytes, fixed media types and attachment disposition."""
    run_id = native["runs"]["vcd-positive"]["runId"]
    root = evidence.hardware_root(native["data"], run_id)
    downloads = native["downloads"]
    assert set(downloads) == set(MEDIA)
    for role, item in downloads.items():
        name = evidence.FILES[role][0]
        original = (root / name).read_bytes()
        headers = item["headers"]
        assert item["status"] == 200 and item["content"] == original, role
        assert headers["content-type"] == MEDIA[role]
        assert headers["content-disposition"] == f'attachment; filename="{run_id}.{name}"'
        assert headers["cache-control"] == "no-store" and headers["x-content-type-options"] == "nosniff"
        assert headers["content-security-policy"] == ("default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
                                                      "form-action 'none'; sandbox")
        assert headers["x-xverse-artifact-id"] == item["id"]
        assert headers["content-digest"] == "sha-256=:" + base64.b64encode(
            hashlib.sha256(original).digest()).decode() + ":"
        assert int(headers["content-length"]) == len(original) <= 8 * 1024 * 1024
    result = native["runs"]["vcd-positive"]["result"]
    assert downloads["trace"]["id"] == result["trace"]["artifactId"]
    assert downloads["provenance"]["id"] == result["provenance"]["artifactId"]
    assert downloads["build-receipt"]["id"] == result["provenance"]["build"]["receipt"]["artifactId"]
    assert downloads["source-provenance"]["id"] == result["provenance"]["build"]["sourceProvenance"]["artifactId"]
    for item in downloads.values():
        text = json.dumps({k: v for k, v in item["headers"].items()})
        for private in (str(native["tmp"]), str(RENODE), str(TRACE_BUNDLE), "/staging/", "child-env"):
            assert private not in text
    assert native["unauthenticated"] in (401, 403)


def test_openapi_publishes_the_bounded_attachment_route(native):
    path = native["openapi"]["paths"]["/api/v1/runs/{runId}/hardware-artifacts/{artifactId}"]
    assert set(path) == {"get"}
    content = path["get"]["responses"]["200"]["content"]
    assert set(content) == {"application/json", "text/vnd.xverse.vcd"}
    parameters = {p["name"]: p["schema"] for p in path["get"]["parameters"]}
    assert parameters["artifactId"]["pattern"] == "^a-[0-9a-f]{32}$"


@pytest.mark.parametrize("identifier,statuses", [
    ("a-" + "0" * 32, (404,)), ("a-" + "F" * 32, (422,)), ("a-" + "0" * 31, (422,)), ("trace.vcd", (422,)),
    ("..%2Ftrace.vcd", (404, 422)), ("a-" + "0" * 32 + "%2F..", (404, 422)), ("capture", (422,)),
    ("a-" + "0" * 32 + ".vcd", (422,)),
])
def test_ids_never_become_filesystem_selectors(native, tmp_path, identifier, statuses):
    """RETAINED NATIVE COPY: unknown/malformed/traversal IDs are refused without returning bytes."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    status, headers, content = fetch(data, run_id, identifier)
    assert status in statuses and b"$timescale" not in content and "content-disposition" not in headers


def test_artifact_id_of_another_run_or_unknown_run_is_refused(native, tmp_path):
    data = copied(native, tmp_path)
    positive, negative = native["runs"]["vcd-positive"]["runId"], native["runs"]["vcd-negative"]["runId"]
    other = artifact_ids(data, negative)["trace"]
    assert fetch(data, positive, other)[0] == 404
    assert fetch(data, "run-does-not-exist", other)[0] == 404


def test_download_bound_is_enforced_before_any_byte(native, tmp_path, monkeypatch):
    """RETAINED NATIVE COPY with a SYNTHETIC lowered bound: 413, no bytes."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    monkeypatch.setattr(hw_reader, "MAX_DOWNLOAD_BYTES", 1024 * 1024)
    status, headers, content = fetch(data, run_id, artifact_ids(data, run_id)["trace"])
    assert status == 413 and b"$timescale" not in content and json.loads(content)["code"] == "RTL_LIMIT_EXCEEDED"


# =====================================================================================
# Current integrity, tamper, links, type spoofing
# =====================================================================================

@pytest.mark.parametrize("damage", ["flip", "truncate", "remove", "symlink", "hardlink-grow"])
def test_damaged_waveform_downgrades_integrity_and_is_never_served(native, tmp_path, damage):
    """RETAINED NATIVE COPY, SYNTHETIC damage: trace unavailable/integrity-invalid, download refused."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    root = evidence.hardware_root(data, run_id)
    path = unlock(root / "trace.vcd")
    original = path.read_bytes()
    manifest_before = (root / "manifest.json").read_bytes()
    identifier = artifact_ids(data, run_id)["trace"]
    if damage == "flip":
        path.write_bytes(original[:-10] + bytes([original[-10] ^ 1]) + original[-9:])
    elif damage == "truncate":
        path.write_bytes(original[: len(original) // 2])
    elif damage == "remove":
        path.unlink()
    elif damage == "symlink":
        outside = tmp_path / "outside.vcd"
        outside.write_bytes(original)
        path.unlink()
        path.symlink_to(outside)
    else:
        path.write_bytes(original + b"#999999999\n")
    status, headers, content = fetch(data, run_id, identifier)
    assert status in (404, 409) and b"$timescale" not in content
    assert json.loads(content)["code"] in ("RTL_ARTIFACT_MISMATCH", "RTL_ARTIFACT_UNAVAILABLE")
    status, result = get_result(data, run_id)
    assert status == 200 and result["trace"]["status"] == "unavailable"
    assert result["trace"]["reason"] == "integrity-invalid" and result["trace"]["artifactId"] is None
    assert result["sources"][1]["integrity"] == "invalid" and "RTL_TRACE_UNAVAILABLE" in result["reasonCodes"]
    # The HAL capture's own verified bytes and the firmware verdict stay visible facts.
    assert result["capture"] is not None and result["firmwareVerdict"] == "pass"
    assert (root / "manifest.json").read_bytes() == manifest_before


def test_tampered_status_is_integrity_invalid_and_restoring_bytes_restores_it(native, tmp_path):
    """RETAINED NATIVE COPY, SYNTHETIC status edit (same length), then exact restoration."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    root = evidence.hardware_root(data, run_id)
    path = unlock(root / "trace-status.json")
    original = path.read_bytes()
    path.write_bytes(original.replace(b'"partial"', b'"complet"'))
    status, result = get_result(data, run_id)
    assert result["trace"]["reason"] == "integrity-invalid" and result["sources"][1]["integrity"] == "invalid"
    assert fetch(data, run_id, artifact_ids(data, run_id)["trace"])[0] == 409
    path.write_bytes(original)
    assert get_result(data, run_id)[1] == native["runs"]["vcd-positive"]["result"]


def _rewrite_root(data, run_id, snapshot, *, trace_status, trace, capture, provenance=None, receipt=None,
                  source_provenance=None):
    """SYNTHETIC: replace the hardware root through the public writer with chosen members."""
    configuration = snapshot["configuration"]
    target = evidence.hardware_root(data, run_id)
    if target.exists():
        kept = 0
        while target.with_name(f"{target.name}.original{kept}").exists():
            kept += 1
        target.rename(target.with_name(f"{target.name}.original{kept}"))
    writer = evidence.HardwareEvidenceWriter(
        data, run_id=run_id, snapshot_id=snapshot["snapshotId"], plan_digest=snapshot["planDigest"],
        input_semantic_digest=snapshot["semanticDigest"], implementation_digest=configuration["implementationDigest"],
        installation_digest=configuration["installationDigest"], entry_monotonic_ns=time.monotonic_ns())
    writer.open(snapshot["plan"])
    writer.retain(capture=capture, trace_status=trace_status, trace=trace, provenance=provenance, receipt=receipt,
                  source_provenance=source_provenance)
    assert writer.finalize() == "complete"
    return target


def _frozen(data, run_id):
    stack, _client, app = readback(data)
    with stack:
        store = app.state.studio.runs.store
        run = store.get("run", run_id)
        return run, store.get("snapshot", run["snapshotId"])


@pytest.mark.parametrize("payload", [b"<html><script>alert(1)</script></html>\n", b'{"not":"a waveform"}\n',
                                     b"\x7fELF\x02\x01\x01" + b"\x00" * 64])
def test_type_spoofed_waveform_in_a_consistent_manifest_is_refused(native, tmp_path, payload):
    """SYNTHETIC forged-but-consistent root (public writer): bytes that are not the admitted VCD header."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    root = evidence.hardware_root(data, run_id)
    status = json.loads((root / "trace-status.json").read_bytes())
    status["sizeBytes"] = len(payload)
    status_bytes = json.dumps(status, sort_keys=True, separators=(",", ":")).encode()
    capture = (root / "capture.json").read_bytes()
    run, snapshot = _frozen(data, run_id)
    _rewrite_root(data, run_id, snapshot, trace_status=status_bytes, trace=payload, capture=capture)
    ids = artifact_ids(data, run_id)
    code, headers, content = fetch(data, run_id, ids["trace"])
    assert code == 409 and payload not in content and "content-disposition" not in headers
    code, result = get_result(data, run_id)
    assert result["trace"] == {**result["trace"], "status": "unavailable", "reason": "integrity-invalid"}
    # One shared integrity decision (T7-02): no member of a source the result reports invalid is served.
    assert code == 200 and result["sources"][1]["integrity"] == "invalid"
    for role in ids:
        assert fetch(data, run_id, ids[role])[0] == 409, role


def test_waveform_without_status_or_with_unavailable_status_is_not_admitted(native, tmp_path):
    """SYNTHETIC roots via the public writer: a waveform is admitted only with its verified status."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    root = evidence.hardware_root(data, run_id)
    capture = (root / "capture.json").read_bytes()
    waveform = (root / "trace.vcd").read_bytes()
    status = json.loads((root / "trace-status.json").read_bytes())
    run, snapshot = _frozen(data, run_id)
    configuration = snapshot["configuration"]
    original = root.rename(root.with_name(root.name + ".kept"))
    writer = evidence.HardwareEvidenceWriter(
        data, run_id=run_id, snapshot_id=snapshot["snapshotId"], plan_digest=snapshot["planDigest"],
        input_semantic_digest=snapshot["semanticDigest"], implementation_digest=configuration["implementationDigest"],
        installation_digest=configuration["installationDigest"], entry_monotonic_ns=time.monotonic_ns())
    writer.open(snapshot["plan"])
    with pytest.raises(evidence.HardwareEvidenceError) as error:
        writer.retain(capture=capture, trace=waveform)
    assert error.value.reason == "TRACE_STATUS_MISSING"
    writer.abort(error.value.reason)
    shutil.rmtree(root)
    original.rename(root)

    def without_record(run):
        changed = json.loads(json.dumps(run))
        changed["runtimeStatus"]["execution"].pop("trace")
        return _consistent(changed, data, run_id)  # the rest of the record matches the rewritten root

    unavailable = {**status, "status": "unavailable", "reason": "missing-signals"}
    _rewrite_root(data, run_id, snapshot, capture=capture, trace=None,
                  trace_status=json.dumps(unavailable, sort_keys=True, separators=(",", ":")).encode())
    # The provider's own runtime record names the original status digest: a replaced status disagrees.
    code, result = get_result(data, run_id)
    assert (result["trace"]["status"], result["trace"]["reason"]) == ("unavailable", "integrity-invalid")
    # Without that record the retained native status itself is projected unchanged.
    result = hw_reader.build_hardware_result(without_record(run), snapshot, data)
    assert (result["trace"]["status"], result["trace"]["reason"]) == ("unavailable", "missing-signals")
    assert result["sources"][1]["integrity"] == "valid" and "RTL_TRACE_UNAVAILABLE" in result["reasonCodes"]
    other = {**status, "captureNonce": "0" * 32}
    shutil.rmtree(root)
    _rewrite_root(data, run_id, snapshot, capture=capture, trace=waveform,
                  trace_status=json.dumps(other, sort_keys=True, separators=(",", ":")).encode())
    result = hw_reader.build_hardware_result(without_record(run), snapshot, data)
    assert (result["trace"]["status"], result["trace"]["reason"]) == ("unavailable", "integrity-invalid")
    shutil.rmtree(root)
    _rewrite_root(data, run_id, snapshot, capture=capture, trace=waveform,
                  trace_status=json.dumps(status, sort_keys=True, separators=(",", ":")).encode())
    result = hw_reader.build_hardware_result(without_record(run), snapshot, data)
    assert (result["trace"]["status"], result["trace"]["reason"]) == ("partial", "cycle-cap")


# =====================================================================================
# Historical readback without tools
# =====================================================================================

def test_historical_trace_readback_and_download_without_tools_or_enrollment(native, tmp_path, monkeypatch):
    """RETAINED NATIVE COPY read by a restarted backend with no renode.verilator installed."""
    from xverse_studio.providers.renode_verilator import enrollment as enrollment_module, installation

    def forbidden(*_args, **_kwargs):
        raise AssertionError("historical readback consulted current tools or enrollment")

    for module in (installation, enrollment_module):
        for name in ("runtime_closure", "read_bundle", "implementation_files", "installed_platform_revision",
                     "enroll", "read_file"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, forbidden)
    for name in ("verify_current", "check_trust_record", "read_original_member"):
        monkeypatch.setattr(enrollment_module.Enrollment, name, forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    for installed in (None, {"renode.verilator": UnavailableProvider("renode.verilator",
                                                                     "RTL_INSTALLATION_UNAVAILABLE")}):
        status, result = get_result(data, run_id, installed)
        assert status == 200 and result == native["runs"]["vcd-positive"]["result"]
    status, headers, content = fetch(data, run_id, result["trace"]["artifactId"])
    assert status == 200 and content == native["downloads"]["trace"]["content"]


# =====================================================================================
# Component checks: native status parser, VCD header, post-release retention, staging path
# =====================================================================================

def _status(**changes):
    value = {"schemaVersion": "xverse.hardware-trace/1.0", "runId": "run-1", "captureNonce": "ab" * 16,
             "signalSet": "reference-public-v1", "status": "partial", "reason": "cycle-cap", "sizeBytes": 10,
             "lastCycle": "110000", "lastObservedCycle": "110066", "clockDomain": "rtl-reference-rising-edges",
             "origin": "before-first-reset-tick", "includesReset": True, "tickMeaning": "completed-rising-edge",
             "vcdTimescale": "1ns"}
    value.update(changes)
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


@pytest.mark.parametrize("changes,token", [
    ({"extra": 1}, "TRACE_STATUS_FIELDS"), ({"schemaVersion": "xverse.hardware-trace/2.0"}, "TRACE_STATUS_CONSTANTS"),
    ({"signalSet": "all"}, "TRACE_STATUS_CONSTANTS"), ({"includesReset": 1}, "TRACE_STATUS_CONSTANTS"),
    ({"captureNonce": "AB" * 16}, "TRACE_STATUS_IDENTITY"), ({"status": "done"}, "TRACE_STATUS_VALUE"),
    ({"reason": "other"}, "TRACE_STATUS_VALUE"), ({"sizeBytes": 8388609}, "TRACE_STATUS_SIZE"),
    ({"sizeBytes": 1.0}, "TRACE_STATUS_MALFORMED"), ({"lastCycle": 110000}, "TRACE_STATUS_CYCLE"),
    ({"lastCycle": "0110000"}, "TRACE_STATUS_CYCLE"), ({"vcdTimescale": "1 ns"}, "TRACE_STATUS_TIMESCALE"),
    ({"status": "complete"}, "TRACE_STATUS_REASON"), ({"reason": "missing-signals"}, "TRACE_STATUS_REASON"),
    ({"lastCycle": "110067"}, "TRACE_STATUS_COVERAGE"), ({"lastCycle": "110001", "lastObservedCycle": "110066"},
                                                         "TRACE_STATUS_COVERAGE"),
    ({"status": "complete", "reason": None}, "TRACE_STATUS_COVERAGE"), ({"sizeBytes": 0}, "TRACE_STATUS_COVERAGE"),
])
def test_trace_status_parser_is_closed_and_consistent(changes, token):
    """SYNTHETIC status documents against the closed native contract."""
    with pytest.raises(ValueError) as error:
        execution.parse_trace_status(_status(**changes))
    assert str(error.value) == token
    assert execution.parse_trace_status(_status())["status"] == "partial"
    assert execution.parse_trace_status(_status(status="complete", reason=None, lastCycle="100000",
                                                lastObservedCycle="100000"))
    assert execution.parse_trace_status(_status(status="unavailable", reason="io-error", sizeBytes=0,
                                                lastCycle=None, lastObservedCycle=None, vcdTimescale=None))
    for raw in (b"", b"\xef\xbb\xbf" + _status(), _status()[:-1], b'{"a":1,"a":2}', b"[]", b"x" * 4097):
        with pytest.raises(ValueError):
            execution.parse_trace_status(raw)


def test_vcd_header_check_rejects_spoofed_or_incomplete_headers(native):
    """REAL NATIVE waveform header, plus SYNTHETIC variations."""
    root = evidence.hardware_root(native["data"], native["runs"]["vcd-positive"]["runId"])
    waveform = (root / "trace.vcd").read_bytes()
    assert execution.check_vcd_header(waveform)
    head, tail = waveform.split(b"$enddefinitions $end", 1)
    for bad in (b"", b"<html>" + waveform, waveform.replace(b"$timescale 1ns $end", b"$timescale 1ps $end", 1),
                head.replace(b" busy ", b" bsy ") + b"$enddefinitions $end" + tail,
                head.replace(b"$version", b"$ver\x01sion", 1) + b"$enddefinitions $end" + tail,
                waveform.replace(b"$enddefinitions $end", b"$enddefinition $end", 1), b"x" * (8 * 1024 * 1024 + 1)):
        with pytest.raises(ValueError):
            execution.check_vcd_header(bad)


def _bare_run(tmp_path, mode="vcd"):
    run = object.__new__(execution.RenodeRun)
    run.trace_mode = mode
    run.trace = None
    run._lock = threading.Lock()
    run.run_directory = tmp_path / "run"
    run.identity = {"runId": "run-1", "captureNonce": "ab" * 16}
    (run.run_directory / "cpu").mkdir(parents=True)
    return run, run.run_directory / "cpu"


def test_post_release_retention_admits_only_final_verified_originals(native, tmp_path):
    """Component check of `RenodeRun._retain_trace` with REAL NATIVE waveform bytes and SYNTHETIC status files."""
    waveform = (evidence.hardware_root(native["data"], native["runs"]["vcd-positive"]["runId"]) / "trace.vcd"
                ).read_bytes()
    good = _status(sizeBytes=len(waveform))

    def retained(setup):
        run, cpu = _bare_run(tmp_path / str(len(list(tmp_path.iterdir()))))
        setup(cpu)
        run._retain_trace()
        return run.trace

    assert retained(lambda cpu: None).code == "missing-status"
    assert retained(lambda cpu: (cpu / "trace-status.json.tmp").write_bytes(good)).code == "missing-status"
    fact = retained(lambda cpu: ((cpu / "trace-status.json").write_bytes(good), (cpu / "trace.vcd").write_bytes(waveform)))
    assert fact.code is None and fact.trace_data == waveform and fact.projection()["traceDigest"] == H(waveform)
    for setup in (
        lambda cpu: ((cpu / "trace-status.json").write_bytes(_status(sizeBytes=len(waveform), runId="run-2")),
                     (cpu / "trace.vcd").write_bytes(waveform)),
        lambda cpu: ((cpu / "trace-status.json").write_bytes(_status(sizeBytes=len(waveform),
                                                                     captureNonce="cd" * 16)),
                     (cpu / "trace.vcd").write_bytes(waveform)),
        lambda cpu: ((cpu / "trace-status.json").write_bytes(good), (cpu / "trace.vcd").write_bytes(waveform[:-1])),
        lambda cpu: ((cpu / "trace-status.json").write_bytes(good), (cpu / "trace.vcd.tmp").write_bytes(waveform)),
        lambda cpu: ((cpu / "real.json").write_bytes(good), (cpu / "trace-status.json").symlink_to(cpu / "real.json"),
                     (cpu / "trace.vcd").write_bytes(waveform)),
        lambda cpu: ((cpu / "trace-status.json").write_bytes(_status(sizeBytes=12)),
                     (cpu / "trace.vcd").write_bytes(b"<html></html>")),
    ):
        assert retained(setup).code == "integrity-invalid"
    unavailable = _status(status="unavailable", reason="close-incomplete", sizeBytes=0, lastCycle=None,
                          lastObservedCycle=None, vcdTimescale=None)
    fact = retained(lambda cpu: (cpu / "trace-status.json").write_bytes(unavailable))
    assert fact.code is None and fact.status["status"] == "unavailable" and fact.trace_data == b""
    run, _cpu = _bare_run(tmp_path / "off", mode="none")
    run._retain_trace()
    assert run.trace is None


def test_staging_path_check_requires_a_symlink_free_portable_path(tmp_path):
    """SYNTHETIC enrollment stand-ins: the preflight path rule of contract note R5R2-03."""
    class Stub:
        def __init__(self, data):
            self.staged_directory = data / "provider-installations" / "renode.verilator" / ("0" * 64)
            self.renode_root = tmp_path / "renode"

    (tmp_path / "real" / "platform-runtime" / "renode.verilator" / "staging").mkdir(parents=True)
    assert rtl_adapter.staging_path_check(Stub(tmp_path / "real")) == (True, None)
    (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
    assert rtl_adapter.staging_path_check(Stub(tmp_path / "link")) == (False, "STAGING_PATH_SYMLINK")
    inner = tmp_path / "inner"
    (inner / "platform-runtime").mkdir(parents=True)
    (inner / "platform-runtime" / "renode.verilator").symlink_to(tmp_path / "real" / "platform-runtime" /
                                                                  "renode.verilator", target_is_directory=True)
    assert rtl_adapter.staging_path_check(Stub(inner)) == (False, "STAGING_PATH_SYMLINK")
    assert rtl_adapter.staging_path_check(Stub(tmp_path / "data Ω")) == (False, "STAGING_PATH_CHARACTERS")
    stub = Stub(tmp_path / "real")
    stub.renode_root = tmp_path / "real"
    assert rtl_adapter.staging_path_check(stub) == (False, "STAGING_INSIDE_RUNTIME")
    missing = Stub(tmp_path / "not-yet")
    assert rtl_adapter.staging_path_check(missing) == (True, None)


def test_preflight_blocks_vcd_when_the_staging_path_became_a_symlink(native, tmp_path, monkeypatch):
    """FRESH NATIVE enrollment, SYNTHETIC swap of the owned staging directory for a link: vcd blocked, none ready."""
    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        from xverse_studio.providers.renode_verilator.owner import runtime_root_for

        _data, runtime = runtime_root_for(binding.enrollment)
        staging = runtime / "staging"
        staging.mkdir(parents=True, exist_ok=True)
        moved = runtime / "staging-real"
        staging.rename(moved)
        staging.symlink_to(moved, target_is_directory=True)
        try:
            vcd = preflight(client, applied_project(client, build, "poll-and-irq", rtl_cosim.TRACE_VCD))
            off = preflight(client, applied_project(client, build, "poll-and-irq", rtl_cosim.TRACE_NONE))
        finally:
            staging.unlink()
            moved.rename(staging)
        return vcd, off

    vcd, off = serving(tmp_path, monkeypatch, TRACE_BUNDLE, TRACE_TRUST, body)
    assert vcd["status"] != "ready"
    assert any((d.get("code"), d.get("reason")) == ("RTL_INSTALLATION_UNAVAILABLE", "TRACE_STAGING_PATH_UNSAFE")
               for d in vcd["diagnostics"]), vcd["diagnostics"]
    assert vcd["readiness"]["resources"]["status"] == "blocked"
    assert vcd["readiness"]["resources"]["facts"]["stagingPath"] == {
        "symlinkFree": False, "reason": "STAGING_PATH_SYMLINK", "requiredForTrace": True}
    assert off["readiness"]["resources"]["facts"]["stagingPath"]["requiredForTrace"] is False
    assert not any(d.get("reason") == "TRACE_STAGING_PATH_UNSAFE" for d in off["diagnostics"])


def test_unsupported_provider_or_foreign_run_has_no_artifact(native, tmp_path):
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    run, snapshot = _frozen(data, run_id)

    class Runs:
        class store:
            root = data

            @staticmethod
            def get(kind, identifier):
                assert kind == "snapshot"
                return snapshot

        @staticmethod
        def read(identifier):
            return {**run, "providerId": "autoverse"}

        @staticmethod
        def verify_snapshot(_snapshot):
            return None

    with pytest.raises(Problem) as error:
        hw_reader.read_hardware_artifact(Runs, run_id, artifact_ids(data, run_id)["trace"])
    assert (error.value.code, error.value.status) == ("RTL_ARTIFACT_UNAVAILABLE", 404)
    with pytest.raises(Problem) as error:
        hw_reader.read_hardware_artifact(Runs, run_id, "../trace.vcd")
    assert error.value.status == 422


def test_hardware_source_annotations_list_the_trace_artifacts(native):
    """FRESH NATIVE: the final annotation names all six artifact facts and RTL_TRACE_PARTIAL."""
    run_id = native["runs"]["vcd-positive"]["runId"]
    reader = EvidenceStore.read_run(evidence.hardware_root(native["data"], run_id), limits=evidence.LIMITS)
    assert reader.assessed_evidence_status == "complete"
    final = reader.records()[-1]["extensions"][evidence.NAMESPACE]
    assert final["stage"] == "run-finalized" and "RTL_TRACE_PARTIAL" in final["reasonCodes"]
    assert sorted(item["role"] for item in final["artifacts"]) == sorted(MEDIA)
    entries = manifest_entries(native["data"], run_id)
    assert entries["trace.vcd"]["mediaType"] == "text/vnd.xverse.vcd" and entries["trace.vcd"]["schemaVersion"] == "VCD"
    assert entries["trace-status.json"]["mediaType"] == "application/json"
    metadata = sum(entry["bytes"] for path, entry in entries.items() if path != "trace.vcd")
    assert metadata <= 1_310_720 and entries["trace.vcd"]["bytes"] <= 8 * 1024 * 1024


# =====================================================================================
# Review round 1 repairs (stv-t007-review-round1.md T7-02, T7-05, T7-06, T7-08)
# =====================================================================================

def test_consistently_rewritten_hardware_source_is_reported_invalid_and_never_served(native, tmp_path):
    """T7-02, SYNTHETIC: the hardware root is rewritten consistently through the public writer (a valid
    manifest/annotation chain) with a different but well-formed status; Argus integrity alone is valid,
    yet the result reports integrity invalid and every download of that source returns 409."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    root = evidence.hardware_root(data, run_id)
    capture = (root / "capture.json").read_bytes()
    waveform = (root / "trace.vcd").read_bytes()
    status = json.loads((root / "trace-status.json").read_bytes())
    status["lastCycle"] = "109999"  # still a valid partial status, but not the provider-recorded original
    run, snapshot = _frozen(data, run_id)
    _rewrite_root(data, run_id, snapshot, capture=capture, trace=waveform,
                  trace_status=json.dumps(status, sort_keys=True, separators=(",", ":")).encode())
    reader = EvidenceStore.read_run(root, limits=evidence.LIMITS)
    assert reader.assessed_evidence_status == "complete"  # the rewrite itself is internally consistent
    code, result = get_result(data, run_id)
    assert code == 200 and result["sources"][1]["integrity"] == "invalid"
    assert (result["trace"]["status"], result["trace"]["reason"]) == ("unavailable", "integrity-invalid")
    ids = artifact_ids(data, run_id)
    assert set(ids) == {"capture", "trace-status", "trace"}
    for role, identifier in ids.items():
        status_code, headers, content = fetch(data, run_id, identifier)
        assert status_code == 409 and json.loads(content)["code"] == "RTL_ARTIFACT_MISMATCH", role
        assert "content-disposition" not in headers


def test_changed_provider_trace_record_makes_the_original_source_unservable(native, tmp_path):
    """T7-02, SYNTHETIC: the original root is untouched but the run's recorded verified trace digest
    differs; the result and the artifact reader share one decision (invalid -> 409 for every member)."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    run, snapshot = _frozen(data, run_id)
    changed = json.loads(json.dumps(run))
    changed["runtimeStatus"]["execution"]["trace"]["traceDigest"] = "sha256:" + "1" * 64

    class Runs:
        class store:
            root = data

            @staticmethod
            def get(kind, identifier):
                assert kind == "snapshot"
                return snapshot

        @staticmethod
        def read(identifier):
            return changed

        @staticmethod
        def verify_snapshot(_snapshot):
            return None

    result = hw_reader.build_hardware_result(changed, snapshot, data)
    assert result["sources"][1]["integrity"] == "invalid" and result["trace"]["reason"] == "integrity-invalid"
    for role, identifier in artifact_ids(data, run_id).items():
        with pytest.raises(Problem) as error:
            hw_reader.read_hardware_artifact(Runs, run_id, identifier)
        assert (error.value.code, error.value.status) == ("RTL_ARTIFACT_MISMATCH", 409), role
    # The unchanged record still serves the same untouched original bytes.
    assert hw_reader.build_hardware_result(run, snapshot, data)["sources"][1]["integrity"] == "valid"


def test_recorded_verified_trace_without_retained_status_is_integrity_invalid(native, tmp_path):
    """T7-06, SYNTHETIC: the provider recorded a verified status but the (consistent) source has none."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    root = evidence.hardware_root(data, run_id)
    capture = (root / "capture.json").read_bytes()
    run, snapshot = _frozen(data, run_id)
    _rewrite_root(data, run_id, snapshot, capture=capture, trace=None, trace_status=None)
    result = hw_reader.build_hardware_result(run, snapshot, data)
    assert (result["trace"]["status"], result["trace"]["reason"]) == ("unavailable", "integrity-invalid")
    assert result["sources"][1]["integrity"] == "invalid"
    honest = json.loads(json.dumps(run))
    honest["runtimeStatus"]["execution"]["trace"] = execution.TraceFact(
        code="missing-status", detail="TRACE_STATUS_MISSING").projection()
    honest = _consistent(honest, data, run_id)  # an honest provider record of exactly this root
    result = hw_reader.build_hardware_result(honest, snapshot, data)
    assert (result["trace"]["status"], result["trace"]["reason"]) == ("unavailable", "missing-status")
    assert result["sources"][1]["integrity"] == "valid"


def test_only_the_allowlisted_stricter_csp_survives_and_other_routes_keep_the_default(tmp_path):
    """T7-05: the default policy on an API route, an error response and the SPA index; a route-supplied
    weaker policy is overwritten; the attachment policy is the one allowlisted stricter constant."""
    from fastapi.responses import Response
    from xverse_studio.api import app as app_module

    stack, client, app = readback(tmp_path / "data")
    with stack:
        from starlette.routing import Route

        def weaker(_request):
            return Response(b"{}", headers={"Content-Security-Policy": "default-src *; script-src 'unsafe-inline'"})

        def stricter(_request):
            return Response(b"{}", headers={"Content-Security-Policy": app_module.ATTACHMENT_CSP})

        # Ahead of the SPA fallback, so both test routes are actually reached (asserted 200 below).
        app.router.routes.insert(0, Route("/api/v1/test-weaker-csp", weaker))
        app.router.routes.insert(0, Route("/api/v1/test-attachment-csp", stricter))
        assert client.get("/api/v1/test-weaker-csp").status_code == 200

        default = app_module.DEFAULT_CSP
        assert "frame-ancestors 'none'" in default and "frame-ancestors 'none'" in app_module.ATTACHMENT_CSP
        assert app_module.STRICTER_ROUTE_CSP == frozenset({app_module.ATTACHMENT_CSP})
        for path in ("/api/v1/capabilities", "/api/v1/runs/run-does-not-exist/hardware-result",
                     "/api/v1/test-weaker-csp", "/"):
            response = client.get(path)
            assert response.headers["content-security-policy"] == default, (path, response.status_code)
        response = client.get("/api/v1/test-attachment-csp")
        assert response.status_code == 200
        assert response.headers["content-security-policy"] == app_module.ATTACHMENT_CSP


def test_symlinked_staging_after_preflight_is_refused_at_start_before_any_launch(tmp_path, monkeypatch):
    """T7-08, FRESH NATIVE enrollment and the real start route: a staging link introduced between a ready
    VCD preflight and Start is refused by Start's own current readiness recheck before any run exists."""
    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        from xverse_studio.providers.renode_verilator.owner import runtime_root_for

        project = applied_project(client, build, "poll-and-irq", rtl_cosim.TRACE_VCD)
        ready = preflight(client, project)
        assert ready["status"] == "ready", ready["diagnostics"]
        _data, runtime = runtime_root_for(binding.enrollment)
        staging = runtime / "staging"
        moved = runtime / "staging-real"
        staging.rename(moved)
        staging.symlink_to(moved, target_is_directory=True)
        try:
            response = client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"],
                                                         "preflightId": ready["preflightId"]},
                                   headers={"Idempotency-Key": "stv-t007-symlink-start"})
            staged = sorted(p.name for p in moved.iterdir())
            runs = client.get(f"/api/v1/runs?projectId={project['projectId']}").json()["items"]
        finally:
            staging.unlink()
            moved.rename(staging)
        return response.status_code, response.json(), staged, runs

    status, body_, staged, runs = serving(tmp_path, monkeypatch, TRACE_BUNDLE, TRACE_TRUST, body)
    assert status == 422 and body_["code"] == "ADMISSION_REJECTED", body_
    assert [(d["code"], d["reason"]) for d in body_["diagnostics"]] == [
        ("RTL_INSTALLATION_UNAVAILABLE", "TRACE_STAGING_PATH_UNSAFE")]
    assert body_["readiness"]["resources"]["facts"]["stagingPath"]["reason"] == "STAGING_PATH_SYMLINK"
    assert staged == [] and runs == []  # nothing was staged or started


# =====================================================================================
# Review round 2 repairs (stv-t007-review-round2.md T7R2-01, T7R2-04)
# =====================================================================================

@pytest.mark.parametrize("name", ["trace-off", "vcd-positive"])
def test_rewritten_capture_disagreeing_with_the_provider_record_is_never_served(native, tmp_path, name):
    """T7R2-01, SYNTHETIC: the hardware root is rewritten consistently through the public writer with a
    capture.json of the same identity and values but other bytes (re-indented). It no longer matches the
    provider-recorded byteDigest, so the shared decision reports the hardware source invalid and every
    member, including the trace and trace status of the VCD run, returns 409."""
    data = copied(native, tmp_path)
    run_id = native["runs"][name]["runId"]
    root = evidence.hardware_root(data, run_id)
    original = (root / "capture.json").read_bytes()
    forged = json.dumps(json.loads(original), indent=1, sort_keys=True).encode()
    assert forged != original and json.loads(forged) == json.loads(original)
    members = {"trace_status": None, "trace": None}
    if name == "vcd-positive":
        members = {"trace_status": (root / "trace-status.json").read_bytes(), "trace": (root / "trace.vcd").read_bytes()}
    run, snapshot = _frozen(data, run_id)
    recorded = run["runtimeStatus"]["execution"]["capture"]
    assert recorded["status"] == "verified" and recorded["byteDigest"] == H(original)
    _rewrite_root(data, run_id, snapshot, capture=forged, **members)
    assert EvidenceStore.read_run(root, limits=evidence.LIMITS).assessed_evidence_status == "complete"
    code, result = get_result(data, run_id)
    assert code == 200 and result["sources"][1]["integrity"] == "invalid"
    assert result["capture"] is None and result["firmwareVerdict"] == "unknown"
    assert "RTL_ARTIFACT_UNAVAILABLE" in result["reasonCodes"]
    ids = artifact_ids(data, run_id)
    assert set(ids) == ({"capture", "trace-status", "trace"} if name == "vcd-positive" else {"capture"})
    for role, identifier in ids.items():
        status_code, headers, content = fetch(data, run_id, identifier)
        assert status_code == 409 and json.loads(content)["code"] == "RTL_ARTIFACT_MISMATCH", role
        assert forged not in content and "content-disposition" not in headers


def test_honest_provider_recorded_invalid_capture_keeps_source_integrity(native, tmp_path):
    """T7R2-01 boundary, SYNTHETIC record: a retained capture whose bytes equal the provider record but that
    the provider itself recorded as invalid is a result fact only; the source stays valid and servable."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["trace-off"]["runId"]
    run, snapshot = _frozen(data, run_id)
    honest = json.loads(json.dumps(run))
    honest["runtimeStatus"]["execution"]["capture"].update(status="invalid", code="RTL_RESULT_IDENTITY_MISMATCH")
    result = hw_reader.build_hardware_result(honest, snapshot, data)
    assert result["sources"][1]["integrity"] == "valid" and result["capture"] is None
    assert "RTL_RESULT_IDENTITY_MISMATCH" in result["reasonCodes"]
    assert hw_reader.capture_disagrees(evidence.hardware_root(data, run_id),
                                       hw_reader.evaluate_hardware_sources(honest, snapshot, data)["roles"],
                                       hw_reader.frozen_context(honest, snapshot),
                                       honest["runtimeStatus"]["execution"]) is False


# =====================================================================================
# Review round 3 (stv-t007-review-round3.md T7R3-01..03): the complete run-record binding table
# =====================================================================================

def _members(data, run_id):
    root = evidence.hardware_root(data, run_id)
    read = lambda name: (root / name).read_bytes() if (root / name).exists() else None  # noqa: E731
    return {"capture": read("capture.json"), "provenance": read("provenance.json"),
            "receipt": read("build-receipt.json"), "source_provenance": read("reference-provenance.json"),
            "trace_status": read("trace-status.json"), "trace": read("trace.vcd")}


def _assert_source_unservable(data, run_id, run=None, snapshot=None, token=None):
    """The shared decision reports the hardware source invalid and every member of it returns 409."""
    code, result = get_result(data, run_id)
    assert code == 200 and result["sources"][1]["integrity"] == "invalid", result["sources"]
    assert "RTL_ARTIFACT_UNAVAILABLE" in result["reasonCodes"]
    if token is not None:
        assert any(token in line for line in result["limitations"]), result["limitations"]
    ids = artifact_ids(data, run_id)
    assert ids
    for role, identifier in ids.items():
        status_code, headers, content = fetch(data, run_id, identifier)
        assert status_code == 409 and json.loads(content)["code"] == "RTL_ARTIFACT_MISMATCH", role
        assert "content-disposition" not in headers
    return result


def _legacy(run):
    """The same run record without the r3 exact-set field (runs settled before this Studio change)."""
    changed = json.loads(json.dumps(run))
    changed["runtimeStatus"]["execution"]["hardwareEvidence"].pop("artifacts", None)
    return changed


PROVENANCE_FORGERIES = {
    "generatedScriptDigest": (lambda v: v.update(generatedScriptDigest="sha256:" + "5" * 64), "PROVENANCE_GENERATED_SCRIPT"),
    "launchDigest": (lambda v: v.update(launchDigest="sha256:" + "6" * 64), "PROVENANCE_LAUNCH"),
    "tools": (lambda v: v["tools"][0].update(version="forged-9.9"), "PROVENANCE_TOOLS"),
    "baselines.reference": (lambda v: v["baselines"]["reference"].update(revision="0" * 40), "PROVENANCE_REFERENCE_BASELINE"),
    "provider": (lambda v: v["provider"].update(version="9.9.9"), "PROVENANCE_PROVIDER"),
    "clocks.rtl": (lambda v: v["clocks"]["rtl"].update(lastCycle="5", vcdTimescale="1 ns"), "PROVENANCE_RTL_CLOCK"),
    "limitations": (lambda v: v["limitations"].append("forged limitation"), "PROVENANCE_LIMITATIONS"),
    "baselines.platform": (lambda v: v["baselines"]["platform"].update(revision="1" * 40), None),
    "clocks.host": (lambda v: v["clocks"]["host"].update(finalObservationValue="7"), None),
}


@pytest.mark.parametrize("field", sorted(PROVENANCE_FORGERIES))
def test_forged_provenance_field_is_bound_and_never_served(native, tmp_path, field):
    """T7R3-01, SYNTHETIC consistent public-writer rewrite of the trace-off run with one provenance field
    forged (the original receipt, source provenance and capture kept). The recorded exact retained set binds
    every field; the field-level pins bind each recorded or receipt-derived field even without it."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["trace-off"]["runId"]
    members = _members(data, run_id)
    value = json.loads(members["provenance"])
    forge, token = PROVENANCE_FORGERIES[field]
    forge(value)
    members["provenance"] = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    run, snapshot = _frozen(data, run_id)
    assert run["runtimeStatus"]["execution"]["hardwareEvidence"]["artifacts"]  # recorded by this Studio
    _rewrite_root(data, run_id, snapshot, **members)
    result = _assert_source_unservable(data, run_id, token="ARTIFACT_SET_DISAGREES")
    assert (result["provenance"], result["clocks"]) == (None, None)  # the forged values are never projected
    legacy = hw_reader.build_hardware_result(_legacy(run), snapshot, data)
    if token is None:
        # Documented residual: nothing records this field outside the root except the exact-set digest.
        assert legacy["sources"][1]["integrity"] == "valid"
    else:
        assert legacy["sources"][1]["integrity"] == "invalid" and legacy["provenance"] is None
        assert any(token in line for line in legacy["limitations"]), legacy["limitations"]


def test_trace_members_added_to_a_trace_off_run_are_not_implied(native, tmp_path):
    """T7R3-01, SYNTHETIC: the VCD run's waveform and a status renamed to this trace-off run are added."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["trace-off"]["runId"]
    vcd = _members(data, native["runs"]["vcd-positive"]["runId"])
    status = json.loads(vcd["trace_status"])
    status["runId"] = run_id
    members = {**_members(data, run_id), "trace": vcd["trace"],
               "trace_status": json.dumps(status, sort_keys=True, separators=(",", ":")).encode()}
    run, snapshot = _frozen(data, run_id)
    _rewrite_root(data, run_id, snapshot, **members)
    result = _assert_source_unservable(data, run_id, token="TRACE_NOT_IMPLIED")
    assert result["trace"]["status"] == "disabled"
    legacy = hw_reader.build_hardware_result(_legacy(run), snapshot, data)
    assert legacy["sources"][1]["integrity"] == "invalid"


@pytest.mark.parametrize("name,dropped,token", [
    ("trace-off", ("capture",), "CAPTURE_MISSING"),
    ("vcd-positive", ("capture",), "CAPTURE_MISSING"),
    ("trace-off", ("provenance", "receipt", "source_provenance"), "PROVENANCE_MISSING"),
])
def test_recorded_original_missing_from_a_consistent_root_is_invalid(native, tmp_path, name, dropped, token):
    """T7R3-02, SYNTHETIC: a consistent rewrite omits an original the run record says was retained."""
    data = copied(native, tmp_path)
    run_id = native["runs"][name]["runId"]
    members = _members(data, run_id)
    for key in dropped:
        members[key] = None
    run, snapshot = _frozen(data, run_id)
    _rewrite_root(data, run_id, snapshot, **members)
    result = _assert_source_unservable(data, run_id, token=token)
    if token == "PROVENANCE_MISSING":
        assert not any("Provenance is not retained" in line for line in result["limitations"])
    legacy = hw_reader.build_hardware_result(_legacy(run), snapshot, data)
    assert legacy["sources"][1]["integrity"] == "invalid"
    assert any(token in line for line in legacy["limitations"])


def test_unknown_extra_member_in_the_root_is_invalid(native, tmp_path):
    """T7R3-01 (c), SYNTHETIC: a file that is neither the manifest, the event stream nor an indexed artifact."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    (evidence.hardware_root(data, run_id) / "extra.json").write_bytes(b"{}")
    _assert_source_unservable(data, run_id, token="MEMBER_UNKNOWN")


def _honest(run, data, run_id, **capture):
    """The provider's own honest record for the current root: exact set from the manifest, capture record."""
    changed = json.loads(json.dumps(run))
    execution_record = changed["runtimeStatus"]["execution"]
    execution_record["capture"].update(capture)
    names = {name: role for role, (name, _limit) in evidence.FILES.items()}
    execution_record["hardwareEvidence"]["artifacts"] = [
        {"role": names[path], "sha256": "sha256:" + entry["sha256"], "sizeBytes": entry["bytes"]}
        for path, entry in manifest_entries(data, run_id).items()]
    return changed


@pytest.mark.parametrize("variant", ["foreign-identity", "malformed"])
def test_provider_recorded_invalid_capture_is_a_result_fact_not_an_integrity_change(native, tmp_path, variant):
    """T7R3-03, SYNTHETIC: the retained capture names another run (or is malformed) and the provider record
    holds its equal digest with status invalid; the foreign-identity / unparseable branch of the binding keeps
    the source valid and the never-PASS result fact is reported."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["trace-off"]["runId"]
    members = _members(data, run_id)
    if variant == "foreign-identity":
        members["capture"] = _members(data, native["runs"]["vcd-negative"]["runId"])["capture"]
        recorded = {"status": "invalid", "code": "RTL_RESULT_IDENTITY_MISMATCH"}
        expected = "RTL_RESULT_IDENTITY_MISMATCH"
    else:
        members["capture"] = b'{"schemaVersion":"xverse.hardware-capture/1.0","truncated":'
        recorded = {"status": "invalid", "code": "RTL_RESULT_INVALID"}
        expected = "RTL_RESULT_INVALID"
    run, snapshot = _frozen(data, run_id)
    _rewrite_root(data, run_id, snapshot, **members)
    recorded.update(byteDigest=H(members["capture"]), sizeBytes=len(members["capture"]))
    honest = _honest(run, data, run_id, **recorded)
    roles = hw_reader.evaluate_hardware_sources(honest, snapshot, data)["roles"]
    context = hw_reader.frozen_context(honest, snapshot)
    execution_record = honest["runtimeStatus"]["execution"]
    assert hw_reader.capture_disagrees(evidence.hardware_root(data, run_id), roles, context, execution_record) is False
    result = hw_reader.build_hardware_result(honest, snapshot, data)
    assert result["sources"][1]["integrity"] == "valid", result["limitations"]
    assert expected in result["reasonCodes"] and result["capture"] is None and result["caseAssessment"] != "pass"
    # The same bytes recorded as verified (or with no record) are a disagreement, not an honest original.
    verified = _honest(run, data, run_id, **{**recorded, "status": "verified", "code": None})
    assert hw_reader.build_hardware_result(verified, snapshot, data)["sources"][1]["integrity"] == "invalid"


def _consistent(run, data, run_id):
    """SYNTHETIC record matching the current (rewritten) root: exact retained set and provenance flag, as the
    provider records them; used where a test isolates one other binding (trace semantics)."""
    changed = json.loads(json.dumps(run))
    record = changed["runtimeStatus"]["execution"]["hardwareEvidence"]
    names = {name: role for role, (name, _limit) in evidence.FILES.items()}
    entries = manifest_entries(data, run_id)
    record["artifacts"] = [{"role": names[path], "sha256": "sha256:" + entry["sha256"], "sizeBytes": entry["bytes"]}
                           for path, entry in entries.items()]
    record["provenance"] = "retained" if "provenance.json" in entries else "not-retained"
    return changed


# =====================================================================================
# Review round 4 (stv-t007-review-round4.md T7R4-01..03)
# =====================================================================================

class _Runs:
    """Read-only stand-in of the run service returning one chosen (SYNTHETIC) run record."""

    def __init__(self, data, run, snapshot):
        self._run, self._snapshot = run, snapshot
        self.store = type("S", (), {"root": data, "get": staticmethod(lambda kind, identifier: snapshot)})

    def read(self, identifier):
        return self._run

    @staticmethod
    def verify_snapshot(_snapshot):
        return None


@pytest.mark.parametrize("name", ["trace-off", "vcd-positive"])
def test_forged_event_stream_reason_codes_are_never_projected(native, tmp_path, name):
    """T7R4-01, SYNTHETIC (the reviewer's probe): the root is rewritten through the public writer with the
    byte-identical original members plus a forged control annotation and forged run-finalized codes. The
    run record is untouched. Stated rule: result reasonCodes come only from the run record and the reader's
    recomputed trace/reducer/integrity codes; the event stream's codes are not projected. The served bytes
    are the originals, so the result equals the honest one and downloads still return the originals."""
    data = copied(native, tmp_path)
    run_id = native["runs"][name]["runId"]
    root = evidence.hardware_root(data, run_id)
    members = _members(data, run_id)
    run, snapshot = _frozen(data, run_id)
    configuration = snapshot["configuration"]
    root.rename(root.with_name(root.name + ".original"))
    writer = evidence.HardwareEvidenceWriter(
        data, run_id=run_id, snapshot_id=snapshot["snapshotId"], plan_digest=snapshot["planDigest"],
        input_semantic_digest=snapshot["semanticDigest"], implementation_digest=configuration["implementationDigest"],
        installation_digest=configuration["installationDigest"], entry_monotonic_ns=time.monotonic_ns())
    writer.open(snapshot["plan"])
    writer.control_observed("op-forged", 5)
    writer.retain(**members)
    assert writer.finalize(["RTL_FIRMWARE_FAILED", "RTL_CLEANUP_FAILED", "RTL_OBSERVATION_MISMATCH"]) == "complete"
    code, result = get_result(data, run_id)
    assert code == 200 and result == native["runs"][name]["result"]
    assert not {"RTL_FIRMWARE_FAILED", "RTL_CLEANUP_FAILED", "RTL_OBSERVATION_MISMATCH"} & set(result["reasonCodes"])
    assert result["reasonCodes"] == ([] if name == "trace-off" else ["RTL_TRACE_PARTIAL"])
    for role, identifier in artifact_ids(data, run_id).items():
        status_code, _headers, content = fetch(data, run_id, identifier)
        assert status_code == 200 and content == (root / evidence.FILES[role][0]).read_bytes(), role


def test_finalized_root_for_a_failed_provider_writer_is_not_implied(native, tmp_path):
    """T7R4-02, SYNTHETIC (the reviewer's probe): the run record has the shape of a provider writer failure
    (state failed, no recorded set, provenance still "retained"); a complete root with forged unpinned
    provenance fields is substituted. A finalized root the provider did not record settling is a violation."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["vcd-positive"]["runId"]
    members = _members(data, run_id)
    value = json.loads(members["provenance"])
    value["baselines"]["platform"]["revision"] = "1" * 40
    value["baselines"]["studio"]["revision"] = "2" * 40
    value["clocks"]["host"]["finalObservationValue"] = "7"
    members["provenance"] = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    run, snapshot = _frozen(data, run_id)
    failed = json.loads(json.dumps(run))
    record = failed["runtimeStatus"]["execution"]["hardwareEvidence"]
    record.pop("artifacts")
    record.update(state="failed", reason="ARGUS_FINALIZE_REFUSED:ARGUS2-SYNTHETIC")
    assert record["provenance"] == "retained"
    _rewrite_root(data, run_id, snapshot, **members)
    result = hw_reader.build_hardware_result(failed, snapshot, data)
    assert result["sources"][1]["integrity"] == "invalid" and result["provenance"] is None
    assert any("SOURCE_NOT_IMPLIED" in line for line in result["limitations"]), result["limitations"]
    for role, identifier in artifact_ids(data, run_id).items():
        with pytest.raises(Problem) as error:
            hw_reader.read_hardware_artifact(_Runs(data, failed, snapshot), run_id, identifier)
        assert (error.value.code, error.value.status) == ("RTL_ARTIFACT_MISMATCH", 409), role
    # A settled record whose status differs from the finalized root's evidence status also disagrees.
    disagreeing = json.loads(json.dumps(run))
    disagreeing["runtimeStatus"]["execution"]["hardwareEvidence"].update(state="incomplete")
    original = evidence.hardware_root(data, run_id).with_name(evidence.hardware_root(data, run_id).name + ".original0")
    shutil.rmtree(evidence.hardware_root(data, run_id))
    original.rename(evidence.hardware_root(data, run_id))
    result = hw_reader.build_hardware_result(disagreeing, snapshot, data)
    assert result["sources"][1]["integrity"] == "invalid"
    assert any("SOURCE_STATE_DISAGREES" in line for line in result["limitations"])


def test_honest_native_runs_stay_valid_under_the_complete_binding(native):
    """T7R4-02 control, FRESH NATIVE: positive, IRQ-negative, trace-off and user-stopped runs keep a valid
    hardware source with their honest codes; the trace-capable m2r1-none run as well."""
    for name in ("vcd-positive", "vcd-negative", "trace-off", "vcd-stopped"):
        result = native["runs"][name]["result"]
        assert result["sources"][1]["integrity"] == "valid", (name, result["limitations"])
        assert "RTL_ARTIFACT_UNAVAILABLE" not in result["reasonCodes"], name
    assert native["runs"]["vcd-stopped"]["result"]["reasonCodes"][0] == "RTL_CANCELLED"
    assert native["none"]["result"]["sources"][1]["integrity"] == "valid"


@pytest.mark.parametrize("damage", ["deleted", "emptied"])
def test_missing_root_of_a_recorded_settled_source_is_invalid_not_not_yet(native, tmp_path, damage):
    """T7R4-03, SYNTHETIC: the provider recorded a settled source; a deleted or emptied root is reported as
    missing recorded originals (invalid), never as "not retained yet"; nothing is served."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["trace-off"]["runId"]
    ids = artifact_ids(data, run_id)
    root = evidence.hardware_root(data, run_id)
    for path in root.iterdir():
        path.chmod(0o600)
        path.unlink()
    if damage == "deleted":
        root.rmdir()
    code, result = get_result(data, run_id)
    assert code == 200 and result["sources"][1]["availability"] == "unavailable"
    assert result["sources"][1]["integrity"] == "invalid" and "RTL_ARTIFACT_UNAVAILABLE" in result["reasonCodes"]
    assert any("recorded originals are missing" in line for line in result["limitations"])
    assert not any("retained for this run yet" in line for line in result["limitations"])
    for role, identifier in ids.items():
        assert fetch(data, run_id, identifier)[0] == 409, role


@pytest.mark.parametrize("record", ["failed", "absent"])
@pytest.mark.parametrize("damage", ["manifest-only-deleted", "deleted"])
def test_unsettled_root_wording_distinguishes_not_yet_from_members_without_a_manifest(native, tmp_path, record,
                                                                                         damage):
    """T7R5-01, SYNTHETIC: under a record that settled no source (writer failed, or no hardware record), a
    missing root is "not retained yet", while retained members without a readable manifest are reported as
    such and never as "not yet". Both stay non-valid and nothing is served."""
    data = copied(native, tmp_path)
    run_id = native["runs"]["trace-off"]["runId"]
    ids = artifact_ids(data, run_id)
    run, snapshot = _frozen(data, run_id)
    unsettled = json.loads(json.dumps(run))
    execution_record = unsettled["runtimeStatus"]["execution"]
    if record == "failed":
        execution_record["hardwareEvidence"].pop("artifacts")
        execution_record["hardwareEvidence"].update(state="failed", reason="ARGUS_FINALIZE_REFUSED:ARGUS2-SYNTHETIC")
    else:
        execution_record.pop("hardwareEvidence")
    root = evidence.hardware_root(data, run_id)
    for path in list(root.iterdir()):
        if damage == "deleted" or path.name == "manifest.json":
            path.chmod(0o600)
            path.unlink()
    if damage == "deleted":
        root.rmdir()
    result = hw_reader.build_hardware_result(unsettled, snapshot, data)
    hardware = result["sources"][1]
    assert hardware["integrity"] != "valid"
    not_yet = [line for line in result["limitations"] if "retained for this run yet" in line]
    no_manifest = [line for line in result["limitations"] if "no readable manifest" in line]
    if damage == "deleted":
        assert hardware["availability"] == "unavailable" and len(not_yet) == 1 and not no_manifest
    else:
        assert hardware["availability"] == "available" and not not_yet and len(no_manifest) == 1
    assert not any("recorded originals are missing" in line for line in result["limitations"])
    # Nothing is served: an absent root is unavailable (404); present members without a manifest mismatch (409).
    expected = ("RTL_ARTIFACT_UNAVAILABLE", 404) if damage == "deleted" else ("RTL_ARTIFACT_MISMATCH", 409)
    for role, identifier in ids.items():
        with pytest.raises(Problem) as error:
            hw_reader.read_hardware_artifact(_Runs(data, unsettled, snapshot), run_id, identifier)
        assert (error.value.code, error.value.status) == expected, role
