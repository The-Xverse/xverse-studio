"""Provider-owned hardware Argus source of one `renode.verilator` run (platform 024, STV-T006).

Normative sources: design_draft.md sections 8 and 9 and contracts/runtime-and-evidence.md ("Retained
provenance and clock meanings", "Hardware Argus source"); the retained argus-protocol-probe fixes the
exact public writer/finalize/read sequence followed here.

Two separate public Argus roots describe one run with the same run ID and compiled-plan identity:

- lifecycle (`lc-<h>`): the original Maestro source at its public-service location
  `<data>/platform-runtime/renode.verilator/service/<runId>.argus`, written only by Maestro;
- hardware-verification (`hw-<h>`): this provider's own root
  `<data>/platform-runtime/renode.verilator/<runId>.hardware.argus`, written only through public
  `EvidenceStore.open_run` / `EvidenceRun.append_event` / `record_artifact` / `finalize`.

`h` is the first 32 lowercase hex characters of SHA-256 over the UTF-8 run ID. Only public SDK
APIs are used; no Maestro private writer is touched. Annotations reference immutable artifact facts
and never inline capture or receipt bytes. Retained files are finalized only after the lifecycle
outcome is settled. Readers never re-render, regenerate or re-measure anything from today's tools.
"""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import threading
import time
import zlib

from xverse.argus import EvidenceError, EvidenceLimits, EvidenceStore

from xverse_studio.security.managed_io import SafeIOError, open_write

from .installation import CONTRACT_REF, PROVIDER_ID, PROVIDER_VERSION, InstallationError, strict_json

NAMESPACE = "io.xverse.rtl.verification"
EXTENSION_VERSION = "1.0"
PRODUCER_ID = PROVIDER_ID
ANNOTATION_TEXT = "RTL verification observation"
HOST_DOMAIN = "host-monotonic-elapsed"
STAGES = ("initialized", "control-observed", "capture-retained", "run-finalized")
EXTENSION_KEYS = ("version", "stage", "runId", "snapshotId", "planDigest", "inputSemanticDigest", "contractRef",
                  "providerId", "providerVersion", "implementationDigest", "installationDigest", "captureDigest",
                  "provenanceDigest", "controlOperationId", "controlObservedElapsedNs", "artifacts", "reasonCodes")
ARTIFACT_ROLES = ("capture", "provenance", "build-receipt", "source-provenance", "trace", "trace-status")
MAX_EXTENSION_BYTES = 4096
MAX_PROVIDER_EVENTS = 120          # 8 of the 128 records stay reserved for writer-owned events
MAX_ARTIFACT_FACTS = 6
MAX_REASON_CODES = 16
MAX_SAFE_CLOCK = 2 ** 53 - 1

LIMITS = EvidenceLimits(
    max_events=128, max_event_bytes=8192, max_id_length=128, max_text_length=256, max_payload_bytes=4096,
    max_artifacts=16, max_obligations=16, max_diagnostic_count=128, max_manifest_bytes=262144,
    max_causal_index_entries=256, max_read_records=128,
)

# Fixed retained member names, roles and byte bounds. Aggregate metadata <= 1.25 MiB.
FILES = {
    "capture": ("capture.json", 16 * 1024),
    "provenance": ("provenance.json", 64 * 1024),
    "build-receipt": ("build-receipt.json", 1024 * 1024),
    "source-provenance": ("reference-provenance.json", 64 * 1024),
    # M2 (STV-T007): optional bounded waveform and its native status (the sixth possible artifact).
    "trace-status": ("trace-status.json", 4096),
    "trace": ("trace.vcd", 8 * 1024 * 1024),
}
METADATA_LIMIT = 1_310_720
MEDIA_TYPE = "application/json"
VCD_MEDIA_TYPE = "text/vnd.xverse.vcd"
# Fixed per-role media type and Argus schema version; the waveform has its own separate 8 MiB cap.
MEDIA_TYPES = {role: (VCD_MEDIA_TYPE, "VCD") if role == "trace" else (MEDIA_TYPE, "1.0") for role in FILES}

RUNTIME_PARTS = ("platform-runtime", PROVIDER_ID)
SERVICE_DIRECTORY = "service"
LIFECYCLE_SUFFIX = ".argus"
HARDWARE_SUFFIX = ".hardware.argus"
SOURCE_PREFIXES = {"lifecycle": "lc-", "hardware-verification": "hw-"}

PROVENANCE_SCHEMA = "xverse.hardware-provenance/1.0"
REQUESTED_VIRTUAL = {"unit": "ns", "afterRun": "100000000", "afterSettle": "110000000", "observed": False}
RTL_CLOCK = {"domain": "rtl-reference-rising-edges", "unit": "cycle", "configuredHz": 1000000,
             "origin": "before-first-reset-tick", "includesReset": True, "assertedResetCycles": 1,
             "releasedResetCycles": 1, "tickMeaning": "completed-rising-edge", "lastCycle": None,
             "vcdTimescale": None, "timestampMapping": "no-cross-domain-mapping"}
PROVENANCE_LIMITATIONS = (
    "Requested virtual durations are the two fixed RunFor requests, not sampled simulation timestamps.",
    "No RTL cycle was measured in M1 (trace disabled); no cross-domain clock mapping is claimed.",
    "Host elapsed time is backend monotonic time from backend-task entry, including cleanup.",
    "The public OwnedChild exposes no process exit code; exit cause and timing are unobserved.",
)
TRACE_PROVENANCE_LIMITATION = ("RTL lastCycle is the last rising edge captured by the bounded VCD trace callback (local "
                               "1 ns half-cycle timestamps); no mapping to Renode virtual time or CPU cycles is claimed.")
NO_TRACE_CYCLE_LIMITATION = ("No RTL cycle was measured (no admissible waveform retained); no cross-domain clock "
                             "mapping is claimed.")


def trace_limitations(rtl_trace):
    """Provenance limitations with the RTL-cycle sentence matching what was actually measured."""
    if rtl_trace is None:
        return PROVENANCE_LIMITATIONS
    sentence = TRACE_PROVENANCE_LIMITATION if rtl_trace.get("lastCycle") is not None else NO_TRACE_CYCLE_LIMITATION
    return (PROVENANCE_LIMITATIONS[0], sentence, *PROVENANCE_LIMITATIONS[2:])

