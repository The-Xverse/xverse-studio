"""Developer-lane provider `renode.verilator.dev` (platform 025, contracts/hdk.md section 7).

Only the DX launcher enrolls it, from four operator-selected options. Any refusal yields
`UnavailableProvider("renode.verilator.dev", code)`; the formal lane is unaffected.
"""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import stat
import sys

PROVIDER_ID = "renode.verilator.dev"
MAX_ROOT_ATTEMPTS = 3


def socket_base(environ=None, euid=None) -> Path:
    """`$XDG_RUNTIME_DIR` (absolute, real, owned, 0700) else `/tmp/xverse-dx-<euid>` (debug-session.md 5)."""
    from xverse_studio.providers.renode_verilator.installation import InstallationError

    environ = os.environ if environ is None else environ
    euid = os.geteuid() if euid is None else euid

    def private(path: Path) -> bool:
        try:
            info = os.stat(path, follow_symlinks=False)
        except OSError:
            return False
        return stat.S_ISDIR(info.st_mode) and info.st_uid == euid and stat.S_IMODE(info.st_mode) == 0o700

    runtime = environ.get("XDG_RUNTIME_DIR")
    if runtime and os.path.isabs(runtime) and private(Path(runtime)):
        return Path(runtime)
    fallback = Path(f"/tmp/xverse-dx-{euid}")
    try:
        os.mkdir(fallback, 0o700)
    except FileExistsError:
        pass
    except OSError:
        raise InstallationError("RTL_DEV_RUNTIME_DIR_UNAVAILABLE", "SOCKET_BASE_UNAVAILABLE") from None
    if not private(fallback):
        raise InstallationError("RTL_DEV_RUNTIME_DIR_UNAVAILABLE", "SOCKET_BASE_UNSAFE")
    return fallback


def install_from_launcher(data_root, *, renode_root, hdk_root, hdk_trust, policy_path, launcher_instance_id,
                          report=None):
    """(a) policy, (b) HDK enrollment, (c) socket base, (d) per-launch runtime root; first failure wins.

    Returns the installed binding (with its final `launcher_instance_id`, regenerated on a root-name
    collision) or an `UnavailableProvider` carrying the refusal code.
    """
    from xverse_studio.providers.descriptors import UnavailableProvider
    from xverse_studio.providers.renode_verilator.installation import InstallationError

    from .adapter import RenodeVerilatorDevProvider
    from .hdk import enroll_hdk
    from .policy import check_sandbox, load_policy, sandbox_status
    from .roots import RootNameCollision, create_runtime_root

    report = report or (lambda message: print(message, file=sys.stderr))
    data_root = Path(data_root).absolute()
    try:
        policy = load_policy(policy_path, os.geteuid())
        check_sandbox(policy)
        enrollment = enroll_hdk(data_root, hdk_root, hdk_trust, policy, renode_root)
        base = socket_base()
        from .sandbox import reap_stale_socket_directories

        stale = reap_stale_socket_directories(base)
        if stale:
            report(f"DX: removed {len(stale)} stale session socket director{'y' if len(stale) == 1 else 'ies'} "
                   "whose owner had gone")
        identity = {"installationDigest": enrollment.installation_digest,
                    "implementationDigest": enrollment.implementation_digest,
                    "hdkManifestDigest": enrollment.identity.manifest_digest}
        root = None
        for _attempt in range(MAX_ROOT_ATTEMPTS):
            try:
                root = create_runtime_root(data_root, launcher_instance_id, identity)
                break
            except RootNameCollision:
                launcher_instance_id = secrets.token_hex(16)
        if root is None:
            raise InstallationError("RTL_DEV_RUNTIME_ROOT_UNAVAILABLE", "RUNTIME_ROOT_NAME_COLLISION")
    except InstallationError as error:
        report(f"{PROVIDER_ID} enrollment refused: {error.code} ({error.reason})")
        return UnavailableProvider(PROVIDER_ID, error.code)
    except Exception:
        report(f"{PROVIDER_ID} enrollment failed: RTL_DEV_INSTALLATION_UNAVAILABLE")
        return UnavailableProvider(PROVIDER_ID, "RTL_DEV_INSTALLATION_UNAVAILABLE")
    return RenodeVerilatorDevProvider(enrollment=enrollment, policy=policy, runtime_root=root,
                                      launcher_instance_id=launcher_instance_id, socket_base=base,
                                      sandbox_status=sandbox_status(policy), data_root=data_root)
