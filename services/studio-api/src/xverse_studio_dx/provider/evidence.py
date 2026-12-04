"""`xverse.dx-session/1.0` projection (contracts/evidence-dev.md section 4).

DX-T004 creates the read side: `read_retained` locates the run's dev Argus source in its own per-launch
runtime root (history across roots) and reports pruned/absent roots; `project_session` derives the closed
projection from the Studio run record, the frozen snapshot, the admission (or its tombstone), the live
state and the retained evidence. DX-T006 adds `DevEvidenceWriter` (public `EvidenceStore` writer, namespace
`io.xverse.dx.session` 1.0), `build_provenance` and the integrity read of an existing source through the
public `EvidenceStore.read_run` with every retained artifact re-hashed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import time

PROVIDER_ID = "renode.verilator.dev"
ACTIVE = {"requested", "preparing", "ready", "running", "paused", "stopping", "reconciling", "unknown"}
TERMINAL = {"stopped", "failed"}
CLEANUP_FROM_RECORD = {"not_started": "not_started", "in_progress": "in-progress", "complete": "not-acquired",
                       "failed": "failed", "unknown": "unknown"}
DEBUG_LIMITATION = ("Commands issued through GDB were not captured; observations reflect state after any "
                    "developer changes.")
MAX_REASON_CODES = 16


def source_id(run_id: str) -> str:
    return "dx-" + hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:32]


@dataclass
class RetainedDevEvidence:
    """Facts read from the run's retained dev source; DX-T006 fills the event fields."""

    root_available: bool
    pruned: bool = False
    source_present: bool = False
    integrity: str = "unavailable"          # valid | invalid | unavailable
    initialized: bool = False
    finalized: bool = False
    cleanup: str | None = None
    stop_reason: str | None = None
    reason_codes: list = field(default_factory=list)
    last_attach: dict | None = None
    observation_words: dict | None = None
    observation_status: str | None = None  # observed | integrity-invalid | None


def _pruned_names(data_root: Path) -> set[str]:
    try:
        value = json.loads((Path(data_root) / "dx" / "pruned-roots.json").read_text(encoding="utf-8"))
        return {entry["name"] for entry in value.get("entries", []) if isinstance(entry, dict)}
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        return set()


def runtime_root_path(data_root: Path, name: str) -> Path:
    return Path(data_root) / "platform-runtime" / PROVIDER_ID / name


def read_retained(data_root, run: dict) -> RetainedDevEvidence | None:
    """None when the run names no runtime root; otherwise the located evidence facts."""
    name = run.get("dxRuntimeRootName")
    if not isinstance(name, str) or "/" in name or name in ("", ".", ".."):
        return None
    root = runtime_root_path(data_root, name)
    if name in _pruned_names(data_root) or not root.is_dir() or root.is_symlink():
        return RetainedDevEvidence(root_available=False, pruned=True)
    source = root / (run["runId"] + ".dx.argus")
    retained = RetainedDevEvidence(root_available=True, source_present=os.path.lexists(source))
    if retained.source_present:
        _evidence_facts(source, run, retained)
    return retained


def _hdk_from_snapshot(snapshot: dict) -> dict:
    from . import dev_xdl

    result = {"hdkId": None, "version": None}
    try:
        found = dev_xdl.locate(snapshot["documents"])
        uri = found["deployment"][1]["spec"]["artifacts"][2]["sourceRef"]
        prefix = "urn:xverse:virtual-hdk:"
        if isinstance(uri, str) and uri.startswith(prefix):
            hdk_id, _, version = uri[len(prefix):].rpartition(":")
            result = {"hdkId": hdk_id, "version": version}
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    return result


