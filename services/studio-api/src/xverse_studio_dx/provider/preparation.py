"""Finite dev XDL mapper (contracts/dev-xdl.md section 5) and public Maestro preparation.

Pure with respect to execution: it compares the five developer resources with the normative templates,
re-hashes the admitted firmware store copy, checks the policy limits and plans through the public SDK.
It never launches, writes or issues a permit.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib.resources import files
import json
from pathlib import Path

from xverse.maestro.execution import (
    CanonicalSubmission,
    EffectiveConfiguration,
    ExecutionInputError,
    ExperimentSelection,
    InspectionHost,
    LifecycleGraph,
    LifecyclePhase,
    PreparedExecution,
    SchemaPin,
    TargetBinding,
    plan_lifecycle,
    prepare_execution,
)
from xverse_studio.providers.renode_verilator.installation import InstallationError, read_file

from xverse_studio_dx import reference_contract
from . import dev_xdl
from .policy import canonical, is_valid

PROVIDER_ID = "renode.verilator.dev"
TARGET_ID = "rtl-process-target"
_SYSTEM = "xdl://org.xverse.studio.rtl-dev/system/m55-reference"
SELECTED_RESOURCES = {"system": _SYSTEM, "deployment": "xdl://org.xverse.studio.rtl-dev/deployment/local-reference",
                      "scenario": "xdl://org.xverse.studio.rtl-dev/scenario/developer-session"}
UNIT_ELEMENTS = ("cpu", "firmware", "ip")
LOGICAL_UNITS = {element: _SYSTEM + "#" + element for element in UNIT_ELEMENTS}
UNIT_BINDINGS = {element: element + "-binding" for element in UNIT_ELEMENTS}
PHASE_TIMEOUT_SECONDS = 10
PHASES = (
    ("fw-prepare", "firmware", "prepare", ()),
    ("fw-start", "firmware", "start", ("fw-prepare",)),
    ("ip-prepare", "ip", "prepare", ()),
    ("ip-start", "ip", "start", ("ip-prepare",)),
    ("cpu-prepare", "cpu", "prepare", ("fw-start", "ip-start")),
    ("cpu-start", "cpu", "start", ("cpu-prepare",)),
    ("cpu-ready", "cpu", "ready", ("cpu-start",)),
    ("fw-ready", "firmware", "ready", ("fw-start", "cpu-ready")),
    ("ip-ready", "ip", "ready", ("ip-start", "cpu-ready")),
)
SCHEMA_FILES = ("experiment-lite-v0.1.schema.json",)
PROFILE_UNSUPPORTED = "RTL_DEV_PROFILE_UNSUPPORTED"


class DevRefusal(ExecutionInputError):
    """A dev contract code plus one stable, path-free reason token."""

    def __init__(self, code, reason):
        super().__init__(code, (reason,))
        self.reason = reason


def refuse(code, reason):
    raise DevRefusal(code, reason)


def _artifact(found, index):
    artifact = found["deployment"][1]["spec"]["artifacts"][index]
    return artifact["sourceRef"], artifact["digest"]


def _is_token(value):
    return isinstance(value, str) and value.startswith("{{") and value.endswith("}}")


def map_dev_sources(documents, enrollment, policy, firmware_store) -> dev_xdl.MappedDevSources:
    """Finite mapper; raises DevRefusal with the dev-xdl.md section 5 codes."""
    if not isinstance(documents, dict):
        refuse(PROFILE_UNSUPPORTED, "RESOURCE_SET_UNSUPPORTED")
    if dev_xdl.contract_differences(documents):
        refuse(PROFILE_UNSUPPORTED, "RESOURCE_DIFFERS")
    found = dev_xdl.locate(documents)
    deployment, scenario = found["deployment"][1], found["scenario"][1]
    leaves = [_artifact(found, index) for index in range(3)]
    kind = scenario["spec"]["initialConditions"]["sessionKind"]
    parameters = scenario["extensions"][dev_xdl.EXPERIMENT]["parameters"]
    if any(_is_token(value) for pair in leaves for value in pair) or _is_token(kind) or _is_token(parameters):
        refuse(PROFILE_UNSUPPORTED, "UNRESOLVED_TOKENS")
    (firmware_uri, firmware_digest), (model_uri, model_digest), (hdk_uri, hdk_digest) = leaves
    firmware_match = dev_xdl.FIRMWARE_URI.fullmatch(firmware_uri) if isinstance(firmware_uri, str) else None
    digest_match = dev_xdl.DIGEST.fullmatch(firmware_digest) if isinstance(firmware_digest, str) else None
    if not firmware_match or not digest_match or firmware_match.group(1) != digest_match.group(1):
        refuse(PROFILE_UNSUPPORTED, "ARTIFACT_IDENTITY_MALFORMED")
    if not is_valid(parameters, "dev-session-parameters.schema.json"):                          # (1)
        refuse(PROFILE_UNSUPPORTED, "PARAMETERS_INVALID")
    session = dev_xdl.session_from_parameters(parameters)
    if kind != session.kind:                                                                    # (2)
        refuse(PROFILE_UNSUPPORTED, "SESSION_KIND_MISMATCH")
    record = firmware_store.by_digest(firmware_digest) if firmware_store is not None else None   # (3)
    if record is None or record["firmwareSha256"] != firmware_digest or firmware_store.integrity(record) != "valid":
        refuse("RTL_DEV_FIRMWARE_UNKNOWN", "FIRMWARE_NOT_ADMITTED" if record is None else "FIRMWARE_STORE_CHANGED")
    hdk = enrollment.identity                                                                   # (4)
    if (model_uri, model_digest, hdk_uri, hdk_digest) != (hdk.model_uri, hdk.model_sha256, hdk.hdk_uri,
                                                          hdk.manifest_digest):
        refuse("RTL_DEV_INSTALLATION_CHANGED", "HDK_ARTIFACTS_DIFFER")
    if session.kind == "run":                                                                   # (5)
        if (not policy.run["enabled"] or session.virtual_duration_ns > policy.run["maxVirtualDurationNs"]
                or session.wall_timeout_seconds > policy.run["maxWallTimeoutSeconds"]):
            refuse("RTL_DEV_POLICY_LIMIT", "RUN_LIMIT")
    elif (not policy.debug["enabled"] or session.lease_seconds > policy.debug["maxLeaseSeconds"]
          or session.attach_timeout_seconds > policy.debug["maxAttachTimeoutSeconds"]
          or (session.mmio_debugger_reads == "allow" and not policy.debug["allowMmioDebuggerReads"])):
        refuse("RTL_DEV_POLICY_LIMIT", "DEBUG_LIMIT")
    private = {"providerId": PROVIDER_ID, "hdkManifestDigest": hdk.manifest_digest,
               "firmwareSha256": firmware_digest, "modelSha256": hdk.model_sha256,
               "irqConnected": session.irq_connected, "session": session.to_wire(),
               "platformFile": reference_contract.platform_file(session.irq_connected),
               "policyDigest": policy.digest, "hdkTrustBytesDigest": enrollment.trust_bytes_digest}
    return dev_xdl.MappedDevSources(dict(documents), private, session, record["admissionId"])


def private_config_bytes(private: dict) -> bytes:
    return canonical(private)


def schema_pins():
    pins = []
    for name in SCHEMA_FILES:
        path = Path(str(files("xverse_xdl").joinpath("profiles", name)))
        try:
            _data, _size, value = read_file(path, 1024 * 1024, "PROFILE_SCHEMA", lone=False)
        except InstallationError:
            refuse("RTL_DEV_INSTALLATION_UNAVAILABLE", "PROFILE_SCHEMA_UNAVAILABLE")
        pins.append(SchemaPin(path, value))
    return tuple(pins)


def host_id_for(installation_digest: str) -> str:
    return "studio-rtl-dev-" + installation_digest.removeprefix("sha256:")[:32]


class RenodeVerilatorDevInputs:
    """Pure effective-configuration mapping and nine-phase expansion for the dev lane."""

    provider_id = PROVIDER_ID

    def __init__(self, enrollment, policy, firmware_store=None):
        self._enrollment = enrollment
        self._policy = policy
        self.firmware_store = firmware_store
        self.implementation_digest = enrollment.implementation_digest

    @property
    def installation_digest(self):
        return self._enrollment.installation_digest

    def prepare_effective_configuration(self, submission, inspection):
        documents = {}
        for name, raw in submission.documents:
            try:
                documents[name] = raw.decode("utf-8")
            except UnicodeDecodeError:
                refuse(PROFILE_UNSUPPORTED, "SOURCE_UNREADABLE")
        mapped = map_dev_sources(documents, self._enrollment, self._policy, self.firmware_store)
        data = inspection.to_data()
        if data.get("runId") != submission.run_id or submission.selection.to_data() != SELECTED_RESOURCES:
            refuse(PROFILE_UNSUPPORTED, "SELECTION_UNSUPPORTED")
        units = data.get("units")
        expected = {(LOGICAL_UNITS[e], UNIT_BINDINGS[e], TARGET_ID, PROVIDER_ID, self.implementation_digest)
                    for e in UNIT_ELEMENTS}
        if (not isinstance(units, list) or len(units) != len(UNIT_ELEMENTS)
                or {(u.get("logicalId"), u.get("bindingId"), u.get("targetId"), u.get("providerId"),
                     u.get("implementationDigest")) for u in units} != expected):
            refuse(PROFILE_UNSUPPORTED, "GRAPH_UNSUPPORTED")
        return EffectiveConfiguration(submission.documents, private_config_bytes(mapped.private_config),
                                      self.installation_digest)

    def lifecycle_phases(self, effective, prepared):
        units = prepared.inspection.to_data()["units"]
        by_element = {unit["logicalRef"].get("element"): unit for unit in units}
        if (len(units) != len(UNIT_ELEMENTS) or set(by_element) != set(UNIT_ELEMENTS)
                or any(unit["providerId"] != PROVIDER_ID or unit["logicalId"] != LOGICAL_UNITS[element]
                       for element, unit in by_element.items())
                or effective not in tuple(provider.configuration for provider in prepared.providers)):
            refuse(PROFILE_UNSUPPORTED, "GRAPH_UNSUPPORTED")
        return tuple(LifecyclePhase(phase_id, LOGICAL_UNITS[element], PROVIDER_ID, operation, needs,
                                    PHASE_TIMEOUT_SECONDS)
                     for phase_id, element, operation, needs in PHASES)

    def validate_runtime(self, configuration, prepared):
        try:
            self._enrollment.verify_current()
        except InstallationError as error:
            refuse(error.code, error.reason)


@dataclass(frozen=True)
class DevPreparation:
    host: InspectionHost
    prepared: PreparedExecution
    lifecycle: LifecycleGraph


def inspection_host(inputs, host_id, pins):
    return InspectionHost(host_id, (TargetBinding(TARGET_ID, PROVIDER_ID, inputs.implementation_digest,
                                                  ("simulated",), ("process",)),), tuple(pins))


def submission_for(run_id, snapshot):
    try:
        documents = snapshot["documents"]
        selection = snapshot["plan"]["selection"]
        return CanonicalSubmission(
            run_id, tuple((name, text.encode("utf-8")) for name, text in documents.items()),
            snapshot["planDigest"], snapshot["semanticDigest"],
            ExperimentSelection(*(selection[kind]["uri"] for kind in ("system", "deployment", "scenario"))))
    except (KeyError, TypeError, AttributeError, UnicodeError):
        refuse(PROFILE_UNSUPPORTED, "SNAPSHOT_INVALID")


def prepare_snapshot(run_id, snapshot, *, inputs, host_id, pins) -> DevPreparation:
    host = inspection_host(inputs, host_id, pins)
    prepared = prepare_execution(submission_for(run_id, snapshot), host, (inputs,))
    graph = plan_lifecycle(prepared, inputs.lifecycle_phases(prepared.providers[0].configuration, prepared))
    return DevPreparation(host, prepared, graph)


def private_configuration(preparation: DevPreparation) -> dict:
    [provider] = preparation.prepared.providers
    return json.loads(provider.configuration.private_config)
