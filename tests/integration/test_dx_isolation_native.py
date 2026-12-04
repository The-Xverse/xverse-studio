"""DX-T006 IS-01..IS-13: GDB endpoint isolation (contracts/debug-session.md sections 4, 5 and 9).

Real launchers and sessions; GDB reaches the stub only through the published 0600 Unix socket. IS-09 runs a
real formal case on a launcher that also enrolls the developer lane.
"""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import threading
import time

import psutil
import pytest

import dx_native as N
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

FALLBACK = Path(f"/tmp/xverse-dx-{os.geteuid()}")


@pytest.fixture(scope="module")
def fw():
    paths = N.firmware()
    return {name: path.read_bytes() for name, path in paths.items()} | {"paths": paths}


@pytest.fixture(autouse=True)
def no_survivors():
    N.LAUNCHED.clear()
    yield
    for launched in list(N.LAUNCHED):
        if launched.process.poll() is None:
            launched.stop(signal.SIGTERM, timeout=30)
    assert N.reap_survivors() == 0


@pytest.fixture
def launcher(tmp_path):
    return N.Launcher(tmp_path / "l1").wait_up()


def ready_debug(launcher, fw, key=None, **session):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(key or N.workspace_key(), **session))
    value = launcher.wait_ready(run_id)
    assert value["readiness"]["status"] == "ready", value
    return run_id, value


def stop(launcher, run_id):
    launcher.command(run_id, "stop")
    return launcher.wait_terminal(run_id)


def sandbox_pids(launcher):
    return [child.pid for child in launcher.descendants()]


def socket_inodes(pids):
    inodes = set()
    for pid in pids:
        try:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                target = os.readlink(f"/proc/{pid}/fd/{fd}")
                if target.startswith("socket:["):
                    inodes.add(target[8:-1])
        except OSError:
            continue
    return inodes


def host_listen_inodes():
    inodes = set()
    for name in ("/proc/net/tcp", "/proc/net/tcp6"):
        with open(name) as stream:
            next(stream)
            for line in stream:
                fields = line.split()
                if fields[3] == "0A":
                    inodes.add(fields[9])
    return inodes


def refused(address, port=3333):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    probe = socket.socket(family, socket.SOCK_STREAM)
    probe.settimeout(2)
    try:
        probe.connect((address, port))
        return False
    except (ConnectionRefusedError, OSError):
        return True
    finally:
        probe.close()


def test_is01_no_host_listener_and_loopback_3333_refused(launcher, fw):
    run_id, _value = ready_debug(launcher, fw)
    pids = sandbox_pids(launcher)
    assert pids
    assert not (socket_inodes(pids) & host_listen_inodes())
    assert refused("127.0.0.1") and refused("::1")
    stop(launcher, run_id)


def test_is02_host_listener_on_3333_is_unaffected(launcher, fw):
    """A host listener on 127.0.0.1:3333 neither disturbs the session nor receives anything from it.

    Unrelated host software may connect to that port on its own (observed on the reference host); every
    accepted connection is attributed to its peer process, and none may belong to the launcher's tree.
    """
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 3333))
    listener.listen(4)
    listener.settimeout(0.2)
    peers = []

    def owner_of(port):
        for connection in psutil.net_connections(kind="tcp"):
            if connection.laddr and connection.laddr.port == port and connection.pid:
                return connection.pid
        return None

    def watch(stop_event):
        while not stop_event.is_set():
            try:
                connection, address = listener.accept()
            except socket.timeout:
                continue
            peers.append(owner_of(address[1]))
            connection.close()

    stop_event = threading.Event()
    watcher = threading.Thread(target=watch, args=(stop_event,), daemon=True)
    watcher.start()
    tree = set()
    try:
        run_id, value = ready_debug(launcher, fw)
        tree = {launcher.process.pid} | {child.pid for child in launcher.descendants()}
        result = N.gdb_batch(value["debug"]["attach"]["socketPath"], fw["paths"]["firmware-v1"],
                             ["break main", "monitor start", "continue", "detach"])
        assert "Breakpoint 1, main ()" in result.stdout, result.stdout + result.stderr
        launcher.wait_terminal(run_id)
    finally:
        stop_event.set()
        watcher.join(5)
        listener.close()
    assert not [peer for peer in peers if peer is None or peer in tree], peers
    print(f"IS-02 connections from unrelated host processes: {len(peers)}")


