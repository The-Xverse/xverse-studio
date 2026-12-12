"""Trusted host enrollment of the installed AEB E/E digital twin (Linux).

Only the native launcher calls enrollment. XDL, imports and browser requests cannot choose host
paths, containers, executables or command arguments. Enrollment is read-only: it never creates,
builds, starts or stops anything. The twin's ECU containers must already exist (created by the
twin's own installer) and be stopped; they are pinned by identity and configuration digest, and
every host file they or the native components read is pinned by content digest.
"""
from pathlib import Path
import json
import os
import platform
import shutil
import socket
import stat

from xverse_studio.storage.core import digest
from .installation import InstallationError, command, container_fact, container_file_digest, file_digest, inspect

# Role -> container name, in start order (the backbone hub first: every ECU joins its PID namespace).
CONTAINERS = {"backbone": "aebtwin-hub", "vc-hpc": "aebtwin-vc-hpc", "front-zone": "aebtwin-front-zone",
              "chassis-zone": "aebtwin-chassis-zone", "adas-hpc": "aebtwin-adas-hpc",
              "radar": "aebtwin-radar", "brake-esc": "aebtwin-brake-esc"}
TWIN_LABEL = ("io.xverse.twin", "aeb-ee-twin")
TWIN = "ee_twin"
TWIN_FILES = ["build/plan/binding-table.json", "build/vc_hpc/vc_hpc", "build/zephyr/front_zone/zephyr.exe",
              "build/zephyr/chassis_zone/zephyr.exe", "runtime/xcom/xcom_vehicle_vnet.py",
              "runtime/xcom/libxverse_xcom_vehicle_capi.so", "network/front_can.dbc", "network/chassis_can.dbc"]
TWIN_DIRECTORIES = ("housing", "common", "models")
SCORE = "vecu/s-core/cc_s-core"
SCORE_HOST_FILES = ["deployment/xverse/docker_setup/entrypoint.sh", "deployment/xverse/twin/vsomeip-twin.json",
                    "tests/integration/run_gateway.sh", "score/cruise_control/config/mw_com_config.json",
                    "score/aeb/config/logging.json"]
SCORE_CONTAINER_FILES = ["/home/source/bazel-bin/tests/integration/twin_someip_config.bin",
                         "/home/source/bazel-bin/tests/integration/gatewayd/gatewayd.exe",
                         "/home/source/bazel-bin/tests/integration/someipd/someipd.exe",
                         "/home/source/bazel-bin/score/aeb/aeb_main",
                         "/home/source/bazel-bin/score/aeb/aeb_mw_com_config.json"]
COMPONENT_FILES = ["vecu/vcu_zenoh/src/main.py", "bridges/carla/examples/virtual_vehicle.py",
                   "bridges/carla/examples/signals_config.json"]
PLANT_SOCKET_DIR = Path("/tmp/aebtwin-physics")
PORTS = (2000, 2001, 2002, 7447)
# Host configuration the twin's installer gives its containers (SR-005). Anything wider is refused.
ALLOWED_CAPABILITIES = {"NET_ADMIN", "CAP_NET_ADMIN"}
ALLOWED_DEVICES = {"/dev/net/tun"}
UNCONFINED_ROLES = {"adas-hpc"}  # S-CORE's middleware needs seccomp=unconfined; declared in the user guide


def host_configuration_allowed(role, row, hub_id, root):
    """True when a twin container's host configuration stays within what the twin's installer creates."""
    host = row["HostConfig"]
    binds = {Path(root) / TWIN: False, Path(root) / SCORE: False, PLANT_SOCKET_DIR: True}  # source -> writable
    if host.get("Privileged") or host.get("NetworkMode") != "none" or host.get("UsernsMode") or host.get("IpcMode") not in ("", "private"):
        return False
    if not set(host.get("CapAdd") or ()) <= ALLOWED_CAPABILITIES or host.get("CapDrop"):
        return False
    if host.get("PidMode", "") != ("" if role == "backbone" else "container:" + hub_id):
        return False
    if set(host.get("SecurityOpt") or ()) - ({"seccomp=unconfined"} if role in UNCONFINED_ROLES else set()):
        return False
    if any(d.get("PathOnHost") not in ALLOWED_DEVICES for d in host.get("Devices") or ()):
        return False
    for mount in row.get("Mounts") or ():
        if mount.get("Type") == "volume":
            continue  # Docker-managed storage: no host path is chosen by the container's creator
        if mount.get("Type") != "bind" or Path(mount.get("Source", "")) not in binds:
            return False
        if mount.get("RW") and not binds[Path(mount["Source"])]:
            return False
    return True