def project_session(run: dict, snapshot: dict, admission: dict | None, live, retained: RetainedDevEvidence | None,
                    *, limitations: list[str], dispatch_code: str | None = None) -> dict:
    """Closed projection; field rules of evidence-dev.md section 4."""
    configuration = snapshot.get("configuration") or {}
    private = configuration.get("effectiveConfiguration") or {}
    session = private.get("session") or {}
    kind = run.get("dxSessionKind") or session.get("kind") or "run"
    state = run["state"]
    active = state in ACTIVE
    reasons: list[str] = []

    def add(code):
        if code and code not in reasons and len(reasons) < MAX_REASON_CODES:
            reasons.append(code)

    refused_at_dispatch = run.get("reason") == "PROVIDER_TASK_PREPARATION_FAILED"
    if refused_at_dispatch:
        add(dispatch_code or "DX_DISPATCH_REFUSED")
    if retained is not None and retained.pruned:
        add("DX_RUNTIME_ROOT_PRUNED")
    if retained is not None:
        for code in retained.reason_codes:
            add(code)
        if retained.source_present and retained.integrity == "invalid":
            add("DX_EVIDENCE_INVALID")
    if live is not None:
        for code in live.reason_codes:
            add(code)

    if live is not None and active:
        readiness = {"status": live.readiness, "reason": reasons[0] if live.readiness == "failed" and reasons else None}
    elif active:
        readiness = {"status": "pending", "reason": None}
    elif retained is not None and retained.initialized:
        readiness = {"status": "ended", "reason": None}
    else:
        readiness = {"status": "failed", "reason": reasons[0] if reasons else run.get("reason")}
        if readiness["reason"] is not None and not readiness["reason"].replace("_", "").isalnum():
            readiness["reason"] = None

    if kind == "run":
        observed = "not-applicable"
    elif live is not None and active:
        observed = live.attach_state
    elif active:
        observed = "not-started"
    else:
        observed = (retained.last_attach or {}).get("state") if retained and retained.last_attach else "closed"
    counters = {"rejectedConnections": 0, "refusedMmioReads": 0, "unsupportedPackets": 0}
    if live is not None:
        counters = {"rejectedConnections": live.rejected, "refusedMmioReads": live.refused_mmio,
                    "unsupportedPackets": getattr(live, "unsupported", 0)}
    elif retained is not None and retained.last_attach:
        counters = {"rejectedConnections": retained.last_attach.get("rejected", 0),
                    "refusedMmioReads": retained.last_attach.get("refusedMmio", 0),
                    "unsupportedPackets": retained.last_attach.get("unsupported", 0)}
    attach = None
    if (live is not None and active and kind == "debug" and live.readiness == "ready"
            and live.attach_state == "listening" and live.socket_path):
        attach = {"transport": "unix", "socketPath": live.socket_path, "workspaceKey": live.workspace_key}

    if live is not None and active:
        cleanup = live.cleanup if live.cleanup != "not_started" else CLEANUP_FROM_RECORD.get(run.get("cleanup"),
                                                                                             "not_started")
    elif retained is not None and retained.cleanup in ("released", "failed", "unknown"):
        cleanup = retained.cleanup
    else:
        cleanup = CLEANUP_FROM_RECORD.get(run.get("cleanup"), "unknown")

    if active:
        observation = {"status": "pending", "phase": None, "words": None, "mmio": "not-read"}
    elif retained is not None and retained.observation_status in ("observed", "integrity-invalid"):
        observation = {"status": retained.observation_status, "phase": "after-run" if kind == "run" else "at-stop",
                       "words": retained.observation_words if retained.observation_status == "observed" else None,
                       "mmio": "not-read"}
    else:
        observation = {"status": "unavailable", "phase": None, "words": None, "mmio": "not-read"}

    if retained is None or not retained.root_available:
        integrity = "unavailable"
    elif retained.source_present:
        integrity = retained.integrity
    else:
        integrity = "unavailable"
    evidence = {"sourceId": source_id(run["runId"]) if retained is not None and retained.source_present else None,
                "status": "pending" if active else ("complete" if retained is not None and retained.finalized
                                                    else "incomplete"),
                "integrity": integrity}

    budget = session.get("wallTimeoutSeconds") if kind == "run" else session.get("leaseSeconds")
    firmware_source = (admission or {}).get("source") or {"commit": None, "dirty": None, "dirtyDiffDigest": None}
    hdk = _hdk_from_snapshot(snapshot)
    stop_reason = (live.stop_reason if live is not None and active else
                   retained.stop_reason if retained is not None else None)
    return {
        "schemaVersion": "xverse.dx-session/1.0", "runId": run["runId"], "projectId": run["projectId"],
        "snapshotId": run["snapshotId"], "providerId": PROVIDER_ID, "lane": "developer",
        "evidenceScope": "exploratory_developer", "sessionKind": kind, "state": state,
        "ownerGeneration": run.get("dxOwnerGeneration"),
        "firmware": {"admissionId": (admission or {}).get("admissionId") or run.get("dxFirmwareAdmissionId"),
                     "sha256": private.get("firmwareSha256"),
                     "sizeBytes": (admission or {}).get("sizeBytes"),
                     "source": {key: firmware_source.get(key) for key in ("commit", "dirty", "dirtyDiffDigest")}},
        "hdk": {"hdkId": hdk["hdkId"], "version": hdk["version"], "manifestDigest": private.get("hdkManifestDigest"),
                "modelSha256": private.get("modelSha256"), "installationDigest": configuration.get("installationDigest")},
        "readiness": readiness,
        "debug": {"requested": "attach-allowed" if kind == "debug" else "none", "observed": observed, **counters,
                  "mmioPolicy": "not-applicable" if kind == "run" else session.get("mmioDebuggerReads", "refuse"),
                  "attach": attach, "cpuState": "not-observed"},
        "lease": {"budgetSeconds": budget,
                  "remainingSeconds": live.lease_remaining_seconds if live is not None and active else None,
                  "attachTimeoutSeconds": session.get("attachTimeoutSeconds") if kind == "debug" else None},
        "stopReason": stop_reason, "cleanup": cleanup, "observation": observation,
        "assessment": {"firmwareVerdict": "not_assessed", "caseAssessment": "not_assessed"},
        "evidence": evidence, "reasonCodes": reasons,
        "limitations": list(limitations) + ([DEBUG_LIMITATION] if kind == "debug" else []),
        "runtimeRootName": run.get("dxRuntimeRootName"),
    }


