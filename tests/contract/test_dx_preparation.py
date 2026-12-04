"""DX-T004 DP-01..DP-07: dev XDL templates, project routes, finite mapper and preparation (contracts/dev-xdl.md)."""

from __future__ import annotations

import hashlib
from importlib.resources import files
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from xverse_studio.api.app import create_app
from xverse_studio.blueprints import rtl_cosim
from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.providers.renode_verilator import install_from_launcher as formal_install
from xverse_studio.providers.renode_verilator import preparation as formal_preparation
from xverse_studio.xdl import XDLAdapter
from xverse_studio_dx.api import DxContext, install_dx
from xverse_studio_dx.provider import PROVIDER_ID, dev_xdl, install_from_launcher, preparation
from xverse_studio_dx.provider.adapter import RenodeVerilatorDevProvider
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

PORT = 8765
ORIGIN = f"http://127.0.0.1:{PORT}"
RUN = {"kind": "run", "irqConnected": True, "virtualDurationNs": 110000000, "wallTimeoutSeconds": 30}
DEBUG = {"kind": "debug", "irqConnected": True, "workspaceKey": "w-0123456789abcdef", "attachTimeoutSeconds": 120,
         "leaseSeconds": 1800, "mmioDebuggerReads": "refuse"}


def env_path(name):
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"test environment variable {name} is not set (source the DX test environment file)")
    return Path(value)


def hdk_version():
    """E-33 (3): the version of the HDK under test (`$DX_HDK/hdk-manifest.json`; DX-T010 uses 1.1.0), never a literal."""
    return json.loads((Path(os.environ["DX_HDK"]) / "hdk-manifest.json").read_bytes())["version"]


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def write_policy(path, **sections):
    manifest = (env_path("DX_HDK") / "hdk-manifest.json").read_bytes()
    bwrap = env_path("DX_BWRAP")
    value = {"schemaVersion": "xverse.dx-policy/1.0", "policyId": "dx.test-host", "principalUid": os.geteuid(),
             "allowedHdks": [{"hdkId": "m55-apb3-reference-hdk", "version": hdk_version(), "manifestDigest": H(manifest)}],
             "firmware": {"maxElfBytes": 4194304, "maxAdmittedFirmware": 256, "maxStoreBytes": 1073741824},
             "run": {"enabled": True, "maxVirtualDurationNs": 1000000000, "maxWallTimeoutSeconds": 120},
             "debug": {"enabled": True, "maxLeaseSeconds": 3540, "maxAttachTimeoutSeconds": 120,
                       "allowMmioDebuggerReads": False},
             "sandbox": {"bwrapPath": str(bwrap), "bwrapSha256": H(bwrap.read_bytes())}, "runtimeRoots": {"keep": 16}}
    value.update(sections)
    path.write_text(json.dumps(value))
    return path


class Dev:
    def __init__(self, tmp_path, **sections):
        self.data = tmp_path / "data"
        self.binding = install_from_launcher(self.data, renode_root=env_path("RENODE_ROOT"), hdk_root=env_path("DX_HDK"),
                                             hdk_trust=env_path("DX_HDK_TRUST"),
                                             policy_path=write_policy(tmp_path / "policy.json", **sections),
                                             launcher_instance_id=secrets.token_hex(16), report=lambda _m: None)
        assert isinstance(self.binding, RenodeVerilatorDevProvider)
        self.app = create_app(self.data, allowed_hosts=[f"127.0.0.1:{PORT}"], bootstrap_token="tok",
                              installed_providers={PROVIDER_ID: self.binding})
        install_dx(self.app, DxContext(self.binding, None, False, self.binding.socket_base,
                                       self.binding.launcher_instance_id, PORT, data_root=self.data))
        self.client = TestClient(self.app, base_url=ORIGIN)
        self.client.headers["Origin"] = ORIGIN
        login = self.client.post("/api/v1/session", json={"bootstrapToken": "tok"})
        self.client.headers["X-CSRF-Token"] = login.json()["csrfToken"]

    def admit(self, data):
        (self.data / "dx/inbox" / (hashlib.sha256(data).hexdigest() + ".elf")).write_bytes(data)
        (self.data / "dx/inbox" / (hashlib.sha256(data).hexdigest() + ".elf")).chmod(0o600)
        response = self.client.post("/api/v1/dx/firmware-admissions", headers={"Idempotency-Key": secrets.token_hex(8)},
                                    json={"sha256": H(data), "sizeBytes": len(data), "hdkId": "m55-apb3-reference-hdk",
                                          "hdkVersion": hdk_version(),
                                          "source": {"commit": None, "dirty": None, "dirtyDiffDigest": None}})
        assert response.status_code in (200, 201), response.text
        return response.json()

    def project(self, name="dp (DX) w-0123456789abcdef", irq=True):
        response = self.client.post("/api/v1/dx/projects", json={"name": name, "irqConnected": irq})
        assert response.status_code in (200, 201), response.text
        return response.json()

    def inputs(self, project, body, revision=None):
        return self.client.put(f"/api/v1/dx/projects/{project['projectId']}/inputs", json=body,
                               headers={"If-Match": f'"{revision or project["revision"]}"'})

    def preflight(self, project):
        response = self.client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                                    json={"revision": project["revision"], "providerId": PROVIDER_ID})
        assert response.status_code == 200, response.text
        return response.json()

    def sources(self, project):
        studio = self.app.state.studio
        return studio.projects.sources(studio.projects.read(project["projectId"]))


