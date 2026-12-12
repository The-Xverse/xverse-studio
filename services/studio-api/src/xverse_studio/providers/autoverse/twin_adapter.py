"""Installed provider for the Autoverse AEB E/E digital twin; never accepts executable instructions from XDL."""
from copy import deepcopy
from pathlib import Path
import platform
import subprocess
from ruamel.yaml import YAML
from xverse_studio.blueprints.autoverse_twin import resources, NAMESPACE, CONTRACT_REF, PROVIDER_ID, INPUT_SURFACE
from xverse_studio.storage.core import digest
from .installation import InstallationError
from .twin_installation import verify

EXTERNAL_CONTRACT = {"version": "1.0", "kind": "communication", "providerId": PROVIDER_ID,
                     "contractRef": CONTRACT_REF, "feedback": "externally-managed-asynchronous-communication"}
# Every module the twin worker loads, and the blueprint and contract it is admitted against (SR-010).
IMPLEMENTATION_FILES = ("twin_adapter.py", "twin_installation.py", "twin_worker.py", "worker.py", "installation.py",
                        "adapter.py", "input.py", "working_state.py", "carla_probe.py", "carla_prepare.py",
                        "public_entry.py", "zenoh_bridge.py", "controls.py",
                        "../../blueprints/autoverse_twin.py", "../../blueprints/autoverse-twin-contract.json")


def configuration(documents, compiled):
    """Exact supported source mapping: only the duration may differ from the packaged blueprint."""
    if not compiled.get("valid"):
        return None
    try:
        actual = {Path(name).name: YAML(typ="safe").load(source) for name, source in documents.items()}
        expected = resources()
        if len(actual) != len(documents) or set(actual) != set(expected):
            return None
        extension = actual["scenario.xdl.yaml"]["extensions"][NAMESPACE]
        duration = extension["durationSeconds"]
        if type(duration) is not int or not 30 <= duration <= 1800 or extension["inputSurface"] != INPUT_SURFACE:
            return None
        expected["scenario.xdl.yaml"]["extensions"][NAMESPACE]["durationSeconds"] = duration
        for name in actual:
            value = deepcopy(actual[name])
            for key in ("description", "provenance", "labels", "annotations"):
                value.get("metadata", {}).pop(key, None)
                expected[name]["metadata"].pop(key, None)
            if digest(value) != digest(expected[name]):
                return None
        return {"contractRef": CONTRACT_REF, "durationSeconds": duration, "physicalEffects": False, "inputSurface": INPUT_SURFACE,
                "simulatorAdvancement": "public-vehicle-cli-synchronous", "fixedDeltaSeconds": 0.05,
                "sourceClockMapping": "unavailable", "randomness": "external_uncontrolled_no_applied_seed"}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


class AutoverseTwinProvider:
    worker_module = "xverse_studio.providers.autoverse.twin_worker"
    controls = ["stop", "cancel"]

    def __init__(self, installation):
        self.installation = deepcopy(installation)

    def descriptor(self):
        here = Path(__file__).parent
        implementation = digest(b"".join((here / name).read_bytes() for name in IMPLEMENTATION_FILES))
        return {"providerId": PROVIDER_ID, "providerVersion": "0.1.0", "contractVersion": "1.0",
                "name": "Autoverse AEB E/E digital twin", "maturity": "prototype", "available": True,
                "hostCompatible": platform.system() == "Linux", "supportedHostOS": ["Linux"], "architectures": ["x86_64"],
                "evidenceScope": "external_demo", "implementationDigest": implementation,
                "installationDigest": self.installation["identityDigest"], "operations": ["start", *self.controls],
                "clockDomains": ["host-runtime"], "realizationClasses": ["simulated", "virtual"],
                "targetClasses": ["process", "container"], "hostExecutionClass": "native-process-and-existing-containers",
                "connectionContracts": {"externalRuntime": EXTERNAL_CONTRACT},
                "supportedInputSurfaces": [INPUT_SURFACE],
                "inputSurface": {"kind": "external-driver", "version": "1.0"},
                "limits": {"maxDurationSeconds": 1800, "maxConcurrentRuns": 1, "maxElements": 10, "maxConnections": 32},
                "capabilityRecords": [{"kind": kind, "targetClass": "process", "legalStates": ["ready"] if kind == "start" else ["preparing", "running", "ready"],
                    "parametersSchema": {"type": "object", "additionalProperties": False},
                    "authorityRequirements": ["native-backend-owned", "exclusive-demo-installation"], "physicalEffects": False} for kind in ["start", *self.controls]],
                "limitations": ["Linux installation only; external simulation time and deterministic replay unavailable.",
                                "Engineering digital twin: vehicle-network protocols are functional with no timing guarantee; not verification evidence.",
                                "Studio publishes no driver input; an external driver drives through the run's Zenoh router."]}

    def readiness(self, documents, compiled, provider_id, provider, active_count):
        config = configuration(documents, compiled)
        code = None
        if config is None:
            code = "AUTOVERSE_SOURCE_UNSUPPORTED"
        elif active_count:
            code = "RESOURCE_BUSY"
        else:
            try:
                verify(self.installation)
            except (InstallationError, OSError, subprocess.SubprocessError) as error:
                code = str(error) if isinstance(error, InstallationError) else "AUTOVERSE_INSTALLATION_UNAVAILABLE"
        fact = {"status": "blocked" if code else "available", "message": code or "Pinned existing twin installation is available; exclusive ownership is acquired only by the worker.",
                "facts": {"installationDigest": self.installation["identityDigest"], "reserved": False}}
        checks = {key: deepcopy(fact) for key in ("provider", "artifacts", "resources", "ownership", "target", "authority")}
        checks["backend"] = {"status": "available", "message": "The native Studio control service is available."}
        checks["model"] = {"status": "valid" if compiled.get("valid") else "invalid", "message": "Authoritative XDL compilation is evaluated separately from live readiness."}
        checks["capabilities"] = {"status": "compatible" if config else "unsupported", "message": "Exact supported source mapping evaluated; unsupported semantic edits block execution."}
        checks["clocks"] = {"status": "compatible", "message": "Host receipt time only; source simulation time remains unmapped.", "facts": {"sourceMapping": "unavailable"}}
        errors = [] if not code else [{"code": code, "severity": "error", "message": "The installed twin cannot start: " + code,
                                     "remediation": "Restore the pinned, stopped twin installation or resolve the reported resource conflict, then preflight again."}]
        return checks, errors, config if not code else None, self.descriptor()["limits"]

    def run_metadata(self, config):
        return {"inputSurface": {"kind": "external-driver", "version": "1.0", "location": "Studio host",
                "instructions": "Studio starts and observes the twin but publishes no driver input. Drive with an external driver "
                                "connected to the run's Zenoh router at tcp/127.0.0.1:7447, for example the Autoverse scripted AEB "
                                "driver (bridges/carla/examples/aeb_demo_driver.py)."}}
