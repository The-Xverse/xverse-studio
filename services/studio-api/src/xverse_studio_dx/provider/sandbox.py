"""Owned outer bwrap sandbox, per-workspace socket directory and socket witness (debug-session.md 4-5).

The backend launches exactly one owned child, the outer `bwrap`; bwrap's PID-1 init and Renode live in
private user/PID/network/IPC/UTS namespaces, so killing the outer bwrap makes the kernel tear the whole
sandbox down (D-DX10). The GDB stub listens on `127.0.0.1:3333` inside the private network namespace
only; the host reaches it solely through the 0600 Unix socket the in-process forwarder binds inside a
0700 per-workspace directory below the socket base chosen at enrollment.

Codes: `RTL_DEV_SANDBOX_UNAVAILABLE` (path grammar), `RTL_DEV_RUNTIME_DIR_UNAVAILABLE`,
`RTL_DEV_SOCKET_PATH_TOO_LONG`, `RTL_DEV_SESSION_PATH_BUSY`, `RTL_DEV_SESSION_PATH_UNSAFE`.
"""

from __future__ import annotations

import errno
import fcntl
import os
from pathlib import Path
import re
import socket
import stat
import time

from xverse_studio.providers.renode_verilator.execution import RunFailure

from xverse_studio_dx.cli.workspace import stale_key_directory_shape

SOCKET_DIRECTORY = "xverse-dx"
SOCKET_NAME = "gdb.sock"
LOCK_NAME = "owner.lock"
MAX_SOCKET_PATH_BYTES = 107
WITNESS_INTERVAL_SECONDS = 0.02
RENODE_OPTIONS = ("--disable-xwt", "--plain", "-P", "-1", "--hide-log", "--hide-analyzers")
NAMESPACE_OPTIONS = ("--unshare-user", "--unshare-pid", "--unshare-net", "--unshare-ipc", "--unshare-uts",
                     "--die-with-parent", "--new-session")
_PATH = re.compile(r"^/[A-Za-z0-9_./-]+$")
_KEY = re.compile(r"^w-[0-9a-f]{16}$")


def _fail(code, reason):
    raise RunFailure(code, reason)


def _path(value) -> str:
    text = str(value)
    if _PATH.fullmatch(text) is None or {"", ".", ".."} & set(text[1:].split("/")):
        _fail("RTL_DEV_SANDBOX_UNAVAILABLE", "SANDBOX_PATH_GRAMMAR")
    return text


def build_argv(bwrap: Path, renode: Path, cpu: Path, runtime_dir: Path | None, socket_dir: Path | None) -> tuple:
    """The exact argv of debug-session.md section 4 (index 0 is the bwrap executable)."""
    cpu_text = _path(cpu)
    argv = [_path(bwrap), *NAMESPACE_OPTIONS, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
            "--tmpfs", "/tmp"]
    if runtime_dir is None:
        _fail("RTL_DEV_RUNTIME_DIR_UNAVAILABLE", "SOCKET_BASE_MISSING")
    argv += ["--tmpfs", _path(runtime_dir), "--bind", cpu_text, cpu_text]
    if socket_dir is not None:
        socket_text = _path(socket_dir)
        argv += ["--bind", socket_text, socket_text]
    argv += ["--chdir", cpu_text, "--", _path(renode), *RENODE_OPTIONS, cpu_text + "/run.resc"]
    return tuple(argv)


def _private(info, euid) -> bool:
    return stat.S_ISDIR(info.st_mode) and info.st_uid == euid and stat.S_IMODE(info.st_mode) == 0o700


def runtime_directory_status(path: Path | None = None) -> str:
    """`valid` / `missing` / `unsafe` for a socket base (default: the launcher's XDG_RUNTIME_DIR)."""
    if path is None:
        value = os.environ.get("XDG_RUNTIME_DIR")
        if not value:
            return "missing"
        path = Path(value)
    if not Path(path).is_absolute():
        return "unsafe"
    try:
        info = os.stat(path, follow_symlinks=False)
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unsafe"
    return "valid" if _private(info, os.geteuid()) else "unsafe"


def socket_path(runtime_dir: Path, workspace_key: str) -> Path:
    return Path(runtime_dir) / SOCKET_DIRECTORY / workspace_key / SOCKET_NAME


