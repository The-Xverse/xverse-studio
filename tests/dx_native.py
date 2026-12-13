"""Shared native harness of the DX-T006 tests (no test case lives here).

Deviation DX-T006-D1 (recorded in the evidence README and platform sources.md E-9): the allowlist names
only test files; this support module keeps one launcher/HTTP/GDB harness instead of seven copies. All
stimuli are HTTP requests to a real `xverse-studio-dx` launcher subprocess (with `--dx-*` and
`--local-client`), launcher signals, and GDB over the published Unix socket; no CLI is used.
"""

from __future__ import annotations

import fcntl
import hashlib
import http.client
import itertools
import json
import os
from pathlib import Path
import random
import re
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time

import psutil
import pytest

BIN = Path(sys.executable).parent
PROVIDER_ID = "renode.verilator.dev"
HDK_ID = "m55-apb3-reference-hdk"


def _hdk_version():
    """E-33 (3): the version of the HDK under test (`$DX_HDK/hdk-manifest.json`), not a literal; None when the test
    environment is not sourced (the tests that need `DX_HDK` then fail naming it, `env_path`)."""
    root = os.environ.get("DX_HDK")
    if not root:
        return None
    try:
        return json.loads((Path(root) / "hdk-manifest.json").read_bytes())["version"]
    except (OSError, ValueError, KeyError):
        return None


HDK_VERSION = _hdk_version()
RUN = {"kind": "run", "irqConnected": True, "virtualDurationNs": 110000000, "wallTimeoutSeconds": 30}
GOOD = {"verdictWord": 0x600D600D, "irqCount": 1, "mailboxResult": 0x23456789, "stage": 8}
NO_IRQ = {"verdictWord": 0xBAD00008, "irqCount": 0, "mailboxResult": 1, "stage": 6}
FIRMWARE_TARGETS = ("firmware-v1", "firmware-v2", "firmware-probe", "firmware-probe-live-irq", "firmware-probe-delay")
GDB = "arm-none-eabi-gdb"
REGIONS = ("set mem inaccessible-by-default on", "mem 0x00000000 0x00010000 rw", "mem 0x20000000 0x20010000 rw")
LAUNCHED: list["Launcher"] = []


# -- isolated runtime directory (DX-T010 r1, erratum E-35 (5), review X10-10) ---------------------------------------
# DX tests never use the operator's XDG_RUNTIME_DIR. Each DX test module gets its own 0700 runtime directory below
# $DX_TEST_RUNTIME_BASE (on the build volume, short enough for the 107-byte socket limit); module-scoped launchers share
# it with the tests that use them. Each test fails if it leaves a stale runtime key directory behind.
RUNTIME_BASE = "DX_TEST_RUNTIME_BASE"


def runtime_key_dirs(runtime: Path) -> list:
    root = Path(runtime) / "xverse-dx"
    return sorted(path for path in root.iterdir() if path.name.startswith("w-")) if root.is_dir() else []


def runtime_key_dir_stale(key: Path) -> bool:
    """A key directory nobody owns: its owner.lock is free (or missing)."""
    try:
        descriptor = os.open(Path(key) / "owner.lock", os.O_RDONLY)
    except OSError:
        return True
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False
    finally:
        os.close(descriptor)


def fallback_runtime() -> Path:
    """The socket base the product publishes when `XDG_RUNTIME_DIR` is unusable (`/tmp/xverse-dx-<euid>`); the three tests
    that unset the variable use it (E-36 (4), review X10R2-08)."""
    return Path(f"/tmp/xverse-dx-{os.geteuid()}")


def stale_key_dirs(*runtimes) -> list:
    return [key for runtime in runtimes for key in runtime_key_dirs(runtime) if runtime_key_dir_stale(key)]


def remove_key_dirs(keys) -> list:
    """Remove stale key directories and return their descriptions (`<base name>/<key>`): a leak is reported, never
    silently removed (E-36 (4))."""
    described = []
    for key in keys:
        described.append(f"{Path(key).parent.parent.name}/{Path(key).name}")
        shutil.rmtree(key, ignore_errors=True)
    return described


