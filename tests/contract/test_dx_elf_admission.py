"""DX-T004 E-01..E-24: inbox staging and backend ELF admission (contracts/elf-admission.md section 4).

Fixtures are derived at test time from the M0 reference ELF (`$RTL_BUNDLE/firmware.elf`) and the DX-T003
sample workspace built with CMake into a temporary directory (never inside the repository)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import struct
import subprocess

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from xverse_studio.api.app import create_app
from xverse_studio_dx.api import DxContext, install_dx
from xverse_studio_dx.provider import PROVIDER_ID, firmware, install_from_launcher
from xverse_studio_dx.provider.adapter import RenodeVerilatorDevProvider
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

PORT = 8765
ORIGIN = f"http://127.0.0.1:{PORT}"


def env_path(name):
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"test environment variable {name} is not set (source the DX test environment file)")
    return Path(value)


def hdk_version():
    """E-33 (3): the version of the HDK under test (`$DX_HDK/hdk-manifest.json`; DX-T010 uses 1.1.0), never a literal."""
    return json.loads((Path(os.environ["DX_HDK"]) / "hdk-manifest.json").read_bytes())["version"]


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def write_policy(path, **firmware_limits):
    manifest = (env_path("DX_HDK") / "hdk-manifest.json").read_bytes()
    bwrap = env_path("DX_BWRAP")
    value = {"schemaVersion": "xverse.dx-policy/1.0", "policyId": "dx.test-host", "principalUid": os.geteuid(),
             "allowedHdks": [{"hdkId": "m55-apb3-reference-hdk", "version": hdk_version(), "manifestDigest": H(manifest)}],
             "firmware": {"maxElfBytes": 4194304, "maxAdmittedFirmware": 256, "maxStoreBytes": 1073741824,
                          **firmware_limits},
             "run": {"enabled": True, "maxVirtualDurationNs": 1000000000, "maxWallTimeoutSeconds": 120},
             "debug": {"enabled": True, "maxLeaseSeconds": 3540, "maxAttachTimeoutSeconds": 120,
                       "allowMmioDebuggerReads": True},
             "sandbox": {"bwrapPath": str(bwrap), "bwrapSha256": H(bwrap.read_bytes())}, "runtimeRoots": {"keep": 16}}
    path.write_text(json.dumps(value))
    return path


class Dev:
    def __init__(self, tmp_path, **limits):
        self.data = tmp_path / "data"
        self.binding = install_from_launcher(self.data, renode_root=env_path("RENODE_ROOT"), hdk_root=env_path("DX_HDK"),
                                             hdk_trust=env_path("DX_HDK_TRUST"),
                                             policy_path=write_policy(tmp_path / "policy.json", **limits),
                                             launcher_instance_id=secrets.token_hex(16), report=lambda _m: None)
        assert isinstance(self.binding, RenodeVerilatorDevProvider)
        self.app = create_app(self.data, allowed_hosts=[f"127.0.0.1:{PORT}"], bootstrap_token="tok",
                              installed_providers={PROVIDER_ID: self.binding})
        install_dx(self.app, DxContext(self.binding, None, False, self.binding.socket_base,
                                       self.binding.launcher_instance_id, PORT, data_root=self.data))
        self.client = TestClient(self.app, base_url=ORIGIN)
        self.client.headers["Origin"] = ORIGIN
        login = self.client.post("/api/v1/session", json={"bootstrapToken": "tok"})
        assert login.status_code == 200
        self.client.headers["X-CSRF-Token"] = login.json()["csrfToken"]
        self.inbox = self.data / "dx" / "inbox"

    def stage(self, data, *, name=None, mode=0o600):
        path = self.inbox / (name or hashlib.sha256(data).hexdigest() + ".elf")
        path.write_bytes(data)
        path.chmod(mode)
        return path

    def admit(self, data, *, sha=None, size=None, extra=None, key=None):
        body = {"sha256": sha or H(data), "sizeBytes": len(data) if size is None else size,
                "hdkId": "m55-apb3-reference-hdk", "hdkVersion": hdk_version(),
                "source": {"commit": None, "dirty": None, "dirtyDiffDigest": None}, **(extra or {})}
        return self.client.post("/api/v1/dx/firmware-admissions", json=body,
                                headers={"Idempotency-Key": key or "dx-" + secrets.token_hex(16)})

    def store_files(self):
        root = self.data / "dx" / "firmware"
        return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


@pytest.fixture
def dev(tmp_path):
    instance = Dev(tmp_path)
    with instance.client:
        yield instance


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    build = tmp_path_factory.mktemp("sample-build")
    subprocess.run(["cmake", "-S", str(env_path("DX_SAMPLE_WORKSPACE")), "-B", str(build)], check=True,
                   capture_output=True, timeout=300)
    subprocess.run(["cmake", "--build", str(build), "--target", "firmware-v1", "firmware-v2", "firmware-probe"],
                   check=True, capture_output=True, timeout=300)
    return {name: (build / f"firmware-{name}.elf").read_bytes() for name in ("v1", "v2", "probe")}


def reference():
    return (env_path("RTL_BUNDLE") / "firmware.elf").read_bytes()


def header(data):
    return struct.unpack_from("<HHIIIIIHHHHHH", data, 16)


def phdr(data, index=0):
    phoff = header(data)[4]
    return list(struct.unpack_from("<IIIIIIII", data, phoff + index * 32))


def set_phdr(data, index, values):
    out = bytearray(data)
    struct.pack_into("<IIIIIIII", out, header(data)[4] + index * 32, *values)
    return bytes(out)


def vector_offset(data):
    load = phdr(data)
    assert load[0] == 1 and load[3] == 0
    return load[1]


def schema_admission():
    contracts = env_path("DX_PLATFORM_CONTRACTS")
    document = json.loads((contracts / "cli-output.schema.json").read_text())
    return Draft202012Validator({"$schema": document["$schema"], "$defs": document["$defs"],
                                 "$ref": "#/$defs/admission"})


def rejected(dev, data, rule):
    dev.stage(data)
    response = dev.admit(data)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "DX_ELF_REJECTED" and response.json()["details"]["rule"] == rule
    assert dev.store_files() == []


def unsafe(response, reason):
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "DX_INBOX_UNSAFE" and response.json()["details"]["reason"] == reason


def test_e01_reference_firmware_is_admitted(dev):
    data = reference()
    assert H(data).endswith("43ef") and H(data).startswith("sha256:0945be9e")
    dev.stage(data)
    response = dev.admit(data)
    assert response.status_code == 201, response.text
    record = response.json()
    schema_admission().validate(record)
    elf = record["elf"]
    assert elf["entry"] == 93 and elf["initialSp"] == 0x20010000 and elf["resetVector"] == 0x5D
    assert elf["loads"] == [{"paddr": 0, "vaddr": 0, "filesz": 632, "memsz": 632, "flags": "RX"}]
    assert elf["floatAbi"] == "soft"
    assert record["admissionId"] == "fwa-" + H(data)[7:39]
    assert record["firmwareUri"] == "urn:xverse:dev-firmware:sha256:" + H(data)[7:]
    stored = dev.data / "dx/firmware" / H(data)[7:] / "firmware.elf"
    assert stored.read_bytes() == data and oct(stored.stat().st_mode & 0o777) == "0o400"
    assert not (dev.inbox / (H(data)[7:] + ".elf")).exists()


def test_e02_same_bytes_with_a_new_key_return_the_existing_record(dev):
    data = reference()
    dev.stage(data)
    first = dev.admit(data)
    files = dev.store_files()
    dev.stage(data)
    second = dev.admit(data, extra={"source": {"commit": "a" * 40, "dirty": True, "dirtyDiffDigest": None}})
    assert first.status_code == 201 and second.status_code == 200
    assert second.json() == first.json() and dev.store_files() == files


def test_e03_two_sample_variants_are_distinct_admissions(dev, samples):
    responses = []
    for name in ("v1", "v2"):
        dev.stage(samples[name])
        responses.append(dev.admit(samples[name]))
    assert [r.status_code for r in responses] == [201, 201]
    assert responses[0].json()["firmwareSha256"] != responses[1].json()["firmwareSha256"]


def test_e04_elf64_class(dev):
    data = bytearray(reference())
    data[4] = 2
    rejected(dev, bytes(data), "R1")


def test_e05_wrong_machine(dev):
    data = bytearray(reference())
    struct.pack_into("<H", data, 18, 62)
    rejected(dev, bytes(data), "R2")


def test_e06_wrong_eabi_version(dev):
    data = bytearray(reference())
    flags = header(bytes(data))[6]
    struct.pack_into("<I", data, 36, (flags & 0x00FFFFFF) | 0x04000000)
    rejected(dev, bytes(data), "R3")


def test_e07_load_moved_into_the_ip_aperture(dev):
    data = reference()
    load = phdr(data)
    load[3] = 0x40000000
    rejected(dev, set_phdr(data, 0, load), "R7")


def test_e08_virtual_range_over_the_mailbox(dev):
    data = reference()
    load = phdr(data)
    load[2] = 0x20000000
    rejected(dev, set_phdr(data, 0, load), "R9")


def test_e09_two_overlapping_rom_loads(dev):
    data = bytearray(reference())
    load = phdr(bytes(data))
    table = struct.pack("<IIIIIIII", *load) + struct.pack("<IIIIIIII", 1, load[1], 0x100, 0x100, 0x100, 0x100,
                                                          load[6], load[7])
    while len(data) % 4:
        data += b"\0"
    offset = len(data)
    data += table
    struct.pack_into("<I", data, 28, offset)
    struct.pack_into("<H", data, 44, 2)
    rejected(dev, bytes(data), "R8")


def test_e10_even_reset_vector(dev):
    data = bytearray(reference())
    offset = vector_offset(bytes(data)) + 4
    struct.pack_into("<I", data, offset, struct.unpack_from("<I", data, offset)[0] & ~1)
    rejected(dev, bytes(data), "R12")


def test_e11_initial_stack_pointer_outside_ram(dev):
    data = bytearray(reference())
    struct.pack_into("<I", data, vector_offset(bytes(data)), 0x20020000)
    rejected(dev, bytes(data), "R11")


def test_e12_cpu_name_cortex_m4(dev):
    data = bytearray(reference())
    (_t, _m, _v, _e, _ph, shoff, _f, _eh, _phe, _phn, _she, shnum, _str) = header(bytes(data))
    for index in range(shnum):
        fields = list(struct.unpack_from("<IIIIIIIIII", data, shoff + index * 40))
        if fields[1] == 0x70000003:
            start, size = fields[4], fields[5]
            break
    section = bytes(data[start:start + size])
    position = section.lower().find(b"cortex-m55\0")
    assert position > 0
    # Rewrite the NTBS as "cortex-m4" and shrink the 'aeabi' sub-section, its Tag_File block and sh_size by one.
    new = section[:position] + b"cortex-m4\0" + section[position + 11:]
    new = bytearray(new)
    struct.pack_into("<I", new, 1, struct.unpack_from("<I", new, 1)[0] - 1)
    tag_file = new.index(b"aeabi\0") + 6
    assert new[tag_file] == 1
    struct.pack_into("<I", new, tag_file + 1, struct.unpack_from("<I", new, tag_file + 1)[0] - 1)
    data[start:start + size] = bytes(new) + b"\0"
    fields[5] = size - 1
    struct.pack_into("<IIIIIIIIII", data, shoff + index * 40, *fields)
    rejected(dev, bytes(data), "R14")


def test_e13_symlinked_inbox_file(dev, tmp_path):
    data = reference()
    target = tmp_path / "target.elf"
    target.write_bytes(data)
    target.chmod(0o600)
    (dev.inbox / (H(data)[7:] + ".elf")).symlink_to(target)
    unsafe(dev.admit(data), "LINK")
    assert target.read_bytes() == data and dev.store_files() == []


def test_e14_group_readable_inbox_file(dev):
    data = reference()
    dev.stage(data, mode=0o644)
    unsafe(dev.admit(data), "MODE")


def test_e15_declared_digest_differs_from_the_bytes(dev):
    data = bytearray(reference())
    name = H(bytes(data))[7:] + ".elf"
    data[100] ^= 1
    dev.stage(bytes(data), name=name)
    response = dev.admit(reference())
    assert response.status_code == 409 and response.json()["code"] == "DX_FIRMWARE_DIGEST_MISMATCH"
    assert dev.store_files() == []


def test_e16_size_above_the_policy_limit(dev):
    data = reference()
    dev.stage(data)
    response = dev.admit(data, size=4194304 + 1)
    assert response.status_code == 413 and response.json()["code"] == "DX_FIRMWARE_TOO_LARGE"


def test_e17_ninth_inbox_file(dev):
    for index in range(8):
        dev.stage(b"x", name=f"{index:064x}.elf")
    data = reference()
    dev.stage(data)
    response = dev.admit(data)
    assert response.status_code == 409 and response.json()["code"] == "DX_INBOX_FULL"


def test_e18_tampered_store_copy_blocks_preflight(dev):
    data = reference()
    dev.stage(data)
    record = dev.admit(data).json()
    project = dev.client.post("/api/v1/dx/projects", json={"name": "e18 (DX) w-0000000000000000",
                                                           "irqConnected": True}).json()
    session = {"kind": "run", "irqConnected": True, "virtualDurationNs": 110000000, "wallTimeoutSeconds": 30}
    updated = dev.client.put(f"/api/v1/dx/projects/{project['projectId']}/inputs",
                             json={"firmwareAdmissionId": record["admissionId"], "session": session},
                             headers={"If-Match": f'"{project["revision"]}"'})
    assert updated.status_code == 200, updated.text
    ready = dev.client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                            json={"revision": updated.json()["revision"], "providerId": PROVIDER_ID}).json()
    assert ready["status"] == "ready", ready["diagnostics"]
    stored = dev.data / "dx/firmware" / H(data)[7:] / "firmware.elf"
    stored.chmod(0o600)
    tampered = bytearray(stored.read_bytes())
    tampered[200] ^= 1
    stored.write_bytes(bytes(tampered))
    blocked = dev.client.post(f"/api/v1/projects/{project['projectId']}/preflights",
                              json={"revision": updated.json()["revision"], "providerId": PROVIDER_ID}).json()
    assert blocked["status"] == "blocked"
    assert "RTL_DEV_FIRMWARE_UNKNOWN" in [d["code"] for d in blocked["diagnostics"] if d.get("severity") == "error"]
    current = dev.client.get(f"/api/v1/dx/firmware-admissions/{record['admissionId']}").json()
    assert current["current"] == {"integrity": "invalid"}


def test_e19_request_with_a_path_field(dev):
    data = reference()
    dev.stage(data)
    response = dev.admit(data, extra={"path": "/tmp/firmware.elf"})
    assert response.status_code == 422 and response.json()["code"] == "REQUEST_INVALID"


def test_e20_lma_vma_data_probe_is_admitted(dev, samples):
    data = samples["probe"]
    dev.stage(data)
    response = dev.admit(data)
    assert response.status_code == 201, response.text
    loads = response.json()["elf"]["loads"]
    assert any(load["paddr"] != load["vaddr"] for load in loads)


def test_e21_missing_inbox_file(dev):
    unsafe(dev.admit(reference()), "MISSING")


def test_e22_inbox_file_of_another_owner(dev, monkeypatch):
    data = reference()
    dev.stage(data)
    other = os.geteuid() + 1
    monkeypatch.setattr(firmware.os, "geteuid", lambda: other)
    unsafe(dev.admit(data), "OWNER")


def test_e23_hard_linked_inbox_file(dev, tmp_path):
    data = reference()
    path = dev.stage(data)
    os.link(path, dev.data / "dx" / "second-link")
    unsafe(dev.admit(data), "LINK_COUNT")


def test_e24_declared_size_one_less(dev):
    data = reference()
    dev.stage(data)
    unsafe(dev.admit(data, size=len(data) - 1), "SIZE")
