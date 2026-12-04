"""renode.verilator identity and preparation contracts.

Section STV-T002 (below): the stable installationDigest, enrollment-set projection and
native qualification identity reconstruction, reproducing the platform 024 contract
examples exactly and exercising restart/mutation behaviour on the actual qualified bundle.
STV-T003 appends its public preparation/lifecycle cases in a later section of this file.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil

import pytest
from jsonschema import Draft202012Validator

from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.providers.renode_verilator import enrollment as rtl
from xverse_studio.providers.renode_verilator.installation import (
    InstallationError,
    canonical_bytes,
    implementation_files,
    implementation_preimage,
    installation_preimage,
    object_digest,
)

ENV = {name: os.environ.get(name) for name in ("RENODE_ROOT", "RTL_BUNDLE", "RTL_TRUST_CANDIDATE", "PLATFORM_WT")}
pytestmark = pytest.mark.skipif(
    not all(ENV.values()), reason="Requires the qualified RTL bundle, trust candidate, Renode root and platform 024 (env.sh)."
)
RENODE = Path(ENV["RENODE_ROOT"] or "/nonexistent")
BUNDLE = Path(ENV["RTL_BUNDLE"] or "/nonexistent")
TRUST = Path(ENV["RTL_TRUST_CANDIDATE"] or "/nonexistent")
CONTRACTS = Path(ENV["PLATFORM_WT"] or "/nonexistent") / "specs/024-rtl-verification-studio/contracts"


def example(name):
    return json.loads((CONTRACTS / name).read_text())


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def validator(definition):
    schema = example("enrollment.schema.json")
    return Draft202012Validator({"$schema": schema["$schema"], "$defs": schema["$defs"],
                                 "$ref": f"#/$defs/{definition}"})


@contextmanager
def owned(root):
    with prepare_root(root) as prepared, own_root(prepared) as anchor:
        yield anchor


def enroll_at(data, bundle=BUNDLE, trust=TRUST):
    with owned(data) as anchor:
        return rtl.enroll(anchor, renode_root=RENODE, bundle_root=bundle, trust_record=trust)


# ===================================================================================
# STV-T002 — stable installation identity and enrollment projection
# ===================================================================================

def test_installation_identity_examples_are_reproduced_exactly():
    fixture = example("installation-identity-examples.json")
    base, expected = fixture["base"], fixture["base"]["expected"]
    leaves = fixture["leafByteFixtures"]
    # Implementation pins are recomputed from the supplied leaf bytes, not copied.
    files = [{"path": item["path"], "sizeBytes": len(leaves[item["path"]]["utf8"].encode()),
              "sha256": H(leaves[item["path"]]["utf8"].encode())} for item in base["implementation"]["files"]]
    assert files == base["implementation"]["files"]
    implementation = implementation_preimage(base["implementation"]["platformRevision"], files,
                                             base["implementation"]["providerVersion"])
    assert implementation == base["implementation"]
    assert object_digest(implementation) == expected["implementationDigest"]
    assert object_digest(base["hostBinding"]) == expected["hostBindingDigest"]
    closure = base["runtimeClosure"]
    assert object_digest({"files": closure["files"], "links": closure["links"]}) == expected["runtimeClosureDigest"]
    trust_bytes = base["trustOriginalUtf8"].encode()
    assert H(trust_bytes) == expected["trustRecordBytesDigest"]
    trust = rtl.parse_trust(trust_bytes)
    selected = [b for b in trust["builds"]
                if b["bundleManifestDigest"] == base["installationPreimage"]["selectedBuild"]["bundleManifestDigest"]]
    preimage = installation_preimage(
        implementation_digest=object_digest(implementation),
        host_binding_digest=object_digest(base["hostBinding"]),
        trust_record_bytes_digest=H(trust_bytes),
        selected_build=selected[0],
        runtime={"version": trust["renode"]["version"], "archiveSha256": trust["renode"]["archiveSha256"],
                 "closureDigest": trust["renode"]["closureDigest"]},
        fixed_templates=[{"path": name, "sizeBytes": len(leaves[name]["utf8"].encode()),
                          "sha256": H(leaves[name]["utf8"].encode())} for name in sorted(rtl.TEMPLATE_SOURCES)],
    )
    assert preimage == base["installationPreimage"]
    assert canonical_bytes(preimage).decode() == expected["installationCanonicalUtf8"]
    assert object_digest(preimage) == expected["installationDigest"]
    candidates = 0
    for mutation in fixture["mutations"]:
        if mutation["expectedRelation"] == "no_valid_candidate":
            assert mutation["expectedInstallationDigest"] is None
            continue
        replacement = dict(mutation["replacementInstallationFields"])
        inputs = mutation.get("derivationInputs", {})
        if "hostBinding" in inputs:
            assert object_digest(inputs["hostBinding"]) == replacement["hostBindingDigest"]
        if "trustOriginalUtf8" in inputs:
            changed = inputs["trustOriginalUtf8"].encode()
            assert H(changed) == replacement["trustRecordBytesDigest"]
            # An unbound/reformatted trust change still selects the identical complete build.
            assert selected[0] in rtl.parse_trust(changed)["builds"]
        if "implementation" in inputs:
            assert object_digest(inputs["implementation"]) == replacement["implementationDigest"]
        digest = object_digest({**base["installationPreimage"], **replacement})
        assert digest == mutation["expectedInstallationDigest"]
        assert (digest == expected["installationDigest"]) == (mutation["expectedRelation"] == "same")
        candidates += 1
    assert candidates == 10


def test_enrollment_projection_examples_are_reproduced_exactly():
    fixture = example("enrollment-examples.json")
    reproduced = 0
    for item in fixture["examples"]:
        validator(item["definition"]).validate(item["value"])
        if item["definition"] != "hardwareVerification":
            continue
        value = item["value"]
        builds = []
        for build in value["enrolledBuilds"]:
            entry = {"sourceRevision": build["sourceRevision"], "dirtyDiffDigest": None,
                     "bundleManifestDigest": build["bundleManifestDigest"],
                     "buildReceiptDigest": build["buildReceipt"]["sha256"],
                     "referenceProvenanceDigest": build["sourceProvenance"]["sha256"],
                     "firmwareDigest": build["firmwareArtifact"]["sha256"],
                     "modelDigest": build["modelArtifact"]["sha256"], "rtlSourceDigest": build["rtlSourceDigest"],
                     "traceCapability": build["traceCapability"],
                     "verificationReceiptDigest": build["verificationReceiptDigest"],
                     "approvedToolIdentityDigest": build["approvedToolIdentityDigest"]}
            sizes = {"firmware.elf": build["firmwareArtifact"]["sizeBytes"],
                     "libVtop.so": build["modelArtifact"]["sizeBytes"],
                     "build-receipt.json": build["buildReceipt"]["sizeBytes"],
                     "reference-provenance.json": build["sourceProvenance"]["sizeBytes"]}
            projected = rtl.enrolled_build(entry, sizes)
            assert projected == build
            builds.append(projected)
        extension = rtl.hardware_verification_extension(value["installationDigest"], builds,
                                                        trace_formats=value["traceFormats"])
        assert extension == value
        reproduced += 1
    assert reproduced == 3


def test_native_qualification_identity_examples_are_reproduced():
    fixture = example("qualification-identity-examples.json")
    receipt = example("verification-receipt-examples.json")
    inputs = fixture["installation"]["preimage"]["inputs"]
    for case in fixture["cases"]:
        derived = rtl.derive_native_identities(inputs, fixture["qualificationId"], case["caseId"],
                                               case["captureNonce"])
        assert {key: derived[key] for key in case["expectedFields"]} == case["expectedFields"]
    assert object_digest(receipt["verification"]) == fixture["verificationReceiptDigest"]
    assert len(canonical_bytes(receipt["verification"])) == receipt["canonicalReceiptSizeBytes"]
    # The synthetic example passes Studio's closed structure, roster and witness reconstruction.
    rtl.check_verification(receipt["verification"])
    source = example("rtl-source-identity-examples.json")["originalSourceWitness"]
    assert rtl.rtl_source_digest([source["member"]]) == json.loads(TRUST.read_bytes())["builds"][0]["rtlSourceDigest"]


def test_actual_identity_is_stable_across_restart_and_bound_to_the_anchored_host(tmp_path):
    first = enroll_at(tmp_path / "data")
    second = enroll_at(tmp_path / "data")  # backend restart: same anchor, paths and bytes
    assert second.installation_digest == first.installation_digest
    assert second.enrollment_set_digest == first.enrollment_set_digest
    assert second.staged_directory == first.staged_directory
    assert [p.name for p in first.staged_directory.parent.iterdir()] == [first.staged_directory.name]
    relocated = enroll_at(tmp_path / "other-data")
    assert relocated.installation_digest != first.installation_digest
    build = first.hardware_verification()["enrolledBuilds"][0]
    assert relocated.hardware_verification()["enrolledBuilds"] == [build]
    # Identical bytes at another selected bundle path are a different host binding.
    moved = tmp_path / "bundle-copy"
    shutil.copytree(BUNDLE, moved)
    assert enroll_at(tmp_path / "data", bundle=moved).installation_digest != first.installation_digest
    # A different directory object at the same name (new inode) is a different identity.
    (tmp_path / "data").rename(tmp_path / "data-previous")
    assert enroll_at(tmp_path / "data").installation_digest != first.installation_digest


def test_trust_bytes_change_identity_but_unbound_entries_are_not_inventory(tmp_path):
    baseline = enroll_at(tmp_path / "data")
    document = json.loads(TRUST.read_bytes())
    reformatted = tmp_path / "reformatted.json"
    reformatted.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
    spaced = enroll_at(tmp_path / "data", trust=reformatted)
    assert spaced.installation_digest != baseline.installation_digest
    assert spaced.enrollment_set_digest != baseline.enrollment_set_digest
    assert spaced.hardware_verification()["enrolledBuilds"] == baseline.hardware_verification()["enrolledBuilds"]
    unbound = dict(document["builds"][0], bundleManifestDigest="sha256:" + "f" * 64, firmwareDigest="sha256:" + "e" * 64,
                   sourceRevision="1" * 40)
    document["builds"].append(unbound)
    extended = tmp_path / "extended.json"
    extended.write_bytes(canonical_bytes(document))
    wider = enroll_at(tmp_path / "data", trust=extended)
    assert wider.installation_digest not in (baseline.installation_digest, spaced.installation_digest)
    inventory = wider.hardware_verification()["enrolledBuilds"]
    assert inventory == baseline.hardware_verification()["enrolledBuilds"] and len(inventory) == 1
    assert rtl.enrollment_id(unbound) not in {b["enrollmentId"] for b in inventory}
    assert wider.selected_build == json.loads(TRUST.read_bytes())["builds"][0]


def test_observed_mutation_latches_until_reenrollment(tmp_path):
    trust = tmp_path / "operator" / "trust.json"
    trust.parent.mkdir()
    shutil.copyfile(TRUST, trust)
    with owned(tmp_path / "data") as anchor:
        enrollment = rtl.enroll(anchor, renode_root=RENODE, bundle_root=BUNDLE, trust_record=trust)
        assert enrollment.verify_current() == enrollment.installation_digest
        original = trust.read_bytes()
        trust.write_bytes(original + b"\n")
        for check in (enrollment.check_trust_record, enrollment.verify_current):
            with pytest.raises(InstallationError) as info:
                check()
            assert (info.value.code, info.value.reason) == ("RTL_INSTALLATION_CHANGED", "TRUST_RECORD_CHANGED")
        trust.write_bytes(original)  # restoring old bytes cannot silently revive admission
        with pytest.raises(InstallationError):
            enrollment.verify_current()
        renewed = rtl.enroll(anchor, renode_root=RENODE, bundle_root=BUNDLE, trust_record=trust)
        assert renewed.installation_digest == enrollment.installation_digest
        staged = renewed.staged_directory / "platform.repl"
        staged.write_bytes(staged.read_bytes() + b" ")
        with pytest.raises(InstallationError) as info:
            renewed.verify_current()
        assert info.value.code == "RTL_INSTALLATION_CHANGED"


def test_tampered_private_installation_is_not_silently_reused(tmp_path):
    first = enroll_at(tmp_path / "data")
    (first.staged_directory / "run.resc.in").write_bytes(b"tampered")
    with pytest.raises(InstallationError) as info:
        enroll_at(tmp_path / "data")
    assert info.value.reason == "STAGED_INSTALLATION_CHANGED"


def test_actual_implementation_inventory_hashes_installed_sources(tmp_path):
    files = implementation_files()
    paths = [item["path"] for item in files]
    assert paths == sorted(set(paths)) and len(files) <= 1024
    assert {path.split("/", 1)[0] for path in paths} == {"studio", "platform-xverse", "platform-xdl"}
    own = Path(rtl.__file__)
    pin = next(item for item in files if item["path"] == "studio/providers/renode_verilator/enrollment.py")
    assert pin == {"path": pin["path"], "sizeBytes": own.stat().st_size, "sha256": H(own.read_bytes())}
    assert not any("__pycache__" in path or not path.endswith((".py", ".json")) for path in paths)
    package = tmp_path / "pkg"
    (package / "sub" / "__pycache__").mkdir(parents=True)
    (package / "a.py").write_text("A = 1\n")
    (package / "sub" / "b.json").write_text("{}")
    (package / "sub" / "__pycache__" / "c.py").write_text("ignored")
    (package / "README.md").write_text("not selected")
    assert [item["path"] for item in implementation_files([(package, "studio/")])] == ["studio/a.py", "studio/sub/b.json"]
    bytecode = tmp_path / "bytecode-only"
    bytecode.mkdir()
    (bytecode / "module.pyc").write_bytes(b"\0")
    with pytest.raises(InstallationError) as info:
        implementation_files([(package, "studio/"), (bytecode, "platform-xdl/")])
    assert info.value.reason == "IMPLEMENTATION_SOURCE_MISSING"
    (package / "linked.py").symlink_to(package / "a.py")
    with pytest.raises(InstallationError) as info:
        implementation_files([(package, "studio/")])
    assert (info.value.code, info.value.reason) == ("RTL_INSTALLATION_UNAVAILABLE", "IMPLEMENTATION_LINK")


def test_projection_bounds_and_ambiguity_refuse():
    fixture = example("enrollment-examples.json")["examples"][1]["value"]
    build = fixture["enrolledBuilds"][0]
    with pytest.raises(InstallationError):
        rtl.hardware_verification_extension(None, [build])
    with pytest.raises(InstallationError):
        rtl.hardware_verification_extension(fixture["installationDigest"], [])
    twin = dict(build, enrollmentId="rtl-enrollment-" + "0" * 64)
    with pytest.raises(InstallationError) as info:
        rtl.hardware_verification_extension(fixture["installationDigest"], [build, twin])
    assert info.value.reason == "ENROLLMENT_INVENTORY_AMBIGUOUS"
    empty = rtl.hardware_verification_extension(None, [])
    assert empty == example("enrollment-examples.json")["examples"][0]["value"]


# ===================================================================================
# STV-T003 — finite public Maestro preparation, nine-phase lifecycle and script identity
# ===================================================================================
#
# Every case uses the actual enrolled bundle/trust/runtime and the real public SDK calls
# (compile_experiment_sources via inspect_submission, prepare_execution, plan_lifecycle).
# Refusals run under `no_process`, which fails the test on any process/fork/exec attempt:
# refusal is observed before any native acquisition.

import base64
import dataclasses
import socket
import subprocess
import sys
from copy import deepcopy

from ruamel.yaml import YAML

from xverse.maestro.execution import (
    ExecutionInputError, InspectionHost, TargetBinding, plan_lifecycle, prepare_execution,
)
from xverse_studio.blueprints import rtl_cosim
from xverse_studio.providers.renode_verilator import installed_binding
from xverse_studio.providers.renode_verilator import preparation as prep
from xverse_studio.xdl import XDLAdapter
from xverse_studio.xdl.examples import RTL_NAMESPACE

PHASE_TABLE = [  # reference-xdl.md section 6 / design section 7, verbatim
    ("fw-prepare", "firmware", "prepare", ()), ("fw-start", "firmware", "start", ("fw-prepare",)),
    ("ip-prepare", "ip", "prepare", ()), ("ip-start", "ip", "start", ("ip-prepare",)),
    ("cpu-prepare", "cpu", "prepare", ("fw-start", "ip-start")), ("cpu-start", "cpu", "start", ("cpu-prepare",)),
    ("cpu-ready", "cpu", "ready", ("cpu-start",)), ("fw-ready", "firmware", "ready", ("fw-start", "cpu-ready")),
    ("ip-ready", "ip", "ready", ("ip-start", "cpu-ready")),
]
SYSTEM = "xdl://org.xverse.studio.rtl/system/m55-reference"


@pytest.fixture(scope="module")
def enrolled(tmp_path_factory):
    root = tmp_path_factory.mktemp("rtl-t003")
    with owned(root / "data") as anchor:
        enrollment = rtl.enroll(anchor, renode_root=RENODE, bundle_root=BUNDLE, trust_record=TRUST)
        yield enrollment, installed_binding(enrollment)


@pytest.fixture
def no_process(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("refusal path attempted a process, network or native-load effect")

    for owner, name in ((subprocess, "Popen"), (os, "fork"), (os, "posix_spawn"), (os, "posix_spawnp"),
                        (os, "execv"), (os, "execve"), (socket, "create_connection")):
        monkeypatch.setattr(owner, name, forbidden)


def enrolled_resources(build, case_id="poll-and-irq"):
    resources = rtl_cosim.static_resources()
    resources.update(rtl_cosim.apply_enrolled_build(resources, build, case_id))
    return resources


def sources(resources):
    return {"xdl/" + rtl_cosim.FILENAMES[key]: rtl_cosim.serialize(value) for key, value in resources.items()}


def compile_snapshot(documents):
    compiled = XDLAdapter().compile(documents)
    assert compiled["valid"], compiled["diagnostics"]
    return {"documents": documents, "plan": compiled["plan"], "planDigest": compiled["planDigest"],
            "semanticDigest": compiled["semanticDigest"]}


def refused_mapping(enrollment, documents, code, reason=None):
    with pytest.raises(prep.AdmissionRefusal) as info:
        prep.map_sources(documents, enrollment)
    assert info.value.code == code, info.value.reason
    if reason:
        assert info.value.reason == reason
    return info.value


def leaves(value, path=()):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from leaves(item, (*path, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from leaves(item, (*path, index))
    else:
        yield path, value


def assign(value, path, item):
    for part in path[:-1]:
        value = value[part]
    value[path[-1]] = item


@pytest.mark.parametrize("case_id", rtl_cosim.CASE_IDS)
def test_finite_public_preparation_maps_the_exact_nine_phase_graph(enrolled, no_process, case_id):
    enrollment, provider = enrolled
    build = enrollment.hardware_verification()["enrolledBuilds"][0]
    resources = enrolled_resources(build, case_id)
    snapshot = compile_snapshot(sources(resources))
    preparation = prep.prepare_snapshot("run-t003", snapshot, installation=enrollment, host_id=provider.host_id,
                                        runtime_adapter=provider)
    # Host: one registered process target for this provider; two independently pinned schemas.
    [target] = preparation.host.targets
    assert (target.target_id, target.provider_id, target.implementation_digest, target.realization_classes,
            target.target_classes) == ("rtl-process-target", "renode.verilator", enrollment.implementation_digest,
                                       ("simulated",), ("process",))
    from importlib.resources import files
    assert [(Path(p.path).name, p.digest) for p in preparation.host.schemas] == [
        (name, H(files("xverse_xdl").joinpath("profiles", name).read_bytes())) for name in prep.SCHEMA_FILES]
    # Public inspection: exactly three compiled units on the single target, independent compiler identity.
    inspection = preparation.prepared.inspection.to_data()
    assert inspection["planDigest"] == snapshot["planDigest"]
    assert inspection["inputSemanticDigest"] == snapshot["semanticDigest"]
    assert sorted((u["logicalId"], u["bindingId"], u["targetId"], u["providerId"]) for u in inspection["units"]) == [
        (SYSTEM + "#" + e, e + "-binding", "rtl-process-target", "renode.verilator") for e in ("cpu", "firmware", "ip")]
    # Nine phases, exact dependency table, 10 s declarations, dependency-derived order.
    phases = preparation.lifecycle.phases
    assert sorted((p.phase_id, p.logical_id.rsplit("#", 1)[1], p.operation, p.needs) for p in phases) == sorted(PHASE_TABLE)
    assert {p.provider_id for p in phases} == {"renode.verilator"} and {p.timeout_seconds for p in phases} == {10}
    order = [p.phase_id for p in phases]
    assert all(order.index(need) < order.index(p.phase_id) for p in phases for need in p.needs)
    assert order == ["fw-prepare", "ip-prepare", "fw-start", "ip-start", "cpu-prepare", "cpu-start", "cpu-ready",
                     "fw-ready", "ip-ready"]
    # Only cpu-start is the acquiring start of the CPU unit (the sole native owner).
    assert prep.ACQUIRING_PHASE == "cpu-start"
    assert [p.phase_id for p in phases if p.operation == "start" and p.logical_id.endswith("#cpu")] == ["cpu-start"]
    assert plan_lifecycle(preparation.prepared, phases) == preparation.lifecycle
    # Canonical effective bytes include every accepted executable value, in the closed shape.
    [prepared_provider] = preparation.prepared.providers
    effective = prepared_provider.configuration
    assert effective.installation_digest == enrollment.installation_digest
    assert effective.documents == tuple((n, t.encode()) for n, t in snapshot["documents"].items())
    private = json.loads(effective.private_config)
    assert effective.private_config == json.dumps(private, sort_keys=True, separators=(",", ":"),
                                                  ensure_ascii=False).encode()
    assert set(private) == {"contractRef", "profile", "graphContractVersion", "selectedResources", "logicalUnits",
                            "artifactBindings"}
    assert private["profile"] == resources["scenario"]["extensions"][RTL_NAMESPACE]
    assert private["profile"]["caseId"] == case_id and private["profile"]["irq"]["connected"] is (case_id == "poll-and-irq")
    assert private["artifactBindings"] == [
        {"id": "firmware", "uri": build["firmwareArtifact"]["uri"], "sha256": build["firmwareArtifact"]["sha256"]},
        {"id": "model", "uri": build["modelArtifact"]["uri"], "sha256": build["modelArtifact"]["sha256"]},
        {"id": "receipt", "uri": build["buildReceipt"]["uri"], "sha256": build["buildReceipt"]["sha256"]}]
    assert private["selectedResources"] == {k: v["uri"] for k, v in snapshot["plan"]["selection"].items()
                                            if k in ("system", "deployment", "scenario")}
    assert private["logicalUnits"] == {e: SYSTEM + "#" + e for e in ("cpu", "firmware", "ip")}
    assert preparation.prepared.summary()["executionAllowed"] is False
    # Deterministic: an identical second preparation has identical public digests.
    again = prep.prepare_snapshot("run-t003", snapshot, installation=enrollment, host_id=provider.host_id,
                                  runtime_adapter=provider)
    assert (again.prepared.digest, again.lifecycle.digest) == (preparation.prepared.digest, preparation.lifecycle.digest)
    print(f"\n[{case_id}] planDigest={snapshot['planDigest']} inputSemanticDigest={snapshot['semanticDigest']} "
          f"preparationDigest={preparation.prepared.digest} lifecycleDigest={preparation.lifecycle.digest} "
          f"installationDigest={enrollment.installation_digest}")


def test_every_executable_leaf_is_compared_and_none_is_ignored(enrolled, no_process):
    """Mutating any typed leaf of the six resources refuses; only metadata.description is inert."""
    enrollment, _provider = enrolled
    build = enrollment.hardware_verification()["enrolledBuilds"][0]
    base = enrolled_resources(build)
    artifact_tokens = {t for t in rtl_cosim.ARTIFACT_TOKENS}
    count = 0
    for key, resource in base.items():
        for path, value in list(leaves(resource)):
            for changed in ({str: lambda v: v + "-x", int: lambda v: v + 1, bool: lambda v: not v}[type(value)](value),
                            *([1 if value else 0] if type(value) is bool else []),
                            *([str(value), float(value)] if type(value) is int else [])):
                mutated = deepcopy(base)
                assign(mutated[key], path, changed)
                token = rtl_cosim.VARIABLE_LEAVES.get(key, {}).get(path)
                code = "RTL_ARTIFACT_MISMATCH" if token in artifact_tokens else "RTL_PROFILE_UNSUPPORTED"
                refused_mapping(enrollment, sources(mutated), code)
                count += 1
    assert count > 250  # includes every variable leaf of rtl_cosim.VARIABLE_LEAVES
    # Every key added anywhere (unknown field / extra extension) is refused too.
    for key, resource in base.items():
        for path, _value in list(leaves(resource)):
            if len(path) < 2 or isinstance(path[-1], int):
                continue
            mutated = deepcopy(base)
            container = mutated[key]
            for part in path[:-1]:
                container = container[part]
            container["unknownField"] = True
            # Literal sections report RESOURCE_DIFFERS; the whole-object trace leaf reports TRACE_INVALID.
            refused_mapping(enrollment, sources(mutated), "RTL_PROFILE_UNSUPPORTED")


def test_description_and_serialization_edits_keep_the_effective_identity(enrolled, no_process):
    enrollment, provider = enrolled
    build = enrollment.hardware_verification()["enrolledBuilds"][0]
    base = enrolled_resources(build)
    expected = prep.map_sources(sources(base), enrollment)
    reference = compile_snapshot(sources(base))
    described = deepcopy(base)
    for resource in described.values():
        resource["metadata"]["description"] = "Inert presentation text " * 4
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = False
    import io

    def as_yaml(value):
        stream = io.StringIO()
        yaml.dump(value, stream)
        return stream.getvalue()

    reordered = {name: json.dumps(json.loads(text), sort_keys=True, indent=7) for name, text in sources(base).items()}
    yaml_documents = {name.replace(".json", ".yaml"): as_yaml(json.loads(text)) for name, text in sources(base).items()}
    for documents in (sources(described), reordered, yaml_documents):
        assert prep.map_sources(documents, enrollment) == expected
    for documents in (reordered, yaml_documents):
        snapshot = compile_snapshot(documents)
        assert (snapshot["planDigest"], snapshot["semanticDigest"]) == (reference["planDigest"], reference["semanticDigest"])
    for bad in ("", "x" * 1025, 7, None):
        mutated = deepcopy(base)
        mutated["scenario"]["metadata"]["description"] = bad
        refused_mapping(enrollment, sources(mutated), "RTL_PROFILE_UNSUPPORTED")


def _system_extra_unit(r):
    r["system"]["spec"]["devices"].append({"id": "dma", "nodeId": "mcu", "capabilities": ["reference-apb3-rtl"],
                                           "supportedRealizationClasses": ["simulated"]})
    binding = deepcopy(r["deployment"]["spec"]["bindings"][2])
    binding.update(id="dma-binding", logicalRef={**binding["logicalRef"], "element": "dma"})
    binding["extensions"]["io.xverse.experiment"]["target"]["element"] = "dma-binding"
    r["deployment"]["spec"]["bindings"].append(binding)


def _extra_binding(r):
    binding = deepcopy(r["deployment"]["spec"]["bindings"][1])
    binding["id"] = "firmware-binding-2"
    binding["extensions"]["io.xverse.experiment"]["target"]["element"] = "firmware-binding-2"
    r["deployment"]["spec"]["bindings"].append(binding)


def _second_target(r):
    target = deepcopy(r["deployment"]["spec"]["targets"][0])
    target["id"] = "rtl-process-target-2"
    r["deployment"]["spec"]["targets"].append(target)


@pytest.mark.parametrize("mutate,reason", [
    (lambda r: r["deployment"]["spec"]["targets"][0].update(targetClass="container"), "RESOURCE_DIFFERS"),
    (lambda r: r["deployment"]["spec"]["targets"][0].update(capabilities=["other-provider"]), "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE].update(providerId="autoverse.demo"), "RESOURCE_DIFFERS"),
    (lambda r: r["deployment"]["spec"]["bindings"][0].update(realizationClass="physical"), "RESOURCE_DIFFERS"),
    (_system_extra_unit, "RESOURCE_DIFFERS"),
    (_extra_binding, "RESOURCE_DIFFERS"),
    (_second_target, "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["spec"]["steps"][0].update(action={"operation": "flash"}), "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["spec"]["steps"][0]["schedule"].update(at=5), "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["spec"]["observers"][0].update(samplingIntent="poll every 1 ms"), "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["spec"]["metrics"][0].update(calculationRef="urn:other"), "RESOURCE_DIFFERS"),
    (lambda r: r["deployment"]["spec"]["bindings"][0]["lifecycle"].update(start="bash -c run"), "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["extensions"].update({"io.example.extra": {"x": 1}}), "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["spec"]["initialConditions"].update(reset="custom"), "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE]["clock"].update(ipHz=2000000), "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE].update(version="1.1"), "RESOURCE_DIFFERS"),
    (lambda r: r["rtl-verification-profile"]["metadata"].update(version="1.0.1"), "RESOURCE_DIFFERS"),
    (lambda r: r["experiment-lite-profile"]["metadata"].update(version="0.2.0"), "RESOURCE_DIFFERS"),
    (lambda r: r["experiment-lite-profile"]["spec"].update(schemaRef="https://example.invalid/schema.json"),
     "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE]["irq"].update(connected=1), "CASE_IRQ_MISMATCH"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE]["irq"].update(connected=False), "CASE_IRQ_MISMATCH"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE].update(caseId="irq-disconnected"), "CASE_UNSUPPORTED"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE].update(trace=dict(rtl_cosim.TRACE_VCD)), "TRACE_UNSUPPORTED"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE].update(trace={"format": "fst"}), "TRACE_INVALID"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE]["execution"].update(wallTimeoutSeconds=30.0), "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE]["bus"].update(waitStates=0), "RESOURCE_DIFFERS"),
])
def test_unsupported_graph_profile_and_field_edits_refuse(enrolled, no_process, mutate, reason):
    enrollment, _provider = enrolled
    resources = enrolled_resources(enrollment.hardware_verification()["enrolledBuilds"][0])
    mutate(resources)
    refused_mapping(enrollment, sources(resources), "RTL_PROFILE_UNSUPPORTED", reason)


def test_resource_set_refusals(enrolled, no_process):
    enrollment, _provider = enrolled
    documents = sources(enrolled_resources(enrollment.hardware_verification()["enrolledBuilds"][0]))
    extra = dict(documents, **{"xdl/seventh.xdl.json": documents["xdl/component.xdl.json"].replace(
        '"reference-firmware"', '"other-firmware"', 1)})
    refused_mapping(enrollment, extra, "RTL_PROFILE_UNSUPPORTED", "RESOURCE_SET_UNSUPPORTED")
    missing = {k: v for k, v in documents.items() if "experiment-lite" not in k}
    refused_mapping(enrollment, missing, "RTL_PROFILE_UNSUPPORTED", "RESOURCE_SET_UNSUPPORTED")
    duplicate = dict(missing, **{"xdl/again.xdl.json": documents["xdl/component.xdl.json"]})
    refused_mapping(enrollment, duplicate, "RTL_PROFILE_UNSUPPORTED", "RESOURCE_DUPLICATED")
    duplicate_key = dict(documents)
    duplicate_key["xdl/scenario.xdl.json"] = documents["xdl/scenario.xdl.json"].replace(
        '"apiVersion"', '"apiVersion": "xverse.io/xdl/v1alpha1", "apiVersion"', 1)
    refused_mapping(enrollment, duplicate_key, "RTL_PROFILE_UNSUPPORTED", "SOURCE_UNREADABLE")


def test_forged_mixed_unresolved_and_static_only_tuples_refuse(enrolled, no_process):
    enrollment, _provider = enrolled
    build = enrollment.hardware_verification()["enrolledBuilds"][0]
    # Static blueprint: every artifact identity token unresolved.
    refused_mapping(enrollment, sources(rtl_cosim.static_resources()), "RTL_ARTIFACT_MISMATCH",
                    "ARTIFACT_TOKENS_UNRESOLVED")
    # Static-only validity: the design probe's synthetic digests compile, but name no enrolled bytes.
    synthetic = {x: "sha256:" + hashlib.sha256(("STATIC-NONEXECUTABLE-GRAPH-FIXTURE:" + x).encode()).hexdigest()
                 for x in ("FIRMWARE", "MODEL", "BUILD_RECEIPT")}
    forged = {key: {"uri": "urn:xverse:artifact:sha256:" + synthetic[x][7:], "sha256": synthetic[x]}
              for key, x in (("firmwareArtifact", "FIRMWARE"), ("modelArtifact", "MODEL"), ("buildReceipt", "BUILD_RECEIPT"))}
    static_only = enrolled_resources(forged)
    assert XDLAdapter().compile(sources(static_only))["valid"] is True
    refused_mapping(enrollment, sources(static_only), "RTL_ARTIFACT_MISMATCH", "ARTIFACT_NOT_ENROLLED")
    # A self-consistent forged tuple mixing the enrolled firmware with another model.
    mixed_build = dict(build, modelArtifact=forged["modelArtifact"])
    refused_mapping(enrollment, sources(enrolled_resources(mixed_build)), "RTL_ARTIFACT_MISMATCH", "ARTIFACT_NOT_ENROLLED")
    # Duplicate declarations disagree (Deployment one tuple, Scenario another): a partial save.
    partial = enrolled_resources(build)
    partial["scenario"] = enrolled_resources(dict(build, firmwareArtifact=forged["firmwareArtifact"]))["scenario"]
    refused_mapping(enrollment, sources(partial), "RTL_ARTIFACT_MISMATCH", "ARTIFACT_TUPLE_MIXED")
    # URI and digest of one member name different bytes.
    torn = enrolled_resources(build)
    for key, path in (("deployment", ("spec", "artifacts", 0, "sourceRef")),
                      ("scenario", ("extensions", RTL_NAMESPACE, "firmwareArtifact", "uri"))):
        assign(torn[key], path, forged["firmwareArtifact"]["uri"])
    refused_mapping(enrollment, sources(torn), "RTL_ARTIFACT_MISMATCH", "ARTIFACT_IDENTITY_MALFORMED")


def test_public_preparation_propagates_refusals_and_rejects_changed_bindings(enrolled, no_process):
    enrollment, provider = enrolled
    build = enrollment.hardware_verification()["enrolledBuilds"][0]
    snapshot = compile_snapshot(sources(enrolled_resources(build)))
    # Documents edited after the compiler identity was frozen.
    stale = dict(snapshot, documents=sources(enrolled_resources(build, "irq-disconnected")))
    with pytest.raises(ExecutionInputError) as info:
        prep.prepare_snapshot("run-stale", stale, installation=enrollment, host_id=provider.host_id,
                              runtime_adapter=provider)
    assert info.value.code == "MPX-EFFECTIVE-INPUT-MISMATCH"
    # A compilable but unsupported graph reaches the provider mapping through public prepare_execution.
    changed = enrolled_resources(build)
    changed["scenario"]["spec"]["steps"][0]["schedule"]["at"] = 1
    with pytest.raises(ExecutionInputError) as info:
        prep.prepare_snapshot("run-changed", compile_snapshot(sources(changed)), installation=enrollment,
                              host_id=provider.host_id, runtime_adapter=provider)
    assert (info.value.code, info.value.diagnostics) == ("RTL_PROFILE_UNSUPPORTED", ("RESOURCE_DIFFERS",))
    # The binding's enrollment must be the installation it prepares for.
    with pytest.raises(prep.AdmissionRefusal) as info:
        prep.prepare_snapshot("run-x", snapshot, installation=object(), host_id=provider.host_id, runtime_adapter=provider)
    assert info.value.code == "RTL_INSTALLATION_CHANGED"
    # A host target registered for different provider code cannot prepare.
    inputs = prep.RenodeVerilatorInputs(enrollment)
    submission = prep.submission_for("run-y", snapshot)
    wrong = InspectionHost(provider.host_id, (TargetBinding("rtl-process-target", "renode.verilator",
                                                            "sha256:" + "1" * 64, ("simulated",), ("process",)),),
                           provider.schema_pins)
    with pytest.raises(ExecutionInputError) as info:
        prepare_execution(submission, wrong, (inputs,))
    assert info.value.code == "MPX-PROVIDER-IDENTITY-MISMATCH"
    # The phase expansion refuses a configuration that is not the prepared one.
    preparation = prep.prepare_snapshot("run-z", snapshot, installation=enrollment, host_id=provider.host_id,
                                        runtime_adapter=provider)
    foreign = dataclasses.replace(preparation.prepared.providers[0].configuration, private_config=b"{}")
    with pytest.raises(prep.AdmissionRefusal):
        inputs.lifecycle_phases(foreign, preparation.prepared)


def test_gui_and_cli_bytes_yield_equal_semantic_plan_and_lifecycle_digests(enrolled, tmp_path):
    enrollment, provider = enrolled
    build = enrollment.hardware_verification()["enrolledBuilds"][0]
    from importlib.resources import files
    schemas = [str(files("xverse_xdl").joinpath("profiles", name)) for name in prep.SCHEMA_FILES]
    for case_id in rtl_cosim.CASE_IDS:
        documents = sources(enrolled_resources(build, case_id))
        studio = compile_snapshot(documents)  # the Studio (GUI/API) compiler path
        folder = tmp_path / case_id
        folder.mkdir()
        paths = []
        for name, text in documents.items():
            path = folder / Path(name).name
            path.write_bytes(text.encode())
            paths.append(str(path))
        argv = [sys.executable, "-I", "-m", "xverse_xdl", "experiment", "compile", "--format", "json"]
        for schema in schemas:
            argv += ["--profile-schema", schema]
        result = subprocess.run(argv + paths, capture_output=True, text=True, check=True, timeout=120)
        plan = json.loads(result.stdout)["plan"]
        assert "sha256:" + plan["digest"]["value"] == studio["planDigest"]
        assert "sha256:" + plan["provenance"]["inputSemanticDigest"]["value"] == studio["semanticDigest"]
        # Same original bytes read back from the CLI files give the same public preparation/lifecycle.
        cli_documents = {name: (folder / Path(name).name).read_bytes().decode() for name in documents}
        gui = prep.prepare_snapshot("run-gui-cli", studio, installation=enrollment, host_id=provider.host_id,
                                    runtime_adapter=provider)
        cli = prep.prepare_snapshot("run-gui-cli", dict(studio, documents=cli_documents), installation=enrollment,
                                    host_id=provider.host_id, runtime_adapter=provider)
        assert (gui.prepared.digest, gui.lifecycle.digest) == (cli.prepared.digest, cli.lifecycle.digest)


# -- generated-script identity (contracts/generated-script-identity-examples.json) ----------

def _fixture_bytes(record):
    data = base64.b64decode(record["contentBase64"], validate=True)
    assert data == record["utf8"].encode("utf-8")
    return data


def test_generated_script_identity_examples_are_reproduced_exactly():
    fixture = example("generated-script-identity-examples.json")
    originals = {r["path"]: _fixture_bytes(r) for r in fixture["originalRenderedFiles"]}
    for record in fixture["originalRenderedFiles"]:
        assert prep.script_pin(record["path"], originals[record["path"]]) == {
            k: record[k] for k in ("path", "sizeBytes", "sha256")}
    manifest = prep.generated_script_manifest(originals["capture.py"], originals["run.resc"])
    expected = fixture["expected"]
    assert manifest == expected["manifest"]
    assert canonical_bytes(manifest).decode() == expected["canonicalUtf8"]
    assert len(canonical_bytes(manifest)) == expected["canonicalSizeBytes"]
    digest = prep.verify_generated_scripts(manifest, originals["capture.py"], originals["run.resc"])
    assert digest == prep.generated_script_digest(manifest) == expected["generatedScriptDigest"]
    for check in fixture["byteMutationChecks"]:
        changed = dict(originals)
        changed[check["replacePath"]] = base64.b64decode(check["replacementBase64"], validate=True)
        assert changed[check["replacePath"]] == check["replacementUtf8"].encode()
        measured = prep.generated_script_manifest(changed["capture.py"], changed["run.resc"])
        assert check["expectedChangedPin"] in measured["files"]
        assert prep.generated_script_digest(measured) == check["expectedMeasuredDigest"] != digest
        with pytest.raises(prep.GeneratedScriptError):
            prep.verify_generated_scripts(manifest, changed["capture.py"], changed["run.resc"])
    for check in fixture["manifestMutationChecks"]:
        assert check["expectedValidation"] == "reject" and check["expectedGeneratedScriptDigest"] is None
        with pytest.raises(prep.GeneratedScriptError):
            prep.verify_generated_scripts(check["candidateManifest"], originals["capture.py"], originals["run.resc"])
    for check in fixture["digestSubstitutionChecks"]:
        supplied = check.get("suppliedDigest") or H(check["preimageUtf8"].encode())
        assert check["expectedVerification"] == "reject" and supplied != digest
    order = fixture["objectKeyOrderCheck"]
    alternate = json.loads(order["alternateInputJson"])
    assert canonical_bytes(prep.validate_generated_script_manifest(alternate)).decode() == order["expectedCanonicalUtf8"]
    assert prep.generated_script_digest(alternate) == order["expectedGeneratedScriptDigest"] == digest


def test_generated_scripts_are_frozen_at_preparation_and_rechecked_before_acquisition(tmp_path):
    fixture = example("generated-script-identity-examples.json")
    originals = {r["path"]: _fixture_bytes(r) for r in fixture["originalRenderedFiles"]}
    staging = tmp_path / "cpu"
    staging.mkdir(mode=0o700)
    (staging / "capture.py").write_bytes(originals["capture.py"])
    # Only one complete script: no digest is ever emitted.
    with pytest.raises(ExecutionInputError) as info:
        prep.freeze_generated_scripts(staging)
    assert info.value.code == "RTL_INSTALLATION_UNAVAILABLE"
    (staging / "run.resc").write_bytes(originals["run.resc"])
    frozen = prep.freeze_generated_scripts(staging)
    assert frozen.digest == fixture["expected"]["generatedScriptDigest"]
    assert frozen.manifest == fixture["expected"]["manifest"]
    assert prep.recheck_generated_scripts(staging, frozen) == frozen.digest
    # The same bytes at another staging location have the same identity.
    moved = tmp_path / "elsewhere"
    shutil.copytree(staging, moved)
    assert prep.freeze_generated_scripts(moved).digest == frozen.digest
    for damage in (lambda d: (d / "run.resc").write_bytes(originals["run.resc"].replace(b"\n", b"\r\n")),
                   lambda d: (d / "capture.py").unlink(),
                   lambda d: ((d / "run.resc").unlink(), (d / "run.resc").symlink_to(moved / "run.resc"))):
        shutil.rmtree(staging)
        shutil.copytree(moved, staging)
        damage(staging)
        with pytest.raises(prep.AdmissionRefusal) as info:
            prep.recheck_generated_scripts(staging, frozen)
        assert (info.value.code, info.value.reason) == ("RTL_SOURCE_CHANGED", "GENERATED_SCRIPT_CHANGED")
