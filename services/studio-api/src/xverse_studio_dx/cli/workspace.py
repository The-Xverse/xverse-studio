"""Workspace files `<workspace>/.xverse-dx/` (contracts/cli.md section 4), the workspace lock, the
`pending.json`/`session.json` lifecycle (section 6), ELF staging (contracts/elf-admission.md section 2.1) and,
since DX-T007, the files `ide-init`/`retarget` write (`.gitignore`, `config.json`, `.xverse-dx/ide/` previews and
the developer's `.vscode/launch.json`/`tasks.json`, contracts/ide-templates.md section 3).

Standard library only. Every workspace file is a regular 0600 file owned by the effective UID, written with an
exclusive temporary and `os.replace`; reads refuse symbolic links. The workspace checks are a convenience for
the same local user, not a security boundary (the backend decides admission from bytes it reads itself).
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import time

from .client import CliError, strict_json

DIRECTORY = ".xverse-dx"
CONFIG_SCHEMA = "xverse.dx-workspace/1.0"
JOURNAL_SCHEMA = "xverse.dx-ide-journal/1.0"
PENDING_SCHEMA = "xverse.dx-workspace-pending/1.0"
SESSION_SCHEMA = "xverse.dx-workspace-session/1.0"
LOCK_WAIT_SECONDS = 20.0
LOCK_POLL_SECONDS = 0.1
MAX_ELF_BYTES = 16 * 1024 * 1024
MAX_WORKSPACE_FILE_BYTES = 64 * 1024
MAX_DIFF_BYTES = 16 * 1024 * 1024
MAX_IDE_FILE_BYTES = 1024 * 1024
GIT_TIMEOUT_SECONDS = 10

ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
WORKSPACE_KEY = re.compile(r"^w-[0-9a-f]{16}$")
ELF_PATH = re.compile(r"^(?!/)(?!.*(^|/)\.\.?(/|$))[A-Za-z0-9_+.-]+(/[A-Za-z0-9_+.-]+)*$")
ABSOLUTE = re.compile(r"^/[^\x00]+$")
PRINTABLE = re.compile(r"^[\x20-\x7e]+$")
UTC = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z$")
IDEMPOTENCY_KEY = re.compile(r"^dx-[0-9a-f]{32}$")
GENERATION = re.compile(r"^[0-9a-f]{32}$")
ADMISSION_ID = re.compile(r"^fwa-[0-9a-f]{32}$")
STARTS_WITH_SLASH = re.compile(r"/.*", re.S)  # schema "^/" (a prefix rule) under fullmatch


def H(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def C(value) -> bytes:
    """024 canonical JSON: sorted keys, compact separators, UTF-8, no NaN, no trailing newline."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def utc_now() -> str:
    now = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now)) + f".{int(now * 1000) % 1000:03d}Z"


# -- closed document checks (stdlib equivalents of the cli-output.schema.json $defs) ---------------------

def _string(value, pattern=None, max_length=None, min_length=0) -> bool:
    return (isinstance(value, str) and len(value) >= min_length
            and (max_length is None or len(value) <= max_length)
            and (pattern is None or pattern.fullmatch(value) is not None))


def _digest_or_null(value) -> bool:
    return value is None or _string(value, DIGEST)


def valid_config(value) -> bool:
    keys = {"schemaVersion", "workspaceKey", "projectId", "elfPath", "hdkId", "hdkVersion", "buildTaskLabel",
            "armToolchainDir", "dataDir", "socketPath", "irqConnected", "xverseDxPath", "generatedLaunchSha256",
            "generatedTasksSha256"}
    return (isinstance(value, dict) and set(value) == keys and value["schemaVersion"] == CONFIG_SCHEMA
            and _string(value["workspaceKey"], WORKSPACE_KEY) and _string(value["projectId"], ID)
            and _string(value["elfPath"], ELF_PATH, 1024) and _string(value["hdkId"])
            and _string(value["hdkVersion"]) and _string(value["buildTaskLabel"], PRINTABLE, 128, 1)
            and _string(value["armToolchainDir"], ABSOLUTE, 1024) and _string(value["dataDir"], ABSOLUTE, 1024)
            and _string(value["socketPath"], STARTS_WITH_SLASH, 107) and isinstance(value["irqConnected"], bool)
            and _string(value["xverseDxPath"], STARTS_WITH_SLASH, 4096)
            and _digest_or_null(value["generatedLaunchSha256"]) and _digest_or_null(value["generatedTasksSha256"]))


