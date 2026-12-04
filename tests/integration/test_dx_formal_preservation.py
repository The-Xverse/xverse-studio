"""DX-T004 FP-01, FP-02, FP-04: the 024 formal lane is preserved under the DX package and launcher.

FP-03 and XS-01..XS-07 are written by DX-T006. The launches here are the real launchers run in-process while
they hold the data-root anchor (`uvicorn.run` replaced by a body driving the app through TestClient, the
pattern of the 024 integration tests); FP-02 phase A performs one native `poll-and-irq` formal run.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

import dx_native as N

from xverse_studio.blueprints import rtl_cosim
from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.providers.descriptors import UnavailableProvider
from xverse_studio.providers.renode_verilator import install_from_launcher as formal_install
from xverse_studio.providers.renode_verilator import installation
from xverse_studio.xdl import PLATFORM_REVISION
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

REPO = Path(__file__).resolve().parents[2]
# E-37: independently recorded on the Studio 002 predecessor with the Studio 001 ownership repair.
PRE_DX = REPO / "evidence/studio/003-virtual-silicon-dx/dx-t011-e38-public-formal-identity.json"
FORMAL_FILES = ["tests/contract/test_renode_verilator_admission.py", "tests/contract/test_renode_verilator_owner.py",
                "tests/contract/test_renode_verilator_preparation.py",
                "tests/integration/test_renode_verilator_execution.py",
                "tests/integration/test_hardware_verification_evidence.py"]
PORT = 18765
ORIGIN = f"http://127.0.0.1:{PORT}"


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


def C(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def formal_args(data):
    return ["--data-dir", str(data), "--port", str(PORT), "--renode-root", str(env_path("RENODE_ROOT")),
            "--rtl-reference-bundle", str(env_path("RTL_BUNDLE")), "--rtl-trust-record",
            str(env_path("RTL_TRUST_CANDIDATE"))]


def dev_args(tmp_path):
    manifest = (env_path("DX_HDK") / "hdk-manifest.json").read_bytes()
    bwrap = env_path("DX_BWRAP")
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps({
        "schemaVersion": "xverse.dx-policy/1.0", "policyId": "dx.test-host", "principalUid": os.geteuid(),
        "allowedHdks": [{"hdkId": "m55-apb3-reference-hdk", "version": hdk_version(), "manifestDigest": H(manifest)}],
        "firmware": {"maxElfBytes": 4194304, "maxAdmittedFirmware": 256, "maxStoreBytes": 1073741824},
        "run": {"enabled": True, "maxVirtualDurationNs": 1000000000, "maxWallTimeoutSeconds": 120},
        "debug": {"enabled": True, "maxLeaseSeconds": 3540, "maxAttachTimeoutSeconds": 120,
                  "allowMmioDebuggerReads": True},
        "sandbox": {"bwrapPath": str(bwrap), "bwrapSha256": H(bwrap.read_bytes())}, "runtimeRoots": {"keep": 16}}))
    return ["--dx-renode-root", str(env_path("RENODE_ROOT")), "--dx-hdk", str(env_path("DX_HDK")),
            "--dx-hdk-trust", str(env_path("DX_HDK_TRUST")), "--dx-policy", str(policy)]


def serving(monkeypatch, data, body, *, dx_argv=None):
    """Run `body(app, client)` inside the real launcher (Studio's or the DX one) while it owns the root."""
    from xverse_studio.host import launcher

    result = {}

    def serve(app, **_options):
        token = json.loads((data / "bootstrap.json").read_text())["bootstrapToken"]
        client = TestClient(app, base_url=ORIGIN)
        client.headers["Origin"] = ORIGIN
        response = client.post("/api/v1/session", json={"bootstrapToken": token})
        assert response.status_code == 200, response.text
        client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
        with client:
            result["value"] = body(app, client)

    monkeypatch.setattr(launcher.uvicorn, "run", serve)
    if dx_argv is None:
        monkeypatch.setattr(sys, "argv", ["xverse-studio", *formal_args(data)])
        launcher.main()
    else:
        from xverse_studio_dx import launcher as dx_launcher

        assert dx_launcher.main(dx_argv) == 0
    return result["value"]


def formal_project(client, build, case_id):
    response = client.post("/api/v1/projects", json={"name": "rtl reference", "blueprintRef": "m55-rtl-reference"})
    assert response.status_code == 201, response.text
    project = response.json()
    by_path = {d["path"]: (doc_id, d) for doc_id, d in project["documents"].items()}
    resources = {key: json.loads(by_path["xdl/" + name][1]["content"]) for key, name in rtl_cosim.FILENAMES.items()}
    applied = rtl_cosim.apply_enrolled_build(resources, build, case_id)
    for key in ("deployment", "scenario"):
        doc_id = by_path["xdl/" + rtl_cosim.FILENAMES[key]][0]
        response = client.put(f"/api/v1/projects/{project['projectId']}/documents/{doc_id}",
                              json={"content": rtl_cosim.serialize(applied[key]), "format": "json"},
                              headers={"If-Match": f'"{project["revision"]}"'})
        assert response.status_code == 200, response.text
        project = response.json()
    return project


def preflight(client, project):
    response = client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                           json={"revision": project["revision"], "providerId": "renode.verilator"})
    assert response.status_code == 200, response.text
    return response.json()


