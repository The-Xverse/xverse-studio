"""DX-T005: the `xverse-dx` CLI core (platform 025 contracts/cli.md section 7).

CL-01..CL-25, CL-27..CL-30, CL-33..CL-35, LC-08 and LC-16 through the real CLI client
(contracts/local-client-credential.md section 7), `test_code_table_is_total` and
`test_cli_imports_stdlib_only`; DX-T007 adds CL-31/CL-32 (`retarget`) and `ide-init`/`retarget` outputs to
CL-11/CL-12. CL-26 belongs to DX-T010.

Harness (section 7): a real Studio app (`create_app`) with the real dev binding (`install_from_launcher`) and the
DX router (`install_dx`), served by uvicorn on an ephemeral loopback port in a thread; the credential file is
written by a real `LocalClientIssuer`; `config.json` is written by the fixture (fixed `workspaceKey`, socket
path from the published base, `armToolchainDir` = dirname of `arm-none-eabi-gdb`, `xverseDxPath` = the console
script under test, mode 0600). Fixture workspaces are not git repositories except the tracked variant of CL-23.
The CLI runs as the installed console script `xverse-dx` (subprocess) except where a case needs an in-process
hook (CL-10 injected exception, CL-33 captured browser, LC-08/LC-16 the client class across rotations).
Ambiguous-transport cases use a test HTTP/1.1 relay (`Proxy`) that rewrites Host/Origin to Studio's values and
can drop a response after Studio processed the request, answer 502 itself, run a side effect before forwarding
or rewrite a body; the CLI addresses it through a credential copy whose `baseUrl`/`host` name the relay. Fault
cases patch the in-process binding instance (readiness, dispatch admission, socket witness) or wrap Studio's
run read (CL-25); no product test hook exists. Sessions are real Renode/Verilator sessions in the owned bwrap
sandbox wherever a case needs a session (native); CL-09 uses real `xverse-studio-dx` launcher subprocesses.
Every `--json` output is validated against the Studio schema copy (`cli-output.schema.json` with the
`debug-readiness.schema.json` registry entry); browser opening is disabled for subprocesses (`BROWSER`).

Successor r1 (review round 1, erratum E-18): the relay answers the launcher identity challenge itself with the
credential's serverKey (it is a test fixture that knows the key); `studio --open` hands the browser only a
one-shot page path (CL-11/CL-12 capture the opener argv); impostor-server, unsafe-bwrap, double-401, SIGTERM,
doctor fail-path and validator cases are added.
"""

from __future__ import annotations

import ast
import errno
import fcntl
import hashlib
import http.client
import http.server
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import threading
import time
import urllib.parse as urllib_parse

import psutil
import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
import uvicorn

import dx_native as N
import xverse_studio_dx
from xverse_studio.api.app import create_app
from xverse_studio_dx import local_client
from xverse_studio_dx.api import DxContext, install_dx
from xverse_studio_dx.cli import client as cli_client
from xverse_studio_dx.cli import ide as ide_module  # noqa: E402
from xverse_studio_dx.cli import main as cli_main
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)
from xverse_studio_dx.provider import PROVIDER_ID, install_from_launcher
from xverse_studio_dx.provider.adapter import RenodeVerilatorDevProvider
from xverse_studio_dx.provider.preparation import DevRefusal

XDX = N.BIN / "xverse-dx"
REPO = Path(__file__).resolve().parents[2]
SCHEMAS = Path(xverse_studio_dx.__file__).parent / "schemas"
CLI_SOURCES = Path(xverse_studio_dx.__file__).parent / "cli"
OUTPUTS: list[tuple[list[str], str, str]] = []
RESTART_REMEDY = "Restart the launcher; a new runtime root is used."


# -- schema --------------------------------------------------------------------------------------------

def _validator():
    output = json.loads((SCHEMAS / "cli-output.schema.json").read_text())
    readiness = json.loads((SCHEMAS / "debug-readiness.schema.json").read_text())
    registry = Registry().with_resources([(output["$id"], Resource.from_contents(output)),
                                          (readiness["$id"], Resource.from_contents(readiness))])
    return Draft202012Validator(output, registry=registry)


VALIDATOR = _validator()


def schema_errors(value):
    return [error.message for error in VALIDATOR.iter_errors(value)]


# -- in-process Studio with the real dev binding ----------------------------------------------------------

class Studio:
    def __init__(self, base: Path, *, policy=None, hdk=None, hdk_trust=None):
        self.base = Path(base)
        self.base.mkdir(parents=True, exist_ok=True)
        self.data = self.base / "data"
        self.port = N.free_port()
        self.credential = self.base / "cred"
        self.credential.mkdir(mode=0o700, exist_ok=True)
        self.policy = N.write_policy(self.base / "policy.json", **(policy or {}))
        binding = install_from_launcher(self.data, renode_root=N.env_path("RENODE_ROOT"),
                                        hdk_root=hdk or N.env_path("DX_HDK"),
                                        hdk_trust=hdk_trust or N.env_path("DX_HDK_TRUST"),
                                        policy_path=self.policy, launcher_instance_id=secrets.token_hex(16),
                                        report=lambda _message: None)
        assert isinstance(binding, RenodeVerilatorDevProvider), binding.descriptor()
        self.binding = binding
        self.app = create_app(self.data, allowed_hosts=[f"127.0.0.1:{self.port}", f"localhost:{self.port}"],
                              bootstrap_token="boot", installed_providers={PROVIDER_ID: binding})
        self.issuer = local_client.LocalClientIssuer(store=self.app.state.studio.store, data_root=self.data,
                                                     credential_dir=self.credential, port=self.port,
                                                     launcher_instance_id=binding.launcher_instance_id)
        install_dx(self.app, DxContext(binding, self.issuer, False, binding.socket_base, binding.launcher_instance_id,
                                       self.port, data_root=self.data, credential_directory=self.credential))
        self.issuer.start()
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning",
                                                    access_log=False, timeout_graceful_shutdown=10))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        end = time.monotonic() + 20
        while not self.server.started and time.monotonic() < end:
            time.sleep(0.01)
        assert self.server.started
        self.closed = False

    @property
    def store(self):
        return self.app.state.studio.store

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.server.should_exit = True  # lifespan shutdown: runs.shutdown() closes the dev owner (CN-08)
        self.thread.join(30)
        self.binding.close_backend_owner()
        self.binding.release_runtime_root()
        self.issuer.stop()
        survivors = sandbox_descendants()
        for process in survivors:
            try:
                process.kill()
            except psutil.Error:
                pass
        assert not survivors, f"sandbox processes survived the owner close: {survivors}"

    # -- test-side HTTP (the stimulus a browser or another client would send) --

    def secret(self):
        return json.loads((self.credential / "local-client.json").read_bytes())

    def request(self, method, path, body=None, headers=None):
        secret = self.secret()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            base = {"Host": f"127.0.0.1:{self.port}", "Origin": f"http://127.0.0.1:{self.port}",
                    "Cookie": "studio_session=" + secret["sessionCookie"]}
            if method != "GET":
                base["X-CSRF-Token"] = secret["csrfToken"]
            if body is not None:
                base["Content-Type"] = "application/json"
            connection.request(method, path, body=None if body is None else json.dumps(body),
                               headers={**base, **(headers or {})})
            response = connection.getresponse()
            data = response.read()
            return response.status, (json.loads(data) if data else None), dict(response.getheaders())
        finally:
            connection.close()

    def json(self, method, path, body=None, headers=None):
        status, value, _headers = self.request(method, path, body, headers)
        assert 200 <= status < 300, (status, value)
        return value

    def status(self):
        return self.json("GET", "/api/v1/dx/status")

    def projection(self, run_id):
        return self.json("GET", f"/api/v1/dx/runs/{run_id}/session")

    def runs(self, project_id):
        return self.json("GET", f"/api/v1/runs?projectId={project_id}&limit=200")["items"]

    def wait(self, run_id, predicate, timeout=90):
        end = time.monotonic() + timeout
        value = None
        while time.monotonic() < end:
            value = self.projection(run_id)
            if predicate(value):
                return value
            time.sleep(0.1)
        raise AssertionError(json.dumps(value)[:2000])

    def wait_terminal(self, run_id, timeout=90):
        return self.wait(run_id, lambda v: v["state"] in ("stopped", "failed")
                         and v["cleanup"] not in ("in-progress", "not_started"), timeout)

    def command(self, run_id, kind):
        run = self.json("GET", f"/api/v1/runs/{run_id}")
        status, value, _h = self.request("POST", f"/api/v1/runs/{run_id}/commands",
                                         {"kind": kind, "expectedStateVersion": run["stateVersion"]},
                                         {"Idempotency-Key": "test-" + secrets.token_hex(8)})
        assert status == 202, value
        return value

    def admit(self, data: bytes):
        name = self.data / "dx/inbox" / (hashlib.sha256(data).hexdigest() + ".elf")
        descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        return self.json("POST", "/api/v1/dx/firmware-admissions",
                         {"sha256": N.H(data), "sizeBytes": len(data), "hdkId": N.HDK_ID, "hdkVersion": N.HDK_VERSION,
                          "source": {"commit": None, "dirty": None, "dirtyDiffDigest": None}},
                         {"Idempotency-Key": "test-" + secrets.token_hex(8)})


def sandbox_descendants():
    try:
        tree = psutil.Process().children(recursive=True)
    except psutil.Error:
        return []
    found = []
    for process in tree:
        try:
            if process.name() in ("bwrap", "renode", "Renode") and process.status() != psutil.STATUS_ZOMBIE:
                found.append(process)
        except psutil.Error:
            continue
    return found


# -- workspace ---------------------------------------------------------------------------------------------

class Workspace:
    def __init__(self, path, key, config, project):
        self.path, self.key, self.config, self.project = path, key, config, project

    @property
    def dir(self):
        return self.path / ".xverse-dx"

    def session(self):
        path = self.dir / "session.json"
        return json.loads(path.read_bytes()) if path.exists() else None

    def pending(self):
        path = self.dir / "pending.json"
        return json.loads(path.read_bytes()) if path.exists() else None

    def write_config(self, **changes):
        self.config.update(changes)
        path = self.dir / "config.json"
        path.unlink(missing_ok=True)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            stream.write(json.dumps(self.config, sort_keys=True))


def make_workspace(studio, base: Path, fw, *, name="ws", status=None, request=None):
    """`config.json` as cli.md section 7 prescribes; `request` defaults to the in-process Studio."""
    path = Path(base) / name
    (path / "build").mkdir(parents=True)
    for target in ("firmware-v1", "firmware-v2"):
        shutil.copyfile(fw[target], path / "build" / f"{target}.elf")
    key = "w-" + secrets.token_hex(8)
    request = request or studio.json
    project = request("POST", "/api/v1/dx/projects", {"name": f"{name} (DX) {key}", "irqConnected": True})
    status = status or request("GET", "/api/v1/dx/status")
    config = {"schemaVersion": "xverse.dx-workspace/1.0", "workspaceKey": key, "projectId": project["projectId"],
              "elfPath": "build/firmware-v1.elf", "hdkId": status["hdk"]["hdkId"],
              "hdkVersion": status["hdk"]["version"], "buildTaskLabel": "build firmware-v1",
              "armToolchainDir": os.path.dirname(shutil.which("arm-none-eabi-gdb")),
              "dataDir": str(studio.data if studio is not None else base / "data"),
              "socketPath": f"{status['socketBase']}/xverse-dx/{key}/gdb.sock", "irqConnected": True,
              "xverseDxPath": str(XDX), "generatedLaunchSha256": None, "generatedTasksSha256": None}
    (path / ".xverse-dx").mkdir(mode=0o700)
    workspace = Workspace(path, key, config, project)
    workspace.write_config()
    return workspace


# -- CLI runner --------------------------------------------------------------------------------------------

class Result:
    def __init__(self, argv, completed, json_mode):
        self.argv, self.code = argv, completed.returncode
        self.stdout, self.stderr = completed.stdout, completed.stderr
        self.value = None
        if json_mode:
            lines = [line for line in completed.stdout.splitlines() if line.strip()]
            assert len(lines) == 1, f"exactly one JSON object expected on stdout: {completed.stdout!r} {self.stderr}"
            self.value = json.loads(lines[0])
            errors = schema_errors(self.value)
            assert not errors, (errors, self.value)
            assert self.value["exitCode"] == self.code, (self.value, self.stderr)
        assert len(completed.stderr.splitlines()) <= 200

    @property
    def result(self):
        return self.value["result"]

    @property
    def error(self):
        return self.value["error"]


def cli_env(extra=None):
    environment = {**os.environ, "BROWSER": "true", "PYTHONDONTWRITEBYTECODE": "1"}
    environment.pop("DISPLAY", None)
    environment.update(extra or {})
    return environment


def cli_argv(workspace, credential, args, json_mode=True, data_dir=None):
    argv = [str(XDX), *args]
    if workspace is not None:
        argv += ["--workspace", str(workspace.path if isinstance(workspace, Workspace) else workspace)]
    if credential is not None:
        argv += ["--local-client-dir", str(credential)]
    if data_dir is not None:
        argv += ["--data-dir", str(data_dir)]
    if json_mode:
        argv.append("--json")
    return argv


def cli(credential, workspace, *args, json_mode=True, timeout=240, env=None, data_dir=None) -> Result:
    argv = cli_argv(workspace, credential, args, json_mode, data_dir)
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=cli_env(env))
    OUTPUTS.append((argv, completed.stdout, completed.stderr))
    return Result(argv, completed, json_mode)


def background(credential, workspace, *args, env=None):
    argv = cli_argv(workspace, credential, args)
    return argv, subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=cli_env(env))


def finish(argv, process, timeout=240) -> Result:
    stdout, stderr = process.communicate(timeout=timeout)
    OUTPUTS.append((argv, stdout, stderr))
    return Result(argv, subprocess.CompletedProcess(argv, process.returncode, stdout, stderr), True)


# -- relay with fault injection (section 7) -------------------------------------------------------------------

