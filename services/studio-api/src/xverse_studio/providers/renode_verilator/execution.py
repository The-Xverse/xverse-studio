"""Native start/observe/control/cleanup of one `renode.verilator` run (platform 024, STV-T004).

Normative sources: design_draft.md section 7 and contracts/runtime-and-evidence.md ("Installed
descriptor and native authority", "Control delivery through the existing Studio channel", "Closed
child environment (amendment A-001)", "Ready/capture protocol", "Errors and recovery").

Only public SDK APIs are used: `PublicExecutionService` start/read/observe/stop, the public
`FixedProcessInstallation` and the original `OwnedChild` (configure/observe/stop). The process exit
code is unavailable through that public handle: `processExitCode` is always null with
`exitCodeAvailability=unsupported-by-public-handle`. No `_process`, PID, process-group or name
signal is used anywhere, and no Robot, runner, shell or compiler is launched.

One `RenodeRun` is the per-run runtime context the owner's router dispatches to; one `RunDriver`
is the BackendTask body: provider supervisor (signed command.json, polled at most 50 ms apart),
synchronous public start, single owner observation loop, first-wins terminal intent, public stop
and settlement into the existing Studio run report.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import platform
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

from xverse_studio.security.managed_io import (
    SafeIOError,
    atomic_write,
    create_directory,
    make_directory,
    open_write,
    remove_tree,
)
from xverse_studio.storage.core import canonical, digest

from .installation import CONTRACT_REF, PROVIDER_ID, PROVIDER_VERSION, InstallationError, bytes_digest, read_file
from .preparation import freeze_generated_scripts, recheck_generated_scripts

# -- fixed limits (design section 7 / section 9) --------------------------------------------

STARTUP_SECONDS = 10          # one aggregate budget from backend-task entry
WALL_SECONDS = 30             # whole-run public service timer
CLEANUP_SECONDS = 5           # cooperative stop budget from intent selection
COOPERATIVE_EXIT_SECONDS = 1  # stop-marker grace inside the cleanup budget
CONTROL_POLL_SECONDS = 0.05   # owner Event / command.json polling bound
MARKER_POLL_SECONDS = 0.01
STOP_ATTEMPTS = 3             # total public stop attempts on MPX-STATE-VERSION-CONFLICT
DIRECT_OPTIONS = ("--disable-xwt", "--plain", "-P", "-1", "--hide-log", "--hide-analyzers")
READY_LIMIT = 4096
CAPTURE_LIMIT = 16384
STOP_LIMIT = 1024
COMMAND_LIMIT = 8192
KEY_LIMIT = 1024
MEMBER_LIMITS = {"firmware.elf": 1024 * 1024, "libVtop.so": 16 * 1024 * 1024, "capture.py.in": 1024 * 1024,
                 "run.resc.in": 1024 * 1024, "platform.repl": 1024 * 1024, "platform-no-irq.repl": 1024 * 1024}
APPHOST_LIMIT = 256 * 1024 * 1024
EXIT_CODE_AVAILABILITY = "unsupported-by-public-handle"

READY_SCHEMA = "xverse.hardware-ready/1.0"
CAPTURE_SCHEMA = "xverse.hardware-capture/1.0"
STOP_SCHEMA = "xverse.hardware-stop/1.0"
IDENTITY_KEYS = ("runId", "snapshotId", "captureNonce", "planDigest", "inputSemanticDigest", "installationDigest",
                 "firmwareDigest", "modelDigest")
RAW_FIELDS = ("verdictWord", "irqCount", "mailboxResult", "stage", "ipStatus", "ipResult", "pending")
SNAPSHOT_PHASES = (("after-run", 100000000), ("after-settle", 110000000))
CASE_PLATFORMS = {"poll-and-irq": "platform.repl", "irq-disconnected": "platform-no-irq.repl"}
UNIT_DIRECTORIES = {"firmware": "firmware", "ip": "ip", "cpu": "cpu"}
STAGED_MEMBERS = {"firmware": ("firmware.elf", "firmware"), "ip": ("libVtop.so", "model")}

# Closed hardware-result vocabularies (runtime-and-evidence.md "Result model and reducer").
REASON_CODES = ("RTL_READY_MISSING", "RTL_READY_INVALID", "RTL_STARTUP_TIMEOUT", "RTL_CANCELLED", "RTL_WALL_TIMEOUT",
                "RTL_PROCESS_EXITED_UNEXPECTEDLY", "RTL_RESULT_MISSING", "RTL_RESULT_INVALID",
                "RTL_RESULT_IDENTITY_MISMATCH", "RTL_FIRMWARE_FAILED", "RTL_OBSERVATION_MISMATCH", "RTL_CLEANUP_FAILED",
                "RTL_CLEANUP_UNKNOWN", "RTL_SOURCE_CHANGED", "RTL_ARTIFACT_UNAVAILABLE", "RTL_TRACE_PARTIAL",
                "RTL_TRACE_UNAVAILABLE", "RTL_INSTALLATION_CHANGED", "RTL_RUN_ROOT_FULL")
STOP_REASONS = ("completed", "user-stop", "user-cancel", "startup-timeout", "wall-timeout", "unexpected-exit",
                "result-missing", "result-invalid", "ownership-unknown")
USER_REASONS = ("user-stop", "user-cancel")
# Internal selection when public cleanup starts without an owner intent (SDK timer or failed start).
SDK_CLEANUP = "sdk-cleanup"
TERMINAL_SDK_STATES = ("stopped", "failed", "unknown")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_NONCE = re.compile(r"[0-9a-f]{32}")
_SIGNATURE = re.compile(r"[0-9a-f]{64}")
_PATH_TOKEN = re.compile(r"/[A-Za-z0-9_./-]+")
_VALUE_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
# -- M2 bounded VCD trace (runtime-and-evidence.md "M2 native trace configuration and closure") ----------
TRACE_LIMIT = 8 * 1024 * 1024
TRACE_STATUS_LIMIT = 4096
TRACE_MAX_CYCLES = 110000
TRACE_SCHEMA = "xverse.hardware-trace/1.0"
TRACE_SIGNAL_SET = "reference-public-v1"
TRACE_FILE = "trace.vcd"
TRACE_STATUS_FILE = "trace-status.json"
TRACE_STATUS_KEYS = ("schemaVersion", "runId", "captureNonce", "signalSet", "status", "reason", "sizeBytes",
                     "lastCycle", "lastObservedCycle", "clockDomain", "origin", "includesReset", "tickMeaning",
                     "vcdTimescale")
TRACE_NATIVE_REASONS = ("byte-cap", "cycle-cap", "io-error", "missing-signals", "close-incomplete")
TRACE_SIGNALS = ("clk", "rst", "paddr", "psel", "penable", "pwrite", "pwdata", "prdata", "pready", "pslverr", "irq",
                 "operand_a", "operand_b", "operation_result", "result", "remaining", "done", "pending", "irq_enable",
                 "busy")
TRACE_HEADER_LIMIT = 64 * 1024
_TRACE_DECIMAL = re.compile(r"0|[1-9][0-9]{0,19}")
LIMITATIONS = (
    "The public OwnedChild exposes no exit code; processExitCode is null and exit cause/timing is unobserved.",
    "Control receipt time is the provider's verified command.json receipt, not HTTP acceptance.",
    "Hardware evidence is a separate provider Argus source with its own integrity; see the typed hardware result.",
)


class RunFailure(ExecutionInputError):
    """A closed RTL contract code plus a stable, path-free reason token."""

    def __init__(self, code, reason=""):
        super().__init__(code, (reason,) if reason else ())
        self.reason = reason


def _fail(code, reason=""):
    raise RunFailure(code, reason)


# -- closed child environment (amendment A-001, accepted) ---------------------------------------
#
# contracts/runtime-and-evidence.md "Closed child environment (amendment A-001)", Studio paragraph:
# the child receives a complete replacement environment; nothing is inherited.

CHILD_ENV = "child-env"
CHILD_ENV_SUBDIRECTORIES = ("home", "tmp")
CHILD_ENV_MODE = 0o700
TRACE_MODES = ("none", "vcd")
CHILD_ENV_CONSTANTS = {"DOTNET_EnableDiagnostics": "0"}


def closed_child_environment(child_env, trace_mode, run_id, nonce):
    """The exact table's dict for one run: four entries in mode `none`, six in mode `vcd`.

    Pure: `HOME`/`TMPDIR` are the absolute `<child-env>/home` and `<child-env>/tmp`; mode `vcd` adds
    the run's `captureNonce` and `runId`. Any other input is refused (`ValueError`).
    """
    child_env = Path(child_env)
    if not child_env.is_absolute() or _PATH_TOKEN.fullmatch(str(child_env)) is None or trace_mode not in TRACE_MODES:
        raise ValueError("CHILD_ENV_INPUT")
    environment = {**CHILD_ENV_CONSTANTS, "HOME": str(child_env / "home"), "TMPDIR": str(child_env / "tmp"),
                   "XVERSE_TRACE_MODE": trace_mode}
    if trace_mode == "vcd":
        if (type(run_id) is not str or _ID.fullmatch(run_id) is None
                or type(nonce) is not str or _NONCE.fullmatch(nonce) is None):
            raise ValueError("CHILD_ENV_TRACE_IDENTITY")
        environment.update(XVERSE_TRACE_NONCE=nonce, XVERSE_TRACE_RUN_ID=run_id)
    elif run_id is not None or nonce is not None:
        raise ValueError("CHILD_ENV_TRACE_IDENTITY")  # absent in mode none
    return dict(sorted(environment.items()))


def create_child_env_directory(cpu_anchor, cpu_directory):
    """cpu-prepare: create `<CPU staging>/child-env`, `home` and `tmp` with mode 0700.

    Uses Studio's anchored managed I/O beneath the retained CPU staging descriptor: each directory is
    created exclusively (an existing path refuses) and fixed to mode 0700. Any failure is
    `RunFailure(RTL_ARTIFACT_UNAVAILABLE)`. Returns the absolute `child-env` path.
    """
    child_env = Path(cpu_directory) / CHILD_ENV
    try:
        make_directory(cpu_anchor, child_env, exclusive=True)
        for name in CHILD_ENV_SUBDIRECTORIES:
            make_directory(cpu_anchor, child_env / name, exclusive=True)
    except (SafeIOError, OSError):
        _fail("RTL_ARTIFACT_UNAVAILABLE", "CHILD_ENV_CREATE_FAILED")
    verify_child_env_directory(child_env)
    return child_env


def _owned_private_directory(info):
    return (stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid()
            and stat.S_IMODE(info.st_mode) == CHILD_ENV_MODE)


def verify_child_env_directory(child_env):
    """cpu-start, immediately before launch: re-check the `<child-env>` directory rules.

    `child-env` is a real directory (no symlink) owned by the current user with mode 0700 whose only
    entries are the real, owned, mode-0700, empty directories `home` and `tmp`. Read through no-follow
    descriptors; any deviation or read failure is `RunFailure(RTL_ARTIFACT_UNAVAILABLE)`.
    """
    directory = None
    try:
        directory = os.open(child_env, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        if not _owned_private_directory(os.fstat(directory)) or not _owned_private_directory(
                os.lstat(child_env)) or sorted(os.listdir(directory)) != list(CHILD_ENV_SUBDIRECTORIES):
            raise ValueError("CHILD_ENV_SHAPE")
        for name in CHILD_ENV_SUBDIRECTORIES:
            if not _owned_private_directory(os.stat(name, dir_fd=directory, follow_symlinks=False)):
                raise ValueError("CHILD_ENV_SUBDIRECTORY")
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=directory)
            try:
                if not _owned_private_directory(os.fstat(child)) or os.listdir(child):
                    raise ValueError("CHILD_ENV_SUBDIRECTORY")
            finally:
                os.close(child)
    except (OSError, ValueError):
        _fail("RTL_ARTIFACT_UNAVAILABLE", "CHILD_ENV_PRECONDITION")
    finally:
        if directory is not None:
            os.close(directory)


def apphost(enrollment):
    """The enrolled direct Renode apphost; the only executable this provider ever launches."""
    return Path(enrollment.renode_apphost)


def direct_arguments(run_resc):
    """Fixed command shape: the six fixed options and the absolute backend-owned run.resc."""
    run_resc = str(run_resc)
    if _PATH_TOKEN.fullmatch(run_resc) is None:
        _fail("RTL_INSTALLATION_UNAVAILABLE", "STAGING_PATH_GRAMMAR")
    return (*DIRECT_OPTIONS, run_resc)


# -- pure protocol helpers -------------------------------------------------------------------

def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject_constant(_text):
    raise ValueError("nonfinite")


def strict_object(data, limit):
    """Bounded strict UTF-8 JSON object: no BOM, duplicate keys, floats or nonfinite numbers."""
    if type(data) is not bytes or not 1 <= len(data) <= limit or data.startswith(b"\xef\xbb\xbf"):
        raise ValueError("size")
    value = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_reject_constant,
                       parse_float=_reject_constant)
    if type(value) is not dict:
        raise ValueError("object")
    return value


def _u32(value):
    return type(value) is int and 0 <= value <= 0xFFFFFFFF


def render_template(template, values):
    """Substitute exactly the declared %%TOKEN%% set with grammar-checked typed values."""
    text = template.decode("ascii")
    found = set(re.findall(r"%%([A-Z_]+)%%", text))
    if found != set(values):
        _fail("RTL_INSTALLATION_CHANGED", "TEMPLATE_TOKENS")
    for name, value in values.items():
        if name.endswith(("_PATH", "_DIRECTORY")):
            valid = (type(value) is str and _PATH_TOKEN.fullmatch(value) is not None
                     and not {"", ".", ".."} & set(value[1:].split("/")))
        else:
            valid = type(value) is str and _VALUE_TOKEN.fullmatch(value) is not None
        if not valid:
            _fail("RTL_INSTALLATION_UNAVAILABLE", "SCRIPT_VALUE_GRAMMAR")
        text = text.replace("%%" + name + "%%", value)
    return text.encode("ascii")


def expected_ready(identity):
    return {"schemaVersion": READY_SCHEMA, **{key: identity[key] for key in IDENTITY_KEYS}}


def stop_marker(identity):
    """Exact bytes the fixed script compares: canonical sorted compact JSON, no newline."""
    return canonical({"schemaVersion": STOP_SCHEMA, "runId": identity["runId"],
                      "captureNonce": identity["captureNonce"]}).encode("ascii")


def validate_ready(data, identity):
    """Ready marker: closed fields, else RTL_READY_INVALID; other identity, RTL_RESULT_IDENTITY_MISMATCH."""
    try:
        value = strict_object(data, READY_LIMIT)
    except (ValueError, UnicodeError):
        _fail("RTL_READY_INVALID", "READY_MALFORMED")
    if (set(value) != {"schemaVersion", *IDENTITY_KEYS} or value["schemaVersion"] != READY_SCHEMA
            or any(type(value[key]) is not str for key in IDENTITY_KEYS)):
        _fail("RTL_READY_INVALID", "READY_FIELDS")
    if value != expected_ready(identity):
        _fail("RTL_RESULT_IDENTITY_MISMATCH", "READY_IDENTITY")
    return value


def parse_capture(data):
    """Closed capture.schema.json structure; no oracle decision (that is the result reducer's)."""
    try:
        value = strict_object(data, CAPTURE_LIMIT)
    except (ValueError, UnicodeError):
        _fail("RTL_RESULT_INVALID", "CAPTURE_MALFORMED")
    keys = {"schemaVersion", *IDENTITY_KEYS, "contractRef", "caseId", "snapshots"}
    if (set(value) != keys or value["schemaVersion"] != CAPTURE_SCHEMA or value["contractRef"] != CONTRACT_REF
            or value["caseId"] not in CASE_PLATFORMS):
        _fail("RTL_RESULT_INVALID", "CAPTURE_FIELDS")
    for key in ("runId", "snapshotId"):
        if type(value[key]) is not str or _ID.fullmatch(value[key]) is None:
            _fail("RTL_RESULT_INVALID", "CAPTURE_IDENTIFIER")
    if type(value["captureNonce"]) is not str or _NONCE.fullmatch(value["captureNonce"]) is None:
        _fail("RTL_RESULT_INVALID", "CAPTURE_NONCE")
    for key in ("planDigest", "inputSemanticDigest", "installationDigest", "firmwareDigest", "modelDigest"):
        if type(value[key]) is not str or _DIGEST.fullmatch(value[key]) is None:
            _fail("RTL_RESULT_INVALID", "CAPTURE_DIGEST")
    snapshots = value["snapshots"]
    if type(snapshots) is not list or len(snapshots) != 2:
        _fail("RTL_RESULT_INVALID", "CAPTURE_SNAPSHOTS")
    for snapshot, (phase, requested) in zip(snapshots, SNAPSHOT_PHASES):
        if (type(snapshot) is not dict or set(snapshot) != {"phase", "requestedVirtualTimeNs", "raw"}
                or snapshot["phase"] != phase or type(snapshot["requestedVirtualTimeNs"]) is not int
                or snapshot["requestedVirtualTimeNs"] != requested):
            _fail("RTL_RESULT_INVALID", "CAPTURE_SNAPSHOT_ORDER")
        raw = snapshot["raw"]
        if type(raw) is not dict or set(raw) != set(RAW_FIELDS) or not all(_u32(raw[name]) for name in RAW_FIELDS):
            _fail("RTL_RESULT_INVALID", "CAPTURE_RAW_WORD")
    return value


def validate_capture(data, identity, case_id):
    value = parse_capture(data)
    if ({key: value[key] for key in IDENTITY_KEYS} != {key: identity[key] for key in IDENTITY_KEYS}
            or value["caseId"] != case_id):
        _fail("RTL_RESULT_IDENTITY_MISMATCH", "CAPTURE_IDENTITY")
    return value


def parse_trace_status(data):
    """Closed native `trace-status.json` (identity not yet compared); raises ValueError with a stable token.

    Mirrors the platform harness re-check: exact fields/constants, status/reason agreement, measured
    decimal-string cycles and the native `1ns` VCD timescale. It is never a firmware verdict.
    """
    try:
        value = strict_object(data, TRACE_STATUS_LIMIT)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError("TRACE_STATUS_MALFORMED") from None
    if set(value) != set(TRACE_STATUS_KEYS):
        raise ValueError("TRACE_STATUS_FIELDS")
    if (value["schemaVersion"] != TRACE_SCHEMA or value["signalSet"] != TRACE_SIGNAL_SET
            or value["clockDomain"] != "rtl-reference-rising-edges" or value["origin"] != "before-first-reset-tick"
            or value["includesReset"] is not True or value["tickMeaning"] != "completed-rising-edge"):
        raise ValueError("TRACE_STATUS_CONSTANTS")
    if (type(value["runId"]) is not str or _ID.fullmatch(value["runId"]) is None
            or type(value["captureNonce"]) is not str or _NONCE.fullmatch(value["captureNonce"]) is None):
        raise ValueError("TRACE_STATUS_IDENTITY")
    status, reason = value["status"], value["reason"]
    if status not in ("complete", "partial", "unavailable") or (
            reason is not None and reason not in TRACE_NATIVE_REASONS):
        raise ValueError("TRACE_STATUS_VALUE")
    if type(value["sizeBytes"]) is not int or not 0 <= value["sizeBytes"] <= TRACE_LIMIT:
        raise ValueError("TRACE_STATUS_SIZE")
    for key in ("lastCycle", "lastObservedCycle"):
        if value[key] is not None and (type(value[key]) is not str or _TRACE_DECIMAL.fullmatch(value[key]) is None):
            raise ValueError("TRACE_STATUS_CYCLE")
    if value["vcdTimescale"] not in (None, "1ns"):
        raise ValueError("TRACE_STATUS_TIMESCALE")
    if (status == "complete") != (reason is None):
        raise ValueError("TRACE_STATUS_REASON")
    if status == "partial" and reason not in ("byte-cap", "cycle-cap", "io-error"):
        raise ValueError("TRACE_STATUS_REASON")
    if status != "unavailable":
        if (value["lastCycle"] is None or value["lastObservedCycle"] is None
                or int(value["lastCycle"]) > int(value["lastObservedCycle"])
                or int(value["lastCycle"]) > TRACE_MAX_CYCLES or value["vcdTimescale"] != "1ns"
                or value["sizeBytes"] < 1):
            raise ValueError("TRACE_STATUS_COVERAGE")
        if status == "complete" and value["lastCycle"] != value["lastObservedCycle"]:
            raise ValueError("TRACE_STATUS_COVERAGE")
    return value


def check_vcd_header(data):
    """Bounded identity check of a retained waveform: ASCII VCD header, `1ns` and the 20 public leaves.

    Raises ValueError. It never interprets samples or executes anything; it rejects spoofed types.
    """
    if type(data) is not bytes or not 1 <= len(data) <= TRACE_LIMIT:
        raise ValueError("TRACE_SIZE")
    head = data[:TRACE_HEADER_LIMIT]
    marker = b"$enddefinitions $end"
    if marker not in head:
        raise ValueError("TRACE_HEADER")
    try:
        text = head.split(marker, 1)[0].decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("TRACE_HEADER") from None
    if not text.lstrip().startswith("$") or any(ord(c) < 9 or 13 < ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValueError("TRACE_HEADER")
    timescale, leaves = None, set()
    for line in text.splitlines():
        fields = line.split()
        if fields[:1] == ["$timescale"] and len(fields) == 3 and fields[2] == "$end":
            timescale = fields[1]
        elif fields[:1] == ["$var"] and len(fields) >= 6:
            leaves.add(fields[4])
    if timescale != "1ns" or not set(TRACE_SIGNALS) <= leaves:
        raise ValueError("TRACE_HEADER")
    return True


@dataclass
class TraceFact:
    """Original retained trace bytes after release, or why none are admissible; never a path."""

    status: dict | None = None        # parsed, identity-checked native status
    status_data: bytes = b""
    trace_data: bytes = b""
    code: str | None = None           # None when verified, else missing-status | integrity-invalid
    detail: str | None = None

    def projection(self):
        return {"mode": "vcd", "verification": "verified" if self.code is None else self.code,
                "detail": self.detail,
                "status": None if self.status is None else self.status["status"],
                "reason": None if self.status is None else self.status["reason"],
                "statusDigest": bytes_digest(self.status_data) if self.status_data else None,
                "statusSizeBytes": len(self.status_data),
                "traceDigest": bytes_digest(self.trace_data) if self.trace_data else None,
                "traceSizeBytes": len(self.trace_data)}


class ControlReader:
    """The existing signed Studio `command.json` channel, verified by this provider.

    Admits only `{operationId, kind, signature}` with kind stop/cancel, a regular non-symlink file of
    at most 8192 bytes read without change, and HMAC-SHA256(owner.key, canonical(unsigned)).
    """

    def __init__(self, run_root, secret):
        self.path = Path(run_root) / "command.json"
        self._secret = secret
        self.rejected = 0

    def read(self):
        try:
            descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        except FileNotFoundError:
            return None
        except OSError:
            self.rejected += 1
            return None
        try:
            before = os.fstat(descriptor)
            if not stat.S_ISREG(before.st_mode) or before.st_size > COMMAND_LIMIT:
                raise ValueError("shape")
            chunks, size = [], 0
            while True:
                chunk = os.read(descriptor, COMMAND_LIMIT + 1 - size)
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
                if size > COMMAND_LIMIT:
                    raise ValueError("limit")
            after = os.fstat(descriptor)
            current = os.stat(self.path, follow_symlinks=False)
            identity = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            if identity != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) or identity != (
                    current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns) or size != before.st_size:
                raise ValueError("changed")
            value = strict_object(b"".join(chunks), COMMAND_LIMIT)
            if (set(value) != {"operationId", "kind", "signature"} or value["kind"] not in ("stop", "cancel")
                    or type(value["operationId"]) is not str or _ID.fullmatch(value["operationId"]) is None
                    or type(value["signature"]) is not str or _SIGNATURE.fullmatch(value["signature"]) is None):
                raise ValueError("fields")
            unsigned = {"operationId": value["operationId"], "kind": value["kind"]}
            expected = hmac.new(self._secret, canonical(unsigned).encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, value["signature"]):
                raise ValueError("signature")
            return unsigned
        except (OSError, ValueError, UnicodeError, RecursionError):
            self.rejected += 1
            return None
        finally:
            os.close(descriptor)


class TerminalIntent:
    """First-wins owner terminal intent, selected under one short lock.

    The selection instant is the deadline origin; an identical later selection never renews it and
    a different later reason never replaces it. Setting the Event in the same critical section lets
    every provider callback observe cancellation within one polling interval.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self.event = threading.Event()
        self.reason = None
        self.operation_id = None
        self.selected = None
        self.stop_deadline = None
        self.refused = []

    def select(self, reason, *, operation_id=None, deadline=True, quiet=False):
        with self._lock:
            if self.reason is not None:
                if not quiet and len(self.refused) < 16:
                    self.refused.append(reason)
                return False
            self.reason, self.operation_id = reason, operation_id
            self.selected = time.monotonic()
            self.stop_deadline = self.selected + CLEANUP_SECONDS if deadline else None
            self.event.set()
            return True

    def snapshot(self):
        with self._lock:
            return self.reason, self.operation_id, self.selected, self.stop_deadline


# -- per-run runtime context ------------------------------------------------------------------

@dataclass
class MarkerFact:
    """Original bounded marker bytes plus their verification outcome; never a path."""

    data: bytes
    code: str | None  # None when verified

    @property
    def digest(self):
        return bytes_digest(self.data)

    def projection(self):
        return {"byteDigest": self.digest, "sizeBytes": len(self.data),
                "status": "verified" if self.code is None else "invalid", "code": self.code}


class RenodeRun:
    """RuntimeProvider callbacks of one admitted run; the owner router dispatches by run ID.

    Holds the only signalling authority for this run: the original `OwnedChild` returned by the
    public `FixedProcessInstallation.launch`. Unit staging directories are created exclusively
    under the provider-owned runtime root and removed only after the child is released.
    """

    def __init__(self, *, provider, admission, staging_root, runtime_root, intent, child_registry=None,
                 quarantine=None):
        self.provider = provider
        # STV-T009: owner callback binding the original handle to this run; a reused handle is refused.
        self.child_registry = child_registry
        self._launch_attempted = False
        self.handle_refused = False  # a launched handle the owner refused: never released by this run
        self.quarantine = quarantine  # owner callback retaining a refused handle unsignalled (T9R2-02)
        self.enrollment = provider.enrollment
        self.admission = admission
        self.preparation = admission.preparation
        self.run_id = admission.run_id
        self.runtime_root = Path(runtime_root)
        self.run_directory = Path(staging_root) / admission.run_id
        self.intent = intent
        self.startup_deadline = None
        configuration = admission.configuration["effectiveConfiguration"]
        self.case_id = configuration["profile"]["caseId"]
        bindings = {item["id"]: item for item in configuration["artifactBindings"]}
        snapshot = self.preparation.prepared.submission
        self.identity = {"runId": admission.run_id, "snapshotId": admission.snapshot_id,
                         "captureNonce": secrets.token_hex(16), "planDigest": snapshot.expected_plan_digest,
                         "inputSemanticDigest": snapshot.expected_input_semantic_digest,
                         "installationDigest": admission.installation_digest,
                         "firmwareDigest": bindings["firmware"]["sha256"], "modelDigest": bindings["model"]["sha256"]}
        self._lock = threading.Lock()
        self._run_directory_identity = None
        self._directories = {}
        self.staged = {}
        self.scripts = None
        self.launch_binding = None
        self.child_env = None
        self.child = None
        self.child_state = None
        self.ready = None
        self.capture = None
        self.trace = None
        self.trace_mode = configuration["profile"]["trace"]["format"]
        self.cleanup_outcomes = {}
        self.failure = None
        self.exit_observed = None
        self.escalated = None
        self.released_at = None
        self.stop_published = False
        self._ready_units = set()

    # -- shared checks ------------------------------------------------------------------

    def installation_digest(self):
        try:
            self.enrollment.check_trust_record()
        except InstallationError:
            self._record_failure("RTL_INSTALLATION_CHANGED")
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
            _fail("RTL_CANCELLED", "OWNER_INTENT_SELECTED")
        if time.monotonic() >= self._limit(context):
            _fail("RTL_STARTUP_TIMEOUT", "AGGREGATE_STARTUP_DEADLINE")

    def startup_check(self):
        """Deadline/intent callback for bounded work before any phase context exists (pre-start recheck)."""
        if self.intent.event.is_set():
            _fail("RTL_CANCELLED", "OWNER_INTENT_SELECTED")
        if self.startup_deadline is not None and time.monotonic() >= self.startup_deadline:
            _fail("RTL_STARTUP_TIMEOUT", "AGGREGATE_STARTUP_DEADLINE")

    def _chunk_check(self, context):
        return lambda: self._check(context)

    def validate_runtime(self, configuration, prepared):
        if (prepared != self.preparation.prepared or len(prepared.providers) != 1
                or prepared.providers[0].configuration != configuration):
            _fail("RTL_SOURCE_CHANGED", "PREPARATION_CHANGED")
        if platform.system() != "Linux" or platform.machine() != "x86_64":
            _fail("RTL_INSTALLATION_UNAVAILABLE", "LINUX_X86_64_REQUIRED")

    # -- staging --------------------------------------------------------------------------

    def _ensure_run_directory(self):
        with self._lock:
            if self._run_directory_identity is not None:
                return
            try:
                make_directory(self.runtime_root, self.run_directory, exclusive=True)
                info = os.stat(self.run_directory, follow_symlinks=False)
            except (SafeIOError, OSError):
                _fail("RTL_SOURCE_CHANGED", "STAGING_UNAVAILABLE_OR_STALE")
            self._run_directory_identity = (info.st_dev, info.st_ino)

    def _unit_directory(self, unit):
        self._ensure_run_directory()
        path = self.run_directory / UNIT_DIRECTORIES[unit]
        if _PATH_TOKEN.fullmatch(str(path)) is None:
            _fail("RTL_INSTALLATION_UNAVAILABLE", "STAGING_PATH_GRAMMAR")
        return path

    def _read_enrolled(self, name, context, expected=None):
        """Original enrolled member bytes through no-follow bounded reads, checked against pins."""
        pins = self.enrollment.member_pins
        try:
            data, size, value = read_file(Path(self.enrollment.staged_directory) / name, MEMBER_LIMITS[name],
                                          "STAGED_MEMBER", deadline=self._chunk_check(context))
        except InstallationError:
            _fail("RTL_ARTIFACT_UNAVAILABLE", "ENROLLED_MEMBER_UNREADABLE")
        if (name not in pins or pins[name] != {"sizeBytes": size, "sha256": value}
                or expected is not None and value != expected):
            _fail("RTL_INSTALLATION_CHANGED", "ENROLLED_MEMBER_CHANGED")
        return data

    def _write_new(self, anchor, path, data):
        try:
            with open_write(anchor, path) as stream:
                if stream.write(data) != len(data):
                    raise SafeIOError("WRITE_FAILED")
        except (SafeIOError, OSError):
            _fail("RTL_ARTIFACT_UNAVAILABLE", "STAGING_WRITE_FAILED")

    def _verify_staged(self, path, expected, limit, context):
        try:
            _data, _size, value = read_file(path, limit, "STAGED_BINDING", keep=False,
                                            deadline=self._chunk_check(context))
        except InstallationError:
            _fail("RTL_SOURCE_CHANGED", "STAGED_BINDING_UNREADABLE")
        if value != expected:
            _fail("RTL_SOURCE_CHANGED", "STAGED_BINDING_CHANGED")

    def _stage_unit(self, unit, context):
        name, binding = STAGED_MEMBERS[unit]
        expected = self.identity[binding + "Digest"]
        data = self._read_enrolled(name, context, expected)
        directory = self._unit_directory(unit)
        try:
            with create_directory(self.runtime_root, directory) as anchor:
                info = os.fstat(anchor.descriptor)
                with self._lock:
                    self._directories[unit] = (info.st_dev, info.st_ino)
                self._write_new(anchor, directory / name, data)
        except SafeIOError:
            _fail("RTL_SOURCE_CHANGED", "STAGING_UNAVAILABLE_OR_STALE")
        self._check(context)
        self._verify_staged(directory / name, expected, MEMBER_LIMITS[name], context)
        self.staged[unit] = directory / name
        return PhaseReceipt("prepared", (unit + "-staging",), observation_bytes=canonical(
            {"artifact": binding, "sha256": expected}).encode())

    def _activate_unit(self, unit, context):
        name, binding = STAGED_MEMBERS[unit]
        expected = self.identity[binding + "Digest"]
        if unit not in self.staged:
            _fail("RTL_SOURCE_CHANGED", "STAGED_BINDING_MISSING")
        self._verify_staged(self.staged[unit], expected, MEMBER_LIMITS[name], context)
        return PhaseReceipt("started", (unit + "-binding",), observation_bytes=canonical(
            {"artifact": binding, "sha256": expected}).encode())

    def _prepare_cpu(self, context):
        if set(self.staged) != {"firmware", "ip"}:
            _fail("RTL_SOURCE_CHANGED", "STAGED_BINDING_MISSING")
        platform_name = CASE_PLATFORMS[self.case_id]
        templates = {name: self._read_enrolled(name, context) for name in ("capture.py.in", "run.resc.in")}
        pins = {pin["path"]: pin for pin in self.enrollment.fixed_templates}
        for name in ("capture.py.in", "run.resc.in", platform_name):
            if name not in pins:
                _fail("RTL_INSTALLATION_CHANGED", "TEMPLATE_PIN_MISSING")
        platform_bytes = self._read_enrolled(platform_name, context, pins[platform_name]["sha256"])
        for name, data in templates.items():
            if bytes_digest(data) != pins[name]["sha256"]:
                _fail("RTL_INSTALLATION_CHANGED", "TEMPLATE_CHANGED")
        directory = self._unit_directory("cpu")
        trace_mode = self.admission.configuration["effectiveConfiguration"]["profile"]["trace"]["format"]
        capture_bytes = render_template(templates["capture.py.in"], {
            "OUTPUT_DIRECTORY": str(directory), "CASE_ID": self.case_id, "RUN_ID": self.identity["runId"],
            "SNAPSHOT_ID": self.identity["snapshotId"], "CAPTURE_NONCE": self.identity["captureNonce"],
            "PLAN_DIGEST": self.identity["planDigest"], "INPUT_SEMANTIC_DIGEST": self.identity["inputSemanticDigest"],
            "INSTALLATION_DIGEST": self.identity["installationDigest"],
            "FIRMWARE_DIGEST": self.identity["firmwareDigest"], "MODEL_DIGEST": self.identity["modelDigest"]})
        run_bytes = render_template(templates["run.resc.in"], {
            "PLATFORM_PATH": str(directory / platform_name), "MODEL_PATH": str(self.staged["ip"]),
            "FIRMWARE_PATH": str(self.staged["firmware"]), "CAPTURE_SCRIPT_PATH": str(directory / "capture.py")})
        arguments = direct_arguments(directory / "run.resc")
        try:
            with create_directory(self.runtime_root, directory) as anchor:
                info = os.fstat(anchor.descriptor)
                with self._lock:
                    self._directories["cpu"] = (info.st_dev, info.st_ino)
                self._write_new(anchor, directory / platform_name, platform_bytes)
                self._write_new(anchor, directory / "capture.py", capture_bytes)
                self._write_new(anchor, directory / "run.resc", run_bytes)
                # Child-env failures map to RTL_ARTIFACT_UNAVAILABLE here, ahead of the staging mapping.
                try:
                    child_env = create_child_env_directory(anchor, directory)
                    if trace_mode == "vcd":
                        environment = closed_child_environment(child_env, trace_mode, self.identity["runId"],
                                                               self.identity["captureNonce"])
                    else:
                        environment = closed_child_environment(child_env, trace_mode, None, None)
                except RunFailure:
                    raise
                except (SafeIOError, OSError, ValueError):
                    _fail("RTL_ARTIFACT_UNAVAILABLE", "CHILD_ENV_UNAVAILABLE")
        except SafeIOError:
            _fail("RTL_SOURCE_CHANGED", "STAGING_UNAVAILABLE_OR_STALE")
        self._check(context)
        # Generated-script identity: freeze both original rendered files at the end of cpu-prepare.
        self.scripts = freeze_generated_scripts(directory)
        executable = apphost(self.enrollment)
        trusted = self._trusted_apphost_digest()
        launch = FixedProcessInstallation(
            executable, arguments, directory, tuple(sorted(dict(environment).items())),
            (InstallationFile(executable, trusted),
             InstallationFile(directory / "run.resc", bytes_digest(run_bytes)),
             InstallationFile(directory / "capture.py", bytes_digest(capture_bytes)),
             InstallationFile(directory / platform_name, bytes_digest(platform_bytes)),
             InstallationFile(self.staged["firmware"], self.identity["firmwareDigest"]),
             InstallationFile(self.staged["ip"], self.identity["modelDigest"])))
        self.launch_binding = launch
        self.child_env = child_env
        return PhaseReceipt("prepared", ("cpu-staging",), observation_bytes=canonical(
            {"generatedScriptDigest": self.scripts.digest, "launchDigest": launch.installation_digest,
             "caseId": self.case_id}).encode())

    def _trusted_apphost_digest(self):
        """The apphost pin from the independently selected trust record, never a fresh measurement."""
        from .enrollment import parse_trust

        try:
            trust = parse_trust(self.enrollment.check_trust_record())
        except InstallationError:
            _fail("RTL_INSTALLATION_CHANGED", "TRUST_RECORD_CHANGED")
        [entry] = [item for item in trust["renode"]["files"] if item["path"] == "renode"] or [None]
        if entry is None:
            _fail("RTL_INSTALLATION_CHANGED", "APPHOST_PIN_MISSING")
        return entry["sha256"]

    def _start_cpu(self, context):
        if self.launch_binding is None or self.scripts is None:
            _fail("RTL_SOURCE_CHANGED", "LAUNCH_BINDING_MISSING")
        directory = self.run_directory / UNIT_DIRECTORIES["cpu"]
        recheck_generated_scripts(directory, self.scripts)
        # Fresh private staging: any marker present before launch is foreign, never trusted.
        for name in ("ready.json", "capture.json", "stop.json", "ready.json.tmp", "capture.json.tmp"):
            if os.path.lexists(directory / name):
                _fail("RTL_SOURCE_CHANGED", "STALE_MARKER")
        self._check(context)
        # STV-T009: one context acquires at most one original child; never relaunch or adopt a handle.
        with self._lock:
            if self._launch_attempted or self.child is not None:
                _fail("RTL_SOURCE_CHANGED", "CHILD_ALREADY_ACQUIRED")
            self._launch_attempted = True
        # A-001: re-check the child-env directory rules immediately before launch; no child on failure.
        verify_child_env_directory(self.child_env)
        try:
            child = self.launch_binding.launch()
        except ProcessOwnershipError as error:
            # Retain even an unadmitted child: cleanup still holds its original handle.
            with self._lock:
                self.child = error.child
            _fail("RTL_INSTALLATION_UNAVAILABLE", "PROCESS_OWNERSHIP_UNAVAILABLE")
        except ExecutionInputError as error:
            _fail("RTL_SOURCE_CHANGED" if error.code == "MPX-INSTALLATION-CHANGED" else "RTL_INSTALLATION_UNAVAILABLE",
                  "LAUNCH_REFUSED")
        except OSError:
            _fail("RTL_INSTALLATION_UNAVAILABLE", "LAUNCH_FAILED")
        if self.child_registry is not None:
            # STV-T009 (reviews T9-02, T9R2-01, T10-03/04): fail closed until the registration succeeds. A
            # refused handle may be another run's original child: this run never retains, signals, stops or
            # releases it. Ownership stays unknown, the owner is fenced and the handle is quarantined
            # unsignalled with the registry's own reason; only a registration fault's handle (this run's
            # own new child) may later be closed by host maintenance after an observed exit.
            with self._lock:
                self.handle_refused = True
                self.child_state = "unknown"
            try:
                self.child_registry(self.run_id, child)
            except Exception as error:
                reason = getattr(error, "reason", None) if isinstance(error, ExecutionInputError) else None
                if reason not in ("CHILD_HANDLE_REUSED", "CHILD_ALREADY_BOUND"):
                    reason = "CHILD_REGISTRATION_FAILED"
                if self.quarantine is not None:
                    try:
                        self.quarantine(self.run_id, child, reason)
                    except Exception:
                        pass  # the run still settles ownership-unknown and fenced
                _fail("RTL_SOURCE_CHANGED", reason)
            with self._lock:
                self.handle_refused = False
                self.child_state = None
        with self._lock:
            self.child = child
        # The qualified recipe has an EOF stdin; no frozen configuration is transferred.
        child.configure(b"")
        self.observe_child()
        return PhaseReceipt("started", (child.reference,), observation_bytes=canonical(
            {"launchDigest": self.launch_binding.installation_digest}).encode())

    # -- markers ----------------------------------------------------------------------------

    def _marker(self, name, limit):
        path = self.run_directory / UNIT_DIRECTORIES["cpu"] / name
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
            if self.handle_refused:
                with self._lock:
                    self.child_state = "unknown"
            return "unknown"
        state = child.observe()
        with self._lock:
            self.child_state = state
        return state

    def _require_running(self):
        state = self.observe_child()
        if state == "exited":
            _fail("RTL_PROCESS_EXITED_UNEXPECTEDLY", "EXITED_AFTER_READY")
        if state != "running":
            _fail("RTL_CLEANUP_UNKNOWN", "ORIGINAL_OWNERSHIP_UNKNOWN")

    def _wait_ready(self, context):
        limit = self._limit(context)
        while True:
            self._check(context)
            data = self._marker("ready.json", READY_LIMIT)
            if data is not None:
                break
            state = self.observe_child()
            if state == "unknown":
                _fail("RTL_CLEANUP_UNKNOWN", "ORIGINAL_OWNERSHIP_UNKNOWN")
            if state != "running":
                # Exit without an initialization witness is a startup failure.
                data = self._marker("ready.json", READY_LIMIT)
                if data is None:
                    _fail("RTL_READY_MISSING", "EXITED_BEFORE_READY")
                break
            if time.monotonic() >= limit:
                _fail("RTL_STARTUP_TIMEOUT", "READY_NOT_PUBLISHED")
            self.intent.event.wait(MARKER_POLL_SECONDS)
        if isinstance(data, InstallationError):
            self.ready = MarkerFact(b"", "RTL_READY_INVALID")
            _fail("RTL_READY_INVALID", "READY_UNREADABLE")
        try:
            validate_ready(data, self.identity)
            self.ready = MarkerFact(data, None)
        except RunFailure as error:
            self.ready = MarkerFact(data, error.code)
            raise
        self._require_running()
        self._check(context)
        return PhaseReceipt("ready", (self.child.reference,), "interface", canonical(
            {"readyDigest": self.ready.digest, "witness": "initialization"}).encode())

    def _ready_binding(self, unit, context):
        self._check(context)
        if self.ready is None or self.ready.code is not None:
            _fail("RTL_READY_INVALID", "READY_NOT_VERIFIED")
        value = json.loads(self.ready.data)
        key = "firmwareDigest" if unit == "firmware" else "modelDigest"
        if value[key] != self.identity[key]:
            _fail("RTL_RESULT_IDENTITY_MISMATCH", "READY_BINDING")
        self._require_running()
        with self._lock:
            self._ready_units.add(unit)
        return PhaseReceipt("ready", (unit + "-binding",), "interface", canonical({key: value[key]}).encode())

    def poll_capture(self):
        """Freeze verified original capture bytes once; None while unpublished."""
        if self.capture is not None:
            return self.capture
        data = self._marker("capture.json", CAPTURE_LIMIT)
        if data is None:
            return None
        if isinstance(data, InstallationError):
            fact = MarkerFact(b"", "RTL_RESULT_INVALID")
        else:
            try:
                validate_capture(data, self.identity, self.case_id)
                fact = MarkerFact(data, None)
            except RunFailure as error:
                fact = MarkerFact(data, error.code)
        with self._lock:
            if self.capture is None:
                self.capture = fact
        return self.capture

    # -- public RuntimeProvider callbacks -----------------------------------------------------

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
                _fail("RTL_SOURCE_CHANGED", "PHASE_UNSUPPORTED")
            receipt = handlers[phase.phase_id]()
            self._check(context)  # any acquired child is already retained for cleanup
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
        return self.handle_refused or (self.child is not None and self.child_state != "released")

    def cleanup(self, phase, configuration, context):
        # Public cleanup without a selected owner intent (SDK timer, failed startup) keeps the SDK
        # deadline; it still fences any later user control from claiming this outcome.
        self.intent.select(SDK_CLEANUP, deadline=False, quiet=True)
        _reason, _operation, _selected, stop_deadline = self.intent.snapshot()
        deadline = context.deadline if stop_deadline is None else min(context.deadline, stop_deadline)
        try:
            if phase.phase_id == "cpu-start":
                outcome = self._release_child(deadline)
            elif self._child_uncertain():
                outcome = "unknown"  # never remove inputs a possibly live child still uses
            elif phase.phase_id == "cpu-prepare":
                self._retain_late_markers()
                outcome = self._remove_unit("cpu")
            elif phase.phase_id in ("fw-prepare", "ip-prepare"):
                outcome = self._remove_unit("firmware" if phase.phase_id == "fw-prepare" else "ip")
            else:
                outcome = "released"  # file-binding start phases own no separate resource
        except Exception:
            outcome = "unknown"
        if time.monotonic() > deadline and outcome == "released" and phase.phase_id == "cpu-start":
            outcome = "unknown"
        with self._lock:
            self.cleanup_outcomes[phase.phase_id] = outcome
        return outcome

    def _publish_stop(self):
        directory = self.run_directory / UNIT_DIRECTORIES["cpu"]
        if not os.path.isdir(directory):
            return False
        try:
            # Only this owner writes the marker; atomic replacement publishes complete bytes.
            atomic_write(self.runtime_root, directory / "stop.json", stop_marker(self.identity))
        except (SafeIOError, OSError):
            return False
        return True

    def _release_child(self, deadline):
        child = self.child
        if child is None:
            # A refused (possibly foreign) handle is never signalled: its ownership stays unknown.
            return "unknown" if self.handle_refused else "released"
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
                # Exit observed after the owned marker; its cause and exact instant stay unobserved.
                self.exit_observed = "after-stop-marker"
        self.escalated = state == "running"
        # Release the original handle even when it already exited; SIGTERM only if still running.
        released = child.stop(deadline=deadline)
        with self._lock:
            self.child_state = released if released in ("released", "unknown") else "unknown"
            if released == "released":
                self.released_at = time.monotonic()
        return "released" if released == "released" else "unknown"

    def _retain_late_markers(self):
        if self.ready is None:
            data = self._marker("ready.json", READY_LIMIT)
            if isinstance(data, bytes):
                try:
                    validate_ready(data, self.identity)
                    self.ready = MarkerFact(data, None)
                except RunFailure as error:
                    self.ready = MarkerFact(data, error.code)
        self.poll_capture()
        self._retain_trace()

    def _retain_trace(self):
        """M2: after the original child is released, recheck and freeze the native trace originals.

        Only the final fixed names are read (never `.tmp`), through no-follow bounded reads. Missing
        status (including cancel before close) is `missing-status`; a status/identity/size/header
        disagreement is `integrity-invalid`. Neither changes the lifecycle or the HAL capture.
        """
        if self.trace_mode != "vcd" or self.trace is not None:
            return
        directory = self.run_directory / UNIT_DIRECTORIES["cpu"]
        fact = TraceFact()
        try:
            if not os.path.lexists(directory / TRACE_STATUS_FILE):
                fact.code, fact.detail = "missing-status", "TRACE_STATUS_MISSING"
            else:
                status_data, _size, _value = read_file(directory / TRACE_STATUS_FILE, TRACE_STATUS_LIMIT,
                                                       "TRACE_STATUS")
                value = parse_trace_status(status_data)
                if (value["runId"], value["captureNonce"]) != (self.identity["runId"], self.identity["captureNonce"]):
                    raise ValueError("TRACE_STATUS_IDENTITY")
                fact.status, fact.status_data = value, status_data
                if value["status"] != "unavailable":
                    trace_data, size, _value = read_file(directory / TRACE_FILE, TRACE_LIMIT, "TRACE")
                    if size != value["sizeBytes"]:
                        raise ValueError("TRACE_SIZE_MISMATCH")
                    check_vcd_header(trace_data)
                    fact.trace_data = trace_data
        except (InstallationError, ValueError) as error:
            fact = TraceFact(code="integrity-invalid", detail=str(getattr(error, "reason", None) or error)[:64])
        with self._lock:
            if self.trace is None:
                self.trace = fact

    def _remove_unit(self, unit):
        identity = self._directories.get(unit)
        path = self.run_directory / UNIT_DIRECTORIES[unit]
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
                os.rmdir(self.run_directory)  # succeeds only once every unit directory is gone
            except FileNotFoundError:
                pass
            except OSError:
                pass
        return "released"

    def facts(self):
        with self._lock:
            return {"childState": self.child_state, "cleanup": dict(self.cleanup_outcomes),
                    "traceMode": self.trace_mode,
                    "failure": self.failure, "exitObserved": self.exit_observed,
                    "escalated": self.escalated, "stopMarkerPublished": self.stop_published,
                    "generatedScriptDigest": None if self.scripts is None else self.scripts.digest,
                    "launchDigest": None if self.launch_binding is None else self.launch_binding.installation_digest}


# -- Studio run report (existing state.json / evidence.jsonl grammar) ------------------------

class StudioReport:
    """The existing generic Studio run report written by an installed backend task."""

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


# -- BackendTask body ----------------------------------------------------------------------

def _platform_projection(snapshot):
    if not snapshot:
        return None
    return {key: snapshot.get(key) for key in ("runId", "planDigest", "inputSemanticDigest", "operationId",
                                               "correlationId", "stopOperationId", "state", "stateVersion",
                                               "cleanup", "evidenceWriter", "failureCode")}


_FAILURE_REASONS = {
    "MPX-RUN-DEADLINE": ("RTL_WALL_TIMEOUT", "wall-timeout"),
    "MPX-RUNTIME-EXITED": ("RTL_PROCESS_EXITED_UNEXPECTEDLY", "unexpected-exit"),
    "MPX-RUNTIME-UNKNOWN": ("RTL_CLEANUP_UNKNOWN", "ownership-unknown"),
    "MPX-RUN-LIMIT": ("RTL_RUN_ROOT_FULL", None),
    "MPX-INSTALLATION-MISMATCH": ("RTL_INSTALLATION_CHANGED", None),
    "MPX-PREPARATION-STALE": ("RTL_SOURCE_CHANGED", None),
    "RTL_STARTUP_TIMEOUT": ("RTL_STARTUP_TIMEOUT", "startup-timeout"),
    "RTL_READY_MISSING": ("RTL_READY_MISSING", "unexpected-exit"),
    "RTL_READY_INVALID": ("RTL_READY_INVALID", "result-invalid"),
    "RTL_RESULT_IDENTITY_MISMATCH": ("RTL_RESULT_IDENTITY_MISMATCH", "result-invalid"),
    "RTL_PROCESS_EXITED_UNEXPECTEDLY": ("RTL_PROCESS_EXITED_UNEXPECTEDLY", "unexpected-exit"),
    "RTL_SOURCE_CHANGED": ("RTL_SOURCE_CHANGED", None),
    "RTL_INSTALLATION_CHANGED": ("RTL_INSTALLATION_CHANGED", None),
    "RTL_ARTIFACT_UNAVAILABLE": ("RTL_ARTIFACT_UNAVAILABLE", None),
    "RTL_CLEANUP_UNKNOWN": ("RTL_CLEANUP_UNKNOWN", "ownership-unknown"),
}
# Start-time public refusals before any claim or acquisition, surfaced as the Studio reason.
START_REFUSALS = {"MPX-RUN-LIMIT": "RTL_RUN_ROOT_FULL", "MPX-ACTIVE-RUN-CONFLICT": "RTL_OWNER_BUSY",
                  "MPX-ORIGINAL-OWNERSHIP-UNAVAILABLE": "RTL_OWNER_RECOVERY_REQUIRED",
                  "MRX-CURRENT-INSTALLATION-MISMATCH": "RTL_OWNER_RECOVERY_REQUIRED",
                  "MPX-START-CONFLICT": "RTL_OWNER_BUSY", "MPX-RUNTIME-ROOT-CHANGED": "RTL_OWNER_RECOVERY_REQUIRED"}


def classify(intent_reason, failure_code, run_facts, capture, ready, sdk_cleanup):
    """Independent lifecycle classification: stopReason, closed reason codes, cleanup, Studio state.

    Process outcome is never the firmware oracle: observation mismatches are left to the result
    reducer (STV-T006). Unknown cleanup is never reported released.
    """
    reasons = []

    def add(code):
        if code in REASON_CODES and code not in reasons and len(reasons) < 16:
            reasons.append(code)

    stop_reason = None
    if intent_reason in USER_REASONS:
        add("RTL_CANCELLED")
        stop_reason = intent_reason
    elif intent_reason in ("completed", "result-invalid", "unexpected-exit", "ownership-unknown"):
        stop_reason = intent_reason
        if intent_reason == "unexpected-exit":
            add("RTL_PROCESS_EXITED_UNEXPECTEDLY")
    for code in (failure_code, run_facts.get("failure")):
        if code in _FAILURE_REASONS:
            mapped, reason = _FAILURE_REASONS[code]
            add(mapped)
            if stop_reason is None and reason is not None:
                stop_reason = reason
        elif code == "RTL_CANCELLED" and stop_reason is None:
            add("RTL_CANCELLED")
        elif code == "MPX-PHASE-FAILED" and not run_facts.get("startupComplete", False):
            add("RTL_STARTUP_TIMEOUT")  # a callback returned after its public phase deadline
            stop_reason = stop_reason or "startup-timeout"
    if ready is not None and ready.code is not None:
        add(ready.code)
    if capture is not None and capture.code is not None:
        add(capture.code)
        if stop_reason is None:
            stop_reason = "result-invalid"
    reached_runtime = run_facts.get("startupComplete", False)
    if capture is None and reached_runtime and stop_reason not in USER_REASONS:
        add("RTL_RESULT_MISSING")
        if stop_reason is None:
            stop_reason = "result-missing"
    outcomes = set(run_facts.get("cleanup", {}).values())
    if "unknown" in outcomes or run_facts.get("childState") not in (None, "released"):
        cleanup = "unknown"
    elif "failed" in outcomes:
        cleanup = "failed"
    elif sdk_cleanup != "released":
        cleanup = "unknown"
    else:
        cleanup = "released"
    if cleanup == "unknown":
        add("RTL_CLEANUP_UNKNOWN")
        stop_reason = stop_reason or "ownership-unknown"
    elif cleanup == "failed":
        add("RTL_CLEANUP_FAILED")
    if stop_reason == "completed" and cleanup == "released" and run_facts.get("escalated"):
        # The normal path ends with the owned stop marker and at most 1 s of cooperative exit. A child that
        # still had to be signalled by the public stop is a failed cooperative cleanup: report cleanup
        # `failed` together with RTL_CLEANUP_FAILED (the handle itself was released). An exit first observed
        # after completion was selected is recorded as observed (exitObserved), not as a failure: the public
        # handle proves release, never the exit cause (runtime-and-evidence.md "Ready and capture markers").
        cleanup = "failed"
        add("RTL_CLEANUP_FAILED")
    success = (cleanup == "released" and stop_reason in ("completed", *USER_REASONS)
               and not ({"RTL_PROCESS_EXITED_UNEXPECTEDLY", "RTL_CLEANUP_FAILED", "RTL_RESULT_INVALID",
                         "RTL_RESULT_IDENTITY_MISMATCH", "RTL_RESULT_MISSING"} & set(reasons))
               and (stop_reason != "completed" or (capture is not None and capture.code is None)))
    if stop_reason not in STOP_REASONS:
        stop_reason = None
    return {"stopReason": stop_reason, "reasonCodes": reasons, "cleanup": cleanup,
            "studioState": "stopped" if success else "failed"}


class RunDriver:
    """The BackendTask target: one run through the persistent public service, then settlement."""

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
        self.seen = {}
        self._seen_lock = threading.Lock()
        self.control_observed = None
        self.started = False
        self.start_refusal = None

    # -- control supervisor -------------------------------------------------------------

    def poll_control(self):
        """One bounded verified read; selects a user intent only if none is selected yet."""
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
        """Public stop on the original service with at most three version attempts."""
        attempts = 0
        while True:
            try:
                snapshot = self.service.read(self.run.run_id)
            except ExecutionInputError as error:
                if error.code != "MPX-RUN-NOT-FOUND":
                    return None
                # Not yet claimed: the selected Event already prevents acquisition.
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

    # -- main flow --------------------------------------------------------------------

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
            self.report = StudioReport(self.root, request, secret, self.task)
            self.report.open()
            self.reader = ControlReader(self.root, secret)
            supervisor = threading.Thread(target=self._supervise, name="rtl-supervisor-" + self.run.run_id,
                                          daemon=True)
            supervisor.start()
            self.report.emit("log.appended", {"severity": "info", "message": "Native reference preparation started."})
            snapshot = self._start()
            if snapshot is not None and snapshot["state"] == "running":
                self.started = True
                self.report.state["runtimeStatus"]["components"] = {"firmware": "bound", "ip": "bound",
                                                                    "cpu": "running"}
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

    def _abandon(self):
        """An owner fault: request owned public cleanup, then fence; never claim release.

        A fault before any public claim exists (proved by public read: MPX-RUN-NOT-FOUND) acquired nothing
        and does not fence; any claim, or an unprovable state, fences until host maintenance.
        """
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
                # Nothing was claimed or acquired: a failed start with complete cleanup, no fence.
                self.report.state.update(cleanup="complete" if unclaimed else "unknown", evidence="partial",
                                         reason="RTL_OWNER_TASK_FAILED" if unclaimed else "RTL_OWNER_RECOVERY_REQUIRED",
                                         endedAt=time.time())
                self.report.transition("failed")
                self.report.close()
                self.report.save()
            except Exception:
                pass

    def _start(self):
        try:
            # The full pre-start installation recheck hashes in bounded chunks inside the startup budget.
            permit = self.run.provider.host_permit(self.run.admission,
                                                   runtime_binding_digest=self.service.runtime_binding_digest,
                                                   deadline=self.run.startup_check)
            self._admit_fresh_start(permit)
        except ExecutionInputError as error:
            self.start_refusal = error.code
            self.start_returned.set()
            return None
        self.owner.record_attempt(self.run.run_id)
        try:
            preparation = self.run.preparation
            return self.service.start(preparation.prepared, preparation.lifecycle, permit,
                                      idempotency_key=self.run.admission.operation_id)
        except ExecutionInputError as error:
            self.start_refusal = error.code
            return None
        finally:
            self.start_returned.set()

    def _admit_fresh_start(self, permit):
        """STV-T009, before any claim: bind the newly issued single-use permit to this run only, and
        prove through public `read` that the service root holds no claim for this run ID yet.

        Any existing or unprovable claim refuses the start; the public start is never used to adopt,
        replay or resume an earlier run, and an earlier permit is never presented again.
        """
        record = getattr(self.owner, "record_refusal", lambda *_args: None)
        register = getattr(self.owner, "register_permit", None)
        if register is not None:
            try:
                register(self.run.run_id, permit)
            except ExecutionInputError as error:
                record(self.run.run_id, error.code, getattr(error, "reason", ""))
                raise
        try:
            self.service.read(self.run.run_id)
        except ExecutionInputError as error:
            if error.code == "MPX-RUN-NOT-FOUND":
                return
            # Not provably absent: the SDK code passes through START_REFUSALS (review T9-03).
            record(self.run.run_id, error.code, "PRE_START_READ_FAILED")
            raise ExecutionInputError(error.code) from None
        record(self.run.run_id, "RTL_FRESH_RUN_REQUIRED", "RUN_ALREADY_CLAIMED")
        raise ExecutionInputError("RTL_FRESH_RUN_REQUIRED")

    def _observe(self):
        """Single owner observation loop: capture first, then the original child state."""
        while not self.intent.event.is_set():
            try:
                current = self.service.read(self.run.run_id)
            except ExecutionInputError:
                return
            if current["state"] != "running":
                return
            capture = self.run.poll_capture()
            if capture is not None:
                if self.poll_control():
                    # The final bounded signed-command check selected the user's intent first.
                    self.report.transition("stopping", cleanup="in_progress")
                    self.request_stop(self.intent.stop_deadline)
                    return
                state = self.run.observe_child()
                if state == "running":
                    reason = "completed" if capture.code is None else "result-invalid"
                    if self.intent.select(reason):
                        self.report.transition("stopping", cleanup="in_progress")
                        self.request_stop(self.intent.stop_deadline)
                    return
                if self.intent.select("unexpected-exit" if state == "exited" else "ownership-unknown"):
                    self._observe_exit()
                return
            state = self.run.observe_child()
            if state != "running":
                if self.intent.select("unexpected-exit" if state == "exited" else "ownership-unknown"):
                    self._observe_exit()
                return
            self.intent.event.wait(MARKER_POLL_SECONDS)
        # A user intent selected by the supervisor: it drives public stop; pause observation.
        if self.report.state["state"] == "running":
            self.report.transition("stopping", cleanup="in_progress")

    def _await_terminal(self, snapshot):
        if snapshot is None:
            try:
                return self.service.read(self.run.run_id)
            except ExecutionInputError:
                return None
        bound = time.monotonic() + WALL_SECONDS + CLEANUP_SECONDS + 5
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
                retried = True  # the selector's public stop did not take effect; request it once more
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
            # Refused before acquisition. The owner verifies through public read that no claim exists.
            code = START_REFUSALS.get(self.start_refusal, self.start_refusal or "RTL_INSTALLATION_UNAVAILABLE")
            if not self.owner.release_run(run, released=True, claimed=False):
                return False
            user = intent_reason in USER_REASONS and code == "RTL_CANCELLED"
            if user:
                # A verified user control selected before any claim: nothing was acquired; the control
                # completed with nothing to release and no public stop operation.
                self.report.state["commandResults"][operation_id] = {"status": "completed",
                                                                     "platformStopOperationId": None}
            self.report.state.update(cleanup="complete", evidence="unavailable", reason=code, endedAt=time.time())
            self.report.state["runtimeStatus"]["execution"] = self._execution(
                None, {"stopReason": intent_reason if user else None,
                       "reasonCodes": [c for c in (code,) if c in REASON_CODES],
                       "cleanup": "released", "studioState": "stopped" if user else "failed"}, facts, None)
            self.report.transition("stopped" if user else "failed")
            self.report.close()
            self.report.save()
            return True
        sdk_state, sdk_cleanup = snapshot.get("state"), snapshot.get("cleanup")
        if sdk_state not in TERMINAL_SDK_STATES:
            sdk_cleanup = "unknown"
        outcome = classify(intent_reason, snapshot.get("failureCode"), facts, run.capture, run.ready, sdk_cleanup)
        released = (outcome["cleanup"] in ("released", "failed") and sdk_state in ("stopped", "failed")
                    and facts["childState"] in (None, "released"))
        retained = self._retain_markers()
        timing = {}
        if selected is not None and run.released_at is not None:
            timing["intentToReleaseNs"] = str(max(0, int((run.released_at - selected) * 1e9)))
        if intent_reason in USER_REASONS:
            timing["controlReceiptToReleaseNs"] = timing.get("intentToReleaseNs")
            self.report.state["commandResults"][operation_id] = {
                "status": "completed" if outcome["cleanup"] == "released" else "unknown",
                "platformStopOperationId": snapshot.get("stopOperationId")}
        self.report.state.update(
            cleanup={"released": "complete", "failed": "failed"}.get(outcome["cleanup"], "unknown"),
            evidence="partial", endedAt=time.time(), platformStatus=_platform_projection(snapshot))
        diagnostic = outcome["reasonCodes"][0] if outcome["reasonCodes"] else (facts["failure"] or snapshot.get(
            "failureCode"))
        if diagnostic and outcome["studioState"] == "failed" or outcome["reasonCodes"]:
            self.report.state["reason"] = diagnostic
        self.report.state["runtimeStatus"]["components"] = {
            "firmware": "released" if released else "unknown", "ip": "released" if released else "unknown",
            "cpu": facts["childState"] or "not-started"}
        execution = self._execution(snapshot, outcome, facts, timing)
        execution["retainedMarkers"] = retained
        self.report.state["runtimeStatus"]["execution"] = execution
        from . import evidence  # provider-owned hardware Argus source (STV-T006)
        execution["hardwareEvidence"] = evidence.record_settled_run(self, entry_monotonic_ns=self.entry_monotonic_ns)
        self.owner.release_run(run, released=released, claimed=True)
        self.report.transition(outcome["studioState"])
        self.report.close()
        self.report.save()
        return True

    def _execution(self, snapshot, outcome, facts, timing):
        run = self.run
        return {"maestroState": None if snapshot is None else snapshot.get("state"),
                "childState": facts["childState"], "processExitCode": None,
                "exitCodeAvailability": EXIT_CODE_AVAILABILITY, "stopReason": outcome["stopReason"],
                "cleanup": outcome["cleanup"], "reasonCodes": outcome["reasonCodes"],
                "generatedScriptDigest": facts["generatedScriptDigest"], "launchDigest": facts["launchDigest"],
                "exitObserved": facts["exitObserved"], "signalledByPublicStop": facts["escalated"],
                "stopMarkerPublished": facts["stopMarkerPublished"],
                "ready": None if run.ready is None else run.ready.projection(),
                "capture": None if run.capture is None else run.capture.projection(),
                "trace": None if run.trace_mode != "vcd" else (
                    run.trace.projection() if run.trace is not None else
                    TraceFact(code="missing-status", detail="TRACE_NOT_RETAINED").projection()),
                "refusedIntents": list(self.intent.refused), "rejectedCommands": self.reader.rejected
                if self.reader is not None else 0, "timing": timing or {}, "limitations": list(LIMITATIONS)}

    def _retain_markers(self):
        """Original verified bytes into the Studio run root after the lifecycle settled."""
        retained = {}
        for name, fact in (("hardware-ready.json", self.run.ready), ("hardware-capture.json", self.run.capture)):
            if fact is None or not fact.data:
                continue
            try:
                with open_write(self.root, self.root / name) as stream:
                    stream.write(fact.data)
                retained[name] = fact.digest
            except (SafeIOError, OSError):
                retained[name] = None
        return retained
