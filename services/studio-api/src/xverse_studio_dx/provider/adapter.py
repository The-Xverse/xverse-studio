"""Installed `renode.verilator.dev` binding (contracts/debug-session.md section 10.0).

Mirrors the formal `RenodeVerilatorProvider` shape (descriptor, readiness, admission, host permit,
dispatch) with dev identities. DX-T006 completes it with the per-launch `DevOwner` (owner.py): dispatch
hands the admitted start to the owner's BackendTask; every refusal before acquisition is also recorded in
`dispatch_refusals` (Studio keeps only `PROVIDER_TASK_PREPARATION_FAILED`); readiness reports the owner
state, claim capacity and, for debug sessions, the socket-path length rule; `dx_session_state` serves the
live session state.
"""

from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import platform
import re
import threading
import time

from xverse.maestro.execution import ExecutionInputError, HostExecutionPermit

from xverse_studio.providers.reference_control import CONTROL_STATES
from xverse_studio.providers.renode_verilator.installation import InstallationError, read_file
from xverse_studio.storage.core import Problem, digest

from xverse_studio_dx import reference_contract
from .firmware import StoreReadError, ro_records
from .preparation import (
    LOGICAL_UNITS,
    PHASES,
    PROVIDER_ID,
    TARGET_ID,
    DevRefusal,
    RenodeVerilatorDevInputs,
    host_id_for,
    map_dev_sources,
    prepare_snapshot,
    private_config_bytes,
    private_configuration,
    schema_pins,
)
from .policy import sha256

PROVIDER_VERSION = "0.1.0"
EVIDENCE_SCOPE = "exploratory_developer"
MAX_CLAIMS = 128
MAX_DURATION_SECONDS = 3540
MAX_DISPATCH_REFUSALS = 256
MAX_REQUEST_BYTES = 16 * 1024 * 1024
PERMIT_APPROVAL = "renode.verilator.dev:authenticated-start:{operation}:{installation}"
LIMITATIONS = [
    "Exploratory developer lane: observations only, never a firmware verdict or case assessment.",
    "Reference M55/APB3 contract on Linux x86_64 only.",
    "The GDB endpoint is a same-user local Unix socket; GDB or monitor commands the developer sends can change "
    "simulation state and are not audited.",
    "Debugger access to the IP register aperture is refused unless the developer opts in; opted-in reads advance "
    "RTL time. Studio never reads MMIO.",
    "Pause, step and pending-interrupt behavior is qualified per mode; see GET /api/v1/dx/status pauseQualification.",
]
STATUS = {"RTL_DEV_PROFILE_UNSUPPORTED": 422, "RTL_DEV_FIRMWARE_UNKNOWN": 409, "RTL_DEV_POLICY_LIMIT": 422,
          "RTL_DEV_INSTALLATION_CHANGED": 409, "RTL_DEV_INSTALLATION_UNAVAILABLE": 409,
          "RTL_DEV_SOURCE_CHANGED": 409, "RTL_DEV_OWNER_BUSY": 409, "RTL_DEV_RUN_ROOT_FULL": 409,
          "RTL_DEV_OWNER_RECOVERY_REQUIRED": 409, "RTL_DEV_SOCKET_PATH_TOO_LONG": 422}
REMEDIATION = {
    "RTL_DEV_PROFILE_UNSUPPORTED": "Restore the developer project resources; only the firmware, session and HDK "
                                   "leaves (through xverse-dx) and metadata.description may differ.",
    "RTL_DEV_FIRMWARE_UNKNOWN": "Admit the firmware again with xverse-dx prepare, then preflight again.",
    "RTL_DEV_POLICY_LIMIT": "Choose session values within the operator's developer policy.",
    "RTL_DEV_INSTALLATION_CHANGED": "Run xverse-dx retarget after an HDK change, or restore the enrolled host "
                                    "inputs and restart the launcher.",
    "RTL_DEV_INSTALLATION_UNAVAILABLE": "Restore the enrolled developer installation and restart the launcher.",
    "RTL_DEV_SOCKET_PATH_TOO_LONG": "Start the launcher with a shorter XDG_RUNTIME_DIR (the GDB socket path must "
                                    "stay within 107 bytes).",
    "RTL_DEV_OWNER_BUSY": "Wait for the active developer session to end or stop it.",
    "RTL_DEV_RUN_ROOT_FULL": "Restart the launcher; a new runtime root is used.",
    "RTL_DEV_OWNER_RECOVERY_REQUIRED": "Restart the launcher; a new runtime root is used.",
    "RTL_DEV_SOURCE_CHANGED": "Preflight again from the current sources.",
}