class Proxy:
    """HTTP relay to Studio; rules act on the Nth matching request (drop / 502 before / 502 after / side
    effect before forwarding / body rewrite)."""

    def __init__(self, studio: Studio, base: Path):
        self.studio = studio
        self.rules = []
        self.log = []
        self.identities = []      # client ports of the connections whose identity challenge the relay answered
        self.foreign = []         # requests of other local processes (no CLI contract header): refused, not relayed
        self.connections = set()  # live client connections (closed by close())
        # Review X9-02 diagnostics: one record per accepted connection (accept order, monotonic time, peer, whether
        # its identity was proved, every request with the credential headers it carried) and the violations: a
        # Cookie or x-csrf-token received on a connection before its identity proof (a CLI defect if ever seen).
        self.accepted = []
        self.violations = []
        self.lock = threading.Lock()
        proxy = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"  # keep-alive: the CLI proves the listener once per connection (E-19)

            def log_message(self, *_args):
                pass

            def setup(self):
                super().setup()
                proxy.connections.add(self.connection)
                with proxy.lock:
                    self.record = {"order": len(proxy.accepted), "acceptedAt": round(time.monotonic(), 6),
                                   "peer": list(self.client_address), "proved": False, "requests": []}
                    proxy.accepted.append(self.record)

            def finish(self):
                proxy.connections.discard(self.connection)
                super().finish()

            def _relay(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else None
                peer = self.client_address[1]
                carried = {"t": round(time.monotonic(), 6), "method": self.command, "path": self.path,
                           "cookie": self.headers.get("Cookie") is not None,
                           "csrf": self.headers.get("x-csrf-token") is not None,
                           "contract": self.headers.get("x-studio-contract-version"),
                           "agent": self.headers.get("User-Agent")}
                self.record["requests"].append(carried)
                if (carried["cookie"] or carried["csrf"]) and not self.record["proved"]:
                    proxy.violations.append({"connection": self.record["order"], "peer": peer, **carried})
                # DX-T009 r1 (E-28): the relay listens on an ephemeral loopback port that any local process can
                # reach (a Go net/http client on this host was observed sending `GET /`). Only the CLI's requests
                # (which always carry its contract header) are relayed and logged; anything else is refused and
                # recorded separately, so it never counts as a CLI request.
                if self.headers.get("x-studio-contract-version") is None:
                    proxy.foreign.append({"method": self.command, "path": self.path, "peer": peer,
                                          "agent": self.headers.get("User-Agent"), "cookie": carried["cookie"],
                                          "csrf": carried["csrf"], "connection": self.record["order"]})
                    return self._send(404, b"")
                if self.path.startswith("/dx/identity?challenge="):
                    # The relay is the CLI's server here: it proves the credential's key for its own port.
                    proxy.identities.append(peer)
                    self.record["proved"] = True
                    secret = proxy.studio.secret()
                    challenge = self.path.split("=", 1)[1]
                    proof = local_client.identity_proof(secret["serverKey"], challenge, proxy.port,
                                                        secret["launcherInstanceId"])
                    return self._send(200, json.dumps({"schemaVersion": "xverse.dx-identity/1.0",
                                                       "launcherInstanceId": secret["launcherInstanceId"],
                                                       "proof": proof}).encode(), "application/json")
                action, extra = proxy.decide(self.command, self.path, body)
                proxy.log.append({"method": self.command, "path": self.path, "action": action, "peer": peer,
                                  "idempotencyKey": self.headers.get("Idempotency-Key"),
                                  "body": json.loads(body) if body else None,
                                  "cookie": bool(self.headers.get("Cookie"))})
                if action == "502-before":
                    return self._send(502, b"")
                if extra.get("before"):
                    extra["before"]()
                if extra.get("body") is not None:
                    body = json.dumps(extra["body"](json.loads(body))).encode()
                headers = {key: value for key, value in self.headers.items()
                           if key.lower() not in ("host", "origin", "content-length", "connection")}
                headers["Host"] = f"127.0.0.1:{proxy.studio.port}"
                headers["Origin"] = f"http://127.0.0.1:{proxy.studio.port}"
                connection = http.client.HTTPConnection("127.0.0.1", proxy.studio.port, timeout=30)
                try:
                    connection.request(self.command, self.path, body=body, headers=headers)
                    response = connection.getresponse()
                    data, status = response.read(), response.status
                    content_type = response.getheader("Content-Type")
                finally:
                    connection.close()
                if action == "drop":
                    self.close_connection = True
                    try:
                        self.connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return None
                if action == "502-after":
                    return self._send(502, b"")
                return self._send(status, data, content_type)

            def _send(self, status, data, content_type=None):
                self.send_response(status)
                if content_type:
                    self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_DELETE = _relay

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.credential = Path(base) / "cred-proxy"
        self.credential.mkdir(mode=0o700, exist_ok=True)
        self.refresh()

    def refresh(self):
        value = self.studio.secret()
        value.update(baseUrl=f"http://127.0.0.1:{self.port}", host=f"127.0.0.1:{self.port}")
        target = self.credential / "local-client.json"
        target.unlink(missing_ok=True)
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            stream.write(json.dumps(value))

    def rule(self, method, pattern, action="forward", *, nth=1, times=1, before=None, body=None):
        self.rules.append({"method": method, "pattern": re.compile(pattern), "action": action, "nth": nth,
                           "times": times, "seen": 0, "before": before, "body": body})

    def decide(self, method, path, _body):
        for rule in self.rules:
            if rule["method"] == method and rule["pattern"].search(path):
                rule["seen"] += 1
                if rule["nth"] <= rule["seen"] < rule["nth"] + rule["times"]:
                    return rule["action"], {"before": rule["before"], "body": rule["body"]}
        return "forward", {}

    def diagnostics(self):
        return {"port": self.port, "identities": self.identities, "violations": self.violations,
                "foreign": self.foreign, "connections": self.accepted, "log": self.log}

    def close(self):
        if os.environ.get("DX_RELAY_DIAG_DIR"):  # X9-02: every relay's per-connection record, for the loop evidence
            directory = Path(os.environ["DX_RELAY_DIAG_DIR"])
            directory.mkdir(parents=True, exist_ok=True)
            (directory / f"relay-{time.time_ns()}.json").write_text(json.dumps(self.diagnostics(), default=str))
        self.server.shutdown()
        self.server.server_close()
        for connection in list(self.connections):
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


# -- fixtures --------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def fw():
    return N.firmware()


@pytest.fixture
def studio(tmp_path):
    instance = Studio(tmp_path / "studio")
    yield instance
    instance.close()


@pytest.fixture
def ws(studio, tmp_path, fw):
    return make_workspace(studio, tmp_path, fw)


@pytest.fixture
def proxy(studio, tmp_path):
    relay = Proxy(studio, tmp_path)
    yield relay
    relay.close()
    # Review X9-02: no relay may ever receive the credential on a connection before its identity proof.
    assert relay.violations == [], relay.diagnostics()


def sign_in_removers(since: float):
    """Sign-in page removers (erratum E-19) started at or after `since` by this user."""
    found = []
    for process in psutil.process_iter(["cmdline", "create_time", "uids"]):
        try:
            cmdline = process.info["cmdline"] or []
            if (cli_main.SIGN_IN_REMOVER_MARKER in cmdline and process.info["create_time"] >= since - 1
                    and process.info["uids"].real == os.getuid()):
                found.append(process)
        except (psutil.Error, TypeError, AttributeError):
            continue
    return found


def end_sign_in_removers(since: float) -> int:
    removers = sign_in_removers(since)
    for process in removers:
        try:
            process.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs(removers, timeout=10)
    return len(removers)


@pytest.fixture(autouse=True)
def no_survivors():
    N.LAUNCHED.clear()
    started = time.time()
    yield
    for launched in list(N.LAUNCHED):
        if launched.process.poll() is None:
            launched.stop(signal.SIGTERM, timeout=30)
    end_sign_in_removers(started)
    assert N.reap_survivors() == 0


def stop_session(studio, ws):
    """Test cleanup of a ready session through the CLI itself."""
    result = cli(studio.credential, ws, "stop")
    assert result.code == 0, (result.value, result.stderr)
    return result


def operations_of(studio, run_id):
    with sqlite3.connect(studio.data / "studio.sqlite") as db:
        rows = [json.loads(row[0]) for row in db.execute("SELECT body FROM records WHERE kind='operation'")]
    return [row for row in rows if row.get("runId") == run_id]


# == CL-01 .. CL-05 ==============================================================================================

def test_cl01_every_command_with_studio_down_reports_unreachable(studio, ws, tmp_path):
    down = tmp_path / "cred-down"
    down.mkdir(mode=0o700)
    (down / "local-client.json").write_bytes((studio.credential / "local-client.json").read_bytes())
    (down / "local-client.json").chmod(0o600)
    studio.close()
    commands = [("doctor",), ("prepare",), ("run",), ("debug",), ("status", "--run-id", "run-x"),
                ("stop", "--run-id", "run-x"), ("studio", "--open"), ("maintenance", "firmware-prune", "--plan")]
    for command in commands:
        result = cli(down, ws, *command)
        assert result.code == 4, (command, result.value)
        assert result.error["code"] == "DX_STUDIO_UNREACHABLE", (command, result.value)
        assert result.value["command"] == command[0]


def test_cl02_unknown_flag_is_usage(tmp_path):
    for argv in (["run", "--bogus"], ["--bogus"], [], ["prepare", "--elf"]):
        result = cli(None, None, *argv)
        assert result.code == 2 and result.error["code"] == "DX_USAGE" and result.value["command"] == "usage", argv
    for argv in (["test"], ["test", "--suite", "reference-formal"], ["test", "--suite", "other", "--junit", "x.xml"]):
        result = cli(None, None, *argv)  # DX-T010: --suite reference-formal and --junit are required
        assert result.code == 2 and result.error["code"] == "DX_USAGE", argv
    for argv in (["ide-init"], ["ide-init", "--build-task", "b"], ["retarget", "--project", "p", "--new-project"]):
        result = cli(None, None, *argv)  # DX-T007: required options and exclusive choices
        assert result.code == 2 and result.error["code"] == "DX_USAGE", argv


def test_cl03_prepare_twice_same_admission_no_new_revision(studio, ws):
    first = cli(studio.credential, ws, "prepare")
    assert first.code == 0, (first.value, first.stderr)
    second = cli(studio.credential, ws, "prepare")
    assert second.code == 0, second.value
    assert second.result["admission"]["admissionId"] == first.result["admission"]["admissionId"]
    assert second.result["revision"] == first.result["revision"]
    assert first.result["revision"] == ws.project["revision"] + 1
    assert not list((studio.data / "dx/inbox").iterdir())  # the route consumed the staged ELF


def _browser_edit(studio, project_id, path_suffix, change):
    project = studio.json("GET", f"/api/v1/projects/{project_id}")
    document_id, document = next((key, doc) for key, doc in project["documents"].items()
                                 if doc["path"].endswith(path_suffix))
    value = json.loads(document["content"])
    change(value)
    return studio.json("PUT", f"/api/v1/projects/{project_id}/documents/{document_id}",
                       {"content": json.dumps(value, indent=2, ensure_ascii=False) + "\n",
                        "format": document.get("format", "json")}, {"If-Match": f'"{project["revision"]}"'})


def test_cl04_concurrent_description_edit_is_retried_once_and_kept(studio, ws, proxy):
    def edit():
        _browser_edit(studio, ws.project["projectId"], "scenario.xdl.json",
                      lambda value: value["metadata"].__setitem__("description", "edited in the browser"))

    proxy.rule("PUT", r"/api/v1/dx/projects/.*/inputs$", before=edit)
    result = cli(proxy.credential, ws, "prepare")
    assert result.code == 0, (result.value, result.stderr)
    assert "retrying once" in result.stderr
    puts = [entry for entry in proxy.log if entry["method"] == "PUT"]
    assert len(puts) == 2
    project = studio.json("GET", f"/api/v1/projects/{ws.project['projectId']}")
    texts = {doc["path"]: doc["content"] for doc in project["documents"].values()}
    scenario = json.loads(next(text for path, text in texts.items() if path.endswith("scenario.xdl.json")))
    deployment = json.loads(next(text for path, text in texts.items() if path.endswith("deployment.xdl.json")))
    assert scenario["metadata"]["description"] == "edited in the browser"
    assert deployment["spec"]["artifacts"][0]["digest"] == result.result["admission"]["firmwareSha256"]


def test_cl05_concurrent_firmware_edit_is_a_revision_conflict(studio, ws, proxy, fw):
    other = studio.admit(fw["firmware-v2"].read_bytes())

    def edit():
        def change(value):
            value["spec"]["artifacts"][0]["sourceRef"] = other["firmwareUri"]
            value["spec"]["artifacts"][0]["digest"] = other["firmwareSha256"]
        _browser_edit(studio, ws.project["projectId"], "deployment.xdl.json", change)

    proxy.rule("PUT", r"/api/v1/dx/projects/.*/inputs$", before=edit)
    result = cli(proxy.credential, ws, "prepare")
    assert result.code == 3 and result.error["code"] == "REVISION_CONFLICT", (result.value, result.stderr)
    assert result.error["httpStatus"] == 412


# == CL-06 .. CL-10 ==============================================================================================

def test_cl06_dropped_start_response_then_debug_adopts(studio, ws, proxy):
    proxy.rule("POST", r"^/api/v1/runs$", "drop")
    first = cli(proxy.credential, ws, "debug")
    assert first.code == 4 and first.error["code"] == "DX_STUDIO_UNREACHABLE", first.value
    assert ws.pending() is not None and ws.session() is None
    second = cli(proxy.credential, ws, "debug")
    assert second.code == 0, (second.value, second.stderr)
    assert "adopted" in second.stderr
    runs = studio.runs(ws.project["projectId"])
    assert len(runs) == 1 and second.result["runId"] == runs[0]["runId"]
    assert ws.pending() is None and ws.session()["phase"] == "ready"
    stop_session(studio, ws)


def test_cl07_second_debug_waits_20_s_for_the_lock_then_busy(studio, ws):
    descriptor = os.open(ws.dir / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)  # the first invocation holding the lock (test hook)
        started = time.monotonic()
        result = cli(studio.credential, ws, "debug")
        elapsed = time.monotonic() - started
    finally:
        os.close(descriptor)
    assert result.code == 4 and result.error["code"] == "DX_WORKSPACE_BUSY", result.value
    assert 19.5 <= elapsed <= 30, elapsed
    assert studio.runs(ws.project["projectId"]) == []


def test_cl08_stop_with_cleanup_unknown_exits_5_and_keeps_the_handle(studio, ws, monkeypatch):
    from xverse_studio_dx.provider import sandbox

    ready = cli(studio.credential, ws, "debug")
    assert ready.code == 0, (ready.value, ready.stderr)
    monkeypatch.setattr(sandbox, "wait_socket_refuses", lambda _path, _deadline: False)  # witness fails
    result = cli(studio.credential, ws, "stop")
    assert result.code == 5 and result.error["code"] == "DX_CLEANUP_UNKNOWN", (result.value, result.stderr)
    assert result.result["cleanup"] == "unknown"
    assert ws.session() is not None and ws.session()["runId"] == ready.result["runId"]


def test_cl09_launcher_killed_relaunch_debug_discards_the_orphaned_handle(tmp_path, fw):
    data = tmp_path / "data"
    first = N.Launcher(tmp_path / "l1", data=data).wait_up()

    def request(method, path, body=None):
        status, value = first.request(method, path, body)
        assert 200 <= status < 300, value
        return value

    class Root:
        pass

    root = Root()
    root.data = data
    workspace = make_workspace(root, tmp_path, fw, request=request)
    ready = cli(first.credential, workspace, "debug")
    assert ready.code == 0, (ready.value, ready.stderr)
    old = ready.result["runId"]
    renode = [process.pid for process in first.descendants() if process.name() in ("renode", "Renode")]
    first.process.kill()
    first.process.wait(timeout=10)
    assert N.wait_gone(renode, 2.0), "renode survived the launcher by more than 2 s"
    second = N.Launcher(tmp_path / "l2", data=data, policy=first.policy).wait_up()
    try:
        again = cli(second.credential, workspace, "debug")
        assert again.code == 0, (again.value, again.stderr)
        assert f"DX_SESSION_ORPHANED: run {old} was started by a previous Studio launcher" in again.stderr
        assert again.result["runId"] != old and workspace.session()["runId"] == again.result["runId"]
        assert again.result["debug"]["attach"]["socketPath"] == workspace.config["socketPath"]  # reclaimed
        with sqlite3.connect(data / "studio.sqlite") as db:
            operations = [json.loads(row[0]) for row in db.execute("SELECT body FROM records WHERE kind='operation'")]
        assert [op for op in operations if op.get("runId") == old and op.get("kind") != "start"] == []
        stopped = cli(second.credential, workspace, "stop")
        assert stopped.code == 0, stopped.value
    finally:
        second.stop(signal.SIGTERM)


def test_cl10_injected_exception_is_internal_error(tmp_path, monkeypatch, capsys):
    def boom(_ctx):
        raise RuntimeError("injected")

    monkeypatch.setitem(cli_main.HANDLERS, "status", boom)
    code = cli_main.main(["status", "--run-id", "run-x", "--workspace", str(tmp_path), "--json"])
    value = json.loads(capsys.readouterr().out)
    assert code == 4 and value["error"]["code"] == "DX_INTERNAL_ERROR" and value["exitCode"] == 4
    assert schema_errors(value) == []


# == CL-11 / CL-12: every command's output, and no secret anywhere =================================================

@pytest.fixture(scope="module")
def sequence(tmp_path_factory, fw):
    """One run of every DX-T005 command against a real Studio, outputs retained for CL-11 and CL-12."""
    base = tmp_path_factory.mktemp("cl11")
    started = time.time()
    instance = Studio(base / "studio")
    captured = base / "browser-argv.txt"
    page_copy = base / "sign-in-page.html"
    opener = base / "capture-browser.sh"
    # A browser stand-in: records its whole argv and loads the page it was given (a file:// URL).
    opener.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$0\" \"$@\" > {captured}\n"
                      f"page=\"${{1#file://}}\"\ncat \"$page\" > {page_copy}\n")
    opener.chmod(0o700)
    results = {}
    try:
        workspace = make_workspace(instance, base, fw)
        cred = instance.credential
        results["doctor"] = cli(cred, workspace, "doctor")
        results["prepare"] = cli(cred, workspace, "prepare")
        results["run"] = cli(cred, workspace, "run")
        results["status"] = cli(cred, workspace, "status", "--run-id", results["run"].result["runId"])
        results["debug"] = cli(cred, workspace, "debug")
        results["status-handle"] = cli(cred, workspace, "status")
        results["studio"] = cli(cred, workspace, "studio")
        results["studio-open"] = cli(cred, workspace, "studio", "--open", env={"BROWSER": str(opener)})
        results["stop"] = cli(cred, workspace, "stop")
        results["stop-none"] = cli(cred, workspace, "stop")
        results["plan"] = cli(cred, workspace, "maintenance", "firmware-prune", "--plan", "--keep-newest", "0")
        results["apply"] = cli(cred, workspace, "maintenance", "firmware-prune", "--apply",
                               results["plan"].result["planId"])
        ide_ws = base / "ide-ws"  # DX-T007: ide-init and retarget outputs (CL-11/CL-12)
        ide_ws.mkdir()
        results["ide-init"] = cli(cred, ide_ws, "ide-init", "--build-task", "build firmware-v1", "--elf",
                                  "build/firmware-v1.elf", "--write", data_dir=instance.data)
        results["retarget"] = cli(cred, ide_ws, "retarget")
        results["retarget-write"] = cli(cred, ide_ws, "retarget", "--write")
        results["usage"] = cli(None, None, "frobnicate")
        results["human"] = cli(cred, workspace, "status", "--run-id", results["run"].result["runId"],
                               json_mode=False)
        secret = instance.secret()
        page = page_copy.read_text() if page_copy.exists() else ""
        found = re.search(r"/dx/sign-in#([A-Za-z0-9_-]{43})", page)
        token = found.group(1) if found else None
        argv = captured.read_text() if captured.exists() else ""
        files = {path: path.read_bytes() for root in (workspace.path, ide_ws) for path in root.rglob("*")
                 if path.is_file()}
        yield {"results": results, "secret": secret, "token": token, "files": files, "workspace": workspace,
               "opener_argv": argv}
    finally:
        end_sign_in_removers(started)
        instance.close()


def test_cl11_every_command_output_is_valid_against_its_defs_type(sequence):
    results = sequence["results"]
    for name, result in results.items():
        if result.value is not None:
            assert schema_errors(result.value) == [], name
    assert results["doctor"].code == 0, results["doctor"].value
    assert [check["id"] for check in results["doctor"].result["checks"]] == list(cli_main.DOCTOR_ORDER)
    assert results["prepare"].code == 0 and results["run"].code == 0, results["run"].value
    run = results["run"].result
    assert run["stopReason"] == "run-completed" and run["cleanup"] == "released"
    assert run["observation"]["words"] == N.GOOD
    assert results["debug"].code == 0 and results["debug"].result["readiness"]["status"] == "ready"
    assert results["status-handle"].result["runId"] == results["debug"].result["runId"]
    assert results["studio"].result == {"url": results["studio"].result["url"], "opened": False,
                                        "signInUrlIssued": False}
    assert re.fullmatch(r"http://127\.0\.0\.1:\d+/\?project=[^&]+&run=run-[A-Za-z0-9._-]+",
                        results["studio"].result["url"])
    assert results["studio-open"].result["signInUrlIssued"] is True
    assert results["stop"].code == 0 and results["stop"].result["stopReason"] == "user-stop"
    assert results["stop-none"].code == 0 and results["stop-none"].result is None
    assert results["plan"].result["status"] == "planned" and results["apply"].result["status"] == "applied"
    assert results["apply"].code == 0
    assert results["usage"].code == 2 and results["human"].code == 0 and "run-completed" in results["human"].stdout
    assert results["ide-init"].code == 0 and results["ide-init"].result["applied"] is True
    assert results["retarget"].code == 0 and results["retarget"].result["written"] is False
    assert results["retarget-write"].code == 0 and [item["action"] for item in results["retarget-write"].result[
        "files"]] == ["unchanged", "regenerated", "regenerated"]


def test_cl12_no_cookie_csrf_or_sign_in_token_in_files_or_output(sequence):
    secret, token = sequence["secret"], sequence["token"]
    assert token and re.fullmatch(r"[A-Za-z0-9_-]{43}", token), "the sign-in URL was not issued"
    # Erratum E-18 (review X5-01): the opener's argv (readable in /proc by other users) holds only the page path.
    argv = sequence["opener_argv"]
    assert "file://" in argv and "sign-in.html" in argv and token not in argv and "/dx/sign-in" not in argv
    assert sequence["results"]["studio-open"].result["opened"] is True
    needles = [secret["sessionCookie"], secret["csrfToken"], secret["serverKey"], token]
    for name, result in sequence["results"].items():
        for needle in needles:
            assert needle not in result.stdout and needle not in result.stderr, name
    for path, data in sequence["files"].items():
        for needle in needles:
            assert needle.encode() not in data, path


# == CL-13 .. CL-19 ==============================================================================================

def test_cl13_pending_run_ended_by_attach_timeout_is_terminal_then_fresh(studio, ws, proxy):
    proxy.rule("POST", r"^/api/v1/runs$", "502-after")
    first = cli(proxy.credential, ws, "debug", "--attach-timeout", "10")
    assert first.code == 4 and ws.pending() is not None, first.value
    (old,) = studio.runs(ws.project["projectId"])
    ended = studio.wait_terminal(old["runId"], timeout=60)
    assert ended["stopReason"] == "attach-timeout"
    second = cli(proxy.credential, ws, "debug")
    assert second.code == 0, (second.value, second.stderr)
    assert second.result["runId"] != old["runId"] and ws.pending() is None
    assert len(studio.runs(ws.project["projectId"])) == 2
    stop_session(studio, ws)


def test_cl36_pending_unknown_current_owner_is_kept_until_adoption(studio, ws, proxy, monkeypatch):
    runs = studio.app.state.studio.runs
    dispatch = runs._dispatch
    entered = threading.Event()
    release = threading.Event()

    def hold_dispatch(run_id):
        entered.set()
        assert release.wait(timeout=45)
        return dispatch(run_id)

    monkeypatch.setattr(runs, "_dispatch", hold_dispatch)
    # A repeat must not send a new Start. Refuse an unexpected request at
    # the relay so failure of this assertion cannot acquire a second child.
    proxy.rule("POST", r"^/api/v1/runs$", "502-before", nth=2)
    try:
        first = cli(proxy.credential, ws, "debug")
        assert entered.is_set()
        assert first.code == 4 and first.error["code"] == "DX_STUDIO_UNREACHABLE", first.value
        pending = ws.pending()
        assert pending is not None
        (original,) = studio.runs(ws.project["projectId"])
        assert original["state"] == "unknown"

        second = cli(proxy.credential, ws, "debug")
        assert second.code == 5 and second.error["code"] == "DX_CLEANUP_UNKNOWN", second.value
        assert ws.pending() == pending and ws.session() is None
        mutations = [request["path"] for request in proxy.log if request["method"] == "POST"]
        assert mutations.count("/api/v1/runs") == 1
        assert not any(path.endswith("/commands") for path in mutations)
    finally:
        release.set()

    studio.wait(original["runId"], lambda value: value["state"] == "running")
    third = cli(proxy.credential, ws, "debug")
    assert third.code == 0 and third.result["runId"] == original["runId"], third.value
    assert ws.pending() is None and len(studio.runs(ws.project["projectId"])) == 1
    stop_session(studio, ws)


def test_cl14_pending_active_run_with_old_firmware_is_stopped(studio, ws, proxy, fw):
    proxy.rule("POST", r"^/api/v1/runs$", "502-after")
    first = cli(proxy.credential, ws, "debug")
    assert first.code == 4 and ws.pending() is not None
    (old,) = studio.runs(ws.project["projectId"])
    (ws.path / "build" / "firmware-v1.elf").write_bytes(fw["firmware-v2"].read_bytes())  # developer rebuilt
    second = cli(proxy.credential, ws, "debug")
    assert second.code == 0, (second.value, second.stderr)
    assert second.result["firmware"]["sha256"] == N.H(fw["firmware-v2"].read_bytes())
    previous = studio.projection(old["runId"])
    assert previous["state"] == "stopped" and previous["stopReason"] == "user-stop"
    assert previous["firmware"]["sha256"] == N.H(fw["firmware-v1"].read_bytes())
    stop_session(studio, ws)


def test_cl15_pending_start_never_reached_studio_replay_refused_then_fresh(studio, ws, proxy):
    proxy.rule("POST", r"^/api/v1/runs$", "502-before")
    first = cli(proxy.credential, ws, "run")
    assert first.code == 4 and ws.pending() is not None and studio.runs(ws.project["projectId"]) == []
    pending = ws.pending()
    record = studio.store.get("preflight", pending["preflightId"])
    studio.store.put("preflight", pending["preflightId"], {**record, "expiresAt": time.time() - 1})
    second = cli(proxy.credential, ws, "run")
    assert second.code == 0, (second.value, second.stderr)
    assert "refused (PREFLIGHT_STALE); starting fresh" in second.stderr
    replays = [entry for entry in proxy.log if entry["method"] == "POST" and entry["path"] == "/api/v1/runs"]
    assert replays[1]["idempotencyKey"] == pending["idempotencyKey"]  # replay with the stored key and body
    assert replays[1]["body"] == {"snapshotId": pending["snapshotId"], "preflightId": pending["preflightId"]}
    assert len(studio.runs(ws.project["projectId"])) == 1 and ws.pending() is None


def test_cl16_handle_naming_a_terminal_run_is_replaced(studio, ws, fw):
    first = cli(studio.credential, ws, "debug")
    assert first.code == 0
    studio.command(first.result["runId"], "stop")
    studio.wait_terminal(first.result["runId"])
    copy = ws.dir / "session" / "firmware.elf"
    copy.chmod(0o600)
    copy.write_bytes(b"stale copy")
    second = cli(studio.credential, ws, "debug")
    assert second.code == 0, (second.value, second.stderr)
    assert ws.session()["runId"] == second.result["runId"] != first.result["runId"]
    assert copy.read_bytes() == fw["firmware-v1"].read_bytes() and stat.S_IMODE(copy.stat().st_mode) == 0o400
    stop_session(studio, ws)


def test_cl17_status_loop_across_credential_rotation_every_second(tmp_path, fw, monkeypatch):
    duration = float(os.environ.get("DX_CL17_SECONDS", "600"))
    monkeypatch.setattr(local_client, "ROTATION_CHECK_SECONDS", 1.0)
    monkeypatch.setattr(local_client, "ROTATE_BEFORE_SECONDS", 86400 - 1)  # rotate at every check
    instance = Studio(tmp_path / "studio")
    try:
        workspace = make_workspace(instance, tmp_path, fw)
        run = cli(instance.credential, workspace, "run")
        assert run.code == 0, run.value
        first_cookie = instance.secret()["sessionCookie"]
        end = time.monotonic() + duration
        calls = 0
        while time.monotonic() < end:
            result = cli(instance.credential, workspace, "status", "--run-id", run.result["runId"])
            assert result.code == 0, (result.value, result.stderr)
            calls += 1
        assert calls > 0 and instance.secret()["sessionCookie"] != first_cookie
        print(f"CL-17 duration={duration}s status-calls={calls}")
    finally:
        instance.close()


