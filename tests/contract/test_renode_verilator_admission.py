"""STV-T002: independent host enrollment of the qualified renode.verilator reference bundle.

Every case uses the actual qualified package, its candidate trust record and the pinned
Renode runtime (env.sh: RTL_BUNDLE, RTL_TRUST_CANDIDATE, RENODE_ROOT, PLATFORM_WT). Inputs
are read-only; mutations operate on private copies. Refusals are observed as a refused
admission with no published private installation and no process/network effect.
STV-T003 appends descriptor/readiness/dispatch admission cases in a later section.
"""

from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.providers.descriptors import UnavailableProvider
from xverse_studio.providers.renode_verilator import ADAPTER_PENDING, install_from_launcher
from xverse_studio.providers.renode_verilator import enrollment as rtl
from xverse_studio.providers.renode_verilator.enrollment import Enrollment, enroll
from xverse_studio.providers.renode_verilator.installation import (
    InstallationError,
    check_apphost,
    check_firmware,
    check_model,
)

ENV = {name: os.environ.get(name) for name in ("RENODE_ROOT", "RTL_BUNDLE", "RTL_TRUST_CANDIDATE", "PLATFORM_WT")}
pytestmark = pytest.mark.skipif(
    not all(ENV.values()), reason="Requires the qualified RTL bundle, trust candidate, Renode root and platform 024 (env.sh)."
)
RENODE = Path(ENV["RENODE_ROOT"] or "/nonexistent")
BUNDLE = Path(ENV["RTL_BUNDLE"] or "/nonexistent")
TRUST = Path(ENV["RTL_TRUST_CANDIDATE"] or "/nonexistent")
CONTRACTS = Path(ENV["PLATFORM_WT"] or "/nonexistent") / "specs/024-rtl-verification-studio/contracts"
INSTALLATIONS = ("provider-installations", "renode.verilator")