FUNCTIONAL_KEYS = ("contractRef", "cpu", "memory", "bus", "clock", "irq", "caseId")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_REVISION = re.compile(r"[0-9a-f]{40}")
_DECIMAL = re.compile(r"0|[1-9][0-9]{0,31}")
REASON_CODES = ("RTL_READY_MISSING", "RTL_READY_INVALID", "RTL_STARTUP_TIMEOUT", "RTL_CANCELLED", "RTL_WALL_TIMEOUT",
                "RTL_PROCESS_EXITED_UNEXPECTEDLY", "RTL_RESULT_MISSING", "RTL_RESULT_INVALID",
                "RTL_RESULT_IDENTITY_MISMATCH", "RTL_FIRMWARE_FAILED", "RTL_OBSERVATION_MISMATCH", "RTL_CLEANUP_FAILED",
                "RTL_CLEANUP_UNKNOWN", "RTL_SOURCE_CHANGED", "RTL_ARTIFACT_UNAVAILABLE", "RTL_TRACE_PARTIAL",
                "RTL_TRACE_UNAVAILABLE", "RTL_INSTALLATION_CHANGED", "RTL_RUN_ROOT_FULL")


class HardwareEvidenceError(Exception):
    """A bounded, path-free refusal of the hardware writer."""

    def __init__(self, code, reason=""):
        super().__init__(code, reason)
        self.code = code
        self.reason = reason


def _refuse(reason, code="RTL_ARTIFACT_UNAVAILABLE"):
    raise HardwareEvidenceError(code, reason)


# -- pure identities --------------------------------------------------------------------------

def C(value):
    """Canonical UTF-8 JSON (sorted keys, compact, no NaN, no trailing newline)."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def source_id(role, run_id):
    """`lc-`/`hw-` plus the first 32 lowercase hex of SHA-256 over the UTF-8 run ID."""
    return SOURCE_PREFIXES[role] + hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:32]


def artifact_id(run_id, filename, sha256):
    """`a-` plus the first 32 hex of SHA-256 over the canonical [runId, filename, digest] tuple."""
    return "a-" + hashlib.sha256(C([run_id, filename, sha256])).hexdigest()[:32]


def runtime_root(data_root):
    return Path(data_root).joinpath(*RUNTIME_PARTS)


def lifecycle_root(data_root, run_id):
    """Maestro's original public-service evidence root for this run (never written here)."""
    return runtime_root(data_root) / SERVICE_DIRECTORY / (run_id + LIFECYCLE_SUFFIX)


def hardware_root(data_root, run_id):
    return runtime_root(data_root) / (run_id + HARDWARE_SUFFIX)


def functional_config_digest(profile):
    """SHA-256 over canonical {contractRef,cpu,memory,bus,clock,irq,caseId} of the frozen profile."""
    if not isinstance(profile, dict) or any(key not in profile for key in FUNCTIONAL_KEYS):
        raise ValueError("FUNCTIONAL_CONFIGURATION_INCOMPLETE")
    return H(C({key: profile[key] for key in FUNCTIONAL_KEYS}))


def host_clock(value):
    return {"domain": HOST_DOMAIN, "unit": "ns", "value": value}


def validate_extension(value):
    """The closed `io.xverse.rtl.verification` 1.0 object; raises ValueError with a stable token."""
    if type(value) is not dict or tuple(sorted(value)) != tuple(sorted(EXTENSION_KEYS)):
        raise ValueError("EXTENSION_FIELDS")
    if value["version"] != EXTENSION_VERSION:
        raise ValueError("EXTENSION_VERSION")
    if value["stage"] not in STAGES:
        raise ValueError("EXTENSION_STAGE")
    for key in ("runId", "snapshotId"):
        if type(value[key]) is not str or _ID.fullmatch(value[key]) is None:
            raise ValueError("EXTENSION_IDENTIFIER")
    for key in ("planDigest", "inputSemanticDigest", "implementationDigest", "installationDigest"):
        if type(value[key]) is not str or _DIGEST.fullmatch(value[key]) is None:
            raise ValueError("EXTENSION_DIGEST")
    for key in ("captureDigest", "provenanceDigest"):
        if value[key] is not None and (type(value[key]) is not str or _DIGEST.fullmatch(value[key]) is None):
            raise ValueError("EXTENSION_DIGEST")
    if (value["contractRef"] != CONTRACT_REF or value["providerId"] != PROVIDER_ID
            or value["providerVersion"] != PROVIDER_VERSION):
        raise ValueError("EXTENSION_PROVIDER")
    operation, observed = value["controlOperationId"], value["controlObservedElapsedNs"]
    if (operation is None) != (observed is None):
        raise ValueError("EXTENSION_CONTROL")
    if operation is not None and (type(operation) is not str or _ID.fullmatch(operation) is None
                                  or type(observed) is not str or _DECIMAL.fullmatch(observed) is None):
        raise ValueError("EXTENSION_CONTROL")
    artifacts = value["artifacts"]
    if type(artifacts) is not list or len(artifacts) > MAX_ARTIFACT_FACTS:
        raise ValueError("EXTENSION_ARTIFACTS")
    seen = set()
    for item in artifacts:
        if (type(item) is not dict or set(item) != {"artifactId", "sha256", "sizeBytes", "role"}
                or type(item["artifactId"]) is not str or re.fullmatch(r"a-[0-9a-f]{32}", item["artifactId"]) is None
                or type(item["sha256"]) is not str or _DIGEST.fullmatch(item["sha256"]) is None
                or type(item["sizeBytes"]) is not int or not 0 <= item["sizeBytes"] <= 8 * 1024 * 1024
                or item["role"] not in ARTIFACT_ROLES or item["artifactId"] in seen):
            raise ValueError("EXTENSION_ARTIFACTS")
        seen.add(item["artifactId"])
    codes = value["reasonCodes"]
    if (type(codes) is not list or len(codes) > MAX_REASON_CODES or len(set(codes)) != len(codes)
            or any(code not in REASON_CODES for code in codes)):
        raise ValueError("EXTENSION_REASONS")
    if len(C(value)) > MAX_EXTENSION_BYTES:
        raise ValueError("EXTENSION_LIMIT")
    return value


# -- retained provenance ----------------------------------------------------------------------

