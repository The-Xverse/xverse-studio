"""One developer session: runtime callbacks, markers, owner triggers, cleanup and settlement.

contracts/debug-session.md sections 3-7 and 10.2. The structure mirrors the formal
`execution.RenodeRun`/`StudioReport`/`RunDriver`/`classify` (Studio `d2f11311`), re-implemented for the
dev provider ID, the owned outer bwrap sandbox and the dev markers (recorded drift risk FU-3). Only
public SDK APIs are used (`PublicExecutionService` start/read/observe/stop, `FixedProcessInstallation`,
the original `OwnedChild`); no PID, process-group or name signal exists anywhere.

The launching backend-task thread forks the outer bwrap at `cpu-start` and stays in this driver until
cleanup completed (PDEATHSIG of `--die-with-parent` is delivered when the forking thread exits).
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import threading
import time

from xverse.maestro.execution import (
    ExecutionInputError,
    FixedProcessInstallation,
    InstallationFile,
    PhaseReceipt,
    ProcessOwnershipError,
)
from xverse_studio.providers.renode_verilator.execution import (
    ControlReader,
    RunFailure,
    TerminalIntent,
    closed_child_environment,
    create_child_env_directory,
    render_template,
    verify_child_env_directory,
)
from xverse_studio.providers.renode_verilator.installation import InstallationError, read_file
from xverse_studio.security.managed_io import (
    SafeIOError,
    atomic_write,
    create_directory,
    make_directory,
    open_write,
    remove_tree,
)
from xverse_studio.storage.core import canonical, digest

from xverse_studio_dx import reference_contract
from . import sandbox, session_templates

PROVIDER_ID = "renode.verilator.dev"
PROVIDER_VERSION = "0.1.0"

STARTUP_SECONDS = 10
CLEANUP_SECONDS = 5
COOPERATIVE_EXIT_SECONDS = 1
CONTROL_POLL_SECONDS = 0.05
MARKER_POLL_SECONDS = 0.01
STOP_ATTEMPTS = 3
READY_LIMIT = 4096
ATTACH_LIMIT = 1024
OBSERVATION_LIMIT = 4096
SESSION_LOG_LIMIT = 65536
KEY_LIMIT = 1024
FIRMWARE_LIMIT = 16 * 1024 * 1024
MODEL_LIMIT = 16 * 1024 * 1024
PLATFORM_LIMIT = 65536
SCRIPT_LIMIT = 1024 * 1024
MAX_ATTACH_EVENTS = 64
ATTACH_READ_RETRIES = 20  # consecutive polls (10 ms apart) a re-published attach.json may race a read
GENERATED_SCRIPTS_SCHEMA = "xverse.rtl-dev-generated-scripts/1.0"
READY_SCHEMA = "xverse.dx-ready/1.0"
ATTACH_SCHEMA = "xverse.dx-attach/1.0"
OBSERVATION_SCHEMA = "xverse.dx-observation/1.0"
STOP_SCHEMA = "xverse.dx-stop/1.0"
READY_KEYS = ("schemaVersion", "runId", "snapshotId", "sessionNonce", "planDigest", "inputSemanticDigest",
              "installationDigest", "firmwareDigest", "modelDigest", "sessionKind", "socket")
ATTACH_KEYS = ("schemaVersion", "runId", "sessionNonce", "sequence", "state", "rejected", "refusedMmio",
               "unsupported")
OBSERVATION_KEYS = ("schemaVersion", "runId", "snapshotId", "sessionNonce", "firmwareDigest", "modelDigest", "phase",
                    "words")
WORD_KEYS = ("verdictWord", "irqCount", "mailboxResult", "stage")
MARKERS = ("ready.json", "attach.json", "observation.json", "stop.json", "ready.json.tmp", "attach.json.tmp",
           "observation.json.tmp", "session.log")
UNIT_DIRECTORIES = ("firmware", "ip", "cpu")
TERMINAL_SDK_STATES = ("stopped", "failed", "unknown")
OWNER_INTENTS = ("user-stop", "user-cancel", "run-completed", "wall-timeout", "debugger-detached", "attach-timeout",
                 "lease-expired", "unexpected-exit", "result-invalid", "ownership-unknown")
USER_REASONS = ("user-stop", "user-cancel")
SDK_CLEANUP = "sdk-cleanup"
STOP_REASONS = ("run-completed", "user-stop", "user-cancel", "debugger-detached", "attach-timeout", "lease-expired",
                "wall-timeout", "startup-timeout", "startup-failed", "unexpected-exit", "result-invalid", "sdk-timeout",
                "ownership-unknown")
STOPPED_REASONS = {"run-completed": None, "user-stop": None, "user-cancel": "DX_CANCELLED",
                   "debugger-detached": "DX_DEBUGGER_DETACHED", "attach-timeout": "DX_ATTACH_TIMEOUT",
                   "lease-expired": "DX_LEASE_EXPIRED"}
FAILED_REASONS = {"wall-timeout": "DX_WALL_TIMEOUT", "startup-timeout": "DX_STARTUP_TIMEOUT",
                  "unexpected-exit": "DX_PROCESS_EXITED_UNEXPECTEDLY", "sdk-timeout": "DX_SDK_RUNTIME_LIMIT",
                  "ownership-unknown": "DX_CLEANUP_UNKNOWN"}
MAX_REASON_CODES = 16
EXIT_CODE_AVAILABILITY = "unsupported-by-public-handle"
LIMITATIONS = (
    "The public OwnedChild exposes no exit code; the sandbox exit cause and timing are unobserved.",
    "Renode's own console output is discarded; session.log carries the session script's bounded diagnostics.",
    "Commands issued through GDB are relayed, not captured.",
)
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_NONCE = re.compile(r"^[0-9a-f]{32}$")

# debug-session.md 10.5: formal RunFailure/InstallationError codes and SDK codes to dev codes.
FORMAL_CODES = {"RTL_INSTALLATION_CHANGED": "RTL_DEV_INSTALLATION_CHANGED",
                "RTL_INSTALLATION_UNAVAILABLE": "RTL_DEV_INSTALLATION_UNAVAILABLE",
                "RTL_ARTIFACT_UNAVAILABLE": "RTL_DEV_STAGING_UNAVAILABLE",
                "RTL_SOURCE_CHANGED": "RTL_DEV_SOURCE_CHANGED",
                "RTL_ARTIFACT_MISMATCH": "RTL_DEV_SOURCE_CHANGED"}
SDK_CODES = {"MPX-RUN-LIMIT": "RTL_DEV_RUN_ROOT_FULL",
             "MPX-ACTIVE-RUN-CONFLICT": "RTL_DEV_OWNER_BUSY", "MPX-START-CONFLICT": "RTL_DEV_OWNER_BUSY",
             "MPX-ORIGINAL-OWNERSHIP-UNAVAILABLE": "RTL_DEV_OWNER_RECOVERY_REQUIRED",
             "MRX-CURRENT-INSTALLATION-MISMATCH": "RTL_DEV_OWNER_RECOVERY_REQUIRED",
             "MPX-RUNTIME-ROOT-CHANGED": "RTL_DEV_OWNER_RECOVERY_REQUIRED",
             "MPX-INSTALLATION-MISMATCH": "RTL_DEV_INSTALLATION_CHANGED",
             "MPX-PREPARATION-STALE": "RTL_DEV_SOURCE_CHANGED", "MPX-PERMIT-TIME": "RTL_DEV_SOURCE_CHANGED"}
SDK_STOP_REASONS = {"MPX-RUN-DEADLINE": "sdk-timeout", "MPX-RUNTIME-EXITED": "unexpected-exit",
                    "MPX-RUNTIME-UNKNOWN": "ownership-unknown"}
DX_FAILURES = ("DX_STARTUP_TIMEOUT", "DX_READY_MISSING", "DX_READY_INVALID", "DX_CANCELLED",
               "DX_PROCESS_EXITED_UNEXPECTEDLY", "DX_CLEANUP_UNKNOWN")


def dev_code(error) -> str:
    """Map a formal helper code, an SDK code or a dev code to the dev code of debug-session.md 10.5."""
    code = getattr(error, "code", error)
    if not isinstance(code, str):
        return "RTL_DEV_INSTALLATION_UNAVAILABLE"
    if code.startswith("RTL_DEV_") or code in DX_FAILURES:
        return code
    if code in FORMAL_CODES:
        return FORMAL_CODES[code]
    if code in SDK_CODES:
        return SDK_CODES[code]
    if code in SDK_STOP_REASONS:
        return SDK_STOP_REASONS[code]
    return "RTL_DEV_INSTALLATION_UNAVAILABLE"


def _fail(code, reason=""):
    raise RunFailure(code, reason)


# -- live state -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class LiveSessionState:
    run_id: str
    owner_generation: str
    session_kind: str
    readiness: str
    attach_state: str
    rejected: int
    refused_mmio: int
    socket_path: str | None
    workspace_key: str | None
    lease_remaining_seconds: int | None
    stop_reason: str | None
    cleanup: str
    reason_codes: tuple = ()
    unsupported: int = 0


# -- strict marker parsing ------------------------------------------------------------------------

def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject(_text):
    raise ValueError("nonfinite")


def strict_object(data, limit):
    if type(data) is not bytes or not 1 <= len(data) <= limit or data.startswith(b"\xef\xbb\xbf"):
        raise ValueError("size")
    value = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_reject,
                       parse_float=_reject)
    if type(value) is not dict:
        raise ValueError("object")
    return value


def _u32(value):
    return type(value) is int and 0 <= value <= 0xFFFFFFFF


def _count(value):
    return type(value) is int and 0 <= value <= 1000000


def expected_ready(identity, kind):
    return {"schemaVersion": READY_SCHEMA, **{key: identity[key] for key in READY_KEYS[1:9]},
            "sessionKind": kind, "socket": sandbox.SOCKET_NAME if kind == "debug" else None}


def validate_ready(data, identity, kind):
    try:
        value = strict_object(data, READY_LIMIT)
    except (ValueError, UnicodeError):
        _fail("DX_READY_INVALID", "READY_MALFORMED")
    if set(value) != set(READY_KEYS) or value != expected_ready(identity, kind):
        _fail("DX_READY_INVALID", "READY_IDENTITY")
    return value


def validate_attach(data, identity, previous_sequence):
    try:
        value = strict_object(data, ATTACH_LIMIT)
    except (ValueError, UnicodeError):
        _fail("DX_ATTACH_INVALID", "ATTACH_MALFORMED")
    if (set(value) != set(ATTACH_KEYS) or value["schemaVersion"] != ATTACH_SCHEMA
            or value["runId"] != identity["runId"] or value["sessionNonce"] != identity["sessionNonce"]
            or type(value["sequence"]) is not int or value["sequence"] < 1
            or value["state"] not in ("attached", "detached")
            or not all(_count(value[key]) for key in ("rejected", "refusedMmio", "unsupported"))):
        _fail("DX_ATTACH_INVALID", "ATTACH_FIELDS")
    if value["sequence"] < previous_sequence:
        _fail("DX_ATTACH_INVALID", "ATTACH_SEQUENCE")
    return value


def validate_observation(data, identity, phase):
    try:
        value = strict_object(data, OBSERVATION_LIMIT)
    except (ValueError, UnicodeError):
        _fail("DX_OBSERVATION_INVALID", "OBSERVATION_MALFORMED")
    words = value.get("words")
    if (set(value) != set(OBSERVATION_KEYS) or value["schemaVersion"] != OBSERVATION_SCHEMA
            or any(value[key] != identity[key] for key in ("runId", "snapshotId", "sessionNonce", "firmwareDigest",
                                                          "modelDigest"))
            or value["phase"] != phase or type(words) is not dict or set(words) != set(WORD_KEYS)
            or not all(_u32(words[key]) for key in WORD_KEYS)):
        _fail("DX_OBSERVATION_INVALID", "OBSERVATION_FIELDS")
    return value


def stop_marker(identity):
    return canonical({"schemaVersion": STOP_SCHEMA, "runId": identity["runId"],
                      "sessionNonce": identity["sessionNonce"]}).encode("ascii")


def generated_script_manifest(run_resc: bytes, session_py: bytes) -> dict:
    def pin(name, data):
        return {"path": name, "sizeBytes": len(data), "sha256": "sha256:" + hashlib.sha256(data).hexdigest()}

    return {"schemaVersion": GENERATED_SCRIPTS_SCHEMA, "files": [pin("run.resc", run_resc),
                                                                 pin("session.py", session_py)]}


def generated_script_digest(manifest: dict) -> str:
    return "sha256:" + hashlib.sha256(canonical(manifest).encode()).hexdigest()


@dataclass
class MarkerFact:
    data: bytes
    code: str | None

    @property
    def digest(self):
        return "sha256:" + hashlib.sha256(self.data).hexdigest()

    def projection(self):
        return {"byteDigest": self.digest, "sizeBytes": len(self.data),
                "status": "verified" if self.code is None else "invalid", "code": self.code}


# -- classification -------------------------------------------------------------------------------

def classify_dev(intent_reason, failure_code, facts):
    """(stop_reason, reason_codes, cleanup, state) per debug-session.md 7.2.

    `facts` keys: `failure` (first RunFailure code), `startupComplete`, `readyMarker` (bool), `childState`,
    `cleanup` (phase outcomes), `sdkCleanup`, `witnessFailed`, `observation` (None|valid|invalid),
    `attach` (counters dict or None), `markerInvalid` (code or None), `kind`.
    """
    reasons = []

    def add(code):
        if code and code not in reasons and len(reasons) < MAX_REASON_CODES:
            reasons.append(code)

    failure = facts.get("failure")
    stop = intent_reason if intent_reason in OWNER_INTENTS else None
    if stop is None:
        for code in (failure, failure_code):
            if code is None:
                continue
            if code == "DX_STARTUP_TIMEOUT" or (code == "MPX-PHASE-FAILED" and not facts.get("startupComplete")):
                stop = "startup-timeout"
            elif code in ("DX_READY_MISSING", "DX_PROCESS_EXITED_UNEXPECTEDLY"):
                stop = "unexpected-exit"
            elif code in ("DX_READY_INVALID", "DX_ATTACH_INVALID", "DX_OBSERVATION_INVALID"):
                stop = "result-invalid"
            elif code in SDK_STOP_REASONS:
                stop = SDK_STOP_REASONS[code]
            elif code == "DX_CLEANUP_UNKNOWN":
                stop = "ownership-unknown"
            elif code.startswith("RTL_DEV_") or code in FORMAL_CODES or code.startswith(("MPX-", "MRX-")):
                stop = "startup-failed"
            if stop is not None:
                break
    if stop is None and failure_code is None and failure is None and intent_reason == SDK_CLEANUP:
        stop = "startup-failed"
    if stop in STOPPED_REASONS:
        add(STOPPED_REASONS[stop])
    elif stop in FAILED_REASONS:
        add(FAILED_REASONS[stop])
        if stop in ("startup-timeout", "unexpected-exit") and not facts.get("readyMarker"):
            add("DX_READY_MISSING")
    elif stop == "result-invalid":
        add(facts.get("markerInvalid") or (failure if failure in ("DX_READY_INVALID", "DX_ATTACH_INVALID",
                                                                     "DX_OBSERVATION_INVALID") else
                                           "DX_READY_INVALID"))
    elif stop == "startup-failed":
        if failure == "DX_STALE_MARKER" or facts.get("staleMarker"):
            add("DX_STALE_MARKER")
        else:
            add("DX_STARTUP_REFUSED")
            code = dev_code(failure or failure_code or "RTL_DEV_INSTALLATION_UNAVAILABLE")
            if code.startswith("RTL_DEV_"):
                add(code)
    outcomes = set((facts.get("cleanup") or {}).values())
    if ("unknown" in outcomes or facts.get("childState") not in (None, "released")
            or facts.get("sdkCleanup") != "released" or facts.get("witnessFailed")):
        cleanup = "unknown"
    elif "failed" in outcomes:
        cleanup = "failed"
    else:
        cleanup = "released"
    if cleanup == "unknown":
        stop = "ownership-unknown"
        add("DX_CLEANUP_UNKNOWN")
        if facts.get("witnessFailed"):
            add("DX_SOCKET_STILL_ACCEPTING")
    elif cleanup == "failed":
        add("DX_CLEANUP_FAILED")
    if stop is None:
        stop = "startup-failed"
        add("DX_STARTUP_REFUSED")
    if facts.get("observation") != "valid":
        add("DX_OBSERVATION_MISSING" if facts.get("observation") is None else "DX_OBSERVATION_INVALID")
    counters = facts.get("attach") or {}
    if counters.get("rejected"):
        add("DX_CONNECTION_REJECTED")
    if counters.get("refusedMmio"):
        add("DX_MMIO_READ_REFUSED")
    state = "stopped" if cleanup == "released" and stop in STOPPED_REASONS else "failed"
    if stop == "run-completed" and facts.get("observation") != "valid":
        state = "failed"
    return stop, tuple(reasons), cleanup, state


# -- the per-run runtime context ------------------------------------------------------------------

class DevRun:
    """RuntimeProvider callbacks of one admitted dev run; the owner's router dispatches by run ID."""

    def __init__(self, *, provider, admission, runtime_root: Path, staging_root: Path, intent: TerminalIntent):
        self.provider = provider
        self.enrollment = provider.enrollment
        self.policy = provider.policy
        self.admission = admission
        self.preparation = admission.preparation
        self.run_id = admission.run_id
        self.runtime_root = Path(runtime_root)
        self.run_directory = Path(staging_root) / admission.run_id
        self.intent = intent
        self.startup_deadline = None
        configuration = admission.configuration["effectiveConfiguration"]
        self.configuration = configuration
        self.session = dict(configuration["session"])
        self.kind = self.session["kind"]
        submission = self.preparation.prepared.submission
        self.identity = {"runId": admission.run_id, "snapshotId": admission.snapshot_id,
                         "sessionNonce": secrets.token_hex(16), "planDigest": submission.expected_plan_digest,
                         "inputSemanticDigest": submission.expected_input_semantic_digest,
                         "installationDigest": admission.installation_digest,
                         "firmwareDigest": configuration["firmwareSha256"],
                         "modelDigest": configuration["modelSha256"]}
        self.socket_base = provider.socket_base
        self.workspace_key = self.session.get("workspaceKey") if self.kind == "debug" else None
        self._lock = threading.Lock()
        self._run_directory_identity = None
        self._directories = {}
        self.staged = {}
        self.scripts = None
        self.launch_binding = None
        self.child_env = None
        self.child = None
        self.child_state = None
        self.socket_directory = None
        self.socket_lock_fd = None
        self.witness_failed = False
        self.ready = None
        self.ready_at = None
        self.attach = None
        self.attach_sequence = 0
        self.attach_state = "not-started"
        self.ever_attached = False
        self.attach_read_failures = 0
        self.marker_invalid_reason = None
        self.observation = None
        self.session_log = None
        self.cleanup_outcomes = {}
        self.failure = None
        self.stale_marker = False
        self.marker_invalid = None
        self.exit_observed = None
        self.escalated = None
        self.released_at = None
        self.stop_published = False
        self.stop_reason = None
        self.settled = None  # (cleanup, reason codes) once settled
        self._ready_units = set()

    # -- shared checks ------------------------------------------------------------------------

    def installation_digest(self):
        try:
            self.enrollment.verify_current()
        except InstallationError:
            self._record_failure("RTL_DEV_INSTALLATION_CHANGED")
            return None
        return self.enrollment.installation_digest

    def _record_failure(self, code):
        with self._lock:
            if self.failure is None:
                self.failure = code

    def _limit(self, context):
        return min(self.startup_deadline, context.deadline)

    def _check(self, context):
        if self.intent.event.is_set():
            _fail("DX_CANCELLED", "OWNER_INTENT_SELECTED")
        if time.monotonic() >= self._limit(context):
            _fail("DX_STARTUP_TIMEOUT", "AGGREGATE_STARTUP_DEADLINE")

    def startup_check(self):
        if self.intent.event.is_set():
            _fail("DX_CANCELLED", "OWNER_INTENT_SELECTED")
        if self.startup_deadline is not None and time.monotonic() >= self.startup_deadline:
            _fail("DX_STARTUP_TIMEOUT", "AGGREGATE_STARTUP_DEADLINE")

    def validate_runtime(self, configuration, prepared):
        if (prepared != self.preparation.prepared or len(prepared.providers) != 1
                or prepared.providers[0].configuration != configuration):
            _fail("RTL_DEV_SOURCE_CHANGED", "PREPARATION_CHANGED")

    # -- staging ------------------------------------------------------------------------------

    def _ensure_run_directory(self):
        with self._lock:
            if self._run_directory_identity is not None:
                return
            try:
                make_directory(self.runtime_root, self.run_directory, exclusive=True)
                info = os.stat(self.run_directory, follow_symlinks=False)
            except (SafeIOError, OSError):
                _fail("RTL_DEV_SOURCE_CHANGED", "STAGING_UNAVAILABLE_OR_STALE")
            self._run_directory_identity = (info.st_dev, info.st_ino)

    def _unit_directory(self, unit):
        self._ensure_run_directory()
        return self.run_directory / unit

    def _write_new(self, anchor, path, data):
        try:
            with open_write(anchor, path) as stream:
                if stream.write(data) != len(data):
                    raise SafeIOError("WRITE_FAILED")
        except (SafeIOError, OSError):
            _fail("RTL_DEV_STAGING_UNAVAILABLE", "STAGING_WRITE_FAILED")

    def _verify_staged(self, path, expected, limit, context, code):
        try:
            _data, _size, value = read_file(path, limit, "STAGED_BINDING", keep=False,
                                            deadline=lambda: self._check(context))
        except InstallationError:
            _fail(code, "STAGED_BINDING_UNREADABLE")
        if value != expected:
            _fail(code, "STAGED_BINDING_CHANGED")

    def _source(self, unit):
        if unit == "firmware":
            store = self.provider.firmware_store
            record = store.find(self.admission.firmware_admission_id) if store is not None else None
            if record is None or record.get("firmwareSha256") != self.identity["firmwareDigest"]:
                _fail("RTL_DEV_SOURCE_CHANGED", "FIRMWARE_ADMISSION_GONE")
            return store.store_path(record), "firmware.elf", FIRMWARE_LIMIT, "RTL_DEV_SOURCE_CHANGED"
        return (self.enrollment.staged_file("model/libVtop.so"), "libVtop.so", MODEL_LIMIT,
                "RTL_DEV_INSTALLATION_CHANGED")

    def _stage_unit(self, unit, context):
        source, name, limit, code = self._source(unit)
        expected = self.identity["firmwareDigest" if unit == "firmware" else "modelDigest"]
        try:
            data, _size, value = read_file(source, limit, "STAGE_SOURCE", deadline=lambda: self._check(context))
        except InstallationError:
            _fail(code, "STAGE_SOURCE_UNREADABLE")
        if value != expected:
            _fail(code, "STAGE_SOURCE_CHANGED")
        directory = self._unit_directory(unit)
        try:
            with create_directory(self.runtime_root, directory) as anchor:
                info = os.fstat(anchor.descriptor)
                with self._lock:
                    self._directories[unit] = (info.st_dev, info.st_ino)
                self._write_new(anchor, directory / name, data)
        except SafeIOError:
            _fail("RTL_DEV_SOURCE_CHANGED", "STAGING_UNAVAILABLE_OR_STALE")
        self._check(context)
        self._verify_staged(directory / name, expected, limit, context, code)
        self.staged[unit] = directory / name
        return PhaseReceipt("prepared", (unit + "-staging",), observation_bytes=canonical(
            {"artifact": unit, "sha256": expected}).encode())

    def _activate_unit(self, unit, context):
        expected = self.identity["firmwareDigest" if unit == "firmware" else "modelDigest"]
        if unit not in self.staged:
            _fail("RTL_DEV_SOURCE_CHANGED", "STAGED_BINDING_MISSING")
        limit = FIRMWARE_LIMIT if unit == "firmware" else MODEL_LIMIT
        self._verify_staged(self.staged[unit], expected, limit, context, "RTL_DEV_SOURCE_CHANGED")
        return PhaseReceipt("started", (unit + "-binding",), observation_bytes=canonical(
            {"artifact": unit, "sha256": expected}).encode())

    def _render(self, directory, platform_name):
        cpu = str(directory)
        identity = {"OUTPUT_DIRECTORY": cpu, "RUN_ID": self.identity["runId"], "SNAPSHOT_ID": self.identity["snapshotId"],
                    "SESSION_NONCE": self.identity["sessionNonce"], "PLAN_DIGEST": self.identity["planDigest"],
                    "INPUT_SEMANTIC_DIGEST": self.identity["inputSemanticDigest"],
                    "INSTALLATION_DIGEST": self.identity["installationDigest"],
                    "FIRMWARE_DIGEST": self.identity["firmwareDigest"], "MODEL_DIGEST": self.identity["modelDigest"]}
        paths = {"PLATFORM_PATH": cpu + "/" + platform_name, "MODEL_PATH": str(self.staged["ip"]),
                 "FIRMWARE_PATH": str(self.staged["firmware"]), "SESSION_SCRIPT_PATH": cpu + "/session.py"}
        if self.kind == "debug" and self.session.get("mmioDebuggerReads") not in ("refuse", "allow"):
            _fail("RTL_DEV_POLICY_LIMIT", "MMIO_POLICY_INVALID")  # review X6-05/X6R2-03: fail closed
        try:
            if self.kind == "debug":
                session_py = render_template(session_templates.DEV_SESSION_DEBUG_PY, {
                    **identity, "SOCKET_PATH": str(self.socket_directory / sandbox.SOCKET_NAME),
                    "WATCHDOG_MILLISECONDS": str((self.session["leaseSeconds"] + 30) * 1000),
                    "MMIO_POLICY": self.session["mmioDebuggerReads"]})
                run_resc = render_template(session_templates.DEV_DEBUG_RESC, paths)
            else:
                session_py = render_template(session_templates.DEV_SESSION_RUN_PY, {
                    **identity, "WATCHDOG_MILLISECONDS": str((self.session["wallTimeoutSeconds"] + 30) * 1000),
                    "VIRTUAL_DURATION_SECONDS": virtual_seconds(self.session["virtualDurationNs"])})
                run_resc = render_template(session_templates.DEV_RUN_RESC, paths)
        except RunFailure as error:
            _fail(dev_code(error), error.reason)
        return run_resc, session_py

    def _prepare_cpu(self, context):
        if set(self.staged) != {"firmware", "ip"}:
            _fail("RTL_DEV_SOURCE_CHANGED", "STAGED_BINDING_MISSING")
        sandbox.check_run_directory(self.run_directory, self.socket_base)
        platform_name = self.configuration["platformFile"]
        expected = reference_contract.PLATFORM_DIGESTS.get(platform_name)
        try:
            platform_bytes, _size, value = read_file(self.enrollment.staged_file("platform/" + platform_name),
                                                     PLATFORM_LIMIT, "PLATFORM")
        except InstallationError:
            _fail("RTL_DEV_INSTALLATION_CHANGED", "PLATFORM_UNREADABLE")
        if expected is None or value != expected:
            _fail("RTL_DEV_INSTALLATION_CHANGED", "PLATFORM_CHANGED")
        directory = self._unit_directory("cpu")
        if self.kind == "debug":
            if not sandbox.socket_path_fits(self.socket_base, self.workspace_key):
                _fail("RTL_DEV_SOCKET_PATH_TOO_LONG", "SOCKET_PATH_TOO_LONG")
            path, lock_fd = sandbox.prepare_socket_directory(self.socket_base, self.workspace_key)
            with self._lock:
                self.socket_directory, self.socket_lock_fd = path, lock_fd
        run_resc, session_py = self._render(directory, platform_name)
        try:
            with create_directory(self.runtime_root, directory) as anchor:
                info = os.fstat(anchor.descriptor)
                with self._lock:
                    self._directories["cpu"] = (info.st_dev, info.st_ino)
                self._write_new(anchor, directory / platform_name, platform_bytes)
                self._write_new(anchor, directory / "session.py", session_py)
                self._write_new(anchor, directory / "run.resc", run_resc)
                try:
                    child_env = create_child_env_directory(anchor, directory)
                    environment = closed_child_environment(child_env, "none", None, None)
                except RunFailure as error:
                    _fail(dev_code(error), error.reason)
                except (SafeIOError, OSError, ValueError):
                    _fail("RTL_DEV_STAGING_UNAVAILABLE", "CHILD_ENV_UNAVAILABLE")
        except SafeIOError:
            _fail("RTL_DEV_SOURCE_CHANGED", "STAGING_UNAVAILABLE_OR_STALE")
        self._check(context)
        manifest = generated_script_manifest(run_resc, session_py)
        self.scripts = (manifest, generated_script_digest(manifest))
        bwrap = Path(self.policy.bwrap_path)
        argv = sandbox.build_argv(bwrap, self.enrollment.apphost_path, directory, self.socket_base,
                                  self.socket_directory)
        launch = FixedProcessInstallation(
            bwrap, argv[1:], directory, tuple(sorted(environment.items())),
            (InstallationFile(bwrap, self.policy.bwrap_sha256),
             InstallationFile(self.enrollment.apphost_path, self.enrollment.runtime["apphostSha256"]),
             InstallationFile(directory / "run.resc", "sha256:" + hashlib.sha256(run_resc).hexdigest()),
             InstallationFile(directory / "session.py", "sha256:" + hashlib.sha256(session_py).hexdigest()),
             InstallationFile(directory / platform_name, value),
             InstallationFile(self.staged["firmware"], self.identity["firmwareDigest"]),
             InstallationFile(self.staged["ip"], self.identity["modelDigest"])))
        self.launch_binding = launch
        self.argv = argv
        self.child_env = child_env
        return PhaseReceipt("prepared", ("cpu-staging",), observation_bytes=canonical(
            {"generatedScriptDigest": self.scripts[1], "launchDigest": launch.installation_digest,
             "sessionKind": self.kind}).encode())

    def _recheck_scripts(self, directory):
        manifest, _digest = self.scripts
        try:
            run_resc, _s, _v = read_file(directory / "run.resc", SCRIPT_LIMIT, "GENERATED_SCRIPT")
            session_py, _s, _v = read_file(directory / "session.py", SCRIPT_LIMIT, "GENERATED_SCRIPT")
        except InstallationError:
            _fail("RTL_DEV_SOURCE_CHANGED", "GENERATED_SCRIPT_CHANGED")
        if generated_script_manifest(run_resc, session_py) != manifest:
            _fail("RTL_DEV_SOURCE_CHANGED", "GENERATED_SCRIPT_CHANGED")

    def _start_cpu(self, context):
        if self.launch_binding is None or self.scripts is None:
            _fail("RTL_DEV_SOURCE_CHANGED", "LAUNCH_BINDING_MISSING")
        directory = self.run_directory / "cpu"
        self._recheck_scripts(directory)
        for name in MARKERS:
            if os.path.lexists(directory / name):
                with self._lock:
                    self.stale_marker = True
                _fail("RTL_DEV_SOURCE_CHANGED", "STALE_MARKER")
        if self.kind == "debug":
            try:
                entries = set(os.listdir(self.socket_directory))
                info = os.stat(self.socket_directory, follow_symlinks=False)
            except OSError:
                _fail("RTL_DEV_SESSION_PATH_UNSAFE", "SOCKET_DIRECTORY_GONE")
            if entries != {sandbox.LOCK_NAME} or stat.S_IMODE(info.st_mode) != 0o700:
                _fail("RTL_DEV_SESSION_PATH_UNSAFE", "SOCKET_DIRECTORY_CHANGED")
        self._check(context)
        try:
            verify_child_env_directory(self.child_env)
        except RunFailure as error:
            _fail(dev_code(error), error.reason)
        try:
            child = self.launch_binding.launch()
        except ProcessOwnershipError as error:
            with self._lock:
                self.child = error.child
            _fail("RTL_DEV_INSTALLATION_UNAVAILABLE", "PROCESS_OWNERSHIP_UNAVAILABLE")
        except ExecutionInputError as error:
            _fail("RTL_DEV_INSTALLATION_CHANGED" if error.code == "MPX-INSTALLATION-CHANGED"
                  else "RTL_DEV_INSTALLATION_UNAVAILABLE", "LAUNCH_REFUSED")
        except OSError:
            _fail("RTL_DEV_SANDBOX_UNAVAILABLE", "LAUNCH_FAILED")
        with self._lock:
            self.child = child
        child.configure(b"")
        self.observe_child()
        return PhaseReceipt("started", (child.reference,), observation_bytes=canonical(
            {"launchDigest": self.launch_binding.installation_digest}).encode())

    # -- markers ------------------------------------------------------------------------------

    def _marker(self, name, limit):
        path = self.run_directory / "cpu" / name
        if not os.path.lexists(path):
            return None
        try:
            data, _size, _value = read_file(path, limit, "MARKER")
        except InstallationError as error:
            return error
        return data

    @property
    def startup_complete(self):
        return self._ready_units == {"firmware", "ip"}

    def observe_child(self):
        child = self.child
        if child is None:
            return "unknown"
        state = child.observe()
        with self._lock:
            self.child_state = state
        return state

    def _require_running(self):
        state = self.observe_child()
        if state == "exited":
            _fail("DX_PROCESS_EXITED_UNEXPECTEDLY", "EXITED_AFTER_READY")
        if state != "running":
            _fail("DX_CLEANUP_UNKNOWN", "ORIGINAL_OWNERSHIP_UNKNOWN")

    def _wait_ready(self, context):
        limit = self._limit(context)
        socket_file = self.socket_directory / sandbox.SOCKET_NAME if self.kind == "debug" else None
        while True:
            self._check(context)
            data = self._marker("ready.json", READY_LIMIT)
            if data is not None and (socket_file is None or sandbox.socket_ready(socket_file)):
                break
            state = self.observe_child()
            if state == "unknown":
                _fail("DX_CLEANUP_UNKNOWN", "ORIGINAL_OWNERSHIP_UNKNOWN")
            if state != "running":
                data = self._marker("ready.json", READY_LIMIT)
                if data is None:
                    _fail("DX_READY_MISSING", "EXITED_BEFORE_READY")
                _fail("DX_PROCESS_EXITED_UNEXPECTEDLY", "EXITED_AT_READY")
            if time.monotonic() >= limit:
                _fail("DX_STARTUP_TIMEOUT", "READY_NOT_PUBLISHED")
            self.intent.event.wait(MARKER_POLL_SECONDS)
        if isinstance(data, InstallationError):
            self.ready = MarkerFact(b"", "DX_READY_INVALID")
            self.marker_invalid = "DX_READY_INVALID"
            _fail("DX_READY_INVALID", "READY_UNREADABLE")
        try:
            validate_ready(data, self.identity, self.kind)
            self.ready = MarkerFact(data, None)
        except RunFailure as error:
            self.ready = MarkerFact(data, error.code)
            self.marker_invalid = error.code
            raise
        self._require_running()
        self._check(context)
        with self._lock:
            self.ready_at = time.monotonic()
            if self.kind == "debug":
                self.attach_state = "listening"
        return PhaseReceipt("ready", (self.child.reference,), "interface", canonical(
            {"readyDigest": self.ready.digest, "witness": "initialization"}).encode())

    def _ready_binding(self, unit, context):
        self._check(context)
        if self.ready is None or self.ready.code is not None:
            _fail("DX_READY_INVALID", "READY_NOT_VERIFIED")
        value = json.loads(self.ready.data)
        key = "firmwareDigest" if unit == "firmware" else "modelDigest"
        if value[key] != self.identity[key]:
            _fail("DX_READY_INVALID", "READY_BINDING")
        self._require_running()
        with self._lock:
            self._ready_units.add(unit)
        return PhaseReceipt("ready", (unit + "-binding",), "interface", canonical({key: value[key]}).encode())

    def poll_observation(self):
        """Freeze verified observation bytes once; None while unpublished."""
        if self.observation is not None:
            return self.observation
        data = self._marker("observation.json", OBSERVATION_LIMIT)
        if data is None:
            return None
        phase = "after-run" if self.kind == "run" else "at-stop"
        if isinstance(data, InstallationError):
            fact = MarkerFact(b"", "DX_OBSERVATION_INVALID")
        else:
            try:
                validate_observation(data, self.identity, phase)
                fact = MarkerFact(data, None)
            except RunFailure as error:
                fact = MarkerFact(data, error.code)
        with self._lock:
            if self.observation is None:
                self.observation = fact
                if fact.code is not None and self.marker_invalid is None:
                    self.marker_invalid = fact.code
        return self.observation

    def poll_attach(self):
        """(changed, value) for the newest valid attach marker; raises RunFailure(DX_ATTACH_INVALID)."""
        data = self._marker("attach.json", ATTACH_LIMIT)
        if data is None:
            return False, self.attach
        if isinstance(data, InstallationError):
            # The forwarder re-publishes attach.json by atomic replacement (each counter change); a read that
            # races a replacement fails the identity check of the bounded reader. Only a marker that stays
            # unreadable across consecutive polls is invalid (fail closed).
            self.attach_read_failures += 1
            if self.attach_read_failures < ATTACH_READ_RETRIES:
                return False, self.attach
            self.marker_invalid, self.marker_invalid_reason = "DX_ATTACH_INVALID", "ATTACH_UNREADABLE"
            _fail("DX_ATTACH_INVALID", "ATTACH_UNREADABLE")
        self.attach_read_failures = 0
        try:
            value = validate_attach(data, self.identity, self.attach_sequence)
        except RunFailure as error:
            self.marker_invalid, self.marker_invalid_reason = error.code, error.reason
            raise
        if value["sequence"] == self.attach_sequence:
            if value != self.attach:
                self.marker_invalid, self.marker_invalid_reason = "DX_ATTACH_INVALID", "ATTACH_SEQUENCE"
                _fail("DX_ATTACH_INVALID", "ATTACH_SEQUENCE")
            return False, self.attach
        with self._lock:
            self.attach = value
            self.attach_sequence = value["sequence"]
            self.attach_state = value["state"]
            if value["state"] == "attached":
                self.ever_attached = True
        return True, value

    # -- public RuntimeProvider callbacks -------------------------------------------------------

    def dispatch(self, phase, configuration, context):
        try:
            self._check(context)
            handlers = {
                "fw-prepare": lambda: self._stage_unit("firmware", context),
                "ip-prepare": lambda: self._stage_unit("ip", context),
                "fw-start": lambda: self._activate_unit("firmware", context),
                "ip-start": lambda: self._activate_unit("ip", context),
                "cpu-prepare": lambda: self._prepare_cpu(context),
                "cpu-start": lambda: self._start_cpu(context),
                "cpu-ready": lambda: self._wait_ready(context),
                "fw-ready": lambda: self._ready_binding("firmware", context),
                "ip-ready": lambda: self._ready_binding("ip", context),
            }
            if phase.phase_id not in handlers:
                _fail("RTL_DEV_SOURCE_CHANGED", "PHASE_UNSUPPORTED")
            receipt = handlers[phase.phase_id]()
            self._check(context)
            return receipt
        except RunFailure as error:
            self._record_failure(error.code)
            raise
        except ExecutionInputError as error:
            self._record_failure(error.code)
            raise

    def observe_runtime(self, configuration, context):
        state = self.observe_child()
        return state if state in ("running", "exited") else "unknown"

    def _child_uncertain(self):
        return self.child is not None and self.child_state != "released"

    def cleanup(self, phase, configuration, context):
        self.intent.select(SDK_CLEANUP, deadline=False, quiet=True)
        _reason, _operation, _selected, stop_deadline = self.intent.snapshot()
        deadline = context.deadline if stop_deadline is None else min(context.deadline, stop_deadline)
        try:
            if phase.phase_id == "cpu-start":
                outcome = self._release_child(deadline)
            elif self._child_uncertain() or self.witness_failed:
                outcome = "unknown"  # never remove inputs a possibly live child or socket still uses
            elif phase.phase_id == "cpu-prepare":
                self._retain_late_markers()
                outcome = self._release_socket_directory()
                unit = self._remove_unit("cpu")
                outcome = unit if outcome == "released" else outcome
            elif phase.phase_id in ("fw-prepare", "ip-prepare"):
                outcome = self._remove_unit("firmware" if phase.phase_id == "fw-prepare" else "ip")
            else:
                outcome = "released"
        except Exception:
            outcome = "unknown"
        if time.monotonic() > deadline and outcome == "released" and phase.phase_id == "cpu-start":
            outcome = "unknown"
        with self._lock:
            self.cleanup_outcomes[phase.phase_id] = outcome
        return outcome

    def _publish_stop(self):
        directory = self.run_directory / "cpu"
        if not os.path.isdir(directory):
            return False
        try:
            atomic_write(self.runtime_root, directory / "stop.json", stop_marker(self.identity))
        except (SafeIOError, OSError):
            return False
        return True

    def _release_child(self, deadline):
        child = self.child
        if child is None:
            return "released"
        state = self.observe_child()
        if state != "running":
            self.exit_observed = "before-stop-marker" if state == "exited" else None
        else:
            self.stop_published = self._publish_stop()
            cooperative_end = min(deadline, time.monotonic() + COOPERATIVE_EXIT_SECONDS)
            while state == "running" and time.monotonic() < cooperative_end:
                time.sleep(MARKER_POLL_SECONDS)
                state = self.observe_child()
            if state == "exited":
                self.exit_observed = "after-stop-marker"
        self.escalated = state == "running"
        released = child.stop(deadline=deadline)
        with self._lock:
            self.child_state = released if released in ("released", "unknown") else "unknown"
            if released == "released":
                self.released_at = time.monotonic()
        if released != "released":
            return "unknown"
        if self.socket_directory is not None:
            if not sandbox.wait_socket_refuses(self.socket_directory / sandbox.SOCKET_NAME, deadline):
                with self._lock:
                    self.witness_failed = True
                return "unknown"
        return "released"

    def _release_socket_directory(self):
        if self.socket_directory is None:
            return "released"
        try:
            sandbox.remove_socket_directory(self.socket_directory, self.socket_lock_fd)
        except OSError:
            return "failed"
        finally:
            with self._lock:
                self.socket_lock_fd = None
        return "released"

    def _retain_late_markers(self):
        if self.ready is None:
            data = self._marker("ready.json", READY_LIMIT)
            if isinstance(data, bytes):
                try:
                    validate_ready(data, self.identity, self.kind)
                    self.ready = MarkerFact(data, None)
                except RunFailure as error:
                    self.ready = MarkerFact(data, error.code)
        self.poll_observation()
        if self.kind == "debug":
            try:
                self.poll_attach()
            except RunFailure:
                pass
        data = self._marker("session.log", SESSION_LOG_LIMIT)
        if isinstance(data, bytes):
            self.session_log = data

    def _remove_unit(self, unit):
        identity = self._directories.get(unit)
        path = self.run_directory / unit
        if identity is not None:
            try:
                remove_tree(self.runtime_root, path, expected_identity=identity)
            except SafeIOError as error:
                if error.code != "FILE_MISSING":
                    return "failed"
            except OSError:
                return "failed"
        if self._run_directory_identity is not None:
            try:
                os.rmdir(self.run_directory)
            except OSError:
                pass
        return "released"

    # -- facts and live state -------------------------------------------------------------------

    def remaining_seconds(self):
        budget = self.session["leaseSeconds"] if self.kind == "debug" else self.session["wallTimeoutSeconds"]
        if self.ready_at is None:
            return budget
        return max(0, int(math.ceil(budget - (time.monotonic() - self.ready_at))))

    def counters(self):
        attach = self.attach or {}
        return {"rejected": attach.get("rejected", 0), "refusedMmio": attach.get("refusedMmio", 0),
                "unsupported": attach.get("unsupported", 0)}

    def live(self, owner_generation, *, failed=False, stop_reason=None):
        with self._lock:
            counters = self.counters()
            if self.settled is not None:
                cleanup, codes = self.settled
            else:
                cleanup, codes = "not_started", ()
            readiness = "failed" if failed else ("ready" if self.ready_at is not None else "pending")
            socket_path = None
            if self.kind == "debug" and self.socket_directory is not None:
                socket_path = str(self.socket_directory / sandbox.SOCKET_NAME)
            return LiveSessionState(
                run_id=self.run_id, owner_generation=owner_generation, session_kind=self.kind, readiness=readiness,
                attach_state=self.attach_state if self.kind == "debug" else "not-started",
                rejected=counters["rejected"], refused_mmio=counters["refusedMmio"], socket_path=socket_path,
                workspace_key=self.workspace_key, lease_remaining_seconds=self.remaining_seconds(),
                stop_reason=stop_reason, cleanup=cleanup, reason_codes=tuple(codes),
                unsupported=counters["unsupported"])

    def facts(self):
        with self._lock:
            observation = None
            if self.observation is not None:
                observation = "valid" if self.observation.code is None else "invalid"
            return {"childState": self.child_state, "cleanup": dict(self.cleanup_outcomes), "failure": self.failure,
                    "exitObserved": self.exit_observed, "escalated": self.escalated,
                    "stopMarkerPublished": self.stop_published, "witnessFailed": self.witness_failed,
                    "readyMarker": self.ready is not None, "staleMarker": self.stale_marker,
                    "markerInvalid": self.marker_invalid, "markerInvalidReason": self.marker_invalid_reason,
                    "observation": observation,
                    "attach": self.counters() if self.attach is not None else None, "kind": self.kind,
                    "generatedScriptDigest": None if self.scripts is None else self.scripts[1],
                    "launchDigest": None if self.launch_binding is None else self.launch_binding.installation_digest}


