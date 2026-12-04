"""DX-T004 FR-01..FR-06, FR-08: firmware store and inbox retention (contracts/elf-admission.md section 5).

FR-02 uses a test-only binding object for `renode.verilator.dev` (the real binding with its
`prepare_backend_task` replaced on the instance by one returning a BackendTask that blocks on an Event),
so a dev run stays active; no product hook. FR-07 belongs to DX-T006."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import threading
import time

import pytest
from fastapi.testclient import TestClient

from xverse_studio.api.app import create_app
from xverse_studio.providers.backend_task import BackendTask
from xverse_studio_dx.api import DxContext, install_dx
from xverse_studio_dx.provider import PROVIDER_ID, install_from_launcher
from xverse_studio_dx.provider.adapter import RenodeVerilatorDevProvider
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

PORT = 8765
ORIGIN = f"http://127.0.0.1:{PORT}"
RUN = {"kind": "run", "irqConnected": True, "virtualDurationNs": 110000000, "wallTimeoutSeconds": 30}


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


@pytest.fixture(scope="module")
def elves(tmp_path_factory):
    build = tmp_path_factory.mktemp("sample-build")
    subprocess.run(["cmake", "-S", str(env_path("DX_SAMPLE_WORKSPACE")), "-B", str(build)], check=True,
                   capture_output=True, timeout=300)
    subprocess.run(["cmake", "--build", str(build), "--target", "firmware-v1", "firmware-v2", "firmware-probe"],
                   check=True, capture_output=True, timeout=300)
    return [(env_path("RTL_BUNDLE") / "firmware.elf").read_bytes()] + [
        (build / f"firmware-{name}.elf").read_bytes() for name in ("v1", "v2", "probe")]


@pytest.fixture
def dev(tmp_path):
    instance = Dev(tmp_path)
    with instance.client:
        yield instance


def admit_all(dev, elves, count):
    records = []
    for data in elves[:count]:
        records.append(dev.admit(data))
        time.sleep(0.01)
    return records


def plan(dev, **body):
    response = dev.client.post("/api/v1/dx/firmware-retention/plans", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def apply(dev, plan_value, key=None, fingerprint=None):
    return dev.client.post(f"/api/v1/dx/firmware-retention/plans/{plan_value['planId']}/apply",
                           json={"fingerprint": fingerprint or plan_value["fingerprint"]},
                           headers={"Idempotency-Key": key or "dx-" + secrets.token_hex(16)})


def stored(dev, record):
    return (dev.data / "dx/firmware" / record["firmwareSha256"][7:] / "firmware.elf").exists()


def test_fr01_unreferenced_selection_with_keep_newest_removes_exactly_one(dev, elves):
    a, b, c = admit_all(dev, elves, 3)
    project = dev.project()
    assert dev.inputs(project, {"firmwareAdmissionId": a["admissionId"], "session": RUN}).status_code == 200
    value = plan(dev, select="unreferenced", keepNewest=1, includeInbox=False)
    assert [item["admissionId"] for item in value["removals"]] == [b["admissionId"]]
    protected = {item["admissionId"]: item["reasons"] for item in value["protected"]}
    assert protected == {a["admissionId"]: ["PROJECT_REFERENCE"], c["admissionId"]: ["KEEP_NEWEST"]}
    assert value["counts"] == {"eligible": 1, "protected": 2, "bytes": b["sizeBytes"]}
    assert dev.client.get(f"/api/v1/dx/firmware-retention/plans/{value['planId']}").json() == value
    result = apply(dev, value)
    assert result.status_code == 202, result.text
    assert result.json()["outcomes"] == [{"admissionId": b["admissionId"], "status": "removed", "reason": None}]
    assert not stored(dev, b) and stored(dev, a) and stored(dev, c)
    assert dev.client.get(f"/api/v1/dx/firmware-admissions/{b['admissionId']}").status_code == 404


def test_fr02_admission_frozen_in_an_active_run_is_protected(dev, elves):
    [record] = admit_all(dev, elves, 1)
    project = dev.project()
    updated = dev.inputs(project, {"firmwareAdmissionId": record["admissionId"], "session": RUN}).json()
    ready = dev.preflight(updated)
    assert ready["status"] == "ready", ready["diagnostics"]
    release = threading.Event()
    dev.binding.prepare_backend_task = lambda _root: BackendTask(lambda _task_id: 0 if release.wait(30) else 1)
    started = dev.client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"],
                                                    "preflightId": ready["preflightId"]},
                              headers={"Idempotency-Key": "fr02"})
    assert started.status_code == 202, started.text
    try:
        run = dev.client.get(f"/api/v1/runs/{started.json()['runId']}").json()
        assert run["state"] in ("preparing", "running", "ready"), run
        # The project no longer references the firmware; only the active run protects it.
        other = dev.admit(elves[1])
        dev.inputs(updated, {"firmwareAdmissionId": other["admissionId"], "session": None})
        value = plan(dev, select="explicit", admissionIds=[record["admissionId"]], includeInbox=False)
        assert value["removals"] == []
        assert value["protected"] == [{"admissionId": record["admissionId"], "reasons": ["ACTIVE_RUN"]}]
    finally:
        release.set()


def test_fr03_apply_after_a_state_change_is_stale(dev, elves):
    admit_all(dev, elves, 1)
    value = plan(dev, select="unreferenced", keepNewest=0, includeInbox=False)
    dev.admit(elves[1])
    response = apply(dev, value)
    assert response.status_code == 409 and response.json()["code"] == "DX_RETENTION_PLAN_STALE"
    assert apply(dev, value, fingerprint="sha256:" + "0" * 64).status_code == 409


def test_fr04_apply_removes_bytes_and_record_but_history_keeps_the_digest(dev, elves):
    a, b = admit_all(dev, elves, 2)
    project = dev.project()
    updated = dev.inputs(project, {"firmwareAdmissionId": a["admissionId"], "session": RUN}).json()
    ready = dev.preflight(updated)
    started = dev.client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"],
                                                    "preflightId": ready["preflightId"]},
                              headers={"Idempotency-Key": "fr04"}).json()
    end = time.monotonic() + 90
    while True:  # the owner runs the session (DX-T006)
        run = dev.client.get(f"/api/v1/runs/{started['runId']}").json()
        if run["state"] in ("stopped", "failed") or time.monotonic() > end:
            break
        time.sleep(0.1)
    assert run["state"] == "stopped", run
    dev.inputs(updated, {"firmwareAdmissionId": b["admissionId"], "session": None})
    value = plan(dev, select="explicit", admissionIds=[a["admissionId"]], includeInbox=False)
    assert [item["admissionId"] for item in value["removals"]] == [a["admissionId"]]
    assert apply(dev, value).status_code == 202
    assert not stored(dev, a) and not (dev.data / "dx/firmware" / a["firmwareSha256"][7:]).exists()
    assert dev.client.get(f"/api/v1/dx/firmware-admissions/{a['admissionId']}").status_code == 404
    history = dev.client.get(f"/api/v1/dx/runs/{run['runId']}/session").json()
    assert history["firmware"]["sha256"] == a["firmwareSha256"]
    assert history["firmware"]["admissionId"] == a["admissionId"]


def test_fr05_old_inbox_leftover_removed_fresh_one_kept(dev):
    inbox = dev.data / "dx/inbox"
    old, fresh = inbox / ("a" * 64 + ".elf"), inbox / ("b" * 64 + ".elf")
    old.write_bytes(b"old")
    fresh.write_bytes(b"fresh")
    past = time.time() - 700
    os.utime(old, (past, past))
    value = plan(dev, select="unreferenced", keepNewest=0, includeInbox=True)
    assert value["inboxRemovals"] == [{"name": old.name, "sizeBytes": 3}]
    result = apply(dev, value).json()
    assert result["outcomes"] == [{"name": old.name, "status": "removed", "reason": None}]
    assert not old.exists() and fresh.exists()


def test_fr06_identical_apply_retry_returns_the_same_outcome(dev, elves):
    admit_all(dev, elves, 2)
    value = plan(dev, select="unreferenced", keepNewest=0, includeInbox=False)
    first = apply(dev, value, key="dx-retry")
    second = apply(dev, value, key="dx-retry")
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json() and len(first.json()["outcomes"]) == 2


def test_fr08_store_capacity_refuses_then_prune_admits(tmp_path, elves):
    dev = Dev(tmp_path, firmware={"maxElfBytes": 4194304, "maxAdmittedFirmware": 3, "maxStoreBytes": 1073741824})
    with dev.client:
        admit_all(dev, elves, 3)
        files = sorted((dev.data / "dx/firmware").rglob("*"))
        fourth = elves[3]
        name = dev.data / "dx/inbox" / (hashlib.sha256(fourth).hexdigest() + ".elf")
        name.write_bytes(fourth)
        name.chmod(0o600)
        response = dev.client.post("/api/v1/dx/firmware-admissions", headers={"Idempotency-Key": "fr08"},
                                   json={"sha256": H(fourth), "sizeBytes": len(fourth),
                                         "hdkId": "m55-apb3-reference-hdk", "hdkVersion": hdk_version(),
                                         "source": {"commit": None, "dirty": None, "dirtyDiffDigest": None}})
        assert response.status_code == 409 and response.json()["code"] == "DX_FIRMWARE_STORE_FULL"
        assert sorted((dev.data / "dx/firmware").rglob("*")) == files
        value = plan(dev, select="unreferenced", keepNewest=0, includeInbox=False)
        assert len(value["removals"]) == 3 and apply(dev, value).status_code == 202
        status = dev.client.get("/api/v1/dx/status").json()["firmwareStore"]
        assert status["entries"] == 0
        response = dev.client.post("/api/v1/dx/firmware-admissions", headers={"Idempotency-Key": "fr08-b"},
                                   json={"sha256": H(fourth), "sizeBytes": len(fourth),
                                         "hdkId": "m55-apb3-reference-hdk", "hdkVersion": hdk_version(),
                                         "source": {"commit": None, "dirty": None, "dirtyDiffDigest": None}})
        assert response.status_code == 201, response.text


# -- successor r2 (review X4-06, X4-07) ---------------------------------------------------------------

def test_r2_x407_replay_returns_the_actual_post_commit_outcomes(dev, elves):
    a, = admit_all(dev, elves, 1)
    value = plan(dev, select="unreferenced", keepNewest=0, includeInbox=False)
    store_root = dev.data / "dx/firmware"
    store_root.chmod(0o500)  # the entry directory cannot be removed
    try:
        first = apply(dev, value, key="dx-r2-replay")
    finally:
        store_root.chmod(0o700)
    assert first.status_code == 202
    [outcome] = first.json()["outcomes"]
    assert outcome["status"] == "failed" and outcome["reason"].startswith("OS_ERROR_")
    second = apply(dev, value, key="dx-r2-replay")
    assert second.json() == first.json()


def test_r2_x407_readmitted_digest_keeps_its_bytes(dev, elves, monkeypatch):
    from xverse_studio_dx.provider import firmware

    a, = admit_all(dev, elves, 1)
    value = plan(dev, select="unreferenced", keepNewest=0, includeInbox=False)
    original = firmware.FirmwareStore._still_unreferenced

    def readmitted(store, hexdigest, admission_id=None):
        return "READMITTED"

    monkeypatch.setattr(firmware.FirmwareStore, "_still_unreferenced", readmitted)
    result = apply(dev, value).json()
    assert result["outcomes"] == [{"admissionId": a["admissionId"], "status": "failed", "reason": "READMITTED"}]
    assert stored(dev, a)
    monkeypatch.setattr(firmware.FirmwareStore, "_still_unreferenced", original)


def test_r2_x406_admission_io_does_not_hold_the_store_lock(dev, elves, monkeypatch):
    import threading

    from xverse_studio_dx.provider import firmware

    original = firmware.check_elf
    entered = threading.Event()

    def slow_check(data):
        entered.set()
        time.sleep(1.0)
        return original(data)

    monkeypatch.setattr(firmware, "check_elf", slow_check)
    worker = threading.Thread(target=dev.admit, args=(elves[1],))
    worker.start()
    assert entered.wait(10)
    store = dev.app.state.studio.store
    started = time.monotonic()
    with store.tx():
        pass
    assert time.monotonic() - started < 0.5
    worker.join(30)


# -- FR-07 (DX-T006): Studio's retention retires a dev run record; its dev source stays ------------------

def test_fr07_studio_retention_retires_the_dev_run_and_keeps_the_dev_source(tmp_path):
    import signal

    import dx_native as N

    N.LAUNCHED.clear()
    launched = N.Launcher(tmp_path / "l1").wait_up()
    try:
        run_id, _p = launched.session(N.firmware()["firmware-v1"].read_bytes(), N.RUN)
        final = launched.wait_terminal(run_id, timeout=90)
        assert final["stopReason"] == "run-completed"
        source = launched.data / "platform-runtime/renode.verilator.dev" / final["runtimeRootName"] / (
            run_id + ".dx.argus")
        assert source.is_dir() and (launched.data / "runs" / run_id).is_dir()
        code, plan_value = launched.request("POST", "/api/v1/retention/plans", {"runIds": [run_id]})
        assert code == 200, plan_value
        code, applied = launched.request("POST", f"/api/v1/retention/plans/{plan_value['planId']}/apply",
                                         {"fingerprint": plan_value["fingerprint"]},
                                         {"Idempotency-Key": "fr07"})
        assert code == 202, applied
        # Studio's existing retention retires the run's owned files ("owned_run_files", snapshot preserved);
        # DX changes nothing in that service: the Studio run directory is gone, the dev source is kept.
        assert applied["outcomes"] == [{"runId": run_id, "snapshotPreserved": True, "status": "removed"}]
        assert plan_value["removals"] == [{"runId": run_id, "scope": "owned_run_files", "snapshotProtected": True}]
        assert not (launched.data / "runs" / run_id).exists()
        assert source.is_dir() and (source / "dx-observation.json").exists()
        history = launched.projection(run_id)
        assert history["evidence"]["integrity"] == "valid" and history["observation"]["status"] == "observed"
    finally:
        launched.stop(signal.SIGTERM)
        assert N.reap_survivors() == 0


# -- successor r3 (review round 2) ----------------------------------------------------------------------

def test_r3_x4r2_06_pre_removal_recheck_pending_session_and_unreadable_snapshot(dev, elves):
    record = dev.admit(elves[1])
    hexdigest = record["firmwareSha256"].removeprefix("sha256:")
    store = dev.binding.firmware_store
    assert store._still_unreferenced(hexdigest, record["admissionId"]) == "READMITTED"
    with dev.app.state.studio.store.tx() as db:
        db.execute("DELETE FROM records WHERE kind='dxFirmwareAdmission' AND id=?", (record["admissionId"],))
    assert store._still_unreferenced(hexdigest, record["admissionId"]) is None
    store.pending_admission = lambda: record["admissionId"]
    assert store._still_unreferenced(hexdigest, record["admissionId"]) == "PENDING_SESSION"
    store.pending_admission = lambda: None
    dev.app.state.studio.store.put("run", "run-unreadable", {"runId": "run-unreadable", "state": "running",
                                                             "snapshotId": "snap-missing"})
    try:
        assert store._still_unreferenced(hexdigest, record["admissionId"]) == "ACTIVE_RUN_UNVERIFIED"
    finally:  # the synthetic record is not a Studio run; remove it before Studio's shutdown reconciles runs
        with dev.app.state.studio.store.tx() as db:
            db.execute("DELETE FROM records WHERE kind='run' AND id='run-unreadable'")