@pytest.fixture(scope="module", autouse=True)
def dx_isolated_runtime():
    value = os.environ.get(RUNTIME_BASE)
    if not value:
        pytest.fail(f"test environment variable {RUNTIME_BASE} is not set (source the DX test environment file)")
    base = Path(value)
    base.mkdir(mode=0o700, exist_ok=True)
    while True:
        runtime = base / secrets.token_hex(3)
        try:
            runtime.mkdir(mode=0o700)
            break
        except FileExistsError:
            continue
    os.chmod(runtime, 0o700)
    previous = os.environ.get("XDG_RUNTIME_DIR")
    os.environ["XDG_RUNTIME_DIR"] = str(runtime)
    try:
        yield runtime
    finally:
        if previous is None:
            os.environ.pop("XDG_RUNTIME_DIR", None)
        else:
            os.environ["XDG_RUNTIME_DIR"] = previous
        # E-36 (4), review X10R2-08: whatever key directories are left when the module ends are reported (the module
        # fails naming them), then removed so the next module starts clean.
        leaked = remove_key_dirs(stale_key_dirs(runtime))
        shutil.rmtree(runtime, ignore_errors=True)
        if leaked:
            pytest.fail("module teardown: stale runtime key directories were left behind: " + ", ".join(leaked))


@pytest.fixture(autouse=True)
def dx_no_leftover_key_dirs(dx_isolated_runtime):
    bases = (dx_isolated_runtime, fallback_runtime())  # E-36 (4): the `/tmp/xverse-dx-<euid>` fallback base too
    before = {key for base in bases for key in runtime_key_dirs(base)}
    yield
    left = [key for base in bases for key in runtime_key_dirs(base) if key not in before and runtime_key_dir_stale(key)]
    named = remove_key_dirs(left)
    if named:
        pytest.fail("this test left runtime key directories behind: " + ", ".join(named))


def env_path(name):
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"test environment variable {name} is not set (source the DX test environment file)")
    return Path(value)


