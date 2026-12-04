"""DX-T006 OW-01..OW-04: the per-launch dev owner, its claim ledger, fence and SDK code mapping.

The dev binding is enrolled in-process exactly as the launcher does (`install_from_launcher` on a data root)
and driven through Studio's HTTP routes with `TestClient`; ledger fixtures use the owner's own ledger API.
"""

from __future__ import annotations

import json
import os
import secrets

import pytest
from fastapi.testclient import TestClient

import dx_native as N
from xverse_studio.api.app import create_app
from xverse_studio.storage.core import Problem
from xverse_studio_dx.api import DxContext, install_dx
from xverse_studio_dx.provider import PROVIDER_ID, install_from_launcher
from xverse_studio_dx.provider import owner as owner_module
from xverse_studio_dx.provider import session as session_module
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

PORT = 8765
ORIGIN = f"http://127.0.0.1:{PORT}"


def enroll(tmp_path, data):
    return install_from_launcher(data, renode_root=N.env_path("RENODE_ROOT"), hdk_root=N.env_path("DX_HDK"),
                                 hdk_trust=N.env_path("DX_HDK_TRUST"), policy_path=N.write_policy(tmp_path / "p.json"),
                                 launcher_instance_id=secrets.token_hex(16), report=lambda _m: None)


def client_for(binding, data):
    app = create_app(data, allowed_hosts=[f"127.0.0.1:{PORT}"], bootstrap_token="tok",
                     installed_providers={PROVIDER_ID: binding})
    install_dx(app, DxContext(binding, None, False, binding.socket_base, binding.launcher_instance_id, PORT,
                              data_root=data))
    client = TestClient(app, base_url=ORIGIN)
    client.headers["Origin"] = ORIGIN
    return client


def login(client):
    client.headers["X-CSRF-Token"] = client.post("/api/v1/session", json={"bootstrapToken": "tok"}).json()["csrfToken"]


def test_ow01_128_entries_refuse_with_the_restart_remedy(tmp_path):
    binding = enroll(tmp_path, tmp_path / "data")
    owner = binding._owner_instance()
    for index in range(128):
        owner.ledger.set(f"run-{index:03d}", "released")
    assert owner.capacity() == {"runtimeRootName": binding.runtime_root.name, "used": 128, "remaining": 0,
                                "maximum": 128}
    with pytest.raises(Exception) as info:
        owner.ledger.set("run-129", "attempted")
    assert getattr(info.value, "code", None) == "RTL_DEV_RUN_ROOT_FULL"

    class Admission:
        run_id = "run-129"
        firmware_admission_id = "fwa-x"

    with pytest.raises(Problem) as refused:
        owner.prepare_task(tmp_path / "run-129", Admission())
    assert refused.value.code == "RTL_DEV_RUN_ROOT_FULL"
    assert "Restart the launcher; a new runtime root is used." in str(refused.value)


def test_ow02_unresolved_entry_fences_this_launch_and_a_relaunch_is_available(tmp_path):
    data = tmp_path / "data"
    binding = enroll(tmp_path, data)
    owner = binding._owner_instance()

    class Run:
        run_id = "run-unresolved"

    owner.release_run(Run(), released=False, claimed=True)
    assert owner.ledger.entries == {"run-unresolved": "unresolved"}
    with client_for(binding, data) as client:
        login(client)
        status = client.get("/api/v1/dx/status").json()
        assert status["ownerState"] == "fenced" and status["ownerCode"] == "RTL_DEV_OWNER_RECOVERY_REQUIRED"
    with pytest.raises(Problem) as refused:
        owner.prepare_task(tmp_path / "x", type("A", (), {"run_id": "x", "firmware_admission_id": "f"})())
    assert refused.value.code == "RTL_DEV_OWNER_RECOVERY_REQUIRED"
    binding.release_runtime_root() if owner.closed else os.close(binding.runtime_root.lock_fd)
    again = enroll(tmp_path, data)
    assert again.runtime_root.name != binding.runtime_root.name
    assert again._owner_instance().state == "available"


