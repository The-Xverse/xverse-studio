"""STV-T007: retention and private backup/restore of the provider-owned hardware evidence roots.

Platform 024 design section 9 (bounds, "the new collections/files must be included in backup/restore and
protected while a run owns them", no deletion or rotation that bypasses the 128-claim cap) and section 13
(backup/restore/retention inventories include the new owned roots). Acceptance links: RV-AC17
(backup/restore clause), RV-AC18 (historical readback), RV-AC09 (claims are never rotated away).

Evidence classes:
- FRESH NATIVE: one actual VCD run of the enrolled `m2r1-vcd` reference through the real launcher.
- RETAINED NATIVE COPY: independent copies of that stopped data root used for retention, backup and
  restore; SYNTHETIC edits (claim record, comparison record, links) are stated per test.
"""

from __future__ import annotations

from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

import pytest
from fastapi.testclient import TestClient

from xverse_studio.api.app import create_app
from xverse_studio.blueprints import rtl_cosim
from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.host.recovery import RecoveryError, backup_full, restore_full, verify_backup
from xverse_studio.providers.renode_verilator import evidence
from xverse_studio.storage.core import Store, canonical, digest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hardware_artifacts import (  # noqa: E402  (shared real-launcher helpers of STV-T007)
    ARTIFACT_ROUTE,
    RESULT_ROUTE,
    RENODE,
    TRACE_BUNDLE,
    TRACE_TRUST,
    applied_project,
    artifact_ids,
    preflight,
    serving,
    start,
    terminal,
    wait_run,
)

pytestmark = pytest.mark.skipif(not (RENODE.is_dir() and TRACE_BUNDLE.is_dir() and TRACE_TRUST.is_file()),
                                reason="Requires the RV-T005 trace-capable qualified bundle and Renode root (env.sh).")
LEDGER = Path("platform-runtime", "renode.verilator", "owner-claims.json")


def tree(root):
    """Relative path -> SHA-256 of every regular file under `root` (test-side ground truth)."""
    root = Path(root)
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink()}


@pytest.fixture(scope="module")
def native(tmp_path_factory):
    """FRESH NATIVE: one completed VCD run; the stopped data root is then only copied, never edited."""
    tmp = tmp_path_factory.mktemp("stv-t007-retention")
    with pytest.MonkeyPatch.context() as patch:
        def body(app, client):
            binding = app.state.studio.runs.installed_providers["renode.verilator"]
            build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
            ready = preflight(client, applied_project(client, build, "poll-and-irq", rtl_cosim.TRACE_VCD))
            assert ready["status"] == "ready", ready["diagnostics"]
            accepted = start(client, ready, "stv-t007-retention")
            final = wait_run(client, accepted["runId"], terminal)
            assert final["state"] == "stopped" and final["cleanup"] == "complete", final
            result = client.get(RESULT_ROUTE.format(accepted["runId"])).json()
            trace = client.get(ARTIFACT_ROUTE.format(accepted["runId"], result["trace"]["artifactId"])).content
            # A second, unrelated completed run (trace off) for the no-over-blocking retention case.
            other = preflight(client, applied_project(client, build, "poll-and-irq", rtl_cosim.TRACE_NONE))
            assert other["status"] == "ready", other["diagnostics"]
            second = start(client, other, "stv-t007-retention-other")
            assert wait_run(client, second["runId"], terminal)["state"] == "stopped"
            return {"runId": accepted["runId"], "result": result, "trace": trace, "otherRunId": second["runId"]}

        out = serving(tmp, patch, TRACE_BUNDLE, TRACE_TRUST, body, data_name="data")
    out["data"] = tmp / "data"
    assert out["result"]["trace"]["status"] == "partial"
    return out


def copied(native, tmp_path, name="copy"):
    target = tmp_path / name
    shutil.copytree(native["data"], target, symlinks=True)
    return target


