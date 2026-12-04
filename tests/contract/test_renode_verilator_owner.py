"""STV-T004: persistent renode.verilator owner, lifecycle mechanics and failure classification.

Every lifecycle case uses the actual enrolled reference bundle/trust/runtime (env.sh), the actual
installed adapter admission and host permit, the real public `PublicExecutionService` and the real
public `FixedProcessInstallation`/`OwnedChild`. Cases marked "fake child" replace only the launched
executable with a protocol-faithful script that renders nothing itself: it reads the backend-rendered
`run.resc`/`capture.py` and follows the fixed ready/capture/stop protocol. These cases prove owner,
deadline, control, cleanup and fencing mechanics; they are NOT native Renode execution evidence.

The product's closed child environment (amendment A-001) and child-env directory are used unchanged
by every lifecycle case; the stand-in reads its settings from `fake-child.json`. Native Renode cases
live in tests/integration/test_renode_verilator_execution.py.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import time

import psutil
import pytest
from jsonschema import Draft202012Validator

from xverse_studio.blueprints import rtl_cosim
from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.providers.backend_task import BackendTask
from xverse_studio.providers.renode_verilator import enrollment as rtl
from xverse_studio.providers.renode_verilator import execution, installed_binding
from xverse_studio.providers.renode_verilator import owner as owner_module
from xverse_studio.storage.core import Problem, canonical, digest
from xverse_studio.xdl import XDLAdapter

ENV = {name: os.environ.get(name) for name in ("RENODE_ROOT", "RTL_BUNDLE", "RTL_TRUST_CANDIDATE", "PLATFORM_WT")}
REQUIRES = pytest.mark.skipif(not all(ENV.values()), reason="Requires the enrolled RTL reference inputs (env.sh).")
RENODE = Path(ENV["RENODE_ROOT"] or "/nonexistent")
BUNDLE = Path(ENV["RTL_BUNDLE"] or "/nonexistent")
TRUST = Path(ENV["RTL_TRUST_CANDIDATE"] or "/nonexistent")
CONTRACTS = Path(ENV["PLATFORM_WT"] or "/nonexistent") / "specs/024-rtl-verification-studio/contracts"
ORACLE = {"poll-and-irq": {"verdictWord": 0x600D600D, "irqCount": 1, "mailboxResult": 0x23456789, "stage": 8,
                           "ipStatus": 2, "ipResult": 0x23456789, "pending": 0},
          "irq-disconnected": {"verdictWord": 0xBAD00008, "irqCount": 0, "mailboxResult": 1, "stage": 6,
                               "ipStatus": 2, "ipResult": 0x23456789, "pending": 1}}

# The fake child follows the fixed protocol of capture.py.in exactly; FAKE_MODE selects one deviation.
FAKE_CHILD = r'''#!{python} -I
import json, os, re, signal, sys, time
args = sys.argv[1:]
if tuple(args[:-1]) != ("--disable-xwt", "--plain", "-P", "-1", "--hide-log", "--hide-analyzers"):
    sys.exit(90)
script = open(args[-1]).read()
source = open(re.search(r"^include @(\S+)$", script, re.M).group(1)).read()
def const(name):
    return re.search("^" + name + ' = "([^"]*)"$', source, re.M).group(1)
directory = const("_DIRECTORY")
identity = {key: const(name) for key, name in (("runId", "_RUN_ID"), ("snapshotId", "_SNAPSHOT_ID"),
    ("captureNonce", "_CAPTURE_NONCE"), ("planDigest", "_PLAN_DIGEST"), ("inputSemanticDigest", "_INPUT_SEMANTIC_DIGEST"),
    ("installationDigest", "_INSTALLATION_DIGEST"), ("firmwareDigest", "_FIRMWARE_DIGEST"), ("modelDigest", "_MODEL_DIGEST"))}
case = const("_CASE_ID")
settings = json.load(open(os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "fake-child.json")))
mode = settings.get("FAKE_MODE", "normal")
delay = float(settings.get("FAKE_DELAY", "0"))
copy = settings.get("FAKE_COPY")
if copy:
    # The launched environment exactly as exec'd (not Python's view), for the A-001 table assertion.
    with open(copy + ".environ", "wb") as stream:
        stream.write(open("/proc/self/environ", "rb").read())
oracle = ORACLE_TEXT[case]
def C(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
def publish(name, data):
    with open(directory + name + ".tmp", "wb") as stream:
        stream.write(data)
    os.rename(directory + name + ".tmp", directory + name)
    if copy:
        with open(copy + "." + name, "wb") as stream:
            stream.write(data)
if mode == "exit-before-ready":
    sys.exit(3)
if mode == "never-ready":
    time.sleep(60)
    sys.exit(4)
time.sleep(delay if mode == "delay-ready" else 0)
ready = {"schemaVersion": "xverse.hardware-ready/1.0", **identity}
if mode == "ready-wrong-identity":
    ready["captureNonce"] = "0" * 32
publish("ready.json", C(ready))
if mode == "never-capture":
    time.sleep(60)
    sys.exit(5)
if mode == "exit-before-capture":
    time.sleep(delay)
    sys.exit(7)
time.sleep(delay if mode in ("delay-capture", "exit-after-capture") else 0)
capture = {"schemaVersion": "xverse.hardware-capture/1.0", **identity, "contractRef": "urn:xverse:verification:m55-apb3-reference:v1",
           "caseId": case, "snapshots": [{"phase": "after-run", "requestedVirtualTimeNs": 100000000, "raw": oracle},
                                         {"phase": "after-settle", "requestedVirtualTimeNs": 110000000, "raw": oracle}]}
if mode == "capture-invalid":
    capture["snapshots"][1]["raw"]["pending"] = True
if mode == "capture-wrong-nonce":
    capture["captureNonce"] = "1" * 32
publish("capture.json", C(capture))
if mode == "exit-after-capture":
    sys.exit(0)
if mode == "ignore-stop":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    time.sleep(60)
expected = C({"schemaVersion": "xverse.hardware-stop/1.0", "runId": identity["runId"], "captureNonce": identity["captureNonce"]})
start = time.monotonic()
while time.monotonic() - start < 30:
    try:
        if open(directory + "stop.json", "rb").read() == expected:
            sys.exit(0)
    except OSError:
        pass
    time.sleep(0.01)
sys.exit(6)
'''


def C(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


@contextmanager
def owned(root):
    with prepare_root(root) as prepared, own_root(prepared) as anchor:
        yield anchor


@pytest.fixture
def enrolled(tmp_path):
    """A fresh data root per case: one owner, one service root and one claim record per test."""
    with owned(tmp_path / "data") as anchor:
        enrollment = rtl.enroll(anchor, renode_root=RENODE, bundle_root=BUNDLE, trust_record=TRUST)
        binding = installed_binding(enrollment)
        yield binding
        owner = binding._owner
        if owner is not None:
            for task in (owner.task,):
                if task is not None:
                    try:
                        task.wait(15)
                    except TimeoutError:
                        pass
            owner.close()


class FakeSettings(dict):
    """Stand-in settings in `fake-child.json` next to the stand-in executable, rewritten on every change.

    The stand-in reads the file when it starts; nothing passes through the closed child environment.
    """

    def __init__(self, path, **values):
        super().__init__(**values)
        self.path = path
        self._write()

    def _write(self):
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(dict(self), sort_keys=True))
        os.replace(temporary, self.path)

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self._write()

    def update(self, *args, **kwargs):
        super().update(*args, **kwargs)
        self._write()


@pytest.fixture
def fake_child(tmp_path, monkeypatch):
    """Replace only the launched executable (and its trusted pin); returns the settings writer.

    The product's closed child environment, child-env directory and launch path are used unchanged.
    """
    script = tmp_path / "fake-renode"
    script.write_text(FAKE_CHILD.replace("{python}", os.path.realpath(sys.executable)).replace(
        "ORACLE_TEXT", repr(ORACLE)))
    script.chmod(0o700)
    settings = FakeSettings(tmp_path / "fake-child.json", FAKE_MODE="normal", FAKE_COPY=str(tmp_path / "copy"))
    monkeypatch.setattr(execution, "apphost", lambda _enrollment: script)
    monkeypatch.setattr(execution.RenodeRun, "_trusted_apphost_digest", lambda self: H(script.read_bytes()))
    yield settings
    for process in psutil.Process().children(recursive=True):
        try:
            if str(script) in " ".join(process.cmdline()):
                process.kill()
                process.wait(5)
        except psutil.Error:
            pass


def ready_sources(binding, case_id="poll-and-irq"):
    build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
    resources = rtl_cosim.static_resources()
    resources.update(rtl_cosim.apply_enrolled_build(resources, build, case_id))
    documents = {"xdl/" + rtl_cosim.FILENAMES[k]: rtl_cosim.serialize(v) for k, v in resources.items()}
    return documents, XDLAdapter().compile(documents)


def make_run(binding, base, case_id="poll-and-irq", run_id=None):
    """A backend-owned run directory as generic dispatch writes it (request.json + owner.key)."""
    documents, compiled = ready_sources(binding, case_id)
    assert compiled["valid"], compiled["diagnostics"]
    run_id = run_id or "run-" + secrets.token_hex(8)
    snapshot = {"snapshotId": "snap-" + secrets.token_hex(8), "providerId": "renode.verilator",
                "documents": documents, "plan": compiled["plan"], "planDigest": compiled["planDigest"],
                "semanticDigest": compiled["semanticDigest"],
                "configuration": binding.admitted_configuration(documents, compiled),
                "providerIdentity": binding.descriptor()}
    snapshot["snapshotDigest"] = digest(snapshot)
    root = base / "runs" / run_id
    root.mkdir(parents=True)
    (root / "owner.key").write_bytes(secrets.token_bytes(32))
    (root / "request.json").write_bytes(C({"runId": run_id, "operationId": "op-" + secrets.token_hex(8),
                                          "snapshot": snapshot, "configuration": snapshot["configuration"]}))
    return root


def dispatch(binding, root):
    task = binding.prepare_backend_task(root)
    assert type(task) is BackendTask
    task.start()
    return task


def state(root):
    return json.loads((root / "state.json").read_bytes())


def wait_for(predicate, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            value = predicate()
        except (OSError, ValueError, KeyError):
            value = None  # the report is published atomically shortly after task entry
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition not reached")


def command(root, kind, operation_id=None, *, secret=None, extra=None):
    unsigned = {"operationId": operation_id or "op-" + secrets.token_hex(8), "kind": kind}
    key = secret if secret is not None else (root / "owner.key").read_bytes()
    body = {**unsigned, "signature": hmac.new(key, canonical(unsigned).encode(), hashlib.sha256).hexdigest(),
            **(extra or {})}
    tmp = root / ".command.tmp"
    tmp.write_bytes(canonical(body).encode())
    os.replace(tmp, root / "command.json")
    return unsigned["operationId"]


def finished(binding, root, task, timeout=20):
    assert task.wait(timeout) in (0, 1)
    report = state(root)
    assert report["state"] in ("stopped", "failed")
    return report, report["runtimeStatus"]["execution"]


def staging_of(binding, root):
    return binding._owner.staging_root / root.name


def assert_public_execution_shape(execution_facts):
    assert execution_facts["processExitCode"] is None
    assert execution_facts["exitCodeAvailability"] == "unsupported-by-public-handle"
    assert set(execution_facts["reasonCodes"]) <= set(execution.REASON_CODES)
    assert execution_facts["stopReason"] in (None, *execution.STOP_REASONS)


# =====================================================================================
# Pure contract helpers
# =====================================================================================

def test_child_environment_table():
    """Amendment A-001 table, compared with literal dicts: four entries in `none`, six in `vcd`."""
    child_env = Path("/data/platform-runtime/renode.verilator/staging/run-1/cpu/child-env")
    none = execution.closed_child_environment(child_env, "none", None, None)
    assert none == {
        "DOTNET_EnableDiagnostics": "0",
        "HOME": "/data/platform-runtime/renode.verilator/staging/run-1/cpu/child-env/home",
        "TMPDIR": "/data/platform-runtime/renode.verilator/staging/run-1/cpu/child-env/tmp",
        "XVERSE_TRACE_MODE": "none",
    }
    vcd = execution.closed_child_environment(child_env, "vcd", "run-1", "ab" * 16)
    assert vcd == {
        "DOTNET_EnableDiagnostics": "0",
        "HOME": "/data/platform-runtime/renode.verilator/staging/run-1/cpu/child-env/home",
        "TMPDIR": "/data/platform-runtime/renode.verilator/staging/run-1/cpu/child-env/tmp",
        "XVERSE_TRACE_MODE": "vcd",
        "XVERSE_TRACE_NONCE": "abababababababababababababababab",
        "XVERSE_TRACE_RUN_ID": "run-1",
    }
    # ASCII byte order of name, as the launch tuple hashes it in order.
    assert list(none) == sorted(none) and list(vcd) == sorted(vcd)
    for args in ((Path("child-env"), "none", None, None), (child_env, "fst", None, None),
                 (child_env, "none", "run-1", None), (child_env, "vcd", None, "ab" * 16),
                 (child_env, "vcd", "run 1", "ab" * 16), (child_env, "vcd", "run-1", "AB" * 16)):
        with pytest.raises(ValueError):
            execution.closed_child_environment(*args)


def test_child_env_directory_rules(tmp_path):
    from xverse_studio.security.managed_io import create_directory

    with create_directory(tmp_path, tmp_path / "anchored") as anchor:
        child_env = execution.create_child_env_directory(anchor, tmp_path / "anchored")
        assert child_env == tmp_path / "anchored" / "child-env"
        for path in (child_env, child_env / "home", child_env / "tmp"):
            assert stat.S_IMODE(path.lstat().st_mode) == 0o700 and path.is_dir() and not path.is_symlink()
        assert sorted(p.name for p in child_env.iterdir()) == ["home", "tmp"]
        execution.verify_child_env_directory(child_env)
        with pytest.raises(execution.RunFailure) as again:  # exclusive: an existing path refuses
            execution.create_child_env_directory(anchor, tmp_path / "anchored")
        assert again.value.code == "RTL_ARTIFACT_UNAVAILABLE"


def test_fixed_direct_command_shape_and_path_grammar():
    assert execution.direct_arguments(Path("/data/platform-runtime/renode.verilator/staging/run-1/cpu/run.resc")) == (
        "--disable-xwt", "--plain", "-P", "-1", "--hide-log", "--hide-analyzers",
        "/data/platform-runtime/renode.verilator/staging/run-1/cpu/run.resc")
    for unsafe in ("relative/run.resc", "/with space/run.resc", "/semi;colon/run.resc", "/quote\"/run.resc"):
        with pytest.raises(execution.RunFailure) as info:
            execution.direct_arguments(unsafe)
        assert info.value.code == "RTL_INSTALLATION_UNAVAILABLE"


def test_template_rendering_is_exact_and_grammar_checked():
    template = b"A %%RUN_ID%% B %%OUTPUT_DIRECTORY%%/\n"
    assert execution.render_template(template, {"RUN_ID": "run-1", "OUTPUT_DIRECTORY": "/a/b"}) == b"A run-1 B /a/b/\n"
    for values, code in (({"RUN_ID": "run-1"}, "RTL_INSTALLATION_CHANGED"),
                         ({"RUN_ID": "run-1", "OUTPUT_DIRECTORY": "/a/b", "EXTRA": "x"}, "RTL_INSTALLATION_CHANGED"),
                         ({"RUN_ID": "run 1", "OUTPUT_DIRECTORY": "/a/b"}, "RTL_INSTALLATION_UNAVAILABLE"),
                         ({"RUN_ID": "run-1", "OUTPUT_DIRECTORY": "/a/../b"}, "RTL_INSTALLATION_UNAVAILABLE"),
                         ({"RUN_ID": "run-1", "OUTPUT_DIRECTORY": "a/b"}, "RTL_INSTALLATION_UNAVAILABLE"),
                         ({"RUN_ID": '"); quit #', "OUTPUT_DIRECTORY": "/a"}, "RTL_INSTALLATION_UNAVAILABLE")):
        with pytest.raises(execution.RunFailure) as info:
            execution.render_template(template, values)
        assert info.value.code == code


def identity():
    return {"runId": "run-1", "snapshotId": "snap-1", "captureNonce": "a" * 32, "planDigest": "sha256:" + "1" * 64,
            "inputSemanticDigest": "sha256:" + "2" * 64, "installationDigest": "sha256:" + "3" * 64,
            "firmwareDigest": "sha256:" + "4" * 64, "modelDigest": "sha256:" + "5" * 64}


def capture_value(case_id="poll-and-irq", ident=None):
    return {"schemaVersion": "xverse.hardware-capture/1.0", **(ident or identity()),
            "contractRef": "urn:xverse:verification:m55-apb3-reference:v1", "caseId": case_id,
            "snapshots": [{"phase": "after-run", "requestedVirtualTimeNs": 100000000, "raw": dict(ORACLE[case_id])},
                          {"phase": "after-settle", "requestedVirtualTimeNs": 110000000,
                           "raw": dict(ORACLE[case_id])}]}


def test_stop_marker_bytes_equal_the_fixed_script_comparison():
    marker = execution.stop_marker(identity())
    assert marker == b'{"captureNonce":"' + b"a" * 32 + b'","runId":"run-1","schemaVersion":"xverse.hardware-stop/1.0"}'
    assert len(marker) <= execution.STOP_LIMIT


@REQUIRES
def test_capture_and_ready_validation_follow_the_closed_contract():
    schema = json.loads((CONTRACTS / "capture.schema.json").read_text())
    for case_id in ORACLE:
        value = capture_value(case_id)
        Draft202012Validator(schema).validate(value)
        assert execution.validate_capture(C(value), identity(), case_id) == value
    good = C(capture_value())

    def mutated(change):
        value = capture_value()
        change(value)
        return C(value)

    invalid = [
        mutated(lambda v: v["snapshots"][0]["raw"].update(stage=True)),
        mutated(lambda v: v["snapshots"][0]["raw"].update(stage=2 ** 32)),
        mutated(lambda v: v["snapshots"][0]["raw"].pop("pending")),
        mutated(lambda v: v.update(extra=1)),
        mutated(lambda v: v["snapshots"].reverse()),
        mutated(lambda v: v["snapshots"].append(v["snapshots"][0])),
        mutated(lambda v: v.update(schemaVersion="xverse.hardware-capture/2.0")),
        mutated(lambda v: v["snapshots"][1].update(requestedVirtualTimeNs=100000000)),
        good.replace(b'"stage":8', b'"stage":8.0', 1),
        good.replace(b'{"captureNonce"', b'{"caseId":"poll-and-irq","captureNonce"', 1),
        b"\xef\xbb\xbf" + good, b"", b"x" * (execution.CAPTURE_LIMIT + 1), b"[]",
    ]
    for data in invalid:
        with pytest.raises(execution.RunFailure) as info:
            execution.validate_capture(data, identity(), "poll-and-irq")
        assert info.value.code == "RTL_RESULT_INVALID", data[:80]
    for change in (lambda v: v.update(captureNonce="b" * 32), lambda v: v.update(runId="run-2")):
        with pytest.raises(execution.RunFailure) as info:
            execution.validate_capture(mutated(change), identity(), "poll-and-irq")
        assert info.value.code == "RTL_RESULT_IDENTITY_MISMATCH"
    with pytest.raises(execution.RunFailure) as info:
        execution.validate_capture(good, identity(), "irq-disconnected")
    assert info.value.code == "RTL_RESULT_IDENTITY_MISMATCH"
    ready = execution.expected_ready(identity())
    assert execution.validate_ready(C(ready), identity()) == ready
    with pytest.raises(execution.RunFailure) as info:
        execution.validate_ready(C({**ready, "captureNonce": "c" * 32}), identity())
    assert info.value.code == "RTL_RESULT_IDENTITY_MISMATCH"
    for data in (C({**ready, "extra": 1}), C({k: v for k, v in ready.items() if k != "runId"}), b"{", b"x" * 4097):
        with pytest.raises(execution.RunFailure) as info:
            execution.validate_ready(data, identity())
        assert info.value.code == "RTL_READY_INVALID"


def test_signed_command_reader_admits_only_verified_stop_and_cancel(tmp_path):
    secret = secrets.token_bytes(32)
    reader = execution.ControlReader(tmp_path, secret)
    assert reader.read() is None
    operation = command(tmp_path, "stop", "op-1", secret=secret)
    assert reader.read() == {"operationId": operation, "kind": "stop"}
    command(tmp_path, "cancel", "op-2", secret=secret)
    assert reader.read() == {"operationId": "op-2", "kind": "cancel"}
    rejected = [
        lambda: command(tmp_path, "stop", "op-3", secret=b"other"),
        lambda: command(tmp_path, "pause", "op-4", secret=secret),
        lambda: command(tmp_path, "stop", "op-5", secret=secret, extra={"expectedStateVersion": 1}),
        lambda: command(tmp_path, "stop", "bad id", secret=secret),
        lambda: (tmp_path / "command.json").write_bytes(
            b'{"kind":"stop","kind":"stop","operationId":"op-6","signature":"' + b"0" * 64 + b'"}'),
        lambda: (tmp_path / "command.json").write_bytes(b" " * (execution.COMMAND_LIMIT + 1)),
    ]
    for count, make in enumerate(rejected, 1):
        make()
        assert reader.read() is None
        assert reader.rejected == count
    (tmp_path / "command.json").unlink()
    target = tmp_path / "elsewhere.json"
    unsigned = {"operationId": "op-7", "kind": "stop"}
    target.write_bytes(canonical({**unsigned, "signature": hmac.new(secret, canonical(unsigned).encode(),
                                                                     hashlib.sha256).hexdigest()}).encode())
    (tmp_path / "command.json").symlink_to(target)
    assert reader.read() is None


def test_terminal_intent_is_first_wins_without_deadline_renewal():
    intent = execution.TerminalIntent()
    assert intent.select("user-stop", operation_id="op-1")
    reason, operation, selected, deadline = intent.snapshot()
    assert intent.event.is_set() and deadline == selected + execution.CLEANUP_SECONDS
    time.sleep(0.01)
    assert not intent.select("completed") and not intent.select("user-stop", operation_id="op-1")
    assert intent.snapshot() == (reason, operation, selected, deadline) == ("user-stop", "op-1", selected, deadline)
    assert intent.refused == ["completed", "user-stop"]


@pytest.mark.parametrize("intent,failure,facts,capture,sdk,expected", [
    ("completed", None, {"childState": "released", "cleanup": {"cpu-start": "released"}, "startupComplete": True,
                         "stopMarkerPublished": True, "exitObserved": "after-stop-marker"},
     "valid", "released", ("completed", [], "released", "stopped")),
    ("completed", None, {"childState": "released", "cleanup": {"cpu-start": "released"}, "startupComplete": True,
                         "stopMarkerPublished": True, "escalated": True}, "valid", "released",
     ("completed", ["RTL_CLEANUP_FAILED"], "failed", "failed")),  # cleanup and its reason agree (M1-03)
    # Exit first observed after completion was selected: recorded as observed, released, not a failure.
    ("completed", None, {"childState": "released", "cleanup": {"cpu-start": "released"}, "startupComplete": True,
                         "stopMarkerPublished": False, "exitObserved": "before-stop-marker"}, "valid", "released",
     ("completed", [], "released", "stopped")),
    ("user-cancel", "RTL_CANCELLED", {"childState": "released", "cleanup": {}, "startupComplete": False}, None,
     "released", ("user-cancel", ["RTL_CANCELLED"], "released", "stopped")),
    ("unexpected-exit", "MPX-RUNTIME-EXITED", {"childState": "released", "cleanup": {}, "startupComplete": True},
     "valid", "released", ("unexpected-exit", ["RTL_PROCESS_EXITED_UNEXPECTEDLY"], "released", "failed")),
    (execution.SDK_CLEANUP, "MPX-RUN-DEADLINE", {"childState": "released", "cleanup": {}, "startupComplete": True},
     None, "released", ("wall-timeout", ["RTL_WALL_TIMEOUT", "RTL_RESULT_MISSING"], "released", "failed")),
    (execution.SDK_CLEANUP, "RTL_STARTUP_TIMEOUT", {"childState": "released", "cleanup": {}, "failure":
     "RTL_STARTUP_TIMEOUT", "startupComplete": False}, None, "released",
     ("startup-timeout", ["RTL_STARTUP_TIMEOUT"], "released", "failed")),
    ("completed", None, {"childState": "unknown", "cleanup": {"cpu-start": "unknown"}, "startupComplete": True},
     "valid", "unknown", ("completed", ["RTL_CLEANUP_UNKNOWN"], "unknown", "failed")),
    ("result-invalid", None, {"childState": "released", "cleanup": {}, "startupComplete": True}, "RTL_RESULT_INVALID",
     "released", ("result-invalid", ["RTL_RESULT_INVALID"], "released", "failed")),
])
def test_lifecycle_classification_keeps_independent_axes(intent, failure, facts, capture, sdk, expected):
    fact = None if capture is None else execution.MarkerFact(b"{}", None if capture == "valid" else capture)
    result = execution.classify(intent, failure, facts, fact, None, sdk)
    assert (result["stopReason"], result["reasonCodes"], result["cleanup"], result["studioState"]) == expected


# =====================================================================================
# Owner and lifecycle mechanics through the public service (actual admission)
# =====================================================================================

def _extra_file(child_env):
    (child_env / "extra").write_bytes(b"x")


def _mode_0755(child_env):
    child_env.chmod(0o755)


def _home_not_empty(child_env):
    (child_env / "home" / ".config").write_bytes(b"x")


def _tmp_symlink(child_env):
    (child_env / "tmp").rmdir()
    (child_env / "tmp").symlink_to("/tmp")


@REQUIRES
@pytest.mark.parametrize("damage", [_extra_file, _mode_0755, _home_not_empty, _tmp_symlink])
def test_child_env_precondition_failure_launches_nothing(enrolled, fake_child, tmp_path, monkeypatch, damage):
    """A <child-env> that breaks the directory rules at cpu-start fails startup; no child is acquired."""
    original = execution.RenodeRun._start_cpu

    def damaged(self, context):
        damage(self.child_env)
        return original(self, context)

    def forbidden(*args, **kwargs):
        raise AssertionError("a process was launched despite a child-env precondition failure")

    monkeypatch.setattr(execution.RenodeRun, "_start_cpu", damaged)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    report, facts = finished(enrolled, root, task)
    monkeypatch.undo()
    assert (report["state"], report["cleanup"], report["reason"]) == ("failed", "complete", "RTL_ARTIFACT_UNAVAILABLE")
    assert facts["reasonCodes"] == ["RTL_ARTIFACT_UNAVAILABLE"] and "startedAt" not in report
    assert facts["childState"] is None and report["platformStatus"]["failureCode"] == "RTL_ARTIFACT_UNAVAILABLE"
    assert facts["launchDigest"].startswith("sha256:")  # bound in cpu-prepare, never launched
    assert report["platformStatus"]["cleanup"] == "released" and not staging_of(enrolled, root).exists()
    assert enrolled._owner.describe()["claims"] == {root.name: "released"}
    enrolled._owner.assert_available()


@REQUIRES
@pytest.mark.parametrize("case_id", ["poll-and-irq", "irq-disconnected"])
def test_fake_child_normal_completion_waits_for_the_owned_stop_marker(enrolled, fake_child, tmp_path, case_id):
    root = make_run(enrolled, tmp_path, case_id)
    task = dispatch(enrolled, root)
    report, facts = finished(enrolled, root, task)
    assert_public_execution_shape(facts)
    assert report["state"] == "stopped" and report["cleanup"] == "complete" and "reason" not in report
    assert facts["stopReason"] == "completed" and facts["reasonCodes"] == [] and facts["cleanup"] == "released"
    # The child stayed alive after capture; it exited only after the owner published stop.json.
    assert facts["stopMarkerPublished"] is True and facts["exitObserved"] == "after-stop-marker"
    assert facts["signalledByPublicStop"] is False and facts["childState"] == "released"
    assert report["platformStatus"]["state"] == "stopped" and report["platformStatus"]["cleanup"] == "released"
    published = (tmp_path / "copy.capture.json").read_bytes()
    assert (root / "hardware-capture.json").read_bytes() == published
    assert facts["capture"] == {"byteDigest": H(published), "sizeBytes": len(published), "status": "verified",
                                "code": None}
    assert json.loads(published)["caseId"] == case_id
    assert (root / "hardware-ready.json").read_bytes() == (tmp_path / "copy.ready.json").read_bytes()
    # The launched child received exactly the closed A-001 table for this run, nothing inherited.
    launched = dict(item.split(b"=", 1) for item in (tmp_path / "copy.environ").read_bytes().split(b"\0") if item)
    child_env = staging_of(enrolled, root) / "cpu" / "child-env"
    assert {k.decode(): v.decode() for k, v in launched.items()} == execution.closed_child_environment(
        child_env, "none", None, None) == {"DOTNET_EnableDiagnostics": "0", "HOME": str(child_env / "home"),
                                           "TMPDIR": str(child_env / "tmp"), "XVERSE_TRACE_MODE": "none"}
    assert facts["generatedScriptDigest"].startswith("sha256:") and facts["launchDigest"].startswith("sha256:")
    assert int(facts["timing"]["intentToReleaseNs"]) <= 5 * 10 ** 9
    assert not staging_of(enrolled, root).exists()
    # Lifecycle evidence stays in the original public Maestro source; the Studio journal verifies.
    assert (enrolled._owner.service_root / (root.name + ".argus")).is_dir()
    from xverse_studio.evidence.reader import read_journal
    records, integrity = read_journal(root, report)
    assert integrity == "valid" and [r["payload"]["state"] for r in records if r["type"] == "run.state_changed"] == [
        "running", "stopping", "stopped"]
    assert enrolled._owner.describe()["claims"] == {root.name: "released"}
    public = (root / "state.json").read_bytes()
    for private in (str(tmp_path), str(RENODE), str(BUNDLE)):
        assert private.encode() not in public


@REQUIRES
def test_user_stop_while_waiting_for_capture_is_released_within_budget(enrolled, fake_child, tmp_path):
    fake_child["FAKE_MODE"] = "never-capture"
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    wait_for(lambda: state(root)["state"] == "running")
    operation = command(root, "stop")
    report, facts = finished(enrolled, root, task)
    assert_public_execution_shape(facts)
    assert (report["state"], facts["stopReason"], facts["reasonCodes"]) == ("stopped", "user-stop", ["RTL_CANCELLED"])
    result = report["commandResults"][operation]
    assert result["status"] == "completed" and result["platformStopOperationId"].startswith("stop-")
    assert result["platformStopOperationId"] == report["platformStatus"]["stopOperationId"]
    # The fake ignores the marker before capture: release used the public SIGTERM, inside 5 s from receipt.
    assert facts["signalledByPublicStop"] is True and facts["childState"] == "released"
    assert int(facts["timing"]["controlReceiptToReleaseNs"]) <= 5 * 10 ** 9
    assert facts["capture"] is None and not (root / "hardware-capture.json").exists()


@REQUIRES
def test_cancel_selected_during_delayed_startup_wins_over_a_late_marker(enrolled, fake_child, tmp_path):
    fake_child.update(FAKE_MODE="delay-ready", FAKE_DELAY="1.5")
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    wait_for(lambda: list((staging_of(enrolled, root) / "cpu").glob("run.resc")) if staging_of(
        enrolled, root).exists() else None)
    time.sleep(0.2)
    operation = command(root, "cancel")
    report, facts = finished(enrolled, root, task)
    assert report["state"] == "stopped" and "startedAt" not in report
    assert facts["stopReason"] == "user-cancel" and facts["reasonCodes"] == ["RTL_CANCELLED"]
    assert report["commandResults"][operation]["status"] == "completed"
    assert report["platformStatus"]["state"] == "failed" and report["platformStatus"]["cleanup"] == "released"
    assert facts["capture"] is None
    assert int(facts["timing"]["controlReceiptToReleaseNs"]) <= 5 * 10 ** 9


@REQUIRES
def test_invalid_duplicate_and_late_commands_never_renew_or_replace(enrolled, fake_child, tmp_path):
    fake_child["FAKE_MODE"] = "never-capture"
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    wait_for(lambda: state(root)["state"] == "running")
    command(root, "stop", "op-forged", secret=b"not-the-owner-key")
    time.sleep(0.2)
    assert state(root)["state"] == "running"
    operation = command(root, "stop", "op-real")
    wait_for(lambda: enrolled._owner.router.contexts[root.name].intent.reason == "user-stop")
    first = enrolled._owner.router.contexts[root.name].intent.snapshot()
    command(root, "stop", "op-real")
    command(root, "cancel", "op-later")
    report, facts = finished(enrolled, root, task)
    assert facts["stopReason"] == "user-stop" and facts["rejectedCommands"] >= 1
    assert set(report["commandResults"]) == {operation}
    intent = enrolled._owner.outcomes[root.name]
    assert intent["released"] is True
    assert first[2] is not None and first[3] == first[2] + execution.CLEANUP_SECONDS


@REQUIRES
def test_command_delivered_after_normal_completion_is_not_acted_on(enrolled, fake_child, tmp_path):
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    report, facts = finished(enrolled, root, task)
    late = command(root, "stop")
    assert facts["stopReason"] == "completed" and late not in report["commandResults"]
    assert state(root)["commandResults"] == {}


@REQUIRES
def test_startup_timeout_uses_one_aggregate_budget(enrolled, fake_child, tmp_path, monkeypatch):
    monkeypatch.setattr(execution, "STARTUP_SECONDS", 1.5)
    fake_child["FAKE_MODE"] = "never-ready"
    root = make_run(enrolled, tmp_path)
    started = time.monotonic()
    task = dispatch(enrolled, root)
    report, facts = finished(enrolled, root, task)
    assert time.monotonic() - started < 1.5 + 5 + 3
    assert (report["state"], facts["stopReason"], facts["reasonCodes"]) == (
        "failed", "startup-timeout", ["RTL_STARTUP_TIMEOUT"])
    assert report["platformStatus"]["failureCode"] == "RTL_STARTUP_TIMEOUT"
    assert facts["cleanup"] == "released" and facts["childState"] == "released"
    assert facts["signalledByPublicStop"] is True and facts["ready"] is None


@REQUIRES
@pytest.mark.parametrize("mode,codes,stop_reason", [
    ("exit-before-ready", ["RTL_READY_MISSING"], "unexpected-exit"),
    ("ready-wrong-identity", ["RTL_RESULT_IDENTITY_MISMATCH"], "result-invalid"),
])
def test_startup_failures_never_report_ready(enrolled, fake_child, tmp_path, mode, codes, stop_reason):
    fake_child["FAKE_MODE"] = mode
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    report, facts = finished(enrolled, root, task)
    assert (report["state"], facts["reasonCodes"], facts["stopReason"]) == ("failed", codes, stop_reason)
    assert "startedAt" not in report and facts["cleanup"] == "released"


@REQUIRES
@pytest.mark.parametrize("delay,platform_failure", [("0", "RTL_PROCESS_EXITED_UNEXPECTEDLY"),
                                                    ("0.8", "MPX-RUNTIME-EXITED")])
def test_exit_after_capture_before_owner_intent_is_unexpected_with_capture_retained(enrolled, fake_child, tmp_path,
                                                                                   monkeypatch, delay,
                                                                                   platform_failure):
    # Immediate exit is observed by a ready phase (startup failure even with valid markers). For the
    # runtime case the test holds the frozen capture until the original child is observed exited, so
    # the owner loop deterministically observes the exit before any owner intent.
    fake_child.update(FAKE_MODE="exit-after-capture", FAKE_DELAY=delay)
    original = execution.RenodeRun.poll_capture

    def after_exit(self):
        fact = original(self)
        if fact is not None:
            end = time.monotonic() + 3
            while self.child.observe() == "running" and time.monotonic() < end:
                time.sleep(0.01)
        return fact

    monkeypatch.setattr(execution.RenodeRun, "poll_capture", after_exit)
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    report, facts = finished(enrolled, root, task)
    assert report["state"] == "failed" and facts["stopReason"] == "unexpected-exit"
    assert "RTL_PROCESS_EXITED_UNEXPECTEDLY" in facts["reasonCodes"]
    assert report["platformStatus"]["failureCode"] == platform_failure
    assert ("startedAt" in report) is (platform_failure == "MPX-RUNTIME-EXITED")
    assert facts["capture"]["status"] == "verified"
    assert (root / "hardware-capture.json").read_bytes() == (tmp_path / "copy.capture.json").read_bytes()
    assert facts["childState"] == "released" and facts["exitObserved"] == "before-stop-marker"


@REQUIRES
def test_exit_before_capture_at_runtime_is_unexpected_and_result_missing(enrolled, fake_child, tmp_path):
    fake_child.update(FAKE_MODE="exit-before-capture", FAKE_DELAY="0.8")
    root = make_run(enrolled, tmp_path)
    report, facts = finished(enrolled, root, dispatch(enrolled, root))
    assert (report["state"], facts["stopReason"]) == ("failed", "unexpected-exit")
    assert facts["reasonCodes"] == ["RTL_PROCESS_EXITED_UNEXPECTEDLY", "RTL_RESULT_MISSING"]
    assert report["platformStatus"]["failureCode"] == "MPX-RUNTIME-EXITED" and "startedAt" in report
    assert facts["capture"] is None and facts["cleanup"] == "released" and facts["childState"] == "released"


@REQUIRES
@pytest.mark.parametrize("mode,code", [("capture-invalid", "RTL_RESULT_INVALID"),
                                       ("capture-wrong-nonce", "RTL_RESULT_IDENTITY_MISMATCH")])
def test_invalid_capture_is_retained_and_fails_the_lifecycle(enrolled, fake_child, tmp_path, mode, code):
    fake_child["FAKE_MODE"] = mode
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    report, facts = finished(enrolled, root, task)
    assert report["state"] == "failed" and facts["stopReason"] == "result-invalid" and facts["reasonCodes"] == [code]
    assert facts["capture"]["status"] == "invalid" and facts["capture"]["code"] == code
    assert facts["exitObserved"] == "after-stop-marker" and facts["cleanup"] == "released"


@REQUIRES
def test_wall_timeout_without_capture_is_never_completion(enrolled, fake_child, tmp_path, monkeypatch):
    monkeypatch.setattr(execution, "WALL_SECONDS", 2)
    monkeypatch.setattr(owner_module, "WALL_SECONDS", 2)
    fake_child["FAKE_MODE"] = "never-capture"
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    report, facts = finished(enrolled, root, task)
    assert report["state"] == "failed" and facts["stopReason"] == "wall-timeout"
    assert facts["reasonCodes"] == ["RTL_WALL_TIMEOUT", "RTL_RESULT_MISSING"]
    assert report["platformStatus"]["failureCode"] == "MPX-RUN-DEADLINE" and facts["cleanup"] == "released"


@REQUIRES
def test_ignored_stop_is_unknown_and_fences_without_pid_authority(enrolled, fake_child, tmp_path):
    fake_child["FAKE_MODE"] = "ignore-stop"
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    report, facts = finished(enrolled, root, task, timeout=30)
    assert report["state"] == "failed" and report["cleanup"] == "unknown"
    assert facts["cleanup"] == "unknown" and "RTL_CLEANUP_UNKNOWN" in facts["reasonCodes"]
    assert facts["childState"] == "unknown" and facts["signalledByPublicStop"] is True
    owner = enrolled._owner
    # Original context and handles stay retained; staging used by the live child is not removed.
    assert root.name in owner.router.contexts and staging_of(enrolled, root).exists()
    assert owner.describe()["claims"] == {root.name: "unresolved"}
    with pytest.raises(Exception) as info:
        owner.assert_available()
    assert info.value.code == "RTL_OWNER_RECOVERY_REQUIRED"
    second = make_run(enrolled, tmp_path)
    with pytest.raises(Problem) as refused:
        enrolled.prepare_backend_task(second)
    assert refused.value.code == "RTL_OWNER_RECOVERY_REQUIRED"
    assert owner.close() is False  # the root lock and original handle stay held
    descriptor = enrolled.descriptor()
    documents, compiled = ready_sources(enrolled)
    checks, errors, config, _ = enrolled.readiness(documents, compiled, "renode.verilator", descriptor, 0)
    assert config is None and checks["ownership"]["status"] == "blocked"
    assert ("RTL_OWNER_RECOVERY_REQUIRED", "OWNER_UNAVAILABLE") in {(e["code"], e["reason"]) for e in errors}


@REQUIRES
def test_lost_original_ownership_at_runtime_stays_unknown_and_fenced(enrolled, fake_child, tmp_path):
    fake_child["FAKE_MODE"] = "never-capture"
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    wait_for(lambda: state(root)["state"] == "running")
    run = enrolled._owner.router.contexts[root.name]
    run.child.observe = lambda: "unknown"  # fault injection: the pidfd/birth witness is no longer valid
    report, facts = finished(enrolled, root, task)
    assert (report["state"], report["cleanup"], facts["stopReason"]) == ("failed", "unknown", "ownership-unknown")
    assert facts["reasonCodes"] == ["RTL_CLEANUP_UNKNOWN", "RTL_RESULT_MISSING"] and facts["childState"] == "unknown"
    assert report["platformStatus"]["failureCode"] == "MPX-RUNTIME-UNKNOWN"
    assert enrolled._owner.describe()["fence"] == ["RTL_OWNER_RECOVERY_REQUIRED", "RUN_OWNERSHIP_UNRESOLVED"]
    assert staging_of(enrolled, root).exists()  # inputs of a possibly live child are never removed


@REQUIRES
def test_restarted_owner_is_fenced_by_unresolved_or_unretired_prior_claims(enrolled, fake_child, tmp_path):
    root = make_run(enrolled, tmp_path)
    finished(enrolled, root, dispatch(enrolled, root))
    first = enrolled._owner
    assert first.close() is True
    # Backend restart: a new owner over the same fixed root gets no handle from the record.
    restarted = owner_module.RenodeVerilatorOwner(enrolled)
    assert restarted.claims_used() == 1  # capacity is not restored by restart
    assert restarted.describe()["fence"] == ["RTL_OWNER_RECOVERY_REQUIRED", "PRIOR_CLAIMS_NOT_RETIRED"]
    with pytest.raises(Exception) as info:
        restarted.assert_available()
    assert info.value.code == "RTL_OWNER_RECOVERY_REQUIRED"
    # A predecessor record with an attempted/unresolved claim is a lost owner: fenced, never adopted.
    ledger = restarted.runtime_root / owner_module.LEDGER_NAME
    record = json.loads(ledger.read_bytes())
    record["claims"].append({"runId": "run-lost", "status": "attempted"})
    ledger.write_bytes(C(record))
    lost = owner_module.RenodeVerilatorOwner(enrolled)
    assert lost.describe()["fence"] == ["RTL_OWNER_RECOVERY_REQUIRED", "PRIOR_OWNER_UNRESOLVED"]
    assert lost.claims_used() == 2 and lost.service is None and lost.router.contexts == {}
    ledger.write_bytes(b'{"schemaVersion":"xverse.rtl-owner-claims/1.0","providerId":"renode.verilator","claims":[],'
                       b'"claims":[]}')
    corrupt = owner_module.RenodeVerilatorOwner(enrolled)
    assert corrupt.describe()["fence"] == ["RTL_OWNER_RECOVERY_REQUIRED", "OWNER_RECORD_INVALID"]
    with pytest.raises(Exception):
        corrupt.claims_used()


@REQUIRES
def test_lost_backend_task_acknowledgement_fences_without_a_second_start(enrolled, fake_child, tmp_path):
    root = make_run(enrolled, tmp_path)
    task = enrolled.prepare_backend_task(root)

    def refused():
        raise RuntimeError("thread start lost")

    task._thread.start = refused
    with pytest.raises(RuntimeError):
        task.start()
    assert task.poll() == 1
    owner = enrolled._owner
    with pytest.raises(Exception) as info:
        owner.assert_available()
    assert (info.value.code, info.value.reason) == ("RTL_OWNER_RECOVERY_REQUIRED", "BACKEND_TASK_LOST")
    with pytest.raises(Problem) as again:
        enrolled.prepare_backend_task(make_run(enrolled, tmp_path))
    assert again.value.code == "RTL_OWNER_RECOVERY_REQUIRED"
    assert owner.describe()["claims"] == {} and not (owner.service_root / (root.name + ".claim.json")).exists()
    assert not any("fake-renode" in " ".join(p.cmdline()) for p in psutil.Process().children(recursive=True))


@REQUIRES
def test_one_run_is_dispatched_and_acquired_once(enrolled, fake_child, tmp_path):
    fake_child["FAKE_MODE"] = "never-capture"
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    with pytest.raises(Problem) as busy:
        enrolled.prepare_backend_task(root)
    assert busy.value.code == "RTL_OWNER_BUSY"
    with pytest.raises(Problem) as other:
        enrolled.prepare_backend_task(make_run(enrolled, tmp_path))
    assert other.value.code == "RTL_OWNER_BUSY"
    wait_for(lambda: state(root)["state"] == "running")
    command(root, "cancel")
    finished(enrolled, root, task)
    with pytest.raises(Problem) as repeated:
        enrolled.prepare_backend_task(root)
    assert repeated.value.code == "RTL_OWNER_BUSY"
    assert enrolled._owner.describe()["claims"] == {root.name: "released"}


@REQUIRES
def test_generated_script_change_before_launch_refuses_acquisition(enrolled, fake_child, tmp_path, monkeypatch):
    original = execution.RenodeRun._start_cpu

    def tampered(self, context):
        script = self.run_directory / "cpu" / "run.resc"
        script.chmod(0o600)
        script.write_bytes(script.read_bytes() + b"\n")
        return original(self, context)

    monkeypatch.setattr(execution.RenodeRun, "_start_cpu", tampered)
    root = make_run(enrolled, tmp_path)
    report, facts = finished(enrolled, root, dispatch(enrolled, root))
    assert report["state"] == "failed" and "RTL_SOURCE_CHANGED" in facts["reasonCodes"]
    assert facts["childState"] is None and facts["generatedScriptDigest"].startswith("sha256:")
    assert facts["cleanup"] == "released" and not staging_of(enrolled, root).exists()


@REQUIRES
def test_cumulative_claim_capacity_refuses_the_129th_and_survives_restart(enrolled, fake_child, tmp_path):
    owner = enrolled._owner_instance()
    owner.ledger._write({f"run-earlier-{index:03d}": "released" for index in range(127)})
    descriptor = enrolled.descriptor()
    documents, compiled = ready_sources(enrolled)
    checks, errors, config, _ = enrolled.readiness(documents, compiled, "renode.verilator", descriptor, 0)
    assert errors == [] and checks["resources"]["facts"]["executionCapacity"] == {"maximum": 128, "used": 127,
                                                                                  "remaining": 1}
    root = make_run(enrolled, tmp_path)
    report, _facts = finished(enrolled, root, dispatch(enrolled, root))  # the 128th claim is admissible
    assert report["state"] == "stopped" and enrolled.claims_used() == 128
    checks, errors, config, _ = enrolled.readiness(documents, compiled, "renode.verilator", descriptor, 0)
    assert config is None and checks["resources"]["facts"]["executionCapacity"]["remaining"] == 0
    assert ("RTL_RUN_ROOT_FULL", "CLAIM_CAPACITY_EXHAUSTED") in {(e["code"], e["reason"]) for e in errors}
    with pytest.raises(Problem) as full:
        enrolled.prepare_backend_task(make_run(enrolled, tmp_path))
    assert full.value.code == "RTL_RUN_ROOT_FULL"
    assert len(list(owner.service_root.glob("*.claim.json"))) == 1  # nothing was claimed for the 129th
    assert owner.close() is True
    assert owner_module.RenodeVerilatorOwner(enrolled).claims_used() == 128


@REQUIRES
def test_start_refusal_before_claim_is_not_counted(enrolled, fake_child, tmp_path, monkeypatch):
    owner = enrolled._owner_instance()
    root = make_run(enrolled, tmp_path)
    task = enrolled.prepare_backend_task(root)
    service = owner.service

    def refuse(*_args, **_kwargs):
        from xverse.maestro.execution import ExecutionInputError
        raise ExecutionInputError("MPX-RUN-LIMIT")

    monkeypatch.setattr(service, "start", refuse)
    task.start()
    report, facts = finished(enrolled, root, task)
    assert (report["state"], report["reason"], report["cleanup"]) == ("failed", "RTL_RUN_ROOT_FULL", "complete")
    assert facts["reasonCodes"] == ["RTL_RUN_ROOT_FULL"] and owner.describe()["claims"] == {}
    owner.assert_available()


@REQUIRES
def test_fault_before_any_claim_does_not_fence_but_a_claimed_fault_does(enrolled, fake_child, tmp_path, monkeypatch):
    """M1-07: no public claim (proved by public read) -> no fence; a fault after the claim fences."""
    original_open = execution.StudioReport.open

    def broken_open(self):
        raise OSError("report storage unavailable")

    monkeypatch.setattr(execution.StudioReport, "open", broken_open)
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    assert task.wait(20) == 1
    owner = enrolled._owner
    assert owner.describe()["claims"] == {} and owner.describe()["fence"] is None
    owner.assert_available()
    assert not (owner.service_root / (root.name + ".claim.json")).exists()
    monkeypatch.setattr(execution.StudioReport, "open", original_open)

    def broken_observe(self):
        raise RuntimeError("owner fault after the claim")

    monkeypatch.setattr(execution.RunDriver, "_observe", broken_observe)
    fake_child["FAKE_MODE"] = "never-capture"
    second = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, second)
    assert task.wait(30) == 1
    report = state(second)
    assert (report["state"], report["cleanup"], report["reason"]) == ("failed", "unknown", "RTL_OWNER_RECOVERY_REQUIRED")
    assert owner.describe()["claims"] == {second.name: "unresolved"}
    with pytest.raises(Exception) as info:
        owner.assert_available()
    assert info.value.code == "RTL_OWNER_RECOVERY_REQUIRED"


@REQUIRES
def test_user_cancel_during_the_pre_start_recheck_is_a_cancel_not_a_failure(enrolled, fake_child, tmp_path, monkeypatch):
    """A verified cancel selected before any claim (during the bounded recheck) stops with nothing acquired."""
    original = type(enrolled).verify_installation

    def held(self, *, deadline=None):
        end = time.monotonic() + 5
        while deadline is not None and time.monotonic() < end:
            deadline()  # raises RTL_CANCELLED once the supervisor selects the user's intent
            time.sleep(0.01)
        return original(self, deadline=deadline)

    monkeypatch.setattr(type(enrolled), "verify_installation", held)
    root = make_run(enrolled, tmp_path)
    task = dispatch(enrolled, root)
    wait_for(lambda: state(root)["state"] == "preparing")
    operation = command(root, "cancel")
    report, facts = finished(enrolled, root, task)
    assert (report["state"], report["cleanup"], report["reason"]) == ("stopped", "complete", "RTL_CANCELLED")
    assert (facts["stopReason"], facts["reasonCodes"], facts["childState"]) == ("user-cancel", ["RTL_CANCELLED"], None)
    assert report["commandResults"][operation] == {"status": "completed", "platformStopOperationId": None}
    owner = enrolled._owner
    assert owner.describe()["claims"] == {} and not (owner.service_root / (root.name + ".claim.json")).exists()
    owner.assert_available()


@REQUIRES
def test_pre_start_installation_recheck_is_bounded_by_the_startup_budget(enrolled, fake_child, tmp_path, monkeypatch):
    """M1-06: the full recheck before the public start checks the aggregate deadline between chunks."""
    monkeypatch.setattr(execution, "STARTUP_SECONDS", 0)
    root = make_run(enrolled, tmp_path)
    report, facts = finished(enrolled, root, dispatch(enrolled, root))
    assert (report["state"], report["reason"], report["cleanup"]) == ("failed", "RTL_STARTUP_TIMEOUT", "complete")
    assert facts["reasonCodes"] == ["RTL_STARTUP_TIMEOUT"] and facts["childState"] is None
    owner = enrolled._owner
    assert owner.describe()["claims"] == {} and not (owner.service_root / (root.name + ".claim.json")).exists()
    owner.assert_available()  # nothing was claimed or latched; the installation stays admissible
    enrolled.verify_installation()


def test_owner_refuses_a_data_root_it_cannot_resolve(tmp_path):
    class Enrollment:
        staged_directory = tmp_path / "elsewhere" / "x"

    with pytest.raises(Exception) as info:
        owner_module.runtime_root_for(Enrollment())
    assert info.value.code == "RTL_INSTALLATION_UNAVAILABLE"
