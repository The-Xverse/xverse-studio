"""Declarative blueprint for the zonal AEB E/E digital twin of the Autoverse demo.

Loading it starts nothing. The twin's ECUs run in pre-created containers (one network namespace
per ECU) that the separately installed ``autoverse.ee-twin`` provider enrolls by identity. The
routes below describe the twin's actual vehicle-network interfaces (CAN FD frames and SOME/IP
services realized by the X-COM vehicle-protocol capability) and its plant boundary to CARLA;
they are inert presentation of the declared topology, not executable instructions.
"""
from copy import deepcopy
import hashlib
from pathlib import Path

from xverse_studio.xdl.examples import (API_VERSION, PROFILE_NAMESPACE, dump_yaml,
    NATIVE_RUNTIME_NAMESPACE as NAMESPACE, NATIVE_RUNTIME_SCHEMA_ID as SCHEMA_ID)
from xverse_studio.blueprints.autoverse import reference, resource

CONTRACT_REF = "urn:xverse:studio:autoverse:ee-twin:1.0"
PROVIDER_ID = "autoverse.ee-twin"
INPUT_SURFACE = "external-driver"
CONTRACT_FILE = "autoverse-twin-contract.json"
ROLES = {"carla": "Vehicle physics (CARLA)", "vcu": "Vehicle control unit (propulsion)",
         "front-zone": "Front zonal ECU (Zephyr native_sim)", "chassis-zone": "Chassis zonal ECU (Zephyr native_sim)",
         "vc-hpc": "Vehicle Control HPC (arbiter, fallback supervisor, radar-only AEB)",
         "adas-hpc": "ADAS/AD HPC (S-CORE AEB)", "radar": "Smart front radar model",
         "brake-esc": "Legacy brake/ESC model", "backbone": "Backbone switch and CAN hub",
         "driver": "External driver (observed only)"}
# ECUs are devices (their feedback loops, e.g. VC HPC <-> chassis zone, are legal between devices);
# the S-CORE AEB application on the ADAS/AD HPC and the external driver are software components.
SOFTWARE_COMPONENTS = {"adas-hpc", "driver"}
LOGICAL_DEVICES = {"carla", "vcu", "front-zone", "chassis-zone", "vc-hpc", "radar", "brake-esc", "backbone"}
REALIZATIONS = {"carla": "simulated", "vcu": "virtual", "front-zone": "virtual", "chassis-zone": "virtual",
                "vc-hpc": "virtual", "adas-hpc": "virtual", "radar": "virtual", "brake-esc": "virtual",
                "backbone": "virtual", "driver": "virtual"}
