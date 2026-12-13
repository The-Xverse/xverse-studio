"""DX-T006 NS-01..NS-24: native developer sessions (contracts/debug-session.md section 9).

Real `xverse-studio-dx` launchers (subprocesses, `--dx-*` + `--local-client`), real bwrap/Renode/Verilator
sessions and real GDB 15.2 over the published Unix socket; all stimuli are HTTP requests, launcher signals
and GDB. The test process is a child subreaper (PR_SET_CHILD_SUBREAPER) so orphaned processes are counted.
"""

from __future__ import annotations

import ctypes
import fcntl
import json
import re
import os
from pathlib import Path
import platform
import pty
import signal
import socket
import sqlite3
import statistics
import subprocess
import sys
import termios
import threading
import time

import psutil
import pytest

import dx_native as N
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

PR_SET_CHILD_SUBREAPER, PR_GET_CHILD_SUBREAPER = 36, 37
BUILD_TOOLS = {"cmake", "make", "gmake", "ninja", "verilator", "verilator_bin", "cc1", "cc", "gcc", "g++",
               "arm-none-eabi-gcc", "arm-none-eabi-g++", "ld", "arm-none-eabi-ld", "as"}
SEEN_PROCESSES: set[str] = set()


@pytest.fixture(scope="module", autouse=True)
def subreaper():
    libc = ctypes.CDLL(None, use_errno=True)
    previous = ctypes.c_int()
    assert libc.prctl(PR_GET_CHILD_SUBREAPER, ctypes.byref(previous), 0, 0, 0) == 0
    process = psutil.Process()
    prior_children = set(process.children())
    assert libc.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) == 0
    try:
        yield
    finally:
        try:
            # The crash cases can leave exited descendants adopted by this fixture.
            for child in set(process.children()) - prior_children:
                try:
                    if child.status() == psutil.STATUS_ZOMBIE:
                        os.waitpid(child.pid, os.WNOHANG)
                except (ChildProcessError, psutil.NoSuchProcess):
                    continue
        finally:
            assert libc.prctl(PR_SET_CHILD_SUBREAPER, previous.value, 0, 0, 0) == 0


@pytest.fixture(scope="module")
def fw():
    return {name: path.read_bytes() for name, path in N.firmware().items()} | {"paths": N.firmware()}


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


def sandbox(launcher):
    """{name: [pids]} of the launcher's descendants."""
    result = {}
    for child in launcher.descendants():
        try:
            result.setdefault(child.name(), []).append(child.pid)
        except psutil.Error:
            pass
    return result


def socket_path(projection):
    return projection["debug"]["attach"]["socketPath"]


def stop_and_wait(launcher, run_id, kind="stop"):
    launcher.command(run_id, kind)
    return launcher.wait_terminal(run_id)


def execution(launcher, run_id):
    return launcher.run(run_id)["runtimeStatus"]["execution"]


def record_from_store(data, run_id):
    with sqlite3.connect((Path(data) / "studio.sqlite").as_uri() + "?mode=ro", uri=True) as db:
        return json.loads(db.execute("SELECT body FROM records WHERE kind='run' AND id=?", (run_id,)).fetchone()[0])


class Sampler:
    """Records the names of every descendant of this test process while active."""

    def __init__(self):
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def loop(self):
        me = psutil.Process()
        while not self.stop.is_set():
            for child in me.children(recursive=True):
                try:
                    SEEN_PROCESSES.add(child.name())
                except psutil.Error:
                    pass
            self.stop.wait(0.02)

    def close(self):
        self.stop.set()
        self.thread.join(5)


# -- NS-01 .. NS-03 ----------------------------------------------------------------------------------

