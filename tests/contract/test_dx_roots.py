"""DX-T006 RR-01..RR-13: per-launch runtime roots, offline pruning and dead-run settlement.

contracts/runtime-roots.md section 8. Launches are real `xverse-studio-dx` subprocesses; the offline modes run
as launcher subprocesses; fixture roots and records are written with Studio's own `Store` and the documented
root/ledger formats (no product code writes them for the test).
"""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

import dx_native as N
from xverse_studio.api.app import create_app
from xverse_studio.storage.core import Store
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

NAME = re.compile(r"^l-\d{8}T\d{6}Z-[0-9a-f]{8}$")
PARENT = ("platform-runtime", "renode.verilator.dev")


@pytest.fixture(scope="module")
def fw():
    paths = N.firmware()
    return {name: path.read_bytes() for name, path in paths.items()} | {"paths": paths}


@pytest.fixture(autouse=True)
def no_survivors():
    N.LAUNCHED.clear()
    yield
    for launched in list(N.LAUNCHED):
        if launched.process.poll() is None:
            launched.stop(signal.SIGTERM, timeout=30)
    assert N.reap_survivors() == 0


def schema(definition):
    document = json.loads((N.env_path("DX_PLATFORM_CONTRACTS") / "cli-output.schema.json").read_text())
    return Draft202012Validator({"$schema": document.get("$schema"), "$defs": document["$defs"],
                                 "$ref": f"#/$defs/{definition}"})


def offline(*args, data, timeout=120):
    return subprocess.run([str(N.BIN / "xverse-studio-dx"), "--data-dir", str(data), *args], capture_output=True,
                          text=True, timeout=timeout)


def fixture_root(data: Path, name: str, created: float, claims, *, launcher_id=None):
    parent = data.joinpath(*PARENT)
    parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data.joinpath("platform-runtime").chmod(0o700)
    parent.chmod(0o700)
    path = parent / name
    path.mkdir(mode=0o700)
    launcher_id = launcher_id or name[-8:] + "0" * 24
    (path / "root.json").write_text(json.dumps({
        "schemaVersion": "xverse.rtl-dev-runtime-root/1.0", "name": name, "launcherInstanceId": launcher_id,
        "createdAt": created, "installationDigest": "sha256:" + "1" * 64, "implementationDigest": "sha256:" + "2" * 64,
        "hdkManifestDigest": "sha256:" + "3" * 64}, sort_keys=True, separators=(",", ":")))
    (path / "owner.lock").write_bytes(b"")
    (path / "owner.lock").chmod(0o600)
    for child in ("service", "staging"):
        (path / child).mkdir(mode=0o700)
    if claims is not None:
        (path / "owner-claims.json").write_text(json.dumps({
            "schemaVersion": "xverse.rtl-dev-owner-claims/1.0", "providerId": "renode.verilator.dev",
            "claims": [{"runId": run_id, "status": status} for run_id, status in claims]},
            sort_keys=True, separators=(",", ":")))
    return path


def name_at(index):
    return f"l-2026112{index}T000000Z-{index:08x}"


def five_roots(data):
    """RR-04 layout, oldest first: R1 zero claims, R2 released, R3 attempted, R4 released + unknown run, R5 newest."""
    create_app(data, allowed_hosts=["testserver"])
    (data / "bootstrap.json").unlink(missing_ok=True)
    names = [name_at(index) for index in range(1, 6)]
    fixture_root(data, names[0], 1.0, [])
    fixture_root(data, names[1], 2.0, [("run-r2", "released")])
    fixture_root(data, names[2], 3.0, [("run-r3", "attempted")])
    fixture_root(data, names[3], 4.0, [("run-r4", "released")])
    fixture_root(data, names[4], 5.0, [("run-r5", "released")])
    store = Store(data)
    store.put("run", "run-r4", {"runId": "run-r4", "providerId": "renode.verilator.dev", "state": "unknown",
                                "dxRuntimeRootName": names[3], "stateVersion": 3, "observationVersion": 3,
                                "cleanup": "unknown", "executionKind": "backend-task"})
    return names


def policy(tmp_path, keep):
    return N.write_policy(tmp_path / "policy.json", runtimeRoots={"keep": keep})


# -- RR-01 .. RR-03 ---------------------------------------------------------------------------------------