CONTAINERS = ("backbone", "vc-hpc", "front-zone", "chassis-zone", "adas-hpc", "radar", "brake-esc")
# (route, source, destinations, payload schema, unit). Vehicle-network routes name the protocol
# realization; the X-COM binding table generated from the twin's own XDL is authoritative.
ROUTES = [
    ("radar-object-can", "radar", ["front-zone"], "urn:xverse:autoverse:twin:canfd-radar-obj-front:e2e-p11:v1", "N/A"),
    ("radar-service-adas", "front-zone", ["adas-hpc"], "urn:xverse:autoverse:twin:someip-0x1001-0x8001:e2e-p05:v1", "N/A"),
    ("radar-service-direct", "front-zone", ["vc-hpc"], "urn:xverse:autoverse:twin:someip-0x1001-0x8002:e2e-p05:v1", "N/A"),
    ("vehicle-state-service", "vc-hpc", ["adas-hpc"], "urn:xverse:autoverse:twin:someip-0x1102-0x8001:e2e-p05:v1", "N/A"),
    ("aeb-request-service", "adas-hpc", ["vc-hpc"], "urn:xverse:autoverse:twin:someip-0x0bb9-0x8001:e2e-p05:v1", "N/A"),
    ("brake-request-service", "vc-hpc", ["chassis-zone"], "urn:xverse:autoverse:twin:someip-0x1201-0x8001:e2e-p05-secoc:v1", "N/A"),
    ("brake-request-can", "chassis-zone", ["brake-esc"], "urn:xverse:autoverse:twin:canfd-brk-req:e2e-p11-secoc:v1", "N/A"),
    ("wheel-speeds-can", "brake-esc", ["chassis-zone"], "urn:xverse:autoverse:twin:canfd-esc-wheel-speeds:e2e-p11:v1", "N/A"),
    ("esc-status-can", "brake-esc", ["chassis-zone"], "urn:xverse:autoverse:twin:canfd-esc-status:e2e-p11:v1", "N/A"),
    ("chassis-motion-service", "chassis-zone", ["vc-hpc"], "urn:xverse:autoverse:twin:someip-0x1101-0x8001:e2e-p05:v1", "N/A"),
    ("radar-detections", "carla", ["radar"], "urn:xverse:autoverse:twin:plant-radar:v1", "m"),
    ("wheel-motion", "carla", ["brake-esc"], "urn:xverse:autoverse:twin:plant-wheels:v1", "km/h"),
    ("brake-actuation", "brake-esc", ["carla", "driver"], "urn:xverse:autoverse:twin:plant-brake:v1", "scalar"),
    ("driver-throttle", "driver", ["vcu"], "urn:xverse:autoverse:wire-utf8-number:v1", "scalar"),
    ("driver-brake", "driver", ["vcu"], "urn:xverse:autoverse:wire-utf8-number:v1", "scalar"),
    ("driver-steering", "driver", ["carla"], "urn:xverse:autoverse:wire-utf8-number:v1", "scalar"),
    ("vcu-throttle", "vcu", ["carla", "driver"], "urn:xverse:autoverse:wire-utf8-number:v1", "scalar"),
    ("vehicle-speed", "carla", ["vcu", "driver"], "urn:xverse:autoverse:wire-utf8-number:v1", "km/h"),
]


