"""Developer XDL resources and session parameters (contracts/dev-xdl.md).

The five normative template files are embedded below as byte-identical constants
(`test_dev_xdl_templates_match_contract` / DP-01 compare them with the platform contract files).
Pure: no I/O, no execution.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
import re

TEMPLATES = {
    "component.xdl.template.json": r'''{
  "apiVersion": "xverse.io/xdl/v1alpha1",
  "kind": "Component",
  "metadata": {
    "namespace": "org.xverse.studio.rtl-dev",
    "name": "reference-firmware",
    "version": "1.0.0",
    "provenance": {
      "source": "urn:xverse:verification:m55-apb3-reference:v1",
      "revision": "1.0",
      "maturity": "prototype",
      "limitations": [
        "Developer session only; exploratory observations, never a verification verdict.",
        "Static compilation is not execution or runtime acceptance."
      ]
    }
  },
  "spec": {
    "capabilities": [
      "reference-register-test",
      "reference-irq-test"
    ],
    "interfaces": [],
    "endpoints": [],
    "parameters": []
  }
}
''',
    "system.xdl.template.json": r'''{
  "apiVersion": "xverse.io/xdl/v1alpha1",
  "kind": "System",
  "metadata": {
    "namespace": "org.xverse.studio.rtl-dev",
    "name": "m55-reference",
    "version": "1.0.0",
    "provenance": {
      "source": "urn:xverse:verification:m55-apb3-reference:v1",
      "revision": "1.0",
      "maturity": "prototype",
      "limitations": [
        "Developer session only; exploratory observations, never a verification verdict.",
        "Static compilation is not execution or runtime acceptance."
      ]
    }
  },
  "spec": {
    "nodes": [
      {
        "id": "mcu",
        "roles": [
          "firmware-rtl-reference"
        ]
      }
    ],
    "componentInstances": [
      {
        "id": "firmware",
        "componentRef": {
          "apiVersion": "xverse.io/xdl/v1alpha1",
          "kind": "Component",
          "namespace": "org.xverse.studio.rtl-dev",
          "name": "reference-firmware"
        },
        "nodeId": "mcu"
      }
    ],
    "devices": [
      {
        "id": "cpu",
        "nodeId": "mcu",
        "capabilities": [
          "cortex-m55-functional"
        ],
        "supportedRealizationClasses": [
          "simulated"
        ]
      },
      {
        "id": "ip",
        "nodeId": "mcu",
        "capabilities": [
          "reference-apb3-rtl"
        ],
        "supportedRealizationClasses": [
          "simulated"
        ]
      }
    ],
    "interfaces": [],
    "endpoints": [],
    "flows": [],
    "timeDomains": [
      {
        "id": "host-observation",
        "clockClass": "monotonic",
        "epoch": "backend-task-entry",
        "rate": "nanoseconds",
        "monotonic": true
      }
    ],
    "defaultTimeDomainId": "host-observation"
  }
}
''',
    "deployment.xdl.template.json": r'''{
  "apiVersion": "xverse.io/xdl/v1alpha1",
  "kind": "Deployment",
  "metadata": {
    "namespace": "org.xverse.studio.rtl-dev",
    "name": "local-reference",
    "version": "1.0.0",
    "provenance": {
      "source": "urn:xverse:verification:m55-apb3-reference:v1",
      "revision": "1.0",
      "maturity": "prototype",
      "limitations": [
        "Developer session only; exploratory observations, never a verification verdict.",
        "Static compilation is not execution or runtime acceptance."
      ]
    }
  },
  "spec": {
    "systemRef": {
      "apiVersion": "xverse.io/xdl/v1alpha1",
      "kind": "System",
      "namespace": "org.xverse.studio.rtl-dev",
      "name": "m55-reference"
    },
    "targets": [
      {
        "id": "rtl-process-target",
        "targetClass": "process",
        "capabilities": [
          "developer-renode-verilator"
        ],
        "lifecycle": {
          "prepare": "rtl-developer-prepare",
          "ready": "rtl-developer-ready",
          "start": "rtl-developer-start",
          "stop": "rtl-developer-stop",
          "failure": "rtl-developer-failure",
          "ownership": "original-public-maestro-service"
        }
      }
    ],
    "artifacts": [
      {
        "id": "firmware",
        "artifactKind": "firmware",
        "version": "1.0.0",
        "sourceRef": "{{FIRMWARE_URI}}",
        "digest": "{{FIRMWARE_DIGEST}}",
        "maturity": "prototype"
      },
      {
        "id": "model",
        "artifactKind": "model",
        "version": "1.0.0",
        "sourceRef": "{{MODEL_URI}}",
        "digest": "{{MODEL_DIGEST}}",
        "maturity": "prototype"
      },
      {
        "id": "hdk",
        "artifactKind": "data",
        "version": "1.0.0",
        "sourceRef": "{{HDK_URI}}",
        "digest": "{{HDK_MANIFEST_DIGEST}}",
        "maturity": "prototype"
      }
    ],
    "bindings": [
      {
        "id": "cpu-binding",
        "logicalRef": {
          "apiVersion": "xverse.io/xdl/v1alpha1",
          "kind": "System",
          "namespace": "org.xverse.studio.rtl-dev",
          "name": "m55-reference",
          "element": "cpu"
        },
        "realizationClass": "simulated",
        "targetId": "rtl-process-target",
        "artifactIds": [
          "firmware",
          "model",
          "hdk"
        ],
        "lifecycle": {
          "prepare": "rtl-developer-prepare",
          "ready": "rtl-developer-ready",
          "start": "rtl-developer-start",
          "stop": "rtl-developer-stop",
          "failure": "rtl-developer-failure",
          "ownership": "original-public-maestro-service"
        },
        "extensions": {
          "io.xverse.experiment": {
            "schemaVersion": "0.1",
            "kind": "realization-intent",
            "target": {
              "apiVersion": "xverse.io/xdl/v1alpha1",
              "kind": "Deployment",
              "namespace": "org.xverse.studio.rtl-dev",
              "name": "local-reference",
              "element": "cpu-binding"
            },
            "delivery": "staged"
          }
        }
      },
      {
        "id": "firmware-binding",
        "logicalRef": {
          "apiVersion": "xverse.io/xdl/v1alpha1",
          "kind": "System",
          "namespace": "org.xverse.studio.rtl-dev",
          "name": "m55-reference",
          "element": "firmware"
        },
        "realizationClass": "simulated",
        "targetId": "rtl-process-target",
        "artifactIds": [
          "firmware"
        ],
        "lifecycle": {
          "prepare": "rtl-developer-prepare",
          "ready": "rtl-developer-ready",
          "start": "rtl-developer-start",
          "stop": "rtl-developer-stop",
          "failure": "rtl-developer-failure",
          "ownership": "original-public-maestro-service"
        },
        "extensions": {
          "io.xverse.experiment": {
            "schemaVersion": "0.1",
            "kind": "realization-intent",
            "target": {
              "apiVersion": "xverse.io/xdl/v1alpha1",
              "kind": "Deployment",
              "namespace": "org.xverse.studio.rtl-dev",
              "name": "local-reference",
              "element": "firmware-binding"
            },
            "delivery": "staged"
          }
        }
      },
      {
        "id": "ip-binding",
        "logicalRef": {
          "apiVersion": "xverse.io/xdl/v1alpha1",
          "kind": "System",
          "namespace": "org.xverse.studio.rtl-dev",
          "name": "m55-reference",
          "element": "ip"
        },
        "realizationClass": "simulated",
        "targetId": "rtl-process-target",
        "artifactIds": [
          "model"
        ],
        "lifecycle": {
          "prepare": "rtl-developer-prepare",
          "ready": "rtl-developer-ready",
          "start": "rtl-developer-start",
          "stop": "rtl-developer-stop",
          "failure": "rtl-developer-failure",
          "ownership": "original-public-maestro-service"
        },
        "extensions": {
          "io.xverse.experiment": {
            "schemaVersion": "0.1",
            "kind": "realization-intent",
            "target": {
              "apiVersion": "xverse.io/xdl/v1alpha1",
              "kind": "Deployment",
              "namespace": "org.xverse.studio.rtl-dev",
              "name": "local-reference",
              "element": "ip-binding"
            },
            "delivery": "staged"
          }
        }
      }
    ],
    "readiness": {
      "requiredConditions": [
        "developer-hdk-enrolled",
        "admitted-developer-firmware",
        "execution-capacity-available"
      ],
      "failurePolicy": "fail-fast"
    }
  }
}
''',
    "scenario.xdl.template.json": r'''{
  "apiVersion": "xverse.io/xdl/v1alpha1",
  "kind": "Scenario",
  "metadata": {
    "namespace": "org.xverse.studio.rtl-dev",
    "name": "developer-session",
    "version": "1.0.0",
    "provenance": {
      "source": "urn:xverse:verification:m55-apb3-reference:v1",
      "revision": "1.0",
      "maturity": "prototype",
      "limitations": [
        "Developer session only; exploratory observations, never a verification verdict.",
        "Static compilation is not execution or runtime acceptance."
      ]
    }
  },
  "spec": {
    "systemRef": {
      "apiVersion": "xverse.io/xdl/v1alpha1",
      "kind": "System",
      "namespace": "org.xverse.studio.rtl-dev",
      "name": "m55-reference"
    },
    "deploymentRef": {
      "apiVersion": "xverse.io/xdl/v1alpha1",
      "kind": "Deployment",
      "namespace": "org.xverse.studio.rtl-dev",
      "name": "local-reference"
    },
    "initialConditions": {
      "reset": "reference-contract",
      "sessionKind": "{{SESSION_KIND}}"
    },
    "steps": [
      {
        "id": "run-developer-session",
        "actionKind": "start",
        "targetRef": {
          "apiVersion": "xverse.io/xdl/v1alpha1",
          "kind": "System",
          "namespace": "org.xverse.studio.rtl-dev",
          "name": "m55-reference",
          "element": "cpu"
        },
        "timeDomainId": "host-observation",
        "schedule": {
          "at": 0,
          "unit": "ns"
        },
        "action": {
          "operation": "run-developer-session"
        },
        "extensions": {
          "io.xverse.experiment": {
            "schemaVersion": "0.1",
            "kind": "step-intent",
            "target": {
              "apiVersion": "xverse.io/xdl/v1alpha1",
              "kind": "Scenario",
              "namespace": "org.xverse.studio.rtl-dev",
              "name": "developer-session",
              "element": "run-developer-session"
            },
            "phase": "start",
            "dependsOn": [],
            "parameters": []
          }
        }
      }
    ],
    "observers": [
      {
        "id": "developer-observation",
        "targetRef": {
          "apiVersion": "xverse.io/xdl/v1alpha1",
          "kind": "System",
          "namespace": "org.xverse.studio.rtl-dev",
          "name": "m55-reference",
          "element": "firmware"
        },
        "timeDomainId": "host-observation",
        "samplingIntent": "Read the four RAM mailbox words once when the session ends; no MMIO address is read.",
        "payloadSchema": "urn:xverse:dx-observation:1.0",
        "unitSemantics": "unsigned-32-bit-words",
        "evidenceSinkRef": "urn:xverse:dx-argus:1.0"
      }
    ],
    "metrics": [
      {
        "id": "developer-observation-record",
        "observerIds": [
          "developer-observation"
        ],
        "calculationRef": "urn:xverse:development:no-assessment:v1",
        "unitSemantics": "observation-only",
        "acceptance": "Exploratory observation only; no firmware verdict or case assessment is computed."
      }
    ],
    "acceptanceIntent": "Exploratory developer session; it never produces a verification verdict."
  },
  "extensions": {
    "io.xverse.experiment": {
      "schemaVersion": "0.1",
      "kind": "scenario-intent",
      "target": {
        "apiVersion": "xverse.io/xdl/v1alpha1",
        "kind": "Scenario",
        "namespace": "org.xverse.studio.rtl-dev",
        "name": "developer-session"
      },
      "seed": {
        "value": 0,
        "unitSemantics": "fixed-no-random-stimulus"
      },
      "parameters": "{{SESSION_PARAMETERS}}",
      "fidelityLimitations": [
        "CPU instruction model is not cycle-accurate.",
        "No mapping between host, requested virtual time and RTL cycles."
      ]
    }
  }
}
''',
    "experiment-lite-profile.xdl.template.json": r'''{
  "apiVersion": "xverse.io/xdl/v1alpha1",
  "kind": "Profile",
  "metadata": {
    "namespace": "org.xverse.studio.rtl-dev",
    "name": "experiment-lite",
    "version": "0.1.0",
    "provenance": {
      "source": "urn:xverse:verification:m55-apb3-reference:v1",
      "revision": "1.0",
      "maturity": "prototype",
      "limitations": [
        "Developer session only; exploratory observations, never a verification verdict.",
        "Static compilation is not execution or runtime acceptance."
      ]
    }
  },
  "spec": {
    "extensionNamespace": "io.xverse.experiment",
    "schemaRef": "https://xverse.io/profiles/experiment-lite/v0.1/schema.json",
    "compatibleApiVersions": [
      "xverse.io/xdl/v1alpha1"
    ],
    "documentationRef": "urn:xverse:verification:m55-apb3-reference:v1",
    "conflictPolicy": "reject"
  }
}
''',
}

API_VERSION = "xverse.io/xdl/v1alpha1"
NAMESPACE = "org.xverse.studio.rtl-dev"
CONTRACT_REF = "urn:xverse:verification:m55-apb3-reference:v1"
KEYS = ("component", "system", "deployment", "scenario", "experiment-lite-profile")
# Rendered project files (dev-xdl.md section 1): same formatting as the templates.
FILENAMES = {key: "xdl/" + key + ".xdl.json" for key in KEYS}
IDENTITIES = {"component": ("Component", "reference-firmware"), "system": ("System", "m55-reference"),
              "deployment": ("Deployment", "local-reference"), "scenario": ("Scenario", "developer-session"),
              "experiment-lite": ("Profile", "experiment-lite")}
IDENTITY_KEYS = {"component": "component", "system": "system", "deployment": "deployment", "scenario": "scenario",
                 "experiment-lite": "experiment-lite-profile"}
EXPERIMENT = "io.xverse.experiment"
MAX_DESCRIPTION = 1024
FIRMWARE_URI = re.compile(r"^urn:xverse:dev-firmware:sha256:([0-9a-f]{64})$")
MODEL_URI = re.compile(r"^urn:xverse:artifact:sha256:([0-9a-f]{64})$")
DIGEST = re.compile(r"^sha256:([0-9a-f]{64})$")
WORKSPACE_KEY = re.compile(r"^w-[0-9a-f]{16}$")
# Variable leaves (dev-xdl.md section 3): JSON paths per resource key.
VARIABLE_LEAVES = {
    "deployment": {("spec", "artifacts", 0, "sourceRef"): "FIRMWARE_URI",
                   ("spec", "artifacts", 0, "digest"): "FIRMWARE_DIGEST",
                   ("spec", "artifacts", 1, "sourceRef"): "MODEL_URI",
                   ("spec", "artifacts", 1, "digest"): "MODEL_DIGEST",
                   ("spec", "artifacts", 2, "sourceRef"): "HDK_URI",
                   ("spec", "artifacts", 2, "digest"): "HDK_MANIFEST_DIGEST"},
    "scenario": {("spec", "initialConditions", "sessionKind"): "SESSION_KIND",
                 ("extensions", EXPERIMENT, "parameters"): "SESSION_PARAMETERS"},
}
INITIAL_RUN = {"virtual_duration_ns": 110000000, "wall_timeout_seconds": 30}


@dataclass(frozen=True)
class HdkIdentity:
    hdk_id: str
    version: str
    manifest_digest: str
    model_sha256: str

    @property
    def hdk_uri(self) -> str:
        return f"urn:xverse:virtual-hdk:{self.hdk_id}:{self.version}"

    @property
    def model_uri(self) -> str:
        return "urn:xverse:artifact:sha256:" + self.model_sha256.removeprefix("sha256:")


@dataclass(frozen=True)
class SessionInputs:
    """Closed session inputs; `run` uses the first two optional groups, `debug` the second."""

    kind: str
    irq_connected: bool
    virtual_duration_ns: int | None = None
    wall_timeout_seconds: int | None = None
    workspace_key: str | None = None
    attach_timeout_seconds: int | None = None
    lease_seconds: int | None = None
    mmio_debugger_reads: str | None = None

    @classmethod
    def from_wire(cls, value: dict) -> "SessionInputs":
        """Field-by-field parse of the camelCase wire object (cli.md 6.1); raises ValueError."""
        if not isinstance(value, dict):
            raise ValueError("DX_INPUTS_INVALID")
        kind = value.get("kind")
        if kind == "run":
            keys = {"kind", "irqConnected", "virtualDurationNs", "wallTimeoutSeconds"}
            if set(value) != keys:
                raise ValueError("DX_INPUTS_INVALID")
            result = cls("run", value["irqConnected"], virtual_duration_ns=value["virtualDurationNs"],
                         wall_timeout_seconds=value["wallTimeoutSeconds"])
        elif kind == "debug":
            keys = {"kind", "irqConnected", "workspaceKey", "attachTimeoutSeconds", "leaseSeconds",
                    "mmioDebuggerReads"}
            if set(value) != keys:
                raise ValueError("DX_INPUTS_INVALID")
            result = cls("debug", value["irqConnected"], workspace_key=value["workspaceKey"],
                         attach_timeout_seconds=value["attachTimeoutSeconds"], lease_seconds=value["leaseSeconds"],
                         mmio_debugger_reads=value["mmioDebuggerReads"])
        else:
            raise ValueError("DX_INPUTS_INVALID")
        if not _valid_parameters(session_parameters(result)):
            raise ValueError("DX_INPUTS_INVALID")
        return result

    def to_wire(self) -> dict:
        if self.kind == "run":
            return {"kind": "run", "irqConnected": self.irq_connected, "virtualDurationNs": self.virtual_duration_ns,
                    "wallTimeoutSeconds": self.wall_timeout_seconds}
        return {"kind": "debug", "irqConnected": self.irq_connected, "workspaceKey": self.workspace_key,
                "attachTimeoutSeconds": self.attach_timeout_seconds, "leaseSeconds": self.lease_seconds,
                "mmioDebuggerReads": self.mmio_debugger_reads}

    @property
    def budget_seconds(self) -> int:
        return self.wall_timeout_seconds if self.kind == "run" else self.lease_seconds


@dataclass(frozen=True)
class AdmissionRecord:
    admission_id: str
    sha256: str
    size_bytes: int
    admitted_at: str
    source: dict

    @classmethod
    def from_record(cls, record: dict) -> "AdmissionRecord":
        return cls(record["admissionId"], record["firmwareSha256"], record["sizeBytes"], record["admittedAt"],
                   deepcopy(record["source"]))

    @property
    def firmware_uri(self) -> str:
        return "urn:xverse:dev-firmware:sha256:" + self.sha256.removeprefix("sha256:")


@dataclass(frozen=True)
class MappedDevSources:
    documents: dict
    private_config: dict
    session: SessionInputs
    firmware_admission_id: str


def _parameter(identifier, value_type, value, unit):
    return {"id": identifier, "valueType": value_type, "value": value, "unitSemantics": unit,
            "mutability": "configuration"}


def session_parameters(session: SessionInputs) -> list[dict]:
    """The experiment-lite parameter list (dev-session-parameters.schema.json), sorted by id."""
    items = [_parameter("dx-contract-ref", "string", CONTRACT_REF, "none"),
             _parameter("dx-irq-connected", "boolean", session.irq_connected, "boolean"),
             _parameter("dx-lane", "string", "developer", "none"),
             _parameter("dx-session-kind", "string", session.kind, "none")]
    if session.kind == "run":
        items += [_parameter("dx-virtual-duration-ns", "integer", session.virtual_duration_ns, "nanoseconds"),
                  _parameter("dx-wall-timeout-seconds", "integer", session.wall_timeout_seconds, "seconds")]
    else:
        items += [_parameter("dx-attach-timeout-seconds", "integer", session.attach_timeout_seconds, "seconds"),
                  _parameter("dx-lease-seconds", "integer", session.lease_seconds, "seconds"),
                  _parameter("dx-mmio-debugger-reads", "string", session.mmio_debugger_reads, "none"),
                  _parameter("dx-workspace-key", "string", session.workspace_key, "none")]
    return sorted(items, key=lambda item: item["id"])


def session_from_parameters(parameters) -> SessionInputs:
    """Inverse of `session_parameters` for an already schema-valid list."""
    values = {item["id"]: item["value"] for item in parameters}
    if values["dx-session-kind"] == "run":
        return SessionInputs("run", values["dx-irq-connected"], virtual_duration_ns=values["dx-virtual-duration-ns"],
                             wall_timeout_seconds=values["dx-wall-timeout-seconds"])
    return SessionInputs("debug", values["dx-irq-connected"], workspace_key=values["dx-workspace-key"],
                         attach_timeout_seconds=values["dx-attach-timeout-seconds"],
                         lease_seconds=values["dx-lease-seconds"], mmio_debugger_reads=values["dx-mmio-debugger-reads"])


def _valid_parameters(parameters) -> bool:
    from .policy import is_valid

    return is_valid(parameters, "dev-session-parameters.schema.json")


def initial_session(irq_connected: bool) -> SessionInputs:
    return SessionInputs("run", irq_connected, **INITIAL_RUN)


def templates() -> dict[str, dict]:
    return {key: json.loads(TEMPLATES[key + ".xdl.template.json"]) for key in KEYS}


def serialize(resource) -> str:
    return json.dumps(resource, indent=2, ensure_ascii=False) + "\n"


def substitute(value, values: dict):
    """Replace each JSON string value exactly "{{TOKEN}}" with values[TOKEN] (others unchanged)."""
    if isinstance(value, dict):
        return {key: substitute(item, values) for key, item in value.items()}
    if isinstance(value, list):
        return [substitute(item, values) for item in value]
    if isinstance(value, str) and value.startswith("{{") and value.endswith("}}") and value[2:-2] in values:
        return deepcopy(values[value[2:-2]])
    return value


def hdk_values(hdk: HdkIdentity) -> dict:
    return {"MODEL_URI": hdk.model_uri, "MODEL_DIGEST": hdk.model_sha256, "HDK_URI": hdk.hdk_uri,
            "HDK_MANIFEST_DIGEST": hdk.manifest_digest}


def firmware_values(firmware: AdmissionRecord) -> dict:
    return {"FIRMWARE_URI": firmware.firmware_uri, "FIRMWARE_DIGEST": firmware.sha256}


def session_values(session: SessionInputs) -> dict:
    return {"SESSION_KIND": session.kind, "SESSION_PARAMETERS": session_parameters(session)}


def documents(*, hdk: HdkIdentity, irq_connected: bool) -> dict[str, str]:
    """Initial project texts: HDK/model resolved, firmware unresolved, initial run parameters."""
    values = {**hdk_values(hdk), **session_values(initial_session(irq_connected))}
    return {FILENAMES[key]: serialize(substitute(template, values)) for key, template in templates().items()}


def _set(value, path, item):
    for part in path[:-1]:
        value = value[part]
    value[path[-1]] = item


def _get(value, path):
    for part in path:
        value = value[part]
    return value


def parse(text):
    """Strict JSON resource text (duplicate keys refused); ValueError otherwise."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    if not isinstance(text, str) or len(text.encode("utf-8")) > 1024 * 1024:
        raise ValueError("source unreadable")
    return json.loads(text, object_pairs_hook=pairs)


