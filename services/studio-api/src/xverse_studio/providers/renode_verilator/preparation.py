"""Finite public Maestro preparation for the host-enrolled `renode.verilator` reference (platform 024).

Normative sources: contracts/reference-xdl.md sections 1-6 (exact six-resource graph, finite mapper,
nine-phase expansion) and contracts/runtime-and-evidence.md (preparation interface, generated-script
identity). Only public `xverse.maestro.execution` types are used.

Everything here is pure with respect to execution: it reads already-enrolled identities and the
installed profile schema bytes, compiles through the public SDK and plans through the public planner.
It never launches, downloads, writes, loads native code or issues a permit. A successful preparation
is not runtime acceptance; the persistent native owner and its permit are separate.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from importlib.resources import files
import json
from pathlib import Path
import re

from ruamel.yaml import YAML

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

from xverse_studio.blueprints import rtl_cosim
from xverse_studio.xdl.examples import RTL_NAMESPACE, RTL_SCHEMA_FILE

from .installation import (
    CONTRACT_REF,
    MIB,
    PROVIDER_ID,
    InstallationError,
    bytes_digest,
    canonical_bytes,
    read_file,
)

GRAPH_CONTRACT_VERSION = "1.0"
TARGET_ID = "rtl-process-target"
REALIZATION_CLASSES = ("simulated",)
TARGET_CLASSES = ("process",)
_SYSTEM = "xdl://org.xverse.studio.rtl/system/m55-reference"
SELECTED_RESOURCES = {"system": _SYSTEM, "deployment": "xdl://org.xverse.studio.rtl/deployment/local-reference",
                      "scenario": "xdl://org.xverse.studio.rtl/scenario/reference-case"}
UNIT_ELEMENTS = ("cpu", "firmware", "ip")
LOGICAL_UNITS = {element: _SYSTEM + "#" + element for element in UNIT_ELEMENTS}
UNIT_BINDINGS = {element: element + "-binding" for element in UNIT_ELEMENTS}
# reference-xdl.md section 6: (phase_id, logical element, operation, needs). Only cpu-start acquires.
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
ACQUIRING_PHASE = "cpu-start"
# Both independently pinned schema files are the installed SDK's own packaged bytes.
SCHEMA_FILES = ("experiment-lite-v0.1.schema.json", RTL_SCHEMA_FILE)
MAX_SOURCE_BYTES = MIB
# M2 (STV-T007): the bounded VCD profile is admitted, but only for a build whose independently qualified
# trace capability is `vcd` and only when the host advertises it (enrollment-authoring.md section 4).
ADMITTED_TRACE_FORMATS = ("none", "vcd")

PROFILE_UNSUPPORTED = "RTL_PROFILE_UNSUPPORTED"
ARTIFACT_MISMATCH = "RTL_ARTIFACT_MISMATCH"
SOURCE_CHANGED = "RTL_SOURCE_CHANGED"


class AdmissionRefusal(ExecutionInputError):
    """A contract error code plus one stable, path-free reason token.

    It is an `ExecutionInputError`, so public `prepare_execution` propagates it unchanged.
    """

    def __init__(self, code, reason):
        super().__init__(code, (reason,))
        self.reason = reason


def refuse(code, reason):
    raise AdmissionRefusal(code, reason)


def strict_equal(left, right):
    """Typed equality: bool is never 1, int is never float and key presence matters."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(strict_equal(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(strict_equal(a, b) for a, b in zip(left, right))
    return left == right


def _load(text):
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_SOURCE_BYTES:
        refuse(PROFILE_UNSUPPORTED, "SOURCE_UNREADABLE")
    try:
        # The safe loader rejects duplicate keys; JSON is a YAML 1.2 subset.
        return YAML(typ="safe", pure=True).load(text)
    except Exception:
        refuse(PROFILE_UNSUPPORTED, "SOURCE_UNREADABLE")


def _leaf(value, path):
    for part in path:
        value = value[part]
    return value


def _is_token(value):
    return isinstance(value, str) and value.startswith("{{") and value.endswith("}}")