def readback(data):
    stack = ExitStack()
    prepared = stack.enter_context(prepare_root(data))
    stack.enter_context(own_root(prepared))
    app = create_app(data, allowed_hosts=["testserver"], bootstrap_token="test-bootstrap", installed_providers=None)
    client = TestClient(app, base_url="http://testserver")
    client.headers["Origin"] = "http://testserver"
    client.__enter__()
    response = client.post("/api/v1/session", json={"bootstrapToken": "test-bootstrap"})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
    stack.callback(client.__exit__, None, None, None)
    return stack, client, app


def plan(client, run_id):
    response = client.post("/api/v1/retention/plans", json={"runIds": [run_id], "rule": "explicit"})
    assert response.status_code == 200, response.text
    return response.json()


def apply(client, value, key="retain-1"):
    return client.post("/api/v1/retention/plans/" + value["planId"] + "/apply",
                       json={"fingerprint": value["fingerprint"]}, headers={"Idempotency-Key": key})


def hardware_roots(data, run_id):
    return evidence.hardware_root(data, run_id), evidence.lifecycle_root(data, run_id)


def write_ledger(data, claims):
    path = Path(data) / LEDGER
    path.write_bytes(canonical({"schemaVersion": "xverse.rtl-owner-claims/1.0", "providerId": "renode.verilator",
                                "claims": claims}).encode())


# =====================================================================================
# Retention: proved, fingerprinted and preserved provider evidence
# =====================================================================================

def test_run_retention_removes_only_owned_run_files_and_preserves_hardware_sources(native, tmp_path):
    """RETAINED NATIVE COPY: explicit retention keeps both public Argus roots and their readback."""
    data = copied(native, tmp_path)
    run_id = native["runId"]
    hardware, lifecycle = hardware_roots(data, run_id)
    before = {"hardware": tree(hardware), "lifecycle": tree(lifecycle), "ledger": (data / LEDGER).read_bytes()}
    stack, client, _app = readback(data)
    with stack:
        value = plan(client, run_id)
        assert value["protected"] == [] and value["removals"] == [
            {"runId": run_id, "scope": "owned_run_files", "snapshotProtected": True}]
        proofs = value["filesystem"]
        for key, root in (("hardware:", hardware), ("hardware-lifecycle:", lifecycle)):
            proof = proofs[key + run_id]
            assert proof["exists"] is True and proof["blockedReasons"] == []
            assert proof["byteCount"] == sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
        assert proofs["hardware:" + run_id]["byteCount"] >= len(native["trace"])
        response = apply(client, value)
        assert response.status_code == 202, response.text
        outcome = response.json()
        assert outcome["operationStatus"] == "completed" and outcome["outcomes"] == [
            {"runId": run_id, "status": "removed", "snapshotPreserved": True, "providerEvidencePreserved": True}]
        assert not (data / "runs" / run_id).exists()
        # Historical readback after retention: same typed result and the same original waveform.
        result = client.get(RESULT_ROUTE.format(run_id))
        assert result.status_code == 200 and result.json() == native["result"]
        download = client.get(ARTIFACT_ROUTE.format(run_id, native["result"]["trace"]["artifactId"]))
        assert download.status_code == 200 and download.content == native["trace"]
    assert {"hardware": tree(hardware), "lifecycle": tree(lifecycle),
            "ledger": (data / LEDGER).read_bytes()} == before


def test_changed_hardware_evidence_after_planning_makes_the_plan_stale(native, tmp_path):
    """RETAINED NATIVE COPY with a SYNTHETIC edit of retained trace status between plan and apply."""
    data = copied(native, tmp_path)
    run_id = native["runId"]
    hardware, _lifecycle = hardware_roots(data, run_id)
    stack, client, _app = readback(data)
    with stack:
        value = plan(client, run_id)
        status = hardware / "trace-status.json"
        status.chmod(0o600)
        status.write_bytes(status.read_bytes() + b" ")
        response = apply(client, value)
        assert response.status_code >= 400 and response.json()["code"] == "RETENTION_PLAN_STALE", response.text
    assert (data / "runs" / run_id).exists()


