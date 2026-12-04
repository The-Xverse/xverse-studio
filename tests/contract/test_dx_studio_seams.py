"""DX-T004 CN-01..CN-11: private Studio seams DX relies on (design.md 7.13), pinned with exact messages.

Successor r3 adds CN-12 (erratum E-14, review X4R2-06): Studio's `idempotency` table and the canonical result
encoding that the DX firmware-retention apply reads (`_recorded`) and rewrites (final outcomes)."""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import os
import re
from pathlib import Path
import sqlite3
import subprocess
import sys
import textwrap

import pytest
from fastapi.testclient import TestClient

import xverse_studio.api.app as studio_app
import xverse_studio.host.launcher as studio_launcher
import xverse_studio.runs.service as run_service
from xverse_studio.storage.core import Store
from xverse_studio_dx.launcher import STUDIO_OPTIONS
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

REPO = Path(__file__).resolve().parents[2]
BIN = Path(sys.executable).parent


def seam(identifier, name):
    return f"DX seam changed: {identifier} {name} — re-review 025 before using this Studio revision"


def env_path(name):
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"test environment variable {name} is not set (source the DX test environment file)")
    return Path(value)


def function_tree(function):
    return ast.parse(textwrap.dedent(inspect.getsource(function)))


def calls(tree, owner, attribute):
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == attribute and isinstance(node.func.value, ast.Name) and node.func.value.id == owner]


def signed_in(tmp_path):
    app = studio_app.create_app(tmp_path / "data", allowed_hosts=["testserver"], bootstrap_token="t")
    client = TestClient(app, base_url="http://testserver")
    client.headers["Origin"] = "http://testserver"
    login = client.post("/api/v1/session", json={"bootstrapToken": "t"})
    return app, client, login


def test_cn01_owned_main_imports_create_app_at_call_time_and_main_takes_no_arguments():
    message = seam("CN-01", "launcher create_app hand-off")
    tree = function_tree(studio_launcher._owned_main)
    imports = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
               and node.module == "xverse_studio.api.app" and [a.name for a in node.names] == ["create_app"]]
    assert imports, message
    assert not hasattr(studio_launcher, "create_app"), message
    assert list(inspect.signature(studio_launcher.main).parameters) == [], message


def test_cn02_launcher_calls_uvicorn_run_through_the_module_attribute_and_default_root_exists():
    message = seam("CN-02", "uvicorn.run module attribute")
    assert calls(function_tree(studio_launcher._owned_main), "uvicorn", "run"), message
    assert studio_launcher.uvicorn.__name__ == "uvicorn", message
    assert callable(getattr(studio_launcher, "default_root", None)), message


def test_cn03_web_catch_all_is_the_last_route(tmp_path):
    message = seam("CN-03", "web catch-all route")
    app = studio_app.create_app(tmp_path / "data", allowed_hosts=["testserver"])
    assert getattr(app.router.routes[-1], "path", None) == "/{path:path}", message
    assert [getattr(r, "path", None) for r in app.router.routes].count("/{path:path}") == 1, message