def formal_descriptor(client):
    items = {item["providerId"]: item for item in client.get("/api/v1/providers").json()["items"]}
    return items["renode.verilator"]


def readiness_facts(value):
    return {"status": value["status"], "readiness": value["readiness"],
            "diagnostics": sorted((d["code"], d.get("reason")) for d in value["diagnostics"]),
            "dimensions": value["dimensions"]}


# -- FP-01 --------------------------------------------------------------------------------------------

def test_fp01_unchanged_formal_test_files_pass_with_nothing_skipped(tmp_path):
    for name in FORMAL_FILES:
        assert (REPO / name).is_file(), name
    studio_base = json.loads(PRE_DX.read_bytes())["studioCommit"]
    unchanged = subprocess.run(["git", "-C", str(REPO), "diff", "--quiet", studio_base,
                                "--", *FORMAL_FILES], timeout=60)
    assert unchanged.returncode == 0
    result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rs",
                             f"--basetemp={tmp_path / 'formal'}", *FORMAL_FILES], cwd=REPO, capture_output=True,
                            text=True, timeout=3600, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    summary = result.stdout.strip().splitlines()[-1]
    print("FP-01 formal selection:", summary)
    assert result.returncode == 0, result.stdout[-4000:]
    assert re.fullmatch(r"\d+ passed(, \d+ warnings?)? in [\d.]+s( \([\d:]+\))?", summary.strip("= ")), summary
    assert "skipped" not in summary and "failed" not in summary and "error" not in summary


# -- FP-02 --------------------------------------------------------------------------------------------

def test_fp02_formal_identity_and_readiness_are_preserved_under_the_dx_launcher(tmp_path, monkeypatch):
    # (1) The installed formal implementationDigest equals the independently recorded predecessor.
    record = json.loads(PRE_DX.read_bytes())
    current = installation.object_digest(installation.implementation_preimage(PLATFORM_REVISION,
                                                                              installation.implementation_files()))
    assert current == record["implementationDigest"] and PLATFORM_REVISION == record["platformRevision"]
    data = tmp_path / "data"

    # Phase A: xverse-studio, one native poll-and-irq run.
    def phase_a(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        project = formal_project(client, build, "poll-and-irq")
        ready = preflight(client, project)
        assert ready["status"] == "ready", ready["diagnostics"]
        started = client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"],
                                                    "preflightId": ready["preflightId"]},
                              headers={"Idempotency-Key": "fp02-a"})
        assert started.status_code == 202, started.text
        end = time.monotonic() + 120
        while time.monotonic() < end:
            run = client.get(f"/api/v1/runs/{started.json()['runId']}").json()
            if run["state"] in ("stopped", "failed"):
                break
            time.sleep(0.1)
        assert run["state"] == "stopped" and run["cleanup"] == "complete", run
        descriptor = formal_descriptor(client)
        return {"projectId": project["projectId"], "installationDigest": descriptor["installationDigest"],
                "implementationDigest": descriptor["implementationDigest"]}

    a = serving(monkeypatch, data, phase_a)
    assert a["implementationDigest"] == record["implementationDigest"]

    def facts(_app, client):
        project = client.get(f"/api/v1/projects/{a['projectId']}").json()
        return formal_descriptor(client), readiness_facts(preflight(client, project))

    # Phase B: relaunch xverse-studio (the existing 024 post-restart fence applies).
    b_descriptor, b = serving(monkeypatch, data, facts)
    assert b["status"] == "blocked"
    # The 024 post-restart fence (prior claims not retired) surfaces as the owner-recovery refusal.
    assert ("RTL_OWNER_RECOVERY_REQUIRED", "OWNER_UNAVAILABLE") in b["diagnostics"]
    # Phase C: relaunch xverse-studio-dx with the same formal paths + --dx-* + --local-client.
    credential = tmp_path / "cred"
    credential.mkdir(mode=0o700)
    c_descriptor, c = serving(monkeypatch, data, facts, dx_argv=[*formal_args(data), *dev_args(tmp_path),
                                                                 "--local-client", "--local-client-dir",
                                                                 str(credential)])
    assert c_descriptor["installationDigest"] == a["installationDigest"] == b_descriptor["installationDigest"]
    assert c_descriptor["implementationDigest"] == a["implementationDigest"]
    assert c == b