@pytest.fixture
def dev(tmp_path):
    instance = Dev(tmp_path)
    with instance.client:
        yield instance


def reference():
    return (env_path("RTL_BUNDLE") / "firmware.elf").read_bytes()


def contract_documents(values):
    """Independent substitution from the platform contract files (dev-xdl.md section 3 rule)."""
    def substitute(value):
        if isinstance(value, dict):
            return {key: substitute(item) for key, item in value.items()}
        if isinstance(value, list):
            return [substitute(item) for item in value]
        if isinstance(value, str) and value.startswith("{{") and value.endswith("}}") and value[2:-2] in values:
            return values[value[2:-2]]
        return value

    folder = env_path("DX_PLATFORM_CONTRACTS") / "dev-xdl"
    return {"xdl/" + key + ".xdl.json": json.dumps(substitute(json.loads((folder / f"{key}.xdl.template.json")
                                                                           .read_text())), indent=2,
                                                   ensure_ascii=False) + "\n" for key in dev_xdl.KEYS}


def projection_validator():
    document = json.loads((env_path("DX_PLATFORM_CONTRACTS") / "debug-readiness.schema.json").read_text())
    return Draft202012Validator(document)


def test_dp01_documents_equal_the_contract_templates_with_the_same_tokens(dev):
    folder = env_path("DX_PLATFORM_CONTRACTS") / "dev-xdl"
    for name, text in dev_xdl.TEMPLATES.items():
        assert text.encode() == (folder / name).read_bytes()
    hdk = dev.binding.enrollment.identity
    values = {"MODEL_URI": hdk.model_uri, "MODEL_DIGEST": hdk.model_sha256, "HDK_URI": hdk.hdk_uri,
              "HDK_MANIFEST_DIGEST": hdk.manifest_digest, "SESSION_KIND": "run",
              "SESSION_PARAMETERS": dev_xdl.session_parameters(dev_xdl.initial_session(True))}
    assert dev_xdl.documents(hdk=hdk, irq_connected=True) == contract_documents(values)
    parameters = json.loads(dev_xdl.documents(hdk=hdk, irq_connected=False)["xdl/scenario.xdl.json"])[
        "extensions"]["io.xverse.experiment"]["parameters"]
    assert [p["id"] for p in parameters] == sorted(p["id"] for p in parameters)
    assert {p["id"]: p["value"] for p in parameters}["dx-irq-connected"] is False
    assert {p["id"]: p["value"] for p in parameters}["dx-virtual-duration-ns"] == 110000000


def test_dp02_new_project_is_inspectable_and_preflight_blocks_unresolved_tokens(dev):
    project = dev.project()
    assert dev.client.get(f"/api/v1/projects/{project['projectId']}/inspection").status_code == 200
    again = dev.client.post("/api/v1/dx/projects", json={"name": project["name"], "irqConnected": True})
    assert again.status_code == 200 and again.json()["projectId"] == project["projectId"]
    blocked = dev.preflight(project)
    assert blocked["status"] == "blocked"
    dev_errors = [d for d in blocked["diagnostics"] if d["code"] == "RTL_DEV_PROFILE_UNSUPPORTED"]
    assert dev_errors and dev_errors[0]["reason"] == "UNRESOLVED_TOKENS"


def wait_terminal(dev, run_id, timeout=90):
    import time

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        run = dev.client.get(f"/api/v1/runs/{run_id}").json()
        if run["state"] in ("stopped", "failed") and run.get("cleanup") != "in_progress":
            return run
        time.sleep(0.1)
    raise AssertionError(run)


