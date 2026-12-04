"""DX-T006 MM-01..MM-05 (live GDB/MI stimuli) and MM-10 (the RSP filter inside the pinned Renode).

contracts/debug-session.md section 8. MM-01..MM-05 run on debug sessions halted at `dx_probe_after_start`
of the probe ELF; after the stimuli the firmware runs to the end and `P` must equal the unhalted baseline.
MM-10 executes `RSP_FILTER_SOURCE` and one common-subset driver both under CPython and inside the pinned
Renode's embedded IronPython 2.7.12 over the MM-06..MM-09 corpora and compares the decisions byte for byte.
"""

from __future__ import annotations

import re
import subprocess
import time

import pytest

import dx_native as N
from xverse_studio_dx.provider.session_templates import RSP_FILTER_SOURCE
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

GOOD_VERDICT = 0x600D600D
STIMULI = ['-data-evaluate-expression "*(unsigned*)0x40000010"', "-data-read-memory-bytes 0x40000000 16"]


@pytest.fixture(scope="module")
def fw():
    paths = N.firmware()
    return {name: path.read_bytes() for name, path in paths.items()} | {"paths": paths}


@pytest.fixture(scope="module")
def launcher(tmp_path_factory):
    N.LAUNCHED.clear()
    launched = N.Launcher(tmp_path_factory.mktemp("mm") / "l1").wait_up()
    yield launched
    launched.stop()
    assert N.reap_survivors() == 0


@pytest.fixture(scope="module")
def p_base(launcher, fw):
    run_id, _p = launcher.session(fw["firmware-probe"], N.RUN)
    final = launcher.wait_terminal(run_id, timeout=90)
    assert final["observation"]["words"]["verdictWord"] == GOOD_VERDICT
    return final["observation"]["words"]["mailboxResult"]


class Halted:
    def __init__(self, launcher, fw, *, regions=True):
        self.launcher = launcher
        self.run_id, _p = launcher.session(fw["firmware-probe"], N.debug_session(N.workspace_key()))
        value = launcher.wait_ready(self.run_id)
        self.gdb = N.GdbMi(fw["paths"]["firmware-probe"])
        if regions:
            for command in N.REGIONS:
                self.cli(command)
        result, lines = self.gdb.command(f"-target-select extended-remote {value['debug']['attach']['socketPath']}")
        assert result and "^connected" in result, lines
        if not regions:
            self.cli("mem auto")
        self.cli("monitor start")
        self.gdb.command("-break-insert dx_probe_after_start")
        self.gdb.command("-exec-continue")
        stopped, lines = self.gdb.wait_stopped(60)
        assert stopped and "breakpoint-hit" in stopped, lines

    def cli(self, command):
        return self.gdb.command('-interpreter-exec console "' + command + '"')

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        """On a failed assertion: end the session so later cases can start."""
        if self.launcher.run(self.run_id)["state"] not in ("stopped", "failed"):
            self.launcher.command(self.run_id, "stop")
            self.launcher.wait_terminal(self.run_id)
        if self.gdb.process.poll() is None:
            self.gdb.process.kill()
        return False

    def finish(self):
        self.gdb.command("-break-delete")
        self.gdb.command("-exec-continue")
        time.sleep(2.0)
        self.launcher.command(self.run_id, "stop")
        final = self.launcher.wait_terminal(self.run_id)
        self.gdb.close()
        return final


def errors_for_aperture_children(gdb):
    result, lines = gdb.command('-var-create v * "*(unsigned(*)[7])0x40000000"')
    assert result and "^done" in result, lines
    result, lines = gdb.command("-var-list-children --all-values v")
    if result and result.startswith(str(gdb.token) + "^error"):
        return True
    # GDB/MI 15.2 reports an unreadable varobj child with an empty value (no number); each element is then
    # evaluated directly and must be an error, never a value.
    values = re.findall(r'child=\{name="v\.\d",exp="\d",numchild="0",value="([^"]*)"', result or "")
    assert len(values) == 7, result
    if any(value.strip() for value in values):
        return False
    for index in range(7):
        value, _lines = gdb.command(f'-data-evaluate-expression "((unsigned*)0x40000000)[{index}]"')
        if not (value and "^error" in value and "Cannot access memory" in value):
            return False
    return True


def test_mm01_mm02_mm03_generated_regions_refuse_in_gdb(launcher, fw, p_base):
    session = Halted(launcher, fw)
    with session:
        result, lines = session.gdb.command(STIMULI[0])
        assert result and "^error" in result and "Cannot access memory at address 0x40000010" in result, lines
        result, lines = session.gdb.command(STIMULI[1])
        assert result and "^error" in result, lines
        assert errors_for_aperture_children(session.gdb)
        final = session.finish()
        assert final["debug"]["refusedMmioReads"] == 0
        assert final["observation"]["words"]["mailboxResult"] == p_base