# -- DX-T006: the dev Argus writer (evidence-dev.md sections 1-3) and the integrity read ---------------

NAMESPACE = "io.xverse.dx.session"
EXTENSION_VERSION = "1.0"
PRODUCER_ID = PROVIDER_ID
ANNOTATION_TEXT = "Developer session observation"
HOST_DOMAIN = "host-monotonic-elapsed"
STAGES = ("initialized", "attach-observed", "stop-observed", "run-finalized")
MAX_PROVIDER_EVENTS = 120
MAX_ATTACH_EVENTS = 64
MAX_SAFE_CLOCK = 2 ** 53 - 1
SOURCE_SUFFIX = ".dx.argus"
ARTIFACTS = {"observation": ("dx-observation.json", "application/json", 4096),
             "provenance": ("dx-provenance.json", "application/json", 65536),
             "session-log": ("dx-session-log.txt", "text/plain", 65536)}
COMPLETENESS_CODES = ("ARGUS2-CAUSAL-UNRESOLVED", "ARGUS2-LOSS-KNOWN-DROP", "ARGUS2-LOSS-DEGRADED-INTERVAL",
                      "ARGUS2-LOSS-INVALID-INTERVAL")
PROVENANCE_LIMITATIONS = (
    "Exploratory developer lane: observations only, never a firmware verdict or case assessment.",
    "Requested virtual duration is a request, not a sampled simulation timestamp; no RTL cycle was measured.",
    "Host elapsed time is backend monotonic time from backend-task entry, including cleanup.",
    "Commands issued through GDB were relayed, not captured.",
)