def _without_description(resource):
    value = deepcopy(resource)
    metadata = value.get("metadata")
    if isinstance(metadata, dict) and "description" in metadata:
        description = metadata.pop("description")
        if not isinstance(description, str) or not 0 < len(description) <= rtl_cosim.MAX_DESCRIPTION:
            refuse(PROFILE_UNSUPPORTED, "DESCRIPTION_INVALID")
    return value


@dataclass(frozen=True)
class MappedSources:
    """Closed private configuration and the one current enrolled tuple it resolved to."""

    private_config: dict
    enrolled_build: dict


def map_sources(documents, enrollment, *, compiled=None):
    """Finite mapper, reference-xdl.md section 5 steps 1-3 and 5; pure and side-effect free.

    `documents` maps submitted names to exact source text. Every typed leaf of the six resources is
    compared against the normative templates instantiated only from validated substitutions; the
    artifact tuple must be one tuple of the *current* independent enrollment. Raises
    `AdmissionRefusal` with the contract code; never repairs or drops submitted content.
    """
    if not isinstance(documents, dict) or len(documents) != len(rtl_cosim.IDENTITIES):
        refuse(PROFILE_UNSUPPORTED, "RESOURCE_SET_UNSUPPORTED")
    resources = [_load(text) for text in documents.values()]
    try:
        found = rtl_cosim.locate(resources)
    except ValueError:
        refuse(PROFILE_UNSUPPORTED, "RESOURCE_DUPLICATED")
    if rtl_cosim.contract_differences(resources):
        # Fixed literal sections (identities, graph, lifecycle labels, constants, unknown fields).
        refuse(PROFILE_UNSUPPORTED, "RESOURCE_DIFFERS")

    # Variable leaves only (reference-xdl.md section 2); every occurrence must agree.
    occurrences = {}
    for key, paths in rtl_cosim.VARIABLE_LEAVES.items():
        for path, token in paths.items():
            occurrences.setdefault(token, []).append(_leaf(found[key], path))
    if any(_is_token(value) for values in occurrences.values() for value in values):
        refuse(ARTIFACT_MISMATCH, "ARTIFACT_TOKENS_UNRESOLVED")

    cases = occurrences["CASE_ID"]
    case_id = cases[0]
    if any(type(value) is not str for value in cases) or len(set(cases)) != 1 or case_id not in rtl_cosim.CASE_IDS:
        refuse(PROFILE_UNSUPPORTED, "CASE_UNSUPPORTED")
    [connected] = occurrences["IRQ_CONNECTED"]
    if type(connected) is not bool or connected is not (case_id == "poll-and-irq"):
        refuse(PROFILE_UNSUPPORTED, "CASE_IRQ_MISMATCH")
    [trace] = occurrences["TRACE"]
    if not (strict_equal(trace, rtl_cosim.TRACE_NONE) or strict_equal(trace, rtl_cosim.TRACE_VCD)):
        refuse(PROFILE_UNSUPPORTED, "TRACE_INVALID")  # only the two exact closed trace objects exist

    members = {}
    for prefix in ("FIRMWARE", "MODEL", "BUILD_RECEIPT"):
        for part in ("URI", "DIGEST"):
            values = occurrences[prefix + "_" + part]
            if any(type(value) is not str for value in values) or len(set(values)) != 1:
                refuse(ARTIFACT_MISMATCH, "ARTIFACT_TUPLE_MIXED")
        members[prefix] = {"uri": occurrences[prefix + "_URI"][0], "sha256": occurrences[prefix + "_DIGEST"][0]}
    try:
        values = rtl_cosim.artifact_values(members["FIRMWARE"], members["MODEL"], members["BUILD_RECEIPT"])
    except ValueError:
        refuse(ARTIFACT_MISMATCH, "ARTIFACT_IDENTITY_MALFORMED")

    # The tuple must be exactly one tuple of the current independent enrollment, never self-asserted.
    extension = enrollment.hardware_verification()
    tuple_ = (values["FIRMWARE_DIGEST"], values["MODEL_DIGEST"], values["BUILD_RECEIPT_DIGEST"])
    matches = [build for build in extension["enrolledBuilds"]
               if (build["firmwareArtifact"]["sha256"], build["modelArtifact"]["sha256"],
                   build["buildReceipt"]["sha256"]) == tuple_
               and (build["firmwareArtifact"]["uri"], build["modelArtifact"]["uri"], build["buildReceipt"]["uri"])
               == (values["FIRMWARE_URI"], values["MODEL_URI"], values["BUILD_RECEIPT_URI"])]
    if len(matches) != 1:
        refuse(ARTIFACT_MISMATCH, "ARTIFACT_NOT_ENROLLED")
    [build] = matches
    selectable = set(extension["traceFormats"]) & {"none", build["traceCapability"]} & set(ADMITTED_TRACE_FORMATS)
    if trace["format"] not in selectable:
        refuse(PROFILE_UNSUPPORTED, "TRACE_UNSUPPORTED")

    # Instantiate the six normative templates from the validated substitutions only and compare every
    # remaining typed leaf, field presence and ordered array; only metadata.description is inert.
    values.update(rtl_cosim.case_values(case_id, trace))
    for key, template in rtl_cosim.templates().items():
        expected = rtl_cosim.substitute(template, values)
        if rtl_cosim.unresolved_tokens(expected) or not strict_equal(_without_description(found[key]),
                                                                     _without_description(expected)):
            refuse(PROFILE_UNSUPPORTED, "RESOURCE_DIFFERS")

    if compiled is not None:
        plan = compiled.get("plan") if isinstance(compiled, dict) else None
        if not isinstance(plan, dict) or compiled.get("valid") is not True:
            refuse(PROFILE_UNSUPPORTED, "MODEL_INVALID")
        try:
            selection = {kind: plan["selection"][kind]["uri"] for kind in SELECTED_RESOURCES}
        except (KeyError, TypeError):
            refuse(PROFILE_UNSUPPORTED, "SELECTION_UNSUPPORTED")
        if selection != SELECTED_RESOURCES:
            refuse(PROFILE_UNSUPPORTED, "SELECTION_UNSUPPORTED")

    private = {
        "contractRef": CONTRACT_REF,
        "profile": deepcopy(found["scenario"]["extensions"][RTL_NAMESPACE]),
        "graphContractVersion": GRAPH_CONTRACT_VERSION,
        "selectedResources": dict(SELECTED_RESOURCES),
        "logicalUnits": dict(LOGICAL_UNITS),
        "artifactBindings": [
            {"id": "firmware", "uri": values["FIRMWARE_URI"], "sha256": values["FIRMWARE_DIGEST"]},
            {"id": "model", "uri": values["MODEL_URI"], "sha256": values["MODEL_DIGEST"]},
            {"id": "receipt", "uri": values["BUILD_RECEIPT_URI"], "sha256": values["BUILD_RECEIPT_DIGEST"]},
        ],
    }
    return MappedSources(private, deepcopy(build))


