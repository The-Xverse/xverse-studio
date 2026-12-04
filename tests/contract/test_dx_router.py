"""DX-T004 SC-01..SC-03 and SCH-01: the DX router inside Studio's unchanged app (design.md 7.6)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from xverse_studio.api.app import create_app
from xverse_studio_dx.api import CATCH_ALL, DxContext, install_dx

SCHEMAS = ("dev-policy", "hdk-trust", "hdk-manifest", "dev-session-parameters", "debug-readiness", "cli-output")
SCHEMA_DIR = Path(__file__).resolve().parents[2] / "services/studio-api/src/xverse_studio_dx/schemas"
# Every /api/v1/dx/* endpoint (method, concrete path).
API_ROUTES = [
    ("GET", "/api/v1/dx/status"),
    ("POST", "/api/v1/dx/projects"),
    ("PUT", "/api/v1/dx/projects/prj-x/inputs"),
    ("POST", "/api/v1/dx/firmware-admissions"),
    ("GET", "/api/v1/dx/firmware-admissions/fwa-x"),
    ("POST", "/api/v1/dx/firmware-retention/plans"),
    ("GET", "/api/v1/dx/firmware-retention/plans/dxfrp-x"),
    ("POST", "/api/v1/dx/firmware-retention/plans/dxfrp-x/apply"),
    ("GET", "/api/v1/dx/runs/run-x/session"),
    ("POST", "/api/v1/dx/browser-sign-in"),
]
DX_PATHS = {"/api/v1/dx/status", "/api/v1/dx/projects", "/api/v1/dx/projects/{projectId}/inputs",
            "/api/v1/dx/firmware-admissions", "/api/v1/dx/firmware-admissions/{admissionId}",
            "/api/v1/dx/firmware-retention/plans", "/api/v1/dx/firmware-retention/plans/{planId}",
            "/api/v1/dx/firmware-retention/plans/{planId}/apply", "/api/v1/dx/runs/{runId}/session",
            "/api/v1/dx/browser-sign-in", "/dx/sign-in", "/dx/sign-in.js",
            "/dx/identity"}  # erratum E-18 (DX-T005 successor r1)


def env_path(name):
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"test environment variable {name} is not set (source the DX test environment file)")
    return Path(value)


def app_for(tmp_path, *, dx=True):
    static = tmp_path / "web"
    static.mkdir(exist_ok=True)
    (static / "index.html").write_text("<!doctype html><title>Studio</title>")
    app = create_app(tmp_path / "data", allowed_hosts=["testserver"], bootstrap_token="test-bootstrap",
                     static_dir=static)
    if dx:
        install_dx(app, DxContext(None, None, False, None, "0" * 32, 8765))
    return app


def signed_in(app):
    client = TestClient(app, base_url="http://testserver")
    client.headers["Origin"] = "http://testserver"
    response = client.post("/api/v1/session", json={"bootstrapToken": "test-bootstrap"})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
    return client


def test_sc01_dx_routes_reachable_catch_all_last_and_index_served(tmp_path):
    app = app_for(tmp_path)
    paths = [getattr(route, "path", None) for route in app.router.routes]
    assert DX_PATHS <= set(paths)
    assert paths[-1] == CATCH_ALL and paths.count(CATCH_ALL) == 1
    endpoints = {(method, route.path) for route in app.router.routes if route.path in DX_PATHS
                 for method in route.methods}
    assert len(endpoints) == 14 and len({path for _method, path in endpoints}) == 13  # E-18: GET /dx/identity
    with signed_in(app) as client:
        status = client.get("/api/v1/dx/status")
        assert status.status_code == 200 and status.json()["unavailableCode"] == "DX_NOT_CONFIGURED"
        assert client.get("/dx/sign-in").status_code == 200
        index = client.get("/some/client/route")
        assert index.status_code == 200 and "<title>Studio</title>" in index.text
        assert client.get("/api/v1/unknown").json()["code"] == "NOT_FOUND"


@pytest.mark.parametrize("method,path", API_ROUTES)
def test_sc02_every_dx_api_route_requires_session_origin_and_csrf(tmp_path, method, path):
    app = app_for(tmp_path)
    with TestClient(app, base_url="http://testserver") as anonymous:
        response = anonymous.request(method, path, headers={"Origin": "http://testserver"}, json={})
        assert response.status_code == 401, response.text
    with signed_in(app) as client:
        wrong = client.request(method, path, headers={"Origin": "http://evil.example"}, json={})
        assert wrong.status_code == 403
        if method != "GET":
            csrf = client.request(method, path, headers={"X-CSRF-Token": "wrong"}, json={})
            assert csrf.status_code == 403 and csrf.json()["message"] == "The CSRF token is invalid."


def test_sc03_plain_studio_app_has_no_dx_routes(tmp_path):
    app = app_for(tmp_path, dx=False)
    assert not DX_PATHS & {getattr(route, "path", None) for route in app.router.routes}
    with signed_in(app) as client:
        for method, path in API_ROUTES:
            response = client.request(method, path, json={})
            # GET reaches Studio's catch-all, which answers 404 for every /api/ path; a mutation finds no
            # route at all (the only match is the GET-only catch-all, hence 405). Recorded deviation SC-03.
            assert response.status_code == (404 if method == "GET" else 405), (path, response.text)
        assert client.get("/dx/sign-in").status_code == 200 and "sign-in.js" not in client.get("/dx/sign-in").text


@pytest.mark.parametrize("name", SCHEMAS)
def test_sch01_schema_copies_are_byte_equal_to_the_platform_contracts(name):
    contracts = env_path("DX_PLATFORM_CONTRACTS")
    assert (SCHEMA_DIR / f"{name}.schema.json").read_bytes() == (contracts / f"{name}.schema.json").read_bytes()
    assert sorted(p.name for p in SCHEMA_DIR.iterdir() if p.suffix == ".json") == sorted(
        f"{n}.schema.json" for n in SCHEMAS)