def test_rr01_two_launches_two_roots_without_retirement(tmp_path, fw):
    first = N.Launcher(tmp_path / "l1").wait_up()
    run_one, _p = first.session(fw["firmware-v1"], N.RUN)
    one = first.wait_terminal(run_one, timeout=90)
    first.stop()
    second = N.Launcher(tmp_path / "l2", data=first.data, policy=first.policy).wait_up()
    run_two, _p = second.session(fw["firmware-v1"], N.RUN)
    two = second.wait_terminal(run_two, timeout=90)
    assert one["stopReason"] == two["stopReason"] == "run-completed"
    assert NAME.fullmatch(one["runtimeRootName"]) and NAME.fullmatch(two["runtimeRootName"])
    assert one["runtimeRootName"] != two["runtimeRootName"]
    assert second.run(run_one)["dxRuntimeRootName"] == one["runtimeRootName"]
    assert second.run(run_two)["dxRuntimeRootName"] == two["runtimeRootName"]
    second.stop()


def test_rr02_the_live_root_is_locked(tmp_path):
    launched = N.Launcher(tmp_path / "l1").wait_up()
    name = launched.status()["runtimeRoot"]["name"]
    descriptor = os.open(launched.data.joinpath(*PARENT, name, "owner.lock"), os.O_RDWR)
    try:
        with pytest.raises(BlockingIOError):
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(descriptor)
    launched.stop()


def test_rr03_full_root_refuses_dispatch_with_the_restart_remedy(tmp_path, fw):
    from xverse_studio_dx.api import DxContext, install_dx
    from xverse_studio_dx.provider import PROVIDER_ID, install_from_launcher

    data = tmp_path / "data"
    binding = install_from_launcher(data, renode_root=N.env_path("RENODE_ROOT"), hdk_root=N.env_path("DX_HDK"),
                                    hdk_trust=N.env_path("DX_HDK_TRUST"), policy_path=policy(tmp_path, 16),
                                    launcher_instance_id=secrets.token_hex(16), report=lambda _m: None)
    app = create_app(data, allowed_hosts=["127.0.0.1:8765"], bootstrap_token="tok",
                     installed_providers={PROVIDER_ID: binding})
    install_dx(app, DxContext(binding, None, False, binding.socket_base, binding.launcher_instance_id, 8765,
                              data_root=data))
    owner = binding._owner_instance()
    for index in range(128):
        owner.ledger.set(f"run-fixture-{index:03d}", "released")
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.headers["Origin"] = "http://127.0.0.1:8765"
        client.headers["X-CSRF-Token"] = client.post("/api/v1/session", json={"bootstrapToken": "tok"}).json()[
            "csrfToken"]
        name = N.firmware()["firmware-v1"]
        data_bytes = name.read_bytes()
        inbox = data / "dx/inbox" / (N.H(data_bytes)[7:] + ".elf")
        inbox.write_bytes(data_bytes)
        inbox.chmod(0o600)
        record = client.post("/api/v1/dx/firmware-admissions", headers={"Idempotency-Key": "rr03"},
                             json={"sha256": N.H(data_bytes), "sizeBytes": len(data_bytes), "hdkId": N.HDK_ID,
                                   "hdkVersion": N.HDK_VERSION,
                                   "source": {"commit": None, "dirty": None, "dirtyDiffDigest": None}}).json()
        project = client.post("/api/v1/dx/projects", json={"name": "rr03", "irqConnected": True}).json()
        project = client.put(f"/api/v1/dx/projects/{project['projectId']}/inputs",
                             json={"firmwareAdmissionId": record["admissionId"], "session": N.RUN},
                             headers={"If-Match": f'"{project["revision"]}"'}).json()
        blocked = client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                              json={"revision": project["revision"], "providerId": PROVIDER_ID}).json()
        diagnostic = [item for item in blocked["diagnostics"] if item["code"] == "RTL_DEV_RUN_ROOT_FULL"]
        assert blocked["status"] == "blocked" and diagnostic
        assert "Restart the launcher; a new runtime root is used." in diagnostic[0]["remediation"]
        assert client.get("/api/v1/dx/status").json()["devClaims"] == {"used": 128, "remaining": 0, "maximum": 128}
        # Dispatch itself refuses before the SDK (owner seam), with the same remedy.
        from xverse_studio.storage.core import Problem

        class Admission:
            run_id = "run-rr03"
            firmware_admission_id = record["admissionId"]
        with pytest.raises(Problem) as info:
            owner.prepare_task(tmp_path / "run-rr03", Admission())
        assert info.value.code == "RTL_DEV_RUN_ROOT_FULL" and "Restart the launcher" in str(info.value)


