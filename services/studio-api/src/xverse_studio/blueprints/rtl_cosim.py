"""Static M55 + RTL reference blueprint: ordinary XDL plus the canonical RTL-verification Profile.

The six resources are the normative values of platform feature 024 contracts/reference-xdl.md.
Discovery publishes them with every artifact identity token unresolved, so the project remains
inspectable but cannot pass validation or execution admission until the host operator enrolls an
actual reference bundle and the author explicitly applies that enrolled build. Nothing in this module
enrolls, installs, downloads or starts anything; substitution is a typed tree operation on fixed
leaves and never text replacement.
"""
from __future__ import annotations

from copy import deepcopy
import json
import re

from xverse_studio.xdl.examples import (API_VERSION, PROFILE_NAMESPACE, RTL_DOCUMENTATION_REF as CONTRACT_REF,
                                        RTL_NAMESPACE, RTL_SCHEMA_ID)

BLUEPRINT_ID = "m55-rtl-reference"
TITLE = "M55 + RTL reference"
PROVIDER_ID = "renode.verilator"
RESOURCE_NAMESPACE = "org.xverse.studio.rtl"
FIXTURE_IDENTITY = "m55-apb3-reference-v1"
EVIDENCE_SCOPE = "firmware_rtl_reference"
CASE_IDS = ("poll-and-irq", "irq-disconnected")
TRACE_NONE = {"format": "none"}
TRACE_VCD = {"format": "vcd", "maxBytes": 8388608, "maxCycles": 110000, "signalSet": "reference-public-v1"}
ARTIFACT_TOKENS = ("FIRMWARE_DIGEST", "FIRMWARE_URI", "MODEL_DIGEST", "MODEL_URI", "BUILD_RECEIPT_DIGEST", "BUILD_RECEIPT_URI")
CASE_TOKENS = ("CASE_ID", "IRQ_CONNECTED", "TRACE")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
ARTIFACT_URI = re.compile(r"^urn:xverse:artifact:sha256:[0-9a-f]{64}$")
MAX_DESCRIPTION = 1024
LIMITATIONS = ["Reference-only contract; requires independently enrolled native artifacts.",
               "Static compilation is not execution or runtime acceptance."]
# Project filenames from enrollment-authoring.md §4; the project service adds the xdl/ prefix.
FILENAMES = {"component": "component.xdl.json", "system": "system.xdl.json", "deployment": "deployment.xdl.json",
             "scenario": "scenario.xdl.json", "experiment-lite-profile": "experiment-lite-profile.xdl.json",
             "rtl-verification-profile": "rtl-verification-profile.xdl.json"}
IDENTITIES = {"component": ("Component", "reference-firmware", "1.0.0"), "system": ("System", "m55-reference", "1.0.0"),
              "deployment": ("Deployment", "local-reference", "1.0.0"), "scenario": ("Scenario", "reference-case", "1.0.0"),
              "experiment-lite-profile": ("Profile", "experiment-lite", "0.1.0"),
              "rtl-verification-profile": ("Profile", "rtl-verification", "1.0.0")}
_RTL = ("extensions", RTL_NAMESPACE)
# The only variable leaves (enrollment-authoring.md §5), as typed JSON tree paths.
VARIABLE_LEAVES = {
    "deployment": {("spec", "artifacts", 0, "sourceRef"): "FIRMWARE_URI", ("spec", "artifacts", 0, "digest"): "FIRMWARE_DIGEST",
                   ("spec", "artifacts", 1, "sourceRef"): "MODEL_URI", ("spec", "artifacts", 1, "digest"): "MODEL_DIGEST",
                   ("spec", "artifacts", 2, "sourceRef"): "BUILD_RECEIPT_URI", ("spec", "artifacts", 2, "digest"): "BUILD_RECEIPT_DIGEST"},
    "scenario": {(*_RTL, "firmwareArtifact", "uri"): "FIRMWARE_URI", (*_RTL, "firmwareArtifact", "sha256"): "FIRMWARE_DIGEST",
                 (*_RTL, "modelArtifact", "uri"): "MODEL_URI", (*_RTL, "modelArtifact", "sha256"): "MODEL_DIGEST",
                 (*_RTL, "buildReceiptDigest"): "BUILD_RECEIPT_DIGEST", ("spec", "initialConditions", "caseId"): "CASE_ID",
                 (*_RTL, "caseId"): "CASE_ID", (*_RTL, "irq", "connected"): "IRQ_CONNECTED", (*_RTL, "trace"): "TRACE"},
}
ARTIFACT_IDS = ("firmware", "model", "receipt")


