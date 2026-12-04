"""DX-T004 LA-01..LA-10, LA-12, LA-13: the DX launcher `xverse-studio-dx` (design.md 7.2).

LA-11 (offline-mode messages) is written by DX-T006. Launches are real subprocesses of the installed console
scripts unless the case needs Studio's argv or resolved port (LA-12, in-process with `uvicorn.run` stubbed).
Successor r2 adds the close-path cases of review X4-01/X4-02 (in-process, signals sent to this process while
the launcher's handlers are installed) and kills any launcher a test leaves running (orphan observation).
Successor r3 adds the pre-serve window case (review X4R2-01) and a guard that kills every process whose argv
names a data root of the test, also after the launcher itself exited (review X4R2-08).
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path
import signal
import socket
import sqlite3
import subprocess
import sys
import time

import psutil
import pytest

from xverse_studio.api.app import create_app
from xverse_studio_dx import launcher as dx_launcher
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

BIN = Path(sys.executable).parent
PREFIX = "xverse-studio-dx: error: "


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


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def write_policy(path):
    manifest = (env_path("DX_HDK") / "hdk-manifest.json").read_bytes()
    bwrap = env_path("DX_BWRAP")
    path.write_text(json.dumps({
        "schemaVersion": "xverse.dx-policy/1.0", "policyId": "dx.test-host", "principalUid": os.geteuid(),
        "allowedHdks": [{"hdkId": "m55-apb3-reference-hdk", "version": hdk_version(), "manifestDigest": H(manifest)}],
        "firmware": {"maxElfBytes": 4194304, "maxAdmittedFirmware": 256, "maxStoreBytes": 1073741824},
        "run": {"enabled": True, "maxVirtualDurationNs": 1000000000, "maxWallTimeoutSeconds": 120},
        "debug": {"enabled": True, "maxLeaseSeconds": 3540, "maxAttachTimeoutSeconds": 120,
                  "allowMmioDebuggerReads": True},
        "sandbox": {"bwrapPath": str(bwrap), "bwrapSha256": H(bwrap.read_bytes())}, "runtimeRoots": {"keep": 16}}))
    return path


def dev_options(tmp_path, trust=None):
    return ["--dx-renode-root", str(env_path("RENODE_ROOT")), "--dx-hdk", str(env_path("DX_HDK")),
            "--dx-hdk-trust", str(trust or env_path("DX_HDK_TRUST")), "--dx-policy", str(write_policy(tmp_path / "p.json"))]


def formal_options():
    return ["--renode-root", str(env_path("RENODE_ROOT")), "--rtl-reference-bundle", str(env_path("RTL_BUNDLE")),
            "--rtl-trust-record", str(env_path("RTL_TRUST_CANDIDATE"))]


LAUNCHED = []


DATA_ROOTS: list[Path] = []


def _processes_naming(roots):
    """Processes (not this one) whose argv names one of the data roots: launchers and their descendants
    (Renode's argv names its run.resc under the data root), also after their launcher exited."""
    own = os.getpid()
    found = []
    for process in psutil.process_iter(["pid", "cmdline"]):
        try:
            line = " ".join(process.info["cmdline"] or ())
        except psutil.Error:
            continue
        if process.info["pid"] != own and any(str(root) in line for root in roots):
            found.append(process)
    return found


@pytest.fixture(autouse=True)
def _no_surviving_launcher():
    """Kill any launcher, and every process naming a test data root, that a test leaves running; such a
    survivor fails the test (review X4R2-08: the whole tree, also when the launcher itself exited)."""
    LAUNCHED.clear()
    DATA_ROOTS.clear()
    yield
    survivors = []
    for launched in LAUNCHED:
        if launched.process.poll() is None:
            survivors.append(launched.process.pid)
            try:
                tree = psutil.Process(launched.process.pid).children(recursive=True)
            except psutil.Error:
                tree = []
            launched.process.kill()
            launched.process.wait(timeout=10)
            for child in tree:
                try:
                    child.kill()
                except psutil.Error:
                    pass
    roots = [launched.data for launched in LAUNCHED] + list(DATA_ROOTS)
    leftovers = _processes_naming(roots) if roots else []
    for process in leftovers:
        try:
            process.kill()
        except psutil.Error:
            pass
    LAUNCHED.clear()
    DATA_ROOTS.clear()
    assert not survivors, f"launcher(s) left running: {len(survivors)}"
    assert not leftovers, f"process(es) naming a test data root left running: {len(leftovers)}"


class Launched:
    def __init__(self, script, data, port, *extra, state=None):
        self.data, self.port = data, port
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
        if state is not None:
            env["XDG_STATE_HOME"] = str(state)
        self.process = subprocess.Popen([str(BIN / script), "--data-dir", str(data), "--port", str(port), *extra],
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        LAUNCHED.append(self)
        self.cookie = self.csrf = None

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            base = {"Host": f"127.0.0.1:{self.port}", "Origin": f"http://127.0.0.1:{self.port}"}
            if self.cookie:
                base["Cookie"] = "studio_session=" + self.cookie
            if self.csrf and method != "GET":
                base["x-csrf-token"] = self.csrf
            if body is not None:
                base["Content-Type"] = "application/json"
            connection.request(method, path, body=None if body is None else json.dumps(body),
                               headers={**base, **(headers or {})})
            response = connection.getresponse()
            data = response.read()
            return response.status, (json.loads(data) if data else None), response.getheaders()
        finally:
            connection.close()

    def wait_up(self, timeout=60):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            assert self.process.poll() is None, self.process.stderr.read().decode()
            try:
                self.request("GET", "/api/v1/session")
                return self
            except OSError:
                time.sleep(0.05)
        raise AssertionError("launcher did not serve")

    def login(self):
        token = json.loads((self.data / "bootstrap.json").read_bytes())["bootstrapToken"]
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        connection.request("POST", "/api/v1/session", body=json.dumps({"bootstrapToken": token}),
                           headers={"Host": f"127.0.0.1:{self.port}", "Origin": f"http://127.0.0.1:{self.port}",
                                    "Content-Type": "application/json"})
        response = connection.getresponse()
        body = json.loads(response.read())
        assert response.status == 200, body
        self.cookie = response.getheader("set-cookie").split(";")[0].split("=", 1)[1]
        self.csrf = body["csrfToken"]
        connection.close()
        return self

    def stop(self, sig=signal.SIGTERM, timeout=30):
        if self.process.poll() is None:
            self.process.send_signal(sig)
        out, err = self.process.communicate(timeout=timeout)
        return self.process.returncode, out, err


def run(*args, timeout=120, env=None):
    for index, token in enumerate(args):
        if token == "--data-dir" and index + 1 < len(args):
            DATA_ROOTS.append(Path(args[index + 1]))
    return subprocess.run([str(BIN / "xverse-studio-dx"), *args], capture_output=True, text=True, timeout=timeout,
                          env={**os.environ, **(env or {})})


# -- LA-01 / LA-10: option errors before Studio runs -------------------------------------------------

def _refused(tmp_path, args, message):
    result = run("--data-dir", str(tmp_path / "data"), *args)
    assert result.returncode == 2, result.stderr
    assert PREFIX + message in result.stderr
    assert not (tmp_path / "data").exists()  # refused before Studio's run mode


def test_la01_every_dx_option_error_message_is_verbatim(tmp_path):
    _refused(tmp_path, ["--dx-hdk", "/x"], dx_launcher.MSG_DEV_TOGETHER)
    _refused(tmp_path, ["--dx-hdk=/x", "--dx-policy", "/p", "--dx-renode-root", "/r"], dx_launcher.MSG_DEV_TOGETHER)
    _refused(tmp_path, ["--local-client-dir", str(tmp_path / "c")], dx_launcher.MSG_CLIENT_DIR_REQUIRES)
    _refused(tmp_path, ["--local-client", "--local-client-dir", "relative/dir"], dx_launcher.MSG_CLIENT_DIR)
    _refused(tmp_path, ["--local-client", "--formal-disposable-root"], dx_launcher.MSG_DISPOSABLE_TRIO)
    _refused(tmp_path, [*formal_options(), "--formal-disposable-root"], dx_launcher.MSG_DISPOSABLE_CLIENT)
    for maintenance in ("--backup", "--backup-full", "--restore-from", "--migrate-from"):
        _refused(tmp_path, [maintenance, str(tmp_path / "b"), "--local-client"], dx_launcher.MSG_MAINTENANCE)
    assert dx_launcher.MSG_DEV_TOGETHER == ("--dx-renode-root, --dx-hdk, --dx-hdk-trust and --dx-policy must be "
                                            "selected together.")
    assert dx_launcher.MSG_CLIENT_DIR == "--local-client-dir must be a private 0700 directory outside the data root."
    assert dx_launcher.MSG_MAINTENANCE == "DX options cannot be combined with backup, restore or migration."
    assert dx_launcher.MSG_DISPOSABLE_CLAIMS == "--formal-disposable-root requires a data root without formal claims."
    # The data-root-dependent message (credential directory inside the data root) is checked by LC-13.


@pytest.mark.parametrize("token,matches", [
    ("--data", "--data-dir"), ("--po", "--port"), ("--local", "--local-client, --local-client-dir"),
    ("--dx-hdk-t", "--dx-hdk-trust"), ("--formal-d", "--formal-disposable-root")])
def test_la10_abbreviations_are_refused_before_studio_runs(tmp_path, token, matches):
    args = [token] if token in ("--local", "--formal-d") else [token, "x" if token != "--po" else "9000"]
    result = subprocess.run([str(BIN / "xverse-studio-dx"), *args], capture_output=True, text=True, timeout=60,
                            env={**os.environ, "XDG_DATA_HOME": str(tmp_path / "xdg")})
    assert result.returncode == 2
    assert (PREFIX + f"abbreviated option '{token}' is not accepted; use the full name (matches: {matches}).") \
        in result.stderr
    assert not (tmp_path / "xdg").exists()


def test_la10_no_dx_option_is_a_prefix_of_a_studio_option_and_vice_versa():
    studio = [name for name in dx_launcher.STUDIO_OPTIONS if name.startswith("--")]
    for dx in dx_launcher.DX_OPTIONS:
        for option in studio:
            assert not option.startswith(dx) and not dx.startswith(option), (dx, option)


# -- LA-02 .. LA-04: identical Studio behavior --------------------------------------------------------

def _providers_and_digest(script, data, extra):
    launched = Launched(script, data, free_port(), *extra).wait_up().login()
    try:
        status, providers, _h = launched.request("GET", "/api/v1/providers")
        assert status == 200
        status, capabilities, _h = launched.request("GET", "/api/v1/capabilities")
        return providers, capabilities["capabilityDigest"]
    finally:
        code = launched.stop()[0]
        # xverse-studio re-raises SIGTERM with the default action after its graceful stop (-15); the DX
        # launcher maps a graceful SIGTERM to exit status 0 (design.md 7.2).
        assert code == (0 if script == "xverse-studio-dx" else -signal.SIGTERM)


@pytest.mark.parametrize("autoverse", [False, True])
def test_la02_without_dev_options_providers_and_capability_digest_equal(tmp_path, autoverse):
    extra = formal_options()
    if autoverse:
        (tmp_path / "autoverse").mkdir()
        extra += ["--autoverse-root", str(tmp_path / "autoverse")]
    data = tmp_path / "data"
    studio = _providers_and_digest("xverse-studio", data, extra)
    dx = _providers_and_digest("xverse-studio-dx", data, extra)
    assert dx == studio
    ids = [item["providerId"] for item in studio[0]["items"]]
    assert "renode.verilator" in ids and "renode.verilator.dev" not in ids
    if autoverse:
        autoverse_items = [item for item in studio[0]["items"] if item["providerId"].startswith("autoverse")]
        assert autoverse_items and all(item["available"] is False for item in autoverse_items)


def test_la03_dev_only_launch_and_broken_hdk(tmp_path):
    launched = Launched("xverse-studio-dx", tmp_path / "data", free_port(), *dev_options(tmp_path)).wait_up().login()
    try:
        items = {item["providerId"]: item for item in launched.request("GET", "/api/v1/providers")[1]["items"]}
        assert "renode.verilator" not in items and items["renode.verilator.dev"]["available"] is True
    finally:
        code, _out, err = launched.stop()
    assert code == 0 and b"DX: developer lane available (runtime root l-" in err
    trust = json.loads(env_path("DX_HDK_TRUST").read_bytes())
    trust["hdks"][0]["manifestDigest"] = "sha256:" + "1" * 64
    (tmp_path / "trust.json").write_text(json.dumps(trust))
    broken = Launched("xverse-studio-dx", tmp_path / "data-2", free_port(),
                      *dev_options(tmp_path, tmp_path / "trust.json")).wait_up().login()
    try:
        items = {item["providerId"]: item for item in broken.request("GET", "/api/v1/providers")[1]["items"]}
        dev = items["renode.verilator.dev"]
        assert dev["available"] is False and dev["blockedReasons"][0]["code"] == "DX_HDK_UNTRUSTED"
        assert broken.request("GET", "/api/v1/dx/status")[1]["unavailableCode"] == "DX_HDK_UNTRUSTED"
    finally:
        code, _out, err = broken.stop()
    assert code == 0 and b"DX: developer lane unavailable: DX_HDK_UNTRUSTED" in err


def test_la04_stdout_identical_and_dx_lines_only_on_stderr(tmp_path):
    data, port = tmp_path / "data", free_port()
    studio = Launched("xverse-studio", data, port, *formal_options()).wait_up()
    code, studio_out, _err = studio.stop()
    assert code == -signal.SIGTERM
    dx = Launched("xverse-studio-dx", data, port, *formal_options(), *dev_options(tmp_path), "--local-client",
                  state=tmp_path / "state").wait_up()
    code, dx_out, dx_err = dx.stop()
    assert code == 0
    assert dx_out == studio_out and len(studio_out.splitlines()) == 3 and b"DX:" not in dx_out
    assert b"DX: developer lane available" in dx_err and b"DX: local client credential written to" in dx_err


# -- LA-05 / LA-06: maintenance ---------------------------------------------------------------------

def test_la05_backup_full_with_dev_options_is_refused(tmp_path):
    result = run("--data-dir", str(tmp_path / "data"), "--backup-full", str(tmp_path / "b"), *dev_options(tmp_path))
    assert result.returncode == 2 and PREFIX + dx_launcher.MSG_MAINTENANCE in result.stderr
    assert not (tmp_path / "b").exists()


def test_la06_backup_full_alone_is_a_pure_pass_through(tmp_path):
    data = tmp_path / "data"
    create_app(data, allowed_hosts=["testserver"])
    (data / "bootstrap.json").unlink()
    studio = subprocess.run([str(BIN / "xverse-studio"), "--data-dir", str(data), "--backup-full",
                             str(tmp_path / "b1")], capture_output=True, text=True, timeout=120)
    dx = run("--data-dir", str(data), "--backup-full", str(tmp_path / "b2"))
    assert (studio.returncode, dx.returncode) == (0, 0), (studio.stderr, dx.stderr)
    assert dx.stdout.replace(str(tmp_path / "b2"), "B") == studio.stdout.replace(str(tmp_path / "b1"), "B")
    assert dx.stderr == studio.stderr
    listing = lambda root: sorted(str(p.relative_to(root)) for p in root.rglob("*"))  # noqa: E731
    assert listing(tmp_path / "b1") == listing(tmp_path / "b2")


# -- LA-07 .. LA-09: signals ------------------------------------------------------------------------

def _client_launch(tmp_path, *extra):
    credential = tmp_path / "cred"
    credential.mkdir(mode=0o700, exist_ok=True)
    launched = Launched("xverse-studio-dx", tmp_path / "data", free_port(), "--local-client", "--local-client-dir",
                        str(credential), *extra).wait_up()
    end = time.monotonic() + 30
    while not (credential / "local-client.json").exists() and time.monotonic() < end:
        time.sleep(0.05)
    value = json.loads((credential / "local-client.json").read_bytes())
    launched.cookie, launched.csrf = value["sessionCookie"], value["csrfToken"]
    return launched, credential


def _purged(data):
    entries = json.loads((data / "dx/local-client-issued.json").read_bytes())["entries"]
    with sqlite3.connect(data / "studio.sqlite") as db:
        sessions = [row[0] for row in db.execute("SELECT id FROM records WHERE kind='session'")]
    return entries == [] and sessions == []


def test_la07_sighup_is_a_graceful_exit(tmp_path):
    launched, credential = _client_launch(tmp_path)
    assert launched.request("GET", "/api/v1/session")[0] == 200
    code, _out, err = launched.stop(signal.SIGHUP)
    assert code == 0, err
    assert not (credential / "local-client.json").exists() and _purged(launched.data)


def test_la08_double_ctrl_c(tmp_path):
    launched, credential = _client_launch(tmp_path)
    started = time.monotonic()
    launched.process.send_signal(signal.SIGINT)
    time.sleep(0.2)
    launched.process.send_signal(signal.SIGINT)
    launched.process.communicate(timeout=15)
    assert launched.process.returncode == 130 and time.monotonic() - started < 15
    assert not (credential / "local-client.json").exists()


def _active_run(launched):
    """An owned studio.reference run (the built-in Studio provider) whose event stream stays open."""
    status, project, _h = launched.request("POST", "/api/v1/projects", {"name": "la09"})
    assert status == 201, project
    status, ready, _h = launched.request("POST", f"/api/v1/projects/{project['projectId']}/preflights",
                                         {"revision": project["revision"]})
    assert ready["status"] == "ready", ready
    status, started, _h = launched.request("POST", "/api/v1/runs", {"snapshotId": ready["snapshotId"],
                                                                     "preflightId": ready["preflightId"]},
                                           {"Idempotency-Key": "la09-run"})
    assert status == 202, started
    return started["runId"]


def test_la09_sigterm_with_an_open_event_stream(tmp_path):
    launched, credential = _client_launch(tmp_path)
    run_id = _active_run(launched)
    end = time.monotonic() + 30
    while launched.request("GET", f"/api/v1/runs/{run_id}")[1]["state"] != "running" and time.monotonic() < end:
        time.sleep(0.05)
    for _attempt in range(100):
        stream = socket.create_connection(("127.0.0.1", launched.port), timeout=30)
        stream.sendall((f"GET /api/v1/runs/{run_id}/events?streamVersion=1.1 HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{launched.port}\r\nCookie: studio_session={launched.cookie}\r\n"
                        "Accept: text/event-stream\r\n\r\n").encode())
        head = stream.recv(4096)
        if head.startswith(b"HTTP/1.1 200"):
            break
        stream.close()
        time.sleep(0.1)
    assert head.startswith(b"HTTP/1.1 200") and b"text/event-stream" in head, head
    stream.settimeout(0.5)
    try:
        while stream.recv(4096):
            pass
        open_after_head = False
    except socket.timeout:
        open_after_head = True
    assert open_after_head, "the event stream must still be open when the signal arrives"
    tree = psutil.Process(launched.process.pid).children(recursive=True)
    started = time.monotonic()
    code, _out, err = launched.stop(signal.SIGTERM, timeout=20)
    elapsed = time.monotonic() - started
    stream.close()
    assert code == 0, err
    assert elapsed <= 11, elapsed
    assert not (credential / "local-client.json").exists()
    # The launcher process tree is gone (review observation: no orphaned launcher or worker).
    assert not psutil.pid_exists(launched.process.pid) or psutil.Process(launched.process.pid).status() == \
        psutil.STATUS_ZOMBIE
    end = time.monotonic() + 10
    while any(child.is_running() and child.status() != psutil.STATUS_ZOMBIE for child in tree) and \
            time.monotonic() < end:
        time.sleep(0.05)
    assert not [child for child in tree if child.is_running() and child.status() != psutil.STATUS_ZOMBIE]


# -- LA-12 / LA-13 ------------------------------------------------------------------------------------

def test_la12_dx_options_are_consumed_in_both_spellings(tmp_path, monkeypatch):
    from xverse_studio.host import launcher as studio_launcher

    captured = []
    monkeypatch.setattr(studio_launcher, "main", lambda: captured.append(list(sys.argv)))
    options = dev_options(tmp_path)
    joined = [f"{options[index]}={options[index + 1]}" for index in range(0, len(options), 2)]
    for spelling in (options, joined):
        assert dx_launcher.main(["--data-dir", str(tmp_path / "d"), *spelling, "--port=9001"]) == 0
    assert captured == [["xverse-studio", "--data-dir", str(tmp_path / "d"), "--port=9001"]] * 2
    assert not any(token.startswith("--dx-") for argv in captured for token in argv)


@pytest.mark.parametrize("port", [["--port=9001"], ["--port", "9001"]])
def test_la12_credential_base_url_uses_studios_resolved_port(tmp_path, monkeypatch, port):
    from xverse_studio.host import launcher as studio_launcher

    credential = tmp_path / "cred"
    credential.mkdir(mode=0o700)
    seen = {}

    def serve(app, **options):
        seen["options"] = options
        seen["credential"] = json.loads((credential / "local-client.json").read_bytes())

    monkeypatch.setattr(studio_launcher.uvicorn, "run", serve)
    code = dx_launcher.main(["--data-dir", str(tmp_path / "data"), *port, "--local-client", "--local-client-dir",
                             str(credential)])
    assert code == 0
    assert seen["credential"]["baseUrl"] == "http://127.0.0.1:9001" and seen["credential"]["host"] == "127.0.0.1:9001"
    assert seen["options"]["port"] == 9001 and seen["options"]["timeout_graceful_shutdown"] == 10
    assert not (credential / "local-client.json").exists()


def test_la13_disposable_designation_on_a_root_with_formal_claims(tmp_path):
    ledger = tmp_path / "data" / "platform-runtime" / "renode.verilator" / "owner-claims.json"
    ledger.parent.mkdir(parents=True)
    (tmp_path / "data").chmod(0o700)
    ledger.write_text(json.dumps({"schemaVersion": "xverse.rtl-owner-claims/1.0", "providerId": "renode.verilator",
                                  "claims": [{"runId": "run-1", "status": "released"}]}))
    port = free_port()
    result = run("--data-dir", str(tmp_path / "data"), "--port", str(port), *formal_options(), "--local-client",
                 "--formal-disposable-root", env={"XDG_STATE_HOME": str(tmp_path / "state")})
    assert result.returncode == 2
    assert "--formal-disposable-root requires a data root without formal claims." in result.stderr
    assert "Studio: http" not in result.stdout
    assert not (tmp_path / "state").exists() or not list((tmp_path / "state").rglob("local-client.json"))


# -- successor r2: close on every exit path (X4-01) and signals during the close (X4-02) ----------------

def _credential_state(data, credential):
    issued = json.loads((data / "dx/local-client-issued.json").read_bytes())["entries"]
    with sqlite3.connect(data / "studio.sqlite") as db:
        sessions = [row[0] for row in db.execute("SELECT id FROM records WHERE kind='session'")]
    return (credential / "local-client.json").exists(), issued, sessions


def _root_lock_free(data):
    import fcntl

    roots = list((data / "platform-runtime" / "renode.verilator.dev").iterdir())
    assert len(roots) == 1
    descriptor = os.open(roots[0] / "owner.lock", os.O_RDWR)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False
    finally:
        os.close(descriptor)


def _in_process(tmp_path, *extra):
    credential = tmp_path / "cred"
    credential.mkdir(mode=0o700, exist_ok=True)
    return credential, ["--data-dir", str(tmp_path / "data"), "--port", str(free_port()), "--local-client",
                        "--local-client-dir", str(credential), *extra]


def test_r2_x401_closed_terminal_after_create_app_still_closes(tmp_path, monkeypatch):
    """Studio's first stdout line after create_app raises EIO: credential purged, root released."""
    from xverse_studio.host import launcher as studio_launcher

    def closed_terminal(*_args, **_kwargs):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(studio_launcher, "print", closed_terminal, raising=False)
    monkeypatch.setattr(studio_launcher.uvicorn, "run", lambda *_a, **_k: pytest.fail("must not serve"))
    credential, argv = _in_process(tmp_path, *dev_options(tmp_path))
    with pytest.raises(OSError):
        dx_launcher.main(argv)
    present, issued, sessions = _credential_state(tmp_path / "data", credential)
    assert (present, issued, sessions) == (False, [], [])
    assert _root_lock_free(tmp_path / "data")


def test_r2_x401_exception_in_install_dx_releases_the_runtime_root(tmp_path, monkeypatch):
    import xverse_studio_dx.api as dx_api

    def broken(*_args, **_kwargs):
        raise RuntimeError("install_dx failed")

    monkeypatch.setattr(dx_api, "install_dx", broken)
    _credential, argv = _in_process(tmp_path, *dev_options(tmp_path))
    with pytest.raises(RuntimeError):
        dx_launcher.main(argv)
    assert _root_lock_free(tmp_path / "data")


@pytest.mark.parametrize("sig,code", [(signal.SIGTERM, 0), (signal.SIGHUP, 0), (signal.SIGINT, 130)])
def test_r2_x401_signal_before_serving_prevents_serving_and_closes(tmp_path, monkeypatch, sig, code):
    from xverse_studio.host import launcher as studio_launcher
    from xverse_studio_dx import local_client

    original_start = local_client.LocalClientIssuer.start

    def start_then_signal(issuer):
        original_start(issuer)
        os.kill(os.getpid(), sig)  # lands on DX's handler before uvicorn installs its own

    monkeypatch.setattr(local_client.LocalClientIssuer, "start", start_then_signal)
    monkeypatch.setattr(studio_launcher.uvicorn, "run", lambda *_a, **_k: pytest.fail("must not serve"))
    previous = signal.getsignal(sig)
    credential, argv = _in_process(tmp_path)
    assert dx_launcher.main(argv) == code
    present, issued, sessions = _credential_state(tmp_path / "data", credential)
    assert (present, issued, sessions) == (False, [], [])
    assert signal.getsignal(sig) is previous  # an in-process call restores the handlers (X4-11)


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP, signal.SIGINT])
def test_r2_x402_signal_during_dx_close_is_deferred(tmp_path, monkeypatch, sig):
    from xverse_studio.host import launcher as studio_launcher
    from xverse_studio_dx.provider.adapter import RenodeVerilatorDevProvider

    calls = []

    def slow_close(binding):
        calls.append("close")
        os.kill(os.getpid(), sig)
        time.sleep(0.3)
        calls.append("closed")
        return True

    monkeypatch.setattr(RenodeVerilatorDevProvider, "close_backend_owner", slow_close)
    monkeypatch.setattr(studio_launcher.uvicorn, "run", lambda *_a, **_k: None)
    credential, argv = _in_process(tmp_path, *dev_options(tmp_path))
    assert dx_launcher.main(argv) == 0  # exit status unchanged by a deferred signal
    assert calls == ["close", "closed"]
    present, issued, sessions = _credential_state(tmp_path / "data", credential)
    assert (present, issued, sessions) == (False, [], [])
    assert _root_lock_free(tmp_path / "data")