@dataclass(frozen=True)
class Baseline:
    """One full source revision plus its dirty-diff digest (null when clean)."""

    revision: str
    dirty_diff_digest: str | None = None

    def __post_init__(self):
        if type(self.revision) is not str or _REVISION.fullmatch(self.revision) is None:
            raise ValueError("BASELINE_REVISION")
        if self.dirty_diff_digest is not None and (type(self.dirty_diff_digest) is not str
                                                   or _DIGEST.fullmatch(self.dirty_diff_digest) is None):
            raise ValueError("BASELINE_DIRTY_DIFF")

    def data(self):
        return {"revision": self.revision, "dirtyDiffDigest": self.dirty_diff_digest}


# -- Studio baseline from metadata files only (never by executing git or project content) -------

STUDIO_DIRTY_SCHEMA = "xverse.studio-dirty-state/1.0"
MAX_INDEX_BYTES = 64 * 1024 * 1024
MAX_GIT_OBJECT_BYTES = 16 * 1024 * 1024
MAX_TRACKED_FILE_BYTES = 256 * 1024 * 1024
_STUDIO_LOCK = threading.Lock()
_STUDIO_CACHE = {}
_STUDIO_OVERRIDE = []


class BaselineUndetermined(Exception):
    """The Studio source state cannot be established exactly; provenance stays unretained."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


@contextmanager
def override_studio_baseline(baseline):
    """Documented test/host seam: supply a known Studio `Baseline` for every settlement in scope."""
    if not isinstance(baseline, Baseline):
        raise TypeError("override_studio_baseline requires a Baseline")
    with _STUDIO_LOCK:
        _STUDIO_OVERRIDE.append(baseline)
    try:
        yield baseline
    finally:
        with _STUDIO_LOCK:
            _STUDIO_OVERRIDE.remove(baseline)


def studio_baseline():
    """`(Baseline | None, reason | None)` for the running Studio source, sampled once per process.

    1. An explicit `override_studio_baseline` seam wins.
    2. A non-editable install recorded by PEP 610 `direct_url.json` with VCS `commit_id` is that exact
       commit, clean (`dirtyDiffDigest` null).
    3. Otherwise the source checkout containing the imported `xverse_studio` package is read through
       its git metadata *files* (HEAD, refs, packed-refs, index, loose/packed commit object): see
       `checkout_baseline`. No git command, shell or project-supplied content is executed.
    Anything not exactly determinable returns `(None, reason)`; nothing is invented.
    """
    with _STUDIO_LOCK:
        if _STUDIO_OVERRIDE:
            return _STUDIO_OVERRIDE[-1], None
        if "value" in _STUDIO_CACHE:
            return _STUDIO_CACHE["value"]
    value = _derive_studio_baseline()
    with _STUDIO_LOCK:
        _STUDIO_CACHE.setdefault("value", value)
        return _STUDIO_CACHE["value"]


def _derive_studio_baseline():
    from importlib.metadata import PackageNotFoundError, distribution

    try:
        direct = json.loads(distribution("xverse-studio").read_text("direct_url.json") or "{}")
    except (PackageNotFoundError, ValueError, OSError):
        direct = {}
    if isinstance(direct, dict):
        commit = (direct.get("vcs_info") or {}).get("commit_id") if isinstance(direct.get("vcs_info"), dict) else None
        editable = (direct.get("dir_info") or {}).get("editable") is True if isinstance(direct.get("dir_info"),
                                                                                       dict) else False
        if isinstance(commit, str) and _REVISION.fullmatch(commit) and not editable:
            return Baseline(commit, None), None
    import xverse_studio

    package = Path(xverse_studio.__file__).resolve().parent
    for candidate in package.parents:
        if os.path.lexists(candidate / ".git"):
            try:
                return checkout_baseline(candidate), None
            except BaselineUndetermined as error:
                return None, "STUDIO_BASELINE_" + error.reason
    return None, "STUDIO_BASELINE_NO_REVISION_SOURCE"


def _read_small(path, limit, reason):
    try:
        with open(path, "rb") as stream:
            data = stream.read(limit + 1)
    except OSError:
        raise BaselineUndetermined(reason) from None
    if len(data) > limit:
        raise BaselineUndetermined(reason)
    return data


def _git_directories(worktree):
    marker = worktree / ".git"
    if marker.is_dir() and not marker.is_symlink():
        git_dir = marker
    else:
        text = _read_small(marker, 4096, "GITDIR_UNREADABLE").decode("utf-8", "replace").strip()
        if not text.startswith("gitdir: "):
            raise BaselineUndetermined("GITDIR_INVALID")
        git_dir = Path(text[len("gitdir: "):])
        git_dir = git_dir if git_dir.is_absolute() else (worktree / git_dir)
    common = git_dir
    if (git_dir / "commondir").exists():
        relative = _read_small(git_dir / "commondir", 4096, "COMMONDIR_UNREADABLE").decode().strip()
        common = Path(relative) if Path(relative).is_absolute() else git_dir / relative
    return git_dir.resolve(), common.resolve()


def _resolve_head(git_dir, common):
    head = _read_small(git_dir / "HEAD", 4096, "HEAD_UNREADABLE").decode("ascii", "replace").strip()
    for _depth in range(5):
        if _REVISION.fullmatch(head):
            return head
        if not head.startswith("ref: refs/"):
            raise BaselineUndetermined("HEAD_INVALID")
        ref = head[len("ref: "):]
        if ".." in ref.split("/"):
            raise BaselineUndetermined("HEAD_INVALID")
        for root in (git_dir, common):
            if (root / ref).is_file():
                head = _read_small(root / ref, 4096, "REF_UNREADABLE").decode("ascii", "replace").strip()
                break
        else:
            packed = common / "packed-refs"
            found = None
            if packed.is_file():
                for line in _read_small(packed, 64 * 1024 * 1024, "PACKED_REFS_UNREADABLE").decode(
                        "utf-8", "replace").splitlines():
                    parts = line.split(" ")
                    if len(parts) == 2 and parts[1] == ref and _REVISION.fullmatch(parts[0]):
                        found = parts[0]
            if found is None:
                raise BaselineUndetermined("REF_UNRESOLVED")
            head = found
    if not _REVISION.fullmatch(head):
        raise BaselineUndetermined("HEAD_INVALID")
    return head


def _object_body(common, sha, expected_type):
    """A loose or non-delta packed object body, verified by its SHA-1 object identity."""
    loose = common / "objects" / sha[:2] / sha[2:]
    if loose.is_file():
        try:
            raw = zlib.decompress(_read_small(loose, MAX_GIT_OBJECT_BYTES, "OBJECT_UNREADABLE"))
        except zlib.error:
            raise BaselineUndetermined("OBJECT_CORRUPT") from None
        header, _, body = raw.partition(b"\0")
        kind, _, size = header.partition(b" ")
    else:
        kind, body = _packed_object(common, sha)
        size = str(len(body)).encode()
        raw = kind + b" " + size + b"\0" + body
    if kind != expected_type or size != str(len(body)).encode() or hashlib.sha1(raw).hexdigest() != sha:
        raise BaselineUndetermined("OBJECT_IDENTITY")
    return body


def _packed_object(common, sha):
    target = bytes.fromhex(sha)
    pack_dir = common / "objects" / "pack"
    try:
        indexes = sorted(pack_dir.glob("pack-*.idx"))
    except OSError:
        indexes = []
    names = {1: b"commit", 2: b"tree", 3: b"blob", 4: b"tag"}
    for index_path in indexes:
        idx = _read_small(index_path, 1024 * 1024 * 1024, "PACK_INDEX_UNREADABLE")
        if idx[:8] != b"\xfftOc\x00\x00\x00\x02":
            continue
        fanout = struct.unpack(">256I", idx[8:8 + 1024])
        count = fanout[255]
        low = fanout[target[0] - 1] if target[0] else 0
        high = fanout[target[0]]
        names_at = 8 + 1024
        position = None
        while low < high:
            middle = (low + high) // 2
            entry = idx[names_at + 20 * middle:names_at + 20 * middle + 20]
            if entry == target:
                position = middle
                break
            if entry < target:
                low = middle + 1
            else:
                high = middle
        if position is None:
            continue
        offsets_at = names_at + 20 * count + 4 * count
        offset = struct.unpack(">I", idx[offsets_at + 4 * position:offsets_at + 4 * position + 4])[0]
        if offset & 0x80000000:
            large_at = offsets_at + 4 * count + 8 * (offset & 0x7FFFFFFF)
            offset = struct.unpack(">Q", idx[large_at:large_at + 8])[0]
        try:
            with open(index_path.with_suffix(".pack"), "rb") as stream:
                stream.seek(offset)
                head = stream.read(32)
                byte = head[0]
                kind, size, shift, used = (byte >> 4) & 7, byte & 15, 4, 1
                while byte & 0x80:
                    byte = head[used]
                    size |= (byte & 0x7F) << shift
                    shift += 7
                    used += 1
                if kind not in names or size > MAX_GIT_OBJECT_BYTES:
                    raise BaselineUndetermined("PACKED_OBJECT_DELTA_OR_LARGE")  # deltas are not resolved here
                stream.seek(offset + used)
                inflater = zlib.decompressobj()
                body = b""
                while len(body) < size and not inflater.eof:
                    chunk = stream.read(65536)
                    if not chunk:
                        break
                    body += inflater.decompress(chunk, size + 1 - len(body))
        except (OSError, zlib.error, IndexError):
            raise BaselineUndetermined("PACKED_OBJECT_UNREADABLE") from None
        if len(body) != size:
            raise BaselineUndetermined("PACKED_OBJECT_SIZE")
        return names[kind], body
    raise BaselineUndetermined("OBJECT_NOT_FOUND")


def _index_entries(git_dir):
    data = _read_small(git_dir / "index", MAX_INDEX_BYTES, "INDEX_UNREADABLE")
    if len(data) < 32 or data[:4] != b"DIRC" or hashlib.sha1(data[:-20]).digest() != data[-20:]:
        raise BaselineUndetermined("INDEX_INVALID")
    version, count = struct.unpack(">II", data[4:12])
    if version not in (2, 3):
        raise BaselineUndetermined("INDEX_VERSION_UNSUPPORTED")
    entries, offset = [], 12
    for _ in range(count):
        if offset + 62 > len(data) - 20:
            raise BaselineUndetermined("INDEX_INVALID")
        fields = struct.unpack(">10I", data[offset:offset + 40])
        sha = data[offset + 40:offset + 60].hex()
        flags = struct.unpack(">H", data[offset + 60:offset + 62])[0]
        start = offset + 62
        if flags & 0x4000:
            if version < 3:
                raise BaselineUndetermined("INDEX_INVALID")
            extended = struct.unpack(">H", data[start:start + 2])[0]
            if extended & 0x6000:  # skip-worktree / intent-to-add: working state not represented
                raise BaselineUndetermined("INDEX_SPARSE_OR_INTENT")
            start += 2
        end = data.index(b"\0", start)
        path = data[start:end].decode("utf-8")
        if flags & 0x3000 or flags & 0x8000:  # unmerged stage or assume-valid
            raise BaselineUndetermined("INDEX_UNMERGED_OR_ASSUME_VALID")
        entries.append({"path": path, "ctime": fields[0:2], "mtime": fields[2:4], "ino": fields[5],
                        "mode": fields[6], "size": fields[9], "sha": sha})
        offset += (end - offset + 8) // 8 * 8
    index_mtime = os.stat(git_dir / "index").st_mtime_ns
    return entries, index_mtime


def _tree_id(entries):
    """Git tree object identity computed from stage-0 index entries (directories sorted as name + '/')."""
    root = {}
    for entry in entries:
        node, parts = root, entry["path"].split("/")
        for part in parts[:-1]:
            node = node.setdefault(part + "/", {})
            if not isinstance(node, dict):
                raise BaselineUndetermined("INDEX_PATH_CONFLICT")
        if parts[-1] in node:
            raise BaselineUndetermined("INDEX_PATH_CONFLICT")
        node[parts[-1]] = ("entry", entry)

    def build(node):
        body = b""
        for key in sorted(node, key=lambda name: name.encode("utf-8")):
            value = node[key]
            if isinstance(value, dict):
                body += b"40000 " + key[:-1].encode() + b"\0" + bytes.fromhex(build(value))
            else:
                entry = value[1]
                body += format(entry["mode"], "o").encode() + b" " + key.encode() + b"\0" + bytes.fromhex(entry["sha"])
        return hashlib.sha1(b"tree " + str(len(body)).encode() + b"\0" + body).hexdigest()

    return build(root)


def _working_changes(worktree, entries, index_mtime):
    """Tracked paths whose working bytes differ from the index blob (git stat-cache semantics)."""
    changes = []
    for entry in entries:
        if entry["mode"] == 0o160000:
            continue  # gitlink: the submodule's own checkout is outside this baseline
        path = worktree / entry["path"]
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            changes.append({"path": entry["path"], "sha256": None})
            continue
        except OSError:
            raise BaselineUndetermined("WORKTREE_UNREADABLE") from None
        racy = info.st_mtime_ns >= index_mtime
        same_stat = ((int(info.st_mtime), info.st_mtime_ns % 10 ** 9) == tuple(entry["mtime"])
                     and (int(info.st_ctime), info.st_ctime_ns % 10 ** 9) == tuple(entry["ctime"])
                     and info.st_ino & 0xFFFFFFFF == entry["ino"] and info.st_size & 0xFFFFFFFF == entry["size"])
        if same_stat and not racy:
            continue
        if stat.S_ISLNK(info.st_mode):
            content = os.readlink(path).encode("utf-8", "surrogateescape")
        elif stat.S_ISREG(info.st_mode):
            if info.st_size > MAX_TRACKED_FILE_BYTES:
                raise BaselineUndetermined("TRACKED_FILE_TOO_LARGE")
            try:
                with open(path, "rb") as stream:
                    content = stream.read()
            except OSError:
                raise BaselineUndetermined("WORKTREE_UNREADABLE") from None
        else:
            changes.append({"path": entry["path"], "sha256": None})
            continue
        blob = hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest()
        executable = stat.S_ISREG(info.st_mode) and bool(info.st_mode & 0o100)
        mode_changed = stat.S_ISREG(info.st_mode) and (entry["mode"] == 0o100755) != executable
        if blob != entry["sha"] or mode_changed:
            changes.append({"path": entry["path"], "sha256": H(content)})
    return changes


def checkout_baseline(worktree):
    """Exact checkout baseline from git metadata files: HEAD revision plus dirty-state digest.

    `dirtyDiffDigest` is null only when the index tree equals HEAD's tree *and* no tracked working
    file differs from its index blob. Otherwise it is H(C({schemaVersion, revision, indexTree,
    worktreeChanges})) with schemaVersion `xverse.studio-dirty-state/1.0`: the content-addressed
    staged tree plus each changed tracked path's current SHA-256 (null when deleted). Untracked and
    ignored files are outside the baseline, as for a tracked diff. Raises `BaselineUndetermined`.
    """
    worktree = Path(worktree)
    git_dir, common = _git_directories(worktree)
    revision = _resolve_head(git_dir, common)
    commit = _object_body(common, revision, b"commit")
    first = commit.split(b"\n", 1)[0]
    if not first.startswith(b"tree ") or not _REVISION.fullmatch(first[5:].decode("ascii", "replace")):
        raise BaselineUndetermined("COMMIT_INVALID")
    head_tree = first[5:].decode("ascii")
    entries, index_mtime = _index_entries(git_dir)
    index_tree = _tree_id(entries)
    changes = _working_changes(worktree, entries, index_mtime)
    if index_tree == head_tree and not changes:
        return Baseline(revision, None)
    return Baseline(revision, H(C({"schemaVersion": STUDIO_DIRTY_SCHEMA, "revision": revision,
                                   "indexTree": index_tree, "worktreeChanges": changes})))


def _tools(receipt):
    tools = receipt.get("tools") if isinstance(receipt, dict) else None
    if type(tools) is not list or not 1 <= len(tools) <= 16:
        _refuse("RECEIPT_TOOLS")
    names = set()
    result = []
    for item in tools:
        if (type(item) is not dict or set(item) != {"name", "version", "executableSha256"}
                or any(type(item[key]) is not str for key in item)
                or not 1 <= len(item["name"]) <= 128 or not 1 <= len(item["version"]) <= 128
                or _DIGEST.fullmatch(item["executableSha256"]) is None or item["name"] in names):
            _refuse("RECEIPT_TOOLS")
        names.add(item["name"])
        result.append({key: item[key] for key in ("name", "version", "executableSha256")})
    return result


def build_provenance(*, run_id, snapshot_id, implementation_digest, baselines, receipt_bytes,
                     source_provenance_bytes, artifacts, generated_script_digest, launch_digest,
                     host_final_elapsed_ns, limitations=PROVENANCE_LIMITATIONS, rtl_trace=None):
    """Exact closed provenance.schema.json bytes from already verified original facts.

    `baselines` maps platform/studio/reference to `Baseline`. `artifacts` holds the seven digests;
    the build receipt / source provenance pins are measured from their original bytes here.
    `rtl_trace` is None or `{lastCycle, vcdTimescale}` measured by a verified retained trace; the
    native `1ns` scale is recorded as the provenance enum value `1 ns`.
    """
    try:
        receipt = strict_json(receipt_bytes, FILES["build-receipt"][1], "RETAINED_RECEIPT")
        strict_json(source_provenance_bytes, FILES["source-provenance"][1], "RETAINED_SOURCE_PROVENANCE")
    except InstallationError:
        _refuse("RETAINED_MEMBER_MALFORMED")
    if (artifacts.get("buildReceiptDigest") != H(receipt_bytes)
            or artifacts.get("sourceProvenanceDigest") != H(source_provenance_bytes)):
        _refuse("RETAINED_MEMBER_IDENTITY")
    if set(baselines) != {"platform", "studio", "reference"} or not all(
            isinstance(item, Baseline) for item in baselines.values()):
        _refuse("BASELINES_UNAVAILABLE")
    keys = ("firmwareDigest", "modelDigest", "installationDigest", "rtlSourceDigest", "functionalConfigDigest",
            "buildReceiptDigest", "sourceProvenanceDigest")
    if set(artifacts) != set(keys) or any(type(artifacts[k]) is not str or _DIGEST.fullmatch(artifacts[k]) is None
                                          for k in keys):
        _refuse("PROVENANCE_ARTIFACTS")
    for value in (generated_script_digest, launch_digest):
        if value is not None and (type(value) is not str or _DIGEST.fullmatch(value) is None):
            _refuse("PROVENANCE_RUNTIME_DIGEST")
    final = None
    if host_final_elapsed_ns is not None:
        if type(host_final_elapsed_ns) is not int or host_final_elapsed_ns < 0:
            _refuse("PROVENANCE_HOST_CLOCK")
        final = str(host_final_elapsed_ns)
        if len(final) > 32:
            _refuse("PROVENANCE_HOST_CLOCK")
    rtl = dict(RTL_CLOCK)
    if rtl_trace is not None:
        if (type(rtl_trace) is not dict or set(rtl_trace) != {"lastCycle", "vcdTimescale"}
                or rtl_trace["vcdTimescale"] not in (None, "1 ns")
                or (rtl_trace["lastCycle"] is not None and (type(rtl_trace["lastCycle"]) is not str
                                                            or _DECIMAL.fullmatch(rtl_trace["lastCycle"]) is None
                                                            or rtl_trace["vcdTimescale"] is None))):
            _refuse("PROVENANCE_RTL_CLOCK")
        rtl.update(rtl_trace)
    limitations = list(limitations)
    if len(limitations) > 16 or any(type(item) is not str or not 1 <= len(item) <= 256 for item in limitations):
        _refuse("PROVENANCE_LIMITATIONS")
    value = {
        "schemaVersion": PROVENANCE_SCHEMA, "runId": run_id, "snapshotId": snapshot_id, "contractRef": CONTRACT_REF,
        "provider": {"providerId": PROVIDER_ID, "version": PROVIDER_VERSION,
                     "implementationDigest": implementation_digest},
        "baselines": {key: baselines[key].data() for key in ("platform", "studio", "reference")},
        "build": {"receipt": {"path": FILES["build-receipt"][0], "sizeBytes": len(receipt_bytes),
                              "sha256": H(receipt_bytes)},
                  "sourceProvenance": {"path": FILES["source-provenance"][0],
                                       "sizeBytes": len(source_provenance_bytes),
                                       "sha256": H(source_provenance_bytes)}},
        "tools": _tools(receipt),
        "artifacts": {key: artifacts[key] for key in keys},
        "generatedScriptDigest": generated_script_digest,
        "clocks": {"host": {"domain": HOST_DOMAIN, "unit": "ns", "origin": "backend-task-entry",
                            "finalObservationValue": final},
                   "requestedVirtual": dict(REQUESTED_VIRTUAL), "rtl": rtl},
        "limitations": limitations,
        "launchDigest": launch_digest,
    }
    data = C(value)
    if len(data) > FILES["provenance"][1]:
        _refuse("PROVENANCE_LIMIT", "RTL_LIMIT_EXCEEDED")
    return data


# -- public Argus writer ------------------------------------------------------------------------

class HardwareEvidenceWriter:
    """One provider-owned public Argus writer with the exact probe-qualified annotation recipe.

    Sequence: `open` (stage initialized) -> optional single `control_observed` per selected user
    intent -> `retain` (stage capture-retained, after the lifecycle outcome settled) -> `finalize`
    (stage run-finalized, then public finalize). Any failure aborts the writer, leaving a failed
    writer state the reader reports as incomplete; it never claims retention.
    """

    def __init__(self, data_root, *, run_id, snapshot_id, plan_digest, input_semantic_digest,
                 implementation_digest, installation_digest, entry_monotonic_ns):
        for value in (run_id, snapshot_id):
            if type(value) is not str or _ID.fullmatch(value) is None:
                _refuse("WRITER_IDENTITY")
        for value in (plan_digest, input_semantic_digest, implementation_digest, installation_digest):
            if type(value) is not str or _DIGEST.fullmatch(value) is None:
                _refuse("WRITER_IDENTITY")
        if type(entry_monotonic_ns) is not int or entry_monotonic_ns < 0:
            _refuse("WRITER_CLOCK_ORIGIN")
        self.data_root = Path(data_root)
        self.root = hardware_root(data_root, run_id)
        self.run_id = run_id
        self.identity = {"runId": run_id, "snapshotId": snapshot_id, "planDigest": plan_digest,
                         "inputSemanticDigest": input_semantic_digest, "contractRef": CONTRACT_REF,
                         "providerId": PROVIDER_ID, "providerVersion": PROVIDER_VERSION,
                         "implementationDigest": implementation_digest, "installationDigest": installation_digest}
        self.entry = entry_monotonic_ns
        self.writer = None
        self.sequence = 0
        self.capture_digest = None
        self.provenance_digest = None
        self.operation_id = None
        self.observed_ns = None
        self.artifacts = []
        self.metadata_bytes = 0
        self.state = "new"

    def elapsed(self):
        value = time.monotonic_ns() - self.entry
        if not 0 <= value <= MAX_SAFE_CLOCK:
            _refuse("WRITER_CLOCK_RANGE")
        return value

    def open(self, plan, *, source_documents=None):
        """Open the fresh root with the authoritative complete compiled plan; emit `initialized`."""
        if self.state != "new":
            _refuse("WRITER_STATE")
        plan_identity = plan.get("digest") if isinstance(plan, dict) else None
        if (not isinstance(plan_identity, dict) or plan_identity.get("algorithm") != "sha256"
                or "sha256:" + str(plan_identity.get("value")) != self.identity["planDigest"]):
            _refuse("WRITER_PLAN_IDENTITY", "RTL_SOURCE_CHANGED")
        digests = None
        if source_documents is not None:
            digests = {str(name): hashlib.sha256(data).hexdigest() for name, data in source_documents}
        parent = self.root.parent
        if not parent.is_dir() or parent.is_symlink():
            _refuse("HARDWARE_ROOT_PARENT_UNAVAILABLE")
        try:
            self.writer = EvidenceStore.open_run(
                self.root, run_id=self.run_id, plan=plan,
                run_envelope={"runId": self.run_id, "openedAt": host_clock(self.elapsed())},
                source_byte_digests=digests, limits=LIMITS, obligations=(),
                clocks={"source": host_clock(self.elapsed())})
        except EvidenceError as error:
            self.state = "refused"
            _refuse("ARGUS_OPEN_REFUSED:" + error.codes[0])
        self.state = "open"
        self._emit("initialized", [])

    def _emit(self, stage, reason_codes):
        if self.sequence >= MAX_PROVIDER_EVENTS:
            _refuse("PROVIDER_EVENT_LIMIT", "RTL_LIMIT_EXCEEDED")
        extension = {**self.identity, "version": EXTENSION_VERSION, "stage": stage,
                     "captureDigest": self.capture_digest, "provenanceDigest": self.provenance_digest,
                     "controlOperationId": self.operation_id, "controlObservedElapsedNs": self.observed_ns,
                     "artifacts": deepcopy(self.artifacts), "reasonCodes": list(reason_codes)}
        try:
            validate_extension(extension)
        except ValueError as error:
            _refuse("EXTENSION_" + str(error))
        sequence = self.sequence + 1
        try:
            self.writer.append_event(
                event_id="hw-event-" + str(sequence), producer_id=PRODUCER_ID, producer_sequence=sequence,
                event_kind="annotation", correlation_id=None, clocks={"source": host_clock(self.elapsed())},
                annotation={"text": ANNOTATION_TEXT}, extensions={NAMESPACE: extension},
            )  # Deliberately no causation_id: no predecessor is asserted across stores.
            self.writer.flush_buffer()
        except EvidenceError as error:
            _refuse("ARGUS_APPEND_REFUSED:" + error.codes[0])
        self.sequence = sequence

    def control_observed(self, operation_id, observed_elapsed_ns):
        """Exactly once per selected owner user intent; retained in every later annotation."""
        if self.state != "open" or self.operation_id is not None:
            _refuse("WRITER_STATE")
        if (type(operation_id) is not str or _ID.fullmatch(operation_id) is None
                or type(observed_elapsed_ns) is not int or not 0 <= observed_elapsed_ns <= MAX_SAFE_CLOCK):
            _refuse("CONTROL_FACT_INVALID")
        self.operation_id, self.observed_ns = operation_id, str(observed_elapsed_ns)
        self._emit("control-observed", [])

    def _place(self, role, data):
        name, limit = FILES[role]
        media_type, schema_version = MEDIA_TYPES[role]
        metadata = role != "trace"  # the optional waveform has its separate 8 MiB cap
        if type(data) is not bytes or not 1 <= len(data) <= limit:
            _refuse("ARTIFACT_LIMIT:" + role, "RTL_LIMIT_EXCEEDED")
        if metadata and self.metadata_bytes + len(data) > METADATA_LIMIT:
            _refuse("METADATA_LIMIT", "RTL_LIMIT_EXCEEDED")
        try:
            with open_write(self.root, self.root / name) as stream:
                if stream.write(data) != len(data):
                    raise SafeIOError("WRITE_FAILED")
            os.chmod(self.root / name, 0o400, follow_symlinks=False)
        except (SafeIOError, OSError, NotImplementedError):
            _refuse("ARTIFACT_WRITE_FAILED:" + role)
        try:
            indexed = self.writer.record_artifact(name, media_type=media_type, schema_version=schema_version,
                                                  role="evidence")
        except EvidenceError as error:
            _refuse("ARGUS_ARTIFACT_REFUSED:" + error.codes[0])
        digest = H(data)
        if (not isinstance(indexed, dict) or "sha256:" + str(indexed.get("sha256")) != digest
                or indexed.get("bytes") != len(data)):
            _refuse("ARTIFACT_INDEX_MISMATCH:" + role)
        if metadata:
            self.metadata_bytes += len(data)
        self.artifacts.append({"artifactId": artifact_id(self.run_id, name, digest), "sha256": digest,
                               "sizeBytes": len(data), "role": role})
        return digest

    def retain(self, *, capture=None, provenance=None, receipt=None, source_provenance=None, trace_status=None,
               trace=None):
        """Place and index settled original bytes; emit `capture-retained` with their facts.

        A waveform is retained only together with its verified native status; a status alone is
        retained for an `unavailable` trace (no admissible waveform).
        """
        if self.state != "open":
            _refuse("WRITER_STATE")
        if (provenance is None) != (receipt is None) or (receipt is None) != (source_provenance is None):
            _refuse("PROVENANCE_MEMBERS_INCOMPLETE")
        if trace is not None and trace_status is None:
            _refuse("TRACE_STATUS_MISSING")
        if capture is not None:
            self.capture_digest = self._place("capture", capture)
        if provenance is not None:
            self._place("build-receipt", receipt)
            self._place("source-provenance", source_provenance)
            self.provenance_digest = self._place("provenance", provenance)
        if trace_status is not None:
            self._place("trace-status", trace_status)
        if trace is not None:
            self._place("trace", trace)
        self._emit("capture-retained", [])

    def finalize(self, reason_codes=()):
        """Emit `run-finalized`, flush and publicly finalize; returns the writer's evidence status."""
        if self.state != "open":
            _refuse("WRITER_STATE")
        codes = []
        for code in reason_codes:
            if code in REASON_CODES and code not in codes and len(codes) < MAX_REASON_CODES:
                codes.append(code)
        self._emit("run-finalized", codes)
        try:
            self.writer.flush_buffer()
            final = self.writer.finalize(finalized_at=host_clock(self.elapsed()))
        except EvidenceError as error:
            _refuse("ARGUS_FINALIZE_REFUSED:" + error.codes[0])
        self.state = "finalized"
        return final.evidence_status

    def abort(self, reason):
        if self.writer is not None and self.state == "open":
            try:
                self.writer.abort(reason=str(reason)[:200])
            except Exception:
                pass
        self.state = "aborted"