# -- FP-04 --------------------------------------------------------------------------------------------

def test_fp04_formal_enrollment_refuses_a_bundle_with_a_replaced_firmware(tmp_path):
    bundle = tmp_path / "bundle"
    shutil.copytree(env_path("RTL_BUNDLE"), bundle)
    developer = bytearray((bundle / "firmware.elf").read_bytes())
    developer[-1] ^= 0xFF  # a different (developer) ELF under the same name
    (bundle / "firmware.elf").write_bytes(bytes(developer))
    raw = (bundle / "bundle-manifest.json").read_bytes()
    manifest = json.loads(raw)
    for entry in manifest["files"]:
        if entry["path"] == "firmware.elf":
            entry["sha256"], entry["sizeBytes"] = H(bytes(developer)), len(developer)
    (bundle / "bundle-manifest.json").write_bytes(C(manifest) if raw == C(json.loads(raw)) else
                                                  json.dumps(manifest, indent=2).encode())
    with prepare_root(tmp_path / "data") as prepared, own_root(prepared) as anchor:
        refused = formal_install(anchor, renode_root=env_path("RENODE_ROOT"), bundle_root=bundle,
                                 trust_record=env_path("RTL_TRUST_CANDIDATE"), report=lambda _m: None)
        accepted = formal_install(anchor, renode_root=env_path("RENODE_ROOT"), bundle_root=env_path("RTL_BUNDLE"),
                                  trust_record=env_path("RTL_TRUST_CANDIDATE"), report=lambda _m: None)
    assert type(refused) is UnavailableProvider
    assert refused.descriptor()["available"] is False and refused.descriptor()["providerId"] == "renode.verilator"
    assert accepted.descriptor()["available"] is True


# -- DX-T006: FP-03 and XS-01..XS-07 (real launcher subprocesses, HTTP only) ---------------------------



def formal_trio():
    return ["--renode-root", str(env_path("RENODE_ROOT")), "--rtl-reference-bundle", str(env_path("RTL_BUNDLE")),
            "--rtl-trust-record", str(env_path("RTL_TRUST_CANDIDATE"))]


@pytest.fixture
def no_survivors():
    N.LAUNCHED.clear()
    yield
    for launched in list(N.LAUNCHED):
        if launched.process.poll() is None:
            launched.stop(signal.SIGTERM, timeout=30)
    assert N.reap_survivors() == 0


@pytest.fixture(scope="module")
def fw():
    paths = N.firmware()
    return {name: path.read_bytes() for name, path in paths.items()} | {"paths": paths}


def http_formal_project(launched, case_id, name="rtl reference"):
    providers = {item["providerId"]: item for item in launched.get("/api/v1/providers")[1]["items"]}
    build = providers["renode.verilator"]["hardwareVerification"]["enrolledBuilds"][0]
    code, project = launched.request("POST", "/api/v1/projects", {"name": name, "blueprintRef": "m55-rtl-reference"})
    assert code == 201, project
    by_path = {d["path"]: (doc_id, d) for doc_id, d in project["documents"].items()}
    resources = {key: json.loads(by_path["xdl/" + file][1]["content"]) for key, file in rtl_cosim.FILENAMES.items()}
    applied = rtl_cosim.apply_enrolled_build(resources, build, case_id)
    for key in ("deployment", "scenario"):
        doc_id = by_path["xdl/" + rtl_cosim.FILENAMES[key]][0]
        code, project = launched.request("PUT", f"/api/v1/projects/{project['projectId']}/documents/{doc_id}",
                                         {"content": rtl_cosim.serialize(applied[key]), "format": "json"},
                                         {"If-Match": f'"{project["revision"]}"'})
        assert code == 200, project
    return project


