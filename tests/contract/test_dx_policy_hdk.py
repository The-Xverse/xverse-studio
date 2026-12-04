"""DX-T004 PH-01..PH-22: strict developer policy and virtual HDK enrollment (contracts/hdk.md section 7)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import stat

import psutil
import pytest

from xverse_studio.api.app import create_app
from xverse_studio.host.ownership import own_root, prepare_root
from xverse_studio.providers.descriptors import UnavailableProvider
from xverse_studio.providers.renode_verilator import install_from_launcher as formal_install
from xverse_studio.providers.renode_verilator.installation import InstallationError
from xverse_studio_dx.provider import PROVIDER_ID, install_from_launcher
from xverse_studio_dx.provider.adapter import RenodeVerilatorDevProvider
from xverse_studio_dx.provider.policy import load_policy
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)


def env_path(name):
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"test environment variable {name} is not set (source the DX test environment file)")
    return Path(value)


def C(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def hdk_version():
    """E-33 (3): the version of the HDK under test (`$DX_HDK/hdk-manifest.json`; DX-T010 uses 1.1.0), never a literal."""
    return json.loads((Path(os.environ["DX_HDK"]) / "hdk-manifest.json").read_bytes())["version"]


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def policy_value(manifest_digest, **sections):
    value = {"schemaVersion": "xverse.dx-policy/1.0", "policyId": "dx.test-host", "principalUid": os.geteuid(),
             "allowedHdks": [{"hdkId": "m55-apb3-reference-hdk", "version": hdk_version(), "manifestDigest": manifest_digest}],
             "firmware": {"maxElfBytes": 4194304, "maxAdmittedFirmware": 256, "maxStoreBytes": 1073741824},
             "run": {"enabled": True, "maxVirtualDurationNs": 1000000000, "maxWallTimeoutSeconds": 120},
             "debug": {"enabled": True, "maxLeaseSeconds": 3540, "maxAttachTimeoutSeconds": 120,
                       "allowMmioDebuggerReads": True},
             "sandbox": {"bwrapPath": str(env_path("DX_BWRAP")), "bwrapSha256": H(env_path("DX_BWRAP").read_bytes())},
             "runtimeRoots": {"keep": 16}}
    value.update(sections)
    return value


def write_policy(path, value=None, *, raw=None, hdk=None):
    if raw is None:
        manifest = ((hdk or env_path("DX_HDK")) / "hdk-manifest.json").read_bytes()
        raw = json.dumps(value or policy_value(H(manifest))).encode()
    path.write_bytes(raw)
    return path


def copy_hdk(tmp_path, name="hdk"):
    target = tmp_path / name
    shutil.copytree(env_path("DX_HDK"), target)
    for path in [target, *target.rglob("*")]:
        path.chmod(0o700 if path.is_dir() else 0o600)
    return target


def trust_value():
    return json.loads(env_path("DX_HDK_TRUST").read_bytes())


def write_trust(path, value):
    path.write_text(json.dumps(value, indent=2))
    return path


def repin(hdk, trust_path=None, *, manifest_edit=None, trust_edit=None):
    """Recompute every manifest file entry from the bytes, rewrite C(manifest) and a matching trust/policy."""
    manifest = json.loads((hdk / "hdk-manifest.json").read_bytes())
    for entry in manifest["files"]:
        data = (hdk / entry["path"]).read_bytes()
        entry["sizeBytes"], entry["sha256"] = len(data), H(data)
    if manifest_edit:
        manifest_edit(manifest)
    (hdk / "hdk-manifest.json").write_bytes(C(manifest))
    digest = H(C(manifest))
    trust = trust_value()
    trust["hdks"][0]["manifestDigest"] = digest
    trust["hdks"][0]["modelSha256"] = H((hdk / "model/libVtop.so").read_bytes())
    if trust_edit:
        trust_edit(trust)
    if trust_path is not None:
        write_trust(trust_path, trust)
    return digest


def enroll(data_root, hdk, trust, policy):
    return install_from_launcher(data_root, renode_root=env_path("RENODE_ROOT"), hdk_root=hdk, hdk_trust=trust,
                                 policy_path=policy, launcher_instance_id=secrets.token_hex(16),
                                 report=lambda _message: None)


@pytest.fixture(scope="module")
def formal(tmp_path_factory):
    root = tmp_path_factory.mktemp("formal")
    with prepare_root(root / "data") as prepared, own_root(prepared) as anchor:
        binding = formal_install(anchor, renode_root=env_path("RENODE_ROOT"), bundle_root=env_path("RTL_BUNDLE"),
                                 trust_record=env_path("RTL_TRUST_CANDIDATE"), report=lambda _m: None)
    assert binding.descriptor()["available"] is True
    return binding


def refused(tmp_path, formal, code, *, hdk=None, trust=None, policy=None):
    """Enroll and assert the refusal contract: the code, formal still available, no process."""
    hdk = hdk or env_path("DX_HDK")
    trust = trust or env_path("DX_HDK_TRUST")
    policy = policy or write_policy(tmp_path / "policy.json", hdk=hdk if hdk != env_path("DX_HDK") else None)
    before = {child.pid for child in psutil.Process().children(recursive=True)}
    binding = enroll(tmp_path / "data", hdk, trust, policy)
    assert type(binding) is UnavailableProvider
    descriptor = binding.descriptor()
    assert descriptor["providerId"] == PROVIDER_ID and descriptor["blockedReasons"][0]["code"] == code
    app = create_app(tmp_path / "app", allowed_hosts=["testserver"],
                     installed_providers={"renode.verilator": formal, PROVIDER_ID: binding})
    descriptors = {item["providerId"]: item for item in app.state.studio.runs.provider_descriptors()}
    assert descriptors["renode.verilator"]["available"] is True
    assert descriptors[PROVIDER_ID]["available"] is False
    assert {child.pid for child in psutil.Process().children(recursive=True)} == before
    return binding


def test_ph01_valid_policy_loads(tmp_path):
    policy = load_policy(write_policy(tmp_path / "policy.json"), os.geteuid())
    assert policy.policy_id == "dx.test-host" and policy.digest == H((tmp_path / "policy.json").read_bytes())
    assert policy.runtime_roots_keep == 16 and policy.bwrap_path == str(env_path("DX_BWRAP"))


@pytest.mark.parametrize("raw", [
    b'{"schemaVersion":"xverse.dx-policy/1.0","schemaVersion":"xverse.dx-policy/1.0"}',
    "unknown", "float"])
def test_ph02_duplicate_unknown_key_and_float_limit_are_invalid(tmp_path, formal, raw):
    manifest_digest = H((env_path("DX_HDK") / "hdk-manifest.json").read_bytes())
    if raw == "unknown":
        raw = json.dumps({**policy_value(manifest_digest), "extra": 1}).encode()
    elif raw == "float":
        raw = json.dumps(policy_value(manifest_digest)).replace('"maxElfBytes": 4194304',
                                                                '"maxElfBytes": 4194304.0').encode()
        assert b"4194304.0" in raw
    elif isinstance(raw, bytes):
        value = policy_value(manifest_digest)
        raw = json.dumps(value).replace('"schemaVersion": "xverse.dx-policy/1.0"',
                                        '"schemaVersion": "xverse.dx-policy/1.0", "schemaVersion": "xverse.dx-policy/1.0"'
                                        ).encode()
    path = write_policy(tmp_path / "policy.json", raw=raw)
    with pytest.raises(InstallationError) as info:
        load_policy(path, os.geteuid())
    assert info.value.code == "DX_POLICY_INVALID"
    refused(tmp_path, formal, "DX_POLICY_INVALID", policy=path)


def test_ph03_principal_mismatch(tmp_path, formal):
    manifest_digest = H((env_path("DX_HDK") / "hdk-manifest.json").read_bytes())
    path = write_policy(tmp_path / "policy.json", {**policy_value(manifest_digest), "principalUid": os.geteuid() + 1})
    refused(tmp_path, formal, "DX_POLICY_PRINCIPAL_MISMATCH", policy=path)


def test_ph04_real_hdk_enrolls_with_stable_installation_digest(tmp_path):
    policy = write_policy(tmp_path / "policy.json")
    first = enroll(tmp_path / "data", env_path("DX_HDK"), env_path("DX_HDK_TRUST"), policy)
    second = enroll(tmp_path / "data", env_path("DX_HDK"), env_path("DX_HDK_TRUST"), policy)
    assert isinstance(first, RenodeVerilatorDevProvider) and isinstance(second, RenodeVerilatorDevProvider)
    assert first.enrollment.installation_digest == second.enrollment.installation_digest
    assert first.runtime_root.name != second.runtime_root.name
    # Policy limits and the trust operatorNote are not part of the installation identity.
    manifest_digest = H((env_path("DX_HDK") / "hdk-manifest.json").read_bytes())
    edited = policy_value(manifest_digest, firmware={"maxElfBytes": 8388608, "maxAdmittedFirmware": 3,
                                                     "maxStoreBytes": 2097152})
    trust = trust_value()
    trust["hdks"][0]["operatorNote"] = "Reviewed by the host operator."
    third = enroll(tmp_path / "data", env_path("DX_HDK"), write_trust(tmp_path / "trust.json", trust),
                   write_policy(tmp_path / "policy-2.json", edited))
    assert isinstance(third, RenodeVerilatorDevProvider)
    assert third.enrollment.installation_digest == first.enrollment.installation_digest
    assert third.installation["policyDigest"] != first.installation["policyDigest"]
    assert third.installation["hdkTrustBytesDigest"] != first.installation["hdkTrustBytesDigest"]


def test_ph05_trust_inside_hdk(tmp_path, formal):
    hdk = copy_hdk(tmp_path)
    trust = write_trust(hdk / "trust.json", trust_value())
    refused(tmp_path, formal, "DX_HDK_TRUST_INSIDE_HDK", hdk=hdk, trust=trust)


def test_ph06_extra_file_is_a_layout_error(tmp_path, formal):
    hdk = copy_hdk(tmp_path)
    (hdk / "docs" / "extra.txt").write_text("x")
    refused(tmp_path, formal, "DX_HDK_LAYOUT", hdk=hdk)


def test_ph07_oversized_roster_file(tmp_path, formal):
    hdk = copy_hdk(tmp_path)
    (hdk / "docs" / "README.md").write_bytes(b"x" * 65537)
    refused(tmp_path, formal, "DX_HDK_LIMIT", hdk=hdk)


def test_ph08_noncanonical_manifest(tmp_path, formal):
    hdk = copy_hdk(tmp_path)
    manifest = json.loads((hdk / "hdk-manifest.json").read_bytes())
    (hdk / "hdk-manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    refused(tmp_path, formal, "DX_HDK_MANIFEST_NONCANONICAL", hdk=hdk)


def test_ph09_trust_for_another_manifest(tmp_path, formal):
    trust = trust_value()
    trust["hdks"][0]["manifestDigest"] = "sha256:" + "1" * 64
    refused(tmp_path, formal, "DX_HDK_UNTRUSTED", trust=write_trust(tmp_path / "trust.json", trust))


def test_ph10_readme_byte_flip(tmp_path, formal):
    hdk = copy_hdk(tmp_path)
    data = bytearray((hdk / "docs/README.md").read_bytes())
    data[10] ^= 1
    (hdk / "docs/README.md").write_bytes(bytes(data))
    refused(tmp_path, formal, "DX_HDK_FILE_MISMATCH", hdk=hdk)


def test_ph11_trust_model_digest_changed(tmp_path, formal):
    trust = trust_value()
    trust["hdks"][0]["modelSha256"] = "sha256:" + "2" * 64
    refused(tmp_path, formal, "DX_HDK_MODEL_MISMATCH", trust=write_trust(tmp_path / "trust.json", trust))


def test_ph12_manifest_abi_gains_a_library(tmp_path, formal):
    hdk = copy_hdk(tmp_path)

    def edit(manifest):
        assert "librt.so.1" not in manifest["modelAbi"]["needed"]
        manifest["modelAbi"]["needed"] = sorted(manifest["modelAbi"]["needed"] + ["librt.so.1"])

    repin(hdk, tmp_path / "trust.json", manifest_edit=edit)
    refused(tmp_path, formal, "DX_HDK_ABI_MISMATCH", hdk=hdk, trust=tmp_path / "trust.json")


def test_ph13_trust_runtime_closure_changed(tmp_path, formal):
    trust = trust_value()
    trust["hdks"][0]["runtime"]["closureDigest"] = "sha256:" + "3" * 64
    refused(tmp_path, formal, "DX_HDK_RUNTIME_MISMATCH", trust=write_trust(tmp_path / "trust.json", trust))


def test_ph14_unreviewed_platform_description(tmp_path, formal):
    hdk = copy_hdk(tmp_path)
    with (hdk / "platform/platform.repl").open("ab") as stream:
        stream.write(b"// changed\n")
    repin(hdk, tmp_path / "trust.json")
    refused(tmp_path, formal, "DX_HDK_PLATFORM_UNREVIEWED", hdk=hdk, trust=tmp_path / "trust.json")


def test_ph15_policy_without_this_hdk(tmp_path, formal):
    policy = write_policy(tmp_path / "policy.json", policy_value("sha256:" + "4" * 64))
    refused(tmp_path, formal, "DX_HDK_NOT_ALLOWED", policy=policy)


def test_ph16_trust_unknown_key(tmp_path, formal):
    trust = trust_value()
    trust["hdks"][0]["extra"] = True
    refused(tmp_path, formal, "DX_HDK_TRUST_INVALID", trust=write_trust(tmp_path / "trust.json", trust))


def test_ph17_manifest_unknown_key(tmp_path, formal):
    hdk = copy_hdk(tmp_path)
    repin(hdk, tmp_path / "trust.json", manifest_edit=lambda manifest: manifest.update(extra=1))
    refused(tmp_path, formal, "DX_HDK_MANIFEST_INVALID", hdk=hdk, trust=tmp_path / "trust.json")


def test_ph18_sandbox_missing(tmp_path, formal):
    manifest_digest = H((env_path("DX_HDK") / "hdk-manifest.json").read_bytes())
    value = policy_value(manifest_digest)
    value["sandbox"]["bwrapPath"] = str(tmp_path / "missing" / "bwrap")
    refused(tmp_path, formal, "DX_SANDBOX_MISSING", policy=write_policy(tmp_path / "policy.json", value))


def test_ph19_sandbox_digest_changed(tmp_path, formal):
    manifest_digest = H((env_path("DX_HDK") / "hdk-manifest.json").read_bytes())
    value = policy_value(manifest_digest)
    value["sandbox"]["bwrapSha256"] = "sha256:" + "5" * 64
    refused(tmp_path, formal, "DX_SANDBOX_CHANGED", policy=write_policy(tmp_path / "policy.json", value))


def test_ph20_provenance_names_another_model(tmp_path, formal):
    hdk = copy_hdk(tmp_path)
    receipt = json.loads((hdk / "provenance/build-receipt.json").read_bytes())
    receipt["artifacts"]["model"]["sha256"] = "sha256:" + "6" * 64
    (hdk / "provenance/build-receipt.json").write_text(json.dumps(receipt, indent=2))
    repin(hdk, tmp_path / "trust.json")
    refused(tmp_path, formal, "DX_HDK_PROVENANCE_MISMATCH", hdk=hdk, trust=tmp_path / "trust.json")


def test_ph21_dx_directories_are_private_and_an_unsafe_inbox_refuses(tmp_path, formal):
    binding = enroll(tmp_path / "data", env_path("DX_HDK"), env_path("DX_HDK_TRUST"),
                     write_policy(tmp_path / "policy.json"))
    assert isinstance(binding, RenodeVerilatorDevProvider)
    for relative in ("dx", "dx/inbox", "dx/firmware"):
        info = os.stat(tmp_path / "data" / relative, follow_symlinks=False)
        assert stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700 and info.st_uid == os.geteuid()
    other = tmp_path / "other"
    (other / "data" / "dx" / "inbox").mkdir(parents=True)
    (other / "data" / "dx").chmod(0o700)
    (other / "data" / "dx" / "inbox").chmod(0o755)
    refused(other, formal, "DX_INBOX_UNSAFE", policy=tmp_path / "policy.json")


def test_ph22_policy_error_wins_over_an_hdk_error(tmp_path, formal):
    hdk = copy_hdk(tmp_path)
    (hdk / "docs" / "extra.txt").write_text("x")
    manifest_digest = H((hdk / "hdk-manifest.json").read_bytes())
    policy = write_policy(tmp_path / "policy.json", {**policy_value(manifest_digest), "principalUid": os.geteuid() + 1})
    refused(tmp_path, formal, "DX_POLICY_PRINCIPAL_MISMATCH", hdk=hdk, policy=policy)