@pytest.mark.parametrize("ledger,reason", [
    ("unresolved", "PROVIDER_CLAIM_UNRESOLVED"), ("attempted", "PROVIDER_CLAIM_UNRESOLVED"),
    ("malformed", "PROVIDER_CLAIM_UNRESOLVED"), ("symlink", "PROVIDER_CLAIM_UNRESOLVED"),
    ("duplicate", "PROVIDER_CLAIM_UNRESOLVED"), ("duplicate-key", "PROVIDER_CLAIM_UNRESOLVED"),
])
def test_unresolved_or_unprovable_provider_claim_protects_the_run(native, tmp_path, ledger, reason):
    """RETAINED NATIVE COPY with a SYNTHETIC provider claim record: never removed while a run owns it."""
    data = copied(native, tmp_path)
    run_id = native["runId"]
    path = data / LEDGER
    if ledger == "malformed":
        path.write_bytes(b'{"claims": "everything is fine"}')
    elif ledger == "duplicate":  # T7-07: rejected by the owner's strict parser although all "released"
        write_ledger(data, [{"runId": run_id, "status": "released"}] * 2)
    elif ledger == "duplicate-key":
        path.write_bytes(b'{"schemaVersion":"xverse.rtl-owner-claims/1.0","providerId":"renode.verilator",'
                         b'"claims":[{"runId":"' + run_id.encode() + b'","status":"released"}],"claims":[]}')
    elif ledger == "symlink":
        real = data / "elsewhere.json"
        real.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(real)
    else:
        write_ledger(data, [{"runId": run_id, "status": ledger}])
    stack, client, _app = readback(data)
    with stack:
        value = plan(client, run_id)
    assert value["removals"] == [] and value["protected"][0]["runId"] == run_id
    assert reason in value["protected"][0]["reasons"]


def test_real_stored_hardware_comparison_of_the_run_protects_it(native, tmp_path):
    """T7-03, RETAINED NATIVE COPY: a comparison created by the real STV-T008 import and comparison
    service (SYNTHETIC normalized external report) names the run at record.sources.native.runId and
    record.request.runId. It protects that run; a retention selection of another, unrelated hardware run
    is not blocked by it (T7R2-06) and still removes that run's owned files."""
    from test_hardware_comparison import COMPARISONS, FIELDS, IMPORTS, PHASES, external

    data = copied(native, tmp_path)
    run_id = native["runId"]
    stack, client, app = readback(data)
    with stack:
        result = client.get(RESULT_ROUTE.format(run_id)).json()
        imported = client.post(IMPORTS, json=external(result), headers={"Idempotency-Key": "t7-03-import"})
        assert imported.status_code == 201, imported.text
        created = client.post(COMPARISONS, headers={"Idempotency-Key": "t7-03-compare"},
                              json={"runId": run_id, "bundleId": imported.json()["record"]["bundleId"],
                                    "fields": FIELDS,
                                    "mappings": [{"runCaseId": "poll-and-irq", "externalCaseId": "poll-and-irq",
                                                  "phase": phase} for phase in PHASES]})
        assert created.status_code == 201, created.text
        record = app.state.studio.runs.store.get("hardwareComparison", created.json()["record"]["comparisonId"])
        assert record["record"]["sources"]["native"]["runId"] == record["record"]["request"]["runId"] == run_id
        assert "runId" not in record["record"]  # the contract record has no top-level run ID
        value = plan(client, run_id)
        assert value["removals"] == []
        assert value["protected"][0]["reasons"] == ["HARDWARE_COMPARISON_DEPENDS_ON_RUN"]
        assert apply(client, value).json()["outcomes"] == []
        assert (data / "runs" / run_id).exists()
        other = native["otherRunId"]
        unrelated = plan(client, other)
        assert unrelated["protected"] == [] and unrelated["removals"] == [
            {"runId": other, "scope": "owned_run_files", "snapshotProtected": True}]
        applied = apply(client, unrelated, key="t7r2-06-unrelated").json()
        assert applied["outcomes"] == [{"runId": other, "status": "removed", "snapshotPreserved": True,
                                        "providerEvidencePreserved": True}]
        assert not (data / "runs" / other).exists() and (data / "runs" / run_id).exists()