def http_preflight(launched, project, provider="renode.verilator"):
    code, value = launched.request("POST", f"/api/v1/projects/{project['projectId']}/preflights",
                                   {"revision": project["revision"], "providerId": provider})
    assert code == 200, value
    return value


def http_formal_run(launched, case_id, *, inspect_child=False):
    project = http_formal_project(launched, case_id, name="rtl " + case_id)
    ready = http_preflight(launched, project)
    assert ready["status"] == "ready", ready["diagnostics"]
    code, started = launched.request("POST", "/api/v1/runs", {"snapshotId": ready["snapshotId"],
                                                             "preflightId": ready["preflightId"]},
                                     {"Idempotency-Key": "formal-" + case_id})
    assert code == 202, started
    sockets = []
    end = time.monotonic() + 120
    while time.monotonic() < end:
        if inspect_child:
            for child in launched.descendants():
                try:
                    if child.name() == "renode":
                        fds = [os.readlink(f"/proc/{child.pid}/fd/{fd}") for fd in os.listdir(f"/proc/{child.pid}/fd")]
                        sockets.append([fd for fd in fds if fd.startswith("socket:")])
                except (OSError, Exception):
                    continue
        run = launched.run(started["runId"])
        if run["state"] in ("stopped", "failed") and run.get("cleanup") != "in_progress":
            break
        time.sleep(0.05)
    return started["runId"], ready, sockets


def test_fp03_formal_oracle_on_a_fresh_root_under_the_dx_launcher(tmp_path, no_survivors):
    launched = N.Launcher(tmp_path / "rf", extra=formal_trio()).wait_up()
    assert launched.status()["available"] is True
    positive, _ready, sockets = http_formal_run(launched, "poll-and-irq", inspect_child=True)
    result = launched.get(f"/api/v1/runs/{positive}/hardware-result")[1]
    assert (result["firmwareVerdict"], result["caseAssessment"]) == ("pass", "pass"), result
    negative, _ready, more = http_formal_run(launched, "irq-disconnected", inspect_child=True)
    result = launched.get(f"/api/v1/runs/{negative}/hardware-result")[1]
    assert (result["firmwareVerdict"], result["caseAssessment"]) == ("fail", "pass"), result
    raw = result["capture"]["data"]["snapshots"][1]["raw"]
    assert (raw["verdictWord"], raw["irqCount"], raw["mailboxResult"], raw["stage"]) == (0xBAD00008, 0, 1, 6)
    inspected = sockets + more
    assert inspected and all(item == [] for item in inspected)  # the formal child holds no socket
    launched.stop()


def dev_run(launched, fw, name="firmware-v1"):
    run_id, _p = launched.session(fw[name], N.RUN)
    final = launched.wait_terminal(run_id, timeout=90)
    assert final["stopReason"] == "run-completed", final
    return run_id


@pytest.fixture(scope="module")
def both_lanes(tmp_path_factory, fw):
    """One launcher with the formal trio and the dev lane on a fresh root: one formal and one dev run."""
    N.LAUNCHED.clear()
    launched = N.Launcher(tmp_path_factory.mktemp("xs") / "rf", extra=formal_trio()).wait_up()
    formal, ready, _sockets = http_formal_run(launched, "poll-and-irq")
    dev = dev_run(launched, fw)
    yield {"launcher": launched, "formal": formal, "formalReady": ready, "dev": dev}
    launched.stop()
    assert N.reap_survivors() == 0


def test_xs01_evaluations_and_assessment_support_unsupported_for_dev(both_lanes):
    launched, dev = both_lanes["launcher"], both_lanes["dev"]
    code, support = launched.get(f"/api/v1/runs/{dev}/assessment-support")
    assert code == 200 and support["status"] == "unsupported" and "mapping" not in support, support
    run = launched.run(dev)
    code, value = launched.request("POST", f"/api/v1/runs/{dev}/evaluations",
                                   {"snapshotId": run["snapshotId"], "definitionRef": "x", "definitionDigest":
                                    "sha256:" + "0" * 64, "evidenceRefs": []}, {"Idempotency-Key": "xs01"})
    assert code >= 400, value


def test_xs02_campaigns_refuse_a_dev_snapshot(both_lanes):
    launched, dev = both_lanes["launcher"], both_lanes["dev"]
    run = launched.run(dev)
    code, value = launched.request("POST", "/api/v1/campaigns/preview",
                                   {"snapshotId": run["snapshotId"], "matrix": {"x": [1]}, "budget": {}})
    assert code >= 400, value