def valid_pending(value) -> bool:
    keys = {"schemaVersion", "idempotencyKey", "projectId", "snapshotId", "preflightId", "firmwareSha256",
            "sessionKind", "sessionInputsDigest", "createdAtUtc"}
    return (isinstance(value, dict) and set(value) == keys and value["schemaVersion"] == PENDING_SCHEMA
            and _string(value["idempotencyKey"], IDEMPOTENCY_KEY) and _string(value["projectId"], ID)
            and _string(value["snapshotId"], None, 80) and _string(value["preflightId"], None, 80)
            and _string(value["firmwareSha256"], DIGEST) and value["sessionKind"] in ("run", "debug")
            and _string(value["sessionInputsDigest"], DIGEST) and _string(value["createdAtUtc"], UTC))


def valid_session(value) -> bool:
    keys = {"schemaVersion", "workspaceKey", "runId", "projectId", "ownerGeneration", "sessionKind",
            "firmwareSha256", "admissionId", "socketPath", "createdAtUtc", "phase"}
    return (isinstance(value, dict) and set(value) == keys and value["schemaVersion"] == SESSION_SCHEMA
            and _string(value["workspaceKey"], WORKSPACE_KEY) and _string(value["runId"], ID)
            and _string(value["projectId"], ID) and _string(value["ownerGeneration"], GENERATION)
            and value["sessionKind"] in ("run", "debug") and _string(value["firmwareSha256"], DIGEST)
            and _string(value["admissionId"], ADMISSION_ID)
            and (value["socketPath"] is None or _string(value["socketPath"], None, 107))
            and _string(value["createdAtUtc"], UTC) and value["phase"] in ("starting", "ready"))


# -- private file I/O ----------------------------------------------------------------------------------

def _owned_private_directory(path: Path) -> bool:
    try:
        info = os.stat(path, follow_symlinks=False)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700


