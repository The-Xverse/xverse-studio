"""DX-T006 EV-01..EV-06: dev Argus sources, retained files and the projection across launches.

contracts/evidence-dev.md sections 1-4. Real `kind=run` sessions through HTTP on real launchers.
"""

from __future__ import annotations

import json
import shutil
import signal
import socket
import stat
import subprocess
import time

import pytest
from jsonschema import Draft202012Validator

import dx_native as N
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)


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


def projection_validator():
    return Draft202012Validator(json.loads((N.env_path("DX_PLATFORM_CONTRACTS") /
                                            "debug-readiness.schema.json").read_text()))


def source_dir(launched, run):
    return launched.data / "platform-runtime/renode.verilator.dev" / run["dxRuntimeRootName"] / (
        run["runId"] + ".dx.argus")


def run_once(launched, fw, name="firmware-v1"):
    run_id, _p = launched.session(fw[name], N.RUN)
    final = launched.wait_terminal(run_id, timeout=90)
    assert final["stopReason"] == "run-completed", final
    return run_id, final


def test_ev01_dev_source_finalized_with_observation_and_provenance(tmp_path, fw):
    launched = N.Launcher(tmp_path / "l1").wait_up()
    run_id, final = run_once(launched, fw)
    assert final["evidence"] == {"sourceId": final["evidence"]["sourceId"], "status": "complete",
                                 "integrity": "valid"}
    assert final["evidence"]["sourceId"].startswith("dx-")
    assert list(projection_validator().iter_errors(final)) == []
    source = source_dir(launched, launched.run(run_id))
    names = {path.name for path in source.iterdir()}
    assert {"dx-observation.json", "dx-provenance.json", "dx-session-log.txt"} <= names
    observation = json.loads((source / "dx-observation.json").read_bytes())
    assert observation["schemaVersion"] == "xverse.dx-observation/1.0" and observation["phase"] == "after-run"
    provenance = json.loads((source / "dx-provenance.json").read_bytes())
    assert provenance["schemaVersion"] == "xverse.dx-provenance/1.0" and provenance["runId"] == run_id
    assert provenance["firmware"]["sha256"] == final["firmware"]["sha256"]
    assert provenance["sessionLogDigest"] == N.H((source / "dx-session-log.txt").read_bytes())
    assert provenance["debuggerCommandStream"] == "not-captured" and provenance["sessionKind"] == "run"
    text = (source / "dx-provenance.json").read_text()
    for forbidden in (str(launched.data), str(N.env_path("RENODE_ROOT")), str(N.env_path("DX_HDK")),
                      launched.cookie):
        assert forbidden not in text
    assert stat.S_IMODE((source / "dx-observation.json").stat().st_mode) == 0o400
    staging = launched.data / "platform-runtime/renode.verilator.dev" / final["runtimeRootName"] / "staging"
    assert list(staging.iterdir()) == []  # staging emptied at cleanup
    launched.stop()


def test_ev02_projection_after_restart_without_dev_options_and_moved_inputs(tmp_path, fw):
    # A real copy (never hard links: they would change the pinned Renode root's link counts).
    renode = tmp_path / "renode-copy"
    subprocess.run(["cp", "-a", str(N.env_path("RENODE_ROOT")), str(renode)], check=True, timeout=300)
    hdk = tmp_path / "hdk-copy"
    shutil.copytree(N.env_path("DX_HDK"), hdk)
    policy = N.write_policy(tmp_path / "policy.json")
    launched = N.Launcher(tmp_path / "l1", policy=policy, dev=False,
                          extra=["--dx-renode-root", str(renode), "--dx-hdk", str(hdk), "--dx-hdk-trust",
                                 str(N.env_path("DX_HDK_TRUST")), "--dx-policy", str(policy)]).wait_up()
    run_id, before = run_once(launched, fw)
    launched.stop()
    renode.rename(tmp_path / "renode-moved")
    hdk.rename(tmp_path / "hdk-moved")
    try:
        plain = N.Launcher(tmp_path / "l2", data=launched.data, dev=False).wait_up()
        after = plain.projection(run_id)
        assert plain.status()["available"] is False
        for key in ("firmware", "hdk", "observation", "stopReason", "cleanup", "evidence", "runtimeRootName",
                    "ownerGeneration", "reasonCodes"):
            assert after[key] == before[key], key
        assert after["evidence"]["integrity"] == "valid"
        plain.stop()
    finally:
        shutil.rmtree(tmp_path / "renode-moved", ignore_errors=True)