def socket_path_fits(runtime_dir: Path, workspace_key: str) -> bool:
    return len(os.fsencode(str(socket_path(runtime_dir, workspace_key)))) <= MAX_SOCKET_PATH_BYTES


def inside(path: Path, parent: Path) -> bool:
    """Containment of the resolved paths (review X6-07: a symlinked data root under `/tmp` is hidden too)."""
    try:
        Path(os.path.realpath(path)).relative_to(os.path.realpath(parent))
        return True
    except ValueError:
        return False


def check_run_directory(run_directory: Path, runtime_dir: Path | None) -> None:
    """The sandbox hides `/tmp` and the socket base behind fresh tmpfs mounts; staging must be outside both."""
    for hidden in (Path("/tmp"), runtime_dir):
        if hidden is not None and inside(Path(run_directory), Path(hidden)):
            _fail("RTL_DEV_SANDBOX_UNAVAILABLE", "STAGING_HIDDEN_BY_SANDBOX")


def prepare_socket_directory(runtime_dir: Path, workspace_key: str) -> tuple[Path, int]:
    """Create or reclaim `<R>/xverse-dx/<key>` and lock its `owner.lock` (section 5 checks 1-4)."""
    euid = os.geteuid()
    if not isinstance(workspace_key, str) or _KEY.fullmatch(workspace_key) is None:
        _fail("RTL_DEV_SESSION_PATH_UNSAFE", "WORKSPACE_KEY")
    base = Path(runtime_dir) / SOCKET_DIRECTORY
    try:
        os.mkdir(base, 0o700)
    except FileExistsError:
        pass
    except OSError:
        _fail("RTL_DEV_RUNTIME_DIR_UNAVAILABLE", "SOCKET_PARENT_CREATE")
    try:
        if not _private(os.stat(base, follow_symlinks=False), euid):
            _fail("RTL_DEV_RUNTIME_DIR_UNAVAILABLE", "SOCKET_PARENT_UNSAFE")
    except OSError:
        _fail("RTL_DEV_RUNTIME_DIR_UNAVAILABLE", "SOCKET_PARENT_UNSAFE")
    if not socket_path_fits(runtime_dir, workspace_key):
        _fail("RTL_DEV_SOCKET_PATH_TOO_LONG", "SOCKET_PATH_TOO_LONG")
    directory = base / workspace_key
    lock_path = directory / LOCK_NAME
    try:
        os.mkdir(directory, 0o700)
        created = True
    except FileExistsError:
        created = False
    except OSError:
        _fail("RTL_DEV_RUNTIME_DIR_UNAVAILABLE", "SOCKET_DIRECTORY_CREATE")
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        if created:
            lock_fd = os.open(lock_path, flags | os.O_CREAT | os.O_EXCL, 0o600)
        else:
            info = os.stat(directory, follow_symlinks=False)
            if not _private(info, euid):
                _fail("RTL_DEV_SESSION_PATH_UNSAFE", "SOCKET_DIRECTORY_MODE")
            entries = set(os.listdir(directory))
            if not entries <= {LOCK_NAME, SOCKET_NAME}:
                _fail("RTL_DEV_SESSION_PATH_UNSAFE", "SOCKET_DIRECTORY_CONTENT")
            if SOCKET_NAME in entries and not stat.S_ISSOCK(os.stat(directory / SOCKET_NAME,
                                                                    follow_symlinks=False).st_mode):
                _fail("RTL_DEV_SESSION_PATH_UNSAFE", "SOCKET_NOT_A_SOCKET")
            if LOCK_NAME in entries:
                lock_info = os.stat(lock_path, follow_symlinks=False)
                if not stat.S_ISREG(lock_info.st_mode) or lock_info.st_uid != euid:
                    _fail("RTL_DEV_SESSION_PATH_UNSAFE", "LOCK_NOT_REGULAR")
                lock_fd = os.open(lock_path, flags)
            else:
                lock_fd = os.open(lock_path, flags | os.O_CREAT | os.O_EXCL, 0o600)
    except RunFailure:
        raise
    except OSError:
        _fail("RTL_DEV_SESSION_PATH_UNSAFE", "LOCK_UNAVAILABLE")
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        os.close(lock_fd)
        if error.errno in (errno.EWOULDBLOCK, errno.EAGAIN):
            _fail("RTL_DEV_SESSION_PATH_BUSY", "SESSION_PATH_LOCKED")
        _fail("RTL_DEV_SESSION_PATH_UNSAFE", "LOCK_FAILED")
    # Review X6-06: the locked file must still be the directory's `owner.lock` (a previous holder may have
    # unlinked it and removed the directory between our open and flock).
    try:
        held, named = os.fstat(lock_fd), os.stat(lock_path, follow_symlinks=False)
        same = (held.st_dev, held.st_ino) == (named.st_dev, named.st_ino)
    except OSError:
        same = False
    if not same:
        os.close(lock_fd)
        _fail("RTL_DEV_SESSION_PATH_BUSY", "SESSION_PATH_REPLACED")
    try:
        stale = directory / SOCKET_NAME
        if os.path.lexists(stale):
            os.unlink(stale)
    except OSError:
        os.close(lock_fd)
        _fail("RTL_DEV_SESSION_PATH_UNSAFE", "STALE_SOCKET")
    return directory, lock_fd