# -- RR-04 .. RR-10: pruning ------------------------------------------------------------------------------

def test_rr04_plan_classifies_every_root(tmp_path):
    data = tmp_path / "data"
    names = five_roots(data)
    result = offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(policy(tmp_path, 1)), data=data)
    assert result.returncode == 0, result.stderr
    plan = json.loads(result.stdout)
    assert list(schema("pruneResult").iter_errors(plan)) == []
    classes = {item["name"]: item["class"] for item in plan["roots"]}
    assert classes == {names[0]: "removable", names[1]: "removable", names[2]: "unresolved",
                       names[3]: "active-run", names[4]: "kept-recent"}
    assert all(data.joinpath(*PARENT, name).is_dir() for name in names)


def test_rr05_apply_removes_removable_roots_and_records_them(tmp_path):
    data = tmp_path / "data"
    names = five_roots(data)
    keep = policy(tmp_path, 1)
    plan = json.loads(offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(keep), data=data).stdout)
    result = offline("--dx-prune-runtime-roots", "apply", "--dx-policy", str(keep), "--dx-prune-fingerprint",
                     plan["fingerprint"], data=data)
    assert result.returncode == 0, result.stderr
    applied = json.loads(result.stdout)
    assert list(schema("pruneResult").iter_errors(applied)) == [] and applied["status"] == "applied"
    assert {item["name"] for item in applied["roots"] if item["outcome"] == "removed"} == {names[0], names[1]}
    assert not data.joinpath(*PARENT, names[0]).exists() and not data.joinpath(*PARENT, names[1]).exists()
    assert all(data.joinpath(*PARENT, name).is_dir() for name in names[2:])
    pruned = json.loads((data / "dx/pruned-roots.json").read_text())
    assert pruned["schemaVersion"] == "xverse.dx-pruned-roots/1.0"
    assert {entry["name"] for entry in pruned["entries"]} == {names[0], names[1]}
    assert {entry["claims"] for entry in pruned["entries"]} == {0, 1}


def test_rr06_apply_after_a_new_root_is_stale(tmp_path):
    data = tmp_path / "data"
    five_roots(data)
    keep = policy(tmp_path, 1)
    plan = json.loads(offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(keep), data=data).stdout)
    fixture_root(data, name_at(6), 6.0, [])
    result = offline("--dx-prune-runtime-roots", "apply", "--dx-policy", str(keep), "--dx-prune-fingerprint",
                     plan["fingerprint"], data=data)
    assert result.returncode == 3 and "DX_PRUNE_PLAN_STALE" in result.stderr + result.stdout


def test_rr07_prune_while_studio_runs_on_the_root(tmp_path):
    launched = N.Launcher(tmp_path / "l1").wait_up()
    result = offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(launched.policy), data=launched.data)
    assert result.returncode == 4
    assert "DX_ROOT_IN_USE: stop Studio before pruning runtime roots." in result.stderr
    launched.stop()


def test_rr08_projection_of_a_run_whose_root_was_pruned(tmp_path, fw):
    first = N.Launcher(tmp_path / "l1", policy=policy(tmp_path, 1)).wait_up()
    run_id, _p = first.session(fw["firmware-v1"], N.RUN)
    before = first.wait_terminal(run_id, timeout=90)
    first.stop()
    second = N.Launcher(tmp_path / "l2", data=first.data, policy=first.policy).wait_up()
    run_two, _p = second.session(fw["firmware-v1"], N.RUN)
    second.wait_terminal(run_two, timeout=90)
    second.stop()
    plan = json.loads(offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(first.policy),
                              data=first.data).stdout)
    assert {item["name"]: item["class"] for item in plan["roots"]}[before["runtimeRootName"]] == "removable"
    result = offline("--dx-prune-runtime-roots", "apply", "--dx-policy", str(first.policy), "--dx-prune-fingerprint",
                     plan["fingerprint"], data=first.data)
    assert result.returncode == 0, result.stderr
    third = N.Launcher(tmp_path / "l3", data=first.data, policy=first.policy).wait_up()
    after = third.projection(run_id)
    assert "DX_RUNTIME_ROOT_PRUNED" in after["reasonCodes"] and after["evidence"]["integrity"] == "unavailable"
    assert after["observation"]["status"] == "unavailable"
    assert third.run(run_id)["state"] == "stopped"  # the run record is intact
    third.stop()