def token(name: str) -> str:
    return "{{" + name + "}}"


def _ref(kind, name, element=None):
    value = {"apiVersion": API_VERSION, "kind": kind, "namespace": RESOURCE_NAMESPACE, "name": name}
    if element is not None:
        value["element"] = element
    return value


def _resource(kind, name, version, spec):
    return {"apiVersion": API_VERSION, "kind": kind,
            "metadata": {"namespace": RESOURCE_NAMESPACE, "name": name, "version": version,
                         "provenance": {"source": CONTRACT_REF, "revision": "1.0", "maturity": "prototype",
                                        "limitations": list(LIMITATIONS)}},
            "spec": spec}


def _profile(name, version, namespace, schema_ref):
    return _resource("Profile", name, version, {"extensionNamespace": namespace, "schemaRef": schema_ref,
                                               "compatibleApiVersions": [API_VERSION], "documentationRef": CONTRACT_REF,
                                               "conflictPolicy": "reject"})


def templates() -> dict[str, dict]:
    """The six normative templates, every substitution leaf still a `{{TOKEN}}` string."""
    lifecycle = {"prepare": "rtl-reference-prepare", "ready": "rtl-reference-ready", "start": "rtl-reference-start",
                 "stop": "rtl-reference-stop", "failure": "rtl-reference-failure", "ownership": "original-public-maestro-service"}
    component = _resource("Component", "reference-firmware", "1.0.0", {
        "capabilities": ["reference-register-test", "reference-irq-test"], "interfaces": [], "endpoints": [], "parameters": []})
    system = _resource("System", "m55-reference", "1.0.0", {
        "nodes": [{"id": "mcu", "roles": ["firmware-rtl-reference"]}],
        "componentInstances": [{"id": "firmware", "componentRef": _ref("Component", "reference-firmware"), "nodeId": "mcu"}],
        "devices": [{"id": "cpu", "nodeId": "mcu", "capabilities": ["cortex-m55-functional"], "supportedRealizationClasses": ["simulated"]},
                    {"id": "ip", "nodeId": "mcu", "capabilities": ["reference-apb3-rtl"], "supportedRealizationClasses": ["simulated"]}],
        "interfaces": [], "endpoints": [], "flows": [],
        "timeDomains": [{"id": "host-observation", "clockClass": "monotonic", "epoch": "backend-task-entry",
                         "rate": "nanoseconds", "monotonic": True}],
        "defaultTimeDomainId": "host-observation"})

    def artifact(identifier, kind, prefix):
        return {"id": identifier, "artifactKind": kind, "version": "1.0.0", "sourceRef": token(prefix + "_URI"),
                "digest": token(prefix + "_DIGEST"), "maturity": "prototype"}

    def binding(element, artifact_ids):
        identifier = element + "-binding"
        return {"id": identifier, "logicalRef": _ref("System", "m55-reference", element), "realizationClass": "simulated",
                "targetId": "rtl-process-target", "artifactIds": list(artifact_ids), "lifecycle": dict(lifecycle),
                "extensions": {PROFILE_NAMESPACE: {"schemaVersion": "0.1", "kind": "realization-intent",
                                                   "target": _ref("Deployment", "local-reference", identifier), "delivery": "staged"}}}
    deployment = _resource("Deployment", "local-reference", "1.0.0", {
        "systemRef": _ref("System", "m55-reference"),
        "targets": [{"id": "rtl-process-target", "targetClass": "process", "capabilities": ["reference-renode-verilator"],
                     "lifecycle": dict(lifecycle)}],
        "artifacts": [artifact("firmware", "firmware", "FIRMWARE"), artifact("model", "model", "MODEL"),
                      artifact("receipt", "data", "BUILD_RECEIPT")],
        "bindings": [binding("cpu", ARTIFACT_IDS), binding("firmware", ["firmware"]), binding("ip", ["model"])],
        "readiness": {"requiredConditions": ["owned-reference-enrolled", "current-byte-identities-match", "execution-capacity-available"],
                      "failurePolicy": "fail-fast"}})
    scenario = _resource("Scenario", "reference-case", "1.0.0", {
        "systemRef": _ref("System", "m55-reference"), "deploymentRef": _ref("Deployment", "local-reference"),
        "initialConditions": {"reset": "reference-contract", "caseId": token("CASE_ID")},
        "steps": [{"id": "run-reference", "actionKind": "start", "targetRef": _ref("System", "m55-reference", "cpu"),
                   "timeDomainId": "host-observation", "schedule": {"at": 0, "unit": "ns"}, "action": {"operation": "run-reference-case"},
                   "extensions": {PROFILE_NAMESPACE: {"schemaVersion": "0.1", "kind": "step-intent",
                                                      "target": _ref("Scenario", "reference-case", "run-reference"),
                                                      "phase": "start", "dependsOn": [], "parameters": []}}}],
        "observers": [{"id": "hardware-capture", "targetRef": _ref("System", "m55-reference", "firmware"), "timeDomainId": "host-observation",
                       "samplingIntent": "Capture all seven contract words after requested virtual intervals of 100ms and 110ms; host receipt time is separate.",
                       "payloadSchema": "urn:xverse:hardware-capture:1.0", "unitSemantics": "unsigned-32-bit-words",
                       "evidenceSinkRef": "urn:xverse:hardware-argus:1.0"}],
        "metrics": [{"id": "reference-case-assessment", "observerIds": ["hardware-capture"],
                     "calculationRef": "urn:xverse:verification:reference-oracle:v1", "unitSemantics": "case-assessment-and-firmware-verdict",
                     "acceptance": "Apply the fixed case oracle to both complete snapshots; retain lifecycle, cleanup and integrity independently."}],
        "acceptanceIntent": "Run the admitted firmware and RTL with the selected fixed case; static readiness alone cannot satisfy acceptance."})
    scenario["extensions"] = {
        PROFILE_NAMESPACE: {"schemaVersion": "0.1", "kind": "scenario-intent", "target": _ref("Scenario", "reference-case"),
                            "seed": {"value": 0, "unitSemantics": "fixed-no-random-stimulus"}, "parameters": [],
                            "fidelityLimitations": ["CPU instruction model is not cycle-accurate.",
                                                    "No mapping between host, requested virtual time and RTL cycles."]},
        RTL_NAMESPACE: {"version": "1.0", "contractRef": CONTRACT_REF, "providerId": PROVIDER_ID, "fixtureIdentity": FIXTURE_IDENTITY,
                        "cpu": {"model": "cortex-m55", "endian": "little", "performanceMips": 100},
                        "memory": {"rom": {"base": 0, "size": 65536}, "ram": {"base": 536870912, "size": 65536},
                                   "mailbox": {"base": 536870912, "size": 16}},
                        "bus": {"kind": "apb3", "base": 1073741824, "size": 256, "dataBits": 32, "addressBits": 8, "alignment": 4,
                                "waitStates": False, "errorResponse": False},
                        "clock": {"ipHz": 1000000, "resetPolarity": "active-high", "assertedResetCycles": 1, "releasedResetCycles": 1},
                        "execution": {"virtualDurationNs": 110000000, "wallTimeoutSeconds": 30, "startupTimeoutSeconds": 10,
                                      "cleanupTimeoutSeconds": 5},
                        "firmwareArtifact": {"uri": token("FIRMWARE_URI"), "sha256": token("FIRMWARE_DIGEST")},
                        "modelArtifact": {"uri": token("MODEL_URI"), "sha256": token("MODEL_DIGEST")},
                        "buildReceiptDigest": token("BUILD_RECEIPT_DIGEST"), "caseId": token("CASE_ID"),
                        "irq": {"modelLine": 0, "nvicLine": 0, "connected": token("IRQ_CONNECTED")}, "trace": token("TRACE")}}
    return {"component": component, "system": system, "deployment": deployment, "scenario": scenario,
            "experiment-lite-profile": _profile("experiment-lite", "0.1.0", PROFILE_NAMESPACE,
                                                "https://xverse.io/profiles/experiment-lite/v0.1/schema.json"),
            "rtl-verification-profile": _profile("rtl-verification", "1.0.0", RTL_NAMESPACE, RTL_SCHEMA_ID)}


