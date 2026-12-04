"""DX-T004 LC-01..LC-14, LC-16..LC-25: launcher-minted local client credential and one-use browser sign-in
(contracts/local-client-credential.md section 7).

A real Studio app with the DX router is served by uvicorn on a free loopback port; the `CredentialClient`
fixture performs the CLI protocol of section 4 with `http.client` (the real CLI repeats LC-08/LC-16 in
DX-T005). Launcher cases run `xverse-studio-dx` as a subprocess or in-process with `uvicorn.run` stubbed.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import threading
import time

import pytest
import uvicorn

from xverse_studio.api.app import create_app
from xverse_studio_dx import launcher as dx_launcher
from xverse_studio_dx import local_client
from xverse_studio_dx.api import DxContext, install_dx
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

BIN = Path(sys.executable).parent
CREDENTIAL_KEYS = {"schemaVersion", "baseUrl", "host", "sessionCookie", "csrfToken", "expiresAt", "dataRootKey",
                   "launcherInstanceId", "serverKey"}  # serverKey: erratum E-18 (credential 2.1)
TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Clock:
    """Wall-clock offset applied to `time.time` (the monotonic clock is untouched)."""

    def __init__(self, monkeypatch):
        self.offset = 0.0
        real = time.time
        monkeypatch.setattr(time, "time", lambda: real() + self.offset)


class Served:
    def __init__(self, tmp_path, *, data=None, credential=None, start_issuer=True):
        self.port = free_port()
        self.data = data or tmp_path / "data"
        self.credential = credential or tmp_path / "cred"
        if not self.credential.exists():
            self.credential.mkdir(mode=0o700, parents=True)
        self.app = create_app(self.data, allowed_hosts=[f"127.0.0.1:{self.port}", f"localhost:{self.port}"],
                              bootstrap_token="boot")
        self.store = self.app.state.studio.store
        self.issuer = local_client.LocalClientIssuer(store=self.store, data_root=self.data,
                                                     credential_dir=self.credential, port=self.port,
                                                     launcher_instance_id=secrets.token_hex(16))
        install_dx(self.app, DxContext(None, self.issuer, False, None, self.issuer.launcher_instance_id, self.port,
                                       data_root=self.data, credential_directory=self.credential))
        if start_issuer:
            self.issuer.start()
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning",
                                                    access_log=False))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        end = time.monotonic() + 10
        while not self.server.started and time.monotonic() < end:
            time.sleep(0.01)
        assert self.server.started

    def stop(self, *, issuer=True):
        if issuer:
            self.issuer.stop()
        self.server.should_exit = True
        self.thread.join(10)

    def request(self, method, path, *, headers=None, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, body=body, headers={"Host": f"127.0.0.1:{self.port}", **(headers or {})})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def live_sessions(self):
        with sqlite3.connect(self.data / "studio.sqlite") as db:
            rows = db.execute("SELECT id, body FROM records WHERE kind='session'").fetchall()
        issued = {entry["digest"] for entry in json.loads((self.data / "dx/local-client-issued.json").read_bytes())[
            "entries"]}
        now = time.time()
        return [row[0] for row in rows if row[0] in issued and json.loads(row[1])["expiresAt"] > now]


class AuthFailed(Exception):
    pass


class CredentialClient:
    """Section 4: locate, validate, send cookie/Host/Origin/CSRF; on 401 re-read once and retry once."""

    def __init__(self, directory: Path):
        self.directory = directory
        self.retries = 0
        self.load()

    def load(self):
        path = self.directory / "local-client.json"
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            info = os.fstat(descriptor)
            assert stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
            assert stat.S_IMODE(info.st_mode) == 0o600 and info.st_size <= 4096
            value = json.loads(os.read(descriptor, 4097))
        finally:
            os.close(descriptor)
        assert set(value) == CREDENTIAL_KEYS and value["schemaVersion"] == "xverse.dx-local-client/2.1"
        assert re.fullmatch(r"http://127\.0\.0\.1:\d+", value["baseUrl"]) and value["baseUrl"] == "http://" + value["host"]
        self.value = value

    def request(self, method, path, body=None):
        for attempt in range(2):
            host = self.value["host"]
            headers = {"Host": host, "Origin": "http://" + host, "Cookie": "studio_session=" + self.value["sessionCookie"],
                       "x-studio-contract-version": "1.0"}
            if method not in ("GET", "HEAD"):
                headers["x-csrf-token"] = self.value["csrfToken"]
                headers["Content-Type"] = "application/json"
            address, port = host.rsplit(":", 1)
            connection = http.client.HTTPConnection(address, int(port), timeout=10)
            try:
                connection.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
                response = connection.getresponse()
                status, data = response.status, response.read()
            finally:
                connection.close()
            if status != 401:
                return status, (json.loads(data) if data else None)
            if attempt == 0:
                self.retries += 1
                self.load()
        raise AuthFailed("DX_AUTH_FAILED")


@pytest.fixture
def served(tmp_path):
    instance = Served(tmp_path)
    yield instance
    instance.stop()


def wait_for(predicate, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def in_process(monkeypatch, argv, serve):
    from xverse_studio.host import launcher as studio_launcher

    monkeypatch.setattr(studio_launcher.uvicorn, "run", serve)
    return dx_launcher.main(argv)


# -- credential --------------------------------------------------------------------------------

def test_lc01_without_local_client_no_file_and_issued_list_untouched(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    issued = tmp_path / "data" / "dx" / "local-client-issued.json"
    issued.parent.mkdir(parents=True, mode=0o700)
    issued.write_text('{"schemaVersion":"xverse.dx-local-client-issued/1.0","entries":[]}')
    before = issued.read_bytes()
    assert in_process(monkeypatch, ["--data-dir", str(tmp_path / "data"), "--port", "18101"],
                      lambda app, **_k: None) == 0
    assert not (tmp_path / "state").exists() and issued.read_bytes() == before


def test_lc02_credential_file_shape_and_session(served, tmp_path):
    path = served.credential / "local-client.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(served.credential.stat().st_mode) == 0o700
    assert served.data not in path.parents
    client = CredentialClient(served.credential)
    assert client.value["dataRootKey"] == local_client.data_root_key(served.data)
    assert client.value["baseUrl"] == f"http://127.0.0.1:{served.port}"
    status, body = client.request("GET", "/api/v1/session")
    assert status == 200 and body["csrfToken"] == client.value["csrfToken"]


def test_lc03_mutation_with_cookie_csrf_and_origin_is_accepted(served):
    status, body = CredentialClient(served.credential).request("POST", "/api/v1/projects", {"name": "lc03"})
    assert status == 201 and body["name"] == "lc03"


def test_lc04_lc05_lc06_csrf_origin_and_host_are_enforced(served):
    value = CredentialClient(served.credential).value
    cookie = {"Cookie": "studio_session=" + value["sessionCookie"], "Content-Type": "application/json"}
    origin = {"Origin": f"http://127.0.0.1:{served.port}"}
    status, _h, body = served.request("POST", "/api/v1/projects", headers={**cookie, **origin}, body=b'{"name":"x"}')
    assert status == 403 and json.loads(body)["message"] == "The CSRF token is invalid."
    status, _h, _b = served.request("POST", "/api/v1/projects", body=b'{"name":"x"}',
                                    headers={**cookie, "Origin": "http://evil.example", "x-csrf-token": value["csrfToken"]})
    assert status == 403
    connection = http.client.HTTPConnection("127.0.0.1", served.port, timeout=10)
    connection.request("GET", "/api/v1/session", headers={**cookie, "Host": f"127.0.0.2:{served.port}"})
    assert connection.getresponse().status == 403
    connection.close()


def test_lc07_rotation_on_wall_clock_age(tmp_path, monkeypatch):
    monkeypatch.setattr(local_client, "ROTATION_CHECK_SECONDS", 0.1)
    clock = Clock(monkeypatch)
    served = Served(tmp_path)
    try:
        old = CredentialClient(served.credential).value
        clock.offset = 12 * 3600 + 1
        assert wait_for(lambda: json.loads((served.credential / "local-client.json").read_bytes())["sessionCookie"]
                        != old["sessionCookie"])
        status, _h, _b = served.request("GET", "/api/v1/session",
                                        headers={"Cookie": "studio_session=" + old["sessionCookie"]})
        assert status == 200
        assert 1 <= len(served.live_sessions()) <= 2
    finally:
        served.stop()


def test_lc08_expired_cookie_401_then_reread_succeeds(tmp_path, monkeypatch):
    monkeypatch.setattr(local_client, "ROTATION_CHECK_SECONDS", 0.1)
    clock = Clock(monkeypatch)
    served = Served(tmp_path)
    try:
        client = CredentialClient(served.credential)
        old = client.value["sessionCookie"]
        clock.offset = 24 * 3600 + 5
        assert wait_for(lambda: json.loads((served.credential / "local-client.json").read_bytes())["sessionCookie"]
                        != old)
        status, _body = client.request("GET", "/api/v1/session")
        assert status == 200 and client.retries == 1
    finally:
        served.stop()


def test_lc09_stop_purges_and_removes_only_its_own_file(tmp_path):
    served = Served(tmp_path)
    issued = [e["digest"] for e in json.loads((served.data / "dx/local-client-issued.json").read_bytes())["entries"]]
    served.stop()
    assert not (served.credential / "local-client.json").exists()
    with sqlite3.connect(served.data / "studio.sqlite") as db:
        assert db.execute("SELECT count(*) FROM records WHERE kind='session' AND id IN (%s)" % ",".join(
            "?" * len(issued)), issued).fetchone()[0] == 0
    assert json.loads((served.data / "dx/local-client-issued.json").read_bytes())["entries"] == []
    second = Served(tmp_path / "second")
    (second.credential / "local-client.json").write_text("replaced by someone else")
    (second.credential / "local-client.json").chmod(0o600)
    second.stop()
    assert (second.credential / "local-client.json").read_text() == "replaced by someone else"


def test_lc10_crash_then_restart_purges_previous_sessions(tmp_path):
    first = Served(tmp_path)
    old = CredentialClient(first.credential).value["sessionCookie"]
    first.issuer._stop.set()  # crash: no purge, no file removal
    first.stop(issuer=False)
    second = Served(tmp_path, data=first.data, credential=first.credential)
    try:
        status, _h, _b = second.request("GET", "/api/v1/session", headers={"Cookie": "studio_session=" + old})
        assert status == 401
        entries = json.loads((second.data / "dx/local-client-issued.json").read_bytes())["entries"]
        new = CredentialClient(second.credential).value["sessionCookie"]
        assert [e["digest"] for e in entries] == [hashlib.sha256(new.encode()).hexdigest()]
    finally:
        second.stop()


def test_lc11_bootstrap_login_keeps_its_one_use_behavior(served):
    origin = {"Origin": f"http://127.0.0.1:{served.port}", "Content-Type": "application/json"}
    status, _h, _b = served.request("POST", "/api/v1/session", headers=origin, body=b'{"bootstrapToken":"boot"}')
    assert status == 200
    status, _h, _b = served.request("POST", "/api/v1/session", headers=origin, body=b'{"bootstrapToken":"boot"}')
    assert status == 401
    assert CredentialClient(served.credential).request("GET", "/api/v1/session")[0] == 200


def _launch(tmp_path, *extra, data=None):
    port = free_port()
    data = data or tmp_path / "data"
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "XDG_STATE_HOME": str(tmp_path / "state")}
    process = subprocess.Popen([str(BIN / "xverse-studio-dx"), "--data-dir", str(data), "--port", str(port), *extra],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    return process, port, data


def _wait_credential(directory, process, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if (directory / "local-client.json").exists():
            return
        assert process.poll() is None, process.stderr.read()
        time.sleep(0.05)
    raise AssertionError("no credential")


def test_lc12_killed_launcher_then_backup_contains_no_secret(tmp_path):
    credential = tmp_path / "cred"
    credential.mkdir(mode=0o700)
    process, _port, data = _launch(tmp_path, "--local-client", "--local-client-dir", str(credential))
    try:
        _wait_credential(credential, process)
        time.sleep(0.5)
    finally:
        process.send_signal(signal.SIGKILL)
        process.communicate(timeout=10)
    secret = json.loads((credential / "local-client.json").read_bytes())
    backup = tmp_path / "backup"
    result = subprocess.run([str(BIN / "xverse-studio"), "--data-dir", str(data), "--backup-full", str(backup)],
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    names = [p.name for p in backup.rglob("*")]
    assert "local-client.json" not in names
    issued = json.loads(next(backup.rglob("local-client-issued.json")).read_bytes())
    assert set(issued) == {"schemaVersion", "entries"} and issued["entries"]
    for entry in issued["entries"]:
        assert set(entry) == {"digest", "expiresAt"} and re.fullmatch(r"[0-9a-f]{64}", entry["digest"])
    # The cookie (the secret) is nowhere in the backup; the session record keyed by its digest is Studio's
    # ordinary session store content, exactly as for browser sessions.
    for path in backup.rglob("*"):
        if path.is_file():
            assert secret["sessionCookie"].encode() not in path.read_bytes()


def test_lc13_credential_directory_inside_the_data_root_is_refused(tmp_path):
    inside = tmp_path / "data" / "cred"
    inside.mkdir(parents=True, mode=0o700)
    (tmp_path / "data").chmod(0o700)
    process, _port, _data = _launch(tmp_path, "--local-client", "--local-client-dir", str(inside))
    _out, err = process.communicate(timeout=60)
    assert process.returncode == 2
    assert "xverse-studio-dx: error: --local-client-dir must be a private 0700 directory outside the data root." in \
        err.decode()


def test_lc14_no_secret_in_launcher_output(tmp_path):
    credential = tmp_path / "cred"
    credential.mkdir(mode=0o700)
    process, _port, _data = _launch(tmp_path, "--local-client", "--local-client-dir", str(credential))
    try:
        _wait_credential(credential, process)
        secret = json.loads((credential / "local-client.json").read_bytes())
    finally:
        process.send_signal(signal.SIGTERM)
        out, err = process.communicate(timeout=30)
    assert process.returncode == 0
    for value in (secret["sessionCookie"], secret["csrfToken"]):
        assert value.encode() not in out and value.encode() not in err
    assert b"DX: local client credential written to" in err


def test_lc16_continuous_polling_across_frequent_rotation(tmp_path, monkeypatch):
    duration = float(os.environ.get("DX_LC16_SECONDS", "600"))
    monkeypatch.setattr(local_client, "ROTATION_CHECK_SECONDS", 0.1)
    monkeypatch.setattr(local_client, "ROTATE_BEFORE_SECONDS", 86400 - 1)
    served = Served(tmp_path)
    try:
        client = CredentialClient(served.credential)
        first = client.value["sessionCookie"]
        end = time.monotonic() + duration
        requests = 0
        while time.monotonic() < end:
            status, _body = client.request("GET", "/api/v1/session")
            assert status == 200
            requests += 1
            time.sleep(0.05)
        rotated = json.loads((served.credential / "local-client.json").read_bytes())["sessionCookie"]
        assert requests > 0 and rotated != first
        print(f"LC-16 duration={duration}s requests={requests} rereads={client.retries}")
    finally:
        served.stop()


def test_lc17_suspend_past_both_expiries(tmp_path, monkeypatch):
    clock = Clock(monkeypatch)
    served = Served(tmp_path)
    try:
        served.issuer._rotate()  # two live CLI sessions
        client = CredentialClient(served.credential)
        clock.offset = 25 * 3600
        assert served.live_sessions() == []
        assert served.issuer.check() is True  # one tick after resume
        status, _body = client.request("GET", "/api/v1/session")
        assert status == 200 and client.retries == 1
    finally:
        served.stop()


def test_lc18_deleted_credential_directory_is_recreated(tmp_path, monkeypatch):
    monkeypatch.setattr(local_client, "ROTATION_CHECK_SECONDS", 0.1)
    served = Served(tmp_path)
    try:
        for path in served.credential.iterdir():
            path.unlink()
        served.credential.rmdir()
        assert wait_for(lambda: (served.credential / "local-client.json").exists())
        assert stat.S_IMODE(served.credential.stat().st_mode) == 0o700
        assert CredentialClient(served.credential).request("GET", "/api/v1/session")[0] == 200
    finally:
        served.stop()


# -- browser sign-in ---------------------------------------------------------------------------

def mint(served, client=None):
    status, body = (client or CredentialClient(served.credential)).request("POST", "/api/v1/dx/browser-sign-in", {})
    assert status == 201, body
    assert body["signInUrl"].startswith(f"http://127.0.0.1:{served.port}/dx/sign-in#")
    return body["signInUrl"].split("#", 1)[1]


def exchange(served, body, *, origin="same", content_type="application/json"):
    headers = {"Content-Type": content_type}
    if origin == "same":
        headers["Origin"] = f"http://127.0.0.1:{served.port}"
    elif origin is not None:
        headers["Origin"] = origin
    return served.request("POST", "/dx/sign-in", headers=headers, body=body)


def cookie_attributes(header):
    parts = [part.strip() for part in header.split(";")]
    return parts[0].split("=", 1)[0], sorted(part.lower() for part in parts[1:])


def test_lc19_mint_page_script_and_exchange(served):
    token = mint(served)
    assert TOKEN.fullmatch(token)
    status, headers, page = served.request("GET", "/dx/sign-in")
    text = page.decode()
    assert status == 200 and len(page) <= 2048 and '<script src="/dx/sign-in.js"></script>' in text
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text) and " on" not in text.lower().replace("noscript", "")
    assert "Enable JavaScript to sign in." in text
    status, headers, script = served.request("GET", "/dx/sign-in.js")
    assert status == 200 and headers["content-type"].startswith("text/javascript")
    assert script.decode() == local_client.SIGN_IN_SCRIPT
    for fragment in ("location.hash.slice(1)", "/^[A-Za-z0-9_-]{43}$/", 'history.replaceState(null, "", "/dx/sign-in")',
                     'credentials: "same-origin"', 'referrerPolicy: "same-origin"', 'redirect: "error"',
                     'location.replace("/")', "This sign-in link is invalid."):
        assert fragment in local_client.SIGN_IN_SCRIPT
    status, headers, _b = exchange(served, json.dumps({"token": token}).encode())
    assert status == 204
    login_status, login_headers, _b = served.request(
        "POST", "/api/v1/session", headers={"Origin": f"http://127.0.0.1:{served.port}",
                                            "Content-Type": "application/json"}, body=b'{"bootstrapToken":"boot"}')
    assert login_status == 200
    assert cookie_attributes(headers["set-cookie"]) == cookie_attributes(login_headers["set-cookie"])
    cookie = headers["set-cookie"].split(";")[0]
    status, _h, _b = served.request("GET", "/api/v1/session", headers={"Cookie": cookie})
    assert status == 200


def test_lc20_token_is_single_use(served):
    token = mint(served)
    assert exchange(served, json.dumps({"token": token}).encode())[0] == 204
    status, headers, body = exchange(served, json.dumps({"token": token}).encode())
    assert status == 400 and json.loads(body)["code"] == "DX_SIGN_IN_INVALID" and "set-cookie" not in headers


def test_lc21_expired_token(served, monkeypatch):
    token = mint(served)
    Clock(monkeypatch).offset = 121
    status, _h, body = exchange(served, json.dumps({"token": token}).encode())
    assert status == 400 and json.loads(body)["code"] == "DX_SIGN_IN_INVALID"


@pytest.mark.parametrize("origin", ["http://evil.example", "null", None])
def test_lc22_wrong_or_missing_origin_is_refused_by_the_middleware(served, origin):
    token = mint(served)
    status, _h, _b = exchange(served, json.dumps({"token": token}).encode(), origin=origin)
    assert status == 403
    assert exchange(served, json.dumps({"token": token}).encode())[0] == 204  # not consumed


def test_lc23_mint_requires_session_and_csrf(served):
    origin = {"Origin": f"http://127.0.0.1:{served.port}", "Content-Type": "application/json"}
    assert served.request("POST", "/api/v1/dx/browser-sign-in", headers=origin, body=b"{}")[0] == 401
    value = CredentialClient(served.credential).value
    status, _h, _b = served.request("POST", "/api/v1/dx/browser-sign-in", body=b"{}",
                                    headers={**origin, "Cookie": "studio_session=" + value["sessionCookie"]})
    assert status == 403


def test_lc24_fifth_mint_evicts_the_oldest(served):
    client = CredentialClient(served.credential)
    tokens = [mint(served, client) for _ in range(5)]
    assert exchange(served, json.dumps({"token": tokens[0]}).encode())[0] == 400
    for token in tokens[1:]:
        assert exchange(served, json.dumps({"token": token}).encode())[0] == 204
        assert exchange(served, json.dumps({"token": token}).encode())[0] == 400


def test_lc25_malformed_bodies_are_refused_without_consuming(served):
    token = mint(served)
    bodies = [(f"t={token}".encode(), "application/x-www-form-urlencoded"),
              (json.dumps({"token": token, "extra": 1}).encode(), "application/json"),
              (('{"token": "%s", "token": "%s"}' % (token, token)).encode(), "application/json"),
              (json.dumps({"token": token, "pad": "x" * 1100}).encode()[:1025], "application/json"),
              (json.dumps({"token": token[:42]}).encode(), "application/json")]
    assert len(bodies[3][0]) == 1025
    for body, content_type in bodies:
        status, _h, data = exchange(served, body, content_type=content_type)
        assert status == 400 and json.loads(data)["code"] == "DX_SIGN_IN_INVALID", body[:60]
    assert exchange(served, json.dumps({"token": token}).encode())[0] == 204


# -- successor r2 (review X4-04, X4-05, X4-08) --------------------------------------------------------

def test_r2_x405_directory_inside_the_data_root_is_refused_before_creating_anything(tmp_path):
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    target = data / "a" / "b"
    assert local_client.prepare_credential_directory(target, data, explicit=True) is None
    assert not (data / "a").exists()
    outside = tmp_path / "x" / "y" / "cred"
    assert local_client.prepare_credential_directory(outside, data, explicit=True) == outside
    for component in (tmp_path / "x", tmp_path / "x" / "y", outside):
        assert stat.S_IMODE(component.stat().st_mode) == 0o700


def test_r2_x405_rotation_refuses_a_non_private_directory(tmp_path):
    served = Served(tmp_path)
    try:
        served.credential.chmod(0o755)
        (served.credential / "local-client.json").unlink()
        with pytest.raises(OSError):
            served.issuer.check()
        assert not (served.credential / "local-client.json").exists()
        served.credential.chmod(0o700)
        assert served.issuer.check() is True
    finally:
        served.stop()


def test_r2_x404_write_ahead_list_and_temporary_cleanup(tmp_path):
    served = Served(tmp_path)
    try:
        current = CredentialClient(served.credential).value["sessionCookie"]
        entries = json.loads((served.data / "dx/local-client-issued.json").read_bytes())["entries"]
        assert entries[-1]["digest"] == hashlib.sha256(current.encode()).hexdigest()
        leftover = served.credential / "local-client.json.tmp-0123456789abcdef"
        leftover.write_text("secret from an interrupted write")
        leftover.chmod(0o600)
    finally:
        served.stop()
    assert not leftover.exists()
    # A crash between the list write and store.put leaves a listed digest; the next start purges it.
    again = Served(tmp_path / "again", data=served.data, credential=served.credential)
    again.stop()
    assert json.loads((served.data / "dx/local-client-issued.json").read_bytes())["entries"] == []


def test_r2_x408_rotation_thread_survives_failures_and_restarts(tmp_path, monkeypatch):
    monkeypatch.setattr(local_client, "ROTATION_CHECK_SECONDS", 0.05)
    served = Served(tmp_path)
    try:
        calls = []

        def failing():
            calls.append(1)
            raise ValueError("closed stream")

        import io

        closed = io.StringIO()
        closed.close()  # a closed terminal: print raises ValueError
        monkeypatch.setattr(served.issuer, "check", failing)
        monkeypatch.setattr(local_client.sys, "stderr", closed)
        assert wait_for(lambda: len(calls) >= 3)
        assert served.issuer._thread.is_alive() and served.issuer.healthy is False
        served.issuer._stop.set()
        served.issuer._thread.join(5)
        served.issuer._stop.clear()
        assert not served.issuer._thread.is_alive()
        monkeypatch.undo()
        assert served.issuer.ensure_running() is True and served.issuer._thread.is_alive()
        status, _h, _b = served.request("GET", "/api/v1/session")
        assert status in (200, 401)
    finally:
        served.stop()


# -- successor r3 (review round 2) ----------------------------------------------------------------------

def _session_rows(data):
    with sqlite3.connect(data / "studio.sqlite") as db:
        return {row[0] for row in db.execute("SELECT id FROM records WHERE kind='session'")}


def test_r3_x4r2_02_failed_rotations_never_leave_sessions(tmp_path, monkeypatch):
    served = Served(tmp_path)
    try:
        before = _session_rows(served.data)
        served.credential.chmod(0o755)
        (served.credential / "local-client.json").unlink()
        for _tick in range(6):  # directory refused before any session is minted
            with pytest.raises(OSError):
                served.issuer.check()
        assert _session_rows(served.data) == before
        served.credential.chmod(0o700)
        real = local_client._write_private
        failures = []

        def failing_write(path, data):
            if path.name == local_client.CREDENTIAL_FILE and not failures:
                failures.append(path)
                raise OSError(28, "No space left on device")
            return real(path, data)

        monkeypatch.setattr(local_client, "_write_private", failing_write)
        with pytest.raises(OSError):
            served.issuer.check()  # session minted, credential write fails: the session is deleted again
        assert failures and _session_rows(served.data) == before
        listed = {e["digest"] for e in json.loads((served.data / "dx/local-client-issued.json").read_bytes())[
            "entries"]}
        assert listed == before
        assert served.issuer.check() is True
    finally:
        served.stop()
    assert _session_rows(served.data) == set()


def test_r3_x4r2_04_stop_purges_only_its_own_sessions(tmp_path):
    first = Served(tmp_path)
    try:
        second_dir = tmp_path / "cred2"
        second_dir.mkdir(mode=0o700)
        # A relaunch on the same data root purges the listed sessions and issues its own.
        second = local_client.LocalClientIssuer(store=first.store, data_root=first.data, credential_dir=second_dir,
                                                port=first.port, launcher_instance_id=secrets.token_hex(16))
        second.start()
        try:
            mine = json.loads((second_dir / "local-client.json").read_bytes())["sessionCookie"]
            digest = hashlib.sha256(mine.encode()).hexdigest()
            first.issuer.stop()  # the late close of the old launcher
            assert digest in _session_rows(first.data)
            assert [e["digest"] for e in json.loads((first.data / "dx/local-client-issued.json").read_bytes())[
                "entries"]] == [digest]
            assert (second_dir / "local-client.json").exists()
        finally:
            second.stop()
    finally:
        first.stop(issuer=False)
    assert _session_rows(first.data) == set()


# -- DX-T005 successor r1 (erratum E-18, review X5-02 / X4R3-01) -------------------------------------------

def test_r5_identity_proof_route(served):
    import hmac

    value = json.loads((served.credential / "local-client.json").read_bytes())
    challenge = secrets.token_hex(32)
    status, _headers, body = served.request("GET", "/dx/identity?challenge=" + challenge)  # no cookie needed
    assert status == 200, body
    answer = json.loads(body)
    message = f"xverse.dx-identity/1.0\n{challenge}\n{served.port}\n{value['launcherInstanceId']}".encode()
    assert answer == {"schemaVersion": "xverse.dx-identity/1.0", "launcherInstanceId": value["launcherInstanceId"],
                      "proof": hmac.new(bytes.fromhex(value["serverKey"]), message, hashlib.sha256).hexdigest()}
    for bad in ("", "x" * 64, challenge.upper(), challenge + "0"):
        assert served.request("GET", "/dx/identity?challenge=" + bad)[0] == 400
    assert served.request("GET", "/dx/identity?challenge=" + challenge,
                          headers={"Host": "127.0.0.2:" + str(served.port)})[0] in (400, 403)


def test_r5_identity_route_absent_without_local_client(tmp_path):
    served = Served(tmp_path, start_issuer=False)
    try:
        served.app.state.studio.dx.local_client = None
        assert served.request("GET", "/dx/identity?challenge=" + "0" * 64)[0] == 404
    finally:
        served.stop(issuer=False)


def test_r5_issued_list_updates_are_serialized_across_processes(tmp_path):
    import fcntl

    served = Served(tmp_path)
    lock = served.data / "dx" / "local-client-issued.lock"
    descriptor = os.open(lock, os.O_RDWR)
    fcntl.flock(descriptor, fcntl.LOCK_EX)  # another launcher holding the list (X4R3-01)
    threading.Timer(0.5, lambda: os.close(descriptor)).start()
    started = time.monotonic()
    served.stop()
    assert time.monotonic() - started >= 0.45
    assert json.loads((served.data / "dx/local-client-issued.json").read_bytes())["entries"] == []
