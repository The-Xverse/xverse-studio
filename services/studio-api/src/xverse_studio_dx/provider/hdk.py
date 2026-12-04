"""Virtual HDK enrollment (contracts/hdk.md section 7) and the dev installation identity.

Dev installation identity v2: the digest binds the dev implementation, the trusted HDK identity, the
measured Renode runtime and the reviewed platform-description digests. Policy bytes, trust-record
bytes, host paths, the runtime-root name and the launcher instance are deliberately excluded (PH-04:
policy limits and trust `operatorNote` edits leave it unchanged); their digests are frozen per run
instead (`policyDigest`, `hdkTrustBytesDigest`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import os
from pathlib import Path
import secrets
import stat

from xverse_studio.providers.renode_verilator.installation import (
    PACKAGE_ROLES,
    RENODE_ARCHIVE_SHA256,
    InstallationError,
    check_apphost,
    check_model,
    directory,
    host_path,
    implementation_files,
    installed_platform_revision,
    package_root,
    read_file,
    read_member,
    runtime_closure,
)

from xverse_studio_dx import reference_contract
from .dev_xdl import HdkIdentity
from .policy import DevPolicy, canonical, is_valid, object_digest, parse_strict, read_regular, sha256

PROVIDER_ID = "renode.verilator.dev"
PROVIDER_VERSION = "0.1.0"
MAX_TRUST_BYTES = 1024 * 1024
MAX_MANIFEST_BYTES = 65536
MAX_HDK_BYTES = 25165824
ROSTER = {
    "docs/LICENSE-NOTICES.md": ("license-notices", 65536),
    "docs/README.md": ("readme", 65536),
    "include/xverse_ref_ip.h": ("c-header", 65536),
    "model/libVtop.so": ("native-model", 16777216),
    "platform/platform-no-irq.repl": ("platform-description-no-irq", 65536),
    "platform/platform.repl": ("platform-description", 65536),
    "provenance/build-receipt.json": ("build-provenance", 1048576),
    "provenance/reference-provenance.json": ("source-provenance", 65536),
}
DIRECTORIES = ("docs", "include", "model", "platform", "provenance")
MANIFEST = "hdk-manifest.json"
DEV_IMPLEMENTATION_ROLES = (("xverse_studio_dx", "studio-dx/"), *PACKAGE_ROLES)


def refuse(code, reason):
    raise InstallationError(code, reason)


@lru_cache(maxsize=1)
def implementation_digest() -> str:
    """H(C(preimage)) over the installed DX, Studio and pinned platform sources plus PLATFORM_REVISION."""
    roots = [(package_root(module), prefix) for module, prefix in DEV_IMPLEMENTATION_ROLES]
    preimage = {"schemaVersion": "xverse.rtl-dev-provider-implementation/1.0", "providerId": PROVIDER_ID,
                "providerVersion": PROVIDER_VERSION, "platformRevision": installed_platform_revision(),
                "files": implementation_files(roots)}
    return object_digest(preimage)


def _within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _read_trust(hdk_root: Path, trust_path: Path) -> tuple[bytes, dict]:
    data = read_regular(trust_path, MAX_TRUST_BYTES, "DX_HDK_TRUST_INVALID", "TRUST")
    value = parse_strict(data, MAX_TRUST_BYTES, "DX_HDK_TRUST_INVALID")
    if not is_valid(value, "hdk-trust.schema.json"):
        refuse("DX_HDK_TRUST_INVALID", "TRUST_SCHEMA")
    if _within(Path(os.path.realpath(trust_path)), Path(os.path.realpath(hdk_root))):
        refuse("DX_HDK_TRUST_INSIDE_HDK", "TRUST_INSIDE_HDK")
    return data, value


def _layout(root_fd) -> dict[str, int]:
    """Exact nine-file layout; returns {relative path: size}."""
    sizes = {}

    def entries(fd):
        try:
            return sorted(os.listdir(fd))
        except OSError:
            refuse("DX_HDK_LAYOUT", "LISTING")

    top = entries(root_fd)
    if top != sorted([MANIFEST, *DIRECTORIES]):
        refuse("DX_HDK_LAYOUT", "TOP_LEVEL")
    info = os.stat(MANIFEST, dir_fd=root_fd, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode):
        refuse("DX_HDK_LAYOUT", "MANIFEST_NOT_REGULAR")
    if info.st_size > MAX_MANIFEST_BYTES:
        refuse("DX_HDK_LIMIT", "MANIFEST_LIMIT")
    sizes[MANIFEST] = info.st_size
    for name in DIRECTORIES:
        info = os.stat(name, dir_fd=root_fd, follow_symlinks=False)
        if not stat.S_ISDIR(info.st_mode):
            refuse("DX_HDK_LAYOUT", "DIRECTORY_NOT_REAL")
        try:
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=root_fd)
        except OSError:
            refuse("DX_HDK_LAYOUT", "DIRECTORY_UNSAFE")
        try:
            expected = sorted(path.split("/", 1)[1] for path in ROSTER if path.startswith(name + "/"))
            if entries(child) != expected:
                refuse("DX_HDK_LAYOUT", "ENTRIES")
            for member in expected:
                info = os.stat(member, dir_fd=child, follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode):
                    refuse("DX_HDK_LAYOUT", "MEMBER_NOT_REGULAR")
                path = name + "/" + member
                if info.st_size > ROSTER[path][1]:
                    refuse("DX_HDK_LIMIT", "MEMBER_LIMIT")
                sizes[path] = info.st_size
        finally:
            os.close(child)
    if sum(sizes.values()) > MAX_HDK_BYTES:
        refuse("DX_HDK_LIMIT", "TOTAL_LIMIT")
    return sizes


def _read_hdk(hdk_root: Path) -> dict[str, bytes]:
    """Layout, role caps and all nine files through no-follow descriptors."""
    try:
        with directory(hdk_root, "HDK_ROOT_UNSAFE") as root_fd:
            _layout(root_fd)
            contents = {}
            for path in (MANIFEST, *ROSTER):
                parent, _, name = path.rpartition("/")
                limit = MAX_MANIFEST_BYTES if path == MANIFEST else ROSTER[path][1]
                if parent:
                    child = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                                    dir_fd=root_fd)
                    try:
                        data, _, _ = read_member(child, name, limit, "HDK_MEMBER")
                    finally:
                        os.close(child)
                else:
                    data, _, _ = read_member(root_fd, name, limit, "HDK_MEMBER")
                contents[path] = data
            return contents
    except InstallationError as error:
        if error.code.startswith("DX_"):
            raise
        refuse("DX_HDK_LIMIT" if error.code == "RTL_LIMIT_EXCEEDED" else "DX_HDK_LAYOUT", error.reason)
    except OSError:
        refuse("DX_HDK_LAYOUT", "HDK_TREE_UNSAFE")


def expected_model_abi(model: bytes) -> dict:
    return {"os": "Linux", "architecture": "x86_64", "elfClass": 64, "elfMachine": 62, "elfType": 3,
            "interpreter": None, "needed": sorted(set(check_model(model)["needed"])), "searchPaths": []}


@dataclass
class HdkEnrollment:
    """A verified HDK + runtime; the staged copy is what sessions consume."""

    identity: HdkIdentity
    manifest: dict
    staged_directory: Path
    installation_digest: str
    implementation_digest: str
    trust_bytes_digest: str
    runtime: dict
    renode_root: Path
    apphost_path: Path
    _closure_files: tuple = field(repr=False, default=())
    _closure_stats: dict = field(repr=False, default_factory=dict)

    def installation_record(self, *, runtime_root_name=None, launcher_instance_id=None, policy_digest=None) -> dict:
        return {"schemaVersion": "xverse.rtl-dev-installation-record/1.0", "providerId": PROVIDER_ID,
                "installationDigest": self.installation_digest, "implementationDigest": self.implementation_digest,
                "hdkManifestDigest": self.identity.manifest_digest, "hdkId": self.identity.hdk_id,
                "hdkVersion": self.identity.version, "runtimeRootName": runtime_root_name,
                "launcherInstanceId": launcher_instance_id, "policyDigest": policy_digest,
                "hdkTrustBytesDigest": self.trust_bytes_digest}

    def staged_file(self, relative: str) -> Path:
        return self.staged_directory / relative

    def verify_current(self) -> str:
        """Re-hash the staged HDK; re-check the Renode closure by stat, re-hashing only changed files."""
        try:
            with directory(self.staged_directory, "STAGED_HDK_UNSAFE") as root_fd:
                for entry in self.manifest["files"]:
                    parent, _, name = entry["path"].rpartition("/")
                    child = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                                    dir_fd=root_fd)
                    try:
                        _, size, value = read_member(child, name, ROSTER[entry["path"]][1], "STAGED_HDK",
                                                     keep=False, lone=False)
                    finally:
                        os.close(child)
                    if (size, value) != (entry["sizeBytes"], entry["sha256"]):
                        refuse("RTL_DEV_INSTALLATION_CHANGED", "STAGED_HDK_CHANGED")
            for item in self._closure_files:
                path = self.renode_root / item["path"]
                try:
                    info = os.stat(path, follow_symlinks=False)
                except OSError:
                    refuse("RTL_DEV_INSTALLATION_CHANGED", "RUNTIME_CHANGED")
                signature = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
                if signature != self._closure_stats.get(item["path"]):
                    _, size, value = read_file(path, 256 * 1024 * 1024, "RUNTIME_FILE", keep=False)
                    if (size, value) != (item["sizeBytes"], item["sha256"]):
                        refuse("RTL_DEV_INSTALLATION_CHANGED", "RUNTIME_CHANGED")
        except InstallationError as error:
            if error.code == "RTL_DEV_INSTALLATION_CHANGED":
                raise
            refuse("RTL_DEV_INSTALLATION_CHANGED", error.reason)
        except OSError:
            refuse("RTL_DEV_INSTALLATION_CHANGED", "STAGED_HDK_UNSAFE")
        return self.installation_digest


def _stage(data_root: Path, manifest_hex: str, contents: dict[str, bytes], manifest: dict) -> Path:
    base = data_root / "provider-installations" / PROVIDER_ID
    try:
        base.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = base / manifest_hex
        if target.exists() or target.is_symlink():
            if target.is_symlink() or not target.is_dir():
                refuse("DX_HDK_FILE_MISMATCH", "STAGED_UNSAFE")
            for path in (MANIFEST, *ROSTER):
                limit = MAX_MANIFEST_BYTES if path == MANIFEST else ROSTER[path][1]
                _, _, value = read_file(target / path, limit, "STAGED_HDK", keep=False, lone=False)
                if value != sha256(contents[path]):
                    refuse("DX_HDK_FILE_MISMATCH", "STAGED_CHANGED")
            return target
        temporary = base / (manifest_hex + ".tmp-" + secrets.token_hex(8))
        temporary.mkdir(mode=0o700)
        for name in DIRECTORIES:
            (temporary / name).mkdir(mode=0o700)
        for path, data in contents.items():
            descriptor = os.open(temporary / path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                                 0o400)
            try:
                view = memoryview(data)
                while view:
                    written = os.write(descriptor, view)
                    view = view[written:]
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        os.rename(temporary, target)
        return target
    except InstallationError:
        raise
    except OSError:
        refuse("DX_HDK_LAYOUT", "STAGING_FAILED")


def _private_directory(path: Path, code: str) -> None:
    try:
        path.mkdir(mode=0o700, exist_ok=True)
        info = os.stat(path, follow_symlinks=False)
    except OSError:
        refuse(code, "DIRECTORY_UNAVAILABLE")
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        refuse(code, "DIRECTORY_UNSAFE")


def ensure_dx_directories(data_root: Path) -> None:
    """Check 12: `dx/`, `dx/inbox/`, `dx/firmware/` real, owned by euid, mode 0700."""
    for relative in ("dx", "dx/inbox", "dx/firmware"):
        _private_directory(data_root / relative, "DX_INBOX_UNSAFE")


def enroll_hdk(data_root, hdk_root, hdk_trust, policy: DevPolicy, renode_root) -> HdkEnrollment:
    """hdk.md section 7 checks 1-12, first failure wins; raises `InstallationError(DX_*/RTL_DEV_*)`."""
    data_root = Path(data_root)
    try:
        hdk_root = host_path(hdk_root, "HDK_ROOT_PATH")
        renode = host_path(renode_root, "RENODE_ROOT_PATH")
    except InstallationError:
        refuse("DX_HDK_LAYOUT", "HOST_PATH_UNSAFE")
    trust_bytes, trust = _read_trust(hdk_root, Path(hdk_trust))                              # 1
    contents = _read_hdk(hdk_root)                                                            # 2
    manifest_bytes = contents[MANIFEST]
    manifest = parse_strict(manifest_bytes, MAX_MANIFEST_BYTES, "DX_HDK_MANIFEST_INVALID")    # 3
    if not is_valid(manifest, "hdk-manifest.schema.json"):
        refuse("DX_HDK_MANIFEST_INVALID", "MANIFEST_SCHEMA")
    if manifest_bytes != canonical(manifest):
        refuse("DX_HDK_MANIFEST_NONCANONICAL", "MANIFEST_NOT_CANONICAL")
    manifest_digest = sha256(manifest_bytes)
    entries = [entry for entry in trust["hdks"] if entry["manifestDigest"] == manifest_digest]  # 4
    if len(entries) != 1 or (entries[0]["hdkId"], entries[0]["version"]) != (manifest["hdkId"], manifest["version"]):
        refuse("DX_HDK_UNTRUSTED", "TRUST_ENTRY")
    [entry] = entries
    for item in manifest["files"]:                                                            # 5
        data = contents[item["path"]]
        if (ROSTER[item["path"]][0] != item["role"] or len(data) != item["sizeBytes"]
                or sha256(data) != item["sha256"]):
            refuse("DX_HDK_FILE_MISMATCH", "ROSTER_DIGEST")
    model = contents["model/libVtop.so"]
    model_digest = sha256(model)
    if model_digest != entry["modelSha256"]:
        refuse("DX_HDK_MODEL_MISMATCH", "MODEL_DIGEST")
    try:                                                                                      # 6
        abi = expected_model_abi(model)
    except InstallationError:
        refuse("DX_HDK_ABI_MISMATCH", "MODEL_ABI")
    if manifest["modelAbi"] != abi:
        refuse("DX_HDK_ABI_MISMATCH", "MODEL_ABI")
    runtime = entry["runtime"]                                                                # 7
    try:
        closure = runtime_closure(renode)
        [apphost] = [item for item in closure["files"] if item["path"] == "renode"]
        apphost_bytes, _, _ = read_file(renode / "renode", 256 * 1024 * 1024, "APPHOST")
        check_apphost(apphost_bytes)
    except (InstallationError, ValueError):
        refuse("DX_HDK_RUNTIME_MISMATCH", "RUNTIME_UNREADABLE")
    if (object_digest(closure) != runtime["closureDigest"] or apphost["sha256"] != runtime["apphostSha256"]
            or runtime["archiveSha256"] != RENODE_ARCHIVE_SHA256 or manifest["runtimeIdentity"] != runtime):
        refuse("DX_HDK_RUNTIME_MISMATCH", "RUNTIME_DIGEST")
    platforms = {name: sha256(contents["platform/" + name]) for name in reference_contract.PLATFORM_DIGESTS}
    if platforms != reference_contract.PLATFORM_DIGESTS:                                      # 8
        refuse("DX_HDK_PLATFORM_UNREVIEWED", "PLATFORM_DIGEST")
    receipt_bytes = contents["provenance/build-receipt.json"]                                 # 9
    try:
        receipt = parse_strict(receipt_bytes, ROSTER["provenance/build-receipt.json"][1], "DX_HDK_PROVENANCE_MISMATCH")
        receipt_model = receipt["artifacts"]["model"]["sha256"]
        receipt_platforms = {name: receipt["templates"][name]["sha256"] for name in platforms}
    except (InstallationError, KeyError, TypeError):
        refuse("DX_HDK_PROVENANCE_MISMATCH", "RECEIPT_UNREADABLE")
    if (sha256(receipt_bytes) != manifest["derivedFrom"]["buildReceiptDigest"] or receipt_model != model_digest
            or receipt_platforms != platforms):
        refuse("DX_HDK_PROVENANCE_MISMATCH", "RECEIPT_BINDING")
    if not policy.allows(manifest["hdkId"], manifest["version"], manifest_digest):            # 10
        refuse("DX_HDK_NOT_ALLOWED", "POLICY_ALLOWED_HDKS")
    staged = _stage(data_root, manifest_digest.removeprefix("sha256:"), contents, manifest)   # 11
    ensure_dx_directories(data_root)                                                          # 12
    implementation = implementation_digest()
    identity = HdkIdentity(manifest["hdkId"], manifest["version"], manifest_digest, model_digest)
    preimage = {"schemaVersion": "xverse.rtl-dev-installation/2.0", "providerId": PROVIDER_ID,
                "contractRef": reference_contract.CONTRACT_REF, "implementationDigest": implementation,
                "hdk": {"hdkId": identity.hdk_id, "version": identity.version,
                        "manifestDigest": manifest_digest, "modelSha256": model_digest},
                "runtime": dict(runtime), "platformDigests": dict(reference_contract.PLATFORM_DIGESTS)}
    stats = {}
    for item in closure["files"]:
        info = os.stat(renode / item["path"], follow_symlinks=False)
        stats[item["path"]] = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    return HdkEnrollment(identity, manifest, staged, object_digest(preimage), implementation, sha256(trust_bytes),
                         dict(runtime), renode, renode / "renode", tuple(closure["files"]), stats)