def test_is03_socket_and_directory_modes(launcher, fw):
    run_id, value = ready_debug(launcher, fw)
    path = Path(value["debug"]["attach"]["socketPath"])
    info, parent = os.stat(path, follow_symlinks=False), os.stat(path.parent, follow_symlinks=False)
    assert stat.S_ISSOCK(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600 and info.st_uid == os.geteuid()
    assert stat.S_ISDIR(parent.st_mode) and stat.S_IMODE(parent.st_mode) == 0o700 and parent.st_uid == os.geteuid()
    stop(launcher, run_id)


def test_is04_second_connection_is_rejected(launcher, fw):
    run_id, value = ready_debug(launcher, fw)
    path = value["debug"]["attach"]["socketPath"]
    first = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    first.connect(path)
    launcher.wait(run_id, lambda v: v["debug"]["observed"] == "attached", timeout=10)
    second = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    second.settimeout(5)
    second.connect(path)
    assert second.recv(16) == b""  # closed at once by the forwarder
    second.close()
    seen = launcher.wait(run_id, lambda v: v["debug"]["rejectedConnections"] == 1, timeout=10)
    assert seen["debug"]["observed"] == "attached"
    first.close()
    final = launcher.wait_terminal(run_id)
    assert final["debug"]["rejectedConnections"] == 1 and "DX_CONNECTION_REJECTED" in final["reasonCodes"]


def test_is05_overlong_socket_path_is_refused_at_preflight(tmp_path, fw):
    # <R>/xverse-dx/<w-16hex>/gdb.sock is len(R) + 38 bytes: R of 70 bytes yields 108 bytes.
    prefix = Path("/tmp") / ("xvdx-is05-" + secrets.token_hex(4) + "-")
    base = Path(str(prefix) + "x" * (70 - len(str(prefix))))
    assert len(str(base)) == 70 and len(str(base / "xverse-dx" / N.workspace_key() / "gdb.sock")) == 108
    base.mkdir(mode=0o700)
    try:
        launched = N.Launcher(tmp_path / "l1", env={"XDG_RUNTIME_DIR": str(base)}).wait_up()
        assert launched.status()["socketBase"] == str(base)
        record = launched.admit(fw["firmware-v1"])
        project = launched.inputs(launched.project(), record["admissionId"], N.debug_session(N.workspace_key()))
        blocked = launched.preflight(project)
        assert blocked["status"] == "blocked"
        assert "RTL_DEV_SOCKET_PATH_TOO_LONG" in {item["code"] for item in blocked["diagnostics"]}
        launched.stop()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_is06_key_directory_in_use_by_another_launcher_is_busy(tmp_path, fw):
    first = N.Launcher(tmp_path / "l1").wait_up()
    key = N.workspace_key()
    run_id, _value = ready_debug(first, fw, key)
    second = N.Launcher(tmp_path / "l2").wait_up()
    other, _p = second.session(fw["firmware-v1"], N.debug_session(key))
    final = second.wait_terminal(other)
    assert final["stopReason"] == "startup-failed" and "RTL_DEV_SESSION_PATH_BUSY" in final["reasonCodes"]
    assert "DX_STARTUP_REFUSED" in final["reasonCodes"] and final["cleanup"] == "released"
    stop(first, run_id)


def test_is07_unusable_runtime_dir_falls_back_then_refuses(tmp_path):
    loose = tmp_path / "xdg"
    loose.mkdir(mode=0o755)
    loose.chmod(0o755)
    created = not FALLBACK.exists()
    launched = N.Launcher(tmp_path / "l1", env={"XDG_RUNTIME_DIR": str(loose)}).wait_up()
    assert launched.status()["socketBase"] == str(FALLBACK)
    launched.stop()
    FALLBACK.chmod(0o755)
    try:
        refused_launch = N.Launcher(tmp_path / "l2", env={"XDG_RUNTIME_DIR": str(loose)}).wait_up()
        status = refused_launch.status()
        assert status["available"] is False and status["unavailableCode"] == "RTL_DEV_RUNTIME_DIR_UNAVAILABLE"
        refused_launch.stop()
    finally:
        FALLBACK.chmod(0o700)
        if created:
            shutil.rmtree(FALLBACK, ignore_errors=True)


def test_is08_bwrap_changed_after_enrollment(tmp_path, fw):
    copy = tmp_path / "bin" / "bwrap"
    copy.parent.mkdir()
    shutil.copy2(N.env_path("DX_BWRAP"), copy)
    policy = N.write_policy(tmp_path / "policy.json", sandbox={"bwrapPath": str(copy),
                                                               "bwrapSha256": N.H(copy.read_bytes())})
    launched = N.Launcher(tmp_path / "l1", policy=policy).wait_up()
    with open(copy, "ab") as stream:
        stream.write(b"\0")
    run_id, _p = launched.session(fw["firmware-v1"], N.RUN)
    final = launched.wait_terminal(run_id)
    assert final["stopReason"] == "startup-failed" and "RTL_DEV_INSTALLATION_CHANGED" in final["reasonCodes"]
    assert final["cleanup"] == "released"
    launched.stop()


def test_is09_formal_run_with_dx_enrolled_has_no_socket_or_listener(tmp_path):
    from xverse_studio.blueprints import rtl_cosim

    formal = ["--renode-root", str(N.env_path("RENODE_ROOT")), "--rtl-reference-bundle",
              str(N.env_path("RTL_BUNDLE")), "--rtl-trust-record", str(N.env_path("RTL_TRUST_CANDIDATE"))]
    launched = N.Launcher(tmp_path / "l1", extra=formal).wait_up()
    providers = {item["providerId"]: item for item in launched.get("/api/v1/providers")[1]["items"]}
    build = providers["renode.verilator"]["hardwareVerification"]["enrolledBuilds"][0]
    project = formal_project(launched, rtl_cosim, build, "poll-and-irq")
    code, ready = launched.request("POST", f"/api/v1/projects/{project['projectId']}/preflights",
                                   {"revision": project["revision"], "providerId": "renode.verilator"})
    assert ready["status"] == "ready", ready
    code, started = launched.request("POST", "/api/v1/runs", {"snapshotId": ready["snapshotId"],
                                                             "preflightId": ready["preflightId"]},
                                     {"Idempotency-Key": "is09"})
    assert code == 202, started
    inspected = []
    end = time.monotonic() + 60
    while time.monotonic() < end:
        for child in launched.descendants():
            try:
                if child.name() == "renode":
                    fds = [os.readlink(f"/proc/{child.pid}/fd/{fd}") for fd in os.listdir(f"/proc/{child.pid}/fd")]
                    inspected.append([fd for fd in fds if fd.startswith("socket:")])
            except (OSError, psutil.Error):
                continue
        if launched.run(started["runId"])["state"] in ("stopped", "failed"):
            break
        time.sleep(0.05)
    assert inspected and all(sockets == [] for sockets in inspected)
    assert launched.run(started["runId"])["state"] == "stopped"
    launched.stop()


def formal_project(launched, rtl_cosim, build, case_id):
    code, project = launched.request("POST", "/api/v1/projects", {"name": "rtl reference",
                                                                  "blueprintRef": "m55-rtl-reference"})
    assert code == 201, project
    by_path = {d["path"]: (doc_id, d) for doc_id, d in project["documents"].items()}
    resources = {key: json.loads(by_path["xdl/" + name][1]["content"]) for key, name in rtl_cosim.FILENAMES.items()}
    applied = rtl_cosim.apply_enrolled_build(resources, build, case_id)
    for key in ("deployment", "scenario"):
        doc_id = by_path["xdl/" + rtl_cosim.FILENAMES[key]][0]
        code, project = launched.request("PUT", f"/api/v1/projects/{project['projectId']}/documents/{doc_id}",
                                         {"content": rtl_cosim.serialize(applied[key]), "format": "json"},
                                         {"If-Match": f'"{project["revision"]}"'})
        assert code == 200, project
    return project


def test_is10_no_listener_on_any_host_address(launcher, fw):
    run_id, _value = ready_debug(launcher, fw)
    addresses = set()
    for item in socket.getaddrinfo(socket.gethostname(), None):
        addresses.add(item[4][0].split("%")[0])
    listing = subprocess.run(["ip", "-o", "addr"], capture_output=True, text=True, timeout=10).stdout
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) > 3 and fields[2] in ("inet", "inet6"):
            addresses.add(fields[3].split("/")[0])
    addresses = {address for address in addresses if not address.startswith(("127.", "::1"))}
    checked = [address for address in sorted(addresses) if not address.startswith("fe80")]
    assert checked, "no non-loopback address to probe"
    for address in checked:
        assert refused(address), address
    stop(launcher, run_id)