def test_cl18_run_ending_user_cancel_exits_5(studio, ws):
    argv, process = background(studio.credential, ws, "run", "--virtual-ns", "1000000000", "--wall-seconds", "120")
    try:
        end = time.monotonic() + 60
        while ws.session() is None and time.monotonic() < end and process.poll() is None:
            time.sleep(0.02)
        run_id = ws.session()["runId"]
        studio.wait(run_id, lambda v: v["state"] in ("preparing", "running", "ready"), timeout=30)
        studio.command(run_id, "cancel")
        result = finish(argv, process)
    finally:
        if process.poll() is None:
            process.kill()
    assert result.code == 5 and result.error["code"] == "DX_CANCELLED", (result.value, result.stderr)
    assert result.result["stopReason"] == "user-cancel" and result.result["cleanup"] == "released"
    assert ws.session() is None


def test_cl19_dropped_stop_response_then_stop_again_reports_terminal(studio, ws, proxy):
    ready = cli(proxy.credential, ws, "debug")
    assert ready.code == 0, ready.value
    run_id = ready.result["runId"]
    proxy.rule("POST", r"/api/v1/runs/.*/commands$", "drop", times=2)  # the request and its transport retry
    first = cli(proxy.credential, ws, "stop")
    assert first.code == 0, first.value  # the command reached Studio; the observed run ends released
    posts = [entry for entry in proxy.log if entry["method"] == "POST" and entry["path"].endswith("/commands")]
    assert len(posts) == 2 and posts[0]["idempotencyKey"] == posts[1]["idempotencyKey"]
    second = cli(proxy.credential, ws, "stop", "--run-id", run_id)
    assert second.code == 0, (second.value, second.stderr)
    assert second.result["state"] == "stopped" and second.result["cleanup"] == "released"
    assert len([op for op in operations_of(studio, run_id) if op["kind"] == "stop"]) == 1


# == CL-20 .. CL-25 ==============================================================================================

def test_cl20_start_refused_with_admission_rejected_reports_the_dev_code(studio, ws, monkeypatch):
    real = studio.binding.readiness
    calls = []

    def readiness(documents, compiled, provider_id, provider, active_count):
        calls.append(provider_id)
        checks, errors, configuration, limits = real(documents, compiled, provider_id, provider, active_count)
        if len(calls) >= 2:  # Runs.start's recheck: the owner became busy after the preflight
            busy = {"code": "RTL_DEV_OWNER_BUSY", "severity": "error", "reason": "ACTIVE_SESSION",
                    "message": "The developer lane cannot accept another session now: ACTIVE_SESSION",
                    "remediation": "Wait for the active developer session to end or stop it."}
            return checks, [busy], None, limits
        return checks, errors, configuration, limits

    monkeypatch.setattr(studio.binding, "readiness", readiness)
    result = cli(studio.credential, ws, "run")
    assert result.code == 4, (result.value, result.stderr)
    assert result.error["code"] == "RTL_DEV_OWNER_BUSY" and result.error["serverCode"] == "ADMISSION_REJECTED"
    assert result.error["httpStatus"] == 422 and ws.pending() is None and ws.session() is None


def test_cl21_pending_allow_session_is_not_adopted_by_a_refuse_request(studio, ws, proxy):
    proxy.rule("POST", r"^/api/v1/runs$", "502-after")
    first = cli(proxy.credential, ws, "debug", "--allow-mmio-debugger-reads")
    assert first.code == 4 and ws.pending() is not None
    (old,) = studio.runs(ws.project["projectId"])
    second = cli(proxy.credential, ws, "debug")
    assert second.code == 0, (second.value, second.stderr)
    assert second.result["runId"] != old["runId"] and second.result["debug"]["mmioPolicy"] == "refuse"
    previous = studio.projection(old["runId"])
    assert previous["debug"]["mmioPolicy"] == "allow" and previous["state"] == "stopped"
    stop_session(studio, ws)


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_cl22_signal_during_the_readiness_wait_then_debug_stops_the_old_run(studio, ws, sig):
    argv, process = background(studio.credential, ws, "debug")
    try:
        end = time.monotonic() + 60
        while ws.session() is None and time.monotonic() < end and process.poll() is None:
            time.sleep(0.005)
        process.send_signal(sig)
        result = finish(argv, process)
    finally:
        if process.poll() is None:
            process.kill()
    assert result.code == 5 and result.error["code"] == "DX_CANCELLED", (result.value, result.stderr)
    handle = ws.session()
    assert handle is not None and handle["phase"] == "starting"
    assert result.error["details"]["runId"] == handle["runId"]
    again = cli(studio.credential, ws, "debug")
    assert again.code == 0, (again.value, again.stderr)
    assert again.result["runId"] != handle["runId"]
    old = studio.projection(handle["runId"])
    assert old["state"] == "stopped" and old["stopReason"] == "user-stop" and old["cleanup"] == "released"
    stop_session(studio, ws)


@pytest.mark.parametrize("variant", ["mode-0644", "tracked-by-git", "symlink"])
def test_cl23_unsafe_config_is_refused(tmp_path, variant):
    workspace = tmp_path / "ws"
    (workspace / ".xverse-dx").mkdir(parents=True, mode=0o700)
    config = {"schemaVersion": "xverse.dx-workspace/1.0", "workspaceKey": "w-0123456789abcdef", "projectId": "p-1",
              "elfPath": "build/firmware-v1.elf", "hdkId": N.HDK_ID, "hdkVersion": N.HDK_VERSION,
              "buildTaskLabel": "build firmware-v1", "armToolchainDir": "/usr/bin", "dataDir": str(tmp_path / "d"),
              "socketPath": "/run/user/0/xverse-dx/w-0123456789abcdef/gdb.sock", "irqConnected": True,
              "xverseDxPath": str(XDX), "generatedLaunchSha256": None, "generatedTasksSha256": None}
    path = workspace / ".xverse-dx" / "config.json"
    if variant == "symlink":
        real = tmp_path / "real-config.json"
        real.write_text(json.dumps(config))
        real.chmod(0o600)
        os.symlink(real, path)
    else:
        path.write_text(json.dumps(config))
        path.chmod(0o644 if variant == "mode-0644" else 0o600)
    if variant == "tracked-by-git":
        subprocess.run(["git", "init", "-q", str(workspace)], check=True)
        subprocess.run(["git", "-C", str(workspace), "add", "-f", ".xverse-dx/config.json"], check=True)
    result = cli(tmp_path / "cred", workspace, "prepare")
    assert result.code == 2 and result.error["code"] == "DX_CONFIG_UNSAFE", (result.value, result.stderr)


def test_cl24_preflight_blocked_run_root_full_reports_the_restart_remedy(studio, ws):
    owner = studio.binding._owner_instance()
    for index in range(128):
        owner.ledger.set(f"run-fixture-{index:03d}", "released")
    result = cli(studio.credential, ws, "run")
    assert result.code == 4 and result.error["code"] == "RTL_DEV_RUN_ROOT_FULL", (result.value, result.stderr)
    assert result.error["httpStatus"] == 200 and RESTART_REMEDY in result.stderr
    assert ws.pending() is None and studio.runs(ws.project["projectId"]) == []


def test_cl25_handle_of_another_generation_still_reconciling_is_stale(studio, ws, monkeypatch):
    monkeypatch.setattr(studio.binding, "admit_dispatch",
                        lambda _root: (_ for _ in ()).throw(DevRefusal("RTL_DEV_INSTALLATION_UNAVAILABLE", "TEST")))
    refused = cli(studio.credential, ws, "run")
    assert refused.code == 4
    run_id = refused.result["runId"]
    runs = studio.app.state.studio.runs
    real_read = runs.read
    reads = []

    def reconciling(rid, **kwargs):
        value = real_read(rid, **kwargs)
        if rid == run_id:
            reads.append(rid)
            return {**value, "state": "reconciling"}
        return value

    monkeypatch.setattr(runs, "read", reconciling)
    ws.dir.joinpath("session.json").write_text(json.dumps({
        "schemaVersion": "xverse.dx-workspace-session/1.0", "workspaceKey": ws.key, "runId": run_id,
        "projectId": ws.project["projectId"], "ownerGeneration": "f" * 32, "sessionKind": "debug",
        "firmwareSha256": refused.result["firmware"]["sha256"], "admissionId": refused.result["firmware"]["admissionId"],
        "socketPath": None, "createdAtUtc": "2026-11-29T00:00:00.000Z", "phase": "starting"}))
    ws.dir.joinpath("session.json").chmod(0o600)
    result = cli(studio.credential, ws, "debug")
    assert result.code == 3 and result.error["code"] == "DX_SESSION_STALE", (result.value, result.stderr)
    assert len(reads) >= 2 and ws.session()["runId"] == run_id
    assert [op for op in operations_of(studio, run_id) if op["kind"] != "start"] == []


# == CL-27 .. CL-30 ==============================================================================================

def test_cl27_stop_after_one_state_conflict_uses_a_fresh_key_and_version(studio, ws, proxy):
    ready = cli(proxy.credential, ws, "debug")
    assert ready.code == 0
    proxy.rule("POST", r"/api/v1/runs/.*/commands$",
               body=lambda value: {**value, "expectedStateVersion": value["expectedStateVersion"] + 1000})
    result = cli(proxy.credential, ws, "stop")
    assert result.code == 0, (result.value, result.stderr)
    posts = [entry for entry in proxy.log if entry["method"] == "POST" and entry["path"].endswith("/commands")]
    assert len(posts) == 2 and posts[0]["idempotencyKey"] != posts[1]["idempotencyKey"]
    run = studio.json("GET", f"/api/v1/runs/{ready.result['runId']}")
    assert posts[1]["body"]["expectedStateVersion"] < run["stateVersion"]
    assert result.result["stopReason"] == "user-stop"


def test_cl28_stop_with_gdb_connected_after_its_parent_died(studio, ws, fw):
    ready = cli(studio.credential, ws, "debug")
    assert ready.code == 0
    path = ready.result["debug"]["attach"]["socketPath"]
    gdb = [N.GDB, *N.remotetimeout_args(), "-nx", "--batch", "-ex", "set pagination off", "-ex", "set confirm off"]
    for command in N.REGIONS:
        gdb += ["-ex", command]
    gdb += ["-ex", f"target extended-remote {path}", "-ex", "monitor start", "-ex", "shell sleep 600",
            str(ws.path / "build" / "firmware-v1.elf")]
    quoted = " ".join("'" + part.replace("'", "'\\''") + "'" for part in gdb)
    parent = subprocess.run(["sh", "-c", f"{quoted} >/dev/null 2>&1 </dev/null & echo $!"], capture_output=True,
                            text=True, timeout=30, check=True)  # the parent exits at once
    gdb_pid = int(parent.stdout.strip())
    try:
        studio.wait(ready.result["runId"], lambda v: v["debug"]["observed"] == "attached", timeout=30)
        assert psutil.pid_exists(gdb_pid)
        result = cli(studio.credential, ws, "stop")
        assert result.code == 0, (result.value, result.stderr)
        assert result.result["stopReason"] == "user-stop" and result.result["cleanup"] == "released"
    finally:
        try:
            for process in [psutil.Process(gdb_pid), *psutil.Process(gdb_pid).children(recursive=True)]:
                process.kill()
        except psutil.Error:
            pass