class DevEvidenceError(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _limits():
    from xverse.argus import EvidenceLimits

    return EvidenceLimits(max_events=128, max_event_bytes=8192, max_id_length=128, max_text_length=256,
                          max_payload_bytes=4096, max_artifacts=16, max_obligations=16, max_diagnostic_count=128,
                          max_manifest_bytes=262144, max_causal_index_entries=256, max_read_records=128)


def _host_clock(value):
    return {"domain": HOST_DOMAIN, "unit": "ns", "value": value}


def source_root(runtime_root: Path, run_id: str) -> Path:
    return Path(runtime_root) / (run_id + SOURCE_SUFFIX)


class DevEvidenceWriter:
    """One provider-owned public Argus writer per dev session (`<RR>/<runId>.dx.argus`).

    `open(plan)` (stage `initialized` only when the session became ready) -> `attach_observed` (<= 64) ->
    `stop_observed` -> `retain` (observation, provenance, session log) -> `finalize(cleanup, codes)`
    (stage `run-finalized`, then the public finalize). Any failure aborts the writer; the reader then
    reports the source incomplete, never retained.
    """

    def __init__(self, data_root, runtime_root, *, run_id, snapshot_id, plan_digest, input_semantic_digest,
                 entry_monotonic_ns):
        self.data_root = Path(data_root)
        self.root = source_root(runtime_root, run_id)
        self.run_id = run_id
        self.source_id = source_id(run_id)
        self.identity = {"runId": run_id, "snapshotId": snapshot_id, "planDigest": plan_digest,
                         "inputSemanticDigest": input_semantic_digest, "providerId": PROVIDER_ID,
                         "providerVersion": "0.1.0"}
        self.entry = entry_monotonic_ns
        self.writer = None
        self.sequence = 0
        self.attach_events = 0
        self.attach_truncated = False
        self.artifacts = []
        self.state = "new"

    def elapsed(self):
        value = time.monotonic_ns() - self.entry
        if not 0 <= value <= MAX_SAFE_CLOCK:
            raise DevEvidenceError("WRITER_CLOCK_RANGE")
        return value

    def open(self, plan, *, ready=True, source_documents=None):
        from xverse.argus import EvidenceError, EvidenceStore

        if self.state != "new":
            raise DevEvidenceError("WRITER_STATE")
        digests = None
        if source_documents is not None:
            digests = {str(name): hashlib.sha256(data).hexdigest() for name, data in source_documents}
        if not self.root.parent.is_dir() or self.root.parent.is_symlink():
            raise DevEvidenceError("RUNTIME_ROOT_UNAVAILABLE")
        try:
            self.writer = EvidenceStore.open_run(
                self.root, run_id=self.run_id, plan=plan,
                run_envelope={"runId": self.run_id, "openedAt": _host_clock(self.elapsed())},
                source_byte_digests=digests, limits=_limits(), obligations=(),
                clocks={"source": _host_clock(self.elapsed())})
        except EvidenceError as error:
            self.state = "refused"
            raise DevEvidenceError("ARGUS_OPEN_REFUSED:" + error.codes[0]) from None
        self.state = "open"
        if ready:
            self._emit("initialized", {})

    def _emit(self, stage, data):
        from xverse.argus import EvidenceError

        if self.sequence >= MAX_PROVIDER_EVENTS:
            raise DevEvidenceError("PROVIDER_EVENT_LIMIT")
        extension = {**self.identity, "version": EXTENSION_VERSION, "stage": stage, "data": data}
        sequence = self.sequence + 1
        try:
            self.writer.append_event(
                event_id="dx-event-" + str(sequence), producer_id=PRODUCER_ID, producer_sequence=sequence,
                event_kind="annotation", correlation_id=None, clocks={"source": _host_clock(self.elapsed())},
                annotation={"text": ANNOTATION_TEXT}, extensions={NAMESPACE: extension})
            self.writer.flush_buffer()
        except EvidenceError as error:
            raise DevEvidenceError("ARGUS_APPEND_REFUSED:" + error.codes[0]) from None
        self.sequence = sequence

    def attach_observed(self, state, sequence, rejected, refused_mmio, unsupported, elapsed_ns):
        if self.state != "open":
            raise DevEvidenceError("WRITER_STATE")
        if self.attach_events >= MAX_ATTACH_EVENTS:
            self.attach_truncated = True
            return
        self.attach_events += 1
        self._emit("attach-observed", {"state": state, "sequence": sequence, "rejected": rejected,
                                       "refusedMmio": refused_mmio, "unsupported": unsupported,
                                       "observedElapsedNs": str(int(elapsed_ns))})

    def stop_observed(self, stop_reason, elapsed_ns):
        if self.state != "open":
            raise DevEvidenceError("WRITER_STATE")
        self._emit("stop-observed", {"stopReason": stop_reason, "observedElapsedNs": str(int(elapsed_ns))})

    def _place(self, role, data):
        from xverse.argus import EvidenceError
        from xverse_studio.security.managed_io import SafeIOError, open_write

        name, media, limit = ARTIFACTS[role]
        if type(data) is not bytes or not 1 <= len(data) <= limit:
            raise DevEvidenceError("ARTIFACT_LIMIT:" + role)
        try:
            with open_write(self.root, self.root / name) as stream:
                if stream.write(data) != len(data):
                    raise SafeIOError("WRITE_FAILED")
            os.chmod(self.root / name, 0o400, follow_symlinks=False)
        except (SafeIOError, OSError, NotImplementedError):
            raise DevEvidenceError("ARTIFACT_WRITE_FAILED:" + role) from None
        try:
            indexed = self.writer.record_artifact(name, media_type=media, schema_version="1.0", role="evidence")
        except EvidenceError as error:
            raise DevEvidenceError("ARGUS_ARTIFACT_REFUSED:" + error.codes[0]) from None
        value = "sha256:" + hashlib.sha256(data).hexdigest()
        if (not isinstance(indexed, dict) or "sha256:" + str(indexed.get("sha256")) != value
                or indexed.get("bytes") != len(data)):
            raise DevEvidenceError("ARTIFACT_INDEX_MISMATCH:" + role)
        self.artifacts.append({"name": name, "role": role, "sha256": value, "sizeBytes": len(data)})
        return value

    def retain(self, observation: bytes | None, provenance: bytes, *, session_log: bytes | None = None):
        if self.state != "open":
            raise DevEvidenceError("WRITER_STATE")
        if observation:
            self._place("observation", observation)
        if session_log:
            self._place("session-log", session_log[:ARTIFACTS["session-log"][2]])
        self._place("provenance", provenance)

    def finalize(self, cleanup, reason_codes):
        from xverse.argus import EvidenceError

        if self.state != "open":
            raise DevEvidenceError("WRITER_STATE")
        codes = []
        for code in reason_codes:
            if code not in codes and len(codes) < 16:
                codes.append(code)
        self._emit("run-finalized", {"cleanup": cleanup, "reasonCodes": codes,
                                     "attachEventsTruncated": self.attach_truncated,
                                     "artifacts": list(self.artifacts)})
        try:
            self.writer.flush_buffer()
            final = self.writer.finalize(finalized_at=_host_clock(self.elapsed()))
        except EvidenceError as error:
            raise DevEvidenceError("ARGUS_FINALIZE_REFUSED:" + error.codes[0]) from None
        self.state = "finalized"
        return final.evidence_status

    def abort(self, reason):
        if self.writer is not None and self.state == "open":
            try:
                self.writer.abort(reason=str(reason)[:200])
            except Exception:
                pass
        self.state = "aborted"


def build_provenance(driver, facts, writer) -> bytes:
    """`xverse.dx-provenance/1.0` (evidence-dev.md section 2): no path, socket, secret or content bytes."""
    from xverse_studio.providers.renode_verilator.evidence import studio_baseline

    run = driver.run
    provider = run.provider
    enrollment = provider.enrollment
    configuration = run.configuration
    record = None
    store = provider.firmware_store
    try:
        record = store.find(run.admission.firmware_admission_id) if store is not None else None
    except Exception:
        record = None
    baseline, reason = studio_baseline()
    log_digest = None if run.session_log is None else "sha256:" + hashlib.sha256(run.session_log).hexdigest()
    session = dict(run.session)
    ready_ns = None if run.ready_at is None else max(0, int(run.ready_at * 1e9) - driver.entry_monotonic_ns)
    value = {
        "schemaVersion": "xverse.dx-provenance/1.0", "runId": run.run_id, "snapshotId": run.admission.snapshot_id,
        "planDigest": run.identity["planDigest"], "inputSemanticDigest": run.identity["inputSemanticDigest"],
        "installationDigest": run.admission.installation_digest,
        "implementationDigest": provider.implementation_digest,
        "policyDigest": configuration.get("policyDigest"), "runtimeRootName": provider.runtime_root.name,
        "firmware": {"admissionId": run.admission.firmware_admission_id, "sha256": run.identity["firmwareDigest"],
                     "sizeBytes": (record or {}).get("sizeBytes"),
                     "source": (record or {}).get("source") or {"commit": None, "dirty": None,
                                                                "dirtyDiffDigest": None}},
        "hdk": {"hdkId": enrollment.identity.hdk_id, "version": enrollment.identity.version,
                "manifestDigest": enrollment.identity.manifest_digest, "modelSha256": enrollment.identity.model_sha256,
                "derivedFrom": enrollment.manifest.get("derivedFrom")},
        "runtime": {"renodeVersion": enrollment.runtime.get("renodeVersion"),
                    "archiveSha256": enrollment.runtime.get("archiveSha256"),
                    "apphostSha256": enrollment.runtime.get("apphostSha256"),
                    "closureDigest": enrollment.runtime.get("closureDigest")},
        "sandbox": {"bwrapSha256": provider.policy.bwrap_sha256},
        "generatedScriptDigest": facts.get("generatedScriptDigest"), "launchDigest": facts.get("launchDigest"),
        "sessionLogDigest": log_digest, "sessionKind": run.kind,
        "sessionParameters": {key: value for key, value in session.items() if key != "workspaceKey"},
        "mmioPolicy": session.get("mmioDebuggerReads", "not-applicable") if run.kind == "debug" else "not-applicable",
        "studioBaseline": baseline.data() if baseline is not None else {"unavailable": reason},
        "clocks": {"host": {"domain": HOST_DOMAIN, "unit": "ns", "origin": "backend-task-entry", "readyNs": ready_ns,
                            "endNs": writer.elapsed()},
                   "virtual": {"requestedNs": session.get("virtualDurationNs"), "observed": False},
                   "rtl": {"configuredHz": 1000000, "observed": False}},
        "debuggerCommandStream": "not-captured", "limitations": list(PROVENANCE_LIMITATIONS),
    }
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")
    if len(data) > ARTIFACTS["provenance"][2]:
        raise DevEvidenceError("PROVENANCE_LIMIT")
    return data


ARTIFACT_NAMES = frozenset(spec[0] for spec in ARTIFACTS.values())


def _read_member(root: Path, entry: dict, limit: int) -> bytes | None:
    if entry.get("path") not in ARTIFACT_NAMES:  # one fixed component only (review X6-10)
        return None
    try:
        descriptor = os.open(root / entry["path"], os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except (OSError, KeyError, TypeError):
        return None
    try:
        data = os.read(descriptor, limit + 1)
    finally:
        os.close(descriptor)
    return data


def _evidence_facts(root: Path, run: dict, retained: RetainedDevEvidence) -> RetainedDevEvidence:
    """Fill the retained facts from the public reader; never raises (integrity says what failed)."""
    from xverse.argus import EvidenceStore

    try:
        reader = EvidenceStore.read_run(root, limits=_limits())
    except Exception:
        retained.integrity = "invalid"
        return retained
    manifest = reader.manifest or {}
    codes = {item.code for item in reader.diagnostics}
    valid = bool(manifest) and manifest.get("runId") == run["runId"] and not (codes - set(COMPLETENESS_CODES))
    finalized_artifacts = None
    try:
        records = reader.records()
    except Exception:
        records = []
        valid = False
    for record in records:
        extension = (record.get("extensions") or {}).get(NAMESPACE)
        if not isinstance(extension, dict) or extension.get("runId") != run["runId"]:
            valid = False
            continue
        stage, data = extension.get("stage"), extension.get("data") or {}
        if stage == "initialized":
            retained.initialized = True
        elif stage == "attach-observed":
            retained.last_attach = {key: data.get(key) for key in ("state", "rejected", "refusedMmio", "unsupported")}
        elif stage == "stop-observed":
            retained.stop_reason = data.get("stopReason")
        elif stage == "run-finalized":
            retained.finalized = True
            retained.cleanup = data.get("cleanup")
            retained.reason_codes = [code for code in data.get("reasonCodes") or [] if isinstance(code, str)]
            finalized_artifacts = data.get("artifacts") or []
    entries = {entry.get("path"): entry for entry in manifest.get("artifacts") or [] if isinstance(entry, dict)}
    # Review X6-10: the manifest's artifacts and those named by run-finalized must be the same known set.
    if set(entries) - ARTIFACT_NAMES:
        valid = False
    if finalized_artifacts is not None:
        named = {item.get("name") for item in finalized_artifacts if isinstance(item, dict)}
        if named != set(entries) or len(named) != len(finalized_artifacts):
            valid = False
    for name, (_media, _kind, limit) in ((ARTIFACTS[role][0], (ARTIFACTS[role][1], role, ARTIFACTS[role][2]))
                                         for role in ARTIFACTS):
        entry = entries.get(name)
        if entry is None:
            continue
        data = _read_member(root, entry, limit)
        intact = (data is not None and len(data) == entry.get("bytes")
                  and hashlib.sha256(data).hexdigest() == entry.get("sha256"))
        if finalized_artifacts is not None and not any(
                item.get("name") == name and item.get("sha256") == "sha256:" + str(entry.get("sha256"))
                for item in finalized_artifacts):
            intact = False
        if not intact:
            valid = False
        if name == "dx-observation.json":
            if intact:
                try:
                    words = json.loads(data)["words"]
                    retained.observation_words = {key: words[key] for key in
                                                  ("verdictWord", "irqCount", "mailboxResult", "stage")}
                    retained.observation_status = "observed"
                except (ValueError, KeyError, TypeError):
                    retained.observation_status = "integrity-invalid"
                    valid = False
            else:
                retained.observation_status = "integrity-invalid"
    retained.integrity = "valid" if valid else "invalid"
    return retained
