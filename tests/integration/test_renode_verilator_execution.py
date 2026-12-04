"""STV-T004 integration: generic Studio dispatch -> persistent owner -> public Maestro -> direct child.

Two groups:
- `fake child` cases drive the real launcher-installed binding, existing preflight/run/command HTTP
  routes, generic dispatch and reconciliation with a protocol-faithful fake executable launched
  through the public FixedProcessInstallation/OwnedChild. They are lifecycle/control evidence only.
- `native` cases launch the actual enrolled Renode apphost with the qualified RTL bundle under the
  closed child environment of amendment A-001, and inspect the live child directly (subreaper,
  /proc exe/environ/fd sampling at most 10 ms apart).
The stand-in reads its settings from `fake-child.json` next to the stand-in executable; the product's
closed environment and child-env directory are used unchanged.
"""

from __future__ import annotations

import ctypes
import gc
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time

import pytest
from fastapi.testclient import TestClient

from xverse_studio.blueprints import rtl_cosim
from xverse_studio.providers.renode_verilator import execution

ENV = {name: os.environ.get(name) for name in ("RENODE_ROOT", "RTL_BUNDLE", "RTL_TRUST_CANDIDATE", "PLATFORM_WT")}
pytestmark = pytest.mark.skipif(not all(ENV.values()), reason="Requires the enrolled RTL reference inputs (env.sh).")
RENODE = Path(ENV["RENODE_ROOT"] or "/nonexistent")
BUNDLE = Path(ENV["RTL_BUNDLE"] or "/nonexistent")
TRUST = Path(ENV["RTL_TRUST_CANDIDATE"] or "/nonexistent")
ORACLE = {"poll-and-irq": {"verdictWord": 0x600D600D, "irqCount": 1, "mailboxResult": 0x23456789, "stage": 8,
                           "ipStatus": 2, "ipResult": 0x23456789, "pending": 0},
          "irq-disconnected": {"verdictWord": 0xBAD00008, "irqCount": 0, "mailboxResult": 1, "stage": 6,
                               "ipStatus": 2, "ipResult": 0x23456789, "pending": 1}}