def C(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def J(value):
    return H(C(value))


@contextmanager
def owned(tmp):
    with prepare_root(tmp / "data") as prepared, own_root(prepared) as anchor:
        yield anchor


def stage(tmp):
    bundle, trust = tmp / "bundle", tmp / "operator" / "trust.json"
    shutil.copytree(BUNDLE, bundle)
    trust.parent.mkdir()
    shutil.copyfile(TRUST, trust)
    return bundle, trust


def attempt(tmp, bundle, trust, renode=RENODE):
    with owned(tmp) as anchor:
        return enroll(anchor, renode_root=renode, bundle_root=bundle, trust_record=trust)


def refused(tmp, reason, bundle, trust, renode=RENODE, code=None):
    with pytest.raises(InstallationError) as info:
        attempt(tmp, bundle, trust, renode)
    assert info.value.reason == reason, info.value
    if code:
        assert info.value.code == code
    # Nothing was published: the private installation appears only after full validation.
    assert not (tmp / "data" / INSTALLATIONS[0]).exists()
    return info.value


def rewrite_manifest(bundle):
    """A self-consistent bundle: manifest recomputed over whatever members it now holds."""
    manifest = json.loads((bundle / "bundle-manifest.json").read_bytes())
    manifest["files"] = [{"path": name, "sizeBytes": len((bundle / name).read_bytes()),
                          "sha256": H((bundle / name).read_bytes()), "role": role}
                         for name, role in sorted(rtl.BUNDLE_ROLES.items())]
    manifest["buildReceiptDigest"] = H((bundle / "build-receipt.json").read_bytes())
    (bundle / "bundle-manifest.json").write_bytes(C(manifest))


def retrust(bundle, trust, **overrides):
    """The operator re-pins the trust entry to everything the forged bundle claims."""
    document = json.loads(trust.read_bytes())
    build = document["builds"][0]
    receipt = (bundle / "build-receipt.json").read_bytes()
    build.update(bundleManifestDigest=H((bundle / "bundle-manifest.json").read_bytes()), buildReceiptDigest=H(receipt),
                 referenceProvenanceDigest=H((bundle / "reference-provenance.json").read_bytes()),
                 firmwareDigest=H((bundle / "firmware.elf").read_bytes()),
                 modelDigest=H((bundle / "libVtop.so").read_bytes()))
    try:
        parsed = json.loads(receipt)
        build["verificationReceiptDigest"] = J(parsed["verification"])
        build["approvedToolIdentityDigest"] = J(parsed["tools"])
    except (ValueError, KeyError, TypeError):
        pass
    build.update(overrides)
    trust.write_bytes(C(document))


def forge_receipt(bundle, trust, mutate=None, raw=None, **overrides):
    receipt = json.loads((bundle / "build-receipt.json").read_bytes())
    if mutate:
        mutate(receipt)
    data = C(receipt)
    (bundle / "build-receipt.json").write_bytes(raw(data) if raw else data)
    rewrite_manifest(bundle)
    retrust(bundle, trust, **overrides)


def witness(record):
    return json.loads(base64.b64decode(record["contentBase64"]))


def set_witness(record, value):
    data = C(value)
    record.update(sha256=H(data), sizeBytes=len(data), contentBase64=base64.b64encode(data).decode())


# -- positive admission of the actual qualified package -------------------------------

def test_actual_reference_bundle_is_admitted_with_bounded_projection(tmp_path):
    trust = json.loads(TRUST.read_bytes())
    with owned(tmp_path) as anchor:
        enrollment = enroll(anchor, renode_root=RENODE, bundle_root=BUNDLE, trust_record=TRUST)
        assert enrollment.verify_current() == enrollment.installation_digest
    extension = enrollment.hardware_verification()
    schema = json.loads((CONTRACTS / "enrollment.schema.json").read_text())
    Draft202012Validator({"$schema": schema["$schema"], "$defs": schema["$defs"],
                          "$ref": "#/$defs/hardwareVerification"}).validate(extension)
    [build] = extension["enrolledBuilds"]
    entry = trust["builds"][0]
    assert build["enrollmentId"] == "rtl-enrollment-" + hashlib.sha256(C(entry)).hexdigest()
    assert extension["installationDigest"] == enrollment.installation_digest
    assert extension["enrollmentSetDigest"] == J({"schemaVersion": "xverse.rtl-enrollment-set/1.0",
                                                  "installationDigest": enrollment.installation_digest,
                                                  "enrolledBuilds": [build]})
    assert extension["traceFormats"] == ["none"] and extension["externalComparison"] is False
    for key, member, digest in (("firmwareArtifact", "firmware.elf", "firmwareDigest"),
                                ("modelArtifact", "libVtop.so", "modelDigest"),
                                ("buildReceipt", "build-receipt.json", "buildReceiptDigest"),
                                ("sourceProvenance", "reference-provenance.json", "referenceProvenanceDigest")):
        data = (BUNDLE / member).read_bytes()
        assert build[key] == {"uri": "urn:xverse:artifact:sha256:" + H(data)[7:], "sha256": H(data),
                              "sizeBytes": len(data)}
        assert build[key]["sha256"] == entry[digest]
    receipt = json.loads((BUNDLE / "build-receipt.json").read_bytes())
    assert J(receipt["verification"]) == entry["verificationReceiptDigest"] == build["verificationReceiptDigest"]
    assert build["rtlSourceDigest"] == "sha256:caf0a80bb9980e7f3f6efe8b6bdab6764e33d2f43d8cb6f3e454fc9c43d329ec"
    assert len(C(extension)) <= 16 * 1024
    assert enrollment.native_facts["firmware"] == {"cpu": "cortex-m55", "architecture": "v8.1-M.main", "profile": "M"}
    # Private content-addressed installation holds exactly the nine original members.
    staged = tmp_path / "data" / INSTALLATIONS[0] / INSTALLATIONS[1] / entry["bundleManifestDigest"][7:]
    assert enrollment.staged_directory == staged
    assert sorted(p.name for p in staged.iterdir()) == sorted(p.name for p in BUNDLE.iterdir())
    for member in staged.iterdir():
        assert member.read_bytes() == (BUNDLE / member.name).read_bytes()
        assert member.stat().st_mode & 0o777 == 0o600
    assert staged.stat().st_mode & 0o777 == 0o700
    # No private host path leaves enrollment through public projections.
    public = C(extension) + C(enrollment.installation_record())
    for private in (tmp_path, RENODE, BUNDLE, TRUST):
        assert str(private).encode() not in public


def test_actual_receipts_match_the_platform_closed_schemas():
    """Cross-check: Studio admits the same bytes the platform's closed schemas describe."""
    receipt = json.loads((BUNDLE / "build-receipt.json").read_bytes())
    Draft202012Validator(json.loads((CONTRACTS / "build-receipt.schema.json").read_text())).validate(receipt)
    Draft202012Validator(json.loads((CONTRACTS / "verification-receipt.schema.json").read_text())).validate(
        receipt["verification"])
    examples = json.loads((CONTRACTS / "verification-receipt-examples.json").read_text())
    assert examples["requiredCaseIds"] == rtl.REQUIRED_CASE_IDS


def test_enrollment_creates_no_process_download_or_native_load(tmp_path, monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("enrollment attempted a process, network or native-load effect")

    for owner, name in ((subprocess, "Popen"), (os, "fork"), (os, "posix_spawn"), (os, "posix_spawnp"),
                        (os, "execv"), (os, "execve"), (os, "system"), (socket, "create_connection"),
                        (socket.socket, "connect")):
        monkeypatch.setattr(owner, name, forbidden)
    import ctypes

    loaded, original = [], ctypes.CDLL

    def recording(name, *args, **kwargs):
        loaded.append(name)
        return original(name, *args, **kwargs)

    monkeypatch.setattr(ctypes, "CDLL", recording)
    attempt(tmp_path, BUNDLE, TRUST)
    # Only the process's own libc handle (renameat2 publication) is ever obtained.
    assert all(name is None for name in loaded)


# -- independent trust authority ------------------------------------------------------

def test_bundle_cannot_authorize_itself(tmp_path):
    bundle, trust = stage(tmp_path)
    document = json.loads(trust.read_bytes())
    document["builds"][0]["bundleManifestDigest"] = "sha256:" + "1" * 64
    trust.write_bytes(C(document))
    refused(tmp_path, "BUNDLE_NOT_TRUSTED", bundle, trust, code="RTL_ARTIFACT_MISMATCH")


def test_trust_record_copied_inside_bundle_is_not_independent(tmp_path):
    bundle, _trust = stage(tmp_path)
    shutil.copyfile(TRUST, bundle / "trust.json")
    refused(tmp_path, "TRUST_RECORD_INSIDE_BUNDLE", bundle, bundle / "trust.json", code="RTL_INSTALLATION_UNAVAILABLE")


def test_missing_trust_record_refuses(tmp_path):
    bundle, trust = stage(tmp_path)
    trust.unlink()
    refused(tmp_path, "TRUST_RECORD_MISSING", bundle, trust, code="RTL_INSTALLATION_UNAVAILABLE")


def test_self_consistent_forged_firmware_is_refused(tmp_path):
    bundle, trust = stage(tmp_path)
    data = bytearray((bundle / "firmware.elf").read_bytes())
    data[-1] ^= 0xFF
    (bundle / "firmware.elf").write_bytes(bytes(data))
    rewrite_manifest(bundle)
    refused(tmp_path, "BUNDLE_NOT_TRUSTED", bundle, trust)
    # Even an operator re-pinning every outer digest cannot bless bytes the qualified receipt never tested.
    retrust(bundle, trust)
    refused(tmp_path / "again", "FIRMWARE_BINDING", bundle, trust)


def test_self_consistent_forged_model_is_refused(tmp_path):
    bundle, trust = stage(tmp_path)
    (bundle / "libVtop.so").write_bytes((bundle / "libVtop.so").read_bytes() + b"\0")
    rewrite_manifest(bundle)
    retrust(bundle, trust)
    refused(tmp_path, "MODEL_BINDING", bundle, trust)


@pytest.mark.parametrize("field,value,reason", [
    ("buildReceiptDigest", "sha256:" + "2" * 64, "BUNDLE_TRUST_BINDING"),
    ("sourceRevision", "b" * 40, "BUNDLE_TRUST_BINDING"),
    ("referenceProvenanceDigest", "sha256:" + "3" * 64, "SOURCE_PROVENANCE_BINDING"),
    ("firmwareDigest", "sha256:" + "4" * 64, "FIRMWARE_BINDING"),
    ("modelDigest", "sha256:" + "5" * 64, "MODEL_BINDING"),
    # The raw top.sv hash is not the composite source-closure digest.
    ("rtlSourceDigest", "sha256:553d9c27d8bd4b9c3d82727391cab37c05bd82ea9259c14f49bf4ed17dd55f0c", "RTL_SOURCE_BINDING"),
    ("verificationReceiptDigest", "sha256:" + "6" * 64, "VERIFICATION_RECEIPT_DIGEST"),
    ("approvedToolIdentityDigest", "sha256:" + "7" * 64, "TOOL_BINDING"),
    ("traceCapability", "vcd", "TRACE_CAPABILITY_BINDING"),
])
def test_trust_entry_binds_every_exact_identity(tmp_path, field, value, reason):
    bundle, trust = stage(tmp_path)
    receipt = json.loads((bundle / "build-receipt.json").read_bytes())
    raw_top = next(item["sha256"] for item in receipt["sourceFiles"] if item["path"].endswith("/rtl/top.sv"))
    if field == "rtlSourceDigest":
        assert value == raw_top
    document = json.loads(trust.read_bytes())
    document["builds"][0][field] = value
    trust.write_bytes(C(document))
    refused(tmp_path, reason, bundle, trust)


@pytest.mark.parametrize("mutation,reason,code", [
    (lambda t: t.update(extra=1), "TRUST_RECORD_FIELDS", None),
    (lambda t: t["builds"][0].update(note="x"), "TRUST_RECORD_BUILD_FIELDS", None),
    (lambda t: t.update(schemaVersion="xverse.rtl-host-trust/2.0"), "TRUST_RECORD_VERSION", None),
    (lambda t: t["builds"][0].update(dirtyDiffDigest="sha256:" + "8" * 64), "TRUST_RECORD_SOURCE", None),
    (lambda t: t["builds"][0].update(firmwareDigest="sha256:" + "0" * 64), "TRUST_RECORD_DIGEST", None),
    (lambda t: t["renode"]["files"][0].update(sizeBytes=True), "TRUST_RECORD_RUNTIME_FILE", None),
    (lambda t: t["renode"].update(closureDigest="sha256:" + "9" * 64), "TRUST_RECORD_CLOSURE_DIGEST", None),
    (lambda t: t["renode"].update(links=[]), "TRUST_RECORD_RUNTIME_LINKS", None),
    (lambda t: t.update(builds=[dict(t["builds"][0], bundleManifestDigest="sha256:" + c * 64) for c in "abcde"]),
     "TRUST_RECORD_BUILDS", None),
    (lambda t: t.update(builds=[dict(t["builds"][0], bundleManifestDigest="sha256:" + "f" * 64), t["builds"][0]]),
     "TRUST_RECORD_ORDER", None),
    (lambda t: t.update(builds=[t["builds"][0], dict(t["builds"][0])]), "TRUST_RECORD_ORDER", None),
])
def test_trust_record_closed_format(tmp_path, mutation, reason, code):
    bundle, trust = stage(tmp_path)
    document = json.loads(trust.read_bytes())
    mutation(document)
    trust.write_bytes(C(document))
    refused(tmp_path, reason, bundle, trust, code=code)


@pytest.mark.parametrize("edit,reason,code", [
    (lambda raw: raw.replace(b'"sizeBytes":', b'"sizeBytes":1.0,"x":', 1), "TRUST_RECORD_NUMBER", None),
    (lambda raw: b'{"contractRef":"x",' + raw[1:], "TRUST_RECORD_DUPLICATE_KEY", None),
    (lambda raw: b"\xef\xbb\xbf" + raw, "TRUST_RECORD_BOM", None),
    (lambda raw: raw + b" " * (1024 * 1024), "TRUST_RECORD_LIMIT", "RTL_LIMIT_EXCEEDED"),
])
def test_trust_record_strict_bytes(tmp_path, edit, reason, code):
    bundle, trust = stage(tmp_path)
    trust.write_bytes(edit(trust.read_bytes()))
    refused(tmp_path, reason, bundle, trust, code=code)


# -- package format, members and filesystem aliases ----------------------------------

def _truncate(bundle, _tmp):
    data = (bundle / "firmware.elf").read_bytes()
    (bundle / "firmware.elf").write_bytes(data[:-100])


def _mutate_template(bundle, _tmp):
    (bundle / "platform.repl").write_bytes((bundle / "platform.repl").read_bytes().replace(b"0", b"1", 1))


def _symlink_member(bundle, tmp):
    shutil.copyfile(bundle / "platform.repl", tmp / "outside.repl")
    (bundle / "platform.repl").unlink()
    (bundle / "platform.repl").symlink_to(tmp / "outside.repl")


def _hard_link_member(bundle, tmp):
    os.link(bundle / "run.resc.in", tmp / "alias.resc")


def _fifo_member(bundle, _tmp):
    (bundle / "run.resc.in").unlink()
    os.mkfifo(bundle / "run.resc.in")


def _world_writable(bundle, _tmp):
    (bundle / "capture.py.in").chmod(0o666)


def _extra_member(bundle, _tmp):
    (bundle / "result.json").write_text("{}")


def _missing_member(bundle, _tmp):
    (bundle / "reference-provenance.json").unlink()


def _mutated_manifest(bundle, _tmp):
    (bundle / "bundle-manifest.json").write_bytes((bundle / "bundle-manifest.json").read_bytes() + b"\n")


@pytest.mark.parametrize("damage,reason", [
    (_truncate, "BUNDLE_MEMBER_HASH"),
    (_mutate_template, "BUNDLE_MEMBER_HASH"),
    (_symlink_member, "BUNDLE_MEMBER_NOT_REGULAR"),
    (_hard_link_member, "BUNDLE_MEMBER_HARD_LINK"),
    (_fifo_member, "BUNDLE_MEMBER_NOT_REGULAR"),
    (_world_writable, "BUNDLE_MEMBER_WORLD_WRITABLE"),
    (_extra_member, "BUNDLE_MEMBERS_DIFFER"),
    (_missing_member, "BUNDLE_MEMBERS_DIFFER"),
    (_mutated_manifest, "BUNDLE_NOT_TRUSTED"),
])
def test_wrong_truncated_linked_or_mutated_members_refuse(tmp_path, damage, reason):
    bundle, trust = stage(tmp_path)
    damage(bundle, tmp_path)
    refused(tmp_path, reason, bundle, trust)


def test_unknown_manifest_fields_refuse_even_when_trust_is_repinned(tmp_path):
    bundle, trust = stage(tmp_path)
    manifest = json.loads((bundle / "bundle-manifest.json").read_bytes())
    manifest["signature"] = "self-asserted"
    (bundle / "bundle-manifest.json").write_bytes(C(manifest))
    retrust(bundle, trust)
    refused(tmp_path, "BUNDLE_MANIFEST_FIELDS", bundle, trust)


def test_symlinked_and_unsafe_host_paths_refuse(tmp_path):
    bundle, trust = stage(tmp_path)
    (tmp_path / "alias").symlink_to(bundle)
    refused(tmp_path, "BUNDLE_ROOT_UNSAFE", tmp_path / "alias", trust, code="RTL_INSTALLATION_UNAVAILABLE")
    refused(tmp_path, "BUNDLE_ROOT_PATH_UNSAFE", Path(str(bundle) + "/../bundle"), trust)
    spaced = tmp_path / "with space"
    shutil.copytree(bundle, spaced)
    refused(tmp_path, "BUNDLE_ROOT_PATH_UNSAFE", spaced, trust)
    (tmp_path / "trust-alias.json").symlink_to(trust)
    refused(tmp_path, "TRUST_RECORD_NOT_REGULAR", bundle, tmp_path / "trust-alias.json")
    (tmp_path / "renode-alias").symlink_to(RENODE)
    refused(tmp_path, "RUNTIME_ROOT_UNSAFE", bundle, trust, renode=tmp_path / "renode-alias")


# -- embedded verification receipt, provenance and cross-field bindings --------------

def _swap_nonce(receipt):
    verification = receipt["verification"]
    first, second = verification["directCases"]
    nonce = witness(first["ready"])["captureNonce"]
    identity = rtl.derive_native_identities(verification["inputs"], verification["qualificationId"],
                                            second["caseId"], nonce)
    set_witness(second["ready"], {"schemaVersion": "xverse.hardware-ready/1.0", **identity})
    capture = witness(second["capture"])
    capture.update(identity)
    set_witness(second["capture"], capture)


def _change_capture(receipt):
    case = receipt["verification"]["directCases"][0]
    capture = witness(case["capture"])
    capture["snapshots"][0]["raw"]["verdictWord"] = 0
    set_witness(case["capture"], capture)


def _outer_argv(receipt):
    receipt["commands"][0]["argv"].append("--extra")


def _absolute_argv(receipt):
    for commands in (receipt["commands"], receipt["verification"]["commands"]):
        commands[0]["argv"][1] = "/home/operator/cmake"


def _changed_integration(receipt):
    receipt["integrationSourceManifest"]["files"][0]["sizeBytes"] += 1
    receipt["integrationSourceDigest"] = J(receipt["integrationSourceManifest"])


@pytest.mark.parametrize("mutation,raw,overrides,reason", [
    (lambda r: r.update(extra=1), None, {}, "BUILD_RECEIPT_FIELDS"),
    (lambda r: r.update(schemaVersion="xverse.rtl-build/2.0"), None, {}, "BUILD_RECEIPT_VERSION"),
    (None, lambda data: json.dumps(json.loads(data), indent=1, sort_keys=True).encode(), {}, "BUILD_RECEIPT_NONCANONICAL"),
    (None, lambda data: data.replace(b'"exitCode":0', b'"exitCode":0.0', 1), {}, "BUILD_RECEIPT_NUMBER"),
    (None, lambda data: b'{"limitations":["x"],' + data[1:], {}, "BUILD_RECEIPT_DUPLICATE_KEY"),
    (lambda r: r.update(dirtyDiffDigest="sha256:" + "1" * 64), None, {}, "BUILD_RECEIPT_DIRTY_SOURCE"),
    (lambda r: r["verification"]["inputs"].update(dirtyDiffDigest="sha256:" + "1" * 64), None, {},
     "VERIFICATION_DIRTY_SOURCE"),
    (lambda r: r.update(verification={"operation": "all", "status": "pass"}), None, {}, "VERIFICATION_FIELDS"),
    (lambda r: r["verification"]["checks"][2].update(passedCount=9), None, {}, "VERIFICATION_CHECK_INCOMPLETE"),
    (lambda r: r["verification"]["checks"][0].update(expectedCount=True), None, {}, "VERIFICATION_CHECK_INCOMPLETE"),
    (lambda r: r["verification"].update(checks=[c for c in r["verification"]["checks"] if c["checkId"] != "robot"]),
     None, {}, "VERIFICATION_CHECK_ORDER"),
    (lambda r: r["verification"]["inputs"].update(traceCapability="vcd"), None, {"traceCapability": "vcd"},
     "VERIFICATION_CHECK_ORDER"),
    (lambda r: r["verification"].update(qualificationId="20261127T094551Z-d28b30ac"), None, {},
     "DIRECT_READY_IDENTITY"),
    (_swap_nonce, None, {}, "DIRECT_NONCE_REUSED"),
    (_change_capture, None, {}, "DIRECT_CAPTURE_ORACLE"),
    (lambda r: r["verification"]["directCases"][1]["stop"].update(escalated=True), None, {}, "DIRECT_STOP_NOT_NORMAL"),
    (lambda r: r["artifacts"]["rtlTest"].update(sha256="sha256:" + "a" * 64), None, {}, "RTL_TEST_BINDING"),
    (_outer_argv, None, {}, "COMMAND_BINDING"),
    (_absolute_argv, None, {}, "BUILD_RECEIPT_COMMAND_ARGV"),
    (_changed_integration, None, {}, "INTEGRATION_DIGEST_BINDING"),
    (lambda r: r["compatibilityPatch"].update(reason="changed"), None, {}, "BUILD_RECEIPT_PATCH"),
    (lambda r: r["templates"]["run.resc.in"].update(sizeBytes=1), None, {}, "TEMPLATE_BINDING"),
])
def test_embedded_receipt_semantics_refuse_under_repinned_trust(tmp_path, mutation, raw, overrides, reason):
    bundle, trust = stage(tmp_path)
    forge_receipt(bundle, trust, mutation, raw, **overrides)
    refused(tmp_path, reason, bundle, trust)


def test_changed_source_provenance_refuses(tmp_path):
    bundle, trust = stage(tmp_path)
    provenance = json.loads((bundle / "reference-provenance.json").read_bytes())
    provenance["limitations"].append("edited after qualification")
    (bundle / "reference-provenance.json").write_bytes(C(provenance))
    rewrite_manifest(bundle)
    retrust(bundle, trust)
    refused(tmp_path, "SOURCE_PROVENANCE_BINDING", bundle, trust)


# -- actual ELF / ISA / native dependency identities ----------------------------------

def test_firmware_model_and_apphost_elf_identities():
    firmware = (BUNDLE / "firmware.elf").read_bytes()
    model = (BUNDLE / "libVtop.so").read_bytes()
    apphost = (RENODE / "renode").read_bytes()
    assert check_firmware(firmware)["cpu"] == "cortex-m55"
    assert set(check_model(model)["needed"]) <= {"libc.so.6", "libm.so.6", "ld-linux-x86-64.so.2"}
    assert "libc.so.6" in check_apphost(apphost)["needed"]
    for check, data, reason in ((check_firmware, model, "FIRMWARE_ELF_IDENTITY"),
                                (check_model, firmware, "MODEL_ELF_IDENTITY"),
                                (check_model, apphost, "MODEL_ELF_SEARCH_PATH"),  # a PIE apphost is not a model
                                (check_apphost, model, "APPHOST_ELF_INTERPRETER")):
        with pytest.raises(InstallationError) as info:
            check(data)
        assert info.value.reason == reason
    wrong_machine = bytearray(firmware)
    wrong_machine[18] = 0x3E
    other_cpu = firmware.replace(b"cortex-m55\0", b"cortex-m33\0", 1)
    assert other_cpu != firmware
    unadmitted = model.replace(b"libm.so.6\0", b"libz.so.6\0", 1)
    assert unadmitted != model
    for check, data, reason in ((check_firmware, bytes(wrong_machine), "FIRMWARE_ELF_IDENTITY"),
                                (check_firmware, other_cpu, "FIRMWARE_ELF_ISA"),
                                (check_firmware, firmware[:40], "FIRMWARE_ELF_HEADER"),
                                (check_model, unadmitted, "MODEL_ELF_DEPENDENCY_UNADMITTED")):
        with pytest.raises(InstallationError) as info:
            check(data)
        assert info.value.reason == reason


# -- complete Renode runtime closure --------------------------------------------------

@pytest.fixture(scope="module")
def runtime_copy(tmp_path_factory):
    target = tmp_path_factory.mktemp("runtime") / "renode"
    shutil.copytree(RENODE, target, symlinks=True)
    return target


def _changed_dll(root, tmp):
    (root / "AntShell.dll").write_bytes((root / "AntShell.dll").read_bytes() + b"\0")


def _extra_file(root, tmp):
    (root / "extra.log").write_text("cache")


def _missing_file(root, tmp):
    (root / "AntShell.dll").rename(tmp / "AntShell.dll")


def _extra_link(root, tmp):
    (root / "renode-alias").symlink_to("renode")


def _cache_directory(root, tmp):
    (root / "__pycache__").mkdir()


def _retargeted_link(root, tmp):
    link = root / "plugins/SystemCModule/lib/socket-cpp"
    link.unlink()
    link.symlink_to("../../IntegrationLibrary")


def _hard_linked_runtime_file(root, tmp):
    os.link(root / "AntShell.dll", tmp / "alias.dll")


@pytest.mark.parametrize("damage,reason", [
    (None, None),
    (_changed_dll, "RUNTIME_CLOSURE_DIFFERS"),
    (_extra_file, "RUNTIME_CLOSURE_DIFFERS"),
    (_missing_file, "RUNTIME_CLOSURE_DIFFERS"),
    (_extra_link, "RUNTIME_LINKS_DIFFER"),
    (_cache_directory, "RUNTIME_MUTABLE_CACHE"),
    (_retargeted_link, "RUNTIME_LINKS_DIFFER"),
    (_hard_linked_runtime_file, "RUNTIME_FILE_HARD_LINK"),
])
def test_complete_runtime_closure_is_verified(tmp_path, runtime_copy, damage, reason):
    work = tmp_path / "work"
    work.mkdir()
    saved = tmp_path / "saved"
    shutil.copytree(runtime_copy, saved, symlinks=True) if damage else None
    try:
        if damage is None:
            assert isinstance(attempt(tmp_path, BUNDLE, TRUST, runtime_copy), Enrollment)
            return
        damage(runtime_copy, work)
        refused(tmp_path, reason, BUNDLE, TRUST, renode=runtime_copy)
    finally:
        if damage is not None:
            shutil.rmtree(runtime_copy)
            shutil.copytree(saved, runtime_copy, symlinks=True)


# -- native launcher pairing and installed-provider seam -----------------------------

@pytest.mark.parametrize("selected", [
    ("--renode-root",), ("--rtl-reference-bundle",), ("--rtl-trust-record",),
    ("--renode-root", "--rtl-reference-bundle"), ("--renode-root", "--rtl-trust-record"),
    ("--rtl-reference-bundle", "--rtl-trust-record"),
])
def test_launcher_requires_all_three_paired_options(tmp_path, monkeypatch, capsys, selected):
    from xverse_studio.host import launcher

    values = {"--renode-root": RENODE, "--rtl-reference-bundle": BUNDLE, "--rtl-trust-record": TRUST}
    argv = ["xverse-studio", "--data-dir", str(tmp_path / "data")]
    for option in selected:
        argv += [option, str(values[option])]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(launcher.uvicorn, "run", lambda *a, **k: pytest.fail("launcher must not start"))
    with pytest.raises(SystemExit) as info:
        launcher.main()
    assert info.value.code == 2
    assert "must be selected together" in capsys.readouterr().err
    assert not (tmp_path / "data").exists()


def _launch(tmp_path, monkeypatch, trust):
    from xverse_studio.host import launcher

    started = {}
    monkeypatch.setattr(sys, "argv", ["xverse-studio", "--data-dir", str(tmp_path / "data"), "--port", "8765",
                                      "--renode-root", str(RENODE), "--rtl-reference-bundle", str(BUNDLE),
                                      "--rtl-trust-record", str(trust)])
    monkeypatch.setattr(launcher.uvicorn, "run", lambda app, **_options: started.update(app=app))
    launcher.main()
    app = started["app"]
    token = json.loads((tmp_path / "data" / "bootstrap.json").read_text())["bootstrapToken"]
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    client.headers["Origin"] = "http://127.0.0.1:8765"
    response = client.post("/api/v1/session", json={"bootstrapToken": token})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
    return app, client


def test_launcher_enrolls_and_installs_the_inspectable_binding(tmp_path, monkeypatch, capsys):
    app, client = _launch(tmp_path, monkeypatch, TRUST)
    binding = app.state.studio.runs.installed_providers["renode.verilator"]
    assert isinstance(binding.enrollment, Enrollment)
    assert "enrolled: installationDigest " + binding.enrollment.installation_digest in capsys.readouterr().err
    with client:
        [descriptor] = [d for d in client.get("/api/v1/providers").json()["items"]
                        if d["providerId"] == "renode.verilator"]
        # STV-T003 installed the adapter: the actual descriptor carries the bounded enrolled inventory.
        # (Before it, this seam published ADAPTER_PENDING with no operation; see the STV-T003 section.)
        assert descriptor["available"] is True and descriptor["operations"] == ["start", "stop", "cancel"]
        assert descriptor["hardwareVerification"] == binding.enrollment.hardware_verification()
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        response = client.get(f"/api/v1/providers/renode.verilator/enrollments/{build['enrollmentId']}"
                              "/artifacts/build-receipt",
                              params={"enrollmentSetDigest": binding.enrollment.enrollment_set_digest})
        assert response.status_code == 200
        assert base64.b64decode(response.json()["contentBase64"]) == (BUNDLE / "build-receipt.json").read_bytes()


def test_launcher_refusal_keeps_authoring_available(tmp_path, monkeypatch, capsys):
    trust = tmp_path / "operator-trust.json"
    document = json.loads(TRUST.read_bytes())
    document["builds"][0]["modelDigest"] = "sha256:" + "5" * 64
    trust.write_bytes(C(document))
    app, client = _launch(tmp_path, monkeypatch, trust)
    binding = app.state.studio.runs.installed_providers["renode.verilator"]
    assert type(binding) is UnavailableProvider and not hasattr(binding, "enrollment")
    assert "RTL_ARTIFACT_MISMATCH (MODEL_BINDING)" in capsys.readouterr().err
    with client:
        [descriptor] = [d for d in client.get("/api/v1/providers").json()["items"]
                        if d["providerId"] == "renode.verilator"]
        assert descriptor["blockedReasons"][0]["code"] == "RTL_ARTIFACT_MISMATCH"
        assert client.post("/api/v1/projects", json={"name": "authoring"}).status_code == 201
    assert not (tmp_path / "data" / INSTALLATIONS[0]).exists()


def test_install_from_launcher_reports_without_paths(tmp_path):
    messages = []
    bundle, trust = stage(tmp_path)
    trust.unlink()
    with owned(tmp_path) as anchor:
        binding = install_from_launcher(anchor, renode_root=RENODE, bundle_root=bundle, trust_record=trust,
                                        report=messages.append)
    assert type(binding) is UnavailableProvider
    assert messages == ["renode.verilator enrollment refused: RTL_INSTALLATION_UNAVAILABLE (TRUST_RECORD_MISSING)"]


# ===================================================================================
# STV-T003 — installed descriptor, finite admission, dispatch admission and host permit
# ===================================================================================
#
# The launcher enrolls the real $RTL_BUNDLE / $RTL_TRUST_CANDIDATE / $RENODE_ROOT. Refusal cases
# forbid process creation and observe that no native acquisition happened (no run, or a run whose
# dispatch failed before any owner/child existed). The native owner is STV-T004: until it exists,
# an admitted dispatch refuses after admission, before acquisition.

import dataclasses
from copy import deepcopy

from xverse.maestro.execution import HostExecutionPermit

from xverse_studio.blueprints import rtl_cosim
from xverse_studio.providers.descriptors import admit_descriptor, validate_installed_binding
from xverse_studio.providers.reference_control import CONTROL_STATES
from xverse_studio.providers.renode_verilator import installed_binding
from xverse_studio.providers.renode_verilator.adapter import RenodeVerilatorProvider
from xverse_studio.providers.renode_verilator.preparation import AdmissionRefusal, private_configuration
from xverse_studio.storage.core import digest as studio_digest
from xverse_studio.xdl import XDLAdapter
from xverse_studio.xdl.examples import RTL_NAMESPACE


PROCESS_EFFECTS = ((subprocess, "Popen"), (os, "fork"), (os, "posix_spawn"), (os, "posix_spawnp"),
                   (os, "execv"), (os, "execve"), (socket, "create_connection"))


def forbid_processes(monkeypatch):
    """Forbid process/network effects; returns the originals so a case can allow its own native start."""
    originals = {(owner, name): getattr(owner, name) for owner, name in PROCESS_EFFECTS}

    def forbidden(*_args, **_kwargs):
        raise AssertionError("admission attempted a process, network or native-load effect")

    for owner, name in PROCESS_EFFECTS:
        monkeypatch.setattr(owner, name, forbidden)
    return originals


def allow_processes(monkeypatch, originals):
    for (owner, name), value in originals.items():
        monkeypatch.setattr(owner, name, value)


def _rtl_project(client):
    response = client.post("/api/v1/projects", json={"name": "rtl reference", "blueprintRef": "m55-rtl-reference"})
    assert response.status_code == 201, response.text
    return response.json()


def _documents(project):
    return {d["path"]: (doc_id, d) for doc_id, d in project["documents"].items()}


def _put(client, project, key, value):
    doc_id, _document = _documents(project)["xdl/" + rtl_cosim.FILENAMES[key]]
    response = client.put(f"/api/v1/projects/{project['projectId']}/documents/{doc_id}",
                          json={"content": rtl_cosim.serialize(value), "format": "json"},
                          headers={"If-Match": f'"{project["revision"]}"'})
    assert response.status_code == 200, response.text
    return response.json()


def _resources(project):
    return {key: json.loads(_documents(project)["xdl/" + name][1]["content"]) for key, name in rtl_cosim.FILENAMES.items()}


def _apply(client, project, build, case_id):
    """Existing revision-chained document PUTs, Deployment then Scenario (enrollment-authoring.md section 5)."""
    applied = rtl_cosim.apply_enrolled_build(_resources(project), build, case_id)
    project = _put(client, project, "deployment", applied["deployment"])
    return _put(client, project, "scenario", applied["scenario"])


def _preflight(client, project):
    response = client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                           json={"revision": project["revision"], "providerId": "renode.verilator"})
    assert response.status_code == 200, response.text
    return response.json()


def _codes(preflight):
    return {(d["code"], d.get("reason")) for d in preflight["diagnostics"] if d.get("severity") == "error"}


def _start(client, preflight, key):
    return client.post("/api/v1/runs", json={"snapshotId": preflight["snapshotId"], "preflightId": preflight["preflightId"]},
                       headers={"Idempotency-Key": key})


def _rtl_descriptor(client):
    [descriptor] = [d for d in client.get("/api/v1/providers").json()["items"] if d["providerId"] == "renode.verilator"]
    return descriptor


def _serving(tmp_path, monkeypatch, body, trust=TRUST):
    """Run `body(app, client)` inside the launcher while it still holds the data-root anchor.

    The real launcher keeps its owned anchor for the server lifetime; `_launch` returns after the
    stubbed server, when the anchor is already released. Current admission rechecks that anchor.
    """
    from xverse_studio.host import launcher

    result = {}
    monkeypatch.setattr(sys, "argv", ["xverse-studio", "--data-dir", str(tmp_path / "data"), "--port", "8765",
                                      "--renode-root", str(RENODE), "--rtl-reference-bundle", str(BUNDLE),
                                      "--rtl-trust-record", str(trust)])

    def serve(app, **_options):
        token = json.loads((tmp_path / "data" / "bootstrap.json").read_text())["bootstrapToken"]
        client = TestClient(app, base_url="http://127.0.0.1:8765")
        client.headers["Origin"] = "http://127.0.0.1:8765"
        response = client.post("/api/v1/session", json={"bootstrapToken": token})
        assert response.status_code == 200, response.text
        client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
        with client:
            result["value"] = body(app, client)

    monkeypatch.setattr(launcher.uvicorn, "run", serve)
    launcher.main()
    return result["value"]


def test_actual_installed_descriptor_is_published_with_the_enrolled_inventory(tmp_path, monkeypatch):
    app, client = _launch(tmp_path, monkeypatch, TRUST)
    binding = app.state.studio.runs.installed_providers["renode.verilator"]
    assert type(binding) is RenodeVerilatorProvider
    enrollment = binding.enrollment
    with client:
        descriptor = _rtl_descriptor(client)
        capabilities = client.get("/api/v1/capabilities").json()
    [listed] = [d for d in capabilities["providers"] if d["providerId"] == "renode.verilator"]
    assert listed == descriptor == admit_descriptor(binding.descriptor())
    assert capabilities["capabilityDigest"] == studio_digest(app.state.studio.runs.provider_descriptors())
    validate_installed_binding(binding, descriptor)
    schema = json.loads((CONTRACTS / "enrollment.schema.json").read_text())
    Draft202012Validator({"$schema": schema["$schema"], "$defs": schema["$defs"],
                          "$ref": "#/$defs/hardwareVerification"}).validate(descriptor["hardwareVerification"])
    extension = descriptor["hardwareVerification"]
    assert extension == enrollment.hardware_verification()
    assert extension["installationDigest"] == descriptor["installationDigest"] == enrollment.installation_digest
    assert extension["enrollmentSetDigest"] == J({"schemaVersion": "xverse.rtl-enrollment-set/1.0",
                                                  "installationDigest": enrollment.installation_digest,
                                                  "enrolledBuilds": extension["enrolledBuilds"]})
    assert 1 == len(extension["enrolledBuilds"]) <= 4
    assert extension["traceFormats"] == ["none"] and extension["externalComparison"] is False
    assert (descriptor["providerVersion"], descriptor["contractVersion"], descriptor["evidenceScope"],
            descriptor["maturity"]) == ("0.1.0", "1.0", "firmware_rtl_reference", "prototype")
    assert (descriptor["supportedHostOS"], descriptor["architectures"], descriptor["realizationClasses"],
            descriptor["targetClasses"]) == (["Linux"], ["x86_64"], ["simulated"], ["process"])
    assert descriptor["available"] is True and descriptor["hostCompatible"] is True
    assert descriptor["implementationDigest"] == enrollment.implementation_digest
    assert descriptor["operations"] == ["start", "stop", "cancel"] and list(binding.controls) == ["stop", "cancel"]
    for record in descriptor["capabilityRecords"]:
        assert record["legalStates"] == (["ready"] if record["kind"] == "start" else list(CONTROL_STATES[record["kind"]]))
        assert record["parametersSchema"] == {"type": "object", "properties": {}, "additionalProperties": False}
        assert record["physicalEffects"] is False and record["targetClass"] == "process"
    assert {k: descriptor["limits"][k] for k in ("maxConcurrentRuns", "maxDurationSeconds", "maxStartupSeconds",
                                                  "maxCleanupSeconds")} == {"maxConcurrentRuns": 1, "maxDurationSeconds": 30,
                                                                            "maxStartupSeconds": 10, "maxCleanupSeconds": 5}
    # STV-T009 enables the existing generic frozen rerun contract (M1 had reruns_enabled=False).
    from xverse_studio.runs.frozen import CONTRACT as FROZEN_RERUN_CONTRACT
    assert descriptor["rerunContract"] == {**FROZEN_RERUN_CONTRACT, "sourceVersions": ["0.1.0"]}
    assert binding.reruns_enabled is True
    public = C(descriptor) + C(binding.installation)
    for private in (tmp_path, RENODE, BUNDLE, TRUST):
        assert str(private).encode() not in public


def test_enrolled_tuple_preflights_ready_and_dispatches_one_native_run(tmp_path, monkeypatch):
    def body(app, client):
        runs = app.state.studio.runs
        binding = runs.installed_providers["renode.verilator"]
        enrollment = binding.enrollment
        build = enrollment.hardware_verification()["enrolledBuilds"][0]
        originals = forbid_processes(monkeypatch)
        project = _rtl_project(client)
        # Static blueprint: inspectable, but refused (unresolved artifact tokens) with the contract code.
        static = _preflight(client, project)
        assert static["status"] == "blocked"
        assert ("RTL_ARTIFACT_MISMATCH", "ARTIFACT_TOKENS_UNRESOLVED") in _codes(static)
        # Interrupted apply: only the Deployment saved; the partial source refuses until reconciled.
        partial = _put(client, project, "deployment",
                       rtl_cosim.apply_enrolled_build(_resources(project), build, "poll-and-irq")["deployment"])
        assert ("RTL_ARTIFACT_MISMATCH", "ARTIFACT_TOKENS_UNRESOLVED") in _codes(_preflight(client, partial))
        project, digests = partial, {}
        for case_id in rtl_cosim.CASE_IDS:
            project = _apply(client, project, build, case_id)
            ready = _preflight(client, project)
            assert ready["status"] == "ready", ready["diagnostics"]
            snapshot = runs.store.get("snapshot", ready["snapshotId"])
            config = snapshot["configuration"]
            # The complete tuple resolves to the stable installation identity of this enrollment.
            assert (config["installationDigest"], config["enrollmentSetDigest"], config["enrollmentId"],
                    config["implementationDigest"]) == (enrollment.installation_digest, enrollment.enrollment_set_digest,
                                                        build["enrollmentId"], enrollment.implementation_digest)
            assert config["effectiveConfiguration"]["profile"]["caseId"] == case_id
            assert ready["providerIdentity"]["installationDigest"] == enrollment.installation_digest
            facts = ready["readiness"]
            assert facts["resources"]["facts"]["executionCapacity"] == {"maximum": 128, "used": 0, "remaining": 128}
            assert facts["ownership"]["facts"] == {"nativeOwner": "available"}  # STV-T004 owner installed
            assert facts["target"]["facts"]["phases"] == ["fw-prepare", "fw-start", "ip-prepare", "ip-start",
                                                          "cpu-prepare", "cpu-start", "cpu-ready", "fw-ready", "ip-ready"]
            digests[case_id] = (ready["planDigest"], ready["semanticDigest"])
        assert digests["poll-and-irq"] != digests["irq-disconnected"]

        # Start: generic dispatch to the installed STV-T004 owner. Every preceding step ran with process and
        # network effects forbidden; only this admitted start may launch the one direct Renode child
        # (amendment A-001 closed environment), through the persistent owner and public Maestro lifecycle.
        allow_processes(monkeypatch, originals)
        response = _start(client, ready, "start-key-1")
        assert response.status_code == 202, response.text
        run_id = response.json()["runId"]
        owner = binding._owner
        assert owner is not None and owner.task is not None
        assert owner.task.wait(60) == 0
        forbid_processes(monkeypatch)  # nothing below may start another process
        run = client.get(f"/api/v1/runs/{run_id}").json()
        assert (run["state"], run["cleanup"]) == ("stopped", "complete") and "reason" not in run
        execution = run["runtimeStatus"]["execution"]
        assert (execution["stopReason"], execution["childState"], execution["processExitCode"]) == (
            "completed", "released", None)
        assert execution["reasonCodes"] == [] and execution["launchDigest"].startswith("sha256:")
        assert execution["capture"]["status"] == "verified"
        assert run_id not in runs.children and owner.router.contexts == {}
        assert binding.claims_used() == 1  # the public claim was created and settled released
        assert run["capabilities"] == ["stop", "cancel"] and run["inputSurface"] is None
        # Exact idempotent retry returns the same run without a second dispatch; a changed request conflicts.
        assert _start(client, ready, "start-key-1").json()["runId"] == run_id
        conflict = _start(client, _preflight(client, project), "start-key-1")
        assert conflict.status_code == 409 and conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"
        assert len(client.get("/api/v1/runs").json()["items"]) == 1

        # The retained backend-owned request is admissible now; its host permit binds the exact preparation.
        admission = binding.admit_dispatch(runs.directory(run_id))
        preparation = admission.preparation
        assert (admission.run_id, admission.installation_digest, admission.enrollment_id) == (
            run_id, enrollment.installation_digest, build["enrollmentId"])
        assert private_configuration(preparation) == runs.store.get("snapshot", ready["snapshotId"])["configuration"][
            "effectiveConfiguration"]
        runtime_binding = "sha256:" + "7" * 64
        with pytest.raises(AdmissionRefusal) as info:
            binding.host_permit(dataclasses.replace(admission), runtime_binding_digest=runtime_binding)
        assert info.value.reason == "ADMISSION_NOT_ISSUED_BY_BINDING"
        permit = binding.host_permit(admission, runtime_binding_digest=runtime_binding, now=1000.0)
        assert type(permit) is HostExecutionPermit
        assert (permit.permit_id, permit.environment_id, permit.expires_at - permit.not_before) == (
            "studio-" + run_id, binding.host_id, 30)
        assert run["operationId"] in permit.approval_reference
        assert enrollment.installation_digest in permit.approval_reference
        permit.validate(preparation.prepared, preparation.host, preparation.lifecycle, now=1000.5,
                        runtime_binding_digest=runtime_binding)
        with pytest.raises(AdmissionRefusal):  # single use
            binding.host_permit(admission, runtime_binding_digest=runtime_binding)
        from xverse.maestro.execution import ExecutionInputError
        with pytest.raises(ExecutionInputError) as error:
            permit.validate(preparation.prepared, preparation.host, preparation.lifecycle, now=1031.0,
                            runtime_binding_digest=runtime_binding)
        assert error.value.code == "MPX-PERMIT-TIME"
        with pytest.raises(ExecutionInputError) as error:
            permit.validate(preparation.prepared, preparation.host, preparation.lifecycle, now=1000.5,
                            runtime_binding_digest="sha256:" + "8" * 64)
        assert error.value.code == "MPX-RUNTIME-BINDING-MISMATCH"
        print(f"\nAPI planDigest/inputSemanticDigest: {digests}; lifecycleDigest[{run_id}]={preparation.lifecycle.digest}")

    _serving(tmp_path, monkeypatch, body)


def test_expired_stale_changed_or_reenrolled_inputs_refuse_before_any_run(tmp_path, monkeypatch):
    import xverse_studio.runs.service as service

    def body(app, client):
        runs = app.state.studio.runs
        binding = runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        forbid_processes(monkeypatch)
        project = _apply(client, _rtl_project(client), build, "poll-and-irq")
        # 1. Expired 60 s preflight TTL.
        ready = _preflight(client, project)
        assert ready["status"] == "ready"
        assert 59 <= ready["expiresAt"] - runs.store.get("snapshot", ready["snapshotId"])["createdAt"] <= 61
        real = service.time.time
        monkeypatch.setattr(service.time, "time", lambda: real() + 61)
        response = _start(client, ready, "ttl")
        monkeypatch.setattr(service.time, "time", real)
        assert response.status_code == 409 and response.json()["code"] == "PREFLIGHT_STALE"
        # 2. Source changed after preflight.
        ready = _preflight(client, project)
        project = _apply(client, project, build, "irq-disconnected")
        response = _start(client, ready, "source")
        assert response.status_code == 409 and response.json()["code"] == "PREFLIGHT_STALE"
        # 3. Different enrollment set (explicit re-enrollment with other trust bytes) after preflight.
        ready = _preflight(client, project)
        assert ready["status"] == "ready"
        reformatted = tmp_path / "reformatted-trust.json"
        reformatted.write_text(json.dumps(json.loads(TRUST.read_bytes()), indent=1) + "\n")
        with owned(tmp_path / "other") as anchor:
            renewed = installed_binding(enroll(anchor, renode_root=RENODE, bundle_root=BUNDLE, trust_record=reformatted))
            assert renewed.enrollment.enrollment_set_digest != binding.enrollment.enrollment_set_digest
            runs.installed_providers["renode.verilator"] = renewed
            response = _start(client, ready, "reenrolled")
            runs.installed_providers["renode.verilator"] = binding
        assert response.status_code == 409 and response.json()["code"] == "PREFLIGHT_STALE"
        # 4. Enrolled artifact bytes changed after preflight: current admission latches the installation.
        ready = _preflight(client, project)
        assert ready["status"] == "ready"
        staged = binding.enrollment.staged_directory / "libVtop.so"
        staged.write_bytes(staged.read_bytes() + b"\0")
        response = _start(client, ready, "artifact")
        assert response.status_code == 422 and response.json()["code"] == "ADMISSION_REJECTED"
        assert "RTL_INSTALLATION_CHANGED" in {d["code"] for d in response.json()["diagnostics"]}
        # The latched installation is published as unavailable (M1-08), with the latch as its blocked
        # reason; preflight then treats the provider as not admitted, and authoring stays inspectable.
        descriptor = _rtl_descriptor(client)
        assert descriptor["available"] is False
        assert [(r["code"], r["reason"]) for r in descriptor["blockedReasons"]] == [
            ("RTL_INSTALLATION_CHANGED", "STAGED_INSTALLATION_CHANGED")]
        assert descriptor["hardwareVerification"] == binding.enrollment.hardware_verification()
        blocked = _preflight(client, project)
        assert blocked["status"] == "blocked" and blocked["readiness"]["provider"]["status"] == "unavailable"
        assert any(code == "PROVIDER_UNAVAILABLE" for code, _ in _codes(blocked))
        assert "re-enroll" in blocked["readiness"]["provider"]["message"]
        assert client.get("/api/v1/runs").json()["items"] == []

    _serving(tmp_path, monkeypatch, body)


def _ready_sources(binding, case_id="poll-and-irq"):
    build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
    resources = rtl_cosim.static_resources()
    resources.update(rtl_cosim.apply_enrolled_build(resources, build, case_id))
    documents = {"xdl/" + rtl_cosim.FILENAMES[k]: rtl_cosim.serialize(v) for k, v in resources.items()}
    return resources, documents, XDLAdapter().compile(documents)


def test_one_active_run_and_cumulative_claim_bound_refuse(tmp_path, monkeypatch):
    with owned(tmp_path) as anchor:
        binding = installed_binding(enroll(anchor, renode_root=RENODE, bundle_root=BUNDLE, trust_record=TRUST))
        descriptor = admit_descriptor(binding.descriptor())
        _resources_, documents, compiled = _ready_sources(binding)
        forbid_processes(monkeypatch)
        checks, errors, config, limits = binding.readiness(documents, compiled, "renode.verilator", descriptor, 0)
        assert errors == [] and config is not None and limits["maxConcurrentRuns"] == 1
        checks, errors, config, _ = binding.readiness(documents, compiled, "renode.verilator", descriptor, 1)
        assert config is None and [(e["code"], e["reason"]) for e in errors] == [("RTL_OWNER_BUSY", "ACTIVE_RUN")]
        assert checks["resources"]["status"] == "blocked"
        # The 128th claim is admissible; with 128 retained claims the 129th is refused (no rotation).
        for used, admitted in ((127, True), (128, False)):
            monkeypatch.setattr(binding, "claims_used", lambda used=used: used)
            checks, errors, config, _ = binding.readiness(documents, compiled, "renode.verilator", descriptor, 0)
            assert checks["resources"]["facts"]["executionCapacity"] == {"maximum": 128, "used": used,
                                                                       "remaining": 128 - used}
            assert (config is not None) is admitted
            if not admitted:
                assert [(e["code"], e["reason"]) for e in errors] == [("RTL_RUN_ROOT_FULL", "CLAIM_CAPACITY_EXHAUSTED")]


@pytest.mark.parametrize("mutate,code,reason", [
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE].update(extra=True), "RTL_PROFILE_UNSUPPORTED", "RESOURCE_DIFFERS"),
    (lambda r: r["rtl-verification-profile"]["metadata"].update(version="2.0.0"), "RTL_PROFILE_UNSUPPORTED", "RESOURCE_DIFFERS"),
    (lambda r: r["deployment"]["spec"]["targets"][0].update(targetClass="container"), "RTL_PROFILE_UNSUPPORTED",
     "RESOURCE_DIFFERS"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE].update(trace=dict(rtl_cosim.TRACE_VCD)),
     "RTL_PROFILE_UNSUPPORTED", "TRACE_UNSUPPORTED"),
    (lambda r: r["scenario"]["extensions"][RTL_NAMESPACE]["modelArtifact"].update(
        uri="urn:xverse:artifact:sha256:" + "5" * 64, sha256="sha256:" + "5" * 64), "RTL_ARTIFACT_MISMATCH",
     "ARTIFACT_TUPLE_MIXED"),
])
def test_unsupported_sources_refuse_readiness_with_contract_codes(tmp_path, monkeypatch, mutate, code, reason):
    with owned(tmp_path) as anchor:
        binding = installed_binding(enroll(anchor, renode_root=RENODE, bundle_root=BUNDLE, trust_record=TRUST))
        resources, _documents, _compiled = _ready_sources(binding)
        mutate(resources)
        documents = {"xdl/" + rtl_cosim.FILENAMES[k]: rtl_cosim.serialize(v) for k, v in resources.items()}
        forbid_processes(monkeypatch)
        checks, errors, config, _ = binding.readiness(documents, XDLAdapter().compile(documents), "renode.verilator",
                                                      admit_descriptor(binding.descriptor()), 0)
        assert config is None and (code, reason) in {(e["code"], e["reason"]) for e in errors}
        assert checks["capabilities"]["status"] == "unsupported"
        assert binding.configuration(documents, None) is None