def _diagnostic(code, reason, message):
    return {"code": code, "severity": "error", "reason": reason, "message": message,
            "remediation": REMEDIATION.get(code, "")}


def descriptor_constant(implementation_digest: str) -> dict:
    """The static dev descriptor (debug-session.md section 2)."""
    def record(kind):
        return {"kind": kind, "targetClass": "process",
                "legalStates": ["ready"] if kind == "start" else list(CONTROL_STATES[kind]),
                "parametersSchema": {"type": "object", "properties": {}, "additionalProperties": False},
                "authorityRequirements": ["native-backend-owned", "developer-policy"],
                "physicalEffects": False, "maxDurationSeconds": MAX_DURATION_SECONDS}

    operations = ["start", "stop", "cancel"]
    return {
        "providerId": PROVIDER_ID, "providerVersion": PROVIDER_VERSION, "contractVersion": "1.0",
        "discoveryVersion": "1.0", "name": "Renode + Verilator M55/APB3 developer session", "maturity": "prototype",
        "available": True, "hostCompatible": platform.system() == "Linux" and platform.machine() == "x86_64",
        "supportedHostOS": ["Linux"], "architectures": ["x86_64"], "evidenceScope": EVIDENCE_SCOPE,
        "implementationDigest": implementation_digest, "realizationClasses": ["simulated"],
        "targetClasses": ["process"], "hostExecutionClass": "native-process",
        "supportedXdlVersions": ["xverse.io/xdl/v1alpha1"], "clockDomains": ["host-monotonic"],
        "operations": operations, "capabilityRecords": [record(kind) for kind in operations],
        "limits": {"maxDurationSeconds": MAX_DURATION_SECONDS, "maxConcurrentRuns": 1, "maxStartupSeconds": 10,
                   "maxCleanupSeconds": 5, "maxClaimsPerRuntimeRoot": MAX_CLAIMS},
        "limitations": list(LIMITATIONS),
        "developerSession": {"contractVersion": "1.0", "laneNamespace": "org.xverse.studio.rtl-dev",
                             "experimentProfile": "io.xverse.experiment/0.1", "sessionSchema": "xverse.dx-session/1.0",
                             "firmwareAdmission": "local-inbox/1.0", "statusRoute": "/api/v1/dx/status"},
    }


@dataclass(frozen=True)
class DevAdmission:
    run_id: str
    operation_id: str
    snapshot_id: str
    configuration: dict
    preparation: object
    installation_digest: str
    firmware_admission_id: str
    session_kind: str