def test_cn04_store_table_session_record_and_cookie(tmp_path):
    message = seam("CN-04", "session store and cookie")
    _app, client, login = signed_in(tmp_path)
    with client:
        assert login.status_code == 200, message
        cookie = login.headers["set-cookie"]
        for attribute in ("HttpOnly", "Max-Age=86400", "Path=/", "SameSite=strict"):
            assert attribute.lower() in cookie.lower(), message
        token = client.cookies.get("studio_session")
        with sqlite3.connect(tmp_path / "data" / "studio.sqlite") as db:
            columns = [row[1] for row in db.execute("PRAGMA table_info(records)")]
            body = db.execute("SELECT body FROM records WHERE kind='session' AND id=?",
                              (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        assert columns == ["kind", "id", "body"], message
        assert body is not None and set(json.loads(body[0])) == {"csrfToken", "expiresAt"}, message
        problem = client.post("/api/v1/projects", json={"name": "x"}, headers={"X-CSRF-Token": "bad"}).json()
        assert {"code", "message", "requestId", "retryable"} <= set(problem), message


def test_cn05_boundary_session_only_under_api_exact_origin_and_security_headers(tmp_path):
    message = seam("CN-05", "boundary middleware")
    app, client, _login = signed_in(tmp_path)
    with TestClient(app, base_url="http://testserver") as anonymous:
        assert anonymous.get("/api/v1/projects").status_code == 401, message
        outside = anonymous.get("/not-api")
        assert outside.status_code != 401, message
        assert anonymous.post("/not-api", headers={"Origin": "http://evil.example"}).status_code == 403, message
        assert anonymous.post("/not-api").status_code == 403, message
        assert anonymous.post("/not-api", headers={"Origin": "null"}).status_code == 403, message
        assert outside.headers.get("referrer-policy") == "no-referrer", message
        assert "script-src 'self'" in outside.headers.get("content-security-policy", ""), message


def test_cn06_formal_descriptor_enrollment_extension_and_formal_ledger_format(tmp_path):
    message = seam("CN-06", "formal descriptor and ledger")
    from xverse_studio.host.ownership import own_root, prepare_root
    from xverse_studio.providers.renode_verilator import install_from_launcher
    from xverse_studio.providers.renode_verilator import owner as formal_owner

    with prepare_root(tmp_path / "data") as prepared, own_root(prepared) as anchor:
        binding = install_from_launcher(anchor, renode_root=env_path("RENODE_ROOT"),
                                        bundle_root=env_path("RTL_BUNDLE"), trust_record=env_path("RTL_TRUST_CANDIDATE"),
                                        report=lambda _m: None)
    descriptor = binding.descriptor()
    builds = descriptor["hardwareVerification"]["enrolledBuilds"]
    assert builds, message
    for build in builds:
        assert {"enrollmentId", "firmwareArtifact", "modelArtifact", "buildReceipt"} <= set(build), message
        for key in ("firmwareArtifact", "modelArtifact", "buildReceipt"):
            assert {"uri", "sha256"} <= set(build[key]), message
    assert formal_owner.LEDGER_SCHEMA == "xverse.rtl-owner-claims/1.0", message
    assert formal_owner.RUNTIME_PARTS == ("platform-runtime", "renode.verilator"), message
    source = inspect.getsource(formal_owner.ClaimLedger)
    assert '"claims"' in source and "owner-claims.json" in inspect.getsource(formal_owner), message


def test_cn07_studio_help_option_set_and_formal_trio_all_or_none(tmp_path):
    message = seam("CN-07", "launcher option set")
    result = subprocess.run([str(BIN / "xverse-studio"), "--help"], capture_output=True, text=True, timeout=60)
    found = set()
    for first, second in re.findall(r"^  (-[-a-z]+)(?: [A-Z_]+)?(?:, (-[-a-z]+))?", result.stdout, re.M):
        found.update(option for option in (first, second) if option)
    assert result.returncode == 0 and found == set(STUDIO_OPTIONS), (message, sorted(found))
    assert {"--data-dir", "--port"} <= set(STUDIO_OPTIONS), message
    partial = subprocess.run([str(BIN / "xverse-studio"), "--data-dir", str(tmp_path / "d"), "--renode-root",
                              str(tmp_path)], capture_output=True, text=True, timeout=60)
    assert partial.returncode == 2, message
    assert "--renode-root, --rtl-reference-bundle and --rtl-trust-record must be selected together." in partial.stderr, \
        message


class _Recorder:
    controls = ()
    installation = {}

    def __init__(self):
        self.closed = 0

    def descriptor(self):
        raise RuntimeError("not described")

    def readiness(self, *_args):
        raise AssertionError()

    def close_backend_owner(self):
        self.closed += 1
        return True


def test_cn08_lifespan_shutdown_cancels_then_closes_every_binding(tmp_path):
    message = seam("CN-08", "lifespan shutdown order")
    recorder = _Recorder()
    app = studio_app.create_app(tmp_path / "data", allowed_hosts=["testserver"],
                                installed_providers={"test.recorder": recorder})
    with TestClient(app, base_url="http://testserver"):
        assert recorder.closed == 0, message
    assert recorder.closed == 1, message
    tree = function_tree(run_service.Runs.shutdown)
    order = [node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr in ("command", "close_backend_owner")]
    source = inspect.getsource(run_service.Runs.shutdown)
    assert source.index('"cancel"') < source.index("close_backend_owner"), message
    assert "unknown" in run_service.ACTIVE, message
    assert "runs.shutdown" in inspect.getsource(studio_app.create_app), message


def test_cn09_settlement_record_keys_and_store_api(tmp_path):
    message = seam("CN-09", "run/operation records and Store API")
    store = Store(tmp_path / "data")
    with store.tx() as db:
        store.put("run", "r1", {"runId": "r1", "state": "unknown"}, db)
        assert store.get("run", "r1", db)["state"] == "unknown", message
    source = inspect.getsource(run_service.Runs.start)
    for key in ('"state"', '"stateVersion"', '"observationVersion"', '"cleanup"', '"operationId"', '"status"'):
        assert key in source, (message, key)
    dispatch = inspect.getsource(run_service.Runs._dispatch)
    assert "reason=" in dispatch and "endedAt=" in dispatch and "executionKind=\"backend-task\"" in dispatch, message
    for state in ("stopped", "failed"):
        assert state in inspect.getsource(run_service.Runs._terminal_after_exit), message


def test_cn10_startup_reconciliation_and_terminal_report_identity(tmp_path):
    message = seam("CN-10", "start-up reconciliation")
    store = Store(tmp_path / "data")
    store.put("run", "run-a", {"runId": "run-a", "state": "running", "stateVersion": 3, "observationVersion": 3,
                               "cleanup": "in_progress", "executionKind": "backend-task", "operationId": "op-a",
                               "providerId": "test.gone", "snapshotId": "snap-a", "projectId": "p"})
    store.put("operation", "op-a", {"operationId": "op-a", "status": "delegated", "runId": "run-a", "kind": "start"})
    studio_app.create_app(tmp_path / "data", allowed_hosts=["testserver"])
    run = Store(tmp_path / "data").get("run", "run-a")
    assert run["state"] in ("reconciling", "unknown") and run["state"] in run_service.ACTIVE, message
    tree = function_tree(run_service.Runs._terminal_after_exit)
    names = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    assert {"ownerDigest", "pid", "createTime", "stateVersion"} <= names, message
    assert "reconciling" in inspect.getsource(studio_app.create_app), message


def test_cn11_owned_main_runs_inside_own_root_and_serves_before_release(tmp_path, monkeypatch):
    message = seam("CN-11", "root lock spans serving")
    from xverse_studio.host.ownership import RootOwnedError, own_root, prepare_root

    tree = function_tree(studio_launcher.main)
    withs = [node for node in ast.walk(tree) if isinstance(node, ast.With)
             and any(isinstance(item.context_expr, ast.Call) and getattr(item.context_expr.func, "id", "") == "own_root"
                     for item in node.items)]
    assert withs and any(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_owned_main"
                         for w in withs for n in ast.walk(w)), message
    observed = {}

    def serve(_app, **_options):
        try:
            with prepare_root(tmp_path / "data") as prepared, own_root(prepared):
                observed["locked"] = False
        except RootOwnedError:
            observed["locked"] = True

    monkeypatch.setattr(studio_launcher.uvicorn, "run", serve)
    monkeypatch.setattr(sys, "argv", ["xverse-studio", "--data-dir", str(tmp_path / "data"), "--port", "18999"])
    studio_launcher.main()
    assert observed == {"locked": True}, message


def test_cn12_idempotency_table_and_result_encoding(tmp_path):
    message = seam("CN-12", "idempotency table")
    from xverse_studio.storage.core import canonical

    store = Store(tmp_path / "data")
    result, new = store.idempotent("local-operator", "POST /dx/test", "dx-key", {"a": 1}, lambda _db: {"b": [2]})
    again, replay = store.idempotent("local-operator", "POST /dx/test", "dx-key", {"a": 1}, lambda _db: {"b": [3]})
    assert new is True and replay is False and again == result == {"b": [2]}, message
    with sqlite3.connect(store.dbpath) as db:
        columns = [row[1] for row in db.execute("PRAGMA table_info(idempotency)")]
        row = db.execute("SELECT result FROM idempotency WHERE scope=? AND key=?",
                         ("local-operator:POST /dx/test", "dx-key")).fetchone()
        assert columns == ["scope", "key", "fingerprint", "result"], message
        assert row is not None and row[0] == canonical({"b": [2]}), message
        db.execute("UPDATE idempotency SET result=? WHERE scope=? AND key=?",
                   (canonical({"b": [4]}), "local-operator:POST /dx/test", "dx-key"))
    replayed, _new = store.idempotent("local-operator", "POST /dx/test", "dx-key", {"a": 1}, lambda _db: {})
    assert replayed == {"b": [4]}, message