FAKE_CHILD = r'''#!{python} -I
import json, os, re, sys, time
settings = json.load(open(os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "fake-child.json")))
args = sys.argv[1:]
if tuple(args[:-1]) != ("--disable-xwt", "--plain", "-P", "-1", "--hide-log", "--hide-analyzers"):
    sys.exit(90)
source = open(re.search(r"^include @(\S+)$", open(args[-1]).read(), re.M).group(1)).read()
def const(name):
    return re.search("^" + name + ' = "([^"]*)"$', source, re.M).group(1)
directory = const("_DIRECTORY")
identity = {key: const(name) for key, name in (("runId", "_RUN_ID"), ("snapshotId", "_SNAPSHOT_ID"),
    ("captureNonce", "_CAPTURE_NONCE"), ("planDigest", "_PLAN_DIGEST"), ("inputSemanticDigest", "_INPUT_SEMANTIC_DIGEST"),
    ("installationDigest", "_INSTALLATION_DIGEST"), ("firmwareDigest", "_FIRMWARE_DIGEST"), ("modelDigest", "_MODEL_DIGEST"))}
oracle = ORACLE_TEXT[const("_CASE_ID")]
def C(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
def publish(name, data):
    with open(directory + name + ".tmp", "wb") as stream:
        stream.write(data)
    os.rename(directory + name + ".tmp", directory + name)
publish("ready.json", C({"schemaVersion": "xverse.hardware-ready/1.0", **identity}))
time.sleep(float(settings.get("FAKE_DELAY", "0")))
publish("capture.json", C({"schemaVersion": "xverse.hardware-capture/1.0", **identity,
    "contractRef": "urn:xverse:verification:m55-apb3-reference:v1", "caseId": const("_CASE_ID"),
    "snapshots": [{"phase": "after-run", "requestedVirtualTimeNs": 100000000, "raw": oracle},
                  {"phase": "after-settle", "requestedVirtualTimeNs": 110000000, "raw": oracle}]}))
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


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def serving(tmp_path, monkeypatch, body):
    """Run `body(app, client)` inside the real launcher while it holds the data-root anchor."""
    from xverse_studio.host import launcher

    result = {}
    monkeypatch.setattr(sys, "argv", ["xverse-studio", "--data-dir", str(tmp_path / "data"), "--port", "8765",
                                      "--renode-root", str(RENODE), "--rtl-reference-bundle", str(BUNDLE),
                                      "--rtl-trust-record", str(TRUST)])

    def serve(app, **_options):
        token = json.loads((tmp_path / "data" / "bootstrap.json").read_text())["bootstrapToken"]
        client = TestClient(app, base_url="http://127.0.0.1:8765")
        client.headers["Origin"] = "http://127.0.0.1:8765"
        response = client.post("/api/v1/session", json={"bootstrapToken": token})
        assert response.status_code == 200, response.text
        client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
        with client:
            result["value"] = body(app, client)

    monkeypatch.setattr(launcher.uvicorn, "run", serve)
    launcher.main()
    return result["value"]


def fake_child(tmp_path, monkeypatch, delay="0"):
    """Replace only the launched executable (and its trusted pin); (re)write `fake-child.json`.

    Calling it again with another setting rewrites the settings file; the stand-in reads it at start.
    """
    script = tmp_path / "fake-renode"
    script.write_text(FAKE_CHILD.replace("{python}", os.path.realpath(sys.executable)).replace(
        "ORACLE_TEXT", repr(ORACLE)))
    script.chmod(0o700)
    temporary = tmp_path / "fake-child.json.tmp"
    temporary.write_text(json.dumps({"FAKE_DELAY": delay}))
    os.replace(temporary, tmp_path / "fake-child.json")
    monkeypatch.setattr(execution, "apphost", lambda _enrollment: script)
    monkeypatch.setattr(execution.RenodeRun, "_trusted_apphost_digest", lambda self: H(script.read_bytes()))
    return script


def documents_of(project):
    return {d["path"]: (doc_id, d) for doc_id, d in project["documents"].items()}


def put(client, project, key, value):
    doc_id, _document = documents_of(project)["xdl/" + rtl_cosim.FILENAMES[key]]
    response = client.put(f"/api/v1/projects/{project['projectId']}/documents/{doc_id}",
                          json={"content": rtl_cosim.serialize(value), "format": "json"},
                          headers={"If-Match": f'"{project["revision"]}"'})
    assert response.status_code == 200, response.text
    return response.json()


def applied_project(client, build, case_id):
    response = client.post("/api/v1/projects", json={"name": "rtl reference", "blueprintRef": "m55-rtl-reference"})
    assert response.status_code == 201, response.text
    project = response.json()
    resources = {key: json.loads(documents_of(project)["xdl/" + name][1]["content"])
                 for key, name in rtl_cosim.FILENAMES.items()}
    applied = rtl_cosim.apply_enrolled_build(resources, build, case_id)
    project = put(client, project, "deployment", applied["deployment"])
    return put(client, project, "scenario", applied["scenario"])


def preflight(client, project):
    response = client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                           json={"revision": project["revision"], "providerId": "renode.verilator"})
    assert response.status_code == 200, response.text
    return response.json()


def start(client, ready, key):
    response = client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"], "preflightId": ready["preflightId"]},
                           headers={"Idempotency-Key": key})
    assert response.status_code == 202, response.text
    return response.json()


def control(client, run_id, kind, version, key):
    return client.post(f"/api/v1/runs/{run_id}/commands", json={"kind": kind, "expectedStateVersion": version},
                       headers={"Idempotency-Key": key})


def wait_run(client, run_id, predicate, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        run = client.get(f"/api/v1/runs/{run_id}").json()
        if predicate(run):
            return run
        time.sleep(0.05)
    raise AssertionError(f"run did not reach the expected state: {run}")


def operation(app, operation_id):
    return app.state.studio.runs.store.get("operation", operation_id)


def terminal(run):
    return run["state"] in ("stopped", "failed")


# =====================================================================================
# Generic dispatch and reconciliation with the fake child (no native Renode)
# =====================================================================================

def test_fake_child_through_existing_routes_and_signed_stop(tmp_path, monkeypatch):
    fake_child(tmp_path, monkeypatch, delay="30")

    def body(app, client):
        runs = app.state.studio.runs
        binding = runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        ready = preflight(client, applied_project(client, build, "poll-and-irq"))
        assert ready["status"] == "ready", ready["diagnostics"]
        assert ready["readiness"]["ownership"]["facts"] == {"nativeOwner": "available"}
        assert ready["readiness"]["resources"]["facts"]["executionCapacity"] == {"maximum": 128, "used": 0,
                                                                                 "remaining": 128}
        accepted = start(client, ready, "start-1")
        assert start(client, ready, "start-1")["runId"] == accepted["runId"]  # idempotent: one dispatch
        running = wait_run(client, accepted["runId"], lambda r: r["state"] == "running")
        assert running["capabilities"] == ["stop", "cancel"]
        # One active run per installation: a second start is refused before any acquisition.
        busy = client.post("/api/v1/runs", json={"snapshotId": ready["snapshotId"], "preflightId": ready["preflightId"]},
                           headers={"Idempotency-Key": "start-2"})
        assert busy.status_code in (409, 422)
        response = control(client, accepted["runId"], "stop", running["stateVersion"], "stop-1")
        assert response.status_code == 202, response.text
        stopped = wait_run(client, accepted["runId"], terminal)
        assert stopped["state"] == "stopped" and stopped["cleanup"] == "complete", stopped
        result = operation(app, response.json()["operationId"])
        wait_run(client, accepted["runId"], lambda r: operation(app, response.json()["operationId"])["status"]
                 == "completed")
        result = operation(app, response.json()["operationId"])
        assert result["platformStopOperationId"].startswith("stop-")
        facts = stopped["runtimeStatus"]["execution"]
        assert (facts["stopReason"], facts["processExitCode"], facts["exitCodeAvailability"]) == (
            "user-stop", None, "unsupported-by-public-handle")
        assert stopped["platformStatus"]["state"] == "stopped"
        assert len(runs.children) == 0 or accepted["runId"] not in runs.children
        assert binding.claims_used() == 1
        return True

    assert serving(tmp_path, monkeypatch, body)


def test_accepted_command_delivered_after_normal_completion_settles_terminal_before_command(tmp_path, monkeypatch):
    fake_child(tmp_path, monkeypatch, delay="1.0")
    import xverse_studio.runs.service as service

    release = threading.Event()
    real_atomic = service.atomic

    def held(path, data):
        if Path(path).name == "command.json":
            release.wait(30)  # accepted and persisted; publication is held until completion
        return real_atomic(path, data)

    monkeypatch.setattr(service, "atomic", held)

    def body(app, client):
        binding = app.state.studio.runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        ready = preflight(client, applied_project(client, build, "irq-disconnected"))
        accepted = start(client, ready, "start-late")
        running = wait_run(client, accepted["runId"], lambda r: r["state"] == "running")
        reply = {}
        sender = threading.Thread(target=lambda: reply.update(
            response=control(client, accepted["runId"], "stop", running["stateVersion"], "stop-late")))
        sender.start()
        owner = binding._owner
        owner.task.wait(30)  # the owner completed normally before the command reached it
        release.set()
        sender.join(30)
        operation_id = reply["response"].json()["operationId"]
        final = wait_run(client, accepted["runId"], lambda r: terminal(r) and operation(app, operation_id)["status"]
                         not in ("accepted", "delegated"))
        assert final["state"] == "stopped" and final["runtimeStatus"]["execution"]["stopReason"] == "completed"
        settled = operation(app, operation_id)
        assert (settled["status"], settled.get("code")) == ("failed", "RUN_TERMINAL_BEFORE_COMMAND")
        return True

    assert serving(tmp_path, monkeypatch, body)


# =====================================================================================
# Native Renode + Verilator through the public lifecycle (amendment A-001 closed environment)
# =====================================================================================

PR_SET_CHILD_SUBREAPER, PR_GET_CHILD_SUBREAPER = 36, 37
SAMPLE_SECONDS = 0.01


def _prctl(option, argument):
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
    libc.prctl.restype = ctypes.c_int
    if libc.prctl(option, argument, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "prctl")


def _subreaper():
    value = ctypes.c_int(0)
    _prctl(PR_GET_CHILD_SUBREAPER, ctypes.addressof(value))
    return value.value


def _descendants():
    """All descendants of this test process (all threads), recursively through /proc children lists."""
    pending, found = [os.getpid()], []
    while pending:
        pid = pending.pop()
        tasks = Path(f"/proc/{pid}/task")
        try:
            names = os.listdir(tasks)
        except OSError:
            continue
        for task in names:
            try:
                children = [int(v) for v in (tasks / task / "children").read_text().split()]
            except OSError:
                continue
            for child in children:
                if child not in found:
                    found.append(child)
                    pending.append(child)
    return sorted(found)


def _environment_published(pid):
    """A-001 erratum E-2: the environment area is published once env_start/env_end are non-zero."""
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    fields = text[text.rfind(")") + 2:].split()  # fields[0] is proc(5) field 3
    return len(fields) > 48 and int(fields[47]) != 0 and int(fields[48]) != 0


def _alive(pid):
    """True while /proc shows the process and it is not a zombie."""
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return text[text.rfind(")") + 2:].split()[0] != "Z"


class LiveChildInspection:
    """A-001 live-child inspection of the Studio-launched Renode apphost.

    With this test process as child subreaper (set before the run, restored afterwards) and no other
    descendant present, the Renode child is the descendant whose /proc/<pid>/exe resolves to the
    enrolled apphost. From first sight until it exits, every sample (at most 10 ms apart) reads
    /proc/<pid>/environ (when non-empty it must equal the run's table), /proc/<pid>/fd (no `socket:`
    entry) and the descendant set (exactly the child). A read failure after exit ends sampling; while
    the child is alive it is a failure. Environment comparisons start only once env_start/env_end are
    published in /proc/<pid>/stat (A-001 erratum E-2); at least five non-empty reads must compare.
    """

    def __init__(self, apphost):
        self.apphost = os.path.realpath(apphost)
        self.samples, self.environs, self.errors = 0, [], []
        self.published_at = None  # sample index of the first read after the environment area was published
        self.pid = None
        self.max_gap = 0.0
        self.read_failure_at_exit = None
        self.gaps = []
        self.done = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self):
        assert _descendants() == [], "another descendant is present before the native run"
        self.previous = _subreaper()
        _prctl(PR_SET_CHILD_SUBREAPER, 1)
        # Test-side scheduling only: a short GIL switch interval keeps the sampler within its 10 ms bound.
        self.switch = sys.getswitchinterval()
        sys.setswitchinterval(0.0005)
        self.collecting = gc.isenabled()
        gc.disable()  # no collector pause inside the sampling window
        self._thread.start()
        return self

    def __exit__(self, *_exc):
        self.done.set()
        self._thread.join(timeout=60)
        sys.setswitchinterval(self.switch)
        if self.collecting:
            gc.enable()
        _prctl(PR_SET_CHILD_SUBREAPER, self.previous)
        assert _subreaper() == self.previous

    def _run(self):
        deadline = time.monotonic() + 30
        while self.pid is None and not self.done.is_set():
            for pid in _descendants():
                try:
                    if os.path.realpath(f"/proc/{pid}/exe") == self.apphost:
                        self.pid = pid
                        break
                except OSError:
                    pass
            if self.pid is None:
                if time.monotonic() >= deadline:
                    self.errors.append("Renode child never observed")
                    return
                time.sleep(SAMPLE_SECONDS / 2)
        if self.pid is None:
            return
        last = time.monotonic()
        while True:
            try:
                environ = Path(f"/proc/{self.pid}/environ").read_bytes()
                links = []
                for fd in os.listdir(f"/proc/{self.pid}/fd"):
                    try:
                        links.append(os.readlink(f"/proc/{self.pid}/fd/{fd}"))
                    except FileNotFoundError:
                        pass  # that descriptor was closed between the listing and the read
            except OSError as error:
                # An exiting task can refuse /proc reads before it becomes a zombie. The failure counts as
                # "after exit" only if the child leaves the alive state promptly; otherwise it fails.
                end = time.monotonic() + 0.5
                while _alive(self.pid) and time.monotonic() < end:
                    time.sleep(0.001)
                if _alive(self.pid):
                    self.errors.append(f"inspection read failed while the child was alive after "
                                       f"{self.samples} samples: {error!r}")
                self.read_failure_at_exit = repr(error)
                return  # exited: sampling ends
            if not _alive(self.pid):
                return
            now = time.monotonic()
            self.max_gap = max(self.max_gap, now - last)
            self.gaps.append(now - last)
            last = now
            self.samples += 1
            if self.published_at is None and _environment_published(self.pid):
                self.published_at = self.samples
            if environ and self.published_at is not None:
                self.environs.append(environ)
            sockets = [link for link in links if link.startswith("socket:")]
            if sockets:
                self.errors.append(f"socket descriptor observed: {sockets}")
            others = [pid for pid in _descendants() if pid != self.pid]
            if others:
                self.errors.append(f"other descendants observed: {others}")
            time.sleep(0.0002)

    def assert_clean(self, expected_environment, *, gap=True):
        """Every inspection property; `gap=False` leaves only the sampling-gap bound to the caller (A-008)."""
        assert self.pid is not None and not self.errors, self.errors
        assert self.samples >= 5, self.samples
        # The required comparisons start only after the area is published; empty reads never count.
        assert self.published_at is not None and len(self.environs) >= 5, (self.published_at, len(self.environs))
        if gap:
            assert self.max_gap <= SAMPLE_SECONDS, sorted(self.gaps)[-8:]
        assert self.environs, "no environ sample was readable while the child was alive"
        for raw in self.environs:
            entries = [item for item in raw.split(b"\0") if item]
            pairs = [entry.split(b"=", 1) for entry in entries]
            assert all(len(pair) == 2 for pair in pairs)
            assert len({k for k, _v in pairs}) == len(pairs)
            assert {k.decode(): v.decode() for k, v in pairs} == expected_environment


def _native_run(tmp_path, monkeypatch, case_id, *, control_kind=None, control_when=None, inspect=False,
                control_gate=None):
    def body(app, client):
        runs = app.state.studio.runs
        binding = runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        ready = preflight(client, applied_project(client, build, case_id))
        assert ready["status"] == "ready", ready["diagnostics"]
        inspection = LiveChildInspection(binding.enrollment.renode_apphost) if inspect else None
        observed = inspection
        if inspection is not None:
            inspection.__enter__()
        try:
            accepted = start(client, ready, "native-" + case_id)
            if control_kind is not None:
                current = wait_run(client, accepted["runId"], control_when)
                if control_gate is not None:  # test-side observation of the owner's original context
                    end = time.monotonic() + 30
                    while not control_gate(binding, accepted["runId"]) and time.monotonic() < end:
                        time.sleep(0.01)
                    assert control_gate(binding, accepted["runId"])
                    current = client.get(f"/api/v1/runs/{accepted['runId']}").json()
                    assert control_when(current), current["state"]
                # Like a client: on STATE_CONFLICT refresh the version and retry while the state still admits it.
                for attempt in range(20):
                    response = control(client, accepted["runId"], control_kind, current["stateVersion"],
                                       f"native-control-{attempt}")
                    if response.status_code != 409 or response.json().get("code") != "STATE_CONFLICT":
                        break
                    current = client.get(f"/api/v1/runs/{accepted['runId']}").json()
                    assert control_when(current), current["state"]
                assert response.status_code == 202, response.text
            if inspection is not None:
                # Wait on the original backend task (blocking, no HTTP polling) while the sampler runs.
                binding._owner.task.wait(60)
                inspection.__exit__(None, None, None)
                inspection = None
            final = wait_run(client, accepted["runId"], terminal, timeout=60)
        finally:
            if inspection is not None:
                inspection.__exit__(None, None, None)
        child_env = binding._owner.staging_root / accepted["runId"] / "cpu" / "child-env"
        return final, runs.directory(accepted["runId"]), observed, child_env

    return serving(tmp_path, monkeypatch, body)


# A-008: the 10 ms sampling-gap bound is a measurement-quality precondition of the live-child inspection, not a
# product property. An attempt that fails only that bound is repeated with a new native run (at most 3 attempts);
# any other assertion fails at once, and the passing attempt must itself meet the bound.
SAMPLING_ATTEMPTS = 3


@pytest.mark.parametrize("case_id", ["poll-and-irq", "irq-disconnected"])
def test_native_direct_renode_run_retains_actual_two_phase_capture(tmp_path, monkeypatch, case_id,
                                                                   record_testsuite_property):
    attempts = []
    try:
        for attempt in range(1, SAMPLING_ATTEMPTS + 1):
            directory = tmp_path / f"attempt-{attempt}"
            directory.mkdir()
            load1 = os.getloadavg()[0]
            observed = {}
            try:
                max_gap = _assert_native_capture_attempt(directory, monkeypatch, case_id, observed)
            except BaseException as error:
                # Any other assertion fails at once; the attempt is still recorded, with the product facts
                # that explain it when the run got that far (review T10R2-02).
                attempts.append({"attempt": attempt, "maxGapSeconds": None, "load1AtStart": round(load1, 2),
                                 "outcome": "failed:" + type(error).__name__, **observed})
                print(f"A-008 sampling attempt {attempt}: load1={load1:.2f} failed ({type(error).__name__})")
                raise
            outcome = "passed" if max_gap <= SAMPLE_SECONDS else "sampling-gap-bound-missed"
            attempts.append({"attempt": attempt, "maxGapSeconds": round(max_gap, 6), "load1AtStart": round(load1, 2),
                             "outcome": outcome})
            print(f"A-008 sampling attempt {attempt}: max_gap={max_gap:.6f}s load1={load1:.2f} {outcome}")
            if outcome == "passed":
                break
    finally:
        # A JUnit testsuite property (supported by the default xunit2 family; a testcase property is not).
        record_testsuite_property(f"a008SamplingAttempts[{case_id}]", json.dumps(attempts, separators=(",", ":")))
    assert attempts[-1]["outcome"] == "passed", (
        f"all {SAMPLING_ATTEMPTS} attempts missed the {SAMPLE_SECONDS} s sampling-gap bound: {attempts}")


def _assert_native_capture_attempt(tmp_path, monkeypatch, case_id, observed=None):
    """One native run with every product and inspection assertion; returns the sampler's largest gap.

    `observed` receives the run's state, stop reason and reason codes before any assertion (A-008 record).
    """
    final, root, inspection, child_env = _native_run(tmp_path, monkeypatch, case_id, inspect=True)
    facts = final["runtimeStatus"]["execution"]
    if observed is not None:
        observed.update(state=final.get("state"), stopReason=facts.get("stopReason"),
                        reasonCodes=list(facts.get("reasonCodes") or ()))
    assert final["state"] == "stopped" and final["cleanup"] == "complete", facts
    assert facts["stopReason"] == "completed" and facts["exitObserved"] == "after-stop-marker"
    assert facts["signalledByPublicStop"] is False and facts["processExitCode"] is None
    assert facts["exitCodeAvailability"] == "unsupported-by-public-handle" and facts["reasonCodes"] == []
    data = (root / "hardware-capture.json").read_bytes()
    capture = json.loads(data)
    assert facts["capture"]["byteDigest"] == H(data) and facts["capture"]["status"] == "verified"
    # Actual memory/IP reads, both phases; the oracle comparison itself belongs to the result reducer.
    assert [s["phase"] for s in capture["snapshots"]] == ["after-run", "after-settle"]
    assert all(s["raw"] == ORACLE[case_id] for s in capture["snapshots"])
    assert capture["runId"] == root.name and capture["caseId"] == case_id
    # Live child: the enrolled apphost, closed A-001 environment, no socket and no other descendant.
    inspection.assert_clean(execution.closed_child_environment(child_env, "none", None, None), gap=False)
    assert not child_env.exists()  # removed with the CPU staging after release
    return inspection.max_gap


def _hold_completion(monkeypatch):
    """Test-side only (M1-01): the owner does not recognize the published capture until a user intent is
    selected, so normal completion cannot race the test's control. The fixed in-process script keeps the
    real child alive after capture, waiting for the owned stop.json (30 s watchdog). No product hook."""
    original = execution.RenodeRun.poll_capture

    def held(self):
        return original(self) if self.intent.event.is_set() else None

    monkeypatch.setattr(execution.RenodeRun, "poll_capture", held)


def _hold_readiness(monkeypatch):
    """Test-side only (M1-01): cpu-ready waits for the user intent before verifying ready.json, inside the
    aggregate startup budget, so the control deterministically lands after launch and before readiness."""
    original = execution.RenodeRun._wait_ready

    def held(self, context):
        end = min(self.startup_deadline, context.deadline) - 0.5
        while not self.intent.event.is_set() and time.monotonic() < end:
            self.intent.event.wait(0.01)
        return original(self, context)

    monkeypatch.setattr(execution.RenodeRun, "_wait_ready", held)


def _child_launched(binding, run_id):
    run = binding._owner.router.contexts.get(run_id)
    return run is not None and run.child is not None


def _command_results(root):
    return json.loads((root / "state.json").read_bytes())["commandResults"]


def test_native_stop_after_readiness_releases_through_the_owned_path(tmp_path, monkeypatch):
    _hold_completion(monkeypatch)
    final, root, _inspection, child_env = _native_run(
        tmp_path, monkeypatch, "poll-and-irq", control_kind="stop",
        control_when=lambda r: r["state"] == "running")  # ready verified; the real child is alive
    facts = final["runtimeStatus"]["execution"]
    assert (final["state"], final["cleanup"]) == ("stopped", "complete"), facts
    assert (facts["stopReason"], facts["reasonCodes"], facts["cleanup"]) == ("user-stop", ["RTL_CANCELLED"], "released")
    assert "startedAt" in final  # stopped after readiness, never a completed outcome
    # Released through the owned path: stop marker, cooperative exit, then the original handle's release.
    assert facts["childState"] == "released" and facts["stopMarkerPublished"] is True
    assert facts["exitObserved"] == "after-stop-marker" and facts["signalledByPublicStop"] is False
    assert int(facts["timing"]["controlReceiptToReleaseNs"]) <= 5 * 10 ** 9
    [result] = _command_results(root).values()
    assert result["status"] == "completed" and result["platformStopOperationId"].startswith("stop-")
    assert facts["capture"]["status"] == "verified"  # the actual capture is retained as a fact only
    assert not child_env.exists()


def test_native_cancel_before_ready_keeps_cancellation(tmp_path, monkeypatch):
    _hold_readiness(monkeypatch)
    _hold_completion(monkeypatch)
    final, root, _inspection, child_env = _native_run(tmp_path, monkeypatch, "irq-disconnected",
                                                       control_kind="cancel",
                                                       control_when=lambda r: r["state"] == "preparing",
                                                       control_gate=_child_launched)
    facts = final["runtimeStatus"]["execution"]
    assert (final["state"], final["cleanup"]) == ("stopped", "complete"), facts
    assert (facts["stopReason"], facts["reasonCodes"], facts["cleanup"]) == ("user-cancel", ["RTL_CANCELLED"],
                                                                              "released")
    assert "startedAt" not in final  # cancelled during startup, before readiness was accepted
    assert final["platformStatus"]["failureCode"] == "RTL_CANCELLED"
    assert facts["childState"] == "released" and facts["launchDigest"].startswith("sha256:")  # launched, released
    [result] = _command_results(root).values()
    assert result["status"] == "completed"
    assert not child_env.exists()