# -- settlement hook ------------------------------------------------------------------------------

def _original_member(enrollment, admission, kind):
    _reference, data = enrollment.read_original_member(admission.enrollment_id, kind,
                                                       admission.enrollment_set_digest)
    return data


def trace_members(run):
    """(trace_status bytes|None, trace bytes|None, rtl_trace|None, reason codes) of one settled run.

    Mode `none` retains nothing and claims no cycle. Mode `vcd` retains only a status (and its waveform)
    that the provider verified after release; anything else is RTL_TRACE_UNAVAILABLE.
    """
    if getattr(run, "trace_mode", "none") != "vcd":
        return None, None, None, []
    fact = run.trace
    if fact is None or fact.code is not None or fact.status is None:
        return None, None, {"lastCycle": None, "vcdTimescale": None}, ["RTL_TRACE_UNAVAILABLE"]
    status = fact.status
    if status["status"] == "unavailable" or not fact.trace_data:
        return fact.status_data, None, {"lastCycle": None, "vcdTimescale": None}, ["RTL_TRACE_UNAVAILABLE"]
    codes = ["RTL_TRACE_PARTIAL"] if status["status"] == "partial" else []
    return fact.status_data, fact.trace_data, {"lastCycle": status["lastCycle"], "vcdTimescale": "1 ns"}, codes