def locate(documents_by_path) -> dict[str, tuple[str, dict]]:
    """Find the five identities by kind/namespace/name; returns {key: (path, resource)}."""
    found = {}
    for path, text in documents_by_path.items():
        try:
            resource = parse(text)
        except ValueError:
            continue
        metadata = resource.get("metadata") if isinstance(resource, dict) else None
        if not isinstance(metadata, dict) or resource.get("apiVersion") != API_VERSION:
            continue
        for name, (kind, resource_name) in IDENTITIES.items():
            if (resource.get("kind") == kind and metadata.get("namespace") == NAMESPACE
                    and metadata.get("name") == resource_name):
                key = IDENTITY_KEYS[name]
                if key in found:
                    raise ValueError("duplicated identity")
                found[key] = (path, resource)
    return found


def _masked(key, resource):
    value = deepcopy(resource)
    metadata = value.get("metadata")
    if isinstance(metadata, dict) and "description" in metadata:
        description = metadata.pop("description")
        if not isinstance(description, str) or not 0 < len(description) <= MAX_DESCRIPTION:
            metadata["description"] = description
    for path in VARIABLE_LEAVES.get(key, {}):
        try:
            _set(value, path, "<variable>")
        except (KeyError, IndexError, TypeError):
            pass
    return value


def _strict_equal(left, right) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_strict_equal(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(_strict_equal(a, b) for a, b in zip(left, right))
    return left == right


def contract_differences(documents_by_path) -> list[str]:
    """Reasons the sources are not the five dev templates (descriptions and variable leaves masked)."""
    try:
        found = locate(documents_by_path)
    except ValueError:
        return ["A developer resource identity is duplicated."]
    reasons = [f"Missing {IDENTITIES[name][0]} {IDENTITIES[name][1]}."
               for name, key in IDENTITY_KEYS.items() if key not in found]
    if len(documents_by_path) != len(KEYS):
        reasons.append("The source set must contain exactly the five developer resources.")
    for key, template in templates().items():
        if key in found and not _strict_equal(_masked(key, found[key][1]), _masked(key, template)):
            reasons.append(f"{key} differs from the developer template.")
    return reasons


def is_dev_project(documents_by_path) -> bool:
    return not contract_differences(documents_by_path)


def apply_inputs(documents_by_path: dict[str, str], *, firmware: AdmissionRecord | None,
                 session: SessionInputs | None, hdk: HdkIdentity | None) -> dict[str, str]:
    """New texts with exactly the firmware, session and (retarget) HDK leaves replaced."""
    found = locate(documents_by_path)
    result = dict(documents_by_path)
    deployment_path, deployment = found["deployment"]
    scenario_path, scenario = found["scenario"]
    deployment, scenario = deepcopy(deployment), deepcopy(scenario)
    if firmware is not None:
        _set(deployment, ("spec", "artifacts", 0, "sourceRef"), firmware.firmware_uri)
        _set(deployment, ("spec", "artifacts", 0, "digest"), firmware.sha256)
    if hdk is not None:
        _set(deployment, ("spec", "artifacts", 1, "sourceRef"), hdk.model_uri)
        _set(deployment, ("spec", "artifacts", 1, "digest"), hdk.model_sha256)
        _set(deployment, ("spec", "artifacts", 2, "sourceRef"), hdk.hdk_uri)
        _set(deployment, ("spec", "artifacts", 2, "digest"), hdk.manifest_digest)
    if session is not None:
        parameters = session_parameters(session)
        if not _valid_parameters(parameters):
            raise ValueError("DX_INPUTS_INVALID")
        _set(scenario, ("spec", "initialConditions", "sessionKind"), session.kind)
        _set(scenario, ("extensions", EXPERIMENT, "parameters"), parameters)
    if firmware is not None or hdk is not None:
        result[deployment_path] = serialize(deployment)
    if session is not None:
        result[scenario_path] = serialize(scenario)
    # Re-serialisation of an unchanged resource never changes its text.
    for path, before in documents_by_path.items():
        if path in (deployment_path, scenario_path) and parse(result[path]) == parse(before):
            result[path] = before
    return result