def test_dp03_ready_preflight_dispatch_and_complete_projection(dev):
    # DX-T004 asserted the owner-less refusal; since DX-T006 the owner runs the admitted session.
    record = dev.admit(reference())
    project = dev.project()
    updated = dev.inputs(project, {"firmwareAdmissionId": record["admissionId"], "session": RUN})
    assert updated.status_code == 200, updated.text
    ready = dev.preflight(updated.json())
    assert ready["status"] == "ready", ready["diagnostics"]
    assert ready["readiness"]["ownership"]["status"] == "available"
    started = dev.client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"], "preflightId": ready["preflightId"]},
                              headers={"Idempotency-Key": "dp03"})
    assert started.status_code == 202, started.text
    run = wait_terminal(dev, started.json()["runId"])
    assert run["dxRuntimeRootName"] == dev.binding.runtime_root.name
    projection = dev.client.get(f"/api/v1/dx/runs/{run['runId']}/session")
    assert projection.status_code == 200, projection.text
    value = projection.json()
    assert value["firmware"]["sha256"] == record["firmwareSha256"] and value["sessionKind"] == "run"
    assert value["assessment"] == {"firmwareVerdict": "not_assessed", "caseAssessment": "not_assessed"}
    assert list(projection_validator().iter_errors(value)) == []  # complete projection (erratum E-3)
    assert value["runtimeRootName"] == dev.binding.runtime_root.name
    assert value["readiness"]["status"] == "ended" and value["cleanup"] == "released"


@pytest.mark.parametrize("side", ["admission", "owner"])
def test_dp03_dispatch_refusal_projects_failed_and_not_acquired(dev, monkeypatch, side):
    """DP-03 as restated by erratum E-15 (review X6-01): the DX-T004 assertion of a refused dispatch is kept
    with the DX-T006 owner installed, for a refusal of the dispatch-time admission and of the owner."""
    from xverse_studio.storage.core import Problem

    code = "RTL_DEV_INSTALLATION_UNAVAILABLE"
    if side == "admission":
        def refuse(_root):
            raise preparation.DevRefusal(code, "TEST_REFUSAL")

        monkeypatch.setattr(dev.binding, "admit_dispatch", refuse)
    else:
        owner = dev.binding._owner_instance()

        def refuse(_root, _admission):
            raise Problem(code, "Test refusal by the owner before any acquisition.", 409)

        monkeypatch.setattr(owner, "prepare_task", refuse)
    record = dev.admit(reference())
    project = dev.project()
    updated = dev.inputs(project, {"firmwareAdmissionId": record["admissionId"], "session": RUN})
    ready = dev.preflight(updated.json())
    assert ready["status"] == "ready", ready["diagnostics"]
    started = dev.client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"], "preflightId": ready["preflightId"]},
                              headers={"Idempotency-Key": "dp03-" + side})
    assert started.status_code == 202, started.text
    run = dev.client.get(f"/api/v1/runs/{started.json()['runId']}").json()
    assert run["state"] == "failed" and run["reason"] == "PROVIDER_TASK_PREPARATION_FAILED"
    value = dev.client.get(f"/api/v1/dx/runs/{run['runId']}/session").json()
    assert value["readiness"] == {"status": "failed", "reason": code}
    assert value["reasonCodes"] == [code] and value["cleanup"] == "not-acquired"
    assert list(projection_validator().iter_errors(value)) == []

def _mapped(dev, documents):
    return preparation.map_dev_sources(documents, dev.binding.enrollment, dev.binding.policy,
                                       dev.binding.firmware_store)


def _refusal(dev, documents, code, reason=None):
    with pytest.raises(preparation.DevRefusal) as info:
        _mapped(dev, documents)
    assert info.value.code == code, info.value.reason
    if reason:
        assert info.value.reason == reason