def test_rr09_symlink_inside_a_pruned_root_is_removed_not_followed(tmp_path):
    data = tmp_path / "data"
    five_roots(data)
    outside = tmp_path / "outside.txt"
    outside.write_text("keep me")
    data.joinpath(*PARENT, name_at(1), "link").symlink_to(outside)
    keep = policy(tmp_path, 1)
    plan = json.loads(offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(keep), data=data).stdout)
    result = offline("--dx-prune-runtime-roots", "apply", "--dx-policy", str(keep), "--dx-prune-fingerprint",
                     plan["fingerprint"], data=data)
    assert result.returncode == 0, result.stderr
    assert not data.joinpath(*PARENT, name_at(1)).exists() and outside.read_text() == "keep me"


def test_rr10_interrupted_apply_leftover_is_removed_by_the_next_apply(tmp_path):
    data = tmp_path / "data"
    create_app(data, allowed_hosts=["testserver"])
    name = name_at(1)
    root = fixture_root(data, name, 1.0, [])
    bulk = root / "staging" / "bulk"
    bulk.mkdir()
    for index in range(20000):
        (bulk / f"f{index:05d}").write_bytes(b"")
    keep = policy(tmp_path, 1)
    plan = json.loads(offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(keep), data=data).stdout)
    process = subprocess.Popen([str(N.BIN / "xverse-studio-dx"), "--data-dir", str(data), "--dx-prune-runtime-roots",
                                "apply", "--dx-policy", str(keep), "--dx-prune-fingerprint", plan["fingerprint"]],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    parent = data.joinpath(*PARENT)
    end = time.monotonic() + 60
    killed = False
    while time.monotonic() < end and process.poll() is None:
        if any(".pruning-" in entry for entry in os.listdir(parent)):
            process.kill()
            killed = True
            break
        time.sleep(0.001)
    process.communicate(timeout=30)
    assert killed, "the apply finished before the test could interrupt it"
    leftovers = [entry for entry in os.listdir(parent) if ".pruning-" in entry]
    assert leftovers
    plan = json.loads(offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(keep), data=data).stdout)
    result = offline("--dx-prune-runtime-roots", "apply", "--dx-policy", str(keep), "--dx-prune-fingerprint",
                     plan["fingerprint"], data=data)
    assert result.returncode == 0, result.stderr
    assert not [entry for entry in os.listdir(parent) if ".pruning-" in entry]


# -- RR-11 .. RR-13: settlement --------------------------------------------------------------------------

def settlement_fixture(tmp_path):
    data = tmp_path / "data"
    create_app(data, allowed_hosts=["testserver"])
    (data / "bootstrap.json").unlink(missing_ok=True)
    dead_root = fixture_root(data, name_at(1), 1.0, [("run-dead", "attempted")])
    live_root = fixture_root(data, name_at(2), 2.0, [("run-live", "attempted")])
    helper = subprocess.Popen([sys.executable, "-c", (
        "import fcntl, os, sys, time\n"
        "fd = os.open(sys.argv[1], os.O_RDWR)\n"
        "fcntl.flock(fd, fcntl.LOCK_EX)\n"
        "print('locked', flush=True)\n"
        "time.sleep(3600)\n"), str(live_root / "owner.lock")], stdout=subprocess.PIPE, text=True)
    assert helper.stdout.readline().strip() == "locked"
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    store = Store(data)
    base = {"providerId": "renode.verilator.dev", "executionKind": "backend-task", "stateVersion": 4,
            "observationVersion": 4, "projectId": "p", "snapshotId": "s"}
    store.put("run", "run-dead", {**base, "runId": "run-dead", "state": "unknown", "cleanup": "unknown",
                                  "dxRuntimeRootName": dead_root.name, "pid": gone.pid, "createTime": 1.0,
                                  "operationId": "op-dead"})
    store.put("operation", "op-dead", {"operationId": "op-dead", "status": "delegated", "runId": "run-dead",
                                       "kind": "start"})
    store.put("run", "run-live", {**base, "runId": "run-live", "state": "running", "cleanup": "in_progress",
                                  "dxRuntimeRootName": live_root.name, "pid": os.getpid(), "createTime": 1.0,
                                  "operationId": "op-live"})
    store.put("operation", "op-live", {"operationId": "op-live", "status": "delegated", "runId": "run-live",
                                       "kind": "start"})
    store.put("operation", "op-formal", {"operationId": "op-formal", "status": "unknown", "runId": "run-formal",
                                         "kind": "start"})
    store.put("run", "run-formal", {**base, "providerId": "renode.verilator", "runId": "run-formal",
                                    "state": "unknown", "cleanup": "unknown", "operationId": "op-formal"})
    return data, helper