def test_r2_x402_third_ctrl_c_during_dx_close_abandons(tmp_path, monkeypatch):
    from xverse_studio.host import launcher as studio_launcher
    from xverse_studio_dx.provider.adapter import RenodeVerilatorDevProvider

    def slow_close(binding):
        for _press in range(3):
            os.kill(os.getpid(), signal.SIGINT)
            time.sleep(0.1)
        time.sleep(0.3)
        return True

    monkeypatch.setattr(RenodeVerilatorDevProvider, "close_backend_owner", slow_close)
    monkeypatch.setattr(studio_launcher.uvicorn, "run", lambda *_a, **_k: None)
    credential, argv = _in_process(tmp_path, *dev_options(tmp_path))
    assert dx_launcher.main(argv) == 130
    # The remaining steps were abandoned (design.md 7.2): the credential file is still present.
    assert (credential / "local-client.json").exists()


# -- LA-11 (DX-T006): offline-mode option errors, verbatim (design.md 7.2) ------------------------------

@pytest.mark.parametrize("args,message", [
    (["--dx-prune-runtime-roots", "plan"], "--dx-prune-runtime-roots requires --dx-policy."),
    (["--dx-prune-runtime-roots", "apply", "--dx-policy", "/p"],
     "--dx-prune-runtime-roots apply requires --dx-prune-fingerprint."),
    (["--dx-prune-fingerprint", "sha256:x"], "--dx-prune-fingerprint requires --dx-prune-runtime-roots apply."),
    (["--dx-prune-runtime-roots", "plan", "--dx-policy", "/p", "--dx-prune-fingerprint", "sha256:x"],
     "--dx-prune-fingerprint requires --dx-prune-runtime-roots apply."),
    (["--dx-prune-runtime-roots", "plan", "--dx-policy", "/p", "--local-client"],
     "--dx-prune-runtime-roots accepts only --data-dir, --dx-policy and --dx-prune-fingerprint."),
    (["--dx-prune-runtime-roots", "plan", "--dx-policy", "/p", "--port", "9000"],
     "--dx-prune-runtime-roots accepts only --data-dir, --dx-policy and --dx-prune-fingerprint."),
    (["--dx-settle-dead-dev-runs", "apply"], "--dx-settle-dead-dev-runs apply requires --dx-settle-fingerprint."),
    (["--dx-settle-fingerprint", "sha256:x"], "--dx-settle-fingerprint requires --dx-settle-dead-dev-runs apply."),
    (["--dx-settle-dead-dev-runs", "plan", "--dx-policy", "/p"],
     "--dx-settle-dead-dev-runs accepts only --data-dir and --dx-settle-fingerprint."),
    (["--dx-settle-dead-dev-runs", "plan", "--renode-root", "/r"],
     "--dx-settle-dead-dev-runs accepts only --data-dir and --dx-settle-fingerprint."),
    (["--dx-prune-runtime-roots", "plan", "--dx-policy", "/p", "--dx-settle-dead-dev-runs", "plan"],
     "Choose one DX maintenance mode.")])