def private_config_bytes(private):
    """UTF-8 canonical JSON with sorted keys and exact integer/boolean types."""
    try:
        return canonical_bytes(private)
    except InstallationError:
        refuse(PROFILE_UNSUPPORTED, "CONFIGURATION_NOT_CANONICAL")


# -- host bindings ---------------------------------------------------------------------

def schema_pins():
    """The two independently pinned installed Profile schemas, digests taken from their bytes."""
    pins = []
    for name in SCHEMA_FILES:
        path = Path(str(files("xverse_xdl").joinpath("profiles", name)))
        try:
            _data, _size, value = read_file(path, MIB, "PROFILE_SCHEMA", lone=False)
        except InstallationError:
            refuse("RTL_INSTALLATION_UNAVAILABLE", "PROFILE_SCHEMA_UNAVAILABLE")
        pins.append(SchemaPin(path, value))
    return tuple(pins)


def host_id_for(installation_digest):
    """Stable host/environment identifier derived from the stable installation identity."""
    return "studio-rtl-" + installation_digest[len("sha256:"):][:32]


def inspection_host(inputs, host_id, pins=None):
    """One registered process target bound to this provider; no submitted field contributes."""
    return InspectionHost(host_id, (TargetBinding(TARGET_ID, PROVIDER_ID, inputs.implementation_digest,
                                                  REALIZATION_CLASSES, TARGET_CLASSES),),
                          schema_pins() if pins is None else tuple(pins))