def test_ns01_debug_session_ready_three_processes_v11_argv(launcher, fw):
    key = N.workspace_key()
    run_id, _project = launcher.session(fw["firmware-v1"], N.debug_session(key))
    value = launcher.wait_ready(run_id)
    assert value["readiness"]["status"] == "ready" and value["debug"]["observed"] == "listening"
    assert value["debug"]["attach"]["workspaceKey"] == key
    tree = sandbox(launcher)
    assert sorted(tree) == ["bwrap", "renode"] and len(tree["bwrap"]) == 2 and len(tree["renode"]) == 1, tree
    outer = [psutil.Process(pid) for pid in tree["bwrap"] if psutil.Process(pid).ppid() == launcher.process.pid]
    assert len(outer) == 1
    argv = outer[0].cmdline()
    base = launcher.status()["socketBase"]
    assert argv[1:8] == ["--unshare-user", "--unshare-pid", "--unshare-net", "--unshare-ipc", "--unshare-uts",
                         "--die-with-parent", "--new-session"]
    joined = " ".join(argv)
    assert "--tmpfs /tmp" in joined and f"--tmpfs {base}" in joined
    assert argv[argv.index("--") + 2:argv.index("--") + 8] == ["--disable-xwt", "--plain", "-P", "-1", "--hide-log",
                                                                "--hide-analyzers"]
    sock_dir = str(Path(socket_path(value)).parent)
    assert f"--bind {sock_dir} {sock_dir}" in joined
    final = stop_and_wait(launcher, run_id)
    assert final["stopReason"] == "user-stop" and final["cleanup"] == "released"


def test_ns02_attach_break_main_continue(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    path = socket_path(launcher.wait_ready(run_id))
    result = N.gdb_batch(path, fw["paths"]["firmware-v1"],
                         ["x/4wx 0x20000000", "break main", "monitor start", "continue", "info registers pc",
                          "detach"])
    out = result.stdout
    assert "0x20000000:\t0x00000000\t0x00000000\t0x00000000\t0x00000000" in out, out
    assert "Breakpoint 1, main ()" in out, out + result.stderr
    final = launcher.wait_terminal(run_id)
    assert final["stopReason"] == "debugger-detached"
    # Review X6-03: the only packet family a real GDB 15.2 session sends that the filter denies is the
    # obsolete thread-list query `qL` (erratum E-15); any other would be a gap in the allow-list.
    run = launcher.run(run_id)
    log = (launcher.data / "platform-runtime/renode.verilator.dev" / run["dxRuntimeRootName"]
           / (run_id + ".dx.argus") / "dx-session-log.txt").read_text()
    families = set(re.findall(r"forwarder answered an unsupported packet family: (\S+)", log))
    assert families == {"qL"}, families


def test_ns03_detach_ends_the_session_released(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    value = launcher.wait_ready(run_id)
    path = Path(socket_path(value))
    N.gdb_batch(path, fw["paths"]["firmware-v1"], ["monitor start", "detach"])
    final = launcher.wait_terminal(run_id)
    assert (final["state"], final["stopReason"], final["cleanup"]) == ("stopped", "debugger-detached", "released")
    assert "DX_DEBUGGER_DETACHED" in final["reasonCodes"]
    assert sandbox(launcher) == {}
    assert not path.parent.exists()
    assert final["observation"]["status"] == "observed" and final["observation"]["phase"] == "at-stop"


# -- NS-04 .. NS-08, NS-10 ------------------------------------------------------------------------------

def test_ns04_attach_timeout(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key(), attach=10))
    launcher.wait_ready(run_id)
    started = time.monotonic()
    final = launcher.wait_terminal(run_id, timeout=40)
    assert final["stopReason"] == "attach-timeout" and final["state"] == "stopped" and final["cleanup"] == "released"
    assert "DX_ATTACH_TIMEOUT" in final["reasonCodes"] and time.monotonic() - started < 25


def test_ns05_lease_expires_with_an_idle_client(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key(), lease=60))
    path = socket_path(launcher.wait_ready(run_id))
    idle = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    idle.connect(path)
    try:
        launcher.wait(run_id, lambda value: value["debug"]["observed"] == "attached", timeout=10)
        final = launcher.wait_terminal(run_id, timeout=120)
    finally:
        idle.close()
    assert final["stopReason"] == "lease-expired" and final["cleanup"] == "released"
    assert "DX_LEASE_EXPIRED" in final["reasonCodes"]