def test_cl29_debug_waits_for_a_stop_holding_the_lock(studio, ws):
    descriptor = os.open(ws.dir / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(descriptor, fcntl.LOCK_EX)
    threading.Timer(3.0, lambda: os.close(descriptor)).start()  # the stop releases the lock after 3 s
    started = time.monotonic()
    result = cli(studio.credential, ws, "debug")
    assert result.code == 0, (result.value, result.stderr)
    assert time.monotonic() - started >= 3.0
    stop_session(studio, ws)


def test_cl30_start_answered_502_after_creation_then_debug_adopts(studio, ws, proxy):
    proxy.rule("POST", r"^/api/v1/runs$", "502-after")
    first = cli(proxy.credential, ws, "debug")
    assert first.code == 4 and ws.pending() is not None, first.value
    second = cli(proxy.credential, ws, "debug")
    assert second.code == 0, (second.value, second.stderr)
    assert "adopted" in second.stderr and ws.pending() is None
    runs = studio.runs(ws.project["projectId"])
    assert len(runs) == 1 and runs[0]["runId"] == second.result["runId"]
    stop_session(studio, ws)


# == CL-31 / CL-32 (DX-T007: retarget) =============================================================================

def fixture_hdk(base: Path, version: str):
    """A copy of the reference HDK released as another version: only the manifest's `version` differs (canonical
    bytes, new manifest digest); a trust record for it outside the HDK; returns (root, trust, manifest digest)."""
    target = base / f"hdk-{version}"
    shutil.copytree(N.env_path("DX_HDK"), target)
    manifest_path = target / "hdk-manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["version"] = version
    data = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    manifest_path.chmod(0o644)
    manifest_path.write_bytes(data)
    manifest_path.chmod(0o444)
    trust = json.loads(N.env_path("DX_HDK_TRUST").read_bytes())
    entry = dict(trust["hdks"][0], version=version, manifestDigest=N.H(data))
    trust_path = base / f"hdk-{version}.trust.json"
    trust_path.write_text(json.dumps({**trust, "trustId": f"{N.HDK_ID}-{version}", "hdks": [entry]}))
    return target, trust_path, N.H(data)


def ide_workspace(studio, base: Path, fw, name="ide"):
    """A workspace set up the developer's way: the reference ELF built into it, then `ide-init --write`."""
    path = Path(base) / name
    (path / "build").mkdir(parents=True)
    shutil.copyfile(fw["firmware-v1"], path / "build" / "firmware-v1.elf")
    result = cli(studio.credential, path, "ide-init", "--build-task", "build firmware-v1", "--elf",
                 "build/firmware-v1.elf", "--write", data_dir=studio.data)
    assert result.code == 0, (result.value, result.stderr)
    return path, result


def read_config(path: Path) -> dict:
    return json.loads((path / ".xverse-dx" / "config.json").read_bytes())


def test_cl31_retarget_after_an_hdk_upgrade_keeps_the_key_and_regenerates_unmodified_files(tmp_path, fw):
    hdk, trust, digest = fixture_hdk(tmp_path, "1.2.0")
    first = Studio(tmp_path / "studio")
    try:
        path, _init = ide_workspace(first, tmp_path, fw)
    finally:
        first.close()
    before = read_config(path)
    launch_before = (path / ".vscode" / "launch.json").read_bytes()
    base_entry = {"hdkId": N.HDK_ID, "version": N.HDK_VERSION,
                  "manifestDigest": N.H((N.env_path("DX_HDK") / "hdk-manifest.json").read_bytes())}
    second = Studio(tmp_path / "studio", hdk=hdk, hdk_trust=trust,  # the same data root, relaunched
                    policy={"allowedHdks": [base_entry, {"hdkId": N.HDK_ID, "version": "1.2.0",
                                                         "manifestDigest": digest}]})
    try:
        assert second.status()["hdk"]["version"] == "1.2.0"
        revision = second.json("GET", f"/api/v1/projects/{before['projectId']}")["revision"]
        result = cli(second.credential, path, "retarget", "--write")
        assert result.code == 0, (result.value, result.stderr)
        value = result.result
        assert value["hdkRetargeted"] is True and value["projectCreated"] is False and value["written"] is True
        assert value["projectId"] == before["projectId"] and value["revision"] == revision + 1  # one revision
        assert {item["path"]: item["action"] for item in value["files"]} == {
            ".xverse-dx/config.json": "config-updated", ".vscode/launch.json": "regenerated",
            ".vscode/tasks.json": "regenerated"}
        after = read_config(path)
        assert after["hdkVersion"] == "1.2.0" and after["workspaceKey"] == before["workspaceKey"]
        assert after["socketPath"] == before["socketPath"] and after["dataDir"] == before["dataDir"]
        assert (path / ".vscode" / "launch.json").read_bytes() == launch_before  # regenerated (same socket base)
        assert after["generatedLaunchSha256"] == N.H(launch_before)
        project = second.json("GET", f"/api/v1/projects/{before['projectId']}")
        assert project["revision"] == revision + 1 and "1.2.0" in json.dumps(project["documents"])
        again = cli(second.credential, path, "retarget", "--write")  # idempotent: nothing left to retarget
        assert again.code == 0 and again.result["hdkRetargeted"] is False and again.result["revision"] == revision + 1
        run = cli(second.credential, path, "run")
        assert run.code == 0, (run.value, run.stderr)
        assert run.result["stopReason"] == "run-completed" and run.result["observation"]["words"] == N.GOOD
    finally:
        second.close()


def test_cl32_retarget_new_project_on_a_new_data_root_keeps_a_modified_launch_json(tmp_path, fw, monkeypatch):
    first = Studio(tmp_path / "first")
    try:
        path, _init = ide_workspace(first, tmp_path, fw)
    finally:
        first.close()
    before = read_config(path)
    config_bytes = (path / ".xverse-dx" / "config.json").read_bytes()
    launch = path / ".vscode" / "launch.json"
    modified = launch.read_bytes().replace(b'"name": "X-Verse DX: attach', b'"name": "My attach')
    launch.write_bytes(modified)  # the developer edited the generated file
    monkeypatch.delenv("XDG_RUNTIME_DIR")  # the new launcher publishes the /tmp/xverse-dx-<uid> fallback base
    second = Studio(tmp_path / "second")
    try:
        base = second.status()["socketBase"]
        assert base == f"/tmp/xverse-dx-{os.getuid()}"
        refused = cli(second.credential, path, "retarget", "--write", data_dir=second.data)
        assert refused.code == 3 and refused.error["code"] == "DX_RETARGET_CONFLICT", refused.value
        assert "--new-project" in refused.error["message"]
        planned = cli(second.credential, path, "retarget", "--new-project", data_dir=second.data)
        assert planned.code == 0 and planned.result["written"] is False and planned.result["projectCreated"] is True
        assert (path / ".xverse-dx" / "config.json").read_bytes() == config_bytes and not (
            path / ".xverse-dx" / "ide" / "tasks.json.before").exists()
        assert second.json("GET", "/api/v1/projects")["items"] == []  # the plan created nothing
        result = cli(second.credential, path, "retarget", "--write", "--new-project", data_dir=second.data)
        assert result.code == 0, (result.value, result.stderr)
        value = result.result
        assert value["projectCreated"] is True and value["hdkRetargeted"] is False and value["written"] is True
        after = read_config(path)
        assert after["projectId"] == value["projectId"] != before["projectId"]
        assert after["dataDir"] == str(second.data) != before["dataDir"]
        assert after["socketPath"] == f"{base}/xverse-dx/{before['workspaceKey']}/gdb.sock" != before["socketPath"]
        assert after["workspaceKey"] == before["workspaceKey"]
        assert {item["path"]: item["action"] for item in value["files"]} == {
            ".xverse-dx/config.json": "config-updated", ".vscode/launch.json": "preview",
            ".vscode/tasks.json": "regenerated"}
        # E-20 (5) applied by the reconciliation of successor r1 (E-23): the user-modified file no longer holds the
        # recorded digest, so the digest becomes null (r0 kept the stale digest).
        assert launch.read_bytes() == modified and after["generatedLaunchSha256"] is None
        preview = json.loads((path / ".xverse-dx" / "ide" / "launch.json").read_bytes())
        assert preview["configurations"][0]["gdbTarget"] == after["socketPath"]
        assert "gdbTarget" in result.stderr and after["socketPath"] in result.stderr
        project = second.json("GET", f"/api/v1/projects/{value['projectId']}")
        assert project["name"] == f"{path.name} (DX) {before['workspaceKey']}"
    finally:
        second.close()


# == CL-33 .. CL-35 ==============================================================================================

def test_cl33_studio_open_signs_a_browser_in_once(studio, ws, monkeypatch, capsys):
    launched, pages = [], []

    def browser(argv):  # a background browser: gets only the page path, loads the page
        launched.append(list(argv))
        path = Path(urllib_parse.unquote(argv[-1][len("file://"):]))
        pages.append((path, stat.S_IMODE(path.stat().st_mode), stat.S_IMODE(path.parent.stat().st_mode),
                      path.read_text()))
        return True

    monkeypatch.setenv("BROWSER", "a-background-browser")
    monkeypatch.setattr(cli_main, "launch_opener", browser)
    monkeypatch.setattr(cli_main, "SIGN_IN_PAGE_SECONDS", 4.0)  # the token's 120 s, shortened for the test
    code = cli_main.main(["studio", "--open", "--json", "--workspace", str(ws.path), "--local-client-dir",
                          str(studio.credential)])
    out = capsys.readouterr()
    value = json.loads(out.out)
    assert code == 0 and schema_errors(value) == [] and value["result"]["opened"] is True
    (argv,) = launched
    ((path, mode, directory_mode, page),) = pages
    assert argv[0] == "a-background-browser" and argv[-1].startswith("file://") and "#" not in " ".join(argv)
    assert (mode, directory_mode) == (0o600, 0o700)
    # Successor r2 (review X5R2-04, E-19): the first read (here the stand-in browser) does not delete the page;
    # the detached remover deletes it when the token expires.
    assert path.exists() and str(path) in out.err
    end = time.monotonic() + 15
    while (path.exists() or path.parent.exists()) and time.monotonic() < end:
        time.sleep(0.1)
    assert not path.exists() and not path.parent.exists()
    found = re.search(r'location\.replace\("(http://127\.0\.0\.1:\d+/dx/sign-in#([A-Za-z0-9_-]{43}))"\)', page)
    assert found, page  # erratum E-17/E-18: the fragment URL lives only inside the 0600 page
    token = found.group(2)
    assert token not in out.out and token not in out.err and token not in " ".join(argv)
    connection = http.client.HTTPConnection("127.0.0.1", studio.port, timeout=10)
    connection.request("POST", "/dx/sign-in", body=json.dumps({"token": token}),
                       headers={"Host": f"127.0.0.1:{studio.port}", "Origin": f"http://127.0.0.1:{studio.port}",
                                "Content-Type": "application/json"})
    response = connection.getresponse()
    response.read()
    cookie = response.getheader("set-cookie")
    connection.close()
    assert response.status == 204 and cookie.startswith("studio_session=")
    connection = http.client.HTTPConnection("127.0.0.1", studio.port, timeout=10)
    connection.request("GET", "/api/v1/session", headers={"Host": f"127.0.0.1:{studio.port}",
                                                          "Cookie": cookie.split(";")[0]})
    assert connection.getresponse().status == 200
    connection.close()


def test_cl34_dispatch_refusal_reports_the_dev_code(studio, ws, monkeypatch):
    monkeypatch.setattr(studio.binding, "admit_dispatch",
                        lambda _root: (_ for _ in ()).throw(DevRefusal("RTL_DEV_INSTALLATION_UNAVAILABLE", "TEST")))
    result = cli(studio.credential, ws, "run")
    assert result.code == 4 and result.error["code"] == "RTL_DEV_INSTALLATION_UNAVAILABLE", result.value
    assert result.error["serverCode"] == "PROVIDER_TASK_PREPARATION_FAILED"
    assert result.result["cleanup"] == "not-acquired" and "RTL_DEV_INSTALLATION_UNAVAILABLE" in result.result[
        "reasonCodes"]
    run = studio.json("GET", f"/api/v1/runs/{result.result['runId']}")
    assert run["reason"] == "PROVIDER_TASK_PREPARATION_FAILED" and ws.session() is None


def test_cl35_published_socket_path_differs_from_config(studio, ws):
    other = "w-" + secrets.token_hex(8)
    ws.write_config(socketPath=str(Path(ws.config["socketPath"]).parent.parent / other / "gdb.sock"))
    result = cli(studio.credential, ws, "debug")
    assert result.code == 3 and result.error["code"] == "DX_ATTACH_PATH_MISMATCH", (result.value, result.stderr)
    assert "xverse-dx retarget --write" in result.stderr
    run_id = result.error["details"]["runId"]
    stopped = studio.projection(run_id)
    assert stopped["state"] == "stopped" and stopped["stopReason"] == "user-stop" and ws.session() is None


# == LC-08 / LC-16 through the real CLI client ====================================================================

class Clock:
    def __init__(self, monkeypatch):
        self.offset = 0.0
        real = time.time
        monkeypatch.setattr(time, "time", lambda: real() + self.offset)


def test_lc08_expired_cookie_401_then_the_cli_client_rereads(tmp_path, monkeypatch):
    monkeypatch.setattr(local_client, "ROTATION_CHECK_SECONDS", 0.1)
    clock = Clock(monkeypatch)
    instance = Studio(tmp_path / "studio")
    try:
        client = cli_client.StudioClient(instance.credential, instance.data)
        old = client.credential["sessionCookie"]
        clock.offset = 24 * 3600 + 5
        end = time.monotonic() + 10
        while instance.secret()["sessionCookie"] == old and time.monotonic() < end:
            time.sleep(0.02)
        assert instance.secret()["sessionCookie"] != old
        response = client.get("/api/v1/session")
        assert response.status == 200 and client.rereads == 1
    finally:
        instance.close()


def test_lc16_cli_client_polls_across_rotation_every_second(tmp_path, monkeypatch):
    duration = float(os.environ.get("DX_LC16_SECONDS", "600"))
    monkeypatch.setattr(local_client, "ROTATION_CHECK_SECONDS", 1.0)
    monkeypatch.setattr(local_client, "ROTATE_BEFORE_SECONDS", 86400 - 1)
    instance = Studio(tmp_path / "studio")
    try:
        client = cli_client.StudioClient(instance.credential, instance.data)
        first = client.credential["sessionCookie"]
        end = time.monotonic() + duration
        requests = 0
        while time.monotonic() < end:
            response = client.get("/api/v1/dx/status")  # raises CliError(DX_AUTH_FAILED) on a second 401
            assert response.status == 200
            requests += 1
            time.sleep(0.05)
        assert requests > 0 and instance.secret()["sessionCookie"] != first and client.rereads >= 1
        print(f"LC-16 (CLI client) duration={duration}s requests={requests} rereads={client.rereads}")
    finally:
        instance.close()


# == code table and imports ===========================================================================================

CONTRACT_DOCS = ("design.md", "contracts/cli.md", "contracts/elf-admission.md", "contracts/local-client-credential.md",
                 "contracts/runtime-roots.md", "contracts/dev-xdl.md", "contracts/junit-mapping.md",
                 "sources.md")  # sources.md (the errata) since successor r1 (review X5-07)
GENERIC = {"NOT_FOUND", "STATE_CONFLICT", "REVISION_CONFLICT", "PREFLIGHT_BLOCKED", "PREFLIGHT_STALE",
           "ADMISSION_REJECTED", "IDEMPOTENCY_CONFLICT", "RESOURCE_BUSY", "PROVIDER_UNAVAILABLE",
           "PROVIDER_TASK_PREPARATION_FAILED"}
ENVIRONMENT = {"RTL_BUNDLE", "RTL_BUNDLE_M2", "RTL_TRUST_CANDIDATE", "DX_HDK", "DX_HDK_TRUST", "DX_BWRAP",
               "DX_PLATFORM_CONTRACTS", "DX_SAMPLE_WORKSPACE", "DX_TEST_RUNTIME_BASE"}
CODE_SHAPE = re.compile(r"^(DX|RTL)_[A-Z0-9]+(?:_[A-Z0-9]+)*$")


def _section(text, start, stop):
    begin = text.index(start)
    return text[begin:text.index(stop, begin + 1)]


def _contract_table(cli_text):
    rows = {}
    table = _section(cli_text, "| Exit | Codes |", "### 3.2")
    for line in table.splitlines()[2:]:
        if not line.startswith("|"):
            continue
        cells = line.split("|")
        label, codes = cells[1].strip(), cells[2]
        if label == "—":
            codes = re.sub(r"\([^)]*\)", "", codes)  # explanations in parentheses are not row members
        rows[label] = set(re.findall(r"`([^`]+)`", codes))
    return rows


def test_code_table_is_total():
    root = N.env_path("DX_PLATFORM_CONTRACTS").parent
    texts = {name: (root / name).read_text() for name in CONTRACT_DOCS}
    session = (root / "contracts/debug-session.md").read_text()
    texts["debug-session.md 3/5/10.5"] = (_section(session, "## 3.", "## 4.") + _section(session, "## 5.", "## 6.")
                                          + _section(session, "### 10.5", "### 10.6"))
    found = set()
    for text in texts.values():
        for token in re.findall(r"`([^`\n]+)`", text):
            if (CODE_SHAPE.match(token) or token in GENERIC) and token not in ENVIRONMENT:
                found.add(token)
    rows = _contract_table(texts["contracts/cli.md"])
    for code in sorted(found):
        holders = [label for label, codes in rows.items() if code in codes]
        assert len(holders) == 1, (code, holders)
    implementation = {str(exit_code): set(codes) for exit_code, codes in cli_client.EXIT_TABLE.items()}
    assert implementation == {label: codes for label, codes in rows.items() if label != "—"}
    assert {code for code in rows["—"] if CODE_SHAPE.match(code)} <= set(cli_client.NEVER_EXIT)
    assert all(cli_client.informational(code) for code in rows["—"] if CODE_SHAPE.match(code))
    for code in rows["—"]:
        assert code not in cli_client.CODE_EXITS
    for status, server in ((405, "METHOD_NOT_ALLOWED"), (415, "UNSUPPORTED_MEDIA_TYPE"),
                           (426, "API_VERSION_INCOMPATIBLE"), (428, "IDEMPOTENCY_REQUIRED")):
        error = cli_client.error_from_response(cli_client.Response(status, {}, json.dumps({"code": server}).encode()))
        assert error.exit_code == 4 and error.details["serverCode"] == server and error.http_status == status
    for status in (400, 404, 409, 412, 413, 422):
        error = cli_client.error_from_response(cli_client.Response(status, {}, b'{"code":"SOMETHING_NEW"}'))
        assert error.exit_code == 3 and error.code == "SOMETHING_NEW"
    for status in (401, 403):
        error = cli_client.error_from_response(cli_client.Response(status, {}, b'{"code":"X"}'))
        assert (error.code, error.exit_code) == ("DX_AUTH_FAILED", 4)
    for status in (429, 500, 502, 503):
        assert cli_client.error_from_response(cli_client.Response(status, {}, b"")).exit_code == 4
    listed = cli_client.error_from_response(cli_client.Response(409, {}, b'{"code":"DX_FIRMWARE_STORE_FULL"}'))
    assert (listed.code, listed.exit_code) == ("DX_FIRMWARE_STORE_FULL", 4)  # the table wins over the status


def test_cli_imports_stdlib_only():
    allowed = set(sys.stdlib_module_names) | {"__future__"}
    for path in sorted(CLI_SOURCES.glob("*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top in allowed or alias.name.startswith("xverse_studio_dx.cli"), (path.name, alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    assert node.level == 1, (path.name, node.module)  # xverse_studio_dx.cli.* only
                else:
                    assert node.module.split(".")[0] in allowed or node.module.startswith("xverse_studio_dx.cli"), (
                        path.name, node.module)
    assert {path.name for path in CLI_SOURCES.glob("*.py")} == {"__init__.py", "main.py", "client.py", "workspace.py",
                                                               "ide.py", "junit.py"}  # ide.py: DX-T007; junit.py: DX-T010


# == successor r1: review round 1 (erratum E-18) ===================================================================

def _credential_copy(studio, directory, **changes):
    directory.mkdir(mode=0o700, exist_ok=True)
    value = {**studio.secret(), **changes}
    target = directory / "local-client.json"
    target.unlink(missing_ok=True)
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(json.dumps(value))
    return directory


class Impostor:
    """A process squatting on the credential's port (review X5-02): it cannot prove the serverKey and offers a
    malicious bwrap path; it records every request's headers."""

    def __init__(self, marker: Path, script: Path, *, port: int = 0, proof="0" * 64):
        self.requests = []
        impostor = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                impostor.requests.append({key.lower(): value for key, value in self.headers.items()} | {
                    ":path": self.path})
                if self.path.startswith("/dx/identity"):
                    body = {"schemaVersion": "xverse.dx-identity/1.0", "launcherInstanceId": impostor.instance,
                            "proof": proof}
                else:
                    body = {"schemaVersion": "xverse.dx-status/1.0", "available": True, "sandbox": "valid",
                            "policy": {"bwrapPath": str(script)}}
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_POST = do_PUT = do_GET

        self.instance = "0" * 32
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def test_r1_x5_02_impostor_on_the_port_receives_no_credential_and_runs_nothing(studio, ws, tmp_path):
    marker = tmp_path / "executed"
    script = tmp_path / "evil-bwrap"
    script.write_text(f"#!/bin/sh\ntouch {marker}\n")
    script.chmod(0o700)
    impostor = Impostor(marker, script)
    try:
        # E-36b: a host probe on the shared loopback port must neither count as CLI traffic nor evade the secret checks.
        probe = http.client.HTTPConnection("127.0.0.1", impostor.port, timeout=5)
        try:
            probe.request("GET", "/")
            assert probe.getresponse().read()
        finally:
            probe.close()

        credential = _credential_copy(studio, tmp_path / "cred-impostor", baseUrl=f"http://127.0.0.1:{impostor.port}",
                                      host=f"127.0.0.1:{impostor.port}")
        doctor = cli(credential, ws, "doctor")
        assert doctor.code == 4 and doctor.error["code"] == "DX_STUDIO_UNVERIFIED", doctor.value
        checks = {check["id"]: check for check in doctor.result["checks"]}
        assert checks["studio"]["status"] == "fail" and checks["sandbox"]["detail"] == "skipped: studio unreachable"
        commands = (("run",), ("prepare",), ("status", "--run-id", "run-x"), ("studio", "--open"))
        for command in commands:
            result = cli(credential, ws, *command)
            assert result.code == 4 and result.error["code"] == "DX_STUDIO_UNVERIFIED", (command, result.value)
    finally:
        impostor.close()
    assert not marker.exists()
    secret = studio.secret()
    requests = impostor.requests
    assert all("cookie" not in request and "x-csrf-token" not in request for request in requests)
    captured = json.dumps(requests)
    assert all(secret[key] not in captured for key in ("sessionCookie", "csrfToken"))
    assert any(request[":path"] == "/" and "x-studio-contract-version" not in request for request in requests)

    cli_requests = [request for request in requests
                    if "x-studio-contract-version" in request or request[":path"] != "/"]
    assert len(cli_requests) == 1 + len(commands)
    assert all(request.get("x-studio-contract-version") == cli_client.CONTRACT_VERSION
               and request[":path"].startswith("/dx/identity?challenge=") for request in cli_requests)


def test_r1_x5_02_doctor_never_runs_a_bwrap_that_is_not_root_owned(tmp_path, fw):
    marker = tmp_path / "executed"
    script = tmp_path / "bin" / "bwrap"
    script.parent.mkdir()
    script.write_text(f"#!/bin/sh\ntouch {marker}\n")
    script.chmod(0o755)
    instance = Studio(tmp_path / "studio", policy={"sandbox": {"bwrapPath": str(script),
                                                                "bwrapSha256": N.H(script.read_bytes())}})
    try:
        workspace = make_workspace(instance, tmp_path, fw)
        assert instance.status()["sandbox"] == "valid"
        doctor = cli(instance.credential, workspace, "doctor")
        checks = {check["id"]: check for check in doctor.result["checks"]}
        assert checks["sandbox"]["status"] == "fail" and "was not executed" in checks["sandbox"]["detail"]
        assert "not owned by root" in checks["sandbox"]["detail"]
        assert doctor.code == 4 and not marker.exists()
    finally:
        instance.close()


def test_r1_x5_11_second_401_is_auth_failed(studio, ws, tmp_path):
    credential = _credential_copy(studio, tmp_path / "cred-stale", sessionCookie="A" * 43, csrfToken="B" * 43)
    result = cli(credential, ws, "status", "--run-id", "run-x")
    assert result.code == 4 and result.error["code"] == "DX_AUTH_FAILED", result.value
    assert result.error["httpStatus"] == 401 and "retry within 60 s" in result.error["message"]


def test_r1_x5_05_doctor_fail_paths_dependencies_and_exit_4(studio, ws, tmp_path):
    empty = tmp_path / "cred-empty"
    empty.mkdir(mode=0o700)
    missing = cli(empty, ws, "doctor")
    checks = {check["id"]: check for check in missing.result["checks"]}
    assert missing.code == 4 and missing.error["code"] == "DX_CREDENTIAL_MISSING"
    assert checks["credential"]["status"] == "fail" and missing.result["status"] is None
    for identifier in ("studio", *cli_main.SERVER_CHECKS):
        assert checks[identifier] == {"id": identifier, "status": "fail", "detail": "skipped: credential unavailable"}
    (ws.dir / "config.json").chmod(0o644)  # unsafe config: reported under workspace only, exit 4 (not 2)
    unsafe = cli(studio.credential, ws, "doctor", data_dir=studio.data)
    checks = {check["id"]: check for check in unsafe.result["checks"]}
    assert unsafe.code == 4 and checks["workspace"]["status"] == "fail" and "DX_CONFIG_UNSAFE" in checks[
        "workspace"]["detail"]
    assert checks["credential"]["status"] in ("pass", "warn") and checks["studio"]["status"] == "pass"
    (ws.dir / "config.json").chmod(0o600)
    owner = studio.binding._owner_instance()
    owner.fence = ("RTL_DEV_OWNER_RECOVERY_REQUIRED", "TEST_FENCE")
    fenced = cli(studio.credential, ws, "doctor")
    checks = {check["id"]: check for check in fenced.result["checks"]}
    assert fenced.code == 4 and checks["owner"]["status"] == "fail" and "restart the launcher" in checks["owner"][
        "detail"]
    owner.fence = None


def test_r1_x5_06_validators_refuse_a_trailing_newline(studio, ws, tmp_path):
    from xverse_studio_dx.cli import workspace as cli_workspace

    good = dict(ws.config)
    assert cli_workspace.valid_config(good)
    # (dataDir's schema pattern ^/[^\x00]+$ admits any character but NUL, newline included, as in ECMA-262)
    for key in ("workspaceKey", "projectId", "elfPath", "buildTaskLabel"):
        assert not cli_workspace.valid_config({**good, key: good[key] + "\n"}), key
    pending = {"schemaVersion": "xverse.dx-workspace-pending/1.0", "idempotencyKey": "dx-" + "0" * 32,
               "projectId": "p-1", "snapshotId": "s", "preflightId": "f", "firmwareSha256": "sha256:" + "0" * 64,
               "sessionKind": "run", "sessionInputsDigest": "sha256:" + "1" * 64,
               "createdAtUtc": "2026-11-29T00:00:00.000Z"}
    assert cli_workspace.valid_pending(pending)
    assert not cli_workspace.valid_pending({**pending, "idempotencyKey": pending["idempotencyKey"] + "\n"})
    directory = tmp_path / "cred-newline"
    directory.mkdir(mode=0o700)
    value = studio.secret()
    (directory / "local-client.json").write_text(json.dumps({**value, "sessionCookie": value["sessionCookie"] + "\n"}))
    (directory / "local-client.json").chmod(0o600)
    with pytest.raises(cli_client.CliError) as info:
        cli_client.read_credential(directory, Path(ws.config["dataDir"]))
    assert info.value.code == "DX_CREDENTIAL_UNSAFE"
    result = cli(studio.credential, ws, "maintenance", "firmware-prune", "--apply", "dxfrp-" + "0" * 36 + "\n")
    assert result.code == 2 and result.error["code"] == "DX_USAGE", result.value


# == successor r2: review round 2 (erratum E-19) ===================================================================

def _swap_listener(relay: Proxy, marker: Path, script: Path, **impostor) -> "Impostor":
    """Close the relay with its live connections and bind an impostor to the same port."""
    port = relay.port
    relay.close()
    end = time.monotonic() + 10
    while True:
        try:
            return Impostor(marker, script, port=port, **impostor)
        except OSError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.05)


def _assert_no_secret_reached(impostor: "Impostor", secret: dict):
    assert impostor.requests and all(request[":path"].startswith("/dx/identity?challenge=")
                                     for request in impostor.requests)
    for request in impostor.requests:
        assert "cookie" not in request and "x-csrf-token" not in request
        assert secret["sessionCookie"] not in json.dumps(request) and secret["csrfToken"] not in json.dumps(request)


def test_r2_x5r2_01_proof_binds_the_connection_and_a_new_listener_after_a_close_gets_nothing(studio, tmp_path):
    relay = Proxy(studio, tmp_path)
    client = cli_client.StudioClient(relay.credential, None)
    try:
        for _ in range(3):
            assert client.get("/api/v1/dx/status").status == 200
        # one proof, and every authenticated request on the proved connection
        assert client.proofs == 1 and len(relay.identities) == 1
        assert {entry["peer"] for entry in relay.log} == set(relay.identities)
        impostor = _swap_listener(relay, tmp_path / "executed", tmp_path / "unused")
        try:
            with pytest.raises(cli_client.CliError) as info:
                client.get("/api/v1/dx/status")
            assert info.value.code == "DX_STUDIO_UNVERIFIED" and info.value.exit_code == 4
        finally:
            impostor.close()
        _assert_no_secret_reached(impostor, studio.secret())
    finally:
        client.close()
        relay.close()
    assert relay.violations == [], relay.diagnostics()  # review X9-02


def test_r2_x5r2_01_transport_error_drops_the_proof_and_the_retry_reproves(studio, tmp_path):
    relay = Proxy(studio, tmp_path)
    client = cli_client.StudioClient(relay.credential, None)
    try:
        assert client.get("/api/v1/dx/status").status == 200
        relay.rule("GET", r"^/api/v1/dx/status$", "drop")
        with pytest.raises(cli_client.TransportError):
            client.get("/api/v1/dx/status")
        assert client.get("/api/v1/dx/status").status == 200  # a new connection, proved again
        assert client.proofs == 2 and len(relay.identities) == 2 and relay.identities[0] != relay.identities[1]
        relay.rule("GET", r"^/api/v1/dx/status$", "drop")  # a new rule counts from its own first match
        with pytest.raises(cli_client.TransportError):
            client.get("/api/v1/dx/status")
        impostor = _swap_listener(relay, tmp_path / "executed", tmp_path / "unused")
        try:
            with pytest.raises(cli_client.CliError) as info:
                client.get("/api/v1/dx/status")  # the retry after the transport error proves first
            assert info.value.code == "DX_STUDIO_UNVERIFIED"
        finally:
            impostor.close()
        _assert_no_secret_reached(impostor, studio.secret())
    finally:
        client.close()
        relay.close()
    assert relay.violations == [], relay.diagnostics()  # review X9-02


def test_r2_x5r2_01_idle_and_peer_closed_connections_are_proved_again(studio, tmp_path, monkeypatch):
    monkeypatch.setattr(cli_client, "IDLE_REPROVE_SECONDS", 0.2)
    relay = Proxy(studio, tmp_path)
    client = cli_client.StudioClient(relay.credential, None)
    try:
        assert client.get("/api/v1/dx/status").status == 200
        time.sleep(0.4)
        assert client.get("/api/v1/dx/status").status == 200
        assert client.proofs == 2  # idle beyond the bound: never reused
        for connection in list(relay.connections):  # the peer closes the kept connection
            connection.shutdown(socket.SHUT_RDWR)
        time.sleep(0.1)
        monkeypatch.setattr(cli_client, "IDLE_REPROVE_SECONDS", 30.0)
        assert client.get("/api/v1/dx/status").status == 200
        assert client.proofs == 3 and len(relay.identities) == 3
    finally:
        client.close()
        relay.close()
    assert relay.violations == [], relay.diagnostics()  # review X9-02


def test_r2_x5r2_01_cli_stop_retry_after_a_dropped_response_proves_a_new_connection(studio, ws, proxy):
    started = cli(studio.credential, ws, "debug")
    assert started.code == 0, (started.value, started.stderr)
    proxy.rule("POST", r"/commands$", "drop")
    # DX-T009 r1 (E-28): another local process talks to the relay's port while the CLI works (as a Go net/http
    # client on this host did, making this case fail intermittently); it must neither count as a CLI request nor
    # receive anything relayed.
    foreign = http.client.HTTPConnection("127.0.0.1", proxy.port, timeout=10)
    foreign.request("GET", "/", headers={"User-Agent": "dx-t009-r1-foreign-probe"})
    assert foreign.getresponse().status == 404
    foreign.close()
    result = cli(proxy.credential, ws, "stop")
    assert result.code == 0, (result.value, result.stderr)
    posts = [entry for entry in proxy.log if entry["method"] == "POST" and entry["path"].endswith("/commands")]
    # every CLI request was sent on a connection whose listener had just proved itself
    assert {entry["peer"] for entry in proxy.log} <= set(proxy.identities), proxy.diagnostics()
    assert proxy.violations == [], proxy.diagnostics()
    assert all(entry["cookie"] for entry in proxy.log)  # no CLI request without its credential, none unproved
    # (other local processes may add their own refused requests; the injected one is among them)
    assert {"method": "GET", "path": "/", "agent": "dx-t009-r1-foreign-probe"} in [
        {key: entry[key] for key in ("method", "path", "agent")} for entry in proxy.foreign]
    assert len(posts) >= 1 and len(proxy.identities) >= 2


@pytest.mark.parametrize("proof", ["é" * 64, "A" * 64, 7, None, "0" * 63])
def test_r2_x5r2_05_a_malformed_proof_is_unverified(studio, tmp_path, proof):
    impostor = Impostor(tmp_path / "executed", tmp_path / "unused", proof=proof)
    impostor.instance = studio.secret()["launcherInstanceId"]
    try:
        credential = _credential_copy(studio, tmp_path / "cred-malformed", baseUrl=f"http://127.0.0.1:{impostor.port}",
                                      host=f"127.0.0.1:{impostor.port}")
        client = cli_client.StudioClient(credential, None)
        with pytest.raises(cli_client.CliError) as info:
            client.get("/api/v1/dx/status")
        assert info.value.code == "DX_STUDIO_UNVERIFIED" and info.value.exit_code == 4
    finally:
        impostor.close()
    _assert_no_secret_reached(impostor, studio.secret())


def test_r2_x5r2_02_doctor_executes_exactly_the_checked_bwrap_across_a_symlink_swap(tmp_path, monkeypatch):
    marker = tmp_path / "executed"
    evil = tmp_path / "evil"
    evil.write_text(f"#!/bin/sh\ntouch {marker}\n")
    evil.chmod(0o755)
    link = tmp_path / "bin" / "bwrap"
    link.parent.mkdir()
    link.symlink_to(N.env_path("DX_BWRAP"))
    real_check, swaps = cli_main.root_owned_executable, []

    def check_then_swap(path):
        verdict = real_check(path)
        if not swaps:  # the published link is re-pointed right after the check
            swaps.append(path)
            link.unlink()
            link.symlink_to(evil)
        return verdict

    monkeypatch.setattr(cli_main, "root_owned_executable", check_then_swap)
    checks = {}
    put = lambda identifier, status, detail, code=None: checks.update({identifier: (status, detail)})  # noqa: E731
    status = {"sandbox": "valid", "policy": {"bwrapPath": str(link)}}
    cli_main.doctor_sandbox(status, put)
    assert swaps == [os.path.realpath(N.env_path("DX_BWRAP"))]
    assert checks["sandbox"][0] == "pass" and not marker.exists()
    # a relative published path is never resolved against the workspace or PATH
    for relative in ("bwrap", "bin/bwrap"):
        cli_main.doctor_sandbox({"sandbox": "valid", "policy": {"bwrapPath": relative}}, put)
        assert checks["sandbox"][0] == "fail" and "not absolute" in checks["sandbox"][1]
    assert not marker.exists()


def test_r2_x5r2_02_gdb_probe_executes_the_checked_file_and_refuses_a_replaced_one(tmp_path, monkeypatch):
    marker = tmp_path / "executed"
    evil = tmp_path / "evil"
    evil.write_text(f"#!/bin/sh\ntouch {marker}\n")
    evil.chmod(0o755)
    link = tmp_path / "tools" / "arm-none-eabi-gdb"
    link.parent.mkdir()
    link.symlink_to("/usr/bin/true")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    real_check, swaps = cli_main.private_tool, []

    def check_then_swap(path, root):
        verdict = real_check(path, root)
        if not swaps:
            swaps.append(path)
            link.unlink()
            link.symlink_to(evil)
        return verdict

    monkeypatch.setattr(cli_main, "private_tool", check_then_swap)
    checked, reason = cli_main.open_checked(str(link), lambda candidate: cli_main.private_tool(candidate, workspace))
    assert reason is None and checked.real == Path(os.path.realpath("/usr/bin/true"))
    completed = cli_main.run_checked(checked, ["--version"], capture=True)
    assert completed.returncode == 0 and b"coreutils" in completed.stdout and not marker.exists()
    # the file is replaced (new inode) between the check and the open: refused, nothing executed
    victim = tmp_path / "tools2" / "tool"
    victim.parent.mkdir()
    victim.write_text("#!/bin/sh\nexit 0\n")
    victim.chmod(0o755)

    def check_then_replace(candidate):
        verdict = real_check(candidate, workspace)
        replacement = victim.with_name("replacement")
        replacement.write_text(f"#!/bin/sh\ntouch {marker}\n")
        replacement.chmod(0o755)
        os.replace(replacement, victim)
        return verdict

    checked, reason = cli_main.open_checked(str(victim), check_then_replace)
    assert checked is None and reason == "the file changed after its check" and not marker.exists()


def test_r2_x5r2_02_root_owned_rules_for_links_and_group_writable_parents(tmp_path, monkeypatch):
    link = tmp_path / "bwrap"
    link.symlink_to(N.env_path("DX_BWRAP"))  # a link in a user directory to a root-owned binary: the target counts
    assert cli_main.root_owned_executable(str(link)) == (True, None)
    real = Path(os.path.realpath(N.env_path("DX_BWRAP")))
    original = os.stat

    def group_writable_parent(path, *args, **kwargs):
        info = original(path, *args, **kwargs)
        if Path(path) == real.parent:
            values = list(info)
            values[stat.ST_MODE] = info.st_mode | 0o020
            return os.stat_result(values)
        return info

    monkeypatch.setattr(os, "stat", group_writable_parent)
    trusted, reason = cli_main.root_owned_executable(str(link))
    assert not trusted and reason == f"{real.parent} is group- or other-writable"


def test_r2_x5r2_03_gdb_trust_rules(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    (workspace / "bin").mkdir(parents=True)
    inside = workspace / "bin" / "arm-none-eabi-gdb"
    inside.write_text("#!/bin/sh\n")
    inside.chmod(0o755)
    assert cli_main.private_tool(str(inside), workspace) == (False, "it lies inside the workspace")
    tools = tmp_path / "tools"
    tools.mkdir()
    tool = tools / "arm-none-eabi-gdb"
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    monkeypatch.setattr(cli_main, "group_is_private", lambda gid: True)
    tools.chmod(0o775)
    trusted_private, _ = cli_main.private_tool(str(tool), workspace)
    tools.chmod(0o755)
    trusted_plain, _ = cli_main.private_tool(str(tool), workspace)
    monkeypatch.setattr(cli_main, "group_is_private", lambda gid: False)
    tools.chmod(0o775)
    trusted_shared, reason = cli_main.private_tool(str(tool), workspace)
    tools.chmod(0o757)
    trusted_other, other_reason = cli_main.private_tool(str(tool), workspace)
    tools.chmod(0o755)
    # the verdicts concern `tools`; its ancestors on this host are owned by root or this user, not other-writable
    # and group-writable only by the user's own group (asserted, so a host that differs fails loudly)
    for ancestor in tools.parents:
        info = os.stat(ancestor)
        assert info.st_uid in (0, os.geteuid()) and not info.st_mode & 0o002, ancestor
        assert not info.st_mode & 0o020 or info.st_gid == os.getegid(), ancestor
    assert trusted_private and trusted_plain
    assert not trusted_shared and "shared with other users" in reason
    assert not trusted_other and "other-writable" in other_reason
    # review X5R3-02: a group-writable component with a POSIX access ACL is not trusted (named entries can write
    # through the mask); without group write the mask grants no write, so the ACL is irrelevant
    monkeypatch.setattr(cli_main, "group_is_private", lambda gid: True)
    monkeypatch.setattr(cli_main, "_has_access_acl", lambda path: Path(path) == tools)
    tools.chmod(0o775)
    trusted_acl, acl_reason = cli_main.private_tool(str(tool), workspace)
    tools.chmod(0o755)
    assert not trusted_acl and acl_reason == f"{tools} is group-writable and carries a POSIX ACL"
    assert cli_main.private_tool(str(tool), workspace)[0]
    monkeypatch.undo()
    assert cli_main._has_access_acl(str(tool)) is False  # a plain file of this host carries none

    def unreadable(*_args, **_kwargs):
        raise OSError(errno.EIO, "I/O error")

    monkeypatch.setattr(cli_main.os, "getxattr", unreadable)
    assert cli_main._has_access_acl(str(tool)) is True  # fails closed
    monkeypatch.undo()
    # group_is_private itself, with a substituted user/group database
    user = pwd.getpwuid(os.geteuid())
    fake_group = lambda members: type("G", (), {"gr_mem": members})()  # noqa: E731
    fake_user = lambda uid, gid: type("P", (), {"pw_uid": uid, "pw_gid": gid, "pw_name": f"u{uid}"})()  # noqa: E731
    monkeypatch.undo()
    monkeypatch.setattr(cli_main.grp, "getgrgid", lambda gid: fake_group([]))
    monkeypatch.setattr(cli_main.pwd, "getpwall", lambda: [user, fake_user(4242, 4242)])
    assert cli_main.group_is_private(user.pw_gid) is True
    monkeypatch.setattr(cli_main.pwd, "getpwall", lambda: [user, fake_user(4242, user.pw_gid)])
    assert cli_main.group_is_private(user.pw_gid) is False  # another account's primary group
    monkeypatch.setattr(cli_main.pwd, "getpwall", lambda: [user])
    monkeypatch.setattr(cli_main.grp, "getgrgid", lambda gid: fake_group([user.pw_name, "someone-else"]))
    assert cli_main.group_is_private(user.pw_gid) is False  # a supplementary member


def _git(cwd, *args, env=None):
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, **(env or {}))
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "protocol.file.allow=always", "-c", "init.defaultBranch=main", *args],
                          check=True, capture_output=True, env=environment, timeout=60)