@pytest.mark.parametrize("wrapper", [
    {"schemaVersion": "xverse.hardware-comparison-storage/9.9", "record": {}},
    {"schemaVersion": "xverse.hardware-comparison-storage/1.0", "recordDigest": "sha256:" + "0" * 64,
     "record": {"schemaVersion": "xverse.hardware-comparison/1.0", "request": {"runId": "run-a"},
                "sources": {"native": {"runId": "run-b"}}}},
    {"schemaVersion": "xverse.hardware-comparison-storage/1.0", "record": "not an object"},
])
def test_unreadable_or_inconsistent_comparison_record_fails_closed(native, tmp_path, wrapper):
    """T7-03, SYNTHETIC stored wrappers (unsupported version, disagreeing run IDs, malformed record):
    a record that cannot prove which run it pins protects the selected hardware run."""
    data = copied(native, tmp_path)
    stack, client, app = readback(data)
    with stack:
        app.state.studio.runs.store.put("hardwareComparison", "hwcmp-synthetic-unreadable", wrapper)
        value = plan(client, native["runId"])
    assert value["removals"] == [] and value["protected"][0]["reasons"] == ["HARDWARE_COMPARISON_UNRESOLVED"]


def test_linked_hardware_root_is_unsafe_and_protects_the_run(native, tmp_path):
    """RETAINED NATIVE COPY with the hardware root SYNTHETICALLY replaced by a symbolic link."""
    data = copied(native, tmp_path)
    run_id = native["runId"]
    hardware, _lifecycle = hardware_roots(data, run_id)
    moved = data / "moved-hardware"
    hardware.rename(moved)
    hardware.symlink_to(moved, target_is_directory=True)
    stack, client, _app = readback(data)
    with stack:
        value = plan(client, run_id)
    assert value["removals"] == [] and "HARDWARE_EVIDENCE_UNSAFE" in value["protected"][0]["reasons"]
    assert value["filesystem"]["hardware:" + run_id]["blockedReasons"]  # the link is never followed


# =====================================================================================
# Private backup / restore
# =====================================================================================

def test_backup_and_restore_carry_every_hardware_record_and_stay_readable(native, tmp_path):
    """RETAINED NATIVE COPY: full private backup, verification and restore into a new root."""
    data = copied(native, tmp_path)
    run_id = native["runId"]
    saved, restored = tmp_path / "backup", tmp_path / "restored"
    result = backup_full(data, saved)
    assert result["integrity"] == "valid"
    manifest = json.loads((saved / "manifest.json").read_bytes())
    names = {entry["path"] for entry in manifest["files"]}
    hardware, lifecycle = hardware_roots(data, run_id)
    expected = {str(p.relative_to(data)) for root in (hardware, lifecycle) for p in root.rglob("*") if p.is_file()}
    assert {"hardware.argus/trace.vcd", "hardware.argus/trace-status.json"} <= {
        "hardware.argus/" + p.name for p in hardware.iterdir()}
    assert expected <= names and str(LEDGER) in names
    assert f"platform-runtime/renode.verilator/service/{run_id}.claim.json" in names
    assert verify_backup(saved)["integrity"] == "valid"
    restore_full(saved, restored)
    for root in (hardware, lifecycle):
        relative = root.relative_to(data)
        assert tree(restored / relative) == tree(root)
    assert (restored / LEDGER).read_bytes() == (data / LEDGER).read_bytes()
    stack, client, _app = readback(restored)
    with stack:
        response = client.get(RESULT_ROUTE.format(run_id))
        assert response.status_code == 200 and response.json() == native["result"]
        download = client.get(ARTIFACT_ROUTE.format(run_id, native["result"]["trace"]["artifactId"]))
        assert download.status_code == 200 and download.content == native["trace"]
        ids = artifact_ids(restored, run_id)
        assert client.get(ARTIFACT_ROUTE.format(run_id, ids["trace-status"])).content == (
            hardware / "trace-status.json").read_bytes()