def test_ev03_tampered_observation_is_integrity_invalid(tmp_path, fw):
    launched = N.Launcher(tmp_path / "l1").wait_up()
    run_id, _final = run_once(launched, fw)
    target = source_dir(launched, launched.run(run_id)) / "dx-observation.json"
    target.chmod(0o600)
    value = json.loads(target.read_bytes())
    value["words"]["verdictWord"] = 0
    target.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")))
    after = launched.projection(run_id)
    assert after["observation"]["status"] == "integrity-invalid" and after["observation"]["words"] is None
    assert after["evidence"]["integrity"] == "invalid" and "DX_EVIDENCE_INVALID" in after["reasonCodes"]
    launched.stop()


def test_ev04_hardware_result_of_a_dev_run_is_404(tmp_path, fw):
    launched = N.Launcher(tmp_path / "l1").wait_up()
    run_id, _final = run_once(launched, fw)
    code, _value = launched.get(f"/api/v1/runs/{run_id}/hardware-result")
    assert code == 404
    launched.stop()


def test_ev05_event_stream_disconnect_and_resync(tmp_path, fw):
    launched = N.Launcher(tmp_path / "l1").wait_up()
    run_id, _p = launched.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    launched.wait_ready(run_id)
    runs_before = launched.get("/api/v1/runs")[1]

    def read_stream(last=None):
        stream = socket.create_connection(("127.0.0.1", launched.port), timeout=10)
        headers = (f"GET /api/v1/runs/{run_id}/events?streamVersion=1.1 HTTP/1.1\r\n"
                   f"Host: 127.0.0.1:{launched.port}\r\nCookie: studio_session={launched.cookie}\r\n"
                   "Accept: text/event-stream\r\n" + (f"Last-Event-ID: {last}\r\n" if last else "") + "\r\n")
        stream.sendall(headers.encode())
        data = b""
        end = time.monotonic() + 3
        stream.settimeout(0.5)
        while time.monotonic() < end:
            try:
                chunk = stream.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                break
            data += chunk
        stream.close()
        return data

    first = read_stream()
    assert first.startswith(b"HTTP/1.1 200") and run_id.encode() in first
    ids = [line.split(b":", 1)[1].strip().decode() for line in first.split(b"\n") if line.startswith(b"id:")]
    second = read_stream(ids[-1] if ids else None)
    assert second.startswith(b"HTTP/1.1 200")
    runs_after = launched.get("/api/v1/runs")[1]
    assert len(runs_after["items"]) == len(runs_before["items"])
    assert launched.projection(run_id)["runId"] == run_id
    launched.command(run_id, "stop")
    launched.wait_terminal(run_id)
    launched.stop()


def test_ev06_previous_launch_run_projects_from_its_own_root(tmp_path, fw):
    first = N.Launcher(tmp_path / "l1").wait_up()
    run_id, before = run_once(first, fw)
    root_one = before["runtimeRootName"]
    first.stop()
    second = N.Launcher(tmp_path / "l2", data=first.data, policy=first.policy).wait_up()
    assert second.status()["runtimeRoot"]["name"] != root_one
    after = second.projection(run_id)
    assert after["runtimeRootName"] == root_one and after["evidence"]["integrity"] == "valid"
    assert after["observation"] == before["observation"]
    second.stop()