def test_rr11_settlement_plan(tmp_path):
    data, helper = settlement_fixture(tmp_path)
    try:
        result = offline("--dx-settle-dead-dev-runs", "plan", data=data)
        assert result.returncode == 0, result.stderr
        plan = json.loads(result.stdout)
        assert list(schema("settleResult").iter_errors(plan)) == []
        runs = {item["runId"]: item for item in plan["runs"]}
        assert set(runs) == {"run-dead", "run-live"}
        assert runs["run-dead"]["settleable"] is True and runs["run-live"]["settleable"] is False
        assert runs["run-live"]["reason"] == "owner-alive"
    finally:
        helper.kill()
        helper.wait()


def test_rr12_settlement_apply_frees_the_active_slot(tmp_path):
    data, helper = settlement_fixture(tmp_path)
    try:
        store = Store(data)
        formal_before = json.dumps(store.get("run", "run-formal"), sort_keys=True)
        for index in range(2):  # four active records in total: dead, live, formal, extra
            store.put("run", f"run-extra-{index}", {"runId": f"run-extra-{index}", "providerId": "other.provider",
                                                    "state": "unknown", "cleanup": "unknown", "stateVersion": 1,
                                                    "observationVersion": 1, "projectId": "p", "snapshotId": "s",
                                                    "operationId": f"op-extra-{index}"})
            store.put("operation", f"op-extra-{index}", {"operationId": f"op-extra-{index}", "status": "unknown",
                                                         "runId": f"run-extra-{index}", "kind": "start"})
        store.put("run", "run-extra-1", {**store.get("run", "run-extra-1"), "state": "stopped"})
        app = create_app(data, allowed_hosts=["testserver"], bootstrap_token="tok")
        with TestClient(app, base_url="http://testserver") as client:
            client.headers["Origin"] = "http://testserver"
            client.headers["X-CSRF-Token"] = client.post("/api/v1/session", json={"bootstrapToken": "tok"}).json()[
                "csrfToken"]
            project = client.post("/api/v1/projects", json={"name": "rr12"}).json()
            ready = client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                                json={"revision": project["revision"]}).json()
            # Four active records: Studio's readiness reports RESOURCE_BUSY and the start is refused.
            assert ready["status"] == "blocked"
            assert "RESOURCE_BUSY" in {item["code"] for item in ready["diagnostics"]}, ready["diagnostics"]
            busy = client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"],
                                                    "preflightId": ready["preflightId"]},
                               headers={"Idempotency-Key": "rr12-a"})
            assert busy.status_code in (409, 422), busy.text
        app = None
        # Studio stopped (the app above held no launcher lock), settlement offline. The formal record as
        # Studio's own start-up reconciliation left it must stay byte-identical.
        formal_before = json.dumps(Store(data).get("run", "run-formal"), sort_keys=True)
        plan = json.loads(offline("--dx-settle-dead-dev-runs", "plan", data=data).stdout)
        result = offline("--dx-settle-dead-dev-runs", "apply", "--dx-settle-fingerprint", plan["fingerprint"],
                         data=data)
        assert result.returncode == 0, result.stderr
        applied = json.loads(result.stdout)
        assert list(schema("settleResult").iter_errors(applied)) == []
        assert {item["runId"]: item["outcome"] for item in applied["runs"]} == {"run-dead": "settled",
                                                                               "run-live": "skipped"}
        store = Store(data)
        dead = store.get("run", "run-dead")
        assert (dead["state"], dead["cleanup"], dead["reason"], dead["stateVersion"]) == \
            ("failed", "unknown", "DX_OWNER_GONE_SETTLED", 5)
        assert store.get("operation", "op-dead")["status"] == "failed"
        assert json.dumps(store.get("run", "run-formal"), sort_keys=True) == formal_before
        app = create_app(data, allowed_hosts=["testserver"], bootstrap_token="tok2")
        with TestClient(app, base_url="http://testserver") as client:
            client.headers["Origin"] = "http://testserver"
            client.headers["X-CSRF-Token"] = client.post("/api/v1/session", json={"bootstrapToken": "tok2"}).json()[
                "csrfToken"]
            project = client.get("/api/v1/projects").json()["items"][0]
            ready = client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                                json={"revision": project["revision"]}).json()
            started = client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"],
                                                       "preflightId": ready["preflightId"]},
                                  headers={"Idempotency-Key": "rr12-b"})
            assert started.status_code == 202, started.text
            run_id = started.json()["runId"]
            end = time.monotonic() + 60
            while time.monotonic() < end:
                run = client.get(f"/api/v1/runs/{run_id}").json()
                if run["state"] == "running":
                    client.post(f"/api/v1/runs/{run_id}/commands",
                                json={"kind": "stop", "expectedStateVersion": run["stateVersion"]},
                                headers={"Idempotency-Key": "rr12-stop-" + str(run["stateVersion"])})
                if run["state"] in ("stopped", "failed"):
                    break
                time.sleep(0.1)
    finally:
        helper.kill()
        helper.wait()