def test_ow03_ledger_schema_and_provider_id(tmp_path):
    binding = enroll(tmp_path, tmp_path / "data")
    owner = binding._owner_instance()
    owner.record_attempt("run-a")
    path = binding.runtime_root.ledger_path
    value = json.loads(path.read_bytes())
    assert value == {"schemaVersion": "xverse.rtl-dev-owner-claims/1.0", "providerId": "renode.verilator.dev",
                     "claims": [{"runId": "run-a", "status": "attempted"}]}
    assert path.read_bytes() == json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    for broken in ({**value, "providerId": "renode.verilator"}, {**value, "schemaVersion": "x"},
                   {**value, "claims": [{"runId": "r", "status": "other"}]}, {**value, "extra": 1}):
        path.write_text(json.dumps(broken))
        with pytest.raises(Exception) as info:
            owner_module.DevClaimLedger(tmp_path / "data", path)
        assert getattr(info.value, "code", None) == "RTL_DEV_OWNER_RECOVERY_REQUIRED"
        assert getattr(info.value, "reason", None) == "OWNER_RECORD_INVALID"


@pytest.mark.parametrize("code,expected", [
    ("MPX-RUN-LIMIT", "RTL_DEV_RUN_ROOT_FULL"), ("MPX-ACTIVE-RUN-CONFLICT", "RTL_DEV_OWNER_BUSY"),
    ("MPX-START-CONFLICT", "RTL_DEV_OWNER_BUSY"),
    ("MPX-ORIGINAL-OWNERSHIP-UNAVAILABLE", "RTL_DEV_OWNER_RECOVERY_REQUIRED"),
    ("MRX-CURRENT-INSTALLATION-MISMATCH", "RTL_DEV_OWNER_RECOVERY_REQUIRED"),
    ("MPX-RUNTIME-ROOT-CHANGED", "RTL_DEV_OWNER_RECOVERY_REQUIRED"),
    ("MPX-INSTALLATION-MISMATCH", "RTL_DEV_INSTALLATION_CHANGED"),
    ("MPX-PREPARATION-STALE", "RTL_DEV_SOURCE_CHANGED"), ("MPX-PERMIT-TIME", "RTL_DEV_SOURCE_CHANGED"),
    ("MPX-RUN-DEADLINE", "sdk-timeout"), ("MPX-RUNTIME-EXITED", "unexpected-exit"),
    ("MPX-RUNTIME-UNKNOWN", "ownership-unknown"), ("MPX-SOMETHING-NEW", "RTL_DEV_INSTALLATION_UNAVAILABLE"),
    ("MRX-OTHER", "RTL_DEV_INSTALLATION_UNAVAILABLE"),
    ("RTL_INSTALLATION_CHANGED", "RTL_DEV_INSTALLATION_CHANGED"),
    ("RTL_INSTALLATION_UNAVAILABLE", "RTL_DEV_INSTALLATION_UNAVAILABLE"),
    ("RTL_ARTIFACT_UNAVAILABLE", "RTL_DEV_STAGING_UNAVAILABLE"), ("RTL_SOURCE_CHANGED", "RTL_DEV_SOURCE_CHANGED"),
    ("RTL_ARTIFACT_MISMATCH", "RTL_DEV_SOURCE_CHANGED"), ("RTL_SOMETHING_ELSE", "RTL_DEV_INSTALLATION_UNAVAILABLE")])
def test_ow04_sdk_and_formal_code_mapping(code, expected):
    assert session_module.dev_code(code) == expected


def test_ow04_classification_of_sdk_terminal_codes():
    facts = {"cleanup": {"cpu-start": "released"}, "childState": "released", "sdkCleanup": "released",
             "startupComplete": True, "readyMarker": True, "observation": None}
    assert session_module.classify_dev("sdk-cleanup", "MPX-RUN-DEADLINE", facts)[0] == "sdk-timeout"
    assert session_module.classify_dev(None, "MPX-RUNTIME-EXITED", facts)[0] == "unexpected-exit"
    stop, codes, cleanup, state = session_module.classify_dev(None, "MPX-RUNTIME-UNKNOWN",
                                                              {**facts, "childState": "unknown"})
    assert (stop, cleanup, state) == ("ownership-unknown", "unknown", "failed") and "DX_CLEANUP_UNKNOWN" in codes