def H(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def qualified_reference_firmware() -> bytes:
    """Check the qualified full ELF and the executable load shared with the historical fixture."""
    bundle = env_path("RTL_BUNDLE")
    manifest_bytes = (bundle / "bundle-manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    trust = json.loads(env_path("RTL_TRUST_CANDIDATE").read_bytes())
    manifest_digest = H(manifest_bytes)
    build, = (build for build in trust["builds"] if build["bundleManifestDigest"] == manifest_digest)
    member, = (file for file in manifest["files"] if file["path"] == "firmware.elf")
    elf = (bundle / "firmware.elf").read_bytes()
    assert build["sourceRevision"] == manifest["sourceRevision"]
    assert member["role"] == "firmware" and member["sizeBytes"] == len(elf)
    assert H(elf) == member["sha256"] == build["firmwareDigest"]

    assert elf[:7] == b"\x7fELF\x01\x01\x01"
    entry, header_offset = struct.unpack_from("<II", elf, 24)
    header_size, header_count = struct.unpack_from("<HH", elf, 42)
    assert entry == 0x5D and header_size == 32
    headers = elf[header_offset:header_offset + header_size * header_count]
    assert len(headers) == header_size * header_count
    load, = (header for header in struct.iter_unpack("<8I", headers) if header[0] == 1)
    _, offset, virtual, physical, file_size, memory_size, flags, alignment = load
    assert (virtual, physical, file_size, memory_size, flags, alignment) == (0, 0, 632, 632, 5, 4096)
    assert H(elf[offset:offset + file_size]) == "sha256:820e0b1f0924d23892425c69f77162fa227d71704035259b76a32e21a1cafc2f"
    return elf


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def workspace_key():
    return "w-" + secrets.token_hex(8)


def debug_session(key, *, lease=600, attach=120, mmio="refuse", irq=True):
    return {"kind": "debug", "irqConnected": irq, "workspaceKey": key, "attachTimeoutSeconds": attach,
            "leaseSeconds": lease, "mmioDebuggerReads": mmio}


def write_policy(path: Path, **sections) -> Path:
    manifest = (env_path("DX_HDK") / "hdk-manifest.json").read_bytes()
    bwrap = env_path("DX_BWRAP")
    value = {"schemaVersion": "xverse.dx-policy/1.0", "policyId": "dx.test-host", "principalUid": os.geteuid(),
             "allowedHdks": [{"hdkId": HDK_ID, "version": HDK_VERSION, "manifestDigest": H(manifest)}],
             "firmware": {"maxElfBytes": 4194304, "maxAdmittedFirmware": 256, "maxStoreBytes": 1073741824},
             "run": {"enabled": True, "maxVirtualDurationNs": 1000000000, "maxWallTimeoutSeconds": 120},
             "debug": {"enabled": True, "maxLeaseSeconds": 3540, "maxAttachTimeoutSeconds": 120,
                       "allowMmioDebuggerReads": True},
             "sandbox": {"bwrapPath": str(bwrap), "bwrapSha256": H(bwrap.read_bytes())},
             "runtimeRoots": {"keep": 16}}
    value.update(sections)
    path.write_text(json.dumps(value))
    return path


def firmware() -> dict[str, Path]:
    """The five sample ELFs, built once per sample-source digest in `$TMPDIR` (no project command)."""
    sample = env_path("DX_SAMPLE_WORKSPACE")
    digest = hashlib.sha256()
    for path in sorted(sample.rglob("*")):
        if path.is_file() and "build" not in path.relative_to(sample).parts:
            digest.update(str(path.relative_to(sample)).encode() + b"\0" + path.read_bytes())
    for path in sorted((sample.parent / "include").rglob("*")):
        if path.is_file():
            digest.update(path.read_bytes())
    build = Path(os.environ.get("TMPDIR", "/tmp")) / ("dx-t006-firmware-" + digest.hexdigest()[:16])
    outputs = {name: build / f"{name}.elf" for name in FIRMWARE_TARGETS}
    if not all(path.exists() for path in outputs.values()):
        shutil.rmtree(build, ignore_errors=True)
        subprocess.run(["cmake", "-S", str(sample), "-B", str(build)], check=True, capture_output=True, timeout=300)
        subprocess.run(["cmake", "--build", str(build), "--target", *FIRMWARE_TARGETS], check=True,
                       capture_output=True, timeout=600)
    return outputs


def reap_survivors():
    """Kill every launcher a test left running, with its descendants; return how many survived."""
    survivors = 0
    for launched in list(LAUNCHED):
        launched.kill_tree()
        if launched.survived:
            survivors += 1
    LAUNCHED.clear()
    return survivors


class Launcher:
    """A real `xverse-studio-dx` subprocess with the dev lane and a private local client credential."""

    def __init__(self, base: Path, *, data: Path | None = None, policy: Path | None = None, extra=(),
                 env=None, dev=True, local_client=True, stdin=None, stdout=None, stderr=None):
        self.base = Path(base)
        self.base.mkdir(parents=True, exist_ok=True)
        self.data = data or self.base / "data"
        self.port = free_port()
        self.credential = self.base / "cred"
        self.credential.mkdir(mode=0o700, exist_ok=True)
        self.policy = policy or write_policy(self.base / "policy.json")
        argv = [str(BIN / "xverse-studio-dx"), "--data-dir", str(self.data), "--port", str(self.port)]
        if dev:
            argv += ["--dx-renode-root", str(env_path("RENODE_ROOT")), "--dx-hdk", str(env_path("DX_HDK")),
                     "--dx-hdk-trust", str(env_path("DX_HDK_TRUST")), "--dx-policy", str(self.policy)]
        if local_client:
            argv += ["--local-client", "--local-client-dir", str(self.credential)]
        argv += list(extra)
        environment = {**os.environ, "PYTHONUNBUFFERED": "1"}
        environment.update(env or {})
        environment = {key: value for key, value in environment.items() if value is not None}
        self.argv = argv
        self.process = subprocess.Popen(argv, stdin=stdin if stdin is not None else subprocess.DEVNULL,
                                        stdout=stdout if stdout is not None else subprocess.PIPE,
                                        stderr=stderr if stderr is not None else subprocess.PIPE, env=environment)
        self.survived = False
        self.cookie = self.csrf = None
        LAUNCHED.append(self)

    # -- lifecycle ------------------------------------------------------------------------------

    def wait_up(self, timeout=60):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.process.poll() is not None:
                _out, err = self.process.communicate()
                raise AssertionError("launcher exited: " + (err or b"").decode(errors="replace")[-2000:])
            path = self.credential / "local-client.json"
            if path.exists():
                try:
                    value = json.loads(path.read_bytes())
                    self.cookie, self.csrf = value["sessionCookie"], value["csrfToken"]
                    if self.get("/api/v1/session")[0] == 200:
                        return self
                except (OSError, ValueError, KeyError):
                    pass
            time.sleep(0.05)
        raise AssertionError("launcher did not serve")

    def descendants(self):
        try:
            return psutil.Process(self.process.pid).children(recursive=True)
        except psutil.Error:
            return []

    def send(self, sig):
        self.process.send_signal(sig)

    def wait_exit(self, timeout=30):
        try:
            out, err = self.process.communicate(timeout=timeout)
        except ValueError:
            self.process.wait(timeout=timeout)
            out = err = b""
        return self.process.returncode, out or b"", err or b""

    def stop(self, sig=signal.SIGTERM, timeout=30):
        if self.process.poll() is None:
            self.process.send_signal(sig)
        return self.wait_exit(timeout)

    def kill_tree(self):
        if self.process.poll() is None:
            self.survived = True
            tree = self.descendants()
            self.process.kill()
            self.process.wait(timeout=10)
            for child in tree:
                try:
                    child.kill()
                except psutil.Error:
                    pass

    # -- HTTP -----------------------------------------------------------------------------------

    def request(self, method, path, body=None, headers=None, timeout=15):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            base = {"Host": f"127.0.0.1:{self.port}", "Origin": f"http://127.0.0.1:{self.port}"}
            if self.cookie:
                base["Cookie"] = "studio_session=" + self.cookie
            if self.csrf and method != "GET":
                base["X-CSRF-Token"] = self.csrf
            if body is not None:
                base["Content-Type"] = "application/json"
            connection.request(method, path, body=None if body is None else json.dumps(body),
                               headers={**base, **(headers or {})})
            response = connection.getresponse()
            data = response.read()
            try:
                value = json.loads(data) if data else None
            except ValueError:
                value = data
            return response.status, value
        finally:
            connection.close()

    def get(self, path):
        return self.request("GET", path)

    def status(self):
        code, value = self.get("/api/v1/dx/status")
        assert code == 200, value
        return value

    # -- developer flow (HTTP only) ---------------------------------------------------------------

    def admit(self, data: bytes) -> dict:
        name = self.data / "dx/inbox" / (hashlib.sha256(data).hexdigest() + ".elf")
        descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        code, value = self.request("POST", "/api/v1/dx/firmware-admissions",
                                   {"sha256": H(data), "sizeBytes": len(data), "hdkId": HDK_ID,
                                    "hdkVersion": HDK_VERSION,
                                    "source": {"commit": None, "dirty": None, "dirtyDiffDigest": None}},
                                   {"Idempotency-Key": "adm-" + secrets.token_hex(8)})
        assert code in (200, 201), value
        return value

    def project(self, name=None, irq=True) -> dict:
        code, value = self.request("POST", "/api/v1/dx/projects",
                                   {"name": name or "dx-" + secrets.token_hex(4), "irqConnected": irq})
        assert code in (200, 201), value
        return value

    def inputs(self, project, firmware_id, session) -> dict:
        code, value = self.request("PUT", f"/api/v1/dx/projects/{project['projectId']}/inputs",
                                   {"firmwareAdmissionId": firmware_id, "session": session},
                                   {"If-Match": f'"{project["revision"]}"'})
        assert code == 200, value
        return value

    def preflight(self, project) -> dict:
        code, value = self.request("POST", f"/api/v1/projects/{project['projectId']}/preflights",
                                   {"revision": project["revision"], "providerId": PROVIDER_ID})
        assert code == 200, value
        return value

    def start(self, project) -> str:
        ready = self.preflight(project)
        assert ready["status"] == "ready", ready["diagnostics"]
        code, value = self.request("POST", "/api/v1/runs", {"snapshotId": ready["snapshotId"],
                                                           "preflightId": ready["preflightId"]},
                                   {"Idempotency-Key": "run-" + secrets.token_hex(8)})
        assert code == 202, value
        return value["runId"]

    def session(self, firmware_bytes: bytes, session: dict, *, project=None, irq=True):
        """Admit, set inputs and start; returns (runId, project)."""
        record = self.admit(firmware_bytes)
        project = project or self.project(irq=session.get("irqConnected", irq))
        project = self.inputs(project, record["admissionId"], session)
        return self.start(project), project

    def run(self, run_id) -> dict:
        code, value = self.get(f"/api/v1/runs/{run_id}")
        assert code == 200, value
        return value

    def projection(self, run_id) -> dict:
        code, value = self.get(f"/api/v1/dx/runs/{run_id}/session")
        assert code == 200, value
        return value

    def wait(self, run_id, predicate, timeout=60, interval=0.05):
        end = time.monotonic() + timeout
        value = None
        while time.monotonic() < end:
            value = self.projection(run_id)
            if predicate(value):
                return value
            time.sleep(interval)
        raise AssertionError(f"condition not reached: {json.dumps(value)[:2000]}")

    def wait_ready(self, run_id, timeout=60):
        return self.wait(run_id, lambda value: value["readiness"]["status"] == "ready"
                         or value["state"] in ("stopped", "failed"), timeout)

    def wait_terminal(self, run_id, timeout=120):
        return self.wait(run_id, lambda value: value["state"] in ("stopped", "failed")
                         and value["cleanup"] not in ("in-progress", "not_started"), timeout, 0.1)

    def command(self, run_id, kind="stop"):
        for _attempt in range(20):
            run = self.run(run_id)
            code, value = self.request("POST", f"/api/v1/runs/{run_id}/commands",
                                       {"kind": kind, "expectedStateVersion": run["stateVersion"]},
                                       {"Idempotency-Key": kind + "-" + secrets.token_hex(8)})
            if code == 202:
                return value
            if not (code == 409 and isinstance(value, dict) and value.get("code") == "STATE_CONFLICT"):
                raise AssertionError(value)
            time.sleep(0.05)
        raise AssertionError("command not accepted")


# -- process accounting ------------------------------------------------------------------------------

def sandbox_processes(launcher: Launcher):
    """(bwrap outer, bwrap init, renode) descendants of the launcher, by executable name."""
    names = []
    for child in launcher.descendants():
        try:
            names.append((child.pid, child.name(), child.ppid()))
        except psutil.Error:
            continue
    return names


def renode_alive_under(pids) -> bool:
    for pid in pids:
        try:
            if psutil.Process(pid).status() != psutil.STATUS_ZOMBIE:
                return True
        except psutil.Error:
            continue
    return False


def wait_gone(pids, timeout=5.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not renode_alive_under(pids):
            return True
        time.sleep(0.02)
    return not renode_alive_under(pids)


# -- GDB ---------------------------------------------------------------------------------------------

# DX-T009 r4 (erratum E-32, review X9R4-01): GDB's remotetimeout in every DX-controlled GDB launch. The forwarder is a
# transparent relay; a stub stall shorter than this makes GDB wait instead of retransmitting. DX-T010 (E-33 (4),
# review X9R5-01): every test GDB launch uses `remotetimeout_args()`; `test_gdb_launch_sites_all_set_remotetimeout`
# scans the repository for launch sites without it.
GDB_REMOTE_TIMEOUT_SECONDS = 30


def remotetimeout_args() -> list:
    """`-iex "set remotetimeout N"` (before any connect); `DX_GDB_REMOTE_TIMEOUT` overrides N for predecessor checks."""
    return ["-iex", f"set remotetimeout {os.environ.get('DX_GDB_REMOTE_TIMEOUT', GDB_REMOTE_TIMEOUT_SECONDS)}"]


def gdb_batch(socket_path, elf: Path, commands, *, regions=True, timeout=120, connect=True):
    argv = [GDB, *remotetimeout_args(), "-nx", "--batch", "-ex", "set pagination off", "-ex", "set confirm off"]
    if regions:
        for command in REGIONS:
            argv += ["-ex", command]
    if connect:
        argv += ["-ex", f"target extended-remote {socket_path}"]
    for command in commands:
        argv += ["-ex", command]
    argv.append(str(elf))
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)



class GdbMi:
    """A live GDB/MI session (`--interpreter=mi2 -nx`) over the published Unix socket.

    Output lines are read by a background thread into a queue, so every wait is bounded by its timeout.
    """

    def __init__(self, elf: Path):
        import queue
        import threading

        # Review X9-01 diagnostics: with DX_GDB_REMOTELOG_DIR set, GDB logs every RSP packet it sends/receives.
        trace = []
        if os.environ.get("DX_GDB_REMOTELOG_DIR"):
            log = Path(os.environ["DX_GDB_REMOTELOG_DIR"]) / f"gdb-{time.time_ns()}.remote"
            log.parent.mkdir(parents=True, exist_ok=True)
            trace = ["-iex", f"set remotelogfile {log}"]
        self.latency = os.environ.get("DX_GDB_LATENCY_LOG")  # optional: per-command wall time (E-32 measurement)
        self.process = subprocess.Popen([GDB, *remotetimeout_args(), *trace, "--interpreter=mi2", "-nx", str(elf)], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        self.lines = queue.Queue()
        self.transcript = []
        threading.Thread(target=self._pump, daemon=True).start()
        self.token = 100
        self.pending_stop = None
        self.read_until_prompt(30)

    def _pump(self):
        for line in self.process.stdout:
            self.lines.put(line.rstrip("\n"))
        self.lines.put(None)

    def _next(self, end):
        import queue

        remaining = end - time.monotonic()
        if remaining <= 0:
            return False
        try:
            line = self.lines.get(timeout=remaining)
        except queue.Empty:
            return False
        if line is not None and len(self.transcript) < 20000:
            self.transcript.append(line)
        return line

    def read_until_prompt(self, timeout):
        lines = []
        end = time.monotonic() + timeout
        while True:
            line = self._next(end)
            if not line:
                break
            lines.append(line)
            if line.startswith("(gdb)"):
                break
        return lines

    def command(self, text, timeout=60):
        if text.startswith(("-exec-", "-interpreter-exec")):
            self.pending_stop = None  # a new execution request: earlier stops are consumed
        self.token += 1
        token = str(self.token)
        self.process.stdin.write(token + text + "\n")
        self.process.stdin.flush()
        lines = []
        started = time.monotonic()
        end = started + timeout
        result = None
        while True:
            line = self._next(end)
            if not line:
                break
            lines.append(line)
            if line.startswith("*stopped"):
                self.pending_stop = line  # an asynchronous stop that arrived before the prompt
            if line.startswith(token + "^"):
                result = line
            if result is not None and line.startswith("(gdb)"):
                break
        if self.latency:
            with open(self.latency, "a") as stream:
                stream.write(json.dumps({"command": text.split(" ")[0], "seconds": round(time.monotonic() - started, 4),
                                         "result": (result or "")[len(token):len(token) + 12]}) + "\n")
        return result, lines

    def wait_stopped(self, timeout=60):
        if self.pending_stop is not None:
            line, self.pending_stop = self.pending_stop, None
            return line, [line]
        end = time.monotonic() + timeout
        lines = []
        while True:
            line = self._next(end)
            if not line:
                return None, lines
            lines.append(line)
            if line.startswith("*stopped"):
                self.read_until_prompt(5)
                return line, lines

    def close(self):
        try:
            self.process.stdin.write("-gdb-exit\n")
            self.process.stdin.flush()
            self.process.wait(timeout=10)
        except Exception:
            self.process.kill()
            self.process.wait(timeout=10)


def mailbox(words: dict) -> tuple:
    return (words["verdictWord"], words["irqCount"], words["mailboxResult"], words["stage"])


def sanitize(text: str) -> str:
    """Replace host paths and the user name before retaining text as evidence."""
    for name in ("VSDX_ROOT", "TMPDIR", "XDG_RUNTIME_DIR", "HOME"):
        value = os.environ.get(name)
        if value:
            text = text.replace(value, "$" + name)
    user = os.environ.get("USER")
    if user:
        text = re.sub(r"\b" + re.escape(user) + r"\b", "$USER", text)
    return text


# -- RSP corpora shared by MM-06..MM-09 (CPython) and MM-10 (Renode IronPython) -----------------------


def packet(payload: bytes) -> bytes:
    return b"$" + payload + b"#" + b"%02x" % (sum(payload) % 256)


SESSION_STREAM = [
    b"+", packet(b"qSupported:multiprocess+;swbreak+;hwbreak+;qRelocInsn+"), b"+", packet(b"vMustReplyEmpty"),
    b"+", packet(b"Hg0"), b"+", packet(b"qTStatus"), b"+", packet(b"?"), b"+", packet(b"qfThreadInfo"),
    b"+", packet(b"g"), b"+", packet(b"m40000010,4"), b"+", packet(b"m20000000,10"), b"+",
    packet(b"X20000000,4:" + b"}" + bytes([0x23 ^ 0x20]) + b"abc"), b"+", packet(b"Z0,128,2"), b"+",
    packet(b"qCRC:40000000,100"), b"+", packet(b"vCont;c"), b"\x03", b"+", packet(b"z0,128,2"), b"+",
    packet(b"m3ffffffc,8"), b"+", packet(b"QStartNoAckMode"), b"+",
]


def corpus(count=240, seed=25):
    generator = random.Random(seed)
    digits = "0123456789abcdefABCDEF"
    edges = [0, 1, 0x3FFFFFFC, 0x3FFFFFFF, 0x40000000, 0x400000FF, 0x40000100, 0x20000000, 0xFFFFFFFC,
             0xFFFFFFFF, 0x100000000]
    items = []
    for letter, address, length in itertools.product("mMxX", edges, (0, 1, 4, 8, 0x100)):
        tail = ":" + "00" * min(length, 4) if letter in "MX" else ""
        items.append(f"{letter}{address:x},{length:x}{tail}".encode())
    while len(items) < count:
        letter = generator.choice("mMxX")
        address = "".join(generator.choice(digits) for _ in range(generator.randint(0, 18)))
        length = "".join(generator.choice(digits) for _ in range(generator.randint(0, 18)))
        noise = generator.choice(["", " ", "+", ",", "0x", ":", "\t"])
        position = generator.randint(0, 2)
        parts = [address, length]
        if position < 2:
            parts[position] = noise + parts[position]
        body = f"{letter}{parts[0]},{parts[1]}"
        if letter in "MX":
            body += ":" + generator.choice(["", "00", "0102"])
        items.append(body.encode())
    return items


def mm10_corpus():
    """[(mode, [chunks...])]: the MM-06..MM-09 streams and the MM-08 inputs."""
    cases = [("refuse", [b"".join(SESSION_STREAM)]),
             ("refuse", [bytes([value]) for value in b"".join(SESSION_STREAM)]),
             ("allow", [b"".join(SESSION_STREAM)])]
    for payload in [b"m40000010", b"m4000,", b"m 40000010,4", b"m+4,4", b"m40000010,4,", b"m" + b"1" * 17 + b",4",
                    b"m100000000,4", b"mfffffffc,8", b"M40000010,4:00000000", b"X40000000,0:", b"k", b"vKill;1",
                    b"R00", b"qCRC:40000000,100", b"qSearch:memory:40000000;100;00", b"vFile:open:x", b"Qfoo",
                    b"j"]:
        cases.append(("refuse", [packet(payload), b"-", b"+", packet(b"g")]))
    for payload in corpus():
        cases.append(("refuse", [packet(payload)]))
    return cases


