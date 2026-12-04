"""STV-T009: frozen rerun of `renode.verilator` runs without replaying ownership.

Platform 024 design section 4 (RV-FR-013), section 11 (STV-T009 exit), section 12 (RV-AC18) and
contracts/runtime-and-evidence.md ("M1 has reruns_enabled=False; STV-T009 enables the existing frozen
rerun contract only after current admission/new-ID tests pass"). Studio 002 tasks.md STV-T009 "Done
means": original retained reads have no effects; fresh rerun identities and stale/missing artifact,
lost-acknowledgement and restart fences are verified through the public APIs.

Every rerun goes through the existing public route `POST /api/v1/runs/{runId}/reruns` (generic
`api/reruns.py` + `runs/frozen.py`, unchanged), which verifies the original frozen inputs against the
current enrollment and performs a full fresh preflight; the persistent owner then applies its
fresh-run policy (`owner.py`/`execution.py`). Evidence classes are explicit in each docstring:

- FRESH NATIVE: actual Studio runs of the enrolled Renode apphost with the qualified RTL bundles
  (`m2r1-none`, `m2r1-vcd`, `m0-final`) through the real launcher, existing routes, persistent owner,
  public Maestro service and both public Argus sources.
- RETAINED NATIVE COPY: a copy of such a retained data root read by a restarted backend.
- FAKE CHILD: the protocol-faithful stand-in executable of tests/integration/test_renode_verilator_
  execution.py launched through the public FixedProcessInstallation/OwnedChild. Lifecycle evidence only.
- SYNTHETIC: a stated fault injection or hand-built request/permit/handle at the owner seam.

Inputs: env.sh (RENODE_ROOT, PLATFORM_WT). Bundles default to `$PLATFORM_WT/build/rtl-verification/
bundles/{m2r1-none,m2r1-vcd,m0-final}` with their `.trust-candidate.json`; no bundle is modified and each
trust candidate is copied into the test's operator area. Only private staged copies under a test data
root are ever tampered with.
"""

from __future__ import annotations

from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from xverse_studio.api.app import create_app
from xverse_studio.blueprints import rtl_cosim
from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.providers.renode_verilator import evidence, execution
from xverse_studio.providers.renode_verilator import owner as owner_module
from xverse_studio.runs.frozen import CONTRACT as FROZEN_CONTRACT
from xverse_studio.storage.core import Problem, canonical, digest

PLATFORM = Path(os.environ.get("PLATFORM_WT") or "/nonexistent")
RENODE = Path(os.environ.get("RENODE_ROOT") or "/nonexistent")
BUNDLES = PLATFORM / "build/rtl-verification/bundles"
NONE_BUNDLE = BUNDLES / "m2r1-none"
VCD_BUNDLE = BUNDLES / "m2r1-vcd"
M0_BUNDLE = BUNDLES / "m0-final"


def _trust(bundle):
    return bundle.parent / (bundle.name + ".trust-candidate.json")


pytestmark = pytest.mark.skipif(
    not (RENODE.is_dir() and all(b.is_dir() and _trust(b).is_file() for b in (NONE_BUNDLE, VCD_BUNDLE, M0_BUNDLE))),
    reason="Requires the qualified m2r1-none, m2r1-vcd and m0-final bundles, trust candidates and Renode (env.sh).")
RESULT_ROUTE = "/api/v1/runs/{}/hardware-result"
ORACLE = {"poll-and-irq": {"verdictWord": 0x600D600D, "irqCount": 1, "mailboxResult": 0x23456789, "stage": 8,
                           "ipStatus": 2, "ipResult": 0x23456789, "pending": 0},
          "irq-disconnected": {"verdictWord": 0xBAD00008, "irqCount": 0, "mailboxResult": 1, "stage": 6,
                               "ipStatus": 2, "ipResult": 0x23456789, "pending": 1}}
NATIVE_APPHOST = execution.apphost  # the enrolled Renode apphost resolver; fake-child cases replace it


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


# -- real launcher with an explicitly selected bundle (copied from the STV-T007 pattern) ----------

def serving(tmp, monkeypatch, bundle, body, data_name="data"):
    """Run `body(app, client)` inside the real launcher while it holds the data-root anchor."""
    from xverse_studio.host import launcher

    trust = tmp / "operator" / (bundle.name + ".trust.json")
    trust.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_trust(bundle), trust)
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


def applied_project(client, build, case_id, trace=rtl_cosim.TRACE_NONE):
    response = client.post("/api/v1/projects", json={"name": "rtl rerun", "blueprintRef": "m55-rtl-reference"})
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


