"""Strict operator policy `xverse.dx-policy/1.0` (contracts/dev-policy.schema.json).

Also holds the DX package's shared strict-JSON + schema helpers (byte-copied contract schemas under
`SDX/schemas/`, `jsonschema.Draft202012Validator` without a format checker).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import stat

from jsonschema import Draft202012Validator

from xverse_studio.providers.renode_verilator.installation import InstallationError, strict_json

SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schemas"
MAX_POLICY_BYTES = 65536
MAX_BWRAP_BYTES = 64 * 1024 * 1024


def sha256(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def object_digest(value) -> str:
    return sha256(canonical(value))


@lru_cache(maxsize=None)
def schema(name: str) -> dict:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def validator(name: str, pointer: str | None = None) -> Draft202012Validator:
    document = schema(name)
    if pointer is None:
        return Draft202012Validator(document)
    # A $defs member validated with its document's $defs in scope.
    return Draft202012Validator({"$schema": document["$schema"], "$defs": document["$defs"],
                                 "$ref": "#/$defs/" + pointer})


def is_valid(value, name: str, pointer: str | None = None) -> bool:
    return validator(name, pointer).is_valid(value)


def parse_strict(data: bytes, limit: int, code: str):
    """Strict UTF-8 JSON: no duplicate keys, NaN/Infinity, non-integer numbers or BOM."""
    try:
        return strict_json(data, limit, "DX_JSON")
    except InstallationError as error:
        raise InstallationError(code, error.reason) from None


def read_regular(path: Path, limit: int, code: str, reason: str) -> bytes:
    """Bounded read of a regular file without following a final symlink."""
    try:
        descriptor = os.open(os.fspath(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError:
        raise InstallationError(code, reason + "_UNREADABLE") from None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise InstallationError(code, reason + "_NOT_REGULAR")
        if info.st_size > limit:
            raise InstallationError(code, reason + "_LIMIT")
        chunks, size = [], 0
        while True:
            chunk = os.read(descriptor, min(1024 * 1024, limit + 1 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                raise InstallationError(code, reason + "_LIMIT")
            chunks.append(chunk)
        return b"".join(chunks)
    except OSError:
        raise InstallationError(code, reason + "_UNREADABLE") from None
    finally:
        os.close(descriptor)


@dataclass(frozen=True)
class DevPolicy:
    """A loaded, schema-valid policy; `digest` = H(file bytes) (policyDigest)."""

    value: dict
    digest: str

    @property
    def policy_id(self) -> str:
        return self.value["policyId"]

    @property
    def allowed_hdks(self) -> list[dict]:
        return self.value["allowedHdks"]

    @property
    def firmware(self) -> dict:
        return self.value["firmware"]

    @property
    def run(self) -> dict:
        return self.value["run"]

    @property
    def debug(self) -> dict:
        return self.value["debug"]

    @property
    def bwrap_path(self) -> str:
        return self.value["sandbox"]["bwrapPath"]

    @property
    def bwrap_sha256(self) -> str:
        return self.value["sandbox"]["bwrapSha256"]

    @property
    def runtime_roots_keep(self) -> int:
        return self.value["runtimeRoots"]["keep"]

    def allows(self, hdk_id: str, version: str, manifest_digest: str) -> bool:
        return {"hdkId": hdk_id, "version": version, "manifestDigest": manifest_digest} in self.allowed_hdks

    def status(self) -> dict:
        """The `policy` object of GET /api/v1/dx/status."""
        return {"policyId": self.policy_id, "runEnabled": self.run["enabled"], "debugEnabled": self.debug["enabled"],
                "maxVirtualDurationNs": self.run["maxVirtualDurationNs"],
                "maxWallTimeoutSeconds": self.run["maxWallTimeoutSeconds"],
                "maxLeaseSeconds": self.debug["maxLeaseSeconds"],
                "maxAttachTimeoutSeconds": self.debug["maxAttachTimeoutSeconds"],
                "maxElfBytes": self.firmware["maxElfBytes"],
                "allowMmioDebuggerReads": self.debug["allowMmioDebuggerReads"],
                "runtimeRootsKeep": self.runtime_roots_keep, "bwrapPath": self.bwrap_path}


def load_policy(path, euid: int) -> DevPolicy:
    """Read once at launcher start; refusals `DX_POLICY_INVALID` / `DX_POLICY_PRINCIPAL_MISMATCH`."""
    data = read_regular(Path(path), MAX_POLICY_BYTES, "DX_POLICY_INVALID", "POLICY")
    value = parse_strict(data, MAX_POLICY_BYTES, "DX_POLICY_INVALID")
    if not is_valid(value, "dev-policy.schema.json"):
        raise InstallationError("DX_POLICY_INVALID", "POLICY_SCHEMA")
    if value["principalUid"] != euid:
        raise InstallationError("DX_POLICY_PRINCIPAL_MISMATCH", "POLICY_PRINCIPAL")
    return DevPolicy(value, sha256(data))


def sandbox_status(policy: DevPolicy) -> str:
    """`valid`, `missing` (not a regular executable file) or `changed` (digest differs)."""
    path = policy.bwrap_path
    try:
        info = os.stat(path, follow_symlinks=False)
    except OSError:
        return "missing"
    if not stat.S_ISREG(info.st_mode) or not os.access(path, os.X_OK):
        return "missing"
    try:
        data = read_regular(Path(path), MAX_BWRAP_BYTES, "DX_SANDBOX_MISSING", "SANDBOX")
    except InstallationError:
        return "missing"
    return "valid" if sha256(data) == policy.bwrap_sha256 else "changed"


def check_sandbox(policy: DevPolicy) -> None:
    status = sandbox_status(policy)
    if status == "missing":
        raise InstallationError("DX_SANDBOX_MISSING", "BWRAP_MISSING")
    if status == "changed":
        raise InstallationError("DX_SANDBOX_CHANGED", "BWRAP_DIGEST")