# -- public ExecutionProvider (pure portion) --------------------------------------------

class RenodeVerilatorInputs:
    """Pure effective-configuration mapping and phase expansion; no runtime callbacks.

    The runtime provider that later owns dispatch/cleanup must reuse this exact mapping so that
    the public service's fresh re-preparation is equal to the admitted one.
    """

    provider_id = PROVIDER_ID

    def __init__(self, enrollment):
        self._enrollment = enrollment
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
        mapped = map_sources(documents, self._enrollment)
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
        """All nine public phases for the three compiled units; only cpu-start acquires."""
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


@dataclass(frozen=True)
class RenodeVerilatorPreparation:
    """Verified public inputs and the immutable nine-phase graph; no execution authority."""

    host: InspectionHost
    prepared: PreparedExecution
    lifecycle: LifecycleGraph


def submission_for(run_id, snapshot):
    """CanonicalSubmission from the frozen Studio snapshot's exact source bytes and compiler identity."""
    try:
        documents = snapshot["documents"]
        selection = snapshot["plan"]["selection"]
        return CanonicalSubmission(
            run_id, tuple((name, text.encode("utf-8")) for name, text in documents.items()),
            snapshot["planDigest"], snapshot["semanticDigest"],
            ExperimentSelection(*(selection[kind]["uri"] for kind in ("system", "deployment", "scenario"))))
    except (KeyError, TypeError, AttributeError, UnicodeError):
        refuse(PROFILE_UNSUPPORTED, "SNAPSHOT_INVALID")


def prepare_snapshot(run_id, snapshot, *, installation, host_id, runtime_adapter=None):
    """Called by trusted host code with a frozen Studio snapshot and the verified enrollment.

    `installation` is the frozen `Enrollment` (private host authority). Paths, schema pins, provider
    code identity and placement come from the installed binding; the snapshot supplies only the
    original XDL and expected compiler identities. Returns `{host, prepared, lifecycle}`.
    """
    inputs = getattr(runtime_adapter, "inputs", None) or RenodeVerilatorInputs(installation)
    if getattr(inputs, "_enrollment", None) is not installation:
        refuse("RTL_INSTALLATION_CHANGED", "BINDING_ENROLLMENT_MISMATCH")
    host = inspection_host(inputs, host_id, getattr(runtime_adapter, "schema_pins", None))
    submission = submission_for(run_id, snapshot)
    prepared = prepare_execution(submission, host, (inputs,))
    graph = plan_lifecycle(prepared, inputs.lifecycle_phases(prepared.providers[0].configuration, prepared))
    return RenodeVerilatorPreparation(host, prepared, graph)


def private_configuration(preparation):
    """Decode the frozen private configuration retained by the public preparation."""
    [provider] = preparation.prepared.providers
    return json.loads(provider.configuration.private_config)


# -- generated-script identity (runtime-and-evidence.md, "Generated script identity") --------

GENERATED_SCRIPTS_SCHEMA = "xverse.rtl-generated-scripts/1.0"
GENERATED_SCRIPT_NAMES = ("capture.py", "run.resc")
MAX_SCRIPT_BYTES = MIB
MAX_MANIFEST_BYTES = 1024
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