def wait_for(predicate, timeout=90, interval=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError("condition not reached")


def terminal(run):
    return run["state"] in ("stopped", "failed")


def wait_run(client, run_id, predicate=terminal, timeout=90):
    return wait_for(lambda: (lambda run: run if predicate(run) else None)(client.get(f"/api/v1/runs/{run_id}").json()),
                    timeout)


def source_run(client, binding, case_id, key, trace=rtl_cosim.TRACE_NONE):
    build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
    ready = preflight(client, applied_project(client, build, case_id, trace))
    assert ready["status"] == "ready", ready["diagnostics"]
    accepted = start(client, ready, key)
    return wait_run(client, accepted["runId"])


def rerun(client, run_id, key):
    return client.post(f"/api/v1/runs/{run_id}/reruns", json={}, headers={"Idempotency-Key": key})


def operation(client, operation_id):
    response = client.get(f"/api/v1/operations/{operation_id}")
    assert response.status_code == 200, response.text
    return response.json()


def settled_operation(client, operation_id, timeout=30):
    return wait_for(lambda: (lambda op: op if op["status"] not in ("accepted", "delegated") else None)(
        operation(client, operation_id)), timeout)


def run_ids(app):
    return sorted(row["runId"] for row in app.state.studio.runs.store.all("run"))


def ledger_claims(binding):
    """Retained claim count from the owner record; `claims_used()` itself refuses while fenced."""
    return binding._owner_instance().ledger.count()


def owner_of(app):
    return app.state.studio.runs.installed_providers["renode.verilator"]._owner


def snapshot_of(client, run_id):
    response = client.get(f"/api/v1/runs/{run_id}/snapshot")
    assert response.status_code == 200, response.text
    return response.json()


def tree_digest(root):
    """Digest of every regular file under a retained evidence root (relative names and bytes)."""
    root = Path(root)
    entries = sorted((str(path.relative_to(root)), H(path.read_bytes()))
                     for path in root.rglob("*") if path.is_file() and not path.is_symlink())
    return digest(entries), len(entries)


def descendants():
    """All live descendants of this test process (recursively through /proc children lists)."""
    pending, found = [os.getpid()], []
    while pending:
        pid = pending.pop()
        try:
            tasks = os.listdir(f"/proc/{pid}/task")
        except OSError:
            continue
        for task in tasks:
            try:
                children = [int(v) for v in Path(f"/proc/{pid}/task/{task}/children").read_text().split()]
            except OSError:
                continue
            for child in children:
                if child not in found:
                    found.append(child)
                    pending.append(child)
    return sorted(found)


def live_descendants():
    """Descendants that are not zombies (an exited child not yet reaped by its original handle)."""
    alive = []
    for pid in descendants():
        try:
            text = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            continue
        if text[text.rfind(")") + 2:].split()[0] != "Z":
            alive.append(pid)
    return alive


def readback(data, installed=None):
    """A restarted backend on retained data with no enrollment/tools (copied STV-T007 pattern)."""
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


def staged_member(binding, name):
    return Path(binding.enrollment.staged_directory) / name


def writable(path):
    path.parent.chmod(0o700)
    path.chmod(0o600)
    return path


# =====================================================================================
# FRESH NATIVE session (m2r1-none): rerun, idempotent retry, lost acknowledgements, restart
# =====================================================================================

@pytest.fixture(scope="module")
def native(tmp_path_factory):
    """FRESH NATIVE runs on `m2r1-none` (data root `a`), then a restart over the same root.

    Session 1: source run S (poll-and-irq); retained reads of S; rerun R1 (key `rerun-1`) and its
    identical retry; rerun R2 whose dispatch acknowledgement is lost after the durable child start;
    a rerun whose dispatch is lost before any start; a rerun accepted but never dispatched (crash
    between acceptance and dispatch). Session 2: the backend restarts over the same data root.
    """
    tmp = tmp_path_factory.mktemp("stv-t009-native")
    out = {}
    with pytest.MonkeyPatch.context() as patch:
        def first(app, client):
            assert execution.apphost is NATIVE_APPHOST  # FRESH NATIVE: no stand-in executable in this session
            runs = app.state.studio.runs
            binding = runs.installed_providers["renode.verilator"]
            providers = client.get("/api/v1/providers").json()
            out["descriptor"] = next(p for p in providers["items"] if p["providerId"] == "renode.verilator")
            source = source_run(client, binding, "poll-and-irq", "stv-t009-source")
            source_id = source["runId"]
            out["source"] = source
            out["sourceSnapshot"] = snapshot_of(client, source_id)
            data = tmp / "a"
            out["sourceTreeBefore"] = tree_digest(evidence.hardware_root(data, source_id))
            # Retained reads of the original have no effect: no run, operation, claim or process.
            before = (run_ids(app), len(runs.store.all("operation")), binding.claims_used(), descendants())
            first_read = client.get(RESULT_ROUTE.format(source_id))
            out["sourceResult"] = first_read.json()
            reads = [client.get(RESULT_ROUTE.format(source_id)).content for _ in range(3)]
            reads.append(client.get(f"/api/v1/runs/{source_id}/snapshot").content)
            after = (run_ids(app), len(runs.store.all("operation")), binding.claims_used(), descendants())
            out["readEffects"] = {"before": before, "after": after, "identical": len(set(reads[:3])) == 1,
                                  "status": first_read.status_code, "equal": reads[0] == first_read.content}

            # R1: the public frozen rerun creates one new run with its own permit and child.
            response = rerun(client, source_id, "rerun-1")
            out["rerun1Response"] = (response.status_code, response.json())
            op1 = settled_operation(client, response.json()["operationId"])
            out["rerun1Operation"] = op1
            out["rerun1"] = wait_run(client, op1["runId"])
            out["rerun1Snapshot"] = snapshot_of(client, op1["runId"])
            out["rerun1Result"] = client.get(RESULT_ROUTE.format(op1["runId"])).json()
            runs_after_r1 = run_ids(app)
            claims_after_r1 = binding.claims_used()
            retry = rerun(client, source_id, "rerun-1")
            out["rerun1Retry"] = {"status": retry.status_code, "body": retry.json(),
                                  "runsBefore": runs_after_r1, "runsAfter": run_ids(app),
                                  "claimsBefore": claims_after_r1, "claimsAfter": binding.claims_used()}

            # R2: the child start succeeds durably but its acknowledgement to the rerun dispatcher is lost.
            original_start = runs.start

            def lost_after(*args, **kwargs):
                original_start(*args, **kwargs)
                raise RuntimeError("SYNTHETIC: acknowledgement lost after the durable child start")

            patch.setattr(runs, "start", lost_after)
            response = rerun(client, source_id, "rerun-2")
            patch.setattr(runs, "start", original_start)
            op2 = settled_operation(client, response.json()["operationId"])
            out["rerun2Operation"] = op2
            out["rerun2"] = wait_run(client, op2["runId"])
            runs_after_r2 = run_ids(app)
            retry = rerun(client, source_id, "rerun-2")
            out["rerun2Retry"] = {"status": retry.status_code, "body": retry.json(), "runsBefore": runs_after_r2,
                                  "runsAfter": run_ids(app), "operation": operation(client, op2["operationId"])}

            # Lost before any start: no child is provable, so the operation stays unknown and is never replayed.
            def lost_before(*_args, **_kwargs):
                raise RuntimeError("SYNTHETIC: dispatch lost before the child start")

            claims = binding.claims_used()
            patch.setattr(runs, "start", lost_before)
            response = rerun(client, source_id, "rerun-3")
            patch.setattr(runs, "start", original_start)
            op3 = operation(client, response.json()["operationId"])
            retry = rerun(client, source_id, "rerun-3")
            out["rerun3"] = {"operation": op3, "retry": (retry.status_code, retry.json()),
                             "runsBefore": runs_after_r2, "runsAfter": run_ids(app),
                             "claimsBefore": claims, "claimsAfter": binding.claims_used(),
                             "later": operation(client, op3["operationId"])}

            # Accepted, then the backend "crashes" before dispatch (SYNTHETIC: dispatch suppressed).
            reruns = app.state.studio.reruns
            patch.setattr(reruns, "dispatch", lambda _operation_id: None)
            response = rerun(client, source_id, "rerun-4")
            out["rerun4Accepted"] = operation(client, response.json()["operationId"])
            out["runsSession1"] = run_ids(app)
            out["claimsSession1"] = binding.claims_used()
            out["owner"] = owner_of(app).describe()
            out["sourceTreeAfter"] = tree_digest(evidence.hardware_root(data, source_id))
            out["rerun1TreeAfter"] = tree_digest(evidence.hardware_root(data, op1["runId"]))
            out["sourceResultAfter"] = client.get(RESULT_ROUTE.format(source_id)).content
            return out

        serving(tmp, patch, NONE_BUNDLE, first, data_name="a")

        def restarted(app, client):
            assert execution.apphost is NATIVE_APPHOST
            binding = app.state.studio.runs.installed_providers["renode.verilator"]
            source_id = out["source"]["runId"]
            result = {"rerun4": operation(client, out["rerun4Accepted"]["operationId"]),
                      "runs": run_ids(app), "processesBefore": descendants()}
            retry = rerun(client, source_id, "rerun-4")
            result["rerun4Retry"] = (retry.status_code, retry.json())
            fresh = rerun(client, source_id, "rerun-after-restart")
            result["fresh"] = (fresh.status_code, fresh.json())
            result["runsAfter"] = run_ids(app)
            result["claims"] = ledger_claims(binding)
            result["owner"] = binding._owner.describe()
            result["sourceResult"] = client.get(RESULT_ROUTE.format(source_id)).content
            result["rerun1Result"] = client.get(RESULT_ROUTE.format(out["rerun1"]["runId"])).json()
            result["processesAfter"] = descendants()
            return result

        out["restart"] = serving(tmp, patch, NONE_BUNDLE, restarted, data_name="a")
    out.update(tmp=tmp, data=tmp / "a")
    return out


def test_descriptor_advertises_the_existing_frozen_rerun_contract_for_this_version(native):
    """FRESH NATIVE enrollment: the generic contract, unchanged, for providerVersion 0.1.0 only."""
    descriptor = native["descriptor"]
    assert descriptor["rerunContract"] == {**FROZEN_CONTRACT, "sourceVersions": ["0.1.0"]}
    assert descriptor["rerunContract"]["physicalEffects"] is False
    assert descriptor["rerunContract"]["admissionPolicy"] == "current-full-preflight"
    assert owner_module.RERUN_CONTRACT == descriptor["rerunContract"]


def test_retained_original_reads_have_no_effects(native):
    """FRESH NATIVE source run S: repeated result/snapshot reads create no run, operation, claim or process."""
    effects = native["readEffects"]
    assert effects["status"] == 200 and effects["identical"] and effects["equal"]
    assert effects["before"] == effects["after"]
    assert native["source"]["state"] == "stopped"
    result = native["sourceResult"]
    assert result["caseAssessment"] == "pass" and result["firmwareVerdict"] == "pass"
    assert [s["raw"] for s in result["capture"]["data"]["snapshots"]] == [ORACLE["poll-and-irq"]] * 2


def test_rerun_creates_a_new_run_from_the_exact_frozen_inputs(native):
    """FRESH NATIVE rerun R1 via the public route: new run/snapshot IDs, identical frozen semantics."""
    status, body = native["rerun1Response"]
    assert status == 202 and set(body) == {"operationId"}
    op = native["rerun1Operation"]
    source, run = native["source"], native["rerun1"]
    assert op["status"] == "completed" and op["kind"] == "rerun" and op["sourceRunId"] == source["runId"]
    assert run["runId"] == op["runId"] != source["runId"]
    assert run["state"] == "stopped" and run["cleanup"] == "complete"
    assert run["runtimeStatus"]["execution"]["stopReason"] == "completed"
    original, child = native["sourceSnapshot"]["snapshot"], native["rerun1Snapshot"]["snapshot"]
    assert child["snapshotId"] != original["snapshotId"] and run["snapshotId"] == child["snapshotId"]
    assert child["sourceRunId"] == source["runId"] and child["parentSnapshotId"] == original["snapshotId"]
    assert child["sourceSnapshotDigest"] == original["snapshotDigest"]
    assert child["rerunOperationId"] == op["operationId"]
    for key in ("documents", "planDigest", "semanticDigest", "configuration", "selection"):
        assert digest(child[key]) == digest(original[key]), key
    assert child["providerIdentity"]["installationDigest"] == original["providerIdentity"]["installationDigest"]


def test_rerun_executes_natively_with_fresh_evidence_and_preserves_the_original(native):
    """FRESH NATIVE: R1's own capture/nonce/evidence root; S's retained evidence is byte-identical."""
    source, rerun_result = native["sourceResult"], native["rerun1Result"]
    assert rerun_result["runId"] == native["rerun1"]["runId"] and rerun_result["runId"] != source["runId"]
    assert rerun_result["snapshotId"] != source["snapshotId"]
    assert rerun_result["caseAssessment"] == "pass" and rerun_result["firmwareVerdict"] == "pass"
    assert [s["raw"] for s in rerun_result["capture"]["data"]["snapshots"]] == [ORACLE["poll-and-irq"]] * 2
    for key in ("planDigest", "inputSemanticDigest", "firmwareDigest", "modelDigest", "installationDigest",
                "functionalConfigDigest"):
        assert rerun_result[key] == source[key], key
    assert [s["sourceId"] for s in rerun_result["sources"]] != [s["sourceId"] for s in source["sources"]]
    fresh, original = rerun_result["capture"]["data"], source["capture"]["data"]
    assert (fresh["runId"], fresh["snapshotId"]) == (rerun_result["runId"], rerun_result["snapshotId"])
    assert fresh["captureNonce"] != original["captureNonce"]  # a new backend nonce, never copied evidence
    assert rerun_result["capture"]["byteDigest"] != source["capture"]["byteDigest"]
    assert native["sourceTreeBefore"] == native["sourceTreeAfter"] and native["sourceTreeBefore"][1] > 0
    assert json.loads(native["sourceResultAfter"]) == source


def test_every_dispatch_has_its_own_operation_permit_and_original_child(native):
    """FRESH NATIVE owner record: S, R1 and R2 never share a start operation, permit or child handle."""
    owner = native["owner"]
    fresh = owner["freshRuns"]
    source_id = native["source"]["runId"]
    r1, r2 = native["rerun1"]["runId"], native["rerun2"]["runId"]
    assert set(fresh) == {source_id, r1, r2}
    for key in ("operationId", "permitDigest", "childReference", "snapshotId"):
        values = [fresh[run_id][key] for run_id in (source_id, r1, r2)]
        assert all(values) and len(set(values)) == 3, key
    assert fresh[source_id]["sourceRunId"] is None
    assert fresh[r1]["sourceRunId"] == fresh[r2]["sourceRunId"] == source_id
    assert owner["claims"] == {source_id: "released", r1: "released", r2: "released"}
    assert owner["fence"] is None and owner["activeRuns"] == []


def test_identical_retry_returns_the_same_operation_without_a_second_start(native):
    """FRESH NATIVE: the same Idempotency-Key returns the original operation; nothing is dispatched."""
    retry = native["rerun1Retry"]
    assert retry["status"] == 202 and retry["body"] == native["rerun1Response"][1]
    assert retry["runsAfter"] == retry["runsBefore"] and retry["claimsAfter"] == retry["claimsBefore"]


def test_acknowledgement_lost_after_start_maps_the_one_child_and_never_restarts(native):
    """FRESH NATIVE R2 + SYNTHETIC lost acknowledgement: reconciliation finds the one durable child."""
    op = native["rerun2Operation"]
    assert op["status"] == "completed" and op["runId"] == native["rerun2"]["runId"]
    assert native["rerun2"]["state"] == "stopped"
    retry = native["rerun2Retry"]
    assert retry["status"] == 202 and retry["body"] == {"operationId": op["operationId"]}
    assert retry["runsAfter"] == retry["runsBefore"] and retry["operation"]["runId"] == op["runId"]


def test_acknowledgement_lost_before_start_stays_unknown_and_is_never_replayed(native):
    """SYNTHETIC lost dispatch in the FRESH NATIVE session: no child is provable, so nothing starts."""
    record = native["rerun3"]
    assert record["operation"]["status"] == "unknown"
    assert record["operation"]["error"]["code"] == "RERUN_DISPATCH_UNKNOWN"
    assert record["operation"]["error"]["retryable"] is False and "runId" not in record["operation"]
    assert record["retry"] == (202, {"operationId": record["operation"]["operationId"]})
    assert record["runsAfter"] == record["runsBefore"] and record["claimsAfter"] == record["claimsBefore"]
    assert record["later"]["status"] == "unknown"


def test_restart_never_replays_an_uncertain_rerun_and_fences_new_activation(native):
    """FRESH NATIVE restart over the same data root: pending rerun becomes unknown; claims fence reruns."""
    accepted = native["rerun4Accepted"]
    assert accepted["status"] == "accepted" and "runId" not in accepted
    restart = native["restart"]
    assert restart["rerun4"]["status"] == "unknown"
    assert restart["rerun4"]["error"]["code"] == "RERUN_DISPATCH_UNKNOWN" and "runId" not in restart["rerun4"]
    assert restart["rerun4Retry"] == (202, {"operationId": accepted["operationId"]})
    status, body = restart["fresh"]
    assert status in (409, 422) and body["code"] == "ADMISSION_REJECTED", body
    assert any(d.get("code") == "RTL_OWNER_RECOVERY_REQUIRED" for d in body.get("diagnostics", [])), body
    assert restart["runs"] == restart["runsAfter"] == native["runsSession1"]
    assert restart["claims"] == native["claimsSession1"] == 3  # capacity is never restored by restart
    assert restart["owner"]["fence"] == ["RTL_OWNER_RECOVERY_REQUIRED", "PRIOR_CLAIMS_NOT_RETIRED"]
    assert restart["owner"]["freshRuns"] == {}
    assert restart["processesAfter"] == restart["processesBefore"]
    # Historical results stay readable and unchanged after restart.
    assert restart["sourceResult"] == native["sourceResultAfter"]
    assert restart["rerun1Result"] == native["rerun1Result"]


def test_tools_absent_original_and_rerun_evidence_readable_and_rerun_inert(native, tmp_path, monkeypatch):
    """RETAINED NATIVE COPY without any installed provider: reads work; a rerun request is refused inertly."""
    def forbidden(*_args, **_kwargs):
        raise AssertionError("a tools-absent rerun request launched a process")

    data = tmp_path / "copy"
    shutil.copytree(native["data"], data, symlinks=True)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    stack, client, app = readback(data)
    with stack:
        source_id = native["source"]["runId"]
        before = run_ids(app)
        assert client.get(RESULT_ROUTE.format(source_id)).content == native["sourceResultAfter"]
        assert client.get(RESULT_ROUTE.format(native["rerun1"]["runId"])).json() == native["rerun1Result"]
        refused = rerun(client, source_id, "rerun-without-tools")
        assert refused.status_code in (409, 422) and refused.json()["code"] == "RERUN_UNSUPPORTED", refused.text
        assert run_ids(app) == before
        assert not any(op.get("idempotencyKey") == "rerun-without-tools"
                       for op in app.state.studio.runs.store.all("operation"))


# =====================================================================================
# FRESH NATIVE: changed and missing original artifacts refuse activation
# =====================================================================================

def test_rerun_with_changed_enrollment_artifacts_is_refused(tmp_path, monkeypatch):
    """FRESH NATIVE source on `m0-final`; the backend restarts with `m2r1-none` enrolled instead.

    The original frozen artifact tuple/installation is no longer the current enrollment, so the rerun is
    refused before any preflight, claim or process.
    """
    def source(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        run = source_run(client, binding, "irq-disconnected", "stv-t009-m0")
        return {"run": run, "installation": binding.enrollment.installation_digest,
                "build": binding.enrollment.hardware_verification()["enrolledBuilds"][0],
                "result": client.get(RESULT_ROUTE.format(run["runId"])).json()}

    first = serving(tmp_path, monkeypatch, M0_BUNDLE, source, data_name="c")
    assert first["run"]["state"] == "stopped"  # the expected negative case completes; firmware FAIL stays visible
    assert first["result"]["caseAssessment"] == "pass" and first["result"]["firmwareVerdict"] == "fail"

    def changed(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        before, processes = run_ids(app), descendants()
        response = rerun(client, first["run"]["runId"], "rerun-changed-enrollment")
        return {"status": response.status_code, "body": response.json(), "before": before, "after": run_ids(app),
                "installation": binding.enrollment.installation_digest, "claims": ledger_claims(binding),
                "build": binding.enrollment.hardware_verification()["enrolledBuilds"][0],
                "processes": (processes, descendants()),
                "result": client.get(RESULT_ROUTE.format(first["run"]["runId"])).json()}

    second = serving(tmp_path, monkeypatch, NONE_BUNDLE, changed, data_name="c")
    assert second["installation"] != first["installation"]
    assert second["status"] in (409, 422) and second["body"]["code"] == "RERUN_UNSUPPORTED", second["body"]
    assert second["after"] == second["before"] and second["claims"] == 1
    assert second["processes"][0] == second["processes"][1]
    assert second["result"] == first["result"]  # the original evidence is still the original


@pytest.mark.parametrize("damage", ["changed", "missing"])
def test_rerun_after_original_artifact_change_or_loss_is_refused(tmp_path, monkeypatch, damage):
    """FRESH NATIVE source on `m2r1-vcd` (trace on); SYNTHETIC tamper of the private staged copy.

    `changed`: one byte of the staged firmware ELF differs. `missing`: the staged RTL model is deleted.
    Fresh admission rechecks the enrolled bytes and refuses; no new run, claim or process is created and
    the original evidence stays readable.
    """
    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        source = source_run(client, binding, "poll-and-irq", "stv-t009-" + damage, rtl_cosim.TRACE_VCD)
        result = client.get(RESULT_ROUTE.format(source["runId"])).json()
        if damage == "changed":
            path = writable(staged_member(binding, "firmware.elf"))
            data = bytearray(path.read_bytes())
            data[-1] ^= 0x01
            path.write_bytes(bytes(data))
        else:
            writable(staged_member(binding, "libVtop.so")).unlink()
        before, claims, processes = run_ids(app), binding.claims_used(), descendants()
        responses = [rerun(client, source["runId"], f"rerun-{damage}-{n}") for n in (1, 2)]
        return {"source": source, "result": result, "responses": [(r.status_code, r.json()) for r in responses],
                "before": before, "after": run_ids(app), "claims": (claims, binding.claims_used()),
                "processes": (processes, descendants()),
                "resultAfter": client.get(RESULT_ROUTE.format(source["runId"])).json(),
                "descriptor": binding.descriptor()}

    out = serving(tmp_path, monkeypatch, VCD_BUNDLE, body, data_name=damage)
    assert out["source"]["state"] == "stopped" and out["result"]["trace"]["status"] == "partial"
    (status1, body1), (status2, body2) = out["responses"]
    # First attempt: full fresh preflight rechecks the bytes and blocks; the observed change latches
    # the installation unavailable, so the second attempt is refused at the frozen-source boundary.
    assert status1 in (409, 422) and body1["code"] == "ADMISSION_REJECTED", body1
    expected = {"changed": "STAGED_INSTALLATION_CHANGED", "missing": "STAGED_INSTALLATION_MEMBERS"}[damage]
    assert {(d.get("code"), d.get("reason")) for d in body1.get("diagnostics", [])} == {
        ("RTL_INSTALLATION_CHANGED", expected)}, body1
    assert status2 == 503 and body2["code"] == "PROVIDER_UNAVAILABLE", body2
    assert out["descriptor"]["available"] is False
    assert out["after"] == out["before"] and out["claims"][0] == out["claims"][1] == 1
    assert out["processes"][0] == out["processes"][1]
    assert out["resultAfter"] == out["result"]


# =====================================================================================
# FAKE CHILD / SYNTHETIC: owner fresh-run policy at its seams
# =====================================================================================

FAKE_CHILD = r'''#!{python} -I
import json, os, re, sys, time
settings = json.load(open(os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "fake-child.json")))
args = sys.argv[1:]
if tuple(args[:-1]) != ("--disable-xwt", "--plain", "-P", "-1", "--hide-log", "--hide-analyzers"):
    sys.exit(90)
source = open(re.search(r"^include @(\S+)$", open(args[-1]).read(), re.M).group(1)).read()
def const(name):
    return re.search("^" + name + ' = "([^"]*)"$', source, re.M).group(1)
directory = const("_DIRECTORY")
identity = {key: const(name) for key, name in (("runId", "_RUN_ID"), ("snapshotId", "_SNAPSHOT_ID"),
    ("captureNonce", "_CAPTURE_NONCE"), ("planDigest", "_PLAN_DIGEST"), ("inputSemanticDigest", "_INPUT_SEMANTIC_DIGEST"),
    ("installationDigest", "_INSTALLATION_DIGEST"), ("firmwareDigest", "_FIRMWARE_DIGEST"), ("modelDigest", "_MODEL_DIGEST"))}
oracle = ORACLE_TEXT[const("_CASE_ID")]
def C(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
def publish(name, data):
    with open(directory + name + ".tmp", "wb") as stream:
        stream.write(data)
    os.rename(directory + name + ".tmp", directory + name)
publish("ready.json", C({"schemaVersion": "xverse.hardware-ready/1.0", **identity}))
time.sleep(float(settings.get("FAKE_DELAY", "0")))
publish("capture.json", C({"schemaVersion": "xverse.hardware-capture/1.0", **identity,
    "contractRef": "urn:xverse:verification:m55-apb3-reference:v1", "caseId": const("_CASE_ID"),
    "snapshots": [{"phase": "after-run", "requestedVirtualTimeNs": 100000000, "raw": oracle},
                  {"phase": "after-settle", "requestedVirtualTimeNs": 110000000, "raw": oracle}]}))
expected = C({"schemaVersion": "xverse.hardware-stop/1.0", "runId": identity["runId"], "captureNonce": identity["captureNonce"]})
start = time.monotonic()
while time.monotonic() - start < float(settings.get("FAKE_WATCHDOG", "30")):
    try:
        if open(directory + "stop.json", "rb").read() == expected:
            sys.exit(0)
    except OSError:
        pass
    time.sleep(0.01)
sys.exit(6)
'''


def fake_child(tmp_path, monkeypatch, delay="0", watchdog="30"):
    """Replace only the launched executable (and its trusted pin); (re)write `fake-child.json`."""
    script = tmp_path / "fake-renode"
    script.write_text(FAKE_CHILD.replace("{python}", os.path.realpath(sys.executable)).replace(
        "ORACLE_TEXT", repr(ORACLE)))
    script.chmod(0o700)
    temporary = tmp_path / "fake-child.json.tmp"
    temporary.write_text(json.dumps({"FAKE_DELAY": delay, "FAKE_WATCHDOG": watchdog}))
    os.replace(temporary, tmp_path / "fake-child.json")
    monkeypatch.setattr(execution, "apphost", lambda _enrollment: script)
    monkeypatch.setattr(execution.RenodeRun, "_trusted_apphost_digest", lambda self: H(script.read_bytes()))
    return script


class _Admission:
    """SYNTHETIC admission with only the identity fields the owner's fresh-run policy reads."""

    def __init__(self, run_id, operation_id, snapshot_id, configuration, request_digest=None):
        self.run_id, self.operation_id, self.snapshot_id, self.configuration = (run_id, operation_id, snapshot_id,
                                                                                configuration)
        self.request_digest = request_digest


def _request(root, run_id, operation_id, snapshot_id, configuration, **lineage):
    snapshot = {"snapshotId": snapshot_id, "providerId": "renode.verilator", "configuration": configuration,
                "createdAt": 1.5, **lineage}
    snapshot["snapshotDigest"] = digest(snapshot)
    root.mkdir(parents=True, exist_ok=True)
    data = canonical({"runId": run_id, "operationId": operation_id, "snapshot": snapshot,
                      "configuration": configuration}).encode()
    (root / "request.json").write_bytes(data)
    # As admit_dispatch does: the admission carries the digest of the exact admitted bytes (T9R2-04).
    return _Admission(run_id, operation_id, snapshot_id, configuration,
                      "sha256:" + hashlib.sha256(data).hexdigest())


def _lineage(**changes):
    value = {"sourceRunId": "run-source", "parentSnapshotId": "snap-source",
             "sourceSnapshotDigest": "sha256:" + "a" * 64, "rerunOperationId": "op-rerun"}
    value.update(changes)
    return value


def test_fake_child_fresh_run_policy_refusals_at_the_owner_seam(tmp_path, monkeypatch):
    """FAKE CHILD session for a real owner; SYNTHETIC requests/permits/handles at its seams."""
    fake_child(tmp_path, monkeypatch)

    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        source = source_run(client, binding, "poll-and-irq", "fake-source")
        owner = binding._owner
        recorded = owner.describe()["freshRuns"][source["runId"]]
        config = {"providerId": "renode.verilator", "physicalEffects": False}
        refusals = {}

        def admit(root, admission):
            # Production order: verified request outside the lock, then identity checks.
            return owner.admit_fresh(admission, owner_module.request_lineage(root, admission))

        def refused(name, root, admission):
            with pytest.raises(owner_module.FreshRunRefusal) as error:
                admit(root, admission)
            refusals[name] = (error.value.code, error.value.reason)

        # Ordinary request without lineage, and a complete rerun lineage, are admitted (no record yet).
        plain = _request(tmp_path / "r" / "run-plain", "run-plain", "op-plain", "snap-plain", config)
        assert admit(tmp_path / "r" / "run-plain", plain) is None
        admitted = _request(tmp_path / "r" / "run-ok", "run-ok", "op-ok", "snap-ok", config,
                            **_lineage(sourceRunId=source["runId"]))
        assert admit(tmp_path / "r" / "run-ok", admitted)["sourceRunId"] == source["runId"]
        # Reused identities.
        refused("runId", tmp_path / "r" / source["runId"],
                _request(tmp_path / "r" / source["runId"], source["runId"], "op-new", "snap-new", config))
        refused("operation", tmp_path / "r" / "run-op",
                _request(tmp_path / "r" / "run-op", "run-op", recorded["operationId"], "snap-op", config))
        # Request changed after admission / partial or self-referencing lineage.
        changed = _request(tmp_path / "r" / "run-changed", "run-changed", "op-changed", "snap-changed", config)
        refused("requestChanged", tmp_path / "r" / "run-changed", replace_admission(changed, snapshot_id="snap-other"))
        # T9R2-04: a self-consistent rewrite between admission and the owner's re-read that keeps run,
        # operation, snapshot ID and configuration but changes the lineage keys is not the admitted request.
        rewritten = _request(tmp_path / "r" / "run-rewritten", "run-rewritten", "op-rewritten", "snap-rewritten",
                             config)
        _request(tmp_path / "r" / "run-rewritten", "run-rewritten", "op-rewritten", "snap-rewritten", config,
                 **_lineage(sourceRunId=source["runId"]))
        refused("requestRewritten", tmp_path / "r" / "run-rewritten", rewritten)
        partial = _lineage()
        partial.pop("rerunOperationId")
        refused("partialLineage", tmp_path / "r" / "run-partial",
                _request(tmp_path / "r" / "run-partial", "run-partial", "op-partial", "snap-partial", config, **partial))
        refused("selfLineage", tmp_path / "r" / "run-self",
                _request(tmp_path / "r" / "run-self", "run-self", "op-self", "snap-self", config,
                         **_lineage(sourceRunId="run-self")))
        refused("sameSnapshot", tmp_path / "r" / "run-snap",
                _request(tmp_path / "r" / "run-snap", "run-snap", "op-snap", "snap-source", config, **_lineage()))
        # Source ownership not proven released (attempted/unresolved ledger states) or still active.
        for status in ("attempted", "unresolved"):
            owner.ledger.entries["run-uncertain"] = status
            refused("source-" + status, tmp_path / "r" / ("run-" + status),
                    _request(tmp_path / "r" / ("run-" + status), "run-" + status, "op-" + status, "snap-" + status,
                             config, **_lineage(sourceRunId="run-uncertain")))
        owner.ledger.entries.pop("run-uncertain")
        owner.router.contexts["run-active"] = object()
        refused("sourceActive", tmp_path / "r" / "run-act",
                _request(tmp_path / "r" / "run-act", "run-act", "op-act", "snap-act", config,
                         **_lineage(sourceRunId="run-active")))
        owner.router.contexts.pop("run-active")

        # Permits: one per run, never a reused permit identity or another operation's approval.
        owner._record_fresh(_Admission("run-p", "op-p", "snap-p", config), None)
        owner._record_fresh(_Admission("run-q", "op-q", "snap-q", config), None)

        class Permit:
            def __init__(self, permit_id, approval, value):
                self.permit_id, self.approval_reference, self.digest = permit_id, approval, value

        prefix = owner_module.APPROVAL_PREFIX
        permit_refusals = {}
        for name, run_id, permit in (
                ("otherOperation", "run-p", Permit("studio-run-p", prefix + "op-q:x", "sha256:" + "1" * 64)),
                ("reusedId", "run-p", Permit("studio-" + source["runId"], prefix + "op-p:x", "sha256:" + "2" * 64)),
                ("reusedDigest", "run-p", Permit("studio-run-p", prefix + "op-p:x", recorded["permitDigest"]))):
            if name == "reusedId":
                owner._permit_ids.add("studio-" + source["runId"])
            with pytest.raises(owner_module.FreshRunRefusal) as error:
                owner.register_permit(run_id, permit)
            permit_refusals[name] = error.value.reason
        owner.register_permit("run-p", Permit("studio-run-p", prefix + "op-p:x", "sha256:" + "3" * 64))
        with pytest.raises(owner_module.FreshRunRefusal) as error:
            owner.register_permit("run-p", Permit("studio-run-p2", prefix + "op-p:y", "sha256:" + "4" * 64))
        permit_refusals["secondPermit"] = error.value.reason

        # Child handles: one per run; the source's original handle is never adopted by another run.
        class Child:
            def __init__(self, reference):
                self.reference = reference

        child_refusals = {}
        owner.register_child("run-q", Child("child-new"))
        assert owner.fence is None
        with pytest.raises(owner_module.FreshRunRefusal) as error:
            owner.register_child("run-q", Child("child-other"))
        child_refusals["secondChild"] = (error.value.reason, tuple(owner.fence))
        with pytest.raises(owner_module.FreshRunRefusal) as error:
            owner.register_child("run-p", Child(recorded["childReference"]))
        child_refusals["reusedHandle"] = (error.value.reason, tuple(owner.fence))
        # Record full: a distinct, truthful refusal (never RTL_RUN_ROOT_FULL), also seen by readiness.
        monkeypatch.setattr(owner_module, "FRESH_RECORD_LIMIT", len(owner.fresh))
        full = _request(tmp_path / "r" / "run-full", "run-full", "op-full", "snap-full", config)
        refused("recordFull", tmp_path / "r" / "run-full", full)
        return {"refusals": refusals, "permits": permit_refusals, "children": child_refusals, "source": source,
                "recorded": owner.describe()["refusals"]}

    out = serving(tmp_path, monkeypatch, NONE_BUNDLE, body)
    assert out["source"]["state"] == "stopped"
    code = owner_module.FRESH_RUN_CODE
    assert out["refusals"] == {
        "runId": (code, "RUN_ID_REUSED"), "operation": (code, "START_OPERATION_REUSED"),
        "requestChanged": ("RTL_SOURCE_CHANGED", "RUN_REQUEST_CHANGED"),
        "requestRewritten": ("RTL_SOURCE_CHANGED", "RUN_REQUEST_CHANGED"),
        "partialLineage": (code, "RERUN_LINEAGE_INVALID"), "selfLineage": (code, "RERUN_REUSES_SOURCE_IDENTITY"),
        "sameSnapshot": (code, "RERUN_REUSES_SOURCE_IDENTITY"),
        "source-attempted": ("RTL_OWNER_RECOVERY_REQUIRED", "RERUN_SOURCE_OWNERSHIP_UNKNOWN"),
        "source-unresolved": ("RTL_OWNER_RECOVERY_REQUIRED", "RERUN_SOURCE_OWNERSHIP_UNKNOWN"),
        "sourceActive": ("RTL_OWNER_BUSY", "RERUN_SOURCE_ACTIVE"), "recordFull": (code, "record-full")}
    assert out["permits"] == {"otherOperation": "PERMIT_REUSED", "reusedId": "PERMIT_REUSED",
                              "reusedDigest": "PERMIT_REUSED", "secondPermit": "PERMIT_ALREADY_BOUND"}
    fence = "RTL_OWNER_RECOVERY_REQUIRED"
    assert out["children"] == {"secondChild": ("CHILD_ALREADY_BOUND", (fence, "CHILD_ALREADY_BOUND")),
                               "reusedHandle": ("CHILD_HANDLE_REUSED", (fence, "CHILD_HANDLE_REUSED"))}
    assert out["recorded"]["run-p"] == {"code": code, "reason": "CHILD_HANDLE_REUSED"}


def test_fake_child_prepare_task_refusals_are_retained_with_their_code_and_reason(tmp_path, monkeypatch):
    """FAKE CHILD session for a real owner; SYNTHETIC owner states at the `prepare_task` seam (review T10-04).

    Each of the five pre-acquisition refusals that generic dispatch collapses into a generic code keeps its
    own `{code, reason}` in the owner's bounded refusal record (T9R2-03). Nothing is acquired: no fresh-run
    record, no run context and no task is created by a refused dispatch.
    """
    fake_child(tmp_path, monkeypatch)

    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        source_run(client, binding, "poll-and-irq", "fake-refusals")
        owner = binding._owner
        config = {"providerId": "renode.verilator", "physicalEffects": False}
        problems = {}

        def refused(name, run_id, root=None, prepare=None, undo=None):
            directory = tmp_path / "r" / (root or run_id)
            admission = _request(directory, run_id, "op-" + run_id, "snap-" + run_id, config)
            admission.preparation = type("Preparation", (), {"host": None})()  # SYNTHETIC; read only by the service seam
            before = (dict(owner.fresh), dict(owner.router.contexts), owner.task)
            if prepare:
                prepare()
            try:
                with pytest.raises(Problem) as error:
                    owner.prepare_task(directory, admission)
            finally:
                if undo:
                    undo()
            assert (dict(owner.fresh), owner.task) == (before[0], before[2]), name
            assert set(owner.router.contexts) == set(before[1]), name
            problems[name] = (error.value.code, error.value.status)

        class Busy:
            @staticmethod
            def poll():
                return None

        saved_task = owner.task
        refused("ACTIVE_RUN", "run-busy", prepare=lambda: setattr(owner, "task", Busy()),
                undo=lambda: setattr(owner, "task", saved_task))
        # A claim already in the ledger (a synthetic run context would be reconciled as a lost task instead).
        refused("ALREADY_DISPATCHED", "run-again", prepare=lambda: owner.ledger.entries.__setitem__("run-again", "released"),
                undo=lambda: owner.ledger.entries.pop("run-again"))
        with monkeypatch.context() as patch:
            patch.setattr(owner_module, "MAX_CLAIMS", owner.ledger.count())
            refused("CLAIM_CAPACITY_EXHAUSTED", "run-full")
        refused("RUN_DIRECTORY_MISMATCH", "run-mismatch", root="another-directory")

        def unavailable(_host):
            raise owner_module.InstallationError("RTL_INSTALLATION_CHANGED", "INSPECTION_HOST_CHANGED")

        with monkeypatch.context() as patch:
            patch.setattr(owner, "_service_instance", unavailable)
            refused("SERVICE_ROOT_UNAVAILABLE", "run-noservice")
        return {"problems": problems, "refusals": owner.describe()["refusals"], "fence": owner.describe()["fence"]}

    out = serving(tmp_path, monkeypatch, NONE_BUNDLE, body)
    expected = {"run-busy": ("RTL_OWNER_BUSY", "ACTIVE_RUN"), "run-again": ("RTL_OWNER_BUSY", "ALREADY_DISPATCHED"),
                "run-full": ("RTL_RUN_ROOT_FULL", "CLAIM_CAPACITY_EXHAUSTED"),
                "run-mismatch": ("RTL_SOURCE_CHANGED", "RUN_DIRECTORY_MISMATCH"),
                "run-noservice": ("RTL_OWNER_RECOVERY_REQUIRED", "SERVICE_ROOT_UNAVAILABLE")}
    for run_id, (code, reason) in expected.items():
        assert out["refusals"][run_id] == {"code": code, "reason": reason}, run_id
        assert out["problems"][reason] == (code, 409), reason  # the Problem code equals the retained code
    assert out["fence"] is None  # refusals before acquisition never fence the owner


def replace_admission(admission, **changes):
    value = _Admission(admission.run_id, admission.operation_id, admission.snapshot_id, admission.configuration,
                       admission.request_digest)
    for key, item in changes.items():
        setattr(value, key, item)
    return value


@pytest.mark.parametrize("fault", ["reused-reference", "registry-fault"])
def test_fake_child_one_context_never_launches_or_adopts_a_refused_handle(tmp_path, monkeypatch, fault):
    """FAKE CHILD: a second launch in one context is refused; a refused handle is quarantined, never stopped.

    SYNTHETIC: `_start_cpu` is invoked a second time after the first launch. Then, in a second run, the
    handle registration fails:
    - `reused-reference`: the real `register_child` sees the new reference as already registered (T9-02);
    - `registry-fault`: the registry raises a non-ExecutionInputError (`TypeError`, review T9R2-01).
    Either way the run fails closed: it neither stops nor releases the handle, ownership is unknown, the
    claim stays unresolved, the owner is fenced and the handle is quarantined (T9R2-02) with the registry's
    own reason, which is also the run's reason token (T10-04). While the stand-in runs, host maintenance
    leaves it untouched. After it exits through its own short watchdog, `release_quarantined_exited` closes
    only the registration-fault handle (this run's own child), without any signal; a handle refused as
    reused may be another run's and stays held, never stopped or closed (T10-03).
    """
    fake_child(tmp_path, monkeypatch, watchdog="4")
    original = execution.RenodeRun._start_cpu
    seen = {}

    def twice(self, context):
        receipt = original(self, context)
        try:
            original(self, context)
        except execution.RunFailure as error:
            seen["second"] = (error.code, getattr(error, "reason", None))
        return receipt

    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        monkeypatch.setattr(execution.RenodeRun, "_start_cpu", twice)
        first = source_run(client, binding, "poll-and-irq", "fake-twice")
        def capturing(self, context):
            try:
                return original(self, context)
            except execution.RunFailure as error:
                seen["failure"] = (error.code, error.reason)
                raise

        monkeypatch.setattr(execution.RenodeRun, "_start_cpu", capturing)
        owner = binding._owner
        real = owner.register_child
        stops = []

        def refusing(run_id, child):
            original_stop = child.stop
            child.stop = lambda **kwargs: stops.append(child.observe()) or original_stop(**kwargs)
            if fault == "registry-fault":
                raise TypeError("SYNTHETIC registry fault")
            owner._child_references.add(child.reference)  # SYNTHETIC: the reference is already registered
            return real(run_id, child)

        monkeypatch.setattr(owner, "register_child", refusing)  # captured by the next run context
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        ready = preflight(client, applied_project(client, build, "poll-and-irq"))
        second = wait_run(client, start(client, ready, "fake-refused-handle")["runId"])
        alive = live_descendants()
        staging = owner.staging_root / second["runId"]
        result = {"first": first, "second": second, "owner": owner.describe(), "aliveAfterSettle": alive,
                  "staging": staging.exists(), "context": second["runId"] in owner.router.contexts,
                  "maintenanceWhileRunning": owner.release_quarantined_exited(), "stopsWhileRunning": list(stops)}
        result["exitedByItself"] = wait_for(lambda: owner.quarantine[second["runId"]]["child"].observe() == "exited"
                                            and "yes", timeout=30)
        result["maintenanceAfterExit"] = owner.release_quarantined_exited()
        result["stops"] = list(stops)
        result["quarantineAfter"] = owner.describe()["quarantine"]
        result["processes"] = wait_for(lambda: live_descendants() == [] and "none", timeout=10)
        return result

    out = serving(tmp_path, monkeypatch, NONE_BUNDLE, body)
    assert seen["second"] == ("RTL_SOURCE_CHANGED", "CHILD_ALREADY_ACQUIRED")
    assert out["first"]["state"] == "stopped"
    second, run_id = out["second"], out["second"]["runId"]
    assert second["state"] == "failed" and second["cleanup"] == "unknown", second
    execution_facts = second["runtimeStatus"]["execution"]
    assert execution_facts["childState"] == "unknown" and "RTL_CLEANUP_UNKNOWN" in execution_facts["reasonCodes"]
    assert out["stopsWhileRunning"] == [] and len(out["aliveAfterSettle"]) == 1
    reason = "CHILD_HANDLE_REUSED" if fault == "reused-reference" else "CHILD_REGISTRATION_FAILED"
    assert seen["failure"] == ("RTL_SOURCE_CHANGED", reason)  # the registry's own reason token (T10-04)
    held = "held-refused" if fault == "reused-reference" else "running"
    assert out["maintenanceWhileRunning"] == {run_id: held}  # never signalled while alive
    assert out["staging"] and out["context"]  # inputs of a possibly live child are kept
    owner = out["owner"]
    assert owner["claims"][run_id] == "unresolved" and owner["fence"][0] == "RTL_OWNER_RECOVERY_REQUIRED"
    assert set(owner["quarantine"]) == {run_id} and owner["quarantine"][run_id]["childReference"]
    assert owner["quarantine"][run_id]["reason"] == reason
    code = owner_module.FRESH_RUN_CODE if fault == "reused-reference" else "RTL_OWNER_RECOVERY_REQUIRED"
    assert owner["refusals"][run_id] == {"code": code, "reason": reason}
    assert out["exitedByItself"] == "yes"
    if fault == "reused-reference":
        # Possibly another run's original handle: never stopped or closed by maintenance (no double close).
        assert out["maintenanceAfterExit"] == {run_id: "held-refused"} and out["stops"] == []
        assert set(out["quarantineAfter"]) == {run_id}
    else:
        assert out["maintenanceAfterExit"] == {run_id: "closed-after-exit"}
        assert out["stops"] == ["exited"]  # the only close happened after the observed exit
        assert out["quarantineAfter"] == {}
    assert out["processes"] == "none"


def test_fake_child_unknown_ownership_refuses_rerun_activation(tmp_path, monkeypatch):
    """FAKE CHILD + SYNTHETIC fault injection: a run whose original child turns unknown fences the owner.

    Afterwards a rerun of an earlier completed run is refused by fresh admission before any claim, and a
    rerun of the unknown run itself is refused too. Nothing is started or signalled by PID.
    """
    fake_child(tmp_path, monkeypatch)

    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        completed = source_run(client, binding, "poll-and-irq", "fake-completed")
        fake_child(tmp_path, monkeypatch, delay="4")
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        ready = preflight(client, applied_project(client, build, "poll-and-irq"))
        accepted = start(client, ready, "fake-unknown")
        wait_run(client, accepted["runId"], lambda r: r["state"] == "running")
        owner = binding._owner
        context = owner.router.contexts[accepted["runId"]]
        context.child.observe = lambda: "unknown"  # SYNTHETIC: the pidfd/birth witness became invalid
        unknown = wait_run(client, accepted["runId"])
        before, claims = run_ids(app), dict(owner.ledger.entries)  # claims_used() refuses while fenced
        responses = {name: rerun(client, run_id, "rerun-" + name)
                     for name, run_id in (("completed", completed["runId"]), ("unknown", accepted["runId"]))}
        result = {"unknown": unknown, "owner": owner.describe(), "before": before, "after": run_ids(app),
                  "claims": (claims, dict(owner.ledger.entries)),
                  "responses": {k: (v.status_code, v.json()) for k, v in responses.items()}}
        # The stand-in sees the owner's published stop marker after its delay and exits by itself; the
        # test waits for that instead of signalling anything (the owner holds no proven authority).
        result["leftover"] = wait_for(lambda: live_descendants() == [] and "none", timeout=40)
        return result

    out = serving(tmp_path, monkeypatch, NONE_BUNDLE, body)
    assert out["unknown"]["cleanup"] == "unknown"
    assert out["owner"]["fence"] == ["RTL_OWNER_RECOVERY_REQUIRED", "RUN_OWNERSHIP_UNRESOLVED"]
    for name, (status, body) in out["responses"].items():
        assert status in (409, 422) and body["code"] == "ADMISSION_REJECTED", (name, body)
        assert any(d.get("code") == "RTL_OWNER_RECOVERY_REQUIRED" for d in body.get("diagnostics", [])), body
    assert out["after"] == out["before"] and out["claims"][0] == out["claims"][1]
    assert out["leftover"] == "none"


# =====================================================================================
# FAKE CHILD / SYNTHETIC: each refusal seam through the real driver and dispatch (review T9-01)
# =====================================================================================

def _counting(patch, service, name, calls):
    real = getattr(service, name)

    def counted(*args, **kwargs):
        calls[name] = calls.get(name, 0) + 1
        return real(*args, **kwargs)

    patch.setattr(service, name, counted)


@pytest.mark.parametrize("kind", ["existing-claim", "read-error"])
def test_fake_child_pre_start_read_refuses_and_fences_without_acting_on_the_claim(tmp_path, monkeypatch, kind):
    """FAKE CHILD + SYNTHETIC public read at the real RunDriver pre-start check.

    `existing-claim`: the service root reports a claim (SDK predecessor shape, state `unknown`) for the
    new run ID. `read-error`: the read fails with a non-not-found code (`MPX-RUNTIME-ROOT-CHANGED`).
    Either way no claim can be ruled out, so: no public start, no stop against the claim, no staging or
    process; the abandon path records the run ID `unresolved` and fences the owner (the documented
    conservative outcome). The refusal reason is retained by the owner.
    """
    fake_child(tmp_path, monkeypatch)
    from xverse.maestro.execution import ExecutionInputError

    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        source = source_run(client, binding, "poll-and-irq", "fake-source")
        owner = binding._owner
        service, known, calls = owner.service, {source["runId"]}, {}
        real_read = service.read

        def read(run_id):
            calls["read"] = calls.get("read", 0) + 1
            if run_id in known:
                return real_read(run_id)
            if kind == "read-error":
                raise ExecutionInputError("MPX-RUNTIME-ROOT-CHANGED")
            return {"runId": run_id, "state": "unknown", "stateVersion": 1, "cleanup": "unknown"}

        monkeypatch.setattr(service, "read", read)
        _counting(monkeypatch, service, "start", calls)
        _counting(monkeypatch, service, "stop", calls)
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        ready = preflight(client, applied_project(client, build, "poll-and-irq"))
        assert ready["status"] == "ready", ready["diagnostics"]
        run = wait_run(client, start(client, ready, "fake-" + kind)["runId"])
        return {"run": run, "owner": owner.describe(), "calls": calls, "processes": live_descendants(),
                "staging": (owner.staging_root / run["runId"]).exists(), "source": source}

    out = serving(tmp_path, monkeypatch, NONE_BUNDLE, body)
    run, owner, run_id = out["run"], out["owner"], out["run"]["runId"]
    assert run["state"] == "failed" and run["cleanup"] == "unknown" and run["reason"] == "RTL_OWNER_RECOVERY_REQUIRED"
    assert out["calls"].get("start", 0) == 0 and out["calls"].get("stop", 0) == 0 and out["calls"]["read"] >= 2
    assert not out["staging"] and out["processes"] == []
    assert owner["claims"] == {out["source"]["runId"]: "released", run_id: "unresolved"}
    assert owner["fence"] == ["RTL_OWNER_RECOVERY_REQUIRED", "RUN_OWNERSHIP_UNRESOLVED"]
    assert owner["refusals"][run_id] == ({"code": "RTL_FRESH_RUN_REQUIRED", "reason": "RUN_ALREADY_CLAIMED"}
                                         if kind == "existing-claim" else
                                         {"code": "MPX-RUNTIME-ROOT-CHANGED", "reason": "PRE_START_READ_FAILED"})


def test_fake_child_owner_refusals_through_real_dispatch(tmp_path, monkeypatch):
    """FAKE CHILD + SYNTHETIC pre-seeded identities, through the real driver and generic dispatch.

    1. Permit refusal inside the real RunDriver: no claim, ledger entry, start, staging or fence.
    2. The same backend run root dispatched again: refused as RUN_ID_REUSED; the adapter's cached
       admission is dropped (T9-09).
    3. An owner refusal via a real start surfaces as PROVIDER_TASK_PREPARATION_FAILED, nothing acquired,
       with the specific reason retained by the owner.
    4. A full fresh-run record (small injected cap) is reported by readiness, so preflight, rerun and a
       start from an earlier ready preflight are refused with RTL_FRESH_RUN_REQUIRED / record-full
       (ADMISSION_REJECTED, before dispatch); it is not a fence, and readiness recovers with the cap.
    """
    fake_child(tmp_path, monkeypatch)

    def body(app, client):
        runs = app.state.studio.runs
        binding = runs.installed_providers["renode.verilator"]
        source = source_run(client, binding, "poll-and-irq", "fake-source")
        owner, calls, out = binding._owner, {}, {"source": source}
        _counting(monkeypatch, owner.service, "start", calls)
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]

        # 1. permit refusal inside the real driver
        real_register = owner.register_permit

        def preseeded(run_id, permit):
            owner._permit_digests.add(permit.digest)  # SYNTHETIC: this permit identity was already granted
            return real_register(run_id, permit)

        monkeypatch.setattr(owner, "register_permit", preseeded)
        ready = preflight(client, applied_project(client, build, "poll-and-irq"))
        permit_run = wait_run(client, start(client, ready, "fake-permit")["runId"])
        monkeypatch.setattr(owner, "register_permit", real_register)
        out["permit"] = {"run": permit_run, "claims": dict(owner.ledger.entries), "starts": calls.get("start", 0),
                         "staging": (owner.staging_root / permit_run["runId"]).exists(), "fence": owner.fence,
                         "refusal": owner.refusals.get(permit_run["runId"])}

        # 2. the same backend-owned run root reaches the binding again
        with pytest.raises(Problem) as error:
            binding.prepare_backend_task(runs.directory(permit_run["runId"]))
        out["again"] = {"code": error.value.code, "admissions": list(binding._admissions),
                        "refusal": owner.refusals.get(permit_run["runId"]),
                        "contexts": list(owner.router.contexts)}

        # 3. owner refusal through a real start
        real_admit = owner.admit_fresh

        def reused_operation(admission, verified):
            owner._operations.setdefault(admission.operation_id, "run-elsewhere")  # SYNTHETIC reuse
            return real_admit(admission, verified)

        monkeypatch.setattr(owner, "admit_fresh", reused_operation)
        ready = preflight(client, applied_project(client, build, "poll-and-irq"))
        refused_run = wait_run(client, start(client, ready, "fake-operation")["runId"])
        monkeypatch.setattr(owner, "admit_fresh", real_admit)
        out["dispatch"] = {"run": refused_run, "claims": dict(owner.ledger.entries), "starts": calls.get("start", 0),
                           "staging": (owner.staging_root / refused_run["runId"]).exists(),
                           "admissions": list(binding._admissions), "refusal": owner.refusals.get(refused_run["runId"]),
                           "processes": live_descendants()}

        # 4. record full (small injected cap), then restored: a readiness fact, not a fence
        prepared = preflight(client, applied_project(client, build, "poll-and-irq"))
        monkeypatch.setattr(owner_module, "FRESH_RECORD_LIMIT", len(owner.fresh))
        blocked = preflight(client, applied_project(client, build, "poll-and-irq"))
        rerun_response = rerun(client, source["runId"], "rerun-record-full")
        late = client.post("/api/v1/runs", json={"snapshotId": prepared["snapshotId"],
                                                 "preflightId": prepared["preflightId"]},
                           headers={"Idempotency-Key": "fake-record-full"})
        late_run = wait_run(client, late.json()["runId"]) if late.status_code == 202 else None
        monkeypatch.setattr(owner_module, "FRESH_RECORD_LIMIT", 1024)
        out["full"] = {"blocked": blocked, "rerun": (rerun_response.status_code, rerun_response.json()),
                       "late": (late.status_code, late.json()), "lateRun": late_run,
                       "claims": dict(owner.ledger.entries), "starts": calls.get("start", 0),
                       "fence": owner.fence,
                       "after": preflight(client, applied_project(client, build, "poll-and-irq"))["status"]}
        return out

    out = serving(tmp_path, monkeypatch, NONE_BUNDLE, body)
    code = owner_module.FRESH_RUN_CODE
    source_id = out["source"]["runId"]
    permit = out["permit"]
    assert permit["run"]["state"] == "failed" and permit["run"]["cleanup"] == "complete"
    assert permit["run"]["reason"] == code
    assert permit["claims"] == {source_id: "released"} and permit["starts"] == 0
    assert not permit["staging"] and permit["fence"] is None
    assert permit["refusal"] == {"code": code, "reason": "PERMIT_REUSED"}
    again = out["again"]
    assert again["code"] == code and again["refusal"] == {"code": code, "reason": "RUN_ID_REUSED"}
    assert again["admissions"] == [] and again["contexts"] == []
    dispatch = out["dispatch"]
    assert dispatch["run"]["state"] == "failed" and dispatch["run"]["reason"] == "PROVIDER_TASK_PREPARATION_FAILED"
    assert dispatch["refusal"] == {"code": code, "reason": "START_OPERATION_REUSED"}
    assert dispatch["claims"] == {source_id: "released"} and dispatch["starts"] == 0
    assert not dispatch["staging"] and dispatch["admissions"] == [] and dispatch["processes"] == []
    full = out["full"]
    assert full["blocked"]["status"] == "blocked"
    assert any((d.get("code"), d.get("reason")) == (code, "record-full") for d in full["blocked"]["diagnostics"])
    assert full["blocked"]["readiness"]["resources"]["status"] == "blocked"
    status, body = full["rerun"]
    assert status in (409, 422) and body["code"] == "ADMISSION_REJECTED"
    assert any((d.get("code"), d.get("reason")) == (code, "record-full") for d in body["diagnostics"]), body
    late_status, late_body = full["late"]
    # Start re-checks current readiness, so a preflight made before the record filled is refused at HTTP.
    assert (late_status, late_body["code"]) == (422, "ADMISSION_REJECTED") and full["lateRun"] is None
    assert any((d.get("code"), d.get("reason")) == (code, "record-full") for d in late_body["diagnostics"])
    assert full["claims"] == {source_id: "released"} and full["starts"] == 0
    assert full["fence"] is None and full["after"] == "ready"


@pytest.mark.parametrize("damage", ["file-changed", "row-changed", "file-missing"])
def test_fake_child_rerun_of_a_tampered_or_missing_source_snapshot_is_refused(tmp_path, monkeypatch, damage):
    """FAKE CHILD source run; SYNTHETIC damage to its retained frozen snapshot (review T9-06).

    The installed-provider branch of the generic rerun path refuses with SNAPSHOT_INTEGRITY before any
    preflight: no new snapshot, run, operation, claim or process.
    """
    fake_child(tmp_path, monkeypatch)

    def body(app, client):
        runs = app.state.studio.runs
        binding = runs.installed_providers["renode.verilator"]
        source = source_run(client, binding, "poll-and-irq", "fake-source")
        snapshot_id = source["snapshotId"]
        path = runs.store.root / "snapshots" / snapshot_id / "snapshot.json"
        if damage == "file-changed":
            data = writable(path).read_bytes()
            path.write_bytes(data.replace(b'"providerId":"renode.verilator"', b'"providerId":"renode.verilatoR"', 1))
        elif damage == "row-changed":
            row = runs.store.get("snapshot", snapshot_id)
            row["createdAt"] = row["createdAt"] + 1
            runs.store.put("snapshot", snapshot_id, row)
        else:
            writable(path).unlink()
        snapshots = sorted(p.name for p in (runs.store.root / "snapshots").iterdir())
        before = (run_ids(app), len(runs.store.all("operation")), binding.claims_used(), snapshots)
        response = rerun(client, source["runId"], "rerun-" + damage)
        after = (run_ids(app), len(runs.store.all("operation")), binding.claims_used(),
                 sorted(p.name for p in (runs.store.root / "snapshots").iterdir()))
        return {"response": (response.status_code, response.json()), "before": before, "after": after,
                "processes": live_descendants()}

    out = serving(tmp_path, monkeypatch, NONE_BUNDLE, body)
    status, body = out["response"]
    assert (status, body["code"]) == (422, "SNAPSHOT_INTEGRITY"), body
    assert out["after"] == out["before"] and out["processes"] == []