def test_la11_offline_mode_messages_are_verbatim(tmp_path, args, message):
    _refused(tmp_path, args, message)


# -- successor r3 (review round 2) ----------------------------------------------------------------------

@pytest.mark.parametrize("sig,code", [(signal.SIGTERM, 0), (signal.SIGHUP, 0), (signal.SIGINT, 130)])
def test_r3_x4r2_01_signal_in_the_pre_serve_window_stops_uvicorn(tmp_path, monkeypatch, sig, code):
    """The signal lands after `dx_uvicorn_run`'s pre-serve check and before uvicorn installs its handlers
    (inside `uvicorn.Config.__init__`, as review probe P1): uvicorn must stop on its own, no second signal."""
    import threading

    import uvicorn

    original_init = uvicorn.config.Config.__init__
    fired = []

    def init_then_signal(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        if not fired:
            fired.append(time.monotonic())
            os.kill(os.getpid(), sig)

    monkeypatch.setattr(uvicorn.config.Config, "__init__", init_then_signal)
    watchdog_fired = []
    done = threading.Event()

    def watchdog():
        if not done.wait(20):
            watchdog_fired.append(True)
            os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=watchdog, daemon=True).start()
    credential, argv = _in_process(tmp_path)
    started = time.monotonic()
    try:
        result = dx_launcher.main(argv)
    finally:
        done.set()
    assert fired, "the window was not reached"
    assert not watchdog_fired, "uvicorn kept serving after the recorded stop signal"
    assert result == code and time.monotonic() - started < 20
    present, issued, sessions = _credential_state(tmp_path / "data", credential)
    assert (present, issued, sessions) == (False, [], [])


def test_r3_x4r2_04_ctrl_c_after_the_close_finished_changes_nothing():
    launch = dx_launcher.Launch(None, None, None)
    launch.closing = launch.closed = True
    launch.interrupts = 2
    launch.on_signal(signal.SIGINT, None)  # third press after the close: deferred, never raises
    launch.on_signal(signal.SIGINT, None)
    assert launch.deferred == [signal.SIGINT, signal.SIGINT] and launch.signals == []