def substitute(value, values: dict):
    """Replace whole-leaf `{{TOKEN}}` strings by typed values; unknown or embedded tokens stay untouched."""
    if isinstance(value, str) and value.startswith("{{") and value.endswith("}}") and value[2:-2] in values:
        return deepcopy(values[value[2:-2]])
    if isinstance(value, list):
        return [substitute(item, values) for item in value]
    if isinstance(value, dict):
        return {key: substitute(item, values) for key, item in value.items()}
    return value


def case_values(case_id: str, trace: dict | None = None) -> dict:
    if case_id not in CASE_IDS:
        raise ValueError("Select an admitted reference case.")
    trace = TRACE_NONE if trace is None else trace
    if trace not in (TRACE_NONE, TRACE_VCD):
        raise ValueError("Select an admitted trace mode.")
    return {"CASE_ID": case_id, "IRQ_CONNECTED": case_id == "poll-and-irq", "TRACE": deepcopy(trace)}


def artifact_values(firmware: dict, model: dict, receipt: dict) -> dict:
    """Typed identities from one enrolled tuple; URI and digest must name the same bytes."""
    values = {}
    for prefix, member in (("FIRMWARE", firmware), ("MODEL", model), ("BUILD_RECEIPT", receipt)):
        uri, sha256 = (member or {}).get("uri"), (member or {}).get("sha256")
        if (not isinstance(uri, str) or not isinstance(sha256, str) or not ARTIFACT_URI.fullmatch(uri) or not DIGEST.fullmatch(sha256)
                or uri.rsplit(":", 1)[1] != sha256.removeprefix("sha256:")):
            raise ValueError("An enrolled artifact identity is malformed or its URI and digest disagree.")
        values[prefix + "_URI"], values[prefix + "_DIGEST"] = uri, sha256
    return values