def virtual_seconds(nanoseconds: int) -> str:
    """`virtualDurationNs / 1e9` with exactly nine fractional digits (integer arithmetic)."""
    return f"{nanoseconds // 1000000000}.{nanoseconds % 1000000000:09d}"


# -- Studio run report (existing state.json / evidence.jsonl grammar) -------------------------------

class DevStudioReport:
    """The existing generic Studio run report written by the dev backend task (own class)."""

    def __init__(self, run_root, request, secret, task):
        self.root = Path(run_root)
        self.request = request
        self.count = 0
        self.previous = "0" * 64
        self.journal = None
        self.state = {"state": "preparing", "stateVersion": 1, "cleanup": "not_started", "evidence": "collecting",
                      "pid": task.pid, "createTime": task.create_time, "ownerDigest": digest(secret),
                      "ownerTaskId": task.task_id, "commandResults": {},
                      "effectivePlanDigest": request["snapshot"]["planDigest"],
                      "effectiveSemanticDigest": request["snapshot"]["semanticDigest"],
                      "runtimeStatus": {"phase": "preparing",
                                        "components": {"firmware": "pending", "ip": "pending", "cpu": "pending"}}}

    def open(self):
        self.journal = (self.root / "evidence.jsonl").open("xb", buffering=0)
        self.save()

    def save(self):
        self.state["updatedAt"] = time.time()
        atomic_write(self.root, self.root / "state.json", canonical(self.state).encode())

    def emit(self, kind, payload):
        if self.journal is None:
            return
        self.count += 1
        body = {"schemaVersion": "1.0", "eventId": f"{self.request['runId']}:{self.count}",
                "runId": self.request["runId"], "snapshotId": self.request["snapshot"]["snapshotId"],
                "sequence": str(self.count), "type": kind, "recordedAt": time.time(), "sourceTime": None,
                "source": {"providerId": PROVIDER_ID, "version": PROVIDER_VERSION}, "elementRefs": [],
                "evidenceClass": "observed", "payload": payload,
                "evidenceRefs": [self.request["runId"] + ":provider-journal"], "previousDigest": self.previous}
        self.previous = hashlib.sha256(canonical(body).encode()).hexdigest()
        self.journal.write((canonical({**body, "digest": self.previous}) + "\n").encode())

    def transition(self, state, **changes):
        self.state["stateVersion"] += 1
        self.state["state"] = state
        self.state["runtimeStatus"]["phase"] = state
        self.state.update(changes)
        self.emit("run.state_changed", {"state": state, "stateVersion": self.state["stateVersion"]})
        self.save()

    def close(self):
        if self.journal is not None:
            self.journal.close()
            self.journal = None
            data = (self.root / "evidence.jsonl").read_bytes()
            self.state.update(journalDigest=digest(data), eventCount=self.count)