def test_ns06_studio_stop_while_attached(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    path = socket_path(launcher.wait_ready(run_id))
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(path)
    try:
        launcher.wait(run_id, lambda value: value["debug"]["observed"] == "attached", timeout=10)
        final = stop_and_wait(launcher, run_id)
    finally:
        client.close()
    assert final["stopReason"] == "user-stop" and final["state"] == "stopped" and final["cleanup"] == "released"


def test_ns07_cancel_before_ready(launcher, fw):
    record = launcher.admit(fw["firmware-v1"])
    project = launcher.inputs(launcher.project(), record["admissionId"], N.debug_session(N.workspace_key()))
    run_id = launcher.start(project)
    launcher.command(run_id, "cancel")
    final = launcher.wait_terminal(run_id)
    assert final["stopReason"] == "user-cancel" and final["state"] == "stopped"
    assert final["cleanup"] in ("released", "not-acquired") and "DX_CANCELLED" in final["reasonCodes"]
    assert final["readiness"]["status"] == "failed"
    time.sleep(0.5)
    assert sandbox(launcher) == {}


def test_ns08_gdb_sigkilled_ends_the_session(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    path = socket_path(launcher.wait_ready(run_id))
    gdb = N.GdbMi(fw["paths"]["firmware-v1"])
    result, _lines = gdb.command(f"-target-select extended-remote {path}")
    assert result and result.startswith(str(gdb.token) + "^connected"), _lines
    launcher.wait(run_id, lambda value: value["debug"]["observed"] == "attached", timeout=10)
    gdb.process.kill()
    gdb.process.wait(10)
    final = launcher.wait_terminal(run_id)
    assert final["stopReason"] == "debugger-detached" and final["cleanup"] == "released"


def test_ns10_launching_thread_lives_until_lease_expiry(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key(), lease=60, attach=120))
    launcher.wait_ready(run_id)
    renode = sandbox(launcher)["renode"]
    time.sleep(30)  # startup returned long ago; PDEATHSIG would have killed the sandbox had the thread exited
    assert N.renode_alive_under(renode)
    assert launcher.projection(run_id)["readiness"]["status"] == "ready"
    final = launcher.wait_terminal(run_id, timeout=90)
    assert final["stopReason"] == "lease-expired" and final["cleanup"] == "released"


# -- NS-09, NS-11 .. NS-16 --------------------------------------------------------------------------------

def run_session(launcher, data, *, irq=True):
    run_id, _p = launcher.session(data, dict(N.RUN, irqConnected=irq))
    return run_id, launcher.wait_terminal(run_id, timeout=90)


def test_ns09_run_v1_completes_with_the_reference_observation(launcher, fw):
    sampler = Sampler()
    try:
        run_id, final = run_session(launcher, fw["firmware-v1"])
    finally:
        sampler.close()
    assert final["stopReason"] == "run-completed" and final["state"] == "stopped" and final["cleanup"] == "released"
    assert final["observation"]["status"] == "observed" and final["observation"]["phase"] == "after-run"
    assert N.mailbox(final["observation"]["words"]) == N.mailbox(N.GOOD)
    assert not (SEEN_PROCESSES & BUILD_TOOLS), SEEN_PROCESSES


def test_ns11_cooperative_stop_without_sigterm(launcher, fw):
    run_id, final = run_session(launcher, fw["firmware-v1"])
    facts = execution(launcher, run_id)
    assert final["stopReason"] == "run-completed"
    assert facts["stopMarkerPublished"] is True and facts["signalledByPublicStop"] is False
    assert facts["exitObserved"] == "after-stop-marker"


def test_ns12_sigkill_of_the_outer_bwrap(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    launcher.wait_ready(run_id)
    tree = sandbox(launcher)
    [outer] = [pid for pid in tree["bwrap"] if psutil.Process(pid).ppid() == launcher.process.pid]
    os.kill(outer, signal.SIGKILL)
    assert N.wait_gone(tree["renode"], 2.0)
    final = launcher.wait_terminal(run_id)
    assert final["stopReason"] == "unexpected-exit" and final["state"] == "failed"
    assert "DX_PROCESS_EXITED_UNEXPECTEDLY" in final["reasonCodes"] and final["cleanup"] == "released"


def test_ns13_forced_sigterm_path_with_the_socket_bound(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    path = socket_path(launcher.wait_ready(run_id))
    holder = threading.Thread(target=N.gdb_batch, args=(path, fw["paths"]["firmware-v1"],
                                                        ['monitor python "import time; time.sleep(30)"']),
                              kwargs={"timeout": 60}, daemon=True)
    holder.start()
    launcher.wait(run_id, lambda value: value["debug"]["observed"] == "attached", timeout=10)
    time.sleep(1.0)
    started = time.monotonic()
    final = stop_and_wait(launcher, run_id)
    facts = execution(launcher, run_id)
    assert final["stopReason"] == "user-stop" and final["cleanup"] == "released"
    assert facts["signalledByPublicStop"] is True and facts["socketWitnessFailed"] is False
    assert time.monotonic() - started < 15
    assert not Path(path).parent.exists()


def test_ns14_run_v2_same_observation_distinct_firmware_same_hdk(launcher, fw):
    sampler = Sampler()
    try:
        first_id, first = run_session(launcher, fw["firmware-v1"])
        second_id, second = run_session(launcher, fw["firmware-v2"])
    finally:
        sampler.close()
    assert N.mailbox(second["observation"]["words"]) == N.mailbox(first["observation"]["words"]) == \
        N.mailbox(N.GOOD)
    assert second["firmware"]["sha256"] != first["firmware"]["sha256"]
    assert second["hdk"] == first["hdk"]
    assert not (SEEN_PROCESSES & BUILD_TOOLS), SEEN_PROCESSES


def test_ns15_irq_disconnected(launcher, fw):
    _run_id, final = run_session(launcher, fw["firmware-v1"], irq=False)
    assert final["stopReason"] == "run-completed"
    assert N.mailbox(final["observation"]["words"]) == N.mailbox(N.NO_IRQ)


def test_ns16_probe_elf_with_lma_not_vma_data(launcher, fw):
    _run_id, final = run_session(launcher, fw["firmware-probe"])
    assert final["observation"]["words"]["verdictWord"] == 0x600D600D and final["observation"]["words"]["stage"] == 8


# -- NS-17 .. NS-24: launcher signals and strands -----------------------------------------------------

def test_ns17_sigkilled_launcher_strands_then_relaunch_reclaims_the_workspace(tmp_path, fw):
    first = N.Launcher(tmp_path / "l1").wait_up()
    key = N.workspace_key()
    run_id, project = first.session(fw["firmware-v1"], N.debug_session(key))
    value = first.wait_ready(run_id)
    renode = sandbox(first)["renode"]
    root_one = first.status()["runtimeRoot"]["name"]
    first.process.send_signal(signal.SIGKILL)
    first.wait_exit(10)
    assert N.wait_gone(renode, 2.0)
    assert Path(socket_path(value)).parent.exists()  # stale key directory left behind, lock free
    second = N.Launcher(tmp_path / "l2", data=first.data, policy=first.policy).wait_up()
    stranded = second.run(run_id)
    assert stranded["state"] == "unknown" and stranded["cleanup"] == "unknown"
    status = second.status()
    assert status["runtimeRoot"]["name"] != root_one and status["strandedRuns"] == 1
    project = second.run(run_id)["projectId"]
    current = second.request("GET", f"/api/v1/projects/{project}")[1]
    run_two = second.start(current)
    again = second.wait_ready(run_two)
    assert again["readiness"]["status"] == "ready" and socket_path(again) == socket_path(value)
    stop_and_wait(second, run_two)
    second.stop()


def _ready_debug(tmp_path, fw, **launcher_kwargs):
    launched = N.Launcher(tmp_path / "l1", **launcher_kwargs).wait_up()
    run_id, _p = launched.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    launched.wait_ready(run_id)
    return launched, run_id


def test_ns18_sighup_cancels_the_session_before_exit(tmp_path, fw):
    launched, run_id = _ready_debug(tmp_path, fw)
    renode = sandbox(launched)["renode"]
    code, _out, err = launched.stop(signal.SIGHUP)
    assert code == 0, err[-2000:]
    record = record_from_store(launched.data, run_id)
    assert record["state"] == "stopped" and record["cleanup"] == "complete", record
    assert record["runtimeStatus"]["execution"]["stopReason"] == "user-cancel"
    assert record["runtimeStatus"]["execution"]["cleanup"] == "released"
    assert N.wait_gone(renode, 1.0)


def test_ns19_ide_crash_with_surviving_gdb(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    path = socket_path(launcher.wait_ready(run_id))
    read_end, write_end = os.pipe()
    # The "IDE" (helper) starts GDB whose stdin stays open through the test's write end, so GDB survives the
    # IDE crash and stays connected (it would otherwise exit on EOF).
    helper = subprocess.Popen([sys.executable, "-c", (
        "import subprocess, sys, time\n"
        f"g = subprocess.Popen(['{N.GDB}', *{N.remotetimeout_args()!r}, '--interpreter=mi2', '-nx', sys.argv[1]],"
        " stdin=int(sys.argv[2]),"
        " stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        "print(g.pid, flush=True)\n"
        "time.sleep(3600)\n"), str(fw["paths"]["firmware-v1"]), str(read_end)], pass_fds=(read_end,),
        stdout=subprocess.PIPE, text=True)
    os.close(read_end)
    gdb_pid = int(helper.stdout.readline())
    os.write(write_end, f"-target-select extended-remote {path}\n".encode())
    try:
        launcher.wait(run_id, lambda value: value["debug"]["observed"] == "attached", timeout=15)
        helper.kill()  # the IDE dies; its GDB survives (reparented to this subreaper) and stays connected
        helper.wait(10)
        time.sleep(3)
        assert psutil.pid_exists(gdb_pid) and psutil.Process(gdb_pid).status() != psutil.STATUS_ZOMBIE
        assert launcher.projection(run_id)["state"] == "running"
        final = stop_and_wait(launcher, run_id)
        assert final["stopReason"] == "user-stop" and "DX_PROCESS_EXITED_UNEXPECTEDLY" not in final["reasonCodes"]
    finally:
        os.close(write_end)
        try:
            psutil.Process(gdb_pid).kill()
        except psutil.Error:
            pass


def test_ns20_double_ctrl_c_closes_the_session_before_the_lock_is_released(tmp_path, fw):
    launched, run_id = _ready_debug(tmp_path, fw)
    launched.send(signal.SIGINT)
    time.sleep(0.2)
    launched.send(signal.SIGINT)
    code, _out, err = launched.wait_exit(30)
    assert code == 130, err[-2000:]
    record = record_from_store(launched.data, run_id)
    assert record["state"] == "stopped" and record["runtimeStatus"]["execution"]["stopReason"] == "user-cancel"
    relaunched = N.Launcher(tmp_path / "l2", data=launched.data, policy=launched.policy).wait_up()
    after = relaunched.run(run_id)
    assert after["state"] == "stopped" and after["state"] != "unknown"
    relaunched.stop()


def test_ns21_sigterm_with_an_open_browser_event_stream(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    launcher.wait_ready(run_id)
    stream = socket.create_connection(("127.0.0.1", launcher.port), timeout=30)
    stream.sendall((f"GET /api/v1/runs/{run_id}/events?streamVersion=1.1 HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{launcher.port}\r\nCookie: studio_session={launcher.cookie}\r\n"
                    "Accept: text/event-stream\r\n\r\n").encode())
    head = stream.recv(4096)
    assert head.startswith(b"HTTP/1.1 200"), head
    started = time.monotonic()
    code, _out, err = launcher.stop(signal.SIGTERM, timeout=30)
    elapsed = time.monotonic() - started
    stream.close()
    assert code == 0 and elapsed <= 10 + 5 + 2, (elapsed, err[-1500:])
    record = record_from_store(launcher.data, run_id)
    assert record["runtimeStatus"]["execution"]["cleanup"] == "released"


def test_ns22_f5_latency(launcher, fw):
    key = N.workspace_key()
    record = launcher.admit(fw["firmware-v1"])
    project = launcher.project()
    durations = []
    for index in range(10):
        started = time.monotonic()
        project = launcher.inputs(project, record["admissionId"],
                                  N.debug_session(key, lease=600 + index))  # a changed input: one revision per F5
        run_id = launcher.start(project)
        value = launcher.wait_ready(run_id)
        durations.append(time.monotonic() - started)
        assert value["readiness"]["status"] == "ready"
        stop_and_wait(launcher, run_id)
        project = launcher.request("GET", f"/api/v1/projects/{project['projectId']}")[1]
    median = statistics.median(durations)
    print(json.dumps({"case": "NS-22", "durationsSeconds": [round(value, 3) for value in durations],
                      "medianSeconds": round(median, 3), "host": {"system": platform.system(),
                      "machine": platform.machine(), "release": platform.release(), "cpus": os.cpu_count()}}))
    assert median <= 8.0, durations


def test_ns23_relaunch_refused_until_dx_close_finished(tmp_path, fw):
    launched, run_id = _ready_debug(tmp_path, fw)
    path = socket_path(launched.projection(run_id))
    holder = threading.Thread(target=N.gdb_batch, args=(path, launched_elf(fw),
                                                        ['monitor python "import time; time.sleep(30)"']),
                              kwargs={"timeout": 60}, daemon=True)
    holder.start()
    launched.wait(run_id, lambda value: value["debug"]["observed"] == "attached", timeout=10)
    time.sleep(1.0)
    launched.send(signal.SIGINT)
    time.sleep(0.2)
    launched.send(signal.SIGINT)
    refused = 0
    started = None
    for attempt in range(40):
        probe = N.Launcher(tmp_path / f"r{attempt}", data=launched.data, policy=launched.policy)
        try:
            started = probe.wait_up(timeout=30)
            break
        except AssertionError as error:
            if "This data root is owned by another running Studio launcher." not in str(error):
                raise
            refused += 1
    code, _out, _err = launched.wait_exit(30)
    print(f"NS-23 refused relaunch attempts: {refused}")
    assert code == 130 and refused >= 1 and started is not None
    assert started.run(run_id)["state"] == "stopped"
    started.stop()


def launched_elf(fw):
    return fw["paths"]["firmware-v1"]


def test_ns24_sighup_from_a_closed_pseudo_terminal(tmp_path, fw):
    master, slave = pty.openpty()

    def controlling_terminal():
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    base = tmp_path / "l1"
    base.mkdir()
    launched = N.Launcher.__new__(N.Launcher)
    # Same as N.Launcher but attached to the pseudo terminal as its controlling terminal.
    launched.base, launched.data, launched.port = base, base / "data", N.free_port()
    launched.credential = base / "cred"
    launched.credential.mkdir(mode=0o700)
    launched.policy = N.write_policy(base / "policy.json")
    argv = [str(N.BIN / "xverse-studio-dx"), "--data-dir", str(launched.data), "--port", str(launched.port),
            "--dx-renode-root", str(N.env_path("RENODE_ROOT")), "--dx-hdk", str(N.env_path("DX_HDK")),
            "--dx-hdk-trust", str(N.env_path("DX_HDK_TRUST")), "--dx-policy", str(launched.policy),
            "--local-client", "--local-client-dir", str(launched.credential)]
    launched.argv = argv
    launched.process = subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=slave, preexec_fn=controlling_terminal,
                                        env={**os.environ, "PYTHONUNBUFFERED": "1"})
    launched.survived = False
    launched.cookie = launched.csrf = None
    N.LAUNCHED.append(launched)
    os.close(slave)  # the launcher's few lines fit the terminal buffer: nothing reads the master
    launched.wait_up()
    run_id, _p = launched.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    launched.wait_ready(run_id)
    os.close(master)  # hang-up: SIGHUP to the session leader, later writes to the terminal fail with EIO
    code = launched.process.wait(timeout=30)
    assert code == 0
    assert not (launched.credential / "local-client.json").exists()
    record = record_from_store(launched.data, run_id)
    assert record["state"] == "stopped" and record["runtimeStatus"]["execution"]["stopReason"] == "user-cancel"
    assert record["runtimeStatus"]["execution"]["cleanup"] == "released"
    relaunched = N.Launcher(tmp_path / "l2", data=launched.data, policy=launched.policy).wait_up()
    assert relaunched.run(run_id)["state"] == "stopped"
    relaunched.stop()


def _drain(fd):
    try:
        while os.read(fd, 4096):
            pass
    except OSError:
        pass


def _rsp_exchanges(log_text):
    """(packet GDB wrote, payload of the next stub packet GDB read) from a `set remotelogfile` log."""
    exchanges, last = [], None
    for line in log_text.splitlines():
        if line.startswith("w ") and "$" in line:
            last = line.split("$", 1)[1].rsplit("#", 1)[0]
        elif line.startswith("r ") and "$" in line and last is not None:
            exchanges.append((last, line.split("$", 1)[1].rsplit("#", 1)[0]))
            last = None
    return exchanges


def test_r4_x9r4_01_a_6_s_stub_stall_causes_no_retransmission_and_no_desync(launcher, fw, tmp_path, monkeypatch):
    """DX-T009 r4 (erratum E-32, review X9R4-01): the forwarder is a transparent relay and every DX-controlled GDB
    launch sets `remotetimeout` (30 s). The session's Renode (with the forwarder inside it) is stopped for 6 s while GDB
    waits for the acknowledgement of a breakpoint insertion: GDB waits instead of retransmitting, so its packet log
    shows no timeout and no repeated write, and every stepped `vCont;s` gets a stop reply (no desynchronisation)."""
    monkeypatch.setenv("DX_GDB_REMOTELOG_DIR", str(tmp_path / "rsp"))
    run_id, _p = launcher.session(fw["firmware-v1"], N.debug_session(N.workspace_key()))
    value = launcher.wait_ready(run_id)
    assert value["readiness"]["status"] == "ready", value
    gdb = N.GdbMi(fw["paths"]["firmware-v1"])
    try:
        for command in N.REGIONS:
            gdb.command('-interpreter-exec console "' + command + '"')
        result, lines = gdb.command(f"-target-select extended-remote {socket_path(value)}")
        assert result and "^connected" in result, lines
        gdb.command('-interpreter-exec console "monitor start"')
        gdb.command("-break-insert main")
        result, _lines = gdb.command("-exec-continue")
        assert "^running" in result
        stopped, lines = gdb.wait_stopped(60)
        assert stopped and "breakpoint-hit" in stopped, lines
        gdb.command("-break-insert IP_IRQHandler")
        renode = sandbox(launcher)["renode"]
        for index in range(6):
            if index == 2:  # the stall: GDB sends the breakpoint insertions of the next step to a stopped stub
                for pid in renode:
                    os.kill(pid, signal.SIGSTOP)
                gdb.process.stdin.write("777-exec-step-instruction\n")
                gdb.process.stdin.flush()
                time.sleep(6)
                for pid in renode:
                    os.kill(pid, signal.SIGCONT)
            else:
                result, _lines = gdb.command("-exec-step-instruction")
                assert result and "^running" in result, result
            stopped, lines = gdb.wait_stopped(60)
            assert stopped, lines
            result, lines = gdb.command("-data-evaluate-expression $pc")
            assert result and "^done" in result, lines
        log = "".join(path.read_text(errors="replace") for path in sorted((tmp_path / "rsp").glob("*.remote")))
        assert "<Timeout" not in log.replace("<Timeout: 0 seconds>", ""), log[-3000:]  # no ack timeout
        # every packet GDB writes is acknowledged before GDB writes the next one (a retransmission would be a second
        # write of a packet with no "+" read in between)
        unacked = None
        for line in log.splitlines():
            if line.startswith("w ") and "$" in line:
                assert unacked is None, ("written again before an acknowledgement", unacked, line)
                unacked = line
            elif line.startswith("r ") and line[2:].replace("<Timeout: 0 seconds>", "").lstrip().startswith("+"):
                unacked = None
        steps = [(sent, reply) for sent, reply in _rsp_exchanges(log) if sent.startswith("vCont;s")]
        assert len(steps) == 6 and all(reply[:1] in ("S", "T") for _sent, reply in steps), steps
    finally:
        gdb.close()  # GDB's exit detaches: the session ends by itself
    final = launcher.wait_terminal(run_id)
    assert final["stopReason"] == "debugger-detached" and final["cleanup"] == "released", final
    [session_log] = launcher.data.glob(f"platform-runtime/renode.verilator.dev/*/{run_id}.dx.argus/dx-session-log.txt")
    assert "forwarder dropped" not in session_log.read_text()  # nothing is deduplicated any more