def read_private(path: Path, *, code: str = "DX_CONFIG_UNSAFE", limit: int = MAX_WORKSPACE_FILE_BYTES):
    """Bytes of a regular 0600 file owned by euid (no symlink); None when absent."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    try:
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise CliError(code, f"{path} cannot be opened safely ({error.strerror}).") from None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise CliError(code, f"{path} must be a regular 0600 file owned by this user.")
        if info.st_size > limit:
            raise CliError(code, f"{path} exceeds {limit} bytes.")
        chunks, total = [], 0
        while True:
            chunk = os.read(descriptor, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise CliError(code, f"{path} exceeds {limit} bytes.")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(descriptor)


# DX-T009 r2 (erratum E-30, review X9R2-04): the one definition of a stale session key directory, shared by the
# launcher-start reaper (provider/sandbox.py) and `xverse-dx doctor`, so doctor reports exactly what the reaper removes.
KEY_DIRECTORY_NAME = re.compile(r"w-[0-9a-f]{16}")
KEY_LOCK_NAME = "owner.lock"
KEY_SOCKET_NAME = "gdb.sock"
STALE_MIN_AGE_SECONDS = 2  # a younger lock file may belong to a session still being created (not yet locked)


def stale_key_directory_shape(directory, euid=None, now=None) -> bool:
    """True when `directory` has the shape the reaper may remove: a key-named real 0700 directory of this user that
    holds `owner.lock` (a regular file of this user, at least STALE_MIN_AGE_SECONDS old) and at most a `gdb.sock`
    socket. Whether a live session holds the lock is checked separately (the reaper by taking it, doctor read-only
    through /proc/locks). Never follows a symbolic link."""
    euid = os.geteuid() if euid is None else euid
    now = time.time() if now is None else now
    directory = Path(directory)
    if KEY_DIRECTORY_NAME.fullmatch(directory.name) is None:
        return False
    try:
        info = os.stat(directory, follow_symlinks=False)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != euid or stat.S_IMODE(info.st_mode) != 0o700:
            return False
        entries = set(os.listdir(directory))
        if KEY_LOCK_NAME not in entries or not entries <= {KEY_LOCK_NAME, KEY_SOCKET_NAME}:
            return False
        lock = os.stat(directory / KEY_LOCK_NAME, follow_symlinks=False)
        if not stat.S_ISREG(lock.st_mode) or lock.st_uid != euid or now - lock.st_mtime < STALE_MIN_AGE_SECONDS:
            return False
        if KEY_SOCKET_NAME in entries and not stat.S_ISSOCK(os.stat(directory / KEY_SOCKET_NAME,
                                                                      follow_symlinks=False).st_mode):
            return False
    except OSError:
        return False
    return True


def pid_namespace_nested() -> bool | None:
    """True when this process runs in a nested PID namespace (its /proc/self/status NSpid lists more than one PID);
    /proc/locks then omits the locks of processes outside it (Linux 4.14 and later). None when unknown."""
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("NSpid:"):
                return len(line.split()) > 2
    except OSError:
        return None
    return None


def lock_held_by_anyone(path) -> bool | None:
    """Whether any process holds a flock/POSIX lock on `path`, read from /proc/locks without taking a lock (so a
    concurrent session start is never disturbed); None when it cannot be determined, including when this process
    runs in a nested PID namespace (review X9R3-05: /proc/locks would hide a launcher's lock there)."""
    if pid_namespace_nested() is not False:
        return None
    try:
        info = os.stat(path, follow_symlinks=False)
        rows = Path("/proc/locks").read_text().splitlines()
    except OSError:
        return None
    wanted = (os.major(info.st_dev), os.minor(info.st_dev), info.st_ino)
    for row in rows:
        fields = row.split()
        for field in fields:
            parts = field.split(":")
            if len(parts) == 3:
                try:
                    if (int(parts[0], 16), int(parts[1], 16), int(parts[2])) == wanted:
                        return True
                except ValueError:
                    pass
                break
    return False


_DEBRIS_STATE = re.compile(r"(config|ide-pending|pending|session|\.gitignore)(\.json)?\.tmp-[0-9a-f]{16}")
_DEBRIS_IDE = re.compile(r"(launch|tasks)\.json\.tmp-[0-9a-f]{16}")


def write_private(path: Path, data: bytes, mode: int = 0o600) -> None:
    temporary = path.with_name(path.name + ".tmp-" + secrets.token_hex(8))
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(descriptor, view):]
        if mode != 0o600:
            os.fchmod(descriptor, mode)
        os.fsync(descriptor)
    except BaseException:
        os.close(descriptor)
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise
    os.close(descriptor)
    os.replace(temporary, path)
    fsync_directory(path.parent)  # the rename itself is durable only once its directory is synced (review X7R3-04)


