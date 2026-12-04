"""Launcher-minted local client credential and one-use browser sign-in (contracts/local-client-credential.md).

`LocalClientIssuer` writes an ordinary Studio session (the exact record shape of Studio's login) for local
CLIs to a 0600 file outside the data root, rotates it on wall-clock age and purges the sessions it issued
at start and stop. `SignInTokens` keeps one-use 120 s browser sign-in tokens in memory only.
"""

from __future__ import annotations

from collections import OrderedDict
import contextlib
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import stat
import sys
import threading
import time

ROTATION_CHECK_SECONDS = 60
ROTATE_BEFORE_SECONDS = 43200
SESSION_SECONDS = 86400
SIGN_IN_SECONDS = 120
MAX_SIGN_IN_TOKENS = 4
MAX_ISSUED = 4
CREDENTIAL_SCHEMA = "xverse.dx-local-client/2.1"  # 2.1 adds serverKey (erratum E-18)
IDENTITY_SCHEMA = "xverse.dx-identity/1.0"
ISSUED_LOCK = "local-client-issued.lock"
ISSUED_SCHEMA = "xverse.dx-local-client-issued/1.0"
CREDENTIAL_FILE = "local-client.json"

SIGN_IN_PAGE = (
    "<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
    "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
    "<title>X-Verse Studio sign-in</title>\n</head>\n<body>\n"
    "<p id=\"status\">Signing in to X-Verse Studio…</p>\n"
    "<noscript><p>Enable JavaScript to sign in.</p></noscript>\n"
    "<script src=\"/dx/sign-in.js\"></script>\n</body>\n</html>\n"
)
SIGN_IN_SCRIPT = (
    "\"use strict\";\n"
    "(function () {\n"
    "  var status = document.getElementById(\"status\");\n"
    "  function show(text) { if (status) { status.textContent = text; } }\n"
    "  var token = location.hash.slice(1);\n"
    "  if (!/^[A-Za-z0-9_-]{43}$/.test(token)) { show(\"This sign-in link is invalid.\"); return; }\n"
    "  history.replaceState(null, \"\", \"/dx/sign-in\");\n"
    "  fetch(\"/dx/sign-in\", {method: \"POST\", headers: {\"Content-Type\": \"application/json\"},\n"
    "    body: JSON.stringify({token: token}), credentials: \"same-origin\", referrerPolicy: \"same-origin\",\n"
    "    redirect: \"error\"}).then(function (response) {\n"
    "    if (response.status === 204) { location.replace(\"/\"); return; }\n"
    "    show(\"This sign-in link is invalid or expired; run `xverse-dx studio --open` again.\");\n"
    "  }, function () {\n"
    "    show(\"This sign-in link is invalid or expired; run `xverse-dx studio --open` again.\");\n"
    "  });\n"
    "})();\n"
)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def identity_proof(server_key: str, challenge: str, port: int, launcher_instance_id: str) -> str:
    message = f"{IDENTITY_SCHEMA}\n{challenge}\n{int(port)}\n{launcher_instance_id}".encode("ascii")
    return hmac.new(bytes.fromhex(server_key), message, hashlib.sha256).hexdigest()


def data_root_key(data_root) -> str:
    return hashlib.sha256(os.path.realpath(os.fspath(data_root)).encode("utf-8")).hexdigest()[:16]


def default_credential_directory(data_root, environ=None) -> Path:
    environ = os.environ if environ is None else environ
    state = environ.get("XDG_STATE_HOME") or os.path.join(environ.get("HOME", str(Path.home())), ".local", "state")
    return Path(state) / "xverse-studio-dx" / data_root_key(data_root)


def _private(path: Path) -> bool:
    try:
        info = os.stat(path, follow_symlinks=False)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _make_private_chain(path: Path) -> bool:
    """Create every missing component 0700 (outermost first); verify each created/existing leaf part."""
    missing = []
    current = path
    while not os.path.lexists(current):
        missing.append(current)
        if current.parent == current:
            return False
        current = current.parent
    for component in reversed(missing):
        os.mkdir(component, 0o700)
        if not _private(component):
            return False
    return True


def prepare_credential_directory(path, data_root, *, explicit: bool) -> Path | None:
    """Create/verify the credential directory; None if it is not a private 0700 dir outside the data root.

    The containment check runs on the resolved target before anything is created (review X4-05), and
    every component this call creates is created 0700; the default location's two DX components and the
    final directory must be real, owned and 0700.
    """
    path = Path(path)
    if not path.is_absolute():
        return None
    real_root = Path(os.path.realpath(data_root))
    if _inside(Path(os.path.realpath(path)), real_root):
        return None
    try:
        if not _make_private_chain(path):
            return None
        if not explicit:
            for component in (path.parent, path):
                if not _private(component):
                    return None
    except OSError:
        return None
    if not _private(path):
        return None
    if _inside(Path(os.path.realpath(path)), real_root):
        return None
    return path


def _write_private(path: Path, data: bytes) -> None:
    """0600 file: O_CREAT|O_EXCL temporary in the same directory, fsync, os.replace."""
    temporary = path.with_name(path.name + ".tmp-" + secrets.token_hex(8))
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(descriptor, view):]
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    os.replace(temporary, path)