class GeneratedScriptError(ValueError):
    """A manifest or script set that cannot carry a generatedScriptDigest."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def script_pin(path, data):
    if type(data) is not bytes or not 1 <= len(data) <= MAX_SCRIPT_BYTES:
        raise GeneratedScriptError("SCRIPT_SIZE")
    return {"path": path, "sizeBytes": len(data), "sha256": bytes_digest(data)}


def generated_script_manifest(capture_bytes, run_bytes):
    """Closed manifest over the two original rendered files, sorted by path."""
    return {"schemaVersion": GENERATED_SCRIPTS_SCHEMA,
            "files": [script_pin("capture.py", capture_bytes), script_pin("run.resc", run_bytes)]}


def validate_generated_script_manifest(manifest):
    """Reject before hashing: unknown/missing fields, versions, order, sizes and digests."""
    if type(manifest) is not dict or set(manifest) != {"schemaVersion", "files"}:
        raise GeneratedScriptError("MANIFEST_FIELDS")
    if manifest["schemaVersion"] != GENERATED_SCRIPTS_SCHEMA:
        raise GeneratedScriptError("MANIFEST_VERSION")
    pins = manifest["files"]
    if type(pins) is not list or len(pins) != len(GENERATED_SCRIPT_NAMES):
        raise GeneratedScriptError("MANIFEST_MEMBERS")
    for pin, name in zip(pins, GENERATED_SCRIPT_NAMES):
        if type(pin) is not dict or set(pin) != {"path", "sizeBytes", "sha256"} or pin["path"] != name:
            raise GeneratedScriptError("MANIFEST_MEMBERS")
        if type(pin["sizeBytes"]) is not int or not 1 <= pin["sizeBytes"] <= MAX_SCRIPT_BYTES:
            raise GeneratedScriptError("MANIFEST_SIZE")
        if type(pin["sha256"]) is not str or _DIGEST.fullmatch(pin["sha256"]) is None:
            raise GeneratedScriptError("MANIFEST_DIGEST")
    return manifest


def generated_script_digest(manifest):
    """H(C(manifest)) of an already valid manifest; the manifest never contains its own digest."""
    data = canonical_bytes(validate_generated_script_manifest(manifest))
    if len(data) > MAX_MANIFEST_BYTES:
        raise GeneratedScriptError("MANIFEST_LIMIT")
    return bytes_digest(data)


def verify_generated_scripts(manifest, capture_bytes, run_bytes):
    """Digest of `manifest` only if its pins measure exactly these original bytes."""
    digest = generated_script_digest(manifest)
    if manifest != generated_script_manifest(capture_bytes, run_bytes):
        raise GeneratedScriptError("MANIFEST_PIN_MISMATCH")
    return digest


@dataclass(frozen=True)
class FrozenGeneratedScripts:
    """Pins and digest frozen at the end of cpu-prepare; retained even if launch later fails."""

    manifest: dict
    digest: str


def _read_scripts(directory):
    contents = []
    for name in GENERATED_SCRIPT_NAMES:
        data, _size, _value = read_file(Path(directory) / name, MAX_SCRIPT_BYTES, "GENERATED_SCRIPT")
        contents.append(data)
    return contents


def freeze_generated_scripts(directory):
    """Measure both complete original rendered files through no-follow bounded reads.

    Missing, partial or invalid output yields no digest (a one-file digest is never emitted): the
    caller retains generatedScriptDigest=null and fails preparation.
    """
    try:
        capture, run = _read_scripts(directory)
        manifest = generated_script_manifest(capture, run)
        return FrozenGeneratedScripts(manifest, verify_generated_scripts(manifest, capture, run))
    except (InstallationError, GeneratedScriptError) as error:
        raise ExecutionInputError("RTL_INSTALLATION_UNAVAILABLE",
                                  ("GENERATED_SCRIPTS_INCOMPLETE", getattr(error, "reason", ""))) from None


def recheck_generated_scripts(directory, frozen):
    """Immediately before cpu-start acquisition: both originals must equal the frozen pins.

    A changed or missing original refuses acquisition with RTL_SOURCE_CHANGED; nothing is re-rendered.
    """
    try:
        capture, run = _read_scripts(directory)
        if verify_generated_scripts(frozen.manifest, capture, run) != frozen.digest:
            raise GeneratedScriptError("DIGEST_MISMATCH")
    except (InstallationError, GeneratedScriptError):
        refuse(SOURCE_CHANGED, "GENERATED_SCRIPT_CHANGED")
    return frozen.digest