def enroll(root):
    """Read-only enrollment; never creates, downloads, starts or stops twin assets."""
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise InstallationError("AUTOVERSE_LINUX_PROVIDER_REQUIRED")
    root = Path(root).resolve(strict=True)
    twin = root / TWIN
    carla = root.parent / "carla-simulator"
    paths = {str(twin / relative) for relative in TWIN_FILES}
    for directory in TWIN_DIRECTORIES:
        paths.update(str(p) for p in (twin / directory).rglob("*") if p.is_file() and p.suffix in (".sh", ".py"))
    paths.update(str(root / SCORE / relative) for relative in SCORE_HOST_FILES)
    paths.update(str(root / relative) for relative in COMPONENT_FILES)
    for directory in (root / "vecu/vcu_zenoh/src", root / "bridges/carla/examples"):
        paths.update(str(p.absolute()) for p in directory.rglob("*") if p.is_file() and p.suffix in (".py", ".json", ".json5"))
    paths.update(str(carla / name) for name in ("CarlaUE4.sh", "CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping"))
    if len(paths) > 512:
        raise InstallationError("AUTOVERSE_INSTALLATION_LIMIT")
    executables = {name: shutil.which(name) for name in ("docker", "zenohd")}
    if not all(executables.values()) or not Path("/usr/bin/python3").is_file():
        raise InstallationError("AUTOVERSE_DEPENDENCY_MISSING")
    sdk = json.loads(command(["/usr/bin/python3", "-E", "-c", "import json,sys,importlib,importlib.metadata as m; names=['carla','zenoh','numpy','psutil']; print(json.dumps({'python':sys.version,'packages':{n:m.version('eclipse-zenoh' if n=='zenoh' else n) for n in names},'moduleFiles':{n:importlib.import_module(n).__file__ for n in names}}))"], timeout=30))
    for name in sdk["moduleFiles"].values():
        paths.add(name)
        paths.update(str(p) for p in Path(name).parent.glob("**/*.so"))
    if len(paths) > 768:
        raise InstallationError("AUTOVERSE_INSTALLATION_LIMIT")
    paths.update(executables.values())
    paths.add("/usr/bin/python3")
    try:
        pins = {name: file_digest(Path(name)) for name in sorted(paths)}
    except OSError:
        raise InstallationError("AUTOVERSE_ARTIFACT_MISSING") from None
    containers = {}
    for role, name in CONTAINERS.items():
        row = inspect(executables["docker"], name)
        if row["State"]["Running"] or row["HostConfig"]["RestartPolicy"]["Name"] not in ("no", ""):
            raise InstallationError("AUTOVERSE_CONTAINER_BUSY_OR_RESTARTING")
        if (row["Config"].get("Labels") or {}).get(TWIN_LABEL[0]) != TWIN_LABEL[1] or not host_configuration_allowed(
                role, row, containers["backbone"]["id"] if role != "backbone" else "", root):
            raise InstallationError("AUTOVERSE_TWIN_CONTAINER_UNRECOGNIZED")
        containers[role] = container_fact(row)
    artifact_pins = {name: container_file_digest(executables["docker"], containers["adas-hpc"]["id"], name)
                     for name in SCORE_CONTAINER_FILES}
    receipt = {"kind": "autoverse-ee-twin", "sdk": sdk["packages"], "componentPythonVersion": sdk["python"],
               "containerFiles": artifact_pins, "version": "1.0", "root": str(root), "twinRoot": str(twin),
               "carlaRoot": str(carla), "python": "/usr/bin/python3", **executables, "containers": containers,
               "files": pins, "plantSocketDir": str(PLANT_SOCKET_DIR),
               "home": str(Path.home()), "user": os.environ.get("USER", str(os.getuid())),
               "display": os.environ.get("DISPLAY"), "xauthority": os.environ.get("XAUTHORITY"),
               "runtimeDir": os.environ.get("XDG_RUNTIME_DIR")}
    if not receipt["display"]:
        raise InstallationError("AUTOVERSE_DISPLAY_UNAVAILABLE")
    receipt["identityDigest"] = digest({"files": pins, "containers": containers, "containerFiles": artifact_pins})
    verify(receipt)
    return receipt


def plant_socket_free(directory):
    """The plant socket directory must exist and hold no live listener (a stale file is reported)."""
    path = Path(directory)
    if not path.is_dir() or path.is_symlink() or path.stat().st_uid != os.getuid():
        raise InstallationError("AUTOVERSE_TWIN_PLANT_SOCKET_DIR_UNAVAILABLE")
    sock = path / "zenoh.sock"
    try:
        info = sock.lstat()
    except FileNotFoundError:
        return "absent"
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
        # Not an owned socket inode (a directory, file or link): never removed (SR-004).
        raise InstallationError("AUTOVERSE_TWIN_PLANT_SOCKET_BUSY")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        try:
            probe.connect(str(sock))
        except ConnectionRefusedError:
            return "stale"  # Only a refused connection proves there is no listener (SR-004).
        except OSError:
            pass  # Busy (EAGAIN), denied or unknown: a listener may own it.
        raise InstallationError("AUTOVERSE_TWIN_PLANT_SOCKET_BUSY")


def verify(installation):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise InstallationError("AUTOVERSE_LINUX_PROVIDER_REQUIRED")
    for name, expected in installation["files"].items():
        if file_digest(Path(name)) != expected:
            raise InstallationError("AUTOVERSE_INSTALLATION_CHANGED")
    for expected in installation["containers"].values():
        row = inspect(installation["docker"], expected["id"])
        if container_fact(row) != expected:
            raise InstallationError("AUTOVERSE_CONTAINER_CHANGED")
        if row["State"]["Running"]:
            raise InstallationError("AUTOVERSE_CONTAINER_BUSY")
    for name, expected in installation["containerFiles"].items():
        if container_file_digest(installation["docker"], installation["containers"]["adas-hpc"]["id"], name) != expected:
            raise InstallationError("AUTOVERSE_ARTIFACT_CHANGED")
    plant_socket_free(installation["plantSocketDir"])
    for port in PORTS:
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                raise InstallationError("AUTOVERSE_PORT_BUSY_" + str(port)) from None
    return True