# -- BackendTask body -----------------------------------------------------------------------------

def _platform_projection(snapshot):
    if not snapshot:
        return None
    return {key: snapshot.get(key) for key in ("runId", "planDigest", "inputSemanticDigest", "operationId",
                                               "correlationId", "stopOperationId", "state", "stateVersion",
                                               "cleanup", "evidenceWriter", "failureCode")}


class DevRunDriver:
    """The BackendTask target: one dev session through the launch's public service, then settlement."""

    def __init__(self, owner, run, service, run_root):
        self.owner = owner
        self.run = run
        self.service = service
        self.root = Path(run_root)
        self.intent = run.intent
        self.task = None
        self.finished = threading.Event()
        self.start_returned = threading.Event()
        self.report = None
        self.reader = None
        self.writer = None
        self.seen = {}
        self._seen_lock = threading.Lock()
        self.control_observed = None
        self.start_refusal = None
        self.entry_monotonic_ns = None
        self.stopping = False
        self.stop_requested_at = None

    # -- control supervisor -------------------------------------------------------------------

    def poll_control(self):
        command = self.reader.read() if self.reader is not None else None
        if command is None:
            return False
        with self._seen_lock:
            if command["operationId"] in self.seen or len(self.seen) >= 128:
                return False
            self.seen[command["operationId"]] = time.monotonic()
        reason = "user-stop" if command["kind"] == "stop" else "user-cancel"
        if self.intent.select(reason, operation_id=command["operationId"]):
            self.control_observed = self.intent.selected
            return True
        return False

    def _supervise(self):
        stop_driven = False
        while not self.finished.is_set():
            try:
                if self.poll_control() and not stop_driven:
                    stop_driven = True
                    self.request_stop(self.intent.stop_deadline)
            except Exception:
                pass
            self.finished.wait(CONTROL_POLL_SECONDS)

    def request_stop(self, deadline):
        attempts = 0
        while True:
            try:
                snapshot = self.service.read(self.run.run_id)
            except ExecutionInputError as error:
                if error.code != "MPX-RUN-NOT-FOUND":
                    return None
                if self.start_returned.is_set() or time.monotonic() >= deadline:
                    return None
                self.finished.wait(CONTROL_POLL_SECONDS)
                continue
            if snapshot["state"] in TERMINAL_SDK_STATES:
                return snapshot
            try:
                return self.service.stop(self.run.run_id, expected_version=snapshot["stateVersion"])
            except ExecutionInputError as error:
                attempts += 1
                if (error.code != "MPX-STATE-VERSION-CONFLICT" or attempts >= STOP_ATTEMPTS
                        or time.monotonic() >= deadline):
                    return None

    def owner_cancel(self):
        """Backend shutdown: select `user-cancel` (no operation) and drive the public stop."""
        if self.intent.select("user-cancel"):
            self.control_observed = self.intent.selected
        _reason, _operation, _selected, deadline = self.intent.snapshot()
        threading.Thread(target=self.request_stop, args=(deadline or time.monotonic() + CLEANUP_SECONDS,),
                         name="dx-owner-cancel-" + self.run.run_id, daemon=True).start()

    def _observe_exit(self):
        for _attempt in range(STOP_ATTEMPTS):
            try:
                snapshot = self.service.read(self.run.run_id)
                if snapshot["state"] != "running":
                    return
                self.service.observe(self.run.run_id, expected_version=snapshot["stateVersion"])
                return
            except ExecutionInputError as error:
                if error.code != "MPX-STATE-VERSION-CONFLICT":
                    return

    def elapsed_ns(self):
        return max(0, time.monotonic_ns() - self.entry_monotonic_ns)

    # -- main flow ----------------------------------------------------------------------------

    def execute(self, task_id):
        entry = time.monotonic()
        self.entry_monotonic_ns = time.monotonic_ns()
        self.run.startup_deadline = entry + STARTUP_SECONDS
        snapshot = None
        settled = False
        supervisor = None
        try:
            request = json.loads((self.root / "request.json").read_bytes())
            secret, _size, _value = read_file(self.root / "owner.key", KEY_LIMIT, "OWNER_KEY")
            self.report = DevStudioReport(self.root, request, secret, self.task)
            self.report.open()
            self.reader = ControlReader(self.root, secret)
            supervisor = threading.Thread(target=self._supervise, name="dx-supervisor-" + self.run.run_id,
                                          daemon=True)
            supervisor.start()
            self.report.emit("log.appended", {"severity": "info", "message": "Developer session preparation started."})
            snapshot = self._start()
            if snapshot is not None and snapshot["state"] == "running":
                self.report.state["runtimeStatus"]["components"] = {"firmware": "bound", "ip": "bound",
                                                                    "cpu": "running"}
                self._open_writer(ready=True)
                self.report.transition("running", startedAt=time.time())
                self._observe()
            if self.start_refusal is None:
                snapshot = self._await_terminal(snapshot)
            settled = self._settle(snapshot)
            return 0 if self.report.state["state"] == "stopped" else 1
        finally:
            if not settled:
                self._abandon()
            self.finished.set()
            if supervisor is not None:
                supervisor.join(timeout=2)

    def _open_writer(self, *, ready):
        from .evidence import DevEvidenceWriter

        if self.writer is not None:
            return
        run = self.run
        try:
            writer = DevEvidenceWriter(self.owner.data_root, self.owner.runtime_root, run_id=run.run_id,
                                       snapshot_id=run.admission.snapshot_id, plan_digest=run.identity["planDigest"],
                                       input_semantic_digest=run.identity["inputSemanticDigest"],
                                       entry_monotonic_ns=self.entry_monotonic_ns)
            writer.open(run.preparation.prepared.inspection.to_data()["plan"], ready=ready,
                        source_documents=run.preparation.prepared.submission.documents)
            self.writer = writer
        except Exception:
            self.writer = None

    def _abandon(self):
        try:
            self.intent.select("ownership-unknown")
            self.request_stop(time.monotonic() + CLEANUP_SECONDS)
        except Exception:
            pass
        try:
            unclaimed = self.owner.release_run(self.run, released=True, claimed=False)
        except Exception:
            unclaimed = False
        if not unclaimed:
            self.owner.release_run(self.run, released=False, claimed=True)
        if self.report is not None:
            try:
                self.report.state.update(cleanup="complete" if unclaimed else "unknown", evidence="partial",
                                         reason="RTL_DEV_INSTALLATION_UNAVAILABLE" if unclaimed
                                         else "RTL_DEV_OWNER_RECOVERY_REQUIRED", endedAt=time.time())
                self.report.transition("failed")
                self.report.close()
                self.report.save()
            except Exception:
                pass

    def _start(self):
        try:
            permit = self.run.provider.host_permit(self.run.admission,
                                                   runtime_binding_digest=self.service.runtime_binding_digest)
        except ExecutionInputError as error:
            self.start_refusal = dev_code(error)
            self.start_returned.set()
            return None
        try:
            self.owner.record_attempt(self.run.run_id)
        except InstallationError as error:
            # runtime-roots.md 3 (review X6-04): a ledger write failure refuses the start before the SDK
            # and fences this launch; a full ledger refuses with its own code.
            self.start_refusal = error.code
            if error.code == "RTL_DEV_OWNER_RECOVERY_REQUIRED":
                with self.owner._lock:
                    self.owner.fence = self.owner.fence or (error.code, error.reason)
            self.start_returned.set()
            return None
        try:
            preparation = self.run.preparation
            return self.service.start(preparation.prepared, preparation.lifecycle, permit,
                                      idempotency_key=self.run.admission.operation_id)
        except ExecutionInputError as error:
            self.start_refusal = error.code
            return None
        finally:
            self.start_returned.set()

    def _select(self, reason):
        if self.intent.select(reason):
            self.report.transition("stopping", cleanup="in_progress")
            self.request_stop(self.intent.stop_deadline)
            return True
        return False

    def _observe(self):
        """Single owner observation loop (debug-session.md 7.1; every 10 ms, first applicable wins)."""
        run = self.run
        session = run.session
        writer_attach_events = 0
        while not self.intent.event.is_set():
            try:
                current = self.service.read(run.run_id)
            except ExecutionInputError:
                return
            if current["state"] != "running":
                return
            now = time.monotonic()
            state = run.observe_child()
            if state != "running":
                if self.poll_control():
                    return
                if self.intent.select("unexpected-exit" if state == "exited" else "ownership-unknown"):
                    self._observe_exit()
                return
            if run.kind == "run":
                observation = run.poll_observation()
                if observation is not None:
                    if self.poll_control():
                        self.report.transition("stopping", cleanup="in_progress")
                        self.request_stop(self.intent.stop_deadline)
                        return
                    self._select("run-completed" if observation.code is None else "result-invalid")
                    return
                if now - run.ready_at >= session["wallTimeoutSeconds"]:
                    self._select("wall-timeout")
                    return
            else:
                try:
                    changed, value = run.poll_attach()
                except RunFailure:
                    self._select("result-invalid")
                    return
                if changed and self.writer is not None and writer_attach_events < MAX_ATTACH_EVENTS:
                    writer_attach_events += 1
                    self.writer.attach_observed(value["state"], value["sequence"], value["rejected"],
                                                value["refusedMmio"], value["unsupported"], self.elapsed_ns())
                elif changed and self.writer is not None:
                    self.writer.attach_truncated = True
                if value is not None and value["state"] == "detached":
                    self._select("debugger-detached")
                    return
                if not run.ever_attached and now - run.ready_at >= session["attachTimeoutSeconds"]:
                    self._select("attach-timeout")
                    return
                if now - run.ready_at >= session["leaseSeconds"]:
                    self._select("lease-expired")
                    return
            self.intent.event.wait(MARKER_POLL_SECONDS)
        if self.report.state["state"] == "running":
            self.report.transition("stopping", cleanup="in_progress")

    def _await_terminal(self, snapshot):
        if snapshot is None:
            try:
                return self.service.read(self.run.run_id)
            except ExecutionInputError:
                return None
        budget = self.run.session.get("leaseSeconds") or self.run.session.get("wallTimeoutSeconds") or 0
        bound = time.monotonic() + budget + 60 + CLEANUP_SECONDS + 5
        retried = False
        while True:
            try:
                snapshot = self.service.read(self.run.run_id)
            except ExecutionInputError:
                return snapshot
            if snapshot["state"] in TERMINAL_SDK_STATES:
                return snapshot
            _reason, _operation, _selected, stop_deadline = self.intent.snapshot()
            now = time.monotonic()
            if stop_deadline is not None and now >= stop_deadline and not retried and snapshot["state"] == "running":
                retried = True
                self.request_stop(now + CLEANUP_SECONDS)
                continue
            if now >= bound:
                return snapshot
            self.finished.wait(MARKER_POLL_SECONDS * 2)

    def _settle(self, snapshot):
        run = self.run
        intent_reason, operation_id, selected, _deadline = self.intent.snapshot()
        facts = run.facts()
        facts["startupComplete"] = run.startup_complete
        if snapshot is None:
            code = SDK_CODES.get(self.start_refusal, self.start_refusal or "RTL_DEV_INSTALLATION_UNAVAILABLE")
            if not code.startswith("RTL_DEV_"):
                code = dev_code(code)
            if not self.owner.release_run(run, released=True, claimed=False):
                return False
            user = intent_reason in USER_REASONS
            if user and operation_id is not None:
                self.report.state["commandResults"][operation_id] = {"status": "completed",
                                                                     "platformStopOperationId": None}
            reasons = (STOPPED_REASONS[intent_reason],) if user else ("DX_STARTUP_REFUSED", code)
            stop_reason = intent_reason if user else "startup-failed"
            self._finish_evidence(stop_reason, reasons, "released", facts, ready=False)
            run.stop_reason = stop_reason
            with run._lock:
                run.settled = ("released", reasons)
            self.report.state.update(cleanup="complete", evidence="partial", reason=None if user else code,
                                     endedAt=time.time())
            self.report.state["runtimeStatus"]["execution"] = self._execution(
                None, {"stopReason": stop_reason, "reasonCodes": list(reasons), "cleanup": "released"}, facts, {})
            self.report.transition("stopped" if user else "failed")
            self.report.close()
            self.report.save()
            return True
        sdk_state, sdk_cleanup = snapshot.get("state"), snapshot.get("cleanup")
        if sdk_state not in TERMINAL_SDK_STATES:
            sdk_cleanup = "unknown"
        facts["sdkCleanup"] = sdk_cleanup
        stop_reason, reasons, cleanup, studio_state = classify_dev(intent_reason, snapshot.get("failureCode"), facts)
        run.stop_reason = stop_reason
        released = cleanup in ("released", "failed") and sdk_state in ("stopped", "failed") and \
            facts["childState"] in (None, "released") and not facts["witnessFailed"]
        timing = {}
        if selected is not None and run.released_at is not None:
            timing["intentToReleaseNs"] = str(max(0, int((run.released_at - selected) * 1e9)))
        if intent_reason in USER_REASONS and operation_id is not None:
            self.report.state["commandResults"][operation_id] = {
                "status": "completed" if cleanup == "released" else "unknown",
                "platformStopOperationId": snapshot.get("stopOperationId")}
        failure = facts.get("failure")
        record_reason = None
        if stop_reason == "startup-failed":
            record_reason = next((code for code in reasons if code.startswith("RTL_DEV_")), reasons[0])
        elif studio_state == "failed" or reasons:
            record_reason = reasons[0] if reasons else failure
        self.report.state.update(
            cleanup={"released": "complete", "failed": "failed"}.get(cleanup, "unknown"),
            evidence="partial", endedAt=time.time(), platformStatus=_platform_projection(snapshot))
        if record_reason:
            self.report.state["reason"] = record_reason
        self.report.state["runtimeStatus"]["components"] = {
            "firmware": "released" if released else "unknown", "ip": "released" if released else "unknown",
            "cpu": facts["childState"] or "not-started"}
        execution = self._execution(snapshot, {"stopReason": stop_reason, "reasonCodes": list(reasons),
                                               "cleanup": cleanup}, facts, timing)
        execution["evidence"] = self._finish_evidence(stop_reason, reasons, cleanup, facts,
                                                      ready=run.ready_at is not None)
        self.report.state["runtimeStatus"]["execution"] = execution
        with run._lock:
            run.settled = (cleanup, reasons)
        self.owner.release_run(run, released=released, claimed=True)
        self.report.transition(studio_state)
        self.report.close()
        self.report.save()
        return True

    def _finish_evidence(self, stop_reason, reasons, cleanup, facts, *, ready):
        """Open (if needed), stop-observed, retain observation/log/provenance, finalize; never raises."""
        from .evidence import build_provenance

        status = {"sourceId": None, "state": "not-written", "reason": None}
        try:
            if self.writer is None:
                self._open_writer(ready=ready)
            writer = self.writer
            if writer is None:
                status["state"] = "failed"
                return status
            status["sourceId"] = writer.source_id
            writer.stop_observed(stop_reason, self.elapsed_ns())
            observation = self.run.observation.data if (self.run.observation is not None
                                                        and self.run.observation.code is None) else None
            provenance = build_provenance(self, facts, writer)
            writer.retain(observation, provenance, session_log=self.run.session_log)
            status["state"] = writer.finalize(cleanup, reasons)
        except Exception as error:
            if self.writer is not None:
                self.writer.abort(type(error).__name__)
            status.update(state="failed", reason="WRITER_FAULT:" + type(error).__name__)
        return status

    def _execution(self, snapshot, outcome, facts, timing):
        run = self.run
        return {"maestroState": None if snapshot is None else snapshot.get("state"),
                "childState": facts["childState"], "processExitCode": None,
                "exitCodeAvailability": EXIT_CODE_AVAILABILITY, "stopReason": outcome["stopReason"],
                "cleanup": outcome["cleanup"], "reasonCodes": outcome["reasonCodes"],
                "sessionKind": run.kind,
                "generatedScriptDigest": facts["generatedScriptDigest"], "launchDigest": facts["launchDigest"],
                "exitObserved": facts["exitObserved"], "signalledByPublicStop": facts["escalated"],
                "stopMarkerPublished": facts["stopMarkerPublished"], "socketWitnessFailed": facts["witnessFailed"],
                "markerInvalidReason": facts["markerInvalidReason"],
                "ready": None if run.ready is None else run.ready.projection(),
                "observation": None if run.observation is None else run.observation.projection(),
                "attach": run.counters() if run.attach is not None else None,
                "refusedIntents": list(self.intent.refused),
                "rejectedCommands": self.reader.rejected if self.reader is not None else 0,
                "timing": timing or {}, "limitations": list(LIMITATIONS)}