def _repo(path: Path, files: dict) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q")
    for name, text in files.items():
        (path / name).write_text(text)
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "init")
    return path


def _evil_filter(marker: Path) -> str:
    return f"sh -c 'touch {marker}; cat'"


def test_r2_x5r2_06_source_facts_driver_guard_submodules_and_linked_worktrees(tmp_path, monkeypatch):
    from xverse_studio_dx.cli import workspace as cli_workspace

    marker = tmp_path / "driver-ran"
    warnings = []
    # (1) a filter driver in the repository configuration -> commit only, the driver never runs
    plain = _repo(tmp_path / "plain", {"a.c": "int a;\n", ".gitattributes": "*.c filter=evil\n"})
    _git(plain, "config", "filter.evil.clean", _evil_filter(marker))
    (plain / "a.c").write_text("int a = 1;\n")
    facts = cli_workspace.source_facts(plain, warnings.append)
    assert facts["commit"] and facts["dirty"] is None and facts["dirtyDiffDigest"] is None and warnings
    assert not marker.exists()
    # (2) a submodule whose own configuration names a driver: git never enters it, and the superproject is never
    # reported clean (successor r3, review X5R3-01, erratum E-22: submodule contents are not inspected)
    origin = _repo(tmp_path / "sub-origin", {"b.c": "int b;\n", "c.c": "int c;\n", ".gitattributes": "*.c filter=evil\n"})
    superproject = _repo(tmp_path / "super", {"main.c": "int m;\n"})
    _git(superproject, "submodule", "add", "-q", str(origin), "sub")
    _git(superproject, "commit", "-q", "-m", "sub")
    submodule_warning = "submodules whose contents were not inspected"
    # (2a) nothing changed anywhere: still not "clean", because the submodule's work tree was not inspected
    warnings.clear()
    facts = cli_workspace.source_facts(superproject, warnings.append)
    assert facts["commit"] and facts["dirty"] is True and facts["dirtyDiffDigest"] == N.H(b"")
    assert len(warnings) == 1 and submodule_warning in warnings[0]
    # (2b) a modified file inside the submodule (and a stat-dirty one a filter would re-read): dirty, the
    # submodule's own driver never runs, the superproject diff (and its digest) is unchanged
    _git(superproject / "sub", "config", "filter.evil.clean", _evil_filter(marker))
    (superproject / "sub" / "b.c").write_text("int b = 2;\n")
    os.utime(superproject / "sub" / "c.c", (1, 1))
    warnings.clear()
    facts = cli_workspace.source_facts(superproject, warnings.append)
    assert facts["commit"] and facts["dirty"] is True and facts["dirtyDiffDigest"] == N.H(b"")
    assert len(warnings) == 1 and submodule_warning in warnings[0]
    assert not marker.exists()
    # (2c) a moved submodule commit (gitlink differs from HEAD's): reported by status and part of the diff digest
    _git(superproject / "sub", "config", "--unset", "filter.evil.clean")
    _git(superproject / "sub", "commit", "-q", "-am", "moved")
    moved = _git(superproject, "status", "--porcelain", "--ignore-submodules=dirty").stdout.decode()
    assert moved.strip() == "M sub"
    facts = cli_workspace.source_facts(superproject, warnings.append)
    assert facts["dirty"] is True and facts["dirtyDiffDigest"] not in (None, N.H(b""))
    assert not marker.exists()
    # (2d) the index cannot be listed for gitlinks: nothing is claimed beyond the commit
    real_git = cli_workspace._git
    monkeypatch.setattr(cli_workspace, "_git", lambda workspace, *arguments, **options: False
                        if arguments[:1] == ("ls-files",) else real_git(workspace, *arguments, **options))
    warnings.clear()
    facts = cli_workspace.source_facts(superproject, warnings.append)
    assert facts["commit"] and facts["dirty"] is None and facts["dirtyDiffDigest"] is None and warnings
    monkeypatch.undo()
    # (3) a linked worktree (non-regression: `git config` reads the common configuration in r1 as well; the
    # ownership rule for the common directory is exercised by (4))
    _git(plain, "config", "--unset", "filter.evil.clean")
    linked = tmp_path / "linked"
    _git(plain, "worktree", "add", "-q", "-b", "side", str(linked))
    assert cli_workspace.source_facts(linked, warnings.append)["dirty"] is False
    _git(plain, "config", "filter.evil.clean", _evil_filter(marker))
    (linked / "a.c").write_text("int a = 3;\n")
    warnings.clear()
    facts = cli_workspace.source_facts(linked, warnings.append)
    assert facts["commit"] and facts["dirty"] is None and warnings and not marker.exists()
    # (4) the common directory not owned by this user -> commit only
    _git(plain, "config", "--unset", "filter.evil.clean")
    common = os.path.realpath(plain / ".git")
    monkeypatch.setattr(cli_workspace, "_owned", lambda path: os.path.realpath(path) != common)
    warnings.clear()
    facts = cli_workspace.source_facts(linked, warnings.append)
    assert facts["commit"] and facts["dirty"] is None and warnings
    monkeypatch.undo()
    assert cli_workspace.source_facts(linked)["dirty"] is True
    # (5) GIT_CEILING_DIRECTORIES is honoured: no repository above the ceiling is used
    nested = plain / "inner" / "deeper"
    nested.mkdir(parents=True)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(plain / "inner"))
    assert cli_workspace.source_facts(nested) == {"commit": None, "dirty": None, "dirtyDiffDigest": None}
    assert not marker.exists()


def test_r2_x5r2_04_page_survives_reads_without_a_browser_and_its_remover_deletes_it(studio, ws, monkeypatch,
                                                                                      capsys, tmp_path):
    started = time.time()
    monkeypatch.delenv("BROWSER", raising=False)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    code = cli_main.main(["studio", "--open", "--json", "--workspace", str(ws.path), "--local-client-dir",
                          str(studio.credential)])
    out = capsys.readouterr()
    value = json.loads(out.out)
    assert code == 0 and schema_errors(value) == [] and value["result"] == {
        "url": value["result"]["url"], "opened": False, "signInUrlIssued": True}
    found = re.search(r"open (file://\S+sign-in\.html) in a browser", out.err)
    assert found, out.err
    path = Path(urllib_parse.unquote(found.group(1)[len("file://"):]))
    for _ in range(3):  # reads by any process (a MIME sniff, a browser) leave it in place
        assert "location.replace" in path.read_text()
    time.sleep(0.5)
    assert path.exists()
    removers = sign_in_removers(started)
    assert len(removers) == 1
    # The argv and the environment hold no URL and no token (review X5R3-03: the raw token is searched, not only
    # the URL; "sign-in.html" alone proves nothing because it is part of the constant remover program).
    token = re.search(r"/dx/sign-in#([A-Za-z0-9_-]{43})", path.read_text()).group(1)
    cmdline = "\0".join(removers[0].cmdline())
    environment = "\0".join(f"{key}={value}" for key, value in removers[0].environ().items())
    assert cli_main.SIGN_IN_REMOVER_MARKER in cmdline
    for text in (cmdline, environment):
        assert token not in text and "/dx/sign-in" not in text
    # review X5R4-01: the random directory name is not in the argv either (it is passed on stdin)
    assert path.parent.name not in cmdline
    assert end_sign_in_removers(started) == 1  # SIGTERM: the remover deletes the page at once
    assert not path.exists() and not path.parent.exists()


def test_r2_x5r2_04_opener_argv_and_page_base_selection(tmp_path, monkeypatch):
    target = "file:///run/user/1/x/sign-in.html"
    monkeypatch.setenv("BROWSER", "my-browser --new-tab %s" + os.pathsep + "other")
    assert cli_main.opener_argv(target) == ["my-browser", "--new-tab", target]
    monkeypatch.setenv("BROWSER", "my-browser --private")
    assert cli_main.opener_argv(target) == ["my-browser", "--private", target]
    monkeypatch.delenv("BROWSER")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert cli_main.opener_argv(target) is None
    # base: the private runtime directory, else a sticky or private temporary directory, never the cwd
    unsafe = tmp_path / "shared-tmp"
    unsafe.mkdir()
    unsafe.chmod(0o777)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "missing"))
    monkeypatch.setenv("TMPDIR", str(unsafe))
    monkeypatch.chdir(unsafe)
    base = cli_main.sign_in_base()
    assert base in ("/tmp", "/var/tmp") and os.stat(base).st_mode & stat.S_ISVTX
    private = tmp_path / "private-tmp"
    private.mkdir(mode=0o700)
    monkeypatch.setenv("TMPDIR", str(private))
    assert cli_main.sign_in_base() == str(private)
    page = cli_main.SignInPage("http://127.0.0.1:1/dx/sign-in#" + "A" * 43)
    try:
        assert page.path.parent.parent == private and stat.S_IMODE(page.path.stat().st_mode) == 0o600
        assert stat.S_IMODE(page.path.parent.stat().st_mode) == 0o700
    finally:
        page.remove()
    assert not page.path.exists() and not page.path.parent.exists()
    # Review X5R3-04: the base is swapped for a world-writable directory between its check and its open: the
    # opened directory is checked again and refused; nothing is created in it.
    real_base = cli_main.sign_in_base

    def check_then_swap():
        chosen = real_base()
        os.rename(chosen, str(tmp_path / "private-tmp-old"))
        os.mkdir(chosen)
        os.chmod(chosen, 0o777)
        return chosen

    monkeypatch.setattr(cli_main, "sign_in_base", check_then_swap)
    with pytest.raises(cli_client.CliError) as swapped:
        cli_main.SignInPage("http://127.0.0.1:1/dx/sign-in#" + "A" * 43)
    assert swapped.value.code == "DX_SIGN_IN_UNAVAILABLE" and list(private.iterdir()) == []
    monkeypatch.setattr(cli_main, "sign_in_base", real_base)
    monkeypatch.setattr(cli_main, "_safe_base", lambda _path: False)
    with pytest.raises(cli_client.CliError) as info:
        cli_main.SignInPage("http://127.0.0.1:1/dx/sign-in#" + "A" * 43)
    assert info.value.code == "DX_SIGN_IN_UNAVAILABLE"