class RenodeVerilatorDevProvider:
    """Installed-provider binding over one HDK enrollment, policy and per-launch runtime root."""

    provider_id = PROVIDER_ID
    provider_version = PROVIDER_VERSION
    controls = ("stop", "cancel")
    reruns_enabled = False
    shutdown_timeout_seconds = 15

    def __init__(self, *, enrollment, policy, runtime_root, launcher_instance_id, socket_base, sandbox_status,
                 data_root):
        self.enrollment = enrollment
        self.policy = policy
        self.runtime_root = runtime_root
        self.launcher_instance_id = launcher_instance_id
        self.socket_base = socket_base
        self.sandbox_status = sandbox_status
        self.data_root = Path(data_root)
        self.implementation_digest = enrollment.implementation_digest
        self.installation = enrollment.installation_record(
            runtime_root_name=runtime_root.name, launcher_instance_id=launcher_instance_id,
            policy_digest=policy.digest)
        self.inputs = RenodeVerilatorDevInputs(enrollment, policy)
        self.host_id = host_id_for(enrollment.installation_digest)
        self.firmware_store = None
        self.store = None
        self.dispatch_refusals: OrderedDict[str, str] = OrderedDict()
        self._descriptor = descriptor_constant(self.implementation_digest)
        self._lock = threading.RLock()
        self._admissions = {}
        self._owner = None
        try:
            self.schema_pins = schema_pins()
        except DevRefusal:
            self.schema_pins = None

    # -- DX-specific wiring --------------------------------------------------------------------

    def attach_store(self, store, firmware_store=None):
        """Called by `install_dx`: read-only store reference (stranded-run count) and firmware store."""
        self.store = store
        self.firmware_store = firmware_store
        self.inputs.firmware_store = firmware_store

    def stranded_runs(self) -> int:
        """Runs (any provider) in state `unknown`; raises StoreReadError when the store is unreadable."""
        if self.store is None:
            return 0
        return sum(1 for run in ro_records(self.store.dbpath, "run") if run.get("state") == "unknown")

    def release_runtime_root(self) -> bool:
        """Release this launch's runtime-root lock once no session can still use the root (dx_close)."""
        with self._lock:
            owner = self._owner
            if owner is not None and not getattr(owner, "closed", False):
                return False
            fd = getattr(self, "_root_fd", self.runtime_root.lock_fd)
            if fd is None:
                return True
            self._root_fd = None
        try:
            import os

            os.close(fd)
        except OSError:
            pass
        return True

    def descriptor(self):
        return deepcopy(self._descriptor)

    # -- mapping and readiness -----------------------------------------------------------------

    def _map(self, documents):
        return map_dev_sources(documents, self.enrollment, self.policy, self.firmware_store)

    def admitted_configuration(self, documents, compiled=None):
        mapped = self._map(documents)
        private = mapped.private_config
        return {"providerId": PROVIDER_ID, "contractRef": reference_contract.CONTRACT_REF, "physicalEffects": False,
                "effectiveConfiguration": private, "effectiveConfigurationDigest": sha256(private_config_bytes(private)),
                "installationDigest": self.enrollment.installation_digest,
                "implementationDigest": self.implementation_digest,
                "firmwareAdmissionId": mapped.firmware_admission_id, "sessionKind": mapped.session.kind}

    def configuration(self, documents, compiled):
        try:
            return self.admitted_configuration(documents, compiled)
        except DevRefusal:
            return None

    def verify_installation(self):
        if self.schema_pins is None:
            raise DevRefusal("RTL_DEV_INSTALLATION_UNAVAILABLE", "PROFILE_SCHEMA_UNAVAILABLE")
        try:
            self.enrollment.verify_current()
        except InstallationError as error:
            raise DevRefusal(error.code, error.reason) from None
        for pin in self.schema_pins:
            try:
                pin.verify()
            except ExecutionInputError:
                raise DevRefusal("RTL_DEV_INSTALLATION_CHANGED", "PROFILE_SCHEMA_CHANGED") from None

    def _owner_instance(self):
        from .owner import DevOwner

        with self._lock:
            if self._owner is None:
                self._owner = DevOwner(self, self.runtime_root)
            return self._owner

    def owner_state(self):
        """(state, code) — `not-installed` before DX-T006."""
        owner = self._owner_instance()
        if owner is None:
            return "not-installed", None
        return owner.state, getattr(owner, "code", None)

    def capacity(self):
        owner = self._owner_instance()
        if owner is None:
            return None
        return owner.capacity()

    def pending_admission(self):
        owner = self._owner_instance()
        return getattr(owner, "pending_admission_id", None) if owner is not None else None

    def readiness(self, documents, compiled, provider_id, provider, active_count):
        errors, config, mapped_error = [], None, None
        try:
            config = self.admitted_configuration(documents, compiled)
        except DevRefusal as error:
            mapped_error = error
            errors.append(_diagnostic(error.code, error.reason,
                                      "The selected sources are not an admitted developer session: " + error.reason))
        installation_error = None
        try:
            self.verify_installation()
        except DevRefusal as error:
            installation_error = error
            errors.append(_diagnostic(error.code, error.reason,
                                      "The enrolled developer installation is not current: " + error.reason))
        owner_state, owner_code = self.owner_state()
        capacity = self.capacity() or {"used": 0, "remaining": MAX_CLAIMS, "maximum": MAX_CLAIMS}
        dev_active, store_error = 0, None
        if self.store is not None:
            try:
                dev_active = sum(1 for run in ro_records(self.store.dbpath, "run")
                                 if run.get("providerId") == PROVIDER_ID and run.get("state") in
                                 ("requested", "preparing", "ready", "running", "paused", "stopping", "reconciling"))
            except StoreReadError as error:
                store_error = error
        resources_error = None
        if store_error is not None:
            resources_error = (store_error.code, store_error.reason)
        elif dev_active:
            resources_error = ("RTL_DEV_OWNER_BUSY", "ACTIVE_SESSION")
        elif capacity["used"] >= MAX_CLAIMS:
            resources_error = ("RTL_DEV_RUN_ROOT_FULL", "CLAIM_CAPACITY_EXHAUSTED")
        if resources_error:
            errors.append(_diagnostic(*resources_error, "The developer lane cannot accept another session now: "
                                      + resources_error[1]))
        target_error = None
        if config is not None and config["sessionKind"] == "debug":
            from .sandbox import socket_path_fits

            key = config["effectiveConfiguration"]["session"].get("workspaceKey")
            if not socket_path_fits(self.socket_base, key):
                target_error = ("RTL_DEV_SOCKET_PATH_TOO_LONG", "SOCKET_PATH_TOO_LONG")
                errors.append(_diagnostic(*target_error, "The GDB socket path would exceed 107 bytes."))
        if owner_state == "fenced":
            errors.append(_diagnostic(owner_code or "RTL_DEV_OWNER_RECOVERY_REQUIRED", "OWNER_FENCED",
                                      "The developer owner is fenced for this launch; restart the launcher."))

        def fact(status, message, facts=None):
            return {"status": status, "message": message, **({"facts": facts} if facts is not None else {})}

        private = (config or {}).get("effectiveConfiguration") or {}
        checks = {
            "backend": fact("available", "The native Studio control service is available."),
            "model": fact("valid" if compiled.get("valid") else "invalid",
                          "Authoritative XDL compilation is evaluated separately from live readiness."),
            "capabilities": fact("compatible" if config else "unsupported",
                                 "Every executable field is compared with the finite developer mapping.",
                                 {"sessionKind": config["sessionKind"], "irqConnected": private["irqConnected"]}
                                 if config else None),
            "provider": fact("blocked" if installation_error else "available",
                             installation_error.reason if installation_error else
                             "The enrolled HDK, runtime and implementation are current.",
                             {"installationDigest": self.enrollment.installation_digest,
                              "implementationDigest": self.implementation_digest,
                              "hdkManifestDigest": self.enrollment.identity.manifest_digest,
                              "runtimeRootName": self.runtime_root.name}),
            "artifacts": fact("available" if config and not installation_error else "blocked",
                              "The selected firmware is admitted and the HDK artifacts are the enrolled ones."
                              if config else "The selected developer artifacts are not admitted.",
                              {"firmwareAdmissionId": config["firmwareAdmissionId"] if config else None,
                               "firmwareSha256": private.get("firmwareSha256"),
                               "hdkManifestDigest": self.enrollment.identity.manifest_digest}),
            "resources": fact("blocked" if resources_error else "available",
                              resources_error[1] if resources_error else
                              "One active developer session per Studio; 128 claims per runtime root.",
                              {"claims": {"used": capacity["used"], "remaining": capacity["remaining"],
                                          "maximum": MAX_CLAIMS}, "activeRuns": active_count}),
            "ownership": fact({"available": "available", "fenced": "blocked"}.get(owner_state, "unknown"),
                              "not-installed" if owner_state == "not-installed" else
                              "The developer owner acquires the sandbox only at dispatch.",
                              {"ownerState": owner_state}),
            "target": fact("blocked" if target_error else "available",
                           target_error[1] if target_error else
                           "One process target bound to this host's developer provider.",
                           {"targetId": TARGET_ID, "hostId": self.host_id, "realizationClass": "simulated",
                            "targetClass": "process", "logicalUnits": sorted(LOGICAL_UNITS.values()),
                            "phases": [phase[0] for phase in PHASES]}),
            "authority": fact("available", "A host-bound permit is created only by trusted backend admission of the "
                              "authenticated start; no project field supplies authority."),
            "clocks": fact("compatible", "Host, requested virtual time and RTL cycles remain separate.",
                           {"ipHz": reference_contract.IP_FREQUENCY_HZ, "sourceMapping": "none"}),
        }
        return checks, errors, config if not errors else None, deepcopy(self._descriptor["limits"])

    # -- dispatch-time admission and permit ----------------------------------------------------

    def admit_dispatch(self, root):
        root = Path(root)
        try:
            data, _size, _value = read_file(root / "request.json", MAX_REQUEST_BYTES, "RUN_REQUEST")
        except InstallationError:
            raise DevRefusal("RTL_DEV_INSTALLATION_UNAVAILABLE", "RUN_REQUEST_UNAVAILABLE") from None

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
            raise DevRefusal("RTL_DEV_SOURCE_CHANGED", "RUN_REQUEST_INVALID") from None
        if (not isinstance(run_id, str) or run_id != root.name
                or not isinstance(operation_id, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", operation_id)
                or snapshot.get("snapshotDigest") != digest(frozen) or snapshot.get("providerId") != PROVIDER_ID
                or not isinstance(configuration, dict)
                or digest(configuration) != digest(snapshot.get("configuration"))):
            raise DevRefusal("RTL_DEV_SOURCE_CHANGED", "RUN_REQUEST_INVALID")
        self.verify_installation()
        current = self.admitted_configuration(snapshot["documents"])
        frozen_identity = snapshot.get("providerIdentity") or {}
        if (current["installationDigest"] != configuration.get("installationDigest")
                or current["implementationDigest"] != configuration.get("implementationDigest")
                or frozen_identity.get("implementationDigest") != current["implementationDigest"]):
            raise DevRefusal("RTL_DEV_INSTALLATION_CHANGED", "INSTALLATION_STALE")
        if digest(current) != digest(configuration):
            raise DevRefusal("RTL_DEV_SOURCE_CHANGED", "EFFECTIVE_CONFIGURATION_CHANGED")
        if self.schema_pins is None:
            raise DevRefusal("RTL_DEV_INSTALLATION_UNAVAILABLE", "PROFILE_SCHEMA_UNAVAILABLE")
        preparation = prepare_snapshot(run_id, snapshot, inputs=self.inputs, host_id=self.host_id,
                                       pins=self.schema_pins)
        if private_configuration(preparation) != configuration["effectiveConfiguration"]:
            raise DevRefusal("RTL_DEV_SOURCE_CHANGED", "EFFECTIVE_CONFIGURATION_CHANGED")
        admission = DevAdmission(run_id, operation_id, snapshot["snapshotId"], deepcopy(configuration), preparation,
                                 current["installationDigest"], current["firmwareAdmissionId"], current["sessionKind"])
        with self._lock:
            if len(self._admissions) >= MAX_CLAIMS and run_id not in self._admissions:
                self._admissions.pop(next(iter(self._admissions)))
            self._admissions[run_id] = admission
        return admission

    def host_permit(self, admission, *, runtime_binding_digest, now=None, deadline=None):
        with self._lock:
            if self._admissions.get(getattr(admission, "run_id", None)) is not admission:
                raise DevRefusal("RTL_DEV_SOURCE_CHANGED", "ADMISSION_NOT_ISSUED_BY_BINDING")
            self._admissions.pop(admission.run_id)
        self.verify_installation()
        if admission.installation_digest != self.enrollment.installation_digest:
            raise DevRefusal("RTL_DEV_INSTALLATION_CHANGED", "INSTALLATION_STALE")
        preparation = admission.preparation
        instant = time.time() if now is None else now
        budget = admission.configuration["effectiveConfiguration"]["session"]
        budget = budget["wallTimeoutSeconds"] if budget["kind"] == "run" else budget["leaseSeconds"]
        return HostExecutionPermit(
            "studio-" + admission.run_id, preparation.host.identity(), preparation.prepared.digest,
            preparation.lifecycle.digest, preparation.host.host_id,
            PERMIT_APPROVAL.format(operation=admission.operation_id, installation=admission.installation_digest),
            instant, instant + budget + 60, runtime_binding_digest=runtime_binding_digest)

    def _refuse_dispatch(self, run_id, code, message, status=409):
        with self._lock:
            self.dispatch_refusals[run_id] = code
            self.dispatch_refusals.move_to_end(run_id)
            while len(self.dispatch_refusals) > MAX_DISPATCH_REFUSALS:
                self.dispatch_refusals.popitem(last=False)
        raise Problem(code, message, status)

    def prepare_backend_task(self, root):
        run_id = Path(root).name
        try:
            admission = self.admit_dispatch(root)
        except DevRefusal as error:
            self._refuse_dispatch(run_id, error.code, "Current admission refused this developer start before any "
                                  "acquisition: " + error.reason, STATUS.get(error.code, 409))
        except ExecutionInputError as error:
            self._refuse_dispatch(run_id, "RTL_DEV_PROFILE_UNSUPPORTED", "Public preparation refused this developer "
                                  "start before any acquisition: " + error.code, 422)
        owner = self._owner_instance()
        try:
            return owner.prepare_task(root, admission)
        except Problem as error:
            with self._lock:
                self._admissions.pop(admission.run_id, None)
            self._refuse_dispatch(run_id, error.code, str(error), getattr(error, "status", 409))

    def run_metadata(self, config):
        return {"inputSurface": None, "dxRuntimeRootName": self.runtime_root.name,
                "dxOwnerGeneration": self.launcher_instance_id,
                "dxSessionKind": (config or {}).get("sessionKind"),
                "dxFirmwareAdmissionId": (config or {}).get("firmwareAdmissionId")}

    def close_backend_owner(self):
        with self._lock:
            owner = self._owner
        return owner is None or owner.close()

    def dx_session_state(self, run_id):
        with self._lock:
            owner = self._owner
        return None if owner is None else owner.live_state(run_id)

    def dispatch_refusal(self, run_id):
        with self._lock:
            return self.dispatch_refusals.get(run_id)