def test_mm04_regions_disabled_the_forwarder_refuses(launcher, fw, p_base):
    session = Halted(launcher, fw, regions=False)
    with session:
        result, _lines = session.gdb.command(STIMULI[0])
        assert result and "^error" in result
        result, _lines = session.gdb.command(STIMULI[1])
        assert result and "^error" in result
        assert errors_for_aperture_children(session.gdb)
        # attach.json counter-only updates are published at most every 50 ms (review X6-08, erratum E-15),
        # so the live count may lag the GDB error by that interval plus the owner's marker poll.
        live = launcher.wait(session.run_id, lambda value: value["debug"]["refusedMmioReads"] >= 3, timeout=2)
        assert live["debug"]["refusedMmioReads"] >= 3
        final = session.finish()
        assert final["debug"]["refusedMmioReads"] >= 3 and "DX_MMIO_READ_REFUSED" in final["reasonCodes"]
        assert final["observation"]["words"]["mailboxResult"] == p_base


def test_mm05_straddling_read_refused_ram_read_relayed(launcher, fw):
    session = Halted(launcher, fw, regions=False)
    with session:
        result, _lines = session.gdb.command("-data-read-memory-bytes 0x3ffffffc 8")
        assert result and "^error" in result
        result, lines = session.gdb.command("-data-read-memory-bytes 0x20000000 16")
        assert result and "^done" in result and 'contents="' in result, lines
        final = session.finish()
        assert final["debug"]["refusedMmioReads"] >= 1  # GDB may retry the refused straddling read


# -- MM-10 --------------------------------------------------------------------------------------------

DRIVER = """\
HEXCHARS = "0123456789abcdef"


def to_hex(data):
    out = []
    for value in data:
        out.append(HEXCHARS[value // 16] + HEXCHARS[value % 16])
    return "".join(out)


def from_hex(text):
    data = bytearray()
    index = 0
    while index + 1 < len(text):
        data.append(HEXCHARS.index(text[index]) * 16 + HEXCHARS.index(text[index + 1]))
        index = index + 2
    return data


class RecordingLock(object):
    def __init__(self):
        self.calls = 0

    def acquire(self):
        self.calls = self.calls + 1

    def release(self):
        pass


def run_corpus(corpus_path, output_path):
    source = open(corpus_path, "r")
    lines = []
    number = 0
    for line in source.read().split("\\n"):
        if not line:
            continue
        parts = line.split(" ")
        lock = RecordingLock()
        flt = RspFilter(lock, parts[0] == "refuse")
        stub = bytearray()
        client = bytearray()
        closed = 0
        chunks = []
        if len(parts) > 1 and parts[1]:
            chunks = parts[1].split(",")
        for chunk in chunks:
            for action in flt.client(from_hex(chunk)):
                if action[0] == "stub":
                    stub.extend(action[1])
                elif action[0] == "client":
                    client.extend(action[1])
                else:
                    closed = 1
        lines.append('{"case":%d,"stub":"%s","client":"%s","closed":%d,"refused":%d,"unsupported":%d,"locks":%d}' % (
            number, to_hex(stub), to_hex(client), closed, flt.refused_mmio, flt.unsupported, lock.calls))
        number = number + 1
    source.close()
    target = open(output_path, "w")
    target.write("\\n".join(lines) + "\\n")
    target.close()
"""


def test_mm10_filter_decisions_identical_under_cpython_and_renode_ironpython(tmp_path):
    corpus = N.mm10_corpus()
    assert sum(1 for _mode, _chunks in corpus) >= 200
    work = tmp_path / "mm10"
    work.mkdir()
    corpus_path = work / "corpus.txt"
    corpus_path.write_text("".join(mode + " " + ",".join(chunk.hex() for chunk in chunks) + "\n"
                                   for mode, chunks in corpus))
    # CPython.
    namespace = {}
    exec(compile(RSP_FILTER_SOURCE + "\n" + DRIVER, "mm10", "exec"), namespace)  # noqa: S102
    namespace["run_corpus"](str(corpus_path), str(work / "cpython.jsonl"))
    # Renode's embedded IronPython: the same source text, run by `include` and followed by `quit`.
    script = work / "mm10.py"
    script.write_text(RSP_FILTER_SOURCE + "\n" + DRIVER + "\n"
                      f'run_corpus("{corpus_path}", "{work / "ironpython.jsonl"}")\n'
                      'monitor.Parse("quit")\n')
    resc = work / "mm10.resc"
    resc.write_text(f"include @{script}\n")
    for name in ("home", "tmp"):
        (work / name).mkdir(mode=0o700)
    environment = {"DOTNET_EnableDiagnostics": "0", "HOME": str(work / "home"), "TMPDIR": str(work / "tmp"),
                   "XVERSE_TRACE_MODE": "none"}
    renode = N.env_path("RENODE_ROOT") / "renode"
    process = subprocess.run([str(N.env_path("DX_BWRAP")), "--unshare-user", "--unshare-net", "--unshare-pid",
                              "--die-with-parent", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
                              "--bind", str(work), str(work), "--", str(renode), "--disable-xwt", "--plain", "-P",
                              "-1", "--hide-log", "--hide-analyzers", str(resc)], env=environment,
                             stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    assert (work / "ironpython.jsonl").exists(), process.stdout[-2000:] + process.stderr[-2000:]
    cpython = (work / "cpython.jsonl").read_bytes()
    ironpython = (work / "ironpython.jsonl").read_bytes()
    assert cpython.count(b"\n") == len(corpus)
    assert ironpython == cpython
    print(f"MM-10 cases={len(corpus)} bytes={len(cpython)} sha256={N.H(cpython)}")