@pytest.mark.parametrize("edit,code,reason", [
    (lambda r: r["snapshot"].update(planDigest="sha256:" + "0" * 64), "RTL_SOURCE_CHANGED", "RUN_REQUEST_INVALID"),
    (lambda r: r.update(runId="run-other"), "RTL_SOURCE_CHANGED", "RUN_REQUEST_INVALID"),
    (lambda r: r["configuration"].update(enrollmentId="rtl-enrollment-" + "0" * 64), "RTL_SOURCE_CHANGED",
     "RUN_REQUEST_INVALID"),
    (lambda r: r["snapshot"].update(providerId="autoverse.demo"), "RTL_SOURCE_CHANGED", "RUN_REQUEST_INVALID"),
    ("stale-set", "RTL_INSTALLATION_CHANGED", "ENROLLMENT_SET_STALE"),
    ("changed-config", "RTL_SOURCE_CHANGED", "EFFECTIVE_CONFIGURATION_CHANGED"),
])
def test_dispatch_admission_refuses_changed_or_stale_requests(tmp_path, monkeypatch, edit, code, reason):
    from xverse_studio.storage.core import Problem

    def resign(request):
        request["snapshot"]["configuration"] = deepcopy(request["configuration"])
        frozen = {k: v for k, v in request["snapshot"].items() if k != "snapshotDigest"}
        request["snapshot"]["snapshotDigest"] = studio_digest(frozen)

    def body(app, client):
        runs = app.state.studio.runs
        binding = runs.installed_providers["renode.verilator"]
        build = binding.enrollment.hardware_verification()["enrolledBuilds"][0]
        ready = _preflight(client, _apply(client, _rtl_project(client), build, "irq-disconnected"))
        response = _start(client, ready, "retained")
        assert response.status_code == 202, response.text
        root = runs.directory(response.json()["runId"])
        owner = binding._owner
        assert owner.task.wait(60) == 0  # the retained native run completes and releases its child first
        forbid_processes(monkeypatch)
        claims, task = binding.claims_used(), owner.task
        request = json.loads((root / "request.json").read_bytes())
        if edit == "stale-set":  # a consistent, re-signed request frozen under another enrollment set
            request["configuration"]["enrollmentSetDigest"] = "sha256:" + "4" * 64
            resign(request)
        elif edit == "changed-config":  # consistent request whose frozen effective configuration differs
            request["configuration"]["effectiveConfiguration"]["profile"]["caseId"] = "poll-and-irq"
            resign(request)
        else:
            edit(request)
        copy = tmp_path / "copy" / root.name
        copy.mkdir(parents=True)
        (copy / "request.json").write_bytes(C(request))
        with pytest.raises(AdmissionRefusal) as info:
            binding.admit_dispatch(copy)
        assert (info.value.code, info.value.reason) == (code, reason)
        # prepare_backend_task maps it to the typed Problem generic dispatch records; nothing reaches the owner:
        # no new task, claim or retained original child context.
        with pytest.raises(Problem) as problem:
            binding.prepare_backend_task(copy)
        assert problem.value.code == code
        assert binding.claims_used() == claims and owner.task is task and owner.router.contexts == {}

    _serving(tmp_path, monkeypatch, body)


def test_installed_binding_falls_back_to_inspectable_unavailable_without_adapter(tmp_path, monkeypatch):
    with owned(tmp_path) as anchor:
        enrollment = enroll(anchor, renode_root=RENODE, bundle_root=BUNDLE, trust_record=TRUST)
    monkeypatch.setitem(sys.modules, "xverse_studio.providers.renode_verilator.adapter", None)
    binding = installed_binding(enrollment)
    assert type(binding) is UnavailableProvider and binding.enrollment is enrollment
    assert binding.descriptor()["blockedReasons"][0]["code"] == ADAPTER_PENDING