def test_xs03_formal_versus_dev_comparison_labels_only_the_provider_identity(both_lanes):
    launched = both_lanes["launcher"]
    code, value = launched.request("POST", "/api/v1/comparisons", {"leftRunId": both_lanes["formal"],
                                                                  "rightRunId": both_lanes["dev"]})
    assert code == 200, value
    text = json.dumps(value)
    identity = [item for item in value["configuration"] if item.get("field") == "providerIdentity"]
    assert identity and identity[0]["status"] == "different", identity
    right = json.dumps(identity[0])
    assert "renode.verilator.dev" in right and "exploratory_developer" in right
    assert "firmwareVerdict" not in text and "caseAssessment" not in text
    for side in ("left", "right"):
        block = value.get(side, {}).get("identity", value.get("identity", {}).get(side, {}))
        assert "providerId" not in json.dumps(block)


def test_xs04_reruns_are_disabled_for_dev_runs(both_lanes):
    launched, dev = both_lanes["launcher"], both_lanes["dev"]
    code, value = launched.request("POST", f"/api/v1/runs/{dev}/reruns", {}, {"Idempotency-Key": "xs04"})
    assert code >= 400, value


def test_xs05_export_report_carries_the_exploratory_scope(both_lanes):
    import io
    import zipfile

    launched, dev = both_lanes["launcher"], both_lanes["dev"]
    code, accepted = launched.request("POST", f"/api/v1/runs/{dev}/exports", None, {"Idempotency-Key": "xs05"})
    assert code == 202, accepted
    connection = __import__("http.client").client.HTTPConnection("127.0.0.1", launched.port, timeout=30)
    end = time.monotonic() + 60
    data = None
    while time.monotonic() < end:
        connection.request("GET", f"/api/v1/exports/{accepted['operationId']}",
                           headers={"Host": f"127.0.0.1:{launched.port}", "Cookie": "studio_session=" + launched.cookie})
        response = connection.getresponse()
        body = response.read()
        if response.status == 200 and body[:2] == b"PK":
            data = body
            break
        time.sleep(0.2)
    connection.close()
    assert data is not None
    archive = zipfile.ZipFile(io.BytesIO(data))
    report = json.loads(archive.read("report.json"))
    assert report["evidenceScope"] == "exploratory_developer"
    names = archive.namelist()
    assert not any(name.endswith((".elf", ".so")) or ".dx.argus" in name for name in names), names


def test_xs06_failed_dev_session_never_makes_a_formal_preflight_stale(tmp_path, fw, no_survivors):
    launched = N.Launcher(tmp_path / "rf", extra=formal_trio()).wait_up()
    project = http_formal_project(launched, "poll-and-irq")
    ready = http_preflight(launched, project)
    assert ready["status"] == "ready"
    # A dev session that fails at startup: its workspace key directory holds a foreign file (unsafe).
    key = N.workspace_key()
    foreign = Path(launched.status()["socketBase"]) / "xverse-dx" / key
    # E-35 (5): in an isolated runtime directory the private `xverse-dx` parent may not exist yet; create it 0700 as the
    # launcher would (mkdir(parents=True) would create it with the default mode and make the whole base unsafe).
    foreign.parent.mkdir(mode=0o700, exist_ok=True)
    foreign.mkdir(mode=0o700)
    (foreign / "note.txt").write_text("foreign")
    try:
        dev_id, _p = launched.session(fw["firmware-v1"], N.debug_session(key))
        failed = launched.wait_terminal(dev_id)
        assert failed["state"] == "failed" and "RTL_DEV_SESSION_PATH_UNSAFE" in failed["reasonCodes"]
    finally:
        shutil.rmtree(foreign, ignore_errors=True)
    code, formal = launched.request("POST", "/api/v1/runs", {"snapshotId": ready["snapshotId"],
                                                            "preflightId": ready["preflightId"]},
                                    {"Idempotency-Key": "xs06-formal"})
    assert code == 202, formal  # not PREFLIGHT_STALE: the capability digest did not change
    end = time.monotonic() + 120
    while launched.run(formal["runId"])["state"] not in ("stopped", "failed") and time.monotonic() < end:
        time.sleep(0.1)
    assert launched.run(formal["runId"])["state"] == "stopped"
    launched.stop()