def fsync_directory(path: Path) -> None:
    """`fsync` a directory (best effort: a filesystem that refuses directory syncs is left as it is)."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def unlink_quietly(path: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        os.unlink(path)


# -- git (source facts and the tracked-config check) -----------------------------------------------------

def _git(workspace: Path, *arguments, limit=1024 * 1024):
    """Run host `git` with a fixed argv; repository-configured helpers that could run commands are disabled
    where git allows it (fsmonitor, hooks, external diff, textconv). None when git is absent or fails."""
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith("GIT_") or key == "GIT_CEILING_DIRECTORIES"}
    environment.update(GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
                       GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C")
    argv = ["git", "-C", str(workspace), "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull,
            *arguments]
    try:
        completed = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   env=environment, timeout=GIT_TIMEOUT_SECONDS, check=False)
    except FileNotFoundError:
        return None
    except (OSError, subprocess.SubprocessError):
        return False
    if len(completed.stdout) > limit:
        return False
    return completed


def git_tracked(workspace: Path, relative: str):
    """True/False, or None when `git` is not installed (the caller warns and skips the check)."""
    completed = _git(workspace, "ls-files", "--error-unmatch", "--", relative)
    if completed is None:
        return None
    return bool(completed) and completed.returncode == 0


DRIVER_CONFIG = r"^(filter|diff|merge|include|includeif)\."
MAX_INDEX_LISTING_BYTES = 64 * 1024 * 1024  # `git ls-files --stage` output read to find gitlinks (mode 160000)


def _owned(path: str) -> bool:
    try:
        return os.stat(path, follow_symlinks=False).st_uid == os.geteuid()
    except (OSError, ValueError):
        return False


def source_facts(workspace: Path, warn=None) -> dict:
    """Optional claim (elf-admission.md section 2.1 step 5); all null outside a Git work tree or on failure.

    Review X5-03: `git status`/`git diff` would run filter drivers configured in the repository; when the git
    directory is not owned by this user, or its configuration names filter/diff/merge drivers or includes, only
    the commit is reported (dirty facts null) and no command that could run a driver is executed.
    Successor r2 (review X5R2-06, erratum E-19): the ownership check covers both the per-worktree git
    directory and the common directory of a linked worktree (where its configuration lives), and `status`/
    `diff` run with `--ignore-submodules=all`, so git never enters a submodule (whose own configuration could
    name drivers the superproject scan does not see).
    Successor r3 (review X5R3-01, erratum E-22): `status`/`diff` run with `--ignore-submodules=dirty`, which
    reports a moved submodule commit (gitlink) without entering the submodule. Changes inside a submodule's
    work tree are therefore not inspected, so a superproject whose index holds any gitlink is never reported
    clean: `dirty` is true (cleanliness was not verified) and a warning says why; `dirtyDiffDigest` covers the
    superproject diff only. When the index cannot be read for gitlinks, `dirty` and the digest are null."""
    empty = {"commit": None, "dirty": None, "dirtyDiffDigest": None}
    located = _git(workspace, "rev-parse", "--path-format=absolute", "--absolute-git-dir", "--git-common-dir")
    if not located or located.returncode != 0:
        return empty
    directories = located.stdout.decode("utf-8", "replace").splitlines()
    owned = len(directories) == 2 and all(os.path.isabs(item) and _owned(item) for item in directories)
    head = _git(workspace, "rev-parse", "--verify", "-q", "HEAD")
    if not head or head.returncode != 0:
        return empty
    commit = head.stdout.decode("ascii", "replace").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return empty
    drivers = _git(workspace, "config", "--get-regexp", DRIVER_CONFIG)
    if not owned or drivers is False or (drivers and drivers.stdout.strip()):
        if warn is not None:
            warn("xverse-dx: the workspace repository is not owned by this user or configures filter/diff "
                 "drivers or includes; only the commit is reported as the firmware source claim.")
        return {"commit": commit, "dirty": None, "dirtyDiffDigest": None}
    porcelain = _git(workspace, "status", "--porcelain", "--no-renames", "--ignore-submodules=dirty")
    if not porcelain or porcelain.returncode != 0:
        return empty
    staged = _git(workspace, "ls-files", "--stage", limit=MAX_INDEX_LISTING_BYTES)
    if not staged or staged.returncode != 0:
        if warn is not None:
            warn("xverse-dx: the workspace index could not be listed for submodules; only the commit is reported "
                 "as the firmware source claim.")
        return {"commit": commit, "dirty": None, "dirtyDiffDigest": None}
    submodules = any(line.startswith(b"160000 ") for line in staged.stdout.splitlines())
    diff = _git(workspace, "diff", "--binary", "--no-ext-diff", "--no-textconv", "--ignore-submodules=dirty", "HEAD",
                limit=MAX_DIFF_BYTES)
    digest = H(diff.stdout) if diff and diff.returncode == 0 else None
    if submodules and warn is not None:
        warn("xverse-dx: the workspace repository has submodules whose contents were not inspected; the firmware "
             "source is reported dirty (cleanliness not verified).")
    return {"commit": commit, "dirty": bool(porcelain.stdout.strip()) or submodules, "dirtyDiffDigest": digest}


# -- workspace -----------------------------------------------------------------------------------------

class Staged:
    """The inbox name this invocation renamed (identity for the conditional unlink of step 4)."""

    def __init__(self, path: Path, identity):
        self.path = path
        self.identity = identity

    def discard(self) -> None:
        if self.identity is None:
            return
        with contextlib.suppress(OSError):
            info = os.lstat(self.path)
            if (info.st_dev, info.st_ino) == self.identity:
                os.unlink(self.path)


class Workspace:
    def __init__(self, path, *, warn=None):
        self.root = Path(os.path.abspath(path))
        self.directory = self.root / DIRECTORY
        self.config_path = self.directory / "config.json"
        self.lock_path = self.directory / "lock"
        self.pending_path = self.directory / "pending.json"
        self.session_path = self.directory / "session.json"
        self.session_directory = self.directory / "session"
        self.session_elf = self.session_directory / "firmware.elf"
        self.warn = warn or (lambda _message: None)

    # -- config ---------------------------------------------------------------------------------

    def has_config(self) -> bool:
        return os.path.lexists(self.config_path)

    def load_config(self) -> dict:
        if not os.path.isdir(self.root):
            raise CliError("DX_WORKSPACE_INVALID", f"The workspace {self.root} is not a directory.")
        if not os.path.lexists(self.directory) or not os.path.lexists(self.config_path):
            raise CliError("DX_CONFIG_MISSING", f"No {DIRECTORY}/config.json in {self.root}; run "
                           "`xverse-dx ide-init` in this workspace (or pass --workspace).")
        if not _owned_private_directory(self.directory):
            raise CliError("DX_CONFIG_UNSAFE", f"{self.directory} must be a real 0700 directory owned by this user.")
        data = read_private(self.config_path)
        if data is None:
            raise CliError("DX_CONFIG_MISSING", f"No {self.config_path}.")
        tracked = git_tracked(self.root, f"{DIRECTORY}/config.json")
        if tracked is None:
            self.warn("xverse-dx: warning: git is not installed; the tracked-config check was skipped.")
        elif tracked:
            raise CliError("DX_CONFIG_UNSAFE", f"{self.config_path} is tracked by git; remove it from the index "
                           "(it contains host paths and the workspace key).")
        try:
            value = strict_json(data)
        except (ValueError, UnicodeDecodeError):
            value = None
        if not valid_config(value):
            raise CliError("DX_CONFIG_UNSAFE", f"{self.config_path} does not match {CONFIG_SCHEMA}.")
        return value

    # -- ide-init / retarget (DX-T007) ---------------------------------------------------------------

    @property
    def ide_directory(self) -> Path:
        return self.directory / "ide"

    @property
    def vscode_directory(self) -> Path:
        return self.root / ".vscode"

    def ensure_directory(self) -> None:
        """`.xverse-dx/` and `.xverse-dx/ide/`: created 0700 when absent; else they must be real 0700
        directories owned by this user (`DX_CONFIG_UNSAFE`)."""
        if not os.path.isdir(self.root) or os.path.islink(self.root):
            raise CliError("DX_WORKSPACE_INVALID", f"The workspace {self.root} is not a directory.")
        for directory in (self.directory, self.ide_directory):
            try:
                os.mkdir(directory, 0o700)
            except FileExistsError:
                pass  # review X9-04: present, or created by a concurrent run just now; the check below decides
            except OSError as error:
                raise CliError("DX_CONFIG_UNSAFE", f"Cannot create {directory} ({error.strerror}).") from None
            if not _owned_private_directory(directory):
                raise CliError("DX_CONFIG_UNSAFE", f"{directory} must be a real 0700 directory owned by this user.")

    def check_directory(self) -> None:
        """Read-only form of `ensure_directory` (review X7-01): existing `.xverse-dx/` and `.xverse-dx/ide/` must
        be real 0700 directories owned by this user; nothing is created."""
        if not os.path.isdir(self.root) or os.path.islink(self.root):
            raise CliError("DX_WORKSPACE_INVALID", f"The workspace {self.root} is not a directory.")
        for directory in (self.directory, self.ide_directory):
            if os.path.lexists(directory) and not _owned_private_directory(directory):
                raise CliError("DX_CONFIG_UNSAFE", f"{directory} must be a real 0700 directory owned by this user.")

    def check_vscode(self) -> None:
        """Read-only form of the `.vscode` check (review X7-01): an existing `.vscode` must be a real directory
        owned by this user (a symbolic link is refused); nothing is created."""
        directory = self.vscode_directory
        if not os.path.lexists(directory):
            return
        info = os.stat(directory, follow_symlinks=False)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
            raise CliError("DX_WORKSPACE_INVALID", f"{directory} must be a real directory owned by this user.")

    # -- IDE write journal (DX-T007 r2, review X7R2-01) ------------------------------------------------------

    @property
    def journal_path(self) -> Path:
        return self.directory / "ide-pending.json"

    def write_journal(self, files: dict) -> None:
        """Before a multi-file IDE write: for each `.vscode` file the digest it held while generator-owned
        (`before`, or null) and the digest it is about to receive (`after`, or null), 0600."""
        write_private(self.journal_path, C({"schemaVersion": JOURNAL_SCHEMA, "files": files}) + b"\n")

    def read_journal(self):
        """The journal's `files` mapping; {} for invalid content (nothing is then trusted from it); None when there
        is no journal. An unsafe file (not a regular 0600 file of this user, a symbolic link, oversized) raises
        `DX_CONFIG_UNSAFE` from `read_private` (review X7R3-03)."""
        if not os.path.lexists(self.journal_path):
            return None
        data = read_private(self.journal_path)
        try:
            value = strict_json(data) if data is not None else None
        except (ValueError, UnicodeDecodeError):
            value = None
        if not (isinstance(value, dict) and set(value) == {"schemaVersion", "files"}
                and value["schemaVersion"] == JOURNAL_SCHEMA and isinstance(value["files"], dict)
                and all(isinstance(entry, dict) and set(entry) == {"before", "after"}
                        and all(_digest_or_null(entry[key]) for key in ("before", "after"))
                        for entry in value["files"].values())):
            return {}
        return value["files"]

    def clear_journal(self) -> None:
        unlink_quietly(self.journal_path)
        fsync_directory(self.directory)

    def temporary_debris(self) -> list:
        """Temporaries of an interrupted atomic write in `.xverse-dx/`, `.xverse-dx/ide/` and `.vscode/` (review
        X7R3-04), as workspace-relative paths. Review X9-05: only the generator's own names
        (`<file it writes there>.tmp-<16 hex>`, `write_private`) count; another file is never reported."""
        found = []
        for directory, pattern in ((self.directory, _DEBRIS_STATE), (self.ide_directory, _DEBRIS_IDE),
                                   (self.vscode_directory, _DEBRIS_IDE)):
            try:
                names = os.listdir(directory)
            except OSError:
                continue
            found += [str((directory / name).relative_to(self.root)) for name in sorted(names)
                      if pattern.fullmatch(name)]
        return found

    def write_config(self, value: dict) -> None:
        if not valid_config(value):
            raise CliError("DX_INTERNAL_ERROR", "Refusing to write an invalid config.json.")
        write_private(self.config_path, C(value) + b"\n")

    def write_gitignore(self) -> None:
        write_private(self.directory / ".gitignore", b"*\n", mode=0o644)

    def write_preview(self, name: str, data: bytes) -> None:
        """Generator-owned files in `.xverse-dx/ide/` (replaced), 0600."""
        write_private(self.ide_directory / name, data)

    def read_ide_file(self, name: str):
        """`.vscode/<name>`: (present, bytes). A symbolic link, a non-regular file or an oversized file is
        present but has no bytes (it is never generator-owned and never followed)."""
        path = self.vscode_directory / name
        if not os.path.lexists(path):
            return False, None
        try:
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        except OSError:
            return True, None
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_IDE_FILE_BYTES:
                return True, None
            chunks, total = [], 0
            while True:
                chunk = os.read(descriptor, 65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_IDE_FILE_BYTES:
                    return True, None
                chunks.append(chunk)
            return True, b"".join(chunks)
        finally:
            os.close(descriptor)

    def _vscode(self) -> Path:
        directory = self.vscode_directory
        if not os.path.lexists(directory):
            os.mkdir(directory, 0o755)
        info = os.stat(directory, follow_symlinks=False)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
            raise CliError("DX_WORKSPACE_INVALID", f"{directory} must be a real directory owned by this user.")
        return directory

    def create_ide_file(self, name: str, data: bytes) -> bool:
        """Create `.vscode/<name>` exclusively (`O_EXCL|O_NOFOLLOW`, 0644 before umask); False if it exists."""
        path = self._vscode() / name
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
        except FileExistsError:
            return False
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(descriptor, view):]
            os.fsync(descriptor)
        except BaseException:
            os.close(descriptor)
            unlink_quietly(path)
            raise
        os.close(descriptor)
        fsync_directory(path.parent)
        return True

    def replace_ide_file(self, name: str, data: bytes, expected: bytes) -> None:
        """Replace `.vscode/<name>` (temporary + `os.replace`, the file's mode kept) only while it still holds
        `expected`; otherwise `DX_OUTPUT_EXISTS` and nothing is changed."""
        path = self._vscode() / name
        present, current = self.read_ide_file(name)
        if not present or current != expected:
            raise CliError("DX_OUTPUT_EXISTS", f"{path} changed while it was being updated; nothing was written.")
        mode = stat.S_IMODE(os.stat(path, follow_symlinks=False).st_mode)
        write_private(path, data, mode=mode)

    # -- lock -----------------------------------------------------------------------------------

    @contextlib.contextmanager
    def lock(self, wait_seconds: float = LOCK_WAIT_SECONDS, *, create: bool = True):
        """`flock(LOCK_EX)` on `.xverse-dx/lock`, polling every 100 ms for up to 20 s. With `create=False` (a
        command that writes nothing, review X7-03/X7-09) an absent lock file is not created and nothing is
        locked."""
        flags = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | (os.O_CREAT if create else 0)
        if not create and not os.path.lexists(self.lock_path):
            yield
            return
        try:
            descriptor = os.open(self.lock_path, flags, 0o600)
        except OSError as error:
            raise CliError("DX_CONFIG_UNSAFE", f"{self.lock_path} cannot be opened safely ({error.strerror}).") \
                from None
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
                raise CliError("DX_CONFIG_UNSAFE", f"{self.lock_path} must be a regular file owned by this user.")
            deadline = time.monotonic() + wait_seconds
            while True:
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as error:
                    if error.errno not in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
                        raise
                if time.monotonic() >= deadline:
                    raise CliError("DX_WORKSPACE_BUSY", f"Another xverse-dx command holds {self.lock_path} "
                                   f"(waited {wait_seconds:.0f} s); retry when it finished.")
                time.sleep(LOCK_POLL_SECONDS)
            yield
        finally:
            os.close(descriptor)

    # -- pending.json / session.json ---------------------------------------------------------------

    def _read_document(self, path: Path, check, label: str, discard: bool):
        data = read_private(path)
        if data is None:
            return None
        try:
            value = strict_json(data)
        except (ValueError, UnicodeDecodeError):
            value = None
        if not check(value):
            # Only a caller holding the workspace lock discards it (review X5-10); others just ignore it.
            self.warn(f"xverse-dx: warning: {path} is not a valid {label}" + ("; discarded." if discard else "."))
            if discard:
                unlink_quietly(path)
            return None
        return value

    def read_pending(self, *, discard: bool = True):
        return self._read_document(self.pending_path, valid_pending, PENDING_SCHEMA, discard)

    def write_pending(self, value: dict) -> None:
        if not valid_pending(value):
            raise CliError("DX_INTERNAL_ERROR", "Refusing to write an invalid pending.json.")
        write_private(self.pending_path, C(value))

    def delete_pending(self) -> None:
        unlink_quietly(self.pending_path)

    def read_session(self, *, discard: bool = True):
        return self._read_document(self.session_path, valid_session, SESSION_SCHEMA, discard)

    def write_session(self, value: dict) -> None:
        if not valid_session(value):
            raise CliError("DX_INTERNAL_ERROR", "Refusing to write an invalid session.json.")
        write_private(self.session_path, C(value))

    def delete_session(self) -> None:
        """Handle and admitted ELF copy go together."""
        unlink_quietly(self.session_path)
        unlink_quietly(self.session_elf)

    def write_session_elf(self, data: bytes, expected: str) -> None:
        if H(data) != expected:
            raise CliError("RTL_DEV_SOURCE_CHANGED", "The admitted ELF bytes do not match the session's firmware.")
        if not os.path.lexists(self.session_directory):
            os.mkdir(self.session_directory, 0o700)
        if not _owned_private_directory(self.session_directory):
            raise CliError("DX_CONFIG_UNSAFE", f"{self.session_directory} must be a real 0700 directory.")
        unlink_quietly(self.session_elf)
        write_private(self.session_elf, data, mode=0o400)
        if H(read_private_elf(self.session_elf)) != expected:
            unlink_quietly(self.session_elf)
            raise CliError("RTL_DEV_SOURCE_CHANGED", "The session ELF copy does not verify.")

    # -- ELF -------------------------------------------------------------------------------------

    def read_elf(self, relative: str):
        """Step 1-2: inside the workspace real path, regular, <= 16 MiB; returns (path, bytes)."""
        real_root = os.path.realpath(self.root)
        candidate = os.path.realpath(os.path.join(self.root, relative))
        if os.path.commonpath([real_root, candidate]) != real_root or candidate == real_root:
            raise CliError("DX_ELF_OUTSIDE_WORKSPACE", f"{relative} resolves outside the workspace {real_root}.")
        try:
            descriptor = os.open(candidate, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        except FileNotFoundError:
            raise CliError("DX_ELF_NOT_REGULAR", f"{relative} does not exist; build the firmware first.") from None
        except OSError as error:
            raise CliError("DX_ELF_NOT_REGULAR", f"{relative} cannot be opened ({error.strerror}).") from None
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise CliError("DX_ELF_NOT_REGULAR", f"{relative} is not a regular file.")
            chunks, total = [], 0
            while True:
                chunk = os.read(descriptor, 1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ELF_BYTES:
                    raise CliError("DX_ELF_TOO_LARGE", f"{relative} exceeds {MAX_ELF_BYTES} bytes.")
                chunks.append(chunk)
        finally:
            os.close(descriptor)
        data = b"".join(chunks)
        if not data:
            raise CliError("DX_ELF_NOT_REGULAR", f"{relative} is empty.")
        return Path(candidate), data


def read_private_elf(path: Path) -> bytes:
    with open(path, "rb") as stream:
        return stream.read(MAX_ELF_BYTES + 1)


def stage_elf(data_dir: Path, data: bytes) -> Staged:
    """Step 3: write `<hex>.elf.tmp-<16 hex>` exclusively 0600 in the inbox, fsync, rename to `<hex>.elf`."""
    inbox = Path(data_dir) / "dx" / "inbox"
    if not _owned_private_directory(inbox):
        raise CliError("DX_INBOX_UNSAFE", f"The inbox {inbox} must be a real 0700 directory owned by this user "
                       "(created when the developer lane is enrolled).")
    hexdigest = hashlib.sha256(data).hexdigest()
    final = inbox / f"{hexdigest}.elf"
    temporary = inbox / f"{hexdigest}.elf.tmp-{secrets.token_hex(8)}"
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except OSError as error:
        raise CliError("DX_INBOX_UNSAFE", f"Cannot write into the inbox {inbox} ({error.strerror}).") from None
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(descriptor, view):]
        os.fsync(descriptor)
    except BaseException:
        os.close(descriptor)
        unlink_quietly(temporary)
        raise
    os.close(descriptor)
    if os.path.lexists(final):
        unlink_quietly(temporary)
        return Staged(final, None)
    try:
        os.rename(temporary, final)
        info = os.lstat(final)
    except OSError as error:
        unlink_quietly(temporary)
        raise CliError("DX_INBOX_UNSAFE", f"Cannot place {final.name} in the inbox ({error.strerror}).") from None
    return Staged(final, (info.st_dev, info.st_ino))