def serialize(resource: dict) -> str:
    """Deterministic JSON source form shared by the blueprint and the hardware authoring panel."""
    return json.dumps(resource, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def static_resources() -> dict[str, dict]:
    """Default case filled in; all six artifact identity tokens deliberately unresolved."""
    return {key: substitute(value, case_values("poll-and-irq")) for key, value in templates().items()}


def documents(resources: dict[str, dict] | None = None) -> dict[str, str]:
    resources = static_resources() if resources is None else resources
    return {FILENAMES[key]: serialize(value) for key, value in resources.items()}


def unresolved_tokens(value, pointer: str = "") -> list[dict]:
    """Every whole-leaf token still present, with its JSON pointer; never coerced into a value."""
    found = []
    if isinstance(value, str) and value.startswith("{{") and value.endswith("}}"):
        found.append({"pointer": pointer, "token": value[2:-2]})
    elif isinstance(value, dict):
        for key, item in value.items():
            found += unresolved_tokens(item, pointer + "/" + str(key).replace("~", "~0").replace("/", "~1"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found += unresolved_tokens(item, f"{pointer}/{index}")
    return found


def locate(resources) -> dict[str, dict]:
    """Find the six exact identities by kind/namespace/name, never by filename or position."""
    found = {}
    for resource in resources:
        metadata = resource.get("metadata") if isinstance(resource, dict) else None
        if not isinstance(metadata, dict) or resource.get("apiVersion") != API_VERSION:
            continue
        for key, (kind, name, _) in IDENTITIES.items():
            if resource.get("kind") == kind and metadata.get("namespace") == RESOURCE_NAMESPACE and metadata.get("name") == name:
                if key in found:
                    raise ValueError("A reference resource identity is duplicated.")
                found[key] = resource
    return found


def _set(value, path, item):
    for part in path[:-1]:
        value = value[part]
    value[path[-1]] = item


def _variable_masked(key: str, resource: dict) -> dict:
    value = deepcopy(resource)
    metadata = value.get("metadata")
    if isinstance(metadata, dict) and "description" in metadata:
        description = metadata.pop("description")
        if not isinstance(description, str) or not 0 < len(description) <= MAX_DESCRIPTION:
            metadata["description"] = description  # Not the permitted presentation-only shape.
    for path in VARIABLE_LEAVES.get(key, {}):
        try:
            _set(value, path, "<variable>")
        except (KeyError, IndexError, TypeError):
            pass  # A missing leaf remains a difference from the template.
    return value


def contract_differences(resources) -> list[str]:
    """Reasons a source set is not the exact template contract (descriptions and variable leaves excepted)."""
    resources = list(resources)
    try:
        found = locate(resources)
    except ValueError as error:
        return [str(error)]
    reasons = [f"Missing {IDENTITIES[key][0]} {IDENTITIES[key][1]}." for key in IDENTITIES if key not in found]
    if len(resources) != len(IDENTITIES):
        reasons.append("The source set must contain exactly the six reference resources.")
    expected = templates()
    for key, resource in found.items():
        if not _strict_equal(_variable_masked(key, resource), _variable_masked(key, expected[key])):
            reasons.append(f"{IDENTITIES[key][0]} {IDENTITIES[key][1]} differs from the fixed reference contract.")
    return reasons


def _strict_equal(left, right) -> bool:
    """Equality without bool/int coercion (Python treats True == 1)."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_strict_equal(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(_strict_equal(a, b) for a, b in zip(left, right))
    return left == right


def apply_enrolled_build(resources: dict[str, dict], build: dict, case_id: str, trace: dict | None = None) -> dict[str, dict]:
    """Candidate Deployment/Scenario values for one enrolled tuple; the four other resources are untouched.

    The input must already be the exact template contract. Descriptions and every other value of the two
    touched resources are preserved; only the documented leaves change. This grants no authority: preflight
    independently resolves the tuple against current host enrollment.
    """
    reasons = contract_differences(list(resources.values()))
    if reasons:
        raise ValueError(" ".join(reasons))
    found = locate(resources.values())
    values = {**artifact_values(build.get("firmwareArtifact"), build.get("modelArtifact"), build.get("buildReceipt")),
              **case_values(case_id, trace)}
    result = {}
    for key in ("deployment", "scenario"):
        candidate = deepcopy(found[key])
        if key == "deployment" and [a.get("id") for a in candidate["spec"]["artifacts"]] != list(ARTIFACT_IDS):
            raise ValueError("Deployment artifact declarations are not in the fixed firmware/model/receipt order.")
        for path, name in VARIABLE_LEAVES[key].items():
            _set(candidate, path, deepcopy(values[name]))
        result[key] = candidate
    return result


def example() -> dict:
    """Inert catalog entry; selecting it never installs, enrolls or invokes provider code."""
    return {"id": BLUEPRINT_ID, "entryId": BLUEPRINT_ID, "name": TITLE,
            "description": "Author the M55 firmware and APB3 RTL reference with the canonical RTL-verification Profile. "
                           "Artifact identities stay unresolved until an enrolled build is applied.",
            "version": "1.0.0", "scope": EVIDENCE_SCOPE, "maturity": "prototype", "providerId": PROVIDER_ID,
            "documents": documents(), "parameters": [],
            "hardwareVerification": {"contractRef": CONTRACT_REF, "profileNamespace": RTL_NAMESPACE, "fixtureIdentity": FIXTURE_IDENTITY,
                                     "caseIds": list(CASE_IDS), "artifactTokens": list(ARTIFACT_TOKENS)},
            "profileRefs": [{"namespace": PROFILE_NAMESPACE, "version": "0.1.0"}, {"namespace": RTL_NAMESPACE, "version": "1.0.0"}],
            "expectedObservations": ["After an enrolled run: seven captured contract words at two requested virtual intervals, "
                                     "with firmware verdict and case assessment kept separate from lifecycle, cleanup and integrity."],
            "limitations": ["Static source: the six artifact identity tokens are unresolved, so validation fails and execution is blocked.",
                            "Host enrollment of the reference bundle plus Apply enrolled build is required before preflight can pass.",
                            "Reference-only M55/APB3 contract; no other SoC, user IP, cycle accuracy or Palladium equivalence is claimed."]}