def test_is11_sandbox_cannot_reach_a_host_socket_under_the_runtime_dir(launcher, fw):
    base = Path(launcher.status()["socketBase"])
    target = base / ("xvdx-is11-" + secrets.token_hex(4) + ".sock")
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(target))
    listener.listen(1)
    listener.settimeout(0.2)
    try:
        run_id, value = ready_debug(launcher, fw)
        root = launcher.status()["runtimeRoot"]["name"]
        cpu = launcher.data / "platform-runtime/renode.verilator.dev" / root / "staging" / run_id / "cpu"
        code = ("import clr; clr.AddReference('System.Net.Sockets'); clr.AddReference('System.Net.Primitives'); "
                "import System; from System.Net.Sockets import Socket, AddressFamily, SocketType, ProtocolType, "
                "UnixDomainSocketEndPoint; s = Socket(AddressFamily.Unix, SocketType.Stream, "
                "ProtocolType.Unspecified); r = 'exists=' + str(System.IO.File.Exists('" + str(target) + "'))\n"
                "try:\n    s.Connect(UnixDomainSocketEndPoint('" + str(target) + "')); r = r + ';connected'\n"
                "except Exception as e:\n    r = r + ';refused'\n"
                "System.IO.File.WriteAllText('" + str(cpu) + "/is11.txt', r)")
        script = cpu / "is11-probe.py"
        script.write_text(code)
        N.gdb_batch(value["debug"]["attach"]["socketPath"], fw["paths"]["firmware-v1"],
                    [f'monitor include @{script}'], timeout=60)
        result = (cpu / "is11.txt").read_text()
        try:
            accepted = listener.accept()
        except socket.timeout:
            accepted = None
        assert result == "exists=False;refused" and accepted is None, result
        launcher.wait_terminal(run_id)
    finally:
        listener.close()
        target.unlink(missing_ok=True)