def record_settled_run(driver, *, entry_monotonic_ns, studio=None):
    """Write the complete hardware source for one settled `execution.RunDriver`.

    Called from `execution.RunDriver._settle`, after `self.report.state["runtimeStatus"]["execution"]`
    is set and before `self.owner.release_run(...)` / the terminal transition, with
    `entry_monotonic_ns` sampled at backend-task entry. It never raises into the driver; it returns a
    bounded path-free status.
    """
    run = driver.run
    admission = run.admission
    provider = run.provider
    enrollment = provider.enrollment
    execution = driver.report.state.get("runtimeStatus", {}).get("execution", {}) if driver.report else {}
    status = {"sourceId": source_id("hardware-verification", run.run_id), "state": "not-written",
              "provenance": "not-retained", "reason": None}
    writer = None
    try:
        prepared = run.preparation.prepared
        writer = HardwareEvidenceWriter(
            driver.owner.data_root, run_id=run.run_id, snapshot_id=admission.snapshot_id,
            plan_digest=run.identity["planDigest"], input_semantic_digest=run.identity["inputSemanticDigest"],
            implementation_digest=provider.implementation_digest, installation_digest=admission.installation_digest,
            entry_monotonic_ns=entry_monotonic_ns)
        writer.open(prepared.inspection.to_data()["plan"], source_documents=prepared.submission.documents)
        _reason, operation_id, _selected, _deadline = driver.intent.snapshot()
        if operation_id is not None and driver.control_observed is not None:
            writer.control_observed(operation_id, max(0, int(round(driver.control_observed * 1e9)) - entry_monotonic_ns))
        capture = run.capture.data if run.capture is not None and run.capture.data else None
        trace_status, trace, rtl_trace, trace_codes = trace_members(run)
        provenance = receipt = source_prov = None
        baselines = None
        try:
            from .installation import installed_platform_revision

            studio_reason = None
            if studio is None:
                studio, studio_reason = studio_baseline()
            if studio is not None:
                build = enrollment.selected_build
                baselines = {"platform": Baseline(installed_platform_revision(), None), "studio": studio,
                             "reference": Baseline(build["sourceRevision"], None)}
        except (InstallationError, ValueError):
            baselines, studio_reason = None, "PLATFORM_BASELINE_UNAVAILABLE"
        if baselines is None:
            status["provenance"] = "unavailable:" + (studio_reason or "STUDIO_BASELINE_UNAVAILABLE")[:64]
        else:
            try:
                receipt = _original_member(enrollment, admission, "build-receipt")
                source_prov = _original_member(enrollment, admission, "source-provenance")
                build = enrollment.selected_build
                profile = admission.configuration["effectiveConfiguration"]["profile"]
                facts = run.facts()
                provenance = build_provenance(
                    run_id=run.run_id, snapshot_id=admission.snapshot_id,
                    implementation_digest=provider.implementation_digest, baselines=baselines,
                    receipt_bytes=receipt, source_provenance_bytes=source_prov,
                    artifacts={"firmwareDigest": run.identity["firmwareDigest"],
                               "modelDigest": run.identity["modelDigest"],
                               "installationDigest": admission.installation_digest,
                               "rtlSourceDigest": build["rtlSourceDigest"],
                               "functionalConfigDigest": functional_config_digest(profile),
                               "buildReceiptDigest": build["buildReceiptDigest"],
                               "sourceProvenanceDigest": build["referenceProvenanceDigest"]},
                    generated_script_digest=facts["generatedScriptDigest"], launch_digest=facts["launchDigest"],
                    host_final_elapsed_ns=writer.elapsed(), limitations=trace_limitations(rtl_trace),
                    rtl_trace=rtl_trace)
                status["provenance"] = "retained"
            except (InstallationError, HardwareEvidenceError, ValueError, KeyError, TypeError) as error:
                provenance = receipt = source_prov = None
                status["provenance"] = "unavailable:" + getattr(error, "reason", type(error).__name__)[:64]
        writer.retain(capture=capture, provenance=provenance, receipt=receipt, source_provenance=source_prov,
                      trace_status=trace_status, trace=trace)
        if trace is not None or trace_status is not None:
            status["trace"] = "retained" if trace is not None else "status-only"
        elif rtl_trace is not None:
            status["trace"] = "unavailable"
        status["state"] = writer.finalize([*(execution.get("reasonCodes") or ()), *trace_codes])
        # STV-T007 round 3: the exact retained set (role, digest, size) in the run record, outside this root,
        # so readers can bind every member (presence, bytes, nothing more) to what was actually retained.
        status["artifacts"] = [{"role": item["role"], "sha256": item["sha256"], "sizeBytes": item["sizeBytes"]}
                               for item in writer.artifacts]
    except HardwareEvidenceError as error:
        if writer is not None:
            writer.abort(error.reason)
        status.update(state="failed", reason=error.reason[:96])
    except Exception as error:  # an evidence fault never changes the lifecycle outcome
        if writer is not None:
            writer.abort(type(error).__name__)
        status.update(state="failed", reason="WRITER_FAULT:" + type(error).__name__)
    return status