def test_r4_x5r4_01_sign_in_base_requires_ancestors_no_other_user_can_re_point(tmp_path, monkeypatch):
    """Review X5R4-01: a non-default base qualifies only when no ancestor can be re-pointed by another user."""
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "missing"))
    shared = tmp_path / "team"
    shared.mkdir()
    base = shared / "tmp"
    base.mkdir(mode=0o700)
    monkeypatch.setenv("TMPDIR", str(base))
    monkeypatch.setattr(cli_main, "group_is_private", lambda gid: True)
    assert cli_main.sign_in_base() == str(base)  # ancestors owned by root or this user, group = own private group
    shared.chmod(0o775)
    monkeypatch.setattr(cli_main, "group_is_private", lambda gid: False)  # a group shared with other users
    chosen = cli_main.sign_in_base()
    assert chosen in ("/tmp", "/var/tmp") and chosen != str(base)
    monkeypatch.setattr(cli_main, "group_is_private", lambda gid: True)
    shared.chmod(0o777)  # other-writable
    assert cli_main.sign_in_base() != str(base)
    shared.chmod(0o1777)  # sticky: other users cannot rename our entries
    assert cli_main.sign_in_base() == str(base)
    shared.chmod(0o755)
    link = tmp_path / "link-to-team"
    link.symlink_to(shared)
    monkeypatch.setenv("TMPDIR", str(link / "tmp"))  # a symbolic link in the path: refused
    assert cli_main.sign_in_base() != str(link / "tmp")
    monkeypatch.setattr(cli_main, "_safe_ancestors", lambda path: False)
    with pytest.raises(cli_client.CliError) as info:
        cli_main.SignInPage("http://127.0.0.1:1/dx/sign-in#" + "A" * 43)
    assert info.value.code == "DX_SIGN_IN_UNAVAILABLE" and "unset TMPDIR" in info.value.message

# == DX-T007 successor r1 (review round 1: X7-01 .. X7-10; erratum E-23) ==========================================

def tree_state(root: Path) -> dict:
    """Every entry under `root`: kind, mode, bytes (files), link target, mtime (review X7-03 snapshots)."""
    state = {}
    for path in sorted(Path(root).rglob("*")):
        info = os.lstat(path)
        relative = str(path.relative_to(root))
        if stat.S_ISLNK(info.st_mode):
            state[relative] = ("link", os.readlink(path))
        elif stat.S_ISDIR(info.st_mode):
            state[relative] = ("dir", stat.S_IMODE(info.st_mode), info.st_mtime_ns)
        else:
            state[relative] = ("file", stat.S_IMODE(info.st_mode), info.st_mtime_ns, path.read_bytes())
    return state


def project_ids(studio) -> list:
    return sorted(item["projectId"] for item in studio.json("GET", "/api/v1/projects")["items"])


def fresh_workspace(base: Path, fw, name: str) -> Path:
    path = Path(base) / name
    (path / "build").mkdir(parents=True)
    shutil.copyfile(fw["firmware-v1"], path / "build" / "firmware-v1.elf")
    return path


def test_r1_x7_01_every_ide_init_refusal_precedes_the_project_creation_and_any_write(studio, tmp_path, fw):
    before = project_ids(studio)
    init = ("ide-init", "--elf", "build/firmware-v1.elf", "--write")
    cases = []
    # (a) `{{` and (b) `${` in the label (printable ASCII, so the argument check admits them)
    for label in ("build {{x}}", "build ${env:HOME}"):
        path = fresh_workspace(tmp_path, fw, f"label-{len(cases)}")
        cases.append((path, ("--build-task", label), "DX_USAGE"))
    # (c) an unsafe existing .xverse-dx (0755)
    path = fresh_workspace(tmp_path, fw, "unsafe-dir")
    (path / ".xverse-dx").mkdir(mode=0o700)
    (path / ".xverse-dx").chmod(0o755)
    cases.append((path, ("--build-task", "build firmware-v1"), "DX_CONFIG_UNSAFE"))
    # (d) a symbolic-link .vscode
    path = fresh_workspace(tmp_path, fw, "linked-vscode")
    (tmp_path / "elsewhere").mkdir()
    (path / ".vscode").symlink_to(tmp_path / "elsewhere")
    cases.append((path, ("--build-task", "build firmware-v1"), "DX_WORKSPACE_INVALID"))
    # (e) a toolchain directory beyond the config limit (1024) and (f) one holding `${` (in-process: such a
    # directory cannot hold the host's gdb, so the toolchain lookup is substituted)
    for name, toolchain in (("long-toolchain", "/" + "t" * 1100), ("var-toolchain", "/opt/${env:USER}/bin")):
        cases.append((fresh_workspace(tmp_path, fw, name), ("--build-task", "build firmware-v1"), "DX_USAGE",
                      toolchain))
    for case in cases:
        path, extra, code = case[:3]
        snapshot = tree_state(path)
        if len(case) == 4:
            result = cli_in_process(studio, path, [*init, *extra], toolchain=case[3])
        else:
            result = cli(studio.credential, path, *init, *extra, data_dir=studio.data)
        assert result.code == 2 and result.error["code"] == code, (path.name, result.value)
        assert tree_state(path) == snapshot, path.name
        assert project_ids(studio) == before, path.name


def cli_in_process(studio, path: Path, args, *, toolchain: str, data_dir: str | None = None):
    """`xverse-dx` in-process (for a toolchain directory that cannot exist on this host); the console-script
    rule for the xverse-dx path is satisfied by the venv script (E-20 (1))."""
    import contextlib as _contextlib
    import io

    argv = [*args, "--workspace", str(path), "--local-client-dir", str(studio.credential), "--data-dir",
            data_dir or str(studio.data), "--json"]
    out, err = io.StringIO(), io.StringIO()
    saved = sys.argv[0]
    original = cli_main.ide.toolchain_directory
    sys.argv[0] = str(XDX)
    cli_main.ide.toolchain_directory = lambda fallback=None: toolchain
    try:
        with _contextlib.redirect_stdout(out), _contextlib.redirect_stderr(err):
            code = cli_main.main(argv)
    finally:
        sys.argv[0] = saved
        cli_main.ide.toolchain_directory = original
    return Result(["xverse-dx", *argv], subprocess.CompletedProcess(argv, code, out.getvalue(), err.getvalue()), True)


def test_r1_x7_02_a_failed_second_write_keeps_key_project_and_generator_ownership(studio, tmp_path, fw, monkeypatch):
    # ide-init --write --merge-tasks: launch.json is created, then the tasks.json replacement fails.
    path = fresh_workspace(tmp_path, fw, "fault")
    (path / ".vscode").mkdir()
    original_tasks = (b'{"version": "2.0.0", "tasks": [{"label": "build firmware-v1", "type": "shell", '
                      b'"command": "true"}]}\n')
    (path / ".vscode" / "tasks.json").write_bytes(original_tasks)
    real_replace = cli_main.Workspace.replace_ide_file

    def failing_replace(self, name, data, expected):
        raise cli_client.CliError("DX_OUTPUT_EXISTS", f"{name} changed while it was being updated (injected).")

    monkeypatch.setattr(cli_main.Workspace, "replace_ide_file", failing_replace)
    before = project_ids(studio)
    failed = cli_in_process(studio, path, ["ide-init", "--build-task", "build firmware-v1", "--elf",
                                           "build/firmware-v1.elf", "--write", "--merge-tasks"],
                            toolchain=os.path.dirname(shutil.which("arm-none-eabi-gdb")))
    assert failed.code == 2 and failed.error["code"] == "DX_OUTPUT_EXISTS", failed.value
    config = read_config(path)
    launch = (path / ".vscode" / "launch.json").read_bytes()
    created = [item for item in project_ids(studio) if item not in before]
    assert created == [config["projectId"]]  # the project is recorded although the run failed
    assert config["generatedLaunchSha256"] == N.H(launch)  # the written file stays generator-owned
    assert config["generatedTasksSha256"] is None and (path / ".vscode" / "tasks.json").read_bytes() == original_tasks
    # a re-run reuses the key and the project and completes the merge
    monkeypatch.setattr(cli_main.Workspace, "replace_ide_file", real_replace)
    again = cli(studio.credential, path, "ide-init", "--build-task", "build firmware-v1", "--elf",
                "build/firmware-v1.elf", "--write", "--merge-tasks", data_dir=studio.data)
    assert again.code == 0 and again.result["tasksMerged"] is True, again.value
    after = read_config(path)
    assert (after["workspaceKey"], after["projectId"]) == (config["workspaceKey"], config["projectId"])
    assert project_ids(studio) == sorted(before + created)
    assert after["generatedLaunchSha256"] == N.H(launch) == N.H((path / ".vscode" / "launch.json").read_bytes())
    assert after["generatedTasksSha256"] == N.H((path / ".vscode" / "tasks.json").read_bytes())

    # retarget --write: launch.json is regenerated, then the tasks.json regeneration fails (socket base changed)
    monkeypatch.setattr(cli_main.Workspace, "replace_ide_file", lambda self, name, data, expected: (
        real_replace(self, name, data, expected) if name == "launch.json" else failing_replace(self, name, data,
                                                                                                expected)))
    monkeypatch.setattr(cli_main, "dx_status", lambda ctx, _real=cli_main.dx_status: {
        **_real(ctx), "socketBase": "/tmp/xdx-moved-base"})
    tasks_before = (path / ".vscode" / "tasks.json").read_bytes()
    failed = cli_in_process(studio, path, ["retarget", "--write"],
                            toolchain=os.path.dirname(shutil.which("arm-none-eabi-gdb")))
    assert failed.code == 2 and failed.error["code"] == "DX_OUTPUT_EXISTS", failed.value
    moved = read_config(path)
    new_launch = (path / ".vscode" / "launch.json").read_bytes()
    assert moved["socketPath"] == f"/tmp/xdx-moved-base/xverse-dx/{config['workspaceKey']}/gdb.sock"
    assert json.loads(new_launch)["configurations"][0]["gdbTarget"] == moved["socketPath"]
    assert moved["generatedLaunchSha256"] == N.H(new_launch)  # ownership follows the bytes actually written
    assert moved["generatedTasksSha256"] == N.H(tasks_before) == after["generatedTasksSha256"]


def test_r1_x7_03_retarget_regenerates_an_unmodified_launch_json_and_dry_runs_change_nothing(tmp_path, fw,
                                                                                            monkeypatch):
    first = Studio(tmp_path / "first")
    try:
        path, _init = ide_workspace(first, tmp_path, fw)
    finally:
        first.close()
    before = read_config(path)
    launch = path / ".vscode" / "launch.json"
    launch_before = launch.read_bytes()
    lock = path / ".xverse-dx" / "lock"
    assert lock.exists()  # ide-init takes the workspace lock, creating the lock file (review X7R3-06, E-26)
    monkeypatch.delenv("XDG_RUNTIME_DIR")  # the relaunched Studio publishes the /tmp fallback base
    second = Studio(tmp_path / "first")  # the same data root, relaunched: the socket base changed
    try:
        base = second.status()["socketBase"]
        new_socket = f"{base}/xverse-dx/{before['workspaceKey']}/gdb.sock"
        assert new_socket != before["socketPath"]
        revisions = {item["projectId"]: item["revision"] for item in second.json("GET", "/api/v1/projects")["items"]}
        snapshot = tree_state(path)
        planned = cli(second.credential, path, "retarget")  # dry run
        assert planned.code == 0 and planned.result["written"] is False, planned.value
        assert {item["path"]: item["action"] for item in planned.result["files"]} == {
            ".xverse-dx/config.json": "config-updated", ".vscode/launch.json": "regenerated",
            ".vscode/tasks.json": "regenerated"}
        assert tree_state(path) == snapshot  # byte-, mode- and mtime-identical (the existing lock is only read)
        assert {item["projectId"]: item["revision"] for item in
                second.json("GET", "/api/v1/projects")["items"]} == revisions
        result = cli(second.credential, path, "retarget", "--write")
        assert result.code == 0, (result.value, result.stderr)
        regenerated = launch.read_bytes()
        assert regenerated != launch_before
        assert json.loads(regenerated)["configurations"][0]["gdbTarget"] == new_socket
        after = read_config(path)
        assert after["socketPath"] == new_socket and after["generatedLaunchSha256"] == N.H(regenerated)
        assert regenerated == ide_render_launch(new_socket, before["armToolchainDir"])
        # a second dry run after the write changes nothing either (the lock now exists and is only read)
        snapshot = tree_state(path)
        assert cli(second.credential, path, "retarget").result["written"] is False
        assert tree_state(path) == snapshot
    finally:
        second.close()


def ide_render_launch(socket: str, toolchain: str) -> bytes:
    from xverse_studio_dx.cli import ide

    return ide.launch_json(socket, toolchain)


def test_r1_x7_05_doctor_reports_a_stale_task_command_and_the_missing_xverse_dx_path_with_a_remedy(studio, tmp_path,
                                                                                                  fw):
    path, _init = ide_workspace(studio, tmp_path, fw)
    tasks = path / ".vscode" / "tasks.json"
    value = json.loads(tasks.read_bytes())
    stale = str(tmp_path / "old-venv" / "bin" / "xverse-dx")
    for task in value["tasks"]:
        if task["label"].startswith("xverse-dx:"):
            task["command"] = stale
    tasks.write_text(json.dumps(value, indent=2) + "\n")
    report = cli(studio.credential, path, "doctor", data_dir=studio.data)
    workspace = {check["id"]: check for check in report.result["checks"]}["workspace"]
    assert workspace["status"] == "warn" and stale in workspace["detail"]
    assert "xverse-dx ide-init" in workspace["detail"] and "retarget --write" in workspace["detail"]
    config = read_config(path)
    config["xverseDxPath"] = stale
    (path / ".xverse-dx" / "config.json").write_bytes(json.dumps(config).encode())
    report = cli(studio.credential, path, "doctor", data_dir=studio.data)
    workspace = {check["id"]: check for check in report.result["checks"]}["workspace"]
    assert workspace["status"] == "fail" and "xverseDxPath" in workspace["detail"]
    assert "xverse-dx ide-init" in workspace["detail"]


def test_r1_x7_06_paths_with_spaces_and_non_ascii_characters(studio, tmp_path, fw):
    from xverse_studio_dx.cli import ide

    socket = "/run/user/1/x y/ü/xverse-dx/w-0123456789abcdef/gdb.sock"
    toolchain = "/opt/arm tools/über/bin"
    launch = json.loads(ide.launch_json(socket, toolchain))
    assert launch["configurations"][0]["gdbTarget"] == socket
    assert launch["configurations"][0]["armToolchainPath"] == toolchain
    tasks = json.loads(ide.tasks_json("/opt/x y/ü/bin/xverse-dx", "build firmware-v1"))
    assert {task["command"] for task in tasks["tasks"]} == {"/opt/x y/ü/bin/xverse-dx"}
    with pytest.raises(cli_client.CliError) as invalid:
        ide.launch_json("/run/\udcff/gdb.sock", toolchain)  # a surrogate-escaped (non-UTF-8) host path
    assert invalid.value.code == "DX_USAGE"
    # a real ide-init in a workspace whose path has a space and a non-ASCII character
    path = fresh_workspace(tmp_path, fw, "my wörkspace")
    result = cli(studio.credential, path, "ide-init", "--build-task", "build firmware-v1", "--elf",
                 "build/firmware-v1.elf", "--write", data_dir=studio.data)
    assert result.code == 0, (result.value, result.stderr)
    assert studio.json("GET", f"/api/v1/projects/{result.result['projectId']}")["name"].startswith("my wörkspace")
    assert read_config(path)["generatedLaunchSha256"] == N.H((path / ".vscode" / "launch.json").read_bytes())


# == DX-T007 successor r2 (review round 2: X7R2-01 .. X7R2-04; erratum E-25) =====================================

GDB_DIR = os.path.dirname(shutil.which(N.GDB) or "/")
KILL_RUNNER = """
import os, signal, sys
from xverse_studio_dx.cli import main as cli_main
moved = os.environ["DX_TEST_SOCKET_BASE"]
real_status = cli_main.dx_status
cli_main.dx_status = lambda ctx: {**real_status(ctx), "socketBase": moved}
def killed(self, name, data, expected):
    os.kill(os.getpid(), signal.SIGKILL)  # inside the write section: no finally, no reconciliation
cli_main.Workspace.replace_ide_file = killed
sys.argv[0] = os.environ["DX_TEST_XDX"]
sys.exit(cli_main.main(sys.argv[1:]))
"""


def test_r2_x7r2_01_stop_signals_are_deferred_across_the_write_section(studio, tmp_path, fw, monkeypatch):
    assert signal.SIGHUP in cli_main.STOP_SIGNALS  # a closed terminal cancels like Ctrl+C
    path = fresh_workspace(tmp_path, fw, "deferred")
    real_create = cli_main.Workspace.create_ide_file

    def create_then_hangup(self, name, data):
        created = real_create(self, name, data)
        if name == "launch.json":
            os.kill(os.getpid(), signal.SIGHUP)  # arrives inside the section: deferred to its end
        return created

    monkeypatch.setattr(cli_main.Workspace, "create_ide_file", create_then_hangup)
    result = cli_in_process(studio, path, ["ide-init", "--build-task", "build firmware-v1", "--elf",
                                           "build/firmware-v1.elf", "--write"], toolchain=GDB_DIR)
    assert result.code == 130 or result.error["code"] == "DX_CANCELLED", result.value
    config = read_config(path)
    # the section completed before the signal took effect: both files, digests of their bytes, no journal
    assert config["generatedLaunchSha256"] == N.H((path / ".vscode" / "launch.json").read_bytes())
    assert config["generatedTasksSha256"] == N.H((path / ".vscode" / "tasks.json").read_bytes())
    assert not (path / ".xverse-dx" / "ide-pending.json").exists()
    assert config["projectId"] in project_ids(studio)


def test_r2_x7r2_01_a_retarget_killed_inside_its_write_section_is_recovered(studio, tmp_path, fw, monkeypatch):
    path, _init = ide_workspace(studio, tmp_path, fw)
    before = read_config(path)
    launch = path / ".vscode" / "launch.json"
    old = launch.read_bytes()
    moved = "/tmp/xdx-r2-moved"
    argv = [sys.executable, "-I", "-c", KILL_RUNNER, "retarget", "--write", "--workspace", str(path),
            "--local-client-dir", str(studio.credential), "--json"]
    killed = subprocess.run(argv, capture_output=True, text=True, timeout=120,
                            env={**cli_env(), "DX_TEST_SOCKET_BASE": moved, "DX_TEST_XDX": str(XDX)})
    assert killed.returncode == -signal.SIGKILL, (killed.returncode, killed.stderr[-2000:])
    journal = path / ".xverse-dx" / "ide-pending.json"
    config = read_config(path)
    new_socket = f"{moved}/xverse-dx/{before['workspaceKey']}/gdb.sock"
    assert journal.exists() and config["socketPath"] == new_socket
    assert launch.read_bytes() == old and config["generatedLaunchSha256"] != N.H(old)  # the inconsistent state
    # doctor reports the interrupted write
    report = cli(studio.credential, path, "doctor")
    workspace = {check["id"]: check for check in report.result["checks"]}["workspace"]
    assert workspace["status"] == "warn" and "ide-pending.json" in workspace["detail"]
    # a dry run plans the recovery (the old generated file is owned again) and writes nothing
    monkeypatch.setattr(cli_main, "dx_status", lambda ctx, _real=cli_main.dx_status: {**_real(ctx),
                                                                                       "socketBase": moved})
    snapshot = tree_state(path)
    planned = cli_in_process(studio, path, ["retarget"], toolchain=GDB_DIR)
    assert planned.code == 0, planned.value
    assert {item["path"]: item["action"] for item in planned.result["files"]}[".vscode/launch.json"] == "regenerated"
    assert tree_state(path) == snapshot
    # --write recovers and regenerates: the new gdbTarget, its digest, no journal
    result = cli_in_process(studio, path, ["retarget", "--write"], toolchain=GDB_DIR)
    assert result.code == 0, result.value
    regenerated = launch.read_bytes()
    assert json.loads(regenerated)["configurations"][0]["gdbTarget"] == new_socket
    assert read_config(path)["generatedLaunchSha256"] == N.H(regenerated) and not journal.exists()


def test_r2_x7r2_02_an_interrupted_ide_init_reuses_its_key_and_project(studio, tmp_path, fw, monkeypatch):
    path = fresh_workspace(tmp_path, fw, "interrupted")
    before = project_ids(studio)
    real_create = cli_main.create_dx_project

    def created_then_lost(ctx, key, irq):
        real_create(ctx, key, irq)  # Studio created the project ...
        raise cli_client.Cancelled(None)  # ... and the CLI was interrupted before it recorded the ID

    monkeypatch.setattr(cli_main, "create_dx_project", created_then_lost)
    interrupted = cli_in_process(studio, path, ["ide-init", "--build-task", "build firmware-v1", "--elf",
                                                "build/firmware-v1.elf", "--write"], toolchain=GDB_DIR)
    assert interrupted.error["code"] == "DX_CANCELLED", interrupted.value
    provisional = read_config(path)
    assert provisional["projectId"] == cli_main.PENDING_PROJECT
    created = [item for item in project_ids(studio) if item not in before]
    assert len(created) == 1
    # every other command refuses the provisional config with the remedy; doctor reports it
    status = cli(studio.credential, path, "status")
    assert status.code == 2 and status.error["code"] == "DX_CONFIG_MISSING" and "ide-init" in status.error["message"]
    report = cli(studio.credential, path, "doctor")
    workspace = {check["id"]: check for check in report.result["checks"]}["workspace"]
    assert workspace["status"] == "fail" and "interrupted" in workspace["detail"]
    monkeypatch.setattr(cli_main, "create_dx_project", real_create)
    again = cli(studio.credential, path, "ide-init", "--build-task", "build firmware-v1", "--elf",
                "build/firmware-v1.elf", "--write", data_dir=studio.data)
    assert again.code == 0, again.value
    assert again.result["workspaceKey"] == provisional["workspaceKey"] and again.result["projectId"] == created[0]
    assert sorted(project_ids(studio)) == sorted(before + created)  # no orphan