def reap_stale_socket_directories(runtime_dir) -> list:
    """DX-T009 r1/r2 (errata E-28, E-30): at launcher start, remove the key directories under `<R>/xverse-dx/` that
    have the stale shape (`stale_key_directory_shape`, shared with `xverse-dx doctor`) and whose lock this process
    can take (no live session holds it). Anything else is left alone; nothing is signalled. Returns the removed keys.
    Taking the lock is the reaper's proof that the owner is gone; for the microseconds it holds it, a session start
    of another launcher on the same key directory fails closed (RTL_DEV_SESSION_PATH_BUSY) rather than racing."""
    if runtime_dir is None:
        return []
    euid, removed = os.geteuid(), []
    base = Path(runtime_dir) / SOCKET_DIRECTORY
    try:
        names = sorted(os.listdir(base)) if _private(os.stat(base, follow_symlinks=False), euid) else []
    except OSError:
        return []
    for name in names:
        directory = base / name
        if not stale_key_directory_shape(directory, euid):
            continue
        try:
            lock_fd = os.open(directory / LOCK_NAME, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
        except OSError:
            continue
        try:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                continue  # a live session holds it
            if not stale_key_directory_shape(directory, euid):
                continue  # changed meanwhile
            for entry in (SOCKET_NAME, LOCK_NAME):
                try:
                    os.unlink(directory / entry)
                except FileNotFoundError:
                    pass
            os.rmdir(directory)
            removed.append(name)
        except OSError:
            continue
        finally:
            os.close(lock_fd)
    return removed


def socket_ready(path: Path) -> bool:
    """`S_ISSOCK`, owner euid, mode 0600, in a real 0700 directory owned by euid."""
    try:
        info = os.stat(path, follow_symlinks=False)
        parent = os.stat(Path(path).parent, follow_symlinks=False)
    except OSError:
        return False
    euid = os.geteuid()
    return (stat.S_ISSOCK(info.st_mode) and info.st_uid == euid and stat.S_IMODE(info.st_mode) == 0o600
            and _private(parent, euid))


def wait_socket_refuses(path: Path, deadline: float) -> bool:
    """Poll every 20 ms until a connect is refused or the socket is gone; False at the deadline."""
    while True:
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        probe.settimeout(WITNESS_INTERVAL_SECONDS)
        try:
            probe.connect(str(path))
        except (ConnectionRefusedError, FileNotFoundError):
            return True
        except OSError:
            pass
        finally:
            probe.close()
        if time.monotonic() >= deadline:
            return False
        time.sleep(WITNESS_INTERVAL_SECONDS)


def remove_socket_directory(path: Path, lock_fd: int | None = None) -> None:
    """After a passed witness: unlink the socket and lock, remove the key directory, release the lock."""
    try:
        target = Path(path) / SOCKET_NAME
        try:
            if stat.S_ISSOCK(os.stat(target, follow_symlinks=False).st_mode):
                os.unlink(target)
        except FileNotFoundError:
            pass
        try:
            os.unlink(Path(path) / LOCK_NAME)
        except FileNotFoundError:
            pass
        os.rmdir(path)
    finally:
        if lock_fd is not None:
            try:
                os.close(lock_fd)
            except OSError:
                pass