def _report(message: str) -> None:
    try:
        print(message, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


def _remove_temporaries(directory: Path, prefix: str) -> None:
    """Remove `<prefix>.tmp-*` leftovers of an interrupted write (review X4-04)."""
    try:
        names = os.listdir(directory)
    except OSError:
        return
    for name in names:
        if name.startswith(prefix + ".tmp-"):
            try:
                if stat.S_ISREG(os.stat(directory / name, follow_symlinks=False).st_mode):
                    os.unlink(directory / name)
            except OSError:
                pass


class LocalClientIssuer:
    """Mints, rotates and purges the CLI session; see the contract section 3."""

    def __init__(self, *, store, data_root, credential_dir, port: int, launcher_instance_id: str):
        self.store = store
        self.data_root = Path(data_root)
        self.credential_dir = Path(credential_dir)
        self.port = int(port)
        self.launcher_instance_id = launcher_instance_id
        self.issued_path = self.data_root / "dx" / "local-client-issued.json"
        self.credential_path = self.credential_dir / CREDENTIAL_FILE
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._current = None       # (digest, expiresAt)
        self._previous = None
        self._written = None
        self._own = set()          # every session digest this issuer minted (purged by stop, X4R2-02/04)
        # Per-launch key proving this launcher's identity to the CLI before it sends the cookie (E-18).
        self.server_key = secrets.token_hex(32)
        self._list_depth = 0
        self.failures = 0

    @property
    def host(self) -> str:
        return f"127.0.0.1:{self.port}"

    # -- issued list ------------------------------------------------------------------------

    def _read_issued(self) -> list[dict]:
        try:
            value = json.loads(self.issued_path.read_bytes())
            entries = value["entries"]
            if value.get("schemaVersion") != ISSUED_SCHEMA or not isinstance(entries, list) or any(
                    not isinstance(entry, dict) or not isinstance(entry.get("digest"), str) for entry in entries):
                raise ValueError()
            return entries
        except FileNotFoundError:
            return []
        except (OSError, ValueError, KeyError, TypeError):
            _report("DX: DX_LOCAL_CLIENT_STATE_INVALID: the issued local-client list was unreadable; treated as empty.")
            return []

    def _write_issued(self, entries: list[dict]) -> None:
        directory = self.issued_path.parent
        directory.mkdir(mode=0o700, exist_ok=True)
        _write_private(self.issued_path, json.dumps({"schemaVersion": ISSUED_SCHEMA, "entries": entries[-MAX_ISSUED:]},
                                                    sort_keys=True, separators=(",", ":")).encode())

    def _delete_sessions(self, digests) -> None:
        digests = list(digests)
        if not digests:
            return
        with self.store.tx() as db:
            for value in digests:
                db.execute("DELETE FROM records WHERE kind='session' AND id=?", (value,))

    # -- issue / rotate ---------------------------------------------------------------------

    def _new_session(self):
        token = secrets.token_urlsafe(32)
        expires = time.time() + SESSION_SECONDS
        record = {"csrfToken": secrets.token_urlsafe(32), "expiresAt": expires}
        return token, record, sha256_hex(token)

    def _ensure_directory(self) -> None:
        """Recreate a removed directory 0700 and re-verify it; refuse a non-private one."""
        if not os.path.lexists(self.credential_dir) and not _make_private_chain(self.credential_dir):
            raise OSError("credential directory unavailable")
        if not _private(self.credential_dir):
            raise OSError("credential directory is not private")

    def _write_credential(self, token, record) -> None:
        self._ensure_directory()
        data = json.dumps({"schemaVersion": CREDENTIAL_SCHEMA, "baseUrl": "http://" + self.host, "host": self.host,
                           "sessionCookie": token, "csrfToken": record["csrfToken"],
                           "expiresAt": record["expiresAt"], "dataRootKey": data_root_key(self.data_root),
                           "launcherInstanceId": self.launcher_instance_id, "serverKey": self.server_key},
                          sort_keys=True, separators=(",", ":")).encode()
        _write_private(self.credential_path, data)
        self._written = data

    @contextlib.contextmanager
    def _issued_lock(self):
        """Inter-process `flock` on `dx/local-client-issued.lock` around every issued-list read-modify-write
        (review X4R3-01: a late close of an earlier launcher never overwrites a relaunch's entry)."""
        if self._list_depth:
            self._list_depth += 1
            try:
                yield
            finally:
                self._list_depth -= 1
            return
        directory = self.issued_path.parent
        directory.mkdir(mode=0o700, exist_ok=True)
        descriptor = os.open(directory / ISSUED_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            self._list_depth = 1
            try:
                yield
            finally:
                self._list_depth = 0
        finally:
            os.close(descriptor)

    def identity_proof(self, challenge: str) -> str:
        """HMAC-SHA256(serverKey, schema || challenge || port || launcherInstanceId) (erratum E-18)."""
        return identity_proof(self.server_key, challenge, self.port, self.launcher_instance_id)

    def _rotate(self) -> None:
        with self._issued_lock():
            self._rotate_locked()

    def _rotate_locked(self) -> None:
        # Review X4R2-02: the credential directory is verified before any session is minted.
        self._ensure_directory()
        # Write-ahead (review X4-04): the digest is listed before the session exists, so a crash after
        # `store.put` leaves a session the next start purges.
        token, record, digest = self._new_session()
        replaced = self._current
        keep = {digest} | ({replaced[0]} if replaced else set())
        entries = self._read_issued()
        kept = [entry for entry in entries if replaced and entry["digest"] == replaced[0]]
        stale = [entry["digest"] for entry in entries if entry["digest"] not in keep]
        self._write_issued([{"digest": value, "expiresAt": 0} for value in stale]
                           + kept + [{"digest": digest, "expiresAt": record["expiresAt"]}])
        try:
            self.store.put("session", digest, record)
            self._own.add(digest)
            self._write_credential(token, record)
        except BaseException:
            # Never leave a minted but unwritten session behind (review X4R2-02).
            try:
                self._delete_sessions([digest])
                self._own.discard(digest)
                self._write_issued([{"digest": value, "expiresAt": 0} for value in stale] + kept)
            except Exception:
                pass
            raise
        self._delete_sessions(stale)
        self._write_issued(kept + [{"digest": digest, "expiresAt": record["expiresAt"]}])
        self._previous, self._current = replaced, (digest, record["expiresAt"])

    def _file_bytes(self):
        try:
            return self.credential_path.read_bytes()
        except OSError:
            return None

    def check(self) -> bool:
        """One rotation check; True when it rotated."""
        with self._lock:
            if self._current is None:
                return False
            if (self._current[1] - time.time() < ROTATE_BEFORE_SECONDS
                    or self._file_bytes() != self._written):
                self._rotate()
                return True
            return False

    def _loop(self) -> None:
        # Review X4-08: the loop survives any failure (incl. a closed stderr) and records it.
        while not self._stop.wait(ROTATION_CHECK_SECONDS):
            try:
                self.check()
                self.failures = 0
            except Exception:
                self.failures += 1
                try:
                    _report("DX: local client credential rotation failed; retrying at the next check.")
                except Exception:
                    pass

    def ensure_running(self) -> bool:
        """Restart a rotation thread that ended unexpectedly (before stop); True when it runs."""
        with self._lock:
            if self._stop.is_set() or self._current is None:
                return False
            if self._thread is None or not self._thread.is_alive():
                _report("DX: local client credential rotation restarted.")
                self._thread = threading.Thread(target=self._loop, name="dx-local-client", daemon=True)
                self._thread.start()
            return True

    @property
    def healthy(self) -> bool:
        """False when the rotation thread is gone or the last check failed.

        `xverse.dx-status/1.0` has no slot for it (closed schema), so a rotation failure is reported on the
        launcher's stderr only; `xverse-dx doctor` warns when the credential file is past its rotation point
        (review X4R2-03, erratum E-14)."""
        thread = self._thread
        return thread is not None and thread.is_alive() and self.failures == 0

    def start(self) -> None:
        with self._lock, self._issued_lock():
            _remove_temporaries(self.credential_dir, CREDENTIAL_FILE)
            _remove_temporaries(self.issued_path.parent, self.issued_path.name)
            entries = self._read_issued()
            self._delete_sessions(entry["digest"] for entry in entries)
            self._write_issued([])
            self._current = None
            self._rotate()
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="dx-local-client", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5)
        with self._lock:
            # Purge only the sessions this issuer minted (review X4R2-04): a relaunch that already purged
            # the list and issued its own session keeps it; the list update is serialized across processes.
            try:
                with self._issued_lock():
                    entries = self._read_issued()
                    self._delete_sessions(self._own)
                    self._write_issued([entry for entry in entries if entry["digest"] not in self._own])
            except OSError:
                self._delete_sessions(self._own)
            self._own.clear()
            if self._written is not None and self._file_bytes() == self._written:
                try:
                    self.credential_path.unlink()
                except OSError:
                    pass
            _remove_temporaries(self.credential_dir, CREDENTIAL_FILE)
            _remove_temporaries(self.issued_path.parent, self.issued_path.name)
            self._current = self._previous = None


class SignInTokens:
    """In-memory one-use browser sign-in tokens: {sha256(token): expiresAt}, at most four."""

    def __init__(self):
        self._tokens: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    def mint(self) -> tuple[str, float]:
        token = secrets.token_urlsafe(32)
        expires = time.time() + SIGN_IN_SECONDS
        with self._lock:
            self._tokens[sha256_hex(token)] = expires
            while len(self._tokens) > MAX_SIGN_IN_TOKENS:
                self._tokens.popitem(last=False)
        return token, expires

    def consume(self, token: str) -> bool:
        digest = sha256_hex(token)
        now = time.time()
        with self._lock:
            found = None
            for known in self._tokens:
                if hmac.compare_digest(known, digest):
                    found = known
            if found is None:
                return False
            expires = self._tokens.pop(found)
            return expires > now