def test_xs07_capability_digest_across_launchers(tmp_path, fw, no_survivors):
    """(a) xverse-studio, (b) DX without --dx-*, (c) DX with the dev lane, (d) after a policy edit, (e) after an
    HDK change. All five launches share one data root that never holds a formal run (only preflights), so the
    024 post-restart fence does not apply. Deviation DX-T006-D3: a generic comparison of formal *runs* from (a)
    and (c) would need two formal runs on one root across a restart, which the 024 fence (FU-1) refuses; the
    comparison is therefore made on the frozen preflights (every formal fact equal, capabilityDigest different)."""
    def digest_of(launched):
        project = http_formal_project(launched, "poll-and-irq")
        ready = http_preflight(launched, project)
        assert ready["status"] == "ready", ready["diagnostics"]
        return frozen(ready)

    data = tmp_path / "root"
    values = {"a": plain_studio_digest(tmp_path / "a", data)}  # the unchanged xverse-studio launcher
    b = N.Launcher(tmp_path / "b", data=data, dev=False, extra=formal_trio()).wait_up()
    values["b"] = digest_of(b)
    b.stop()
    c = N.Launcher(tmp_path / "c", data=data, extra=formal_trio()).wait_up()
    values["c"] = digest_of(c)
    c.stop()
    edited = N.write_policy(tmp_path / "policy-d.json", run={"enabled": True, "maxVirtualDurationNs": 900000000,
                                                            "maxWallTimeoutSeconds": 100})
    d = N.Launcher(tmp_path / "d", data=data, policy=edited, extra=formal_trio()).wait_up()
    values["d"] = digest_of(d)
    d.stop()
    # HDK change: the HDK under test ($DX_HDK; 1.1.0 since DX-T010) re-staged at another path; this checks that
    # HDK-location changes leave the capability digest unchanged.
    hdk = tmp_path / "hdk-copy"
    shutil.copytree(env_path("DX_HDK"), hdk)
    policy = N.write_policy(tmp_path / "policy-e.json")
    e = N.Launcher(tmp_path / "e", data=data, dev=False, extra=formal_trio() + [
        "--dx-renode-root", str(env_path("RENODE_ROOT")), "--dx-hdk", str(hdk), "--dx-hdk-trust",
        str(env_path("DX_HDK_TRUST")), "--dx-policy", str(policy)]).wait_up()
    values["e"] = digest_of(e)
    e.stop()
    print("XS-07", json.dumps({key: value[0] for key, value in values.items()}))
    assert values["a"][0] == values["b"][0]
    assert values["c"][0] == values["d"][0] == values["e"][0]
    assert values["a"][0] != values["c"][0]
    # Every formal configuration fact of the frozen preflight is equal between (a) and (c).
    assert values["a"][1:] == values["c"][1:]


def frozen(ready):
    identity = {key: value for key, value in ready["providerIdentity"].items()}
    return (ready["capabilityDigest"], ready["planDigest"], ready["semanticDigest"],
            json.dumps(identity, sort_keys=True), ready["providerId"])


def plain_studio_digest(base, data):
    import http.client as client
    import subprocess as sp

    base.mkdir(parents=True)
    port = N.free_port()
    process = sp.Popen([str(N.BIN / "xverse-studio"), "--data-dir", str(data), "--port", str(port),
                        *formal_trio()], stdout=sp.PIPE, stderr=sp.PIPE)
    try:
        end = time.monotonic() + 60
        while not (data / "bootstrap.json").exists() and time.monotonic() < end:
            time.sleep(0.05)
        launched = N.Launcher.__new__(N.Launcher)
        launched.port, launched.data, launched.cookie, launched.csrf = port, data, None, None
        for _attempt in range(200):
            try:
                connection = client.HTTPConnection("127.0.0.1", port, timeout=5)
                token = json.loads((data / "bootstrap.json").read_text())["bootstrapToken"]
                connection.request("POST", "/api/v1/session", body=json.dumps({"bootstrapToken": token}),
                                   headers={"Host": f"127.0.0.1:{port}", "Origin": f"http://127.0.0.1:{port}",
                                            "Content-Type": "application/json"})
                response = connection.getresponse()
                body = json.loads(response.read())
                launched.cookie = response.getheader("set-cookie").split(";")[0].split("=", 1)[1]
                launched.csrf = body["csrfToken"]
                break
            except OSError:
                time.sleep(0.05)
        project = http_formal_project(launched, "poll-and-irq")
        ready = http_preflight(launched, project)
        assert ready["status"] == "ready", ready["diagnostics"]
        return frozen(ready)
    finally:
        process.terminate()
        process.communicate(timeout=30)
