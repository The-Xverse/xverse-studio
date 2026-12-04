"""Installed `renode.verilator` binding: descriptor, readiness, admission and host permit.

Platform 024 design section 7 and contracts/runtime-and-evidence.md ("Installed descriptor and
native authority"). The binding has the existing installed-provider shape (`descriptor`,
`readiness`, `controls`, `installation`, `prepare_backend_task`, `run_metadata`,
`close_backend_owner`, `platform_evidence_binding`) and reuses generic Studio run dispatch. It does
not subclass the automotive adapter.

Everything here is read-only admission: it maps frozen XDL through the finite public preparation in
`preparation.py`, rechecks the current independent enrollment and creates a `HostExecutionPermit`
only for an admission this binding produced from the backend-owned start request. Native
acquisition belongs to the persistent owner in `owner.py` (STV-T004), which runs the one direct Renode
child through the public Maestro lifecycle; a build without that module refuses dispatch after
admission and before any acquisition.

Owner seam (implemented by `owner.py`): `RenodeVerilatorOwner(provider)` with `prepare_task(root,
admission) -> BackendTask`, `assert_available()`, `claims_used() -> int` and `close() -> bool`.
Evidence seam (implemented by `evidence.py`): `platform_evidence_binding(provider, run, snapshot)`.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import importlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import threading
import time

from xverse.maestro.execution import ExecutionInputError, HostExecutionPermit

from xverse_studio.providers.reference_control import CONTROL_STATES
from xverse_studio.storage.core import Problem, digest

from .installation import CONTRACT_REF, PROVIDER_ID, PROVIDER_VERSION, InstallationError, bytes_digest, read_file
from .preparation import (
    LOGICAL_UNITS,
    PHASES,
    TARGET_ID,
    AdmissionRefusal,
    RenodeVerilatorInputs,
    host_id_for,
    map_sources,
    prepare_snapshot,
    private_config_bytes,
    private_configuration,
    schema_pins,
)

EVIDENCE_SCOPE = "firmware_rtl_reference"
MAX_CLAIMS = 128
MAX_REQUEST_BYTES = 16 * 1024 * 1024
PERMIT_APPROVAL = "renode.verilator:authenticated-start:{operation}:{installation}"
STATUS = {"RTL_PROFILE_UNSUPPORTED": 422, "RTL_INSTALLATION_UNAVAILABLE": 409, "RTL_INSTALLATION_CHANGED": 409,
          "RTL_ARTIFACT_MISMATCH": 409, "RTL_OWNER_BUSY": 409, "RTL_OWNER_RECOVERY_REQUIRED": 409,
          "RTL_RUN_ROOT_FULL": 409, "RTL_SOURCE_CHANGED": 409, "RTL_LIMIT_EXCEEDED": 413,
          "RTL_FRESH_RUN_REQUIRED": 409}
REMEDIATION = {
    "RTL_PROFILE_UNSUPPORTED": "Restore the exact reference resources; only the documented case, trace and enrolled "
                               "artifact leaves and metadata.description may differ.",
    "RTL_ARTIFACT_MISMATCH": "Apply one complete build tuple from the current enrolled inventory to the Deployment and "
                             "Scenario, then preflight again.",
    "RTL_INSTALLATION_CHANGED": "Restore the enrolled host inputs or restart the backend to re-enroll explicitly.",
    "RTL_INSTALLATION_UNAVAILABLE": "Verify the native enrollment on this host, then preflight again.",
    "RTL_OWNER_BUSY": "Wait for the active run to finish or stop it, then preflight again.",
    "RTL_OWNER_RECOVERY_REQUIRED": "Retain claims and evidence; use explicit host maintenance before another run.",
    "RTL_RUN_ROOT_FULL": "The provider run root holds 128 retained claims; no automatic deletion or rotation exists.",
    "RTL_SOURCE_CHANGED": "Preflight again from the current sources.",
    "RTL_LIMIT_EXCEEDED": "Reduce the request to the documented bounds.",
    "RTL_FRESH_RUN_REQUIRED": "The native owner admitted its maximum number of dispatches for this backend "
                              "lifetime; restart the backend (earlier claims then need explicit host maintenance).",
}
LIMITATIONS = [
    "Reference-only M55/APB3 contract on Linux x86_64; no other SoC, user IP, cycle accuracy or Palladium equivalence.",
    "Execution is a single direct Renode process owned by the native backend; no pause, step, reset or live writes.",
    "Firmware verdict and case assessment are distinct from lifecycle, cleanup and integrity outcomes.",
    "After a backend restart, earlier claims fence new runs until each is retired by explicit host maintenance "
    "through the public SDK recovery retirement; M1 has no Studio surface for it and capacity is never restored.",
]


def _optional(name):
    """An allowlisted sibling module of a later task, or None while it is not installed."""
    qualified = __package__ + "." + name
    try:
        return importlib.import_module(qualified)
    except ModuleNotFoundError as error:
        if error.name != qualified:
            raise
        return None


_STAGING_PATH = re.compile(r"/[A-Za-z0-9_./-]+")


def staging_path_check(enrollment):
    """`(safe, reason)` for the provider-owned run staging root (contract note R5R2-03, STV-T007).

    The trace-capable adapter writes only into a private command directory reached without any
    symbolic-link component, matching `^[A-Za-z0-9_./-]+$` and outside the Renode runtime root; otherwise
    native tracing is silently unavailable. Every existing component is checked with lstat (never
    followed); components the owner creates later are created beneath this verified prefix. Read-only.
    """
    from .owner import runtime_root_for

    try:
        _data_root, runtime = runtime_root_for(enrollment)
    except InstallationError:
        return False, "STAGING_ROOT_UNRESOLVED"
    staging = runtime / "staging"
    if not staging.is_absolute() or _STAGING_PATH.fullmatch(str(staging)) is None or {".", ".."} & set(staging.parts):
        return False, "STAGING_PATH_CHARACTERS"
    current = Path(staging.anchor)
    for part in staging.parts[1:]:
        current = current / part
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            break
        except OSError:
            return False, "STAGING_PATH_UNREADABLE"
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            return False, "STAGING_PATH_SYMLINK"
    try:
        renode_root = Path(enrollment.renode_root)
    except (AttributeError, KeyError, TypeError):
        return False, "STAGING_ROOT_UNRESOLVED"
    if staging == renode_root or staging.is_relative_to(renode_root):
        return False, "STAGING_INSIDE_RUNTIME"
    return True, None


def _diagnostic(code, reason, message):
    return {"code": code, "severity": "error", "reason": reason, "message": message,
            "remediation": REMEDIATION.get(code, "")}


@dataclass(frozen=True)
class RenodeVerilatorAdmission:
    """Current admission of one backend-owned start request; not itself an execution permit."""

    run_id: str
    operation_id: str
    snapshot_id: str
    configuration: dict
    preparation: object
    installation_digest: str
    enrollment_set_digest: str
    enrollment_id: str
    # H(request.json bytes) as admitted; the owner's later re-read must reproduce it (review T9R2-04).
    request_digest: str


class RenodeVerilatorProvider:
    """Installed-provider binding over one frozen, independently verified `Enrollment`."""

    provider_id = PROVIDER_ID
    provider_version = PROVIDER_VERSION
    controls = ("stop", "cancel")

    @property
    def reruns_enabled(self):
        """STV-T009: true exactly when the installed fresh-run owner provides the frozen rerun contract."""
        return getattr(_optional("owner"), "RERUN_CONTRACT", None) is not None

    def __init__(self, enrollment):
        self.enrollment = enrollment
        self.installation = enrollment.installation_record()
        self.inputs = RenodeVerilatorInputs(enrollment)
        self.implementation_digest = enrollment.implementation_digest
        self.host_id = host_id_for(enrollment.installation_digest)
        try:
            self.schema_pins = schema_pins()
        except AdmissionRefusal:
            self.schema_pins = None
        self._owner = None
        self._lock = threading.RLock()
        self._admissions = {}

    # -- bounded descriptor -----------------------------------------------------------

    def _latched(self):
        """(code, reason) once current admission is latched unavailable, else None (bounded trust-file read)."""
        try:
            self.enrollment.check_trust_record()
        except InstallationError as error:
            return error.code, error.reason
        return None

    def descriptor(self):
        def record(kind):
            return {"kind": kind, "targetClass": "process",
                    "legalStates": ["ready"] if kind == "start" else list(CONTROL_STATES[kind]),
                    "parametersSchema": {"type": "object", "properties": {}, "additionalProperties": False},
                    "authorityRequirements": ["native-backend-owned", "exclusive-reference-installation"],
                    "physicalEffects": False, "maxDurationSeconds": 30}

        operations = ["start", *self.controls]
        latched = self._latched()
        blocked = {"blockedReasons": [{
            "code": latched[0], "reason": latched[1],
            "message": "An observed change latched the enrolled reference installation unavailable; restore the "
                       "enrolled host inputs and restart the backend to re-enroll explicitly."}]} if latched else {}
        return {
            "providerId": PROVIDER_ID, "providerVersion": PROVIDER_VERSION, "contractVersion": "1.0",
            "discoveryVersion": "1.0", "name": "Renode + Verilator M55/APB3 reference", "maturity": "prototype",
            "available": latched is None,
            "hostCompatible": platform.system() == "Linux" and platform.machine() == "x86_64",
            "supportedHostOS": ["Linux"], "architectures": ["x86_64"],
            "evidenceScope": EVIDENCE_SCOPE, "implementationDigest": self.implementation_digest,
            "installationDigest": self.enrollment.installation_digest,
            "realizationClasses": ["simulated"], "targetClasses": ["process"], "hostExecutionClass": "native-process",
            "supportedXdlVersions": ["xverse.io/xdl/v1alpha1"], "clockDomains": ["host-monotonic"],
            "operations": operations, "capabilityRecords": [record(kind) for kind in operations],
            "limits": {"maxDurationSeconds": 30, "maxConcurrentRuns": 1, "maxStartupSeconds": 10,
                       "maxCleanupSeconds": 5, "maxRetainedClaims": MAX_CLAIMS},
            "limitations": list(LIMITATIONS),
            "hardwareVerification": self.enrollment.hardware_verification(),
            **self._rerun_contract(),
            **blocked,
        }

    def _rerun_contract(self):
        """`rerunContract` from the fresh-run owner (STV-T009); absent without that owner implementation."""
        contract = getattr(_optional("owner"), "RERUN_CONTRACT", None)
        return {"rerunContract": deepcopy(contract)} if contract is not None else {}

    # -- pure source mapping and current admission ------------------------------------

    def admitted_configuration(self, documents, compiled=None):
        """Frozen Studio configuration for exact sources; raises `AdmissionRefusal`."""
        mapped = map_sources(documents, self.enrollment, compiled=compiled)
        private = mapped.private_config
        return {"providerId": PROVIDER_ID, "contractRef": CONTRACT_REF, "physicalEffects": False,
                "effectiveConfiguration": private,
                "effectiveConfigurationDigest": bytes_digest(private_config_bytes(private)),
                "installationDigest": self.enrollment.installation_digest,
                "implementationDigest": self.implementation_digest,
                "enrollmentSetDigest": self.enrollment.enrollment_set_digest,
                "enrollmentId": mapped.enrolled_build["enrollmentId"]}

    def configuration(self, documents, compiled):
        """Authoring preview: the same finite mapping, or None when unsupported; no host contact."""
        try:
            return self.admitted_configuration(documents, compiled)
        except AdmissionRefusal:
            return None

    def verify_installation(self, *, deadline=None):
        """Full current recheck of the enrolled bytes, trust record, runtime and implementation.

        `deadline` is an optional callback run between bounded hash chunks (the startup budget check).
        """
        if self.schema_pins is None:
            raise AdmissionRefusal("RTL_INSTALLATION_UNAVAILABLE", "PROFILE_SCHEMA_UNAVAILABLE")
        try:
            self.enrollment.verify_current(deadline=deadline)
        except InstallationError as error:
            raise AdmissionRefusal(error.code, error.reason) from None
        for pin in self.schema_pins:
            try:
                pin.verify()
            except ExecutionInputError:
                raise AdmissionRefusal("RTL_INSTALLATION_CHANGED", "PROFILE_SCHEMA_CHANGED") from None

    def _owner_instance(self):
        module = _optional("owner")
        if module is None:
            return None
        with self._lock:
            if self._owner is None:
                self._owner = module.RenodeVerilatorOwner(self)
            return self._owner

    def claims_used(self):
        """Cumulative retained claims in the owner's service root; none without an owner implementation."""
        owner = self._owner_instance()
        if owner is None:
            return 0
        owner.assert_available()
        return owner.claims_used()

    @staticmethod
    def execution_capacity(used):
        used = min(max(int(used), 0), MAX_CLAIMS)
        return {"maximum": MAX_CLAIMS, "used": used, "remaining": MAX_CLAIMS - used}

    def readiness(self, documents, compiled, provider_id, provider, active_count):
        """Independent read-only facts; nothing is reserved, started or probed."""
        errors, config, mapped_error = [], None, None
        try:
            config = self.admitted_configuration(documents, compiled)
        except AdmissionRefusal as error:
            mapped_error = error
            errors.append(_diagnostic(error.code, error.reason, "The selected sources are not the admitted "
                                      "reference contract with one current enrolled build: " + error.reason))
        installation_error = None
        try:
            self.verify_installation()
        except AdmissionRefusal as error:
            installation_error = error
            errors.append(_diagnostic(error.code, error.reason, "The enrolled reference installation is not current: "
                                      + error.reason))
        capacity, owner_state, resources_error = self.execution_capacity(0), "not-installed", None
        if active_count:
            resources_error = ("RTL_OWNER_BUSY", "ACTIVE_RUN")
        try:
            used = self.claims_used()
            capacity = self.execution_capacity(used)
            owner_state = "available" if self._owner is not None else "not-installed"
            if used >= MAX_CLAIMS and resources_error is None:
                resources_error = ("RTL_RUN_ROOT_FULL", "CLAIM_CAPACITY_EXHAUSTED")
        except (InstallationError, ExecutionInputError, Problem) as error:
            owner_state = "unavailable"
            code = getattr(error, "code", "RTL_OWNER_RECOVERY_REQUIRED")
            if code == "RTL_FRESH_RUN_REQUIRED":
                # STV-T009: the owner's fresh-run record is full for this backend lifetime.
                resources_error = (code, getattr(error, "reason", "record-full"))
            else:
                resources_error = (code if code in STATUS else "RTL_OWNER_RECOVERY_REQUIRED", "OWNER_UNAVAILABLE")
        if resources_error:
            errors.append(_diagnostic(*resources_error, "The reference installation cannot accept another run now: "
                                      + resources_error[1]))
        # STV-T007 / R5R2-03: a VCD run needs a symlink-free private staging path; trace-off records the fact.
        staging_safe, staging_reason = staging_path_check(self.enrollment)
        trace_requested = bool(config) and config["effectiveConfiguration"]["profile"]["trace"]["format"] == "vcd"
        staging_blocked = trace_requested and not staging_safe
        if staging_blocked:
            errors.append(_diagnostic("RTL_INSTALLATION_UNAVAILABLE", "TRACE_STAGING_PATH_UNSAFE",
                                      "The provider staging path is not symlink-free and portable (" + staging_reason
                                      + "); the bounded VCD trace cannot be written. Use a data root on a "
                                      "symlink-free path or select no trace."))

        identity = {"installationDigest": self.enrollment.installation_digest,
                    "enrollmentSetDigest": self.enrollment.enrollment_set_digest,
                    "implementationDigest": self.implementation_digest}

        def fact(status, message, facts=None):
            return {"status": status, "message": message, **({"facts": facts} if facts is not None else {})}

        artifacts = {"enrollmentId": config["enrollmentId"], "artifactBindings": config["effectiveConfiguration"][
            "artifactBindings"]} if config else {"reason": mapped_error.reason if mapped_error else None}
        checks = {
            "backend": fact("available", "The native Studio control service is available."),
            "model": fact("valid" if compiled.get("valid") else "invalid",
                          "Authoritative XDL compilation is evaluated separately from live readiness."),
            "capabilities": fact("compatible" if config else "unsupported",
                                 "Every executable field is compared with the finite reference mapping; unsupported "
                                 "edits block execution.",
                                 {"caseId": config["effectiveConfiguration"]["profile"]["caseId"],
                                  "trace": config["effectiveConfiguration"]["profile"]["trace"]} if config else None),
            "provider": fact("blocked" if installation_error else "available",
                             installation_error.reason if installation_error else
                             "The enrolled reference installation matches its trust record, runtime and implementation.",
                             identity),
            "artifacts": fact("available" if config and not installation_error else "blocked",
                              "The selected artifact tuple is one tuple of the current independent enrollment."
                              if config else "The selected artifact tuple is not admitted.", artifacts),
            "resources": fact("blocked" if resources_error or staging_blocked else "available",
                              resources_error[1] if resources_error else "TRACE_STAGING_PATH_UNSAFE" if staging_blocked
                              else "One active run per installation; cumulative retained claims are bounded.",
                              {"executionCapacity": capacity, "activeRuns": active_count, "maxConcurrentRuns": 1,
                               "stagingPath": {"symlinkFree": staging_safe, "reason": staging_reason,
                                               "requiredForTrace": trace_requested}}),
            "ownership": fact("available" if owner_state == "available" else "blocked" if owner_state == "unavailable"
                              else "unknown",
                              "Exclusive ownership is acquired only by the persistent native owner at dispatch."
                              if owner_state == "available" else
                              "The native owner is unavailable; no new run can be admitted." if owner_state == "unavailable"
                              else "This build has no native run owner; dispatch refuses before any acquisition.",
                              {"nativeOwner": owner_state}),
            "target": fact("available", "One process target bound to this host's enrolled provider.",
                           {"targetId": TARGET_ID, "hostId": self.host_id, "realizationClass": "simulated",
                            "targetClass": "process", "logicalUnits": sorted(LOGICAL_UNITS.values()),
                            "phases": [phase[0] for phase in PHASES]}),
            "authority": fact("available", "A host-bound permit is created only by trusted backend admission of the "
                              "authenticated start; no project field supplies authority."),
            "clocks": fact("compatible", "Requested virtual intervals, RTL cycles and host receipt time remain "
                           "separate; no mapping between them is claimed.",
                           {"ipHz": 1000000, "requestedVirtualTimeNs": [100000000, 110000000],
                            "sourceMapping": "none"}),
        }
        return checks, errors, config if not errors else None, deepcopy(self.descriptor()["limits"])

    # -- dispatch-time admission and host permit -----------------------------------------

    def admit_dispatch(self, root):
        """Re-admit the backend-owned start request against current enrollment; no acquisition.

        `root` is the run directory created by generic run dispatch; its `request.json` is written by
        the authenticated start path, never by a project or browser field.
        """
        root = Path(root)
        try:
            data, _size, _value = read_file(root / "request.json", MAX_REQUEST_BYTES, "RUN_REQUEST")
        except InstallationError:
            raise AdmissionRefusal("RTL_INSTALLATION_UNAVAILABLE", "RUN_REQUEST_UNAVAILABLE") from None

        def pairs(items):
            result = {}
            for key, value in items:
                if key in result:
                    raise ValueError()
                result[key] = value
            return result

        try:
            request = json.loads(data, object_pairs_hook=pairs)
            run_id, operation_id = request["runId"], request["operationId"]
            snapshot, configuration = request["snapshot"], request["configuration"]
            frozen = {key: value for key, value in snapshot.items() if key != "snapshotDigest"}
        except (ValueError, KeyError, TypeError, AttributeError):
            raise AdmissionRefusal("RTL_SOURCE_CHANGED", "RUN_REQUEST_INVALID") from None
        if (not isinstance(run_id, str) or run_id != root.name
                or not isinstance(operation_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",
                                                                         operation_id)
                or snapshot.get("snapshotDigest") != digest(frozen)
                or snapshot.get("providerId") != PROVIDER_ID
                or not isinstance(configuration, dict) or digest(configuration) != digest(snapshot.get("configuration"))):
            raise AdmissionRefusal("RTL_SOURCE_CHANGED", "RUN_REQUEST_INVALID")
        self.verify_installation()
        current = self.admitted_configuration(snapshot["documents"])
        identity = ("installationDigest", "enrollmentSetDigest", "implementationDigest")
        frozen_identity = snapshot.get("providerIdentity") or {}
        if (any(current[key] != configuration.get(key) for key in identity)
                or frozen_identity.get("installationDigest") != current["installationDigest"]
                or frozen_identity.get("implementationDigest") != current["implementationDigest"]
                or (frozen_identity.get("hardwareVerification") or {}).get("enrollmentSetDigest")
                != current["enrollmentSetDigest"]):
            raise AdmissionRefusal("RTL_INSTALLATION_CHANGED", "ENROLLMENT_SET_STALE")
        if digest(current) != digest(configuration):
            raise AdmissionRefusal("RTL_SOURCE_CHANGED", "EFFECTIVE_CONFIGURATION_CHANGED")
        preparation = prepare_snapshot(run_id, snapshot, installation=self.enrollment, host_id=self.host_id,
                                       runtime_adapter=self)
        if private_configuration(preparation) != configuration["effectiveConfiguration"]:
            raise AdmissionRefusal("RTL_SOURCE_CHANGED", "EFFECTIVE_CONFIGURATION_CHANGED")
        admission = RenodeVerilatorAdmission(run_id, operation_id, snapshot["snapshotId"], deepcopy(configuration),
                                             preparation, current["installationDigest"],
                                             current["enrollmentSetDigest"], current["enrollmentId"],
                                             bytes_digest(data))
        with self._lock:
            if len(self._admissions) >= MAX_CLAIMS and run_id not in self._admissions:
                self._admissions.pop(next(iter(self._admissions)))
            self._admissions[run_id] = admission
        return admission

    def host_permit(self, admission, *, runtime_binding_digest, now=None, deadline=None):
        """Single-use HostExecutionPermit for an admission this binding produced, after a current recheck.

        `deadline` bounds the recheck inside the caller's startup budget (callback between hash chunks).
        """
        with self._lock:
            if self._admissions.get(getattr(admission, "run_id", None)) is not admission:
                raise AdmissionRefusal("RTL_SOURCE_CHANGED", "ADMISSION_NOT_ISSUED_BY_BINDING")
            self._admissions.pop(admission.run_id)
        self.verify_installation(deadline=deadline)
        if (admission.installation_digest != self.enrollment.installation_digest
                or admission.enrollment_set_digest != self.enrollment.enrollment_set_digest):
            raise AdmissionRefusal("RTL_INSTALLATION_CHANGED", "ENROLLMENT_SET_STALE")
        preparation = admission.preparation
        instant = time.time() if now is None else now
        budget = admission.configuration["effectiveConfiguration"]["profile"]["execution"]["wallTimeoutSeconds"]
        return HostExecutionPermit(
            "studio-" + admission.run_id, preparation.host.identity(), preparation.prepared.digest,
            preparation.lifecycle.digest, preparation.host.host_id,
            PERMIT_APPROVAL.format(operation=admission.operation_id, installation=admission.installation_digest),
            instant, instant + budget, runtime_binding_digest=runtime_binding_digest)

    def prepare_backend_task(self, root):
        try:
            admission = self.admit_dispatch(root)
        except AdmissionRefusal as error:
            raise Problem(error.code, "Current admission refused this start before any native acquisition: "
                          + error.reason, STATUS.get(error.code, 409)) from None
        except ExecutionInputError as error:
            raise Problem("RTL_PROFILE_UNSUPPORTED", "Public preparation refused this start before any native "
                          "acquisition: " + error.code, 422) from None
        owner = self._owner_instance()
        if owner is None:
            with self._lock:
                self._admissions.pop(admission.run_id, None)
            raise Problem("RTL_INSTALLATION_UNAVAILABLE", "This Studio build has no native renode.verilator run owner; "
                          "the start was admitted but nothing was acquired.", 409)
        try:
            return owner.prepare_task(root, admission)
        except BaseException:
            # A refusal acquires nothing: drop the cached admission so no permit can follow (review T9-09).
            with self._lock:
                self._admissions.pop(admission.run_id, None)
            raise

    def run_metadata(self, config):
        return {"inputSurface": None}

    def close_backend_owner(self):
        with self._lock:
            return self._owner is None or self._owner.close()

    def platform_evidence_binding(self, run, snapshot):
        module = _optional("evidence")
        if module is None:
            raise Problem("PLATFORM_SOURCE_UNAVAILABLE", "This run has no admitted hardware evidence binding.", 404)
        return module.platform_evidence_binding(self, run, snapshot)