def test_dp04_each_mapper_rule_yields_its_code(dev):
    record = dev.admit(reference())
    admission = dev_xdl.AdmissionRecord.from_record(record)
    hdk = dev.binding.enrollment.identity
    base = dev_xdl.documents(hdk=hdk, irq_connected=True)
    _refusal(dev, base, "RTL_DEV_PROFILE_UNSUPPORTED", "UNRESOLVED_TOKENS")
    good = dev_xdl.apply_inputs(base, firmware=admission, session=dev_xdl.SessionInputs.from_wire(RUN), hdk=None)
    mapped = _mapped(dev, good)
    assert mapped.firmware_admission_id == record["admissionId"] and mapped.private_config["platformFile"] == \
        "platform.repl"
    assert set(mapped.private_config) == {"providerId", "hdkManifestDigest", "firmwareSha256", "modelSha256",
                                          "irqConnected", "session", "platformFile", "policyDigest",
                                          "hdkTrustBytesDigest"}

    def edit(key, change):
        documents = dict(good)
        path = dev_xdl.FILENAMES[key]
        value = json.loads(documents[path])
        change(value)
        documents[path] = json.dumps(value, indent=2) + "\n"
        return documents

    # A fixed template literal differs.
    _refusal(dev, edit("system", lambda v: v["spec"]["nodes"][0].update(id="other")), "RTL_DEV_PROFILE_UNSUPPORTED",
             "RESOURCE_DIFFERS")
    # A description (presentation only) is admitted.
    assert _mapped(dev, edit("system", lambda v: v["metadata"].update(description="Developer copy")))
    # (1) parameters invalid.
    _refusal(dev, edit("scenario", lambda v: v["extensions"]["io.xverse.experiment"]["parameters"][4].update(value=1)),
             "RTL_DEV_PROFILE_UNSUPPORTED", "PARAMETERS_INVALID")
    # (2) sessionKind differs from dx-session-kind.
    _refusal(dev, edit("scenario", lambda v: v["spec"]["initialConditions"].update(sessionKind="debug")),
             "RTL_DEV_PROFILE_UNSUPPORTED", "SESSION_KIND_MISMATCH")
    # (3) firmware digest not admitted.
    other = "1" * 64
    _refusal(dev, edit("deployment", lambda v: v["spec"]["artifacts"][0].update(
        sourceRef="urn:xverse:dev-firmware:sha256:" + other, digest="sha256:" + other)), "RTL_DEV_FIRMWARE_UNKNOWN")
    # (4) model or HDK artifact differs from the enrolled HDK.
    _refusal(dev, edit("deployment", lambda v: v["spec"]["artifacts"][1].update(
        sourceRef="urn:xverse:artifact:sha256:" + other, digest="sha256:" + other)), "RTL_DEV_INSTALLATION_CHANGED")
    # (5) policy limits: run above the policy, mmio allow without policy permission.
    long_run = dict(RUN, wallTimeoutSeconds=300)
    _refusal(dev, dev_xdl.apply_inputs(good, firmware=None, session=dev_xdl.SessionInputs.from_wire(long_run),
                                       hdk=None), "RTL_DEV_POLICY_LIMIT")
    allow = dict(DEBUG, mmioDebuggerReads="allow")
    _refusal(dev, dev_xdl.apply_inputs(good, firmware=None, session=dev_xdl.SessionInputs.from_wire(allow), hdk=None),
             "RTL_DEV_POLICY_LIMIT")
    assert _mapped(dev, dev_xdl.apply_inputs(good, firmware=None, session=dev_xdl.SessionInputs.from_wire(DEBUG),
                                             hdk=None)).session.kind == "debug"


def test_dp04_disabled_kind_is_a_policy_limit(tmp_path):
    dev = Dev(tmp_path, debug={"enabled": False, "maxLeaseSeconds": 3540, "maxAttachTimeoutSeconds": 120,
                               "allowMmioDebuggerReads": False})
    with dev.client:
        record = dev.admit(reference())
        documents = dev_xdl.apply_inputs(dev_xdl.documents(hdk=dev.binding.enrollment.identity, irq_connected=True),
                                         firmware=dev_xdl.AdmissionRecord.from_record(record),
                                         session=dev_xdl.SessionInputs.from_wire(DEBUG), hdk=None)
        _refusal(dev, documents, "RTL_DEV_POLICY_LIMIT")


def test_dp05_formal_blueprint_with_a_dev_firmware_digest_is_an_artifact_mismatch(tmp_path):
    with prepare_root(tmp_path / "formal") as prepared, own_root(prepared) as anchor:
        binding = formal_install(anchor, renode_root=env_path("RENODE_ROOT"), bundle_root=env_path("RTL_BUNDLE"),
                                 trust_record=env_path("RTL_TRUST_CANDIDATE"), report=lambda _m: None)
    enrollment = binding.enrollment
    build = json.loads(json.dumps(enrollment.hardware_verification()["enrolledBuilds"][0]))
    dev_digest = H(b"developer firmware")
    build["firmwareArtifact"] = {**build["firmwareArtifact"], "sha256": dev_digest,
                                 "uri": "urn:xverse:artifact:sha256:" + dev_digest[7:]}
    resources = {**rtl_cosim.templates(), **rtl_cosim.apply_enrolled_build(rtl_cosim.templates(), build,
                                                                           "poll-and-irq")}
    documents = {"xdl/" + rtl_cosim.FILENAMES[key]: rtl_cosim.serialize(value) for key, value in resources.items()}
    with pytest.raises(formal_preparation.AdmissionRefusal) as info:
        formal_preparation.map_sources(documents, enrollment)
    assert info.value.code == "RTL_ARTIFACT_MISMATCH"