# -- lifecycle source binding for the existing /platform view -----------------------------------

def platform_evidence_binding(provider, run, snapshot):
    """Maestro's original lifecycle source as a `PlatformEvidenceBinding` (read-only, no writer)."""
    from xverse_studio.platform_observability.argus import ArgusBinding
    from xverse_studio.platform_observability.views import PlatformEvidenceBinding
    from xverse_studio.storage.core import Problem

    from .owner import runtime_root_for

    rid = run.get("runId")
    frozen = snapshot.get("providerIdentity") or {}
    if (type(rid) is not str or _ID.fullmatch(rid) is None or run.get("providerId") != PROVIDER_ID
            or frozen.get("providerId") != PROVIDER_ID):
        raise Problem("PLATFORM_SOURCE_UNAVAILABLE", "This run has no admitted platform evidence binding.", 404)
    try:
        data_root, _runtime = runtime_root_for(provider.enrollment)
    except InstallationError:
        raise Problem("PLATFORM_SOURCE_UNAVAILABLE", "The provider runtime root is unavailable.", 404) from None
    root = lifecycle_root(data_root, rid)
    if not os.path.lexists(root):
        raise Problem("PLATFORM_SOURCE_UNAVAILABLE", "Platform evidence is not available yet for this run. Refresh "
                      "after Maestro opens its evidence writer.", 404)
    try:
        binding = ArgusBinding(source_id("lifecycle", rid), root, rid, snapshot["planDigest"])
        return PlatformEvidenceBinding(binding, snapshot["semanticDigest"], PROVIDER_ID,
                                       frozen["installationDigest"], frozen["implementationDigest"])
    except (ValueError, OSError, KeyError, TypeError):
        raise Problem("PLATFORM_SOURCE_CHANGED", "The registered platform evidence root changed.", 409) from None