def resources():
    interfaces = [{"id": name, "direction": "bidirectional", "payloadSchema": schema, "unitSemantics": unit,
                   "compatibility": "exact"} for name, _, _, schema, unit in ROUTES]
    endpoints, flows = [], []
    for name, source, destinations, _, _ in ROUTES:
        source_id = name + "-out"
        endpoints.append({"id": source_id, "ownerId": source, "interfaceId": name, "direction": "output"})
        targets = []
        for destination in destinations:
            identifier = name + "-" + destination + "-in"
            endpoints.append({"id": identifier, "ownerId": destination, "interfaceId": name, "direction": "input"})
            targets.append(identifier)
        flows.append({"id": name + "-flow", "sourceEndpointId": source_id, "destinationEndpointIds": targets,
                      "interfaceId": name, "deliveryIntent": "best-effort", "timeDomainId": "host-runtime"})
    result = {}
    for identifier in ROLES:
        if identifier not in SOFTWARE_COMPONENTS:
            continue
        used = {name for name, source, destinations, _, _ in ROUTES if identifier == source or identifier in destinations}
        result[identifier + ".xdl.yaml"] = resource("Component", identifier, {
            "capabilities": ["autoverse-twin-" + identifier], "interfaces": [deepcopy(i) for i in interfaces if i["id"] in used],
            "endpoints": [], "parameters": [],
        }, ROLES[identifier])
    system = resource("System", "autoverse-ee-twin", {
        "nodes": [{"id": key + "-node", "roles": [label]} for key, label in ROLES.items()],
        "componentInstances": [{"id": key, "componentRef": reference("Component", key), "nodeId": key + "-node"}
                               for key in ROLES if key in SOFTWARE_COMPONENTS],
        "devices": [{"id": key, "capabilities": ["autoverse-twin-" + key], "supportedRealizationClasses": [REALIZATIONS[key]],
                     "nodeId": key + "-node"} for key in ROLES if key in LOGICAL_DEVICES],
        "interfaces": interfaces, "endpoints": endpoints, "flows": flows,
        "timeDomains": [{"id": "host-runtime", "clockClass": "monotonic", "epoch": "run-start", "rate": "1", "monotonic": True}],
        "defaultTimeDomainId": "host-runtime",
    }, "Zonal AEB E/E digital twin: Zephyr zonal ECUs, Vehicle Control HPC and S-CORE ADAS/AD HPC on CAN FD and Ethernet.")
    system["extensions"] = {NAMESPACE: {"version": "1.0", "kind": "communication", "providerId": PROVIDER_ID,
                                        "contractRef": CONTRACT_REF, "feedback": "externally-managed-asynchronous-communication"}}
    lifecycle = {name: "autoverse-twin-" + name for name in ("prepare", "ready", "start", "stop", "failure")}
    deployment = resource("Deployment", "local-autoverse-ee-twin", {
        "systemRef": reference("System", "autoverse-ee-twin"),
        "targets": [{"id": key + "-target", "targetClass": "container" if key in CONTAINERS else "process",
                     "capabilities": ["autoverse-twin-" + key], "lifecycle": lifecycle} for key in ROLES],
        "artifacts": [{"id": "autoverse-twin-contract", "artifactKind": "integration-contract", "version": "1.0.0",
                       "sourceRef": CONTRACT_REF, "digest": "sha256:" + hashlib.sha256(Path(__file__).with_name(CONTRACT_FILE).read_bytes()).hexdigest(),
                       "maturity": "prototype", "limitations": ["The contract file is packaged; the twin's images, binaries and containers require separately pinned installation identities."]}],
        "bindings": [{"id": key + "-binding", "logicalRef": reference("System", "autoverse-ee-twin", key),
                      "realizationClass": REALIZATIONS[key], "targetId": key + "-target",
                      "artifactIds": ["autoverse-twin-contract"], "lifecycle": lifecycle} for key in ROLES],
        "readiness": {"requiredConditions": ["autoverse-twin-installation-pinned", "twin-containers-created-and-stopped", "exclusive-demo-ownership"], "failurePolicy": "fail-fast"},
    }, "Native Linux installation of the Autoverse AEB E/E digital twin.")
    scenario = resource("Scenario", "aeb-twin-drive", {
        "systemRef": reference("System", "autoverse-ee-twin"), "deploymentRef": reference("Deployment", "local-autoverse-ee-twin"),
        "initialConditions": {"driverSurface": INPUT_SURFACE, "initialBrakingRequest": 0, "initialCruiseRequest": False,
                              "initialReverseRequest": False, "simulatorAdvancement": "public-vehicle-cli-synchronous", "fixedDeltaSeconds": 0.05},
        "steps": [{"id": "start-twin", "actionKind": "start", "targetRef": reference("System", "autoverse-ee-twin", "carla"),
                   "timeDomainId": "host-runtime", "schedule": {"at": 0, "unit": "s"}, "action": {"operation": "run-autoverse-ee-twin"}}],
        "observers": [{"id": "autoverse-telemetry", "targetRef": reference("System", "autoverse-ee-twin", "vehicle-speed-flow"),
                       "timeDomainId": "host-runtime", "samplingIntent": "Bounded latest interface observations; source simulation time unavailable and receipt age separate.",
                       "payloadSchema": "urn:xverse:studio:autoverse:telemetry:v1", "unitSemantics": "per-field",
                       "evidenceSinkRef": "urn:xverse:studio:autoverse:journal"},
                      {"id": "twin-vc-hpc", "targetRef": reference("System", "autoverse-ee-twin", "vc-hpc"),
                       "timeDomainId": "host-runtime", "samplingIntent": "Latest Vehicle Control HPC status line (configuration, request source, brake, protected-PDU counters), read from its owned container output.",
                       "payloadSchema": "urn:xverse:studio:autoverse:twin-vc-status:v1", "unitSemantics": "per-field",
                       "evidenceSinkRef": "urn:xverse:studio:autoverse:journal"}],
        "metrics": [{"id": "reported-speed", "observerIds": ["autoverse-telemetry"],
                     "calculationRef": "urn:xverse:studio:autoverse:reported-speed-intent:v1", "unitSemantics": "km/h",
                     "acceptance": "Opaque metric intent only; no compatible evaluator or verdict is claimed."}],
        "acceptanceIntent": "Start the complete twin, let an external driver approach a stopped obstacle, observe the stop and stop the twin; process startup alone is not successful vehicle control.",
    }, "Driving the twin with an external driver; Studio owns the lifecycle and observes.")
    scenario["extensions"] = {
        PROFILE_NAMESPACE: {"schemaVersion": "0.1", "kind": "scenario-intent", "target": reference("Scenario", "aeb-twin-drive"),
                            "seed": {"value": 0, "unitSemantics": "not-a-determinism-claim"}, "parameters": [],
                            "fidelityLimitations": ["An engineering digital twin with an external runtime; no deterministic replay, timing guarantee or scientific model equivalence is claimed."]},
        NAMESPACE: {"version": "1.0", "kind": "scenario", "providerId": PROVIDER_ID, "contractRef": CONTRACT_REF,
                    "durationSeconds": 600, "inputSurface": INPUT_SURFACE},
    }
    result.update({"system.xdl.yaml": system, "deployment.xdl.yaml": deployment, "scenario.xdl.yaml": scenario})
    for name, namespace, schema, version, documentation in [
        ("experiment-lite", PROFILE_NAMESPACE, "https://xverse.io/profiles/experiment-lite/v0.1/schema.json", "0.1.0", "https://xverse.io/profiles/experiment-lite/v0.1/README.md"),
        ("native-runtime", NAMESPACE, SCHEMA_ID, "1.0.0", "urn:xverse:studio:native-runtime:1.0"),
    ]:
        profile = resource("Profile", name, {"extensionNamespace": namespace, "schemaRef": schema,
            "compatibleApiVersions": [API_VERSION], "documentationRef": documentation, "conflictPolicy": "reject"}, "Declarative profile; no installation or execution authority.")
        profile["metadata"]["version"] = version
        profile["metadata"]["provenance"]["source"] = CONTRACT_REF
        result[name + "-profile.xdl.yaml"] = profile
    for value in result.values():
        value["metadata"]["provenance"]["source"] = CONTRACT_REF
        value["metadata"]["provenance"]["limitations"] = [
            "Requires the separately installed AEB E/E twin (pre-created ECU containers, CARLA, Zenoh); loading starts nothing.",
            "Engineering demonstration: vehicle-network protocols are functional with no timing guarantee; not verification evidence."]
    return result


def documents():
    return {name: dump_yaml(value) for name, value in resources().items()}


def example():
    return {"id": "autoverse-ee-twin", "entryId": "autoverse-ee-twin", "name": "Autoverse AEB E/E digital twin",
            "description": "Load the zonal AEB E/E twin: Zephyr zonal ECUs, Vehicle Control HPC and S-CORE ADAS/AD HPC on CAN FD and Ethernet, with CARLA for physics only.",
            "version": "1.0.0", "scope": "external_demo", "maturity": "prototype", "providerId": PROVIDER_ID,
            "documents": documents(), "parameters": [],
            "profileRefs": [{"namespace": PROFILE_NAMESPACE, "version": "0.1.0"}, {"namespace": NAMESPACE, "version": "1.0.0"}],
            "expectedObservations": ["Vehicle speed from the admitted vehicle interfaces and the Vehicle Control HPC status (configuration, request source, brake, protected-PDU counters)."],
            "limitations": ["Loading the declaration starts nothing. The native AEB E/E twin provider installation and readiness are required.",
                            "Linux provider; the driver is external (for example the scripted AEB driver); Studio publishes no driver input.",
                            "Engineering demonstration, not verification evidence; source simulation time and deterministic replay remain unavailable."]}