@pytest.mark.parametrize("session", [RUN, DEBUG])
def test_dp06_studio_and_pinned_platform_cli_give_equal_digests(dev, tmp_path, session):
    record = dev.admit(reference())
    documents = dev_xdl.apply_inputs(dev_xdl.documents(hdk=dev.binding.enrollment.identity, irq_connected=True),
                                     firmware=dev_xdl.AdmissionRecord.from_record(record),
                                     session=dev_xdl.SessionInputs.from_wire(session), hdk=None)
    compiled = XDLAdapter().compile(documents)
    assert compiled["valid"], compiled["diagnostics"]
    folder = tmp_path / session["kind"]
    folder.mkdir()
    paths = []
    for name, text in documents.items():
        path = folder / Path(name).name
        path.write_bytes(text.encode())
        paths.append(str(path))
    argv = [sys.executable, "-I", "-m", "xverse_xdl", "experiment", "compile", "--format", "json"]
    for name in preparation.SCHEMA_FILES:
        argv += ["--profile-schema", str(files("xverse_xdl").joinpath("profiles", name))]
    result = subprocess.run(argv + paths, capture_output=True, text=True, check=True, timeout=120)
    plan = json.loads(result.stdout)["plan"]
    assert "sha256:" + plan["digest"]["value"] == compiled["planDigest"]
    assert "sha256:" + plan["provenance"]["inputSemanticDigest"]["value"] == compiled["semanticDigest"]
    # The public preparation of GUI and CLI bytes is identical.
    snapshot = {"documents": documents, "plan": compiled["plan"], "planDigest": compiled["planDigest"],
                "semanticDigest": compiled["semanticDigest"]}
    cli_documents = {name: (folder / Path(name).name).read_bytes().decode() for name in documents}
    binding = dev.binding
    gui = preparation.prepare_snapshot("run-gui", snapshot, inputs=binding.inputs, host_id=binding.host_id,
                                       pins=binding.schema_pins)
    cli = preparation.prepare_snapshot("run-gui", dict(snapshot, documents=cli_documents), inputs=binding.inputs,
                                       host_id=binding.host_id, pins=binding.schema_pins)
    assert (gui.prepared.digest, gui.lifecycle.digest) == (cli.prepared.digest, cli.lifecycle.digest)


def test_dp07_unchanged_inputs_write_no_revision_and_a_combined_change_writes_one(dev):
    record = dev.admit(reference())
    project = dev.project()
    first = dev.inputs(project, {"firmwareAdmissionId": record["admissionId"], "session": RUN})
    assert first.status_code == 200 and first.json()["revision"] == project["revision"] + 1
    same = dev.inputs(first.json(), {"firmwareAdmissionId": record["admissionId"], "session": RUN})
    assert same.status_code == 200 and same.json()["revision"] == first.json()["revision"]
    nothing = dev.inputs(first.json(), {"firmwareAdmissionId": None, "session": None, "retargetHdk": True})
    assert nothing.json()["revision"] == first.json()["revision"]
    other = dict(DEBUG)
    both = dev.inputs(first.json(), {"firmwareAdmissionId": record["admissionId"], "session": other})
    assert both.json()["revision"] == first.json()["revision"] + 1
    revisions = dev.client.get(f"/api/v1/projects/{project['projectId']}/revisions").json()
    assert len(revisions["items"]) == 3
    stale = dev.inputs(project, {"firmwareAdmissionId": None, "session": RUN})
    assert stale.status_code == 412 and stale.json()["code"] == "REVISION_CONFLICT"
    invalid = dev.inputs(both.json(), {"session": {"kind": "run"}})
    assert invalid.status_code == 422 and invalid.json()["code"] == "DX_INPUTS_INVALID"
    unknown = dev.inputs(both.json(), {"firmwareAdmissionId": "fwa-" + "0" * 32})
    assert unknown.status_code == 409 and unknown.json()["code"] == "RTL_DEV_FIRMWARE_UNKNOWN"