@pytest.mark.parametrize("ledger", ["attempted", "unresolved", "malformed", "duplicate"])
def test_backup_refuses_a_root_with_an_unreleased_provider_claim(native, tmp_path, ledger):
    """RETAINED NATIVE COPY with a SYNTHETIC claim record: the fence is not dropped by a backup."""
    data = copied(native, tmp_path)
    if ledger == "malformed":
        (data / LEDGER).write_bytes(b"not json")
    elif ledger == "duplicate":  # T7-07: the owner's own parser rejects it, so it is not settled
        write_ledger(data, [{"runId": native["runId"], "status": "released"}] * 2)
    else:
        write_ledger(data, [{"runId": native["runId"], "status": ledger}])
    with pytest.raises(RecoveryError) as error:
        backup_full(data, tmp_path / "backup")
    assert str(error.value) == "RECOVERY_EXECUTION_UNSETTLED"
    assert not (tmp_path / "backup").exists()


def test_restore_refuses_a_consistent_backup_naming_an_unreleased_claim(native, tmp_path):
    """SYNTHETIC: a backup rewritten consistently (entry and files digests) to hold an attempted claim."""
    data = copied(native, tmp_path)
    saved = tmp_path / "backup"
    backup_full(data, saved)
    manifest = json.loads((saved / "manifest.json").read_bytes())
    ledger = saved / "files" / LEDGER
    ledger.chmod(0o600)
    forged = canonical({"schemaVersion": "xverse.rtl-owner-claims/1.0", "providerId": "renode.verilator",
                        "claims": [{"runId": native["runId"], "status": "attempted"}]}).encode()
    ledger.write_bytes(forged)
    for entry in manifest["files"]:
        if entry["path"] == str(LEDGER):
            entry.update(size=len(forged), digest="sha256:" + hashlib.sha256(forged).hexdigest())
    manifest["filesDigest"] = digest(manifest["files"])
    (saved / "manifest.json").chmod(0o600)
    (saved / "manifest.json").write_bytes(canonical(manifest).encode())
    with pytest.raises(RecoveryError) as error:
        verify_backup(saved)
    assert str(error.value) == "RECOVERY_EXECUTION_UNSETTLED"
    with pytest.raises(RecoveryError) as error:
        restore_full(saved, tmp_path / "restored")
    assert str(error.value) == "RECOVERY_EXECUTION_UNSETTLED"
    assert not (tmp_path / "restored" / "studio.sqlite").exists() or (tmp_path / "restored" /
                                                                       ".recovery-incomplete").exists()


def test_restored_root_keeps_claims_and_the_owner_fence(native, tmp_path, monkeypatch):
    """RETAINED NATIVE COPY restored, then the real launcher re-enrolls: prior claims still fence new runs.

    Restore never retires, deletes or rotates claims, so capacity is not restored and a new run stays
    refused until explicit host maintenance retires the restored claim through the public SDK.
    """
    data = copied(native, tmp_path)
    saved, restored = tmp_path / "backup", tmp_path / "restored"
    backup_full(data, saved)
    restore_full(saved, restored)

    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        ready = preflight(client, applied_project(client, build, "poll-and-irq", rtl_cosim.TRACE_VCD))
        historical = client.get(RESULT_ROUTE.format(native["runId"]))
        return ready, historical.status_code, historical.json()

    ready, status, historical = serving(tmp_path, monkeypatch, TRACE_BUNDLE, TRACE_TRUST, body, data_name="restored")
    assert ready["status"] != "ready"
    assert ready["readiness"]["ownership"]["status"] == "blocked"
    assert any(d.get("code") == "RTL_OWNER_RECOVERY_REQUIRED" for d in ready["diagnostics"]), ready["diagnostics"]
    assert status == 200 and historical == native["result"]
    assert json.loads((restored / LEDGER).read_bytes())["claims"] == [
        {"runId": native["runId"], "status": "released"}, {"runId": native["otherRunId"], "status": "released"}]