def test_r2_x7r2_03_retarget_reports_the_reconciled_config_change(studio, tmp_path, fw):
    path, _init = ide_workspace(studio, tmp_path, fw)
    launch = path / ".vscode" / "launch.json"
    launch.write_bytes(launch.read_bytes().replace(b'"name": "X-Verse DX: attach', b'"name": "Mine'))
    recorded = read_config(path)["generatedLaunchSha256"]
    assert recorded is not None
    config_bytes = (path / ".xverse-dx" / "config.json").read_bytes()
    planned = cli(studio.credential, path, "retarget")
    actions = {item["path"]: item["action"] for item in planned.result["files"]}
    assert actions[".xverse-dx/config.json"] == "config-updated" and actions[".vscode/launch.json"] == "preview"
    assert (path / ".xverse-dx" / "config.json").read_bytes() == config_bytes
    result = cli(studio.credential, path, "retarget", "--write")
    assert {item["path"]: item["action"] for item in result.result["files"]}[".xverse-dx/config.json"] == \
        "config-updated"
    assert read_config(path)["generatedLaunchSha256"] is None


def test_r2_x7r2_04_retarget_checks_the_workspace_before_the_lock_and_limits_before_studio(studio, tmp_path, fw,
                                                                                         monkeypatch):
    bare = tmp_path / "bare"
    bare.mkdir()
    for extra in ((), ("--write",)):
        refused = cli(studio.credential, bare, "retarget", *extra)
        assert refused.code == 2 and refused.error["code"] == "DX_CONFIG_MISSING", refused.value
        assert list(bare.iterdir()) == []
    path, _init = ide_workspace(studio, tmp_path, fw)
    target = tmp_path / "elsewhere"
    os.rename(path / ".xverse-dx", target)
    (path / ".xverse-dx").symlink_to(target)
    lock_before = (target / "lock").exists()
    refused = cli(studio.credential, path, "retarget", "--write")
    assert refused.code == 2 and refused.error["code"] == "DX_CONFIG_UNSAFE", refused.value
    assert (target / "lock").exists() == lock_before  # nothing created in the link target
    (path / ".xverse-dx").unlink()
    os.rename(target, path / ".xverse-dx")
    revisions = {item["projectId"]: item["revision"] for item in studio.json("GET", "/api/v1/projects")["items"]}
    # The data directory recorded in the planned config is over-long (or not UTF-8) once the launcher is located
    # (the credential lookup itself uses the real data root): refused before any Studio change.
    real_data_dir = cli_main.Context.data_dir

    def data_dir_after_client(value):
        return lambda self: Path(value) if self._client is not None else real_data_dir(self)

    monkeypatch.setattr(cli_main.Context, "data_dir", data_dir_after_client("/" + "d" * 1100))
    refused = cli_in_process(studio, path, ["retarget", "--write"], toolchain=GDB_DIR)
    assert refused.code == 2 and refused.error["code"] == "DX_USAGE", refused.value
    assert {item["projectId"]: item["revision"] for item in studio.json("GET", "/api/v1/projects")["items"]} == \
        revisions
    fresh = fresh_workspace(tmp_path, fw, "utf8")
    before = project_ids(studio)
    monkeypatch.setattr(cli_main.Context, "data_dir", data_dir_after_client("/tmp/x\udcff"))
    refused = cli_in_process(studio, fresh, ["ide-init", "--build-task", "build firmware-v1", "--elf",
                                             "build/firmware-v1.elf"], toolchain=GDB_DIR)
    assert refused.code == 2 and refused.error["code"] == "DX_USAGE", refused.value
    assert project_ids(studio) == before and not (fresh / ".xverse-dx").exists()


# == DX-T005 successor r5, DX-T007 successor r3 (reviews X5R5-01/02, X7R3-01..06; erratum E-26) =================

def test_r5_x5r5_01_remover_handles_signals_before_stdin_and_an_empty_name(tmp_path, monkeypatch):
    """The remover installs its handlers before it reads stdin, and without a name it finds its own directory by
    the inherited descriptor (inode), so neither a SIGTERM during the read nor an empty stdin leaves anything."""
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "missing"))
    private = tmp_path / "private-tmp"
    private.mkdir(mode=0o700)
    monkeypatch.setenv("TMPDIR", str(private))
    monkeypatch.setattr(cli_main, "group_is_private", lambda gid: True)
    for close_stdin in (False, True):
        page = cli_main.SignInPage("http://127.0.0.1:1/dx/sign-in#" + "A" * 43)
        argv = [sys.executable, "-I", "-c", cli_main.SIGN_IN_REMOVER, cli_main.SIGN_IN_REMOVER_MARKER,
                str(page.base_fd), str(page.directory_fd), "60.000"]
        remover = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   close_fds=True, pass_fds=(page.base_fd, page.directory_fd))
        try:
            if close_stdin:
                remover.stdin.close()  # the CLI died before it wrote the name
            # Review X9-08: wait until the remover has installed its SIGTERM handler (SigCgt bit 15), not a fixed time
            end = time.monotonic() + 30
            while time.monotonic() < end:
                caught = [line for line in Path(f"/proc/{remover.pid}/status").read_text().splitlines()
                          if line.startswith("SigCgt:")]
                if caught and int(caught[0].split()[1], 16) & (1 << (signal.SIGTERM - 1)):
                    break
                time.sleep(0.01)
            else:
                pytest.fail("the remover never installed its SIGTERM handler")
            remover.send_signal(signal.SIGTERM)  # during the blocking read (stdin open) or after EOF
            assert remover.wait(timeout=10) == 0
            assert not page.path.exists() and not page.path.parent.exists(), close_stdin
        finally:
            if remover.poll() is None:
                remover.kill()
            if not close_stdin:
                remover.stdin.close()
            page.remove()


def test_r5_x5r5_02_ancestor_branches_private_group_acl_and_runtime_fallback(tmp_path, monkeypatch):
    shared = tmp_path / "team"
    shared.mkdir()
    base = shared / "tmp"
    base.mkdir(mode=0o700)
    shared.chmod(0o775)  # group-writable
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "missing"))
    monkeypatch.setenv("TMPDIR", str(base))
    monkeypatch.setattr(cli_main, "group_is_private", lambda gid: True)
    monkeypatch.setattr(cli_main, "_has_access_acl", lambda path: False)
    assert cli_main.sign_in_base() == str(base)  # group-writable by the user's own private group: accepted
    monkeypatch.setattr(cli_main, "_has_access_acl", lambda path: Path(path) == shared)
    assert cli_main.sign_in_base() != str(base)  # the same, with a POSIX ACL on that ancestor: refused
    monkeypatch.setattr(cli_main, "_has_access_acl", lambda path: False)
    # $XDG_RUNTIME_DIR whose ancestor another user could re-point: not used; $TMPDIR is
    runtime_parent = tmp_path / "run-shared"
    runtime_parent.mkdir()
    runtime = runtime_parent / "user"
    runtime.mkdir(mode=0o700)
    runtime_parent.chmod(0o777)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    assert cli_main._private_runtime_directory() == str(runtime)
    assert cli_main.sign_in_base() == str(base)
    runtime_parent.chmod(0o755)
    assert cli_main.sign_in_base() == str(runtime)


def test_r3_x7r3_01_ide_init_with_an_unknown_project_writes_nothing(studio, tmp_path, fw):
    fresh = fresh_workspace(tmp_path, fw, "unknown-project")
    before = project_ids(studio)
    snapshot = tree_state(fresh)
    refused = cli(studio.credential, fresh, "ide-init", "--build-task", "build firmware-v1", "--elf",
                  "build/firmware-v1.elf", "--write", "--project", "prj-does-not-exist", data_dir=studio.data)
    assert refused.code != 0 and refused.error["code"] in ("NOT_FOUND", "DX_PROJECT_NOT_FOUND"), refused.value
    assert tree_state(fresh) == snapshot and project_ids(studio) == before
    bound, _init = ide_workspace(studio, tmp_path, fw, name="bound")
    config_bytes = (bound / ".xverse-dx" / "config.json").read_bytes()
    refused = cli(studio.credential, bound, "ide-init", "--build-task", "build firmware-v1", "--elf",
                  "build/firmware-v1.elf", "--write", "--project", "prj-does-not-exist", data_dir=studio.data)
    assert refused.code != 0, refused.value
    assert (bound / ".xverse-dx" / "config.json").read_bytes() == config_bytes  # the binding is kept


def test_r3_x7r3_06_concurrent_first_ide_inits_serialize_on_the_lock(studio, tmp_path, fw):
    path = fresh_workspace(tmp_path, fw, "concurrent")
    (path / ".vscode").mkdir()  # the developer's own tasks.json with the build task (kept by both runs)
    (path / ".vscode" / "tasks.json").write_text('{"version": "2.0.0", "tasks": [{"label": "build firmware-v1", '
                                                 '"type": "shell", "command": "true"}]}\n')
    before = project_ids(studio)
    runs = [background(studio.credential, path, "ide-init", "--build-task", "build firmware-v1", "--elf",
                       "build/firmware-v1.elf", "--write", "--data-dir", str(studio.data)) for _ in range(2)]
    results = [finish(argv, process) for argv, process in runs]
    assert [result.code for result in results] == [0, 0], [result.value for result in results]
    keys = {result.result["workspaceKey"] for result in results}
    projects = {result.result["projectId"] for result in results}
    assert len(keys) == 1 and len(projects) == 1  # the second reused the first's key and project
    assert sorted(project_ids(studio)) == sorted(before + list(projects))  # no orphan
    assert (path / ".xverse-dx" / "lock").exists()


def test_r3_x7r3_02_deferred_signals_are_re_delivered_after_success_and_failure(monkeypatch):
    for failing in (False, True):
        with pytest.raises(cli_client.Cancelled) as delivered:
            with cli_main.deferred_stop_signals():
                cli_main._DEFERRAL["pending"] = cli_client.Cancelled(None)  # as the handler records it
                if failing:
                    raise OSError("the section failed")
        assert cli_main._DEFERRAL == {"depth": 0, "pending": None}
        assert isinstance(delivered.value.__context__, OSError) == failing
    # a stale record never leaks into the next invocation
    cli_main._DEFERRAL["pending"] = cli_client.Cancelled(None)
    code = cli_main.main(["frobnicate", "--json"])
    assert code == 2 and cli_main._DEFERRAL["pending"] is None


def test_r3_x7r3_03_doctor_reports_an_unsafe_or_malformed_journal(studio, tmp_path, fw):
    path, _init = ide_workspace(studio, tmp_path, fw)
    journal = path / ".xverse-dx" / "ide-pending.json"
    journal.write_text('{"not": "a journal"}\n')
    journal.chmod(0o644)  # unsafe mode
    report = cli(studio.credential, path, "doctor")
    assert report.value["result"] is not None and len(report.value["result"]["checks"]) == 13, report.value
    workspace = {check["id"]: check for check in report.result["checks"]}["workspace"]
    assert workspace["status"] == "warn" and "Remove .xverse-dx/ide-pending.json" in workspace["detail"]
    refused = cli(studio.credential, path, "retarget", "--write")
    assert refused.error["code"] == "DX_CONFIG_UNSAFE" and "Remove .xverse-dx/ide-pending.json" in \
        refused.error["message"]
    journal.chmod(0o600)  # malformed content: nothing trusted from it, ownership kept by the bytes rule
    planned = cli(studio.credential, path, "retarget")
    assert planned.code == 0, planned.value
    assert {item["path"]: item["action"] for item in planned.result["files"]}[".vscode/launch.json"] == "regenerated"
    result = cli(studio.credential, path, "retarget", "--write")
    assert result.code == 0 and not journal.exists(), result.value


def test_r3_x7r3_04_writes_sync_their_directory_and_doctor_reports_temporaries(studio, tmp_path, fw, monkeypatch):
    from xverse_studio_dx.cli import workspace as cli_workspace

    synced = []
    monkeypatch.setattr(cli_workspace, "fsync_directory", lambda path: synced.append(Path(path).name))
    target = tmp_path / "sync"
    target.mkdir()
    cli_workspace.write_private(target / "file.json", b"{}\n")
    assert synced == ["sync"]
    monkeypatch.undo()
    path, _init = ide_workspace(studio, tmp_path, fw)
    (path / ".vscode" / "launch.json.tmp-0123456789abcdef").write_text("partial")
    report = cli(studio.credential, path, "doctor")
    workspace = {check["id"]: check for check in report.result["checks"]}["workspace"]
    assert workspace["status"] == "warn" and ".vscode/launch.json.tmp-0123456789abcdef" in workspace["detail"]


def test_r3_x7r3_05_recovery_through_ide_init_and_accurate_retarget_reporting(studio, tmp_path, fw):
    path, _init = ide_workspace(studio, tmp_path, fw)
    tasks = path / ".vscode" / "tasks.json"  # the developer adds the build task the label names
    value = json.loads(tasks.read_bytes())
    value["tasks"].insert(0, {"label": "build firmware-v1", "type": "shell", "command": "true"})
    tasks.write_text(json.dumps(value, indent=2) + "\n")
    config_path = path / ".xverse-dx" / "config.json"
    launch = (path / ".vscode" / "launch.json").read_bytes()
    other = "sha256:" + "1" * 64
    # A killed write section: the journal and a config naming the digest the file was about to receive.
    killed = {**read_config(path), "generatedLaunchSha256": other}
    config_path.write_bytes(json.dumps(killed).encode())
    journal = {"schemaVersion": "xverse.dx-ide-journal/1.0",
               "files": {"launch.json": {"before": N.H(launch), "after": other},
                         "tasks.json": {"before": None, "after": None}}}
    journal_path = path / ".xverse-dx" / "ide-pending.json"
    journal_path.write_text(json.dumps(journal))
    journal_path.chmod(0o600)
    again = cli(studio.credential, path, "ide-init", "--build-task", "build firmware-v1", "--elf",
                "build/firmware-v1.elf", "--write", data_dir=studio.data)
    assert again.code == 0, again.value
    assert read_config(path)["generatedLaunchSha256"] == N.H(launch) and not journal_path.exists()
    # retarget --write that only recovers (a journal that nulls a digest): config.json reported as changed
    (path / ".vscode" / "launch.json").write_bytes(launch.replace(b'"name": "X-Verse DX: attach', b'"name": "Mine'))
    journal_path.write_text(json.dumps(journal))
    journal_path.chmod(0o600)
    result = cli(studio.credential, path, "retarget", "--write")
    assert result.code == 0, result.value
    assert {item["path"]: item["action"] for item in result.result["files"]}[".xverse-dx/config.json"] == \
        "config-updated"
    assert read_config(path)["generatedLaunchSha256"] is None and not journal_path.exists()


def test_r1_t9_doctor_reports_stale_key_directories(studio, tmp_path, fw, monkeypatch):
    """DX-T009 r1/r2 (errata E-28, E-30; review X9R2-04): doctor reports exactly the key directories the
    launcher-start reaper removes (shared predicate), names the ones it will not remove, ignores a directory whose
    lock a live session holds, and never takes a lock itself (read from /proc/locks)."""
    from xverse_studio_dx.provider import sandbox

    path, _init = ide_workspace(studio, tmp_path, fw)
    base = Path(studio.status()["socketBase"]) / "xverse-dx"
    base.mkdir(mode=0o700, exist_ok=True)
    made = {}
    for label in ("stale", "extra", "young", "held"):
        directory = base / ("w-" + secrets.token_hex(8))
        directory.mkdir(mode=0o700)
        (directory / "owner.lock").write_text("")
        if label != "young":
            os.utime(directory / "owner.lock", (time.time() - 60, time.time() - 60))
        else:  # review X9R4-06: young for the whole test, however long it takes (an mtime one hour ahead)
            os.utime(directory / "owner.lock", (time.time() + 3600, time.time() + 3600))
        made[label] = directory
    (made["extra"] / "notes.txt").write_text("x")
    holder = os.open(made["held"] / "owner.lock", os.O_RDWR)
    fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        report = cli(studio.credential, path, "doctor")
        detail = {check["id"]: check for check in report.result["checks"]}["socket"]
        assert detail["status"] == "warn" and "1 stale session directory" in detail["detail"], detail
        assert made["extra"].name in detail["detail"] and made["young"].name in detail["detail"], detail
        assert made["held"].name not in detail["detail"] and made["stale"].name not in detail["detail"]
        assert all(os.path.exists(directory) for directory in made.values())
        # Review X9R3-05: doctor takes no lock on any key directory's owner.lock (every flock call is recorded).
        locked = []
        real_flock = fcntl.flock

        def recording_flock(descriptor, operation):
            locked.append(os.readlink(f"/proc/self/fd/{descriptor if isinstance(descriptor, int) else descriptor.fileno()}"))
            return real_flock(descriptor, operation)

        toolchain = str(Path(shutil.which("arm-none-eabi-gdb")).resolve().parent)
        monkeypatch.setattr(fcntl, "flock", recording_flock)
        in_process = cli_in_process(studio, path, ["doctor"], toolchain=toolchain)
        monkeypatch.setattr(fcntl, "flock", real_flock)
        assert {check["id"]: check for check in in_process.result["checks"]}["socket"]["status"] == "warn"
        assert not [name for name in locked if name.endswith("/owner.lock")], locked
        # an undeterminable lock state counts as held: reported as unknown, never as stale
        monkeypatch.setattr(cli_main, "lock_held_by_anyone", lambda _path: None)
        unknown_report = cli_in_process(studio, path, ["doctor"], toolchain=toolchain)
        monkeypatch.undo()
        unknown_detail = {check["id"]: check for check in unknown_report.result["checks"]}["socket"]["detail"]
        assert "lock state is unknown" in unknown_detail and "stale session director" not in unknown_detail, unknown_detail
        ours = {directory.name for directory in made.values()}
        stale, irregular, unknown = cli_main.stale_socket_directories(str(base.parent))
        removed = sandbox.reap_stale_socket_directories(base.parent)
        assert set(stale) & ours == set(removed) & ours == {made["stale"].name}
        assert set(irregular) & ours == {made["extra"].name, made["young"].name}
    finally:
        os.close(holder)
        for directory in made.values():
            shutil.rmtree(directory, ignore_errors=True)


def test_r1_x9_04_a_concurrent_creation_of_the_state_directory_is_not_unsafe(tmp_path, monkeypatch):
    """Review X9-04: another run creating `.xverse-dx/` (or `ide/`) between this run's check and its mkdir is not
    "unsafe": creation is idempotent and the ownership/mode check decides."""
    from xverse_studio_dx.cli import workspace as cli_workspace

    root = tmp_path / "w"
    root.mkdir()
    real_mkdir = os.mkdir

    def racing_mkdir(path, mode=0o777, **kwargs):
        real_mkdir(path, 0o700)  # the concurrent run wins the race
        raise FileExistsError(17, "File exists", str(path))

    monkeypatch.setattr(cli_workspace.os, "mkdir", racing_mkdir)
    workspace = cli_workspace.Workspace(root)
    workspace.ensure_directory()
    monkeypatch.undo()
    assert stat.S_IMODE(os.stat(root / ".xverse-dx").st_mode) == 0o700 and (root / ".xverse-dx" / "ide").is_dir()
    # a directory the race leaves with a wrong mode is still refused
    other = tmp_path / "v"
    other.mkdir()

    def loose_mkdir(path, mode=0o777, **kwargs):
        real_mkdir(path, 0o755)
        raise FileExistsError(17, "File exists", str(path))

    monkeypatch.setattr(cli_workspace.os, "mkdir", loose_mkdir)
    with pytest.raises(cli_main.CliError) as refused:
        cli_workspace.Workspace(other).ensure_directory()
    assert refused.value.code == "DX_CONFIG_UNSAFE"


def test_r1_x9_05_doctor_reports_only_the_generators_own_temporaries(studio, tmp_path, fw):
    """Review X9-05: a user's file that merely contains `.tmp-` is never reported; the generator's are reported as
    possibly left over, deletable only when no xverse-dx command runs."""
    path, _init = ide_workspace(studio, tmp_path, fw)
    (path / ".vscode" / "settings.json.tmp-backup").write_text("mine")
    (path / ".vscode" / "launch.json.tmp-notours").write_text("mine")
    report = cli(studio.credential, path, "doctor")
    workspace = {check["id"]: check for check in report.result["checks"]}["workspace"]
    assert ".tmp-" not in workspace["detail"], workspace
    (path / ".xverse-dx" / "config.json.tmp-0123456789abcdef").write_text("partial")
    report = cli(studio.credential, path, "doctor")
    workspace = {check["id"]: check for check in report.result["checks"]}["workspace"]
    assert workspace["status"] == "warn" and ".xverse-dx/config.json.tmp-0123456789abcdef" in workspace["detail"]
    assert "may be left over" in workspace["detail"] and "settings.json.tmp-backup" not in workspace["detail"]