# -- successor r2: store read failures fail closed (review X4-03) -----------------------------------

def test_r2_x403_store_read_failure_blocks_readiness_and_status(dev, monkeypatch):
    import sqlite3
    import types

    from xverse_studio_dx.provider import firmware

    record = dev.admit(reference())
    project = dev.project()
    updated = dev.inputs(project, {"firmwareAdmissionId": record["admissionId"], "session": RUN}).json()
    assert dev.preflight(updated)["status"] == "ready"

    def unreadable(*_args, **_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(firmware, "sqlite3", types.SimpleNamespace(connect=unreadable, Error=sqlite3.Error))
    blocked = dev.preflight(updated)
    assert blocked["status"] == "blocked"
    codes = {(item["code"], item.get("reason")) for item in blocked["diagnostics"]}
    assert ("RTL_DEV_INSTALLATION_UNAVAILABLE", "STORE_READ_FAILED") in codes, codes
    assert blocked["readiness"]["resources"]["status"] == "blocked"
    status = dev.client.get("/api/v1/dx/status")
    assert status.status_code == 503 and status.json()["code"] == "DX_STORE_UNAVAILABLE"
    put = dev.inputs(updated, {"firmwareAdmissionId": record["admissionId"], "session": RUN})
    assert put.status_code == 503 and put.json()["code"] == "DX_STORE_UNAVAILABLE"
    assert firmware.STORE_READ_TIMEOUT_SECONDS <= 2


def test_r2_x411_missing_dev_lane_is_refused_before_body_validation(tmp_path):
    app = create_app(tmp_path / "data", allowed_hosts=[f"127.0.0.1:{PORT}"], bootstrap_token="tok")
    install_dx(app, DxContext(None, None, False, None, "0" * 32, PORT, data_root=tmp_path / "data"))
    with TestClient(app, base_url=ORIGIN) as client:
        client.headers["Origin"] = ORIGIN
        client.headers["X-CSRF-Token"] = client.post("/api/v1/session", json={"bootstrapToken": "tok"}).json()[
            "csrfToken"]
        for path in ("/api/v1/dx/firmware-admissions", "/api/v1/dx/projects",
                     "/api/v1/dx/firmware-retention/plans/x/apply"):
            response = client.post(path, json={"malformed": True}, headers={"Idempotency-Key": "k"})
            assert response.status_code == 409 and response.json()["code"] == "DX_UNAVAILABLE", (path, response.text)


# -- successor r3 (review round 2) ----------------------------------------------------------------------

def test_r3_x4r2_05_store_read_stall_is_bounded_per_read_and_per_readiness(dev, monkeypatch):
    """E-7 (r3): each DX read of Studio's store waits at most STORE_READ_TIMEOUT_SECONDS; one readiness
    evaluation (preflight, or Runs.start's recheck inside Studio's store lock) performs at most two reads."""
    import sqlite3
    import time as clock

    from xverse_studio_dx.provider import adapter as adapter_module
    from xverse_studio_dx.provider import firmware

    record = dev.admit(reference())
    project = dev.project()
    updated = dev.inputs(project, {"firmwareAdmissionId": record["admissionId"], "session": RUN}).json()
    calls = []
    real = firmware.ro_records

    def counting(*args, **kwargs):
        calls.append(args[1])
        return real(*args, **kwargs)

    monkeypatch.setattr(firmware, "ro_records", counting)
    monkeypatch.setattr(adapter_module, "ro_records", counting)
    documents = dev.sources(updated)
    compiled = {"valid": True}
    dev.binding.readiness(documents, compiled, "renode.verilator.dev", None, 0)
    assert 1 <= len(calls) <= 2, calls
    monkeypatch.undo()
    # A connection holding the database exclusively (WAL, locking_mode=EXCLUSIVE) blocks the reader.
    holder = sqlite3.connect(dev.data / "studio.sqlite")
    try:
        holder.execute("PRAGMA locking_mode=EXCLUSIVE")
        holder.execute("BEGIN EXCLUSIVE")
        started = clock.monotonic()
        with pytest.raises(firmware.StoreReadError):
            firmware.ro_records(dev.data / "studio.sqlite", "run")
        elapsed = clock.monotonic() - started
    finally:
        holder.rollback()
        holder.close()
    assert elapsed <= firmware.STORE_READ_TIMEOUT_SECONDS + 0.5, elapsed