def test_attach_marker_replacement_race_is_tolerated_but_persistent_failure_is_invalid():
    """Regression of the first DX-T006 candidate: a read racing an atomic re-publication of attach.json
    (many counter changes while stepping) was taken as DX_ATTACH_INVALID. Only a marker unreadable across
    ATTACH_READ_RETRIES consecutive polls is invalid."""
    from xverse_studio.providers.renode_verilator.installation import InstallationError

    run = session_module.DevRun.__new__(session_module.DevRun)
    run.identity = {"runId": "run-a", "sessionNonce": "0" * 32}
    run.attach, run.attach_sequence, run.attach_state, run.ever_attached = None, 0, "listening", False
    run.attach_read_failures, run.marker_invalid, run.marker_invalid_reason = 0, None, None
    run._lock = __import__("threading").Lock()
    good = json.dumps({"schemaVersion": "xverse.dx-attach/1.0", "runId": "run-a", "sessionNonce": "0" * 32,
                       "sequence": 1, "state": "attached", "rejected": 0, "refusedMmio": 0,
                       "unsupported": 0}).encode()
    answers = [InstallationError("RTL_INSTALLATION_UNAVAILABLE", "MARKER_CHANGED")] * 3 + [good]
    run._marker = lambda _name, _limit: answers.pop(0)
    for _poll in range(3):
        assert run.poll_attach() == (False, None)
    changed, value = run.poll_attach()
    assert changed and value["state"] == "attached" and run.attach_read_failures == 0
    run._marker = lambda _name, _limit: InstallationError("RTL_INSTALLATION_UNAVAILABLE", "MARKER_CHANGED")
    with pytest.raises(session_module.RunFailure):
        for _poll in range(session_module.ATTACH_READ_RETRIES):
            run.poll_attach()
    assert (run.marker_invalid, run.marker_invalid_reason) == ("DX_ATTACH_INVALID", "ATTACH_UNREADABLE")


def test_r1_x6_04_ledger_write_failure_refuses_the_start_and_fences(tmp_path, monkeypatch):
    """runtime-roots.md 3 (review X6-04): a ledger write failure at `record_attempt` refuses the start with
    RTL_DEV_OWNER_RECOVERY_REQUIRED, without the 5 s stop stall, and fences this launch."""
    import hashlib
    import time

    from xverse_studio.providers.renode_verilator.installation import InstallationError

    data = tmp_path / "data"
    binding = enroll(tmp_path, data)
    owner = binding._owner_instance()

    def unwritable(_entries):
        raise InstallationError("RTL_DEV_OWNER_RECOVERY_REQUIRED", "OWNER_RECORD_WRITE_FAILED")

    elf = (N.env_path("RTL_BUNDLE") / "firmware.elf").read_bytes()
    with client_for(binding, data) as client:
        login(client)
        inbox = data / "dx/inbox" / (hashlib.sha256(elf).hexdigest() + ".elf")
        inbox.write_bytes(elf)
        inbox.chmod(0o600)
        record = client.post("/api/v1/dx/firmware-admissions", headers={"Idempotency-Key": "ow-x604"},
                             json={"sha256": N.H(elf), "sizeBytes": len(elf), "hdkId": N.HDK_ID,
                                   "hdkVersion": N.HDK_VERSION,
                                   "source": {"commit": None, "dirty": None, "dirtyDiffDigest": None}}).json()
        project = client.post("/api/v1/dx/projects", json={"name": "ow-x604", "irqConnected": True}).json()
        project = client.put(f"/api/v1/dx/projects/{project['projectId']}/inputs",
                             json={"firmwareAdmissionId": record["admissionId"], "session": N.RUN},
                             headers={"If-Match": f'"{project["revision"]}"'}).json()
        ready = client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                            json={"revision": project["revision"], "providerId": PROVIDER_ID}).json()
        assert ready["status"] == "ready", ready["diagnostics"]
        monkeypatch.setattr(owner.ledger, "_write", unwritable)
        started = time.monotonic()
        run_id = client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"],
                                                    "preflightId": ready["preflightId"]},
                             headers={"Idempotency-Key": "ow-x604-run"}).json()["runId"]
        end = time.monotonic() + 30
        run = client.get(f"/api/v1/runs/{run_id}").json()
        while run["state"] not in ("stopped", "failed") and time.monotonic() < end:
            time.sleep(0.05)
            run = client.get(f"/api/v1/runs/{run_id}").json()
        elapsed = time.monotonic() - started
        assert run["state"] == "failed" and run["reason"] == "RTL_DEV_OWNER_RECOVERY_REQUIRED", run
        assert elapsed < 4, elapsed
        assert owner.state == "fenced" and owner.code == "RTL_DEV_OWNER_RECOVERY_REQUIRED"
        value = client.get(f"/api/v1/dx/runs/{run_id}/session").json()
        assert value["stopReason"] == "startup-failed" and "RTL_DEV_OWNER_RECOVERY_REQUIRED" in value["reasonCodes"]