def test_rr13_settlement_refusals(tmp_path):
    launched = N.Launcher(tmp_path / "l1").wait_up()
    result = offline("--dx-settle-dead-dev-runs", "plan", data=launched.data)
    assert result.returncode == 4
    assert "DX_ROOT_IN_USE: stop Studio before running DX maintenance." in result.stderr
    launched.stop()
    data, helper = settlement_fixture(tmp_path / "fixture")
    try:
        result = offline("--dx-settle-dead-dev-runs", "apply", "--dx-settle-fingerprint", "sha256:" + "0" * 64,
                         data=data)
        assert result.returncode == 3 and "DX_SETTLE_PLAN_STALE" in result.stderr + result.stdout
    finally:
        helper.kill()
        helper.wait()


# -- successor r1 (review round 1, DX-T006) ---------------------------------------------------------------

def test_r1_x6_09_unreadable_pruned_history_refuses_the_apply_and_is_kept(tmp_path):
    data = tmp_path / "data"
    names = five_roots(data)
    keep = policy(tmp_path, 1)
    plan = json.loads(offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(keep), data=data).stdout)
    history = data / "dx" / "pruned-roots.json"
    history.parent.mkdir(mode=0o700, exist_ok=True)
    history.write_text('{"schemaVersion": "xverse.dx-pruned-roots/1.0", "entries": [')
    history.chmod(0o600)
    before = history.read_bytes()
    result = offline("--dx-prune-runtime-roots", "apply", "--dx-policy", str(keep), "--dx-prune-fingerprint",
                     plan["fingerprint"], data=data)
    assert result.returncode == 4, result.stderr
    assert "DX_PRUNE_FAILED: dx/pruned-roots.json is unreadable" in result.stderr
    assert "Traceback" not in result.stderr and history.read_bytes() == before
    assert all(data.joinpath(*PARENT, name).is_dir() for name in names)


def test_r1_x6_09_symlinked_leftover_and_unreadable_store_exit_4_without_traceback(tmp_path):
    data = tmp_path / "data"
    names = five_roots(data)
    keep = policy(tmp_path, 1)
    target = tmp_path / "outside"
    target.mkdir()
    (target / "keep.txt").write_text("not removed")
    os.symlink(target, data.joinpath(*PARENT, names[0] + ".pruning-0123456789abcdef"))
    plan = json.loads(offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(keep), data=data).stdout)
    result = offline("--dx-prune-runtime-roots", "apply", "--dx-policy", str(keep), "--dx-prune-fingerprint",
                     plan["fingerprint"], data=data)
    assert result.returncode == 0, result.stderr
    assert (target / "keep.txt").read_text() == "not removed"  # the leftover link was unlinked, not followed
    (data / "studio.sqlite").write_bytes(b"not a database" * 100)
    for name in ("studio.sqlite-wal", "studio.sqlite-shm"):
        (data / name).unlink(missing_ok=True)
    result = offline("--dx-settle-dead-dev-runs", "plan", data=data)
    assert result.returncode == 4 and "Traceback" not in result.stderr, result.stderr
    assert "DX_SETTLE_FAILED:" in result.stderr