def test_is12_stale_busy_and_unsafe_key_directories(launcher, fw):
    base = Path(launcher.status()["socketBase"]) / "xverse-dx"
    base.mkdir(mode=0o700, exist_ok=True)
    # (a) stale: lock free, a stale socket left behind -> reclaimed.
    stale_key = N.workspace_key()
    stale = base / stale_key
    stale.mkdir(mode=0o700)
    (stale / "owner.lock").write_bytes(b"")
    (stale / "owner.lock").chmod(0o600)
    leftover = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    leftover.bind(str(stale / "gdb.sock"))
    leftover.close()
    run_id, value = ready_debug(launcher, fw, stale_key)
    assert value["debug"]["attach"]["socketPath"] == str(stale / "gdb.sock")
    stop(launcher, run_id)
    # (b) lock held by a live process of this test -> busy.
    busy_key = N.workspace_key()
    busy = base / busy_key
    busy.mkdir(mode=0o700)
    holder = os.open(busy / "owner.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(holder, fcntl.LOCK_EX)
    try:
        other, _p = launcher.session(fw["firmware-v1"], N.debug_session(busy_key))
        final = launcher.wait_terminal(other)
        assert "RTL_DEV_SESSION_PATH_BUSY" in final["reasonCodes"]
    finally:
        os.close(holder)
        shutil.rmtree(busy, ignore_errors=True)
    # (c) an extra file -> unsafe.
    unsafe_key = N.workspace_key()
    unsafe = base / unsafe_key
    unsafe.mkdir(mode=0o700)
    (unsafe / "note.txt").write_text("not ours")
    try:
        other, _p = launcher.session(fw["firmware-v1"], N.debug_session(unsafe_key))
        final = launcher.wait_terminal(other)
        assert "RTL_DEV_SESSION_PATH_UNSAFE" in final["reasonCodes"]
        assert (unsafe / "note.txt").exists()
    finally:
        shutil.rmtree(unsafe, ignore_errors=True)


def test_is13_without_xdg_runtime_dir_the_fallback_is_published_and_used(tmp_path, fw):
    if FALLBACK.exists():
        FALLBACK.chmod(0o700)
    launched = N.Launcher(tmp_path / "l1", env={"XDG_RUNTIME_DIR": None}).wait_up()
    assert launched.status()["socketBase"] == str(FALLBACK)
    run_id, value = ready_debug(launched, fw)
    path = value["debug"]["attach"]["socketPath"]
    assert path.startswith(str(FALLBACK) + "/xverse-dx/")
    result = N.gdb_batch(path, fw["paths"]["firmware-v1"], ["break main", "monitor start", "continue", "detach"])
    assert "Breakpoint 1, main ()" in result.stdout, result.stdout + result.stderr
    final = launched.wait_terminal(run_id)
    assert final["stopReason"] == "debugger-detached"
    launched.stop()


def test_r1_t9_stale_key_directories_are_reaped_only_when_their_owner_is_gone(tmp_path):
    """DX-T009 r1 (erratum E-28): at launcher start, key directories whose `owner.lock` nobody holds are removed;
    a held lock, an unexpected entry or a foreign name keeps the directory."""
    import fcntl as _fcntl

    from xverse_studio_dx.provider import sandbox

    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700)
    base = runtime / "xverse-dx"
    base.mkdir(mode=0o700)

    def key_dir(name, extra=None, with_socket=True):
        directory = base / name
        directory.mkdir(mode=0o700)
        (directory / "owner.lock").write_text("")
        (directory / "owner.lock").chmod(0o600)
        if with_socket:  # a socket inode as a killed session leaves it (the long tmp path cannot be bound)
            os.mknod(directory / "gdb.sock", stat.S_IFSOCK | 0o600)
        if extra:
            (directory / extra).write_text("x")
        return directory

    stale = key_dir("w-" + "1" * 16)
    stale_no_socket = key_dir("w-" + "2" * 16, with_socket=False)
    live = key_dir("w-" + "3" * 16)
    unsafe = key_dir("w-" + "4" * 16, extra="notes.txt")
    foreign = key_dir("not-a-key")
    young = key_dir("w-" + "5" * 16)  # just created: may be another launcher's session in creation
    old_enough = time.time() - 60
    for directory in (stale, stale_no_socket, live, unsafe, foreign):
        os.utime(directory / "owner.lock", (old_enough, old_enough))
    held = os.open(live / "owner.lock", os.O_RDWR)
    _fcntl.flock(held, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
    try:
        removed = sandbox.reap_stale_socket_directories(runtime)
    finally:
        os.close(held)
    assert sorted(removed) == sorted([stale.name, stale_no_socket.name])
    assert not stale.exists() and not stale_no_socket.exists()
    assert live.exists() and unsafe.exists() and foreign.exists() and young.exists()
    assert sandbox.reap_stale_socket_directories(None) == []