def test_r2_x9r2_05_the_relay_detects_a_credential_sent_before_the_identity_proof(studio, tmp_path, monkeypatch):
    """Review X9R2-05 (erratum E-30), negative control of the relay's violation detector: a CLI client whose identity
    verification is disabled sends its cookie on a fresh, unproved connection; the relay records exactly one
    violation for that connection (and the proved path records none)."""
    relay = Proxy(studio, tmp_path)
    try:
        client = cli_client.StudioClient(relay.credential, None)
        assert client.get("/api/v1/dx/status").status == 200  # proved path
        assert relay.violations == []
        client.close()
        broken = cli_client.StudioClient(relay.credential, None)

        def no_proof(self):  # the defect the detector exists for: a connection opened without the proof
            if self._connection is None:
                self._connection = self._open(self._identity()[0])
                self._proved = self._identity()

        monkeypatch.setattr(cli_client.StudioClient, "verify_identity", no_proof)
        assert broken.get("/api/v1/dx/status").status == 200
        broken.close()
        assert len(relay.violations) == 1, relay.diagnostics()
        violation = relay.violations[0]
        assert violation["cookie"] is True and violation["path"] == "/api/v1/dx/status"
    finally:
        relay.close()


def test_r4_x9r4_06_the_stale_age_rule_is_decided_by_the_given_clock(tmp_path):
    """Review X9R4-06 (erratum E-32): the 2 s "young" window is a pure function of the lock file's mtime and the clock
    passed in, so tests can decide it deterministically."""
    from xverse_studio_dx.cli import workspace as cli_workspace

    base = tmp_path / "xverse-dx"
    base.mkdir(mode=0o700)
    directory = base / ("w-" + "a" * 16)
    directory.mkdir(mode=0o700)
    (directory / "owner.lock").write_text("")
    stamp = 1_800_000_000.0
    os.utime(directory / "owner.lock", (stamp, stamp))
    limit = cli_workspace.STALE_MIN_AGE_SECONDS
    assert cli_workspace.stale_key_directory_shape(directory, now=stamp + limit - 0.001) is False
    assert cli_workspace.stale_key_directory_shape(directory, now=stamp + limit) is True
    assert cli_workspace.stale_key_directory_shape(directory, now=stamp - 3600) is False  # a future mtime: young



# == DX-T010 ==========================================================================================================

def test_cl26_test_against_a_launcher_without_formal_disposable_root(studio, tmp_path):
    """CL-26: exit 3 `DX_TEST_ROOT_NOT_DISPOSABLE`, a JUnit file with both cases skipped, nothing started."""
    path = tmp_path / "cl26.xml"
    before = len(studio.store.all("run"))
    result = cli(studio.credential, None, "test", "--suite", "reference-formal", "--junit", str(path),
                 data_dir=studio.data)
    assert result.code == 3 and result.error["code"] == "DX_TEST_ROOT_NOT_DISPOSABLE", result.value
    assert result.result["counts"] == {"tests": 2, "failures": 0, "errors": 0, "skipped": 2}
    assert "consumes formal claims" in result.stderr and "--formal-disposable-root" in result.stderr
    import xml.etree.ElementTree as ET
    root = ET.fromstring(path.read_bytes())
    assert [root.get(key) for key in ("tests", "failures", "errors", "skipped")] == ["2", "0", "0", "2"]
    assert [case.find("skipped").get("message") for case in root.iter("testcase")] == \
        ["NOT_RUN: DX_TEST_ROOT_NOT_DISPOSABLE"] * 2
    assert len(studio.store.all("run")) == before and studio.status()["formalDataRoot"] == "retained"


SCANNED = ("tests", "services/studio-api/src/xverse_studio_dx", "apps/studio-web/src", "scripts")
GDB_COMMAND_TEXT = "arm-none-eabi-gdb -"  # a GDB command line written as text (the CLI's printed command, assertions)


def _gdb_scan_names_gdb(node) -> bool:
    """An expression naming the GDB executable: GDB/N.GDB/gdb/gdb_path…, or the literal executable name."""
    if isinstance(node, ast.Name):
        return "gdb" in node.id.lower() and not node.id.lower().endswith("_dir")
    if isinstance(node, ast.Attribute):
        return "gdb" in node.attr.lower() and not node.attr.lower().endswith("_dir")
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value.endswith("arm-none-eabi-gdb")
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(part, ast.FormattedValue) and _gdb_scan_names_gdb(part.value) for part in node.values)
    return False


def _gdb_scan_text(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(_gdb_scan_text(part) for part in node.values)
    if isinstance(node, ast.FormattedValue):
        return "{" + ast.unparse(node.value) + "}"
    return ""


def _gdb_scan_argv_sets_timeout(elements) -> bool:
    """Structural: `*remotetimeout_args()` or the pair "-iex", "set remotetimeout …" inside the argv itself."""
    for index, element in enumerate(elements):
        if isinstance(element, ast.Starred) and "remotetimeout_args" in ast.unparse(element.value):
            return True
        if (_gdb_scan_text(element) == "-iex" and index + 1 < len(elements)
                and _gdb_scan_text(elements[index + 1]).startswith("set remotetimeout")):
            return True
    return False


def _gdb_scan_python(name: str, text: str, skip=()) -> list:
    sites = []
    tree = ast.parse(text, filename=name)
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if any(low <= line <= high for low, high in skip):
            continue
        if isinstance(node, (ast.List, ast.Tuple)) and node.elts and _gdb_scan_names_gdb(node.elts[0]):
            sites.append({"file": name, "line": line, "setsRemoteTimeout": _gdb_scan_argv_sets_timeout(node.elts)})
        elif isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute)) and node.args and (
                (node.func.id if isinstance(node.func, ast.Name) else node.func.attr)
                in ("Popen", "run", "call", "check_call", "check_output", "execvp", "execv", "spawn")) and \
                _gdb_scan_names_gdb(node.args[0]) and not isinstance(node.args[0], (ast.List, ast.Tuple)):
            sites.append({"file": name, "line": line, "setsRemoteTimeout": False})  # argv not a visible list
        elif isinstance(node, ast.JoinedStr) and (GDB_COMMAND_TEXT in _gdb_scan_text(node) or (
                any(isinstance(part, ast.FormattedValue) and _gdb_scan_names_gdb(part.value) for part in node.values)
                and any(word in _gdb_scan_text(node) for word in ("Popen(", "subprocess.", "execv", "spawn(")))):
            program = _gdb_scan_text(node)  # a program or a GDB command line built as text (not a message)
            sites.append({"file": name, "line": line, "setsRemoteTimeout": "remotetimeout_args()" in program
                          or "set remotetimeout" in program})
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and GDB_COMMAND_TEXT in node.value:
            sites.append({"file": name, "line": line, "setsRemoteTimeout": "set remotetimeout" in node.value})
    return sites


def _gdb_scan_brackets(text: str, start: int) -> str:
    depth = 0
    for index in range(start, len(text)):
        depth += {"[": 1, "]": -1}.get(text[index], 0)
        if depth == 0:
            return text[start:index + 1]
    return text[start:]


def _gdb_scan_script(name: str, text: str) -> list:
    sites = []
    for match in re.finditer(r"\b(?:spawn|spawnSync|execFile|execFileSync)\(\s*([^,()]*)\s*,\s*\[", text):
        if "gdb" not in match.group(1).lower():
            continue
        argv = _gdb_scan_brackets(text, match.end() - 1)
        pair = re.search(r'"-iex"\s*,\s*[`"]set remotetimeout', argv)
        sites.append({"file": name, "line": text.count("\n", 0, match.start()) + 1, "setsRemoteTimeout": bool(pair)})
    # E-36 (5), review X10R2-09: a launch whose argument list is not a literal array cannot be shown to set the timeout
    for match in re.finditer(r"\b(?:spawn|spawnSync|execFile|execFileSync)\(\s*([^,()\[\]]*?)\s*,\s*([^\[\s,()][^,()]*)", text):
        if "gdb" in match.group(1).lower() and not match.group(1).lower().endswith("dir"):
            sites.append({"file": name, "line": text.count("\n", 0, match.start()) + 1, "setsRemoteTimeout": False})
    for match in re.finditer(r'"debuggerArgs"\s*:\s*\[', text):
        argv = json.loads(_gdb_scan_brackets(text, match.end() - 1))
        pairs = list(zip(argv, argv[1:]))
        sites.append({"file": name, "line": text.count("\n", 0, match.start()) + 1,
                      "setsRemoteTimeout": any(a == "-iex" and b.startswith("set remotetimeout") for a, b in pairs)})
    return sites


GDB_SHELL_WORD = re.compile(r"(?<![\w./-])(?:arm-none-eabi-gdb|\$\{?GDB\}?|\"\$\{?GDB\}?\")(?=[\s\"';|&)]|$)")


def _gdb_scan_shell(name: str, text: str) -> list:
    """E-36 (5), review X10R2-09: shell scripts. Backslash continuations are joined; a comment-only line is skipped; a
    line whose command word is the GDB executable must carry the `-iex "set remotetimeout"` pair in the same command."""
    sites, pending, start = [], "", 0
    for number, line in enumerate(text.splitlines(), 1):
        if not pending:
            start = number
        pending += line.rstrip("\\") + " "
        if line.endswith("\\"):
            continue
        command, pending = pending, ""
        if command.lstrip().startswith("#"):
            continue
        if GDB_SHELL_WORD.search(command.split(" #", 1)[0]):
            sites.append({"file": name, "line": start, "setsRemoteTimeout": bool(re.search(
                r"-iex\s+[\"']?set remotetimeout", command))})
    return sites


GDB_MENTION_ONLY = {  # tracked non-code files that mention GDB without launching it (reviewed; a new mention must be added here)
    "services/studio-api/src/xverse_studio_dx/schemas/cli-output.schema.json": "describes the `debug` output field gdbCommand",
    "services/studio-api/src/xverse_studio_dx/schemas/debug-readiness.schema.json": "describes the readiness fields; no launch",
}


def _gdb_scan_own_range(text: str) -> list:
    """The scanner's own functions in this file (excluded by line range, review X10-05)."""
    tree = ast.parse(text)
    own = [(node.lineno, node.end_lineno) for node in tree.body if isinstance(node, ast.FunctionDef)
           and (node.name.startswith("_gdb_scan") or node.name in ("gdb_launch_sites", "gdb_unscanned_mentions",
                                                                      "test_gdb_launch_sites_all_set_remotetimeout"))]
    return own + [(node.lineno, node.end_lineno) for node in tree.body if isinstance(node, ast.Assign)
                  and any(isinstance(target, ast.Name) and target.id in ("SCANNED", "GDB_COMMAND_TEXT", "GDB_SHELL_WORD",
                                                                    "GDB_MENTION_ONLY")
                          for target in node.targets)]


def gdb_launch_sites(root: Path):
    """Every GDB launch site in the tracked files under `root` and whether its argv sets remotetimeout (E-35 (6))."""
    files = subprocess.run(["git", "-C", str(root), "ls-files", *SCANNED], capture_output=True, text=True,
                           check=True).stdout.split()
    sites = []
    for name in files:
        text = (root / name).read_text(errors="replace")
        if "gdb" not in text.lower():
            continue
        if name.endswith(".py"):
            skip = _gdb_scan_own_range(text) if name == "tests/contract/test_dx_cli.py" else ()
            sites += _gdb_scan_python(name, text, skip)
        elif name.endswith((".ts", ".tsx", ".js", ".mjs", ".cjs")):
            sites += _gdb_scan_script(name, text)
        elif name.endswith((".sh", ".bash")):
            sites += _gdb_scan_shell(name, text)
        elif name.endswith((".json", ".template")):
            sites += _gdb_scan_script(name, text)  # `debuggerArgs` of a launch template
    return sites


def gdb_unscanned_mentions(root: Path) -> list:
    """E-36 (5): tracked files of the scanned directories that mention GDB, are not source files of a scanner above and
    hold no recognised launch site (the reviewed `GDB_MENTION_ONLY` files)."""
    files = subprocess.run(["git", "-C", str(root), "ls-files", *SCANNED], capture_output=True, text=True,
                           check=True).stdout.split()
    found = []
    for name in files:
        if name.endswith((".py", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".sh", ".bash")):
            continue
        text = (root / name).read_text(errors="replace")
        if "gdb" in text.lower() and not _gdb_scan_script(name, text):
            found.append(name)
    return sorted(found)


def test_gdb_launch_sites_all_set_remotetimeout():
    """DX-T010 (E-33 (4), X9R5-01; E-35 (6), X10-05): every GDB launch in the repository - product forms and every test
    launch - sets `remotetimeout` inside its argv. AST for Python (multi-line argv lists, f-string programs, process
    calls), bracket matching for TypeScript, the template's debuggerArgs parsed as JSON; the scanner excludes only its
    own functions by line range. The known sites must be found, and synthetic launches without the setting (multi-line,
    behind a marker comment, through a lower-case variable) must be caught, so neither scan can pass vacuously."""
    sites = gdb_launch_sites(REPO)
    missing = [f"{site['file']}:{site['line']}" for site in sites if not site["setsRemoteTimeout"]]
    assert missing == [], missing
    found = {site["file"] for site in sites}
    assert {"tests/dx_native.py", "tests/contract/test_dx_cli.py", "tests/integration/test_dx_session_native.py",
            "tests/e2e/developer-session.spec.ts", "services/studio-api/src/xverse_studio_dx/cli/main.py"} <= found, found
    template = _gdb_scan_script("ide.py", ide_module.LAUNCH_TEMPLATE)
    assert template and all(site["setsRemoteTimeout"] for site in template), template
    assert len(sites) >= 7, sites
    synthetic = ("argv = [\n    N.GDB,\n    '--interpreter=mi2',\n]\n"
                 "subprocess.Popen([GDB, '-nx'])  # gdb-scan-pattern\n"
                 "gdb = shutil.which('arm-none-eabi-gdb')\nsubprocess.Popen(gdb)\n"
                 "ok = [GDB, '-iex', 'set remotetimeout 30', '-nx']\n")
    flagged = sorted(_gdb_scan_python("synthetic.py", synthetic), key=lambda site: site["line"])
    assert [(site["line"], site["setsRemoteTimeout"]) for site in flagged] == [(1, False), (5, False), (7, False),
                                                                             (8, True)], flagged
    script = 'spawn(\n  "arm-none-eabi-gdb",\n  ["--interpreter=mi2", elf],\n);'
    assert [site["setsRemoteTimeout"] for site in _gdb_scan_script("synthetic.ts", script)] == [False]
    # E-36 (5), review X10R2-09: the other file types and a non-literal argument list
    assert [site["setsRemoteTimeout"] for site in _gdb_scan_script("synthetic.ts", "spawn(gdb, args);")] == [False]
    assert [site["setsRemoteTimeout"] for site in _gdb_scan_script("synthetic.ts", "const ok = spawn(gdb, [\"-iex\", "
                                                                   "\"set remotetimeout 30\", elf]);")] == [True]
    shell = ("#!/bin/bash\n# arm-none-eabi-gdb is only described here\narm-none-eabi-gdb -nx \\\n"
             "  -iex 'set remotetimeout 30' prog\n\"$GDB\" -nx prog\nexec arm-none-eabi-gdb -batch\n")
    assert [(site["line"], site["setsRemoteTimeout"]) for site in _gdb_scan_shell("synthetic.sh", shell)] == [
        (3, True), (5, False), (6, False)]
    template = '{"debuggerArgs": ["-nx"], "other": 1}'
    assert [site["setsRemoteTimeout"] for site in _gdb_scan_script("synthetic.template", template)] == [False]
    # every other tracked file that mentions GDB is a reviewed mention-only file; a new one fails here
    assert gdb_unscanned_mentions(REPO) == sorted(GDB_MENTION_ONLY), gdb_unscanned_mentions(REPO)


# == DX-T011 (erratum E-36), review X10R2-08: leaks are reported, not removed silently ==================================

INNER_LEAK_MODULE = """
import os
from pathlib import Path
import pytest
import dx_native
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401

dx_native.fallback_runtime = lambda: Path(os.environ["INNER_FALLBACK"])  # the fallback base, redirected for this check


@pytest.fixture(scope="module", autouse=True)
def module_leak(dx_isolated_runtime):
    yield
    if os.environ.get("INNER_MODE") == "module":  # a module-scoped launcher that leaves its key directory
        (dx_isolated_runtime / "xverse-dx" / "w-module-leak").mkdir(parents=True)


def test_inner():
    if os.environ.get("INNER_MODE") == "fallback":  # a test using the /tmp fallback base that leaves a key directory
        (Path(os.environ["INNER_FALLBACK"]) / "xverse-dx" / "w-fallback-leak").mkdir(parents=True)
    if os.environ.get("INNER_MODE") == "runtime":
        (Path(os.environ["XDG_RUNTIME_DIR"]) / "xverse-dx" / "w-runtime-leak").mkdir(parents=True)
"""


@pytest.mark.parametrize("mode, report", [("none", None), ("module", "module teardown: stale runtime key directories"),
                                          ("fallback", "this test left runtime key directories behind"),
                                          ("runtime", "this test left runtime key directories behind")])
def test_x10r2_08_key_directory_leaks_are_reported_not_removed_silently(tmp_path, mode, report):
    """E-36 (4): a leak at module scope fails the module naming it (it used to be removed silently); a leak under the
    test runtime base or under the `/tmp/xverse-dx-<euid>` fallback base fails the test that caused it."""
    (tmp_path / "test_inner.py").write_text(INNER_LEAK_MODULE)
    base, fallback = tmp_path / "base", tmp_path / "fallback"
    environment = {**os.environ, "DX_TEST_RUNTIME_BASE": str(base), "INNER_FALLBACK": str(fallback), "INNER_MODE": mode,
                   "PYTHONPATH": str(Path(N.__file__).parent), "PYTHONDONTWRITEBYTECODE": "1"}
    environment.pop("XDG_RUNTIME_DIR", None)
    completed = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "--rootdir", str(tmp_path),
                                str(tmp_path / "test_inner.py")], capture_output=True, text=True, timeout=120,
                               env=environment, cwd=tmp_path)
    if report is None:
        assert completed.returncode == 0, completed.stdout
        return
    assert completed.returncode != 0 and report in completed.stdout, completed.stdout
    assert f"w-{mode}-leak" in completed.stdout
    assert not list(base.rglob("w-*")), "the leaked directory is removed after it is reported"


def test_x10r2_08_the_fallback_base_is_the_products_published_base():
    assert N.fallback_runtime() == Path(f"/tmp/xverse-dx-{os.geteuid()}")


# == DX-T011 (erratum E-36): the release guide is checked against the code ==========================================

GUIDE = REPO / "docs/implementation/VIRTUAL_SILICON_DX_GUIDE.md"
GUIDE_TOPICS = ("Data roots and why", "Operator setup", "xverse-studio-dx` versus `xverse-studio", "local client delta",
                "Where the credential is, and logout", "Browser sign-in", "Absolute paths in `.vscode` files",
                "Per-launch runtime roots, pruning and disk checks", "Stranded runs and their remedy",
                "the disposable root and the formal fence", "after HDK upgrades or root moves", "Maintenance and rollback",
                "Rollback to plain `xverse-studio`", "Remove the developer lane and its roots",
                "The CLI-session residual", "Backing out the DX branches", "Limitations")
GUIDE_EXTERNAL_OPTIONS = {"--version", "--install-extension", "--unshare-user", "--unshare-net", "--ro-bind", "--frozen"}


def _parser_options(parser) -> set:
    found = set()
    for action in parser._actions:
        found.update(option for option in action.option_strings if option.startswith("--"))
        for child in getattr(action, "choices", None).values() if isinstance(getattr(action, "choices", None), dict) else ():
            found |= _parser_options(child)
    return found


def test_guide_names_only_options_commands_and_codes_that_exist():
    """E-36 (9): every `--option` in the guide is an option of `xverse-dx` (any command), `xverse-studio-dx`, `xverse-studio`
    or the HDK builder, or one of a short list of other tools' flags; every `xverse-dx <command>` is a command; every
    DX/RTL code is in the contract's code table; the guide contains every required topic and no private path, user name,
    address or secret."""
    from xverse_studio_dx import launcher
    text = GUIDE.read_text()
    known = _parser_options(cli_main.build_parser()) | set(launcher.DX_OPTIONS) | set(launcher.STUDIO_OPTIONS)
    builder = (Path(N.env_path("DX_PLATFORM_CONTRACTS")).parents[2]
               / "examples/rtl-cosim/virtual-hdk/m55-apb3/build_hdk.py").read_text()
    known |= set(re.findall(r'add_argument\("(--[a-z-]+)"', builder))
    named = set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", text))
    assert named - known - GUIDE_EXTERNAL_OPTIONS == set(), sorted(named - known - GUIDE_EXTERNAL_OPTIONS)
    commands = set(cli_main.build_parser()._subparsers._group_actions[0].choices)
    used = set(re.findall(r"xverse-dx ([a-z][a-z-]*)", text.replace("xverse-dx formal regression", "")))  # the project name is not a command
    assert used <= commands, sorted(used - commands)
    assert {"doctor", "ide-init", "retarget", "debug", "run", "stop", "studio", "test", "maintenance"} <= used
    root = N.env_path("DX_PLATFORM_CONTRACTS").parent
    rows = _contract_table((root / "contracts/cli.md").read_text())
    listed = set().union(*rows.values())
    codes = set(re.findall(r"\b((?:DX|RTL)_[A-Z0-9]+(?:_[A-Z0-9]+)+)\b", text))
    assert codes - listed == set(), sorted(codes - listed)
    for topic in GUIDE_TOPICS:
        assert topic in text, topic
    for pattern in (r"/home/", r"/media/", r"/Users/", r"/run/user/\d", r"jefferson", r"[\w.-]+@[\w-]+\.[a-z]{2,}",
                    r"\b10\.\d+\.\d+\.\d+\b", r"\b192\.168\.", r"\b172\.(1[6-9]|2\d|3[01])\.", r"BEGIN [A-Z ]*PRIVATE KEY",
                    r"sessionCookie\"\s*:\s*\"[A-Za-z0-9_-]{20,}"):
        assert re.search(pattern, text) is None, pattern