def test_r1_x6_06_reclaim_refuses_a_lock_file_replaced_before_flock(tmp_path, monkeypatch):
    from xverse_studio_dx.provider import sandbox
    from xverse_studio_dx.provider.session import RunFailure

    import shutil
    import tempfile

    base = Path(tempfile.mkdtemp(prefix="xdx-", dir="/tmp"))  # short: the socket path must fit 107 bytes
    key = "w-" + secrets.token_hex(8)
    directory, fd = sandbox.prepare_socket_directory(base, key)
    os.close(fd)  # a previous, ended session left the directory and its lock
    real = sandbox.fcntl.flock

    def replace_then_lock(descriptor, operation):
        lock = directory / sandbox.LOCK_NAME
        lock.unlink()
        lock.write_bytes(b"")
        lock.chmod(0o600)
        return real(descriptor, operation)

    monkeypatch.setattr(sandbox.fcntl, "flock", replace_then_lock)
    try:
        with pytest.raises(RunFailure) as info:
            sandbox.prepare_socket_directory(base, key)
        assert (info.value.code, info.value.reason) == ("RTL_DEV_SESSION_PATH_BUSY", "SESSION_PATH_REPLACED")
    finally:
        shutil.rmtree(base)


def test_r1_x6_07_staging_check_resolves_symlinks(tmp_path):
    from xverse_studio_dx.provider import sandbox
    from xverse_studio_dx.provider.session import RunFailure

    hidden = Path("/tmp") / ("xverse-dx-review-" + secrets.token_hex(6))
    hidden.mkdir(mode=0o700)
    try:
        link = tmp_path / "data-link"
        os.symlink(hidden, link)
        with pytest.raises(RunFailure) as info:
            sandbox.check_run_directory(link / "runs" / "run-1", None)
        assert (info.value.code, info.value.reason) == ("RTL_DEV_SANDBOX_UNAVAILABLE", "STAGING_HIDDEN_BY_SANDBOX")
        sandbox.check_run_directory(tmp_path / "runs" / "run-1", None)  # a real path outside /tmp passes
    finally:
        hidden.rmdir()


def test_r1_x6_10_integrity_requires_equal_artifact_sets_and_fixed_member_names(tmp_path, monkeypatch):
    import types

    from xverse_studio_dx.provider import evidence

    assert evidence._read_member(tmp_path, {"path": "../etc/passwd"}, 10) is None
    run = {"runId": "run-1"}

    def reader(manifest_names, finalized_names):
        records = [{"extensions": {evidence.NAMESPACE: {"runId": "run-1", "stage": "run-finalized", "data": {
            "cleanup": "released", "reasonCodes": [],
            "artifacts": [{"name": name, "sha256": "sha256:0"} for name in finalized_names]}}}}]
        return types.SimpleNamespace(manifest={"runId": "run-1", "artifacts": [
            {"path": name, "bytes": 0, "sha256": "0"} for name in manifest_names]}, diagnostics=[],
            records=lambda: records)

    import xverse.argus

    for manifest_names, finalized_names in ((["dx-provenance.json"], ["dx-provenance.json", "dx-observation.json"]),
                                            (["dx-provenance.json", "extra.bin"], ["dx-provenance.json"])):
        monkeypatch.setattr(xverse.argus.EvidenceStore, "read_run",
                            staticmethod(lambda _root, limits=None, m=manifest_names, f=finalized_names: reader(m, f)))
        facts = evidence._evidence_facts(tmp_path, run, evidence.RetainedDevEvidence(root_available=True))
        assert facts.integrity == "invalid", (manifest_names, finalized_names)


# -- successor r2 (DX-T005 review round 1, section C) --------------------------------------------------

def test_r2_x6r2_02_failed_history_write_reports_the_removals(tmp_path):
    data = tmp_path / "data"
    names = five_roots(data)
    keep = policy(tmp_path, 1)
    plan = json.loads(offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(keep), data=data).stdout)
    history_dir = data / "dx"
    history_dir.mkdir(mode=0o700, exist_ok=True)
    history_dir.chmod(0o500)  # the history cannot be written (e.g. a full disk)
    try:
        result = offline("--dx-prune-runtime-roots", "apply", "--dx-policy", str(keep), "--dx-prune-fingerprint",
                         plan["fingerprint"], data=data)
    finally:
        history_dir.chmod(0o700)
    assert result.returncode == 4, result.stderr
    applied = json.loads(result.stdout)
    assert list(schema("pruneResult").iter_errors(applied)) == []
    assert {item["name"] for item in applied["roots"] if item["outcome"] == "removed"} == {names[0], names[1]}
    assert "DX_PRUNE_FAILED: the roots listed as removed on stdout were removed" in result.stderr
    assert "Traceback" not in result.stderr
