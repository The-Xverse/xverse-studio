"""Local client credential, Studio HTTP client and the total code table (contracts/cli.md sections 2-3,
contracts/local-client-credential.md section 4).

Standard library only. The CLI authenticates exclusively with the launcher-minted Studio session written to
`local-client.json`; it never creates or deletes a session and never prints the cookie or the CSRF token.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import select
import stat
import time

CREDENTIAL_FILE = "local-client.json"
CREDENTIAL_SCHEMA = "xverse.dx-local-client/2.1"
CREDENTIAL_KEYS = frozenset({"schemaVersion", "baseUrl", "host", "sessionCookie", "csrfToken", "expiresAt",
                             "dataRootKey", "launcherInstanceId", "serverKey"})
IDENTITY_SCHEMA = "xverse.dx-identity/1.0"
MAX_CREDENTIAL_BYTES = 4096
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
REQUEST_TIMEOUT_SECONDS = 10.0
IDLE_REPROVE_SECONDS = 2.0  # uvicorn closes idle keep-alive connections after 5 s
CONTRACT_VERSION = "1.0"
CODE_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
BASE_URL = re.compile(r"^http://127\.0\.0\.1:([0-9]{1,5})$")
SECRET = re.compile(r"^[A-Za-z0-9_-]{16,256}$")
PROOF = re.compile(r"[0-9a-f]{64}")
AUTH_HINT = ("retry within 60 s; the launcher rotates the local client credential after resume (or start the "
             "launcher with --local-client)")

# -- total code -> exit table (cli.md section 3.1; test_code_table_is_total compares it with the contract) --

EXIT_TABLE = {
    1: ("DX_TEST_FAILED",),
    2: ("DX_USAGE", "DX_WORKSPACE_INVALID", "DX_CONFIG_MISSING", "DX_CONFIG_UNSAFE", "DX_ELF_OUTSIDE_WORKSPACE",
        "DX_ELF_NOT_REGULAR", "DX_OUTPUT_EXISTS", "DX_OUTPUT_UNWRITABLE", "DX_TASKS_JSON_UNSUPPORTED", "DX_BUILD_TASK_UNKNOWN"),
    3: ("DX_ELF_TOO_LARGE", "DX_FIRMWARE_TOO_LARGE", "DX_ELF_REJECTED", "DX_FIRMWARE_DIGEST_MISMATCH",
        "DX_HDK_NOT_ALLOWED", "DX_FIRMWARE_STORE_CORRUPT", "DX_RETENTION_PLAN_STALE", "DX_PRUNE_PLAN_STALE",
        "DX_TEST_ROOT_NOT_DISPOSABLE", "DX_FORMAL_PROJECT_AMBIGUOUS", "DX_SETTLE_PLAN_STALE", "DX_INPUTS_INVALID",
        "DX_SESSION_STALE", "DX_ATTACH_PATH_MISMATCH", "DX_SESSION_UNSUPPORTED", "DX_RETARGET_CONFLICT", "NOT_FOUND",
        "STATE_CONFLICT", "REVISION_CONFLICT", "PREFLIGHT_BLOCKED", "PREFLIGHT_STALE", "ADMISSION_REJECTED",
        "IDEMPOTENCY_CONFLICT", "RTL_DEV_PROFILE_UNSUPPORTED", "RTL_DEV_FIRMWARE_UNKNOWN", "RTL_DEV_POLICY_LIMIT",
        "RTL_DEV_SOURCE_CHANGED", "RTL_DEV_INSTALLATION_CHANGED", "RTL_DEV_SOCKET_PATH_TOO_LONG",
        "RTL_DEV_SESSION_PATH_BUSY", "RTL_DEV_SESSION_PATH_UNSAFE"),
    4: ("DX_STUDIO_UNREACHABLE", "DX_CREDENTIAL_MISSING", "DX_CREDENTIAL_UNSAFE", "DX_AUTH_FAILED", "DX_UNAVAILABLE",
        "DX_NOT_CONFIGURED", "DX_INBOX_UNSAFE", "DX_INBOX_FULL", "DX_FIRMWARE_STORE_FULL", "DX_WORKSPACE_BUSY",
        "DX_READY_TIMEOUT", "DX_SESSION_FAILED", "DX_DISPATCH_REFUSED", "DX_TEST_INCOMPLETE",
        "DX_TEST_FORMAL_CAPACITY", "DX_TEST_FORMAL_UNAVAILABLE", "DX_FORMAL_PROJECT_UNAVAILABLE",
        "DX_SIGN_IN_UNAVAILABLE", "DX_GDB_NOT_FOUND", "DX_INTERNAL_ERROR", "DX_STUDIO_UNVERIFIED",
        "DX_STORE_UNAVAILABLE", "DX_ROOT_IN_USE", "DX_PRUNE_FAILED",
        "DX_SETTLE_FAILED", "RESOURCE_BUSY", "PROVIDER_UNAVAILABLE", "PROVIDER_TASK_PREPARATION_FAILED",
        "RTL_DEV_INSTALLATION_UNAVAILABLE", "RTL_DEV_POLICY_CHANGED", "RTL_DEV_OWNER_BUSY",
        "RTL_DEV_OWNER_RECOVERY_REQUIRED", "RTL_DEV_RUN_ROOT_FULL", "RTL_DEV_RUNTIME_ROOT_UNAVAILABLE",
        "RTL_DEV_RUNTIME_DIR_UNAVAILABLE", "RTL_DEV_SANDBOX_UNAVAILABLE", "RTL_DEV_STAGING_UNAVAILABLE",
        "RTL_RUN_ROOT_FULL", "RTL_OWNER_BUSY", "RTL_OWNER_RECOVERY_REQUIRED"),
    5: ("DX_CANCELLED", "DX_STOP_UNCONFIRMED", "DX_CLEANUP_UNKNOWN", "DX_CLEANUP_FAILED"),
}
CODE_EXITS = {code: exit_code for exit_code, codes in EXIT_TABLE.items() for code in codes}
# Codes printed only by the launcher's offline modes (the CLI never receives them; listed for totality).
LAUNCHER_ONLY = frozenset({"DX_PRUNE_PLAN_STALE", "DX_SETTLE_PLAN_STALE", "DX_ROOT_IN_USE", "DX_PRUNE_FAILED",
                           "DX_SETTLE_FAILED"})
# Never an exit code: a stderr warning and informational codes (status, doctor, projection, JUnit only).
NEVER_EXIT = frozenset({"DX_SESSION_ORPHANED", "DX_HDK_PLATFORM_UNREVIEWED", "DX_LOCAL_CLIENT_STATE_INVALID",
                        "DX_SIGN_IN_INVALID", "DX_OWNER_GONE_SETTLED", "DX_RUNTIME_ROOT_PRUNED",
                        "DX_SOCKET_STILL_ACCEPTING", "DX_STALE_MARKER", "DX_TEST_NOT_STARTED",
                        "DX_STARTUP_REFUSED"})
NEVER_EXIT_PREFIXES = ("DX_HDK_", "DX_POLICY_", "DX_SANDBOX_")
CLIENT_ERROR_STATUSES = frozenset({400, 404, 409, 412, 413, 422})
AUTH_STATUSES = frozenset({401, 403})


def informational(code: str) -> bool:
    return code in NEVER_EXIT or (code not in CODE_EXITS and code.startswith(NEVER_EXIT_PREFIXES))


def exit_for_status(status: int | None) -> int:
    """HTTP fallback of section 3.1 for a server code not in the table."""
    if status in CLIENT_ERROR_STATUSES:
        return 3
    return 4


class CliError(Exception):
    """A reported failure: `code` (section 3.1), exit code, HTTP status, server code and details."""

    def __init__(self, code: str, message: str, *, exit_code: int | None = None, http_status: int | None = None,
                 server_code: str | None = None, details: dict | None = None, result: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code if exit_code is not None else CODE_EXITS.get(code, 4)
        self.http_status = http_status
        self.server_code = server_code
        self.details = dict(details or {})
        self.result = result


class TransportError(CliError):
    """No HTTP response (refused, reset, timeout, dropped): ambiguous for mutations."""

    def __init__(self, message: str, details: dict | None = None):
        super().__init__("DX_STUDIO_UNREACHABLE", message, details=details)


class Cancelled(BaseException):
    """SIGINT/SIGTERM: a BaseException, so no `except Exception`/`except CliError` handler swallows it
    (review X5-04); it carries the CliError fields for the output envelope."""

    def __init__(self, run_id: str | None = None):
        super().__init__("DX_CANCELLED")
        self.code = "DX_CANCELLED"
        self.message = ("Cancelled by a signal; no stop was sent"
                        + (f"; the session handle of run {run_id} stays." if run_id else "."))
        self.exit_code = 5
        self.http_status = None
        self.server_code = None
        self.details = {"runId": run_id} if run_id else {}
        self.result = None


def server_code_of(value) -> str | None:
    code = value.get("code") if isinstance(value, dict) else None
    return code if isinstance(code, str) and CODE_PATTERN.fullmatch(code) else None


def error_from_response(response: "Response", *, code: str | None = None, message: str | None = None,
                        details: dict | None = None) -> CliError:
    """Map a non-2xx Studio response (section 3.1); `code` overrides the reported code (section 3.2)."""
    body = response.value if isinstance(response.value, dict) else {}
    server = server_code_of(body)
    status = response.status
    extra = {key: value for key, value in body.items()
             if key not in ("code", "message", "requestId") and len(json.dumps(value, default=str)) <= 8192}
    extra.update(details or {})
    extra["serverCode"] = server
    text = message or (body.get("message") if isinstance(body.get("message"), str) else None) or f"HTTP {status}"
    if code is not None:
        return CliError(code, text, http_status=status, server_code=server, details=extra)
    if server is not None and server in CODE_EXITS:
        return CliError(server, text, http_status=status, server_code=server, details=extra)
    if status in AUTH_STATUSES:
        return CliError("DX_AUTH_FAILED", text + " (" + AUTH_HINT + ")", http_status=status, server_code=server,
                        details=extra)
    if status in CLIENT_ERROR_STATUSES:
        return CliError(server or f"HTTP_{status}", text, exit_code=3, http_status=status, server_code=server,
                        details=extra)
    if status == 429 or (status is not None and status >= 500):
        return CliError(server or "DX_STUDIO_UNREACHABLE", text, exit_code=4, http_status=status,
                        server_code=server, details=extra)
    return CliError("DX_UNAVAILABLE", text, exit_code=4, http_status=status, server_code=server, details=extra)


# -- data root and credential location ----------------------------------------------------------------

def default_data_dir(environ=None) -> Path:
    """Studio's default root: `$XDG_DATA_HOME/xverse-studio`, else `~/.local/share/xverse-studio`."""
    environ = os.environ if environ is None else environ
    base = environ.get("XDG_DATA_HOME")
    if base and os.path.isabs(base):
        return Path(base) / "xverse-studio"
    return Path(environ.get("HOME") or str(Path.home())) / ".local" / "share" / "xverse-studio"


def data_root_key(data_dir) -> str:
    return hashlib.sha256(os.path.realpath(os.fspath(data_dir)).encode("utf-8")).hexdigest()[:16]


def credential_directory(explicit, data_dir, environ=None) -> Path:
    environ = os.environ if environ is None else environ
    if explicit:
        return Path(explicit)
    if environ.get("XVERSE_DX_LOCAL_CLIENT_DIR"):
        return Path(environ["XVERSE_DX_LOCAL_CLIENT_DIR"])
    state = environ.get("XDG_STATE_HOME") or os.path.join(environ.get("HOME") or str(Path.home()), ".local",
                                                           "state")
    return Path(state) / "xverse-studio-dx" / data_root_key(data_dir)


def strict_json(data: bytes):
    """JSON with duplicate keys, NaN/Infinity refused."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    def constant(_name):
        raise ValueError("non-finite number")

    return json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)


def read_credential(directory: Path, data_dir: Path | None) -> dict:
    """Section 4: O_NOFOLLOW, regular, owner euid, mode 0600, <= 4 KiB, exact schema, loopback base URL."""
    path = Path(directory) / CREDENTIAL_FILE
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        raise CliError("DX_CREDENTIAL_MISSING", f"No local client credential at {path}; start the launcher with "
                       "--local-client (and select the data root with --data-dir).") from None
    except OSError as error:
        raise CliError("DX_CREDENTIAL_UNSAFE", f"The local client credential {path} cannot be opened safely "
                       f"({error.strerror}).") from None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise CliError("DX_CREDENTIAL_UNSAFE", f"{path} must be a regular 0600 file owned by this user.")
        if info.st_size > MAX_CREDENTIAL_BYTES:
            raise CliError("DX_CREDENTIAL_UNSAFE", f"{path} exceeds {MAX_CREDENTIAL_BYTES} bytes.")
        data = os.read(descriptor, MAX_CREDENTIAL_BYTES + 1)
    finally:
        os.close(descriptor)
    try:
        value = strict_json(data)
    except (ValueError, UnicodeDecodeError):
        raise CliError("DX_CREDENTIAL_UNSAFE", f"{path} is not a valid credential document.") from None
    match = BASE_URL.fullmatch(value.get("baseUrl", "")) if isinstance(value, dict) and isinstance(
        value.get("baseUrl"), str) else None
    valid = (isinstance(value, dict) and set(value) == CREDENTIAL_KEYS
             and value["schemaVersion"] == CREDENTIAL_SCHEMA and match is not None
             and 1 <= int(match.group(1)) <= 65535 and value["host"] == "127.0.0.1:" + match.group(1)
             and isinstance(value["sessionCookie"], str) and SECRET.fullmatch(value["sessionCookie"])
             and isinstance(value["csrfToken"], str) and SECRET.fullmatch(value["csrfToken"])
             and isinstance(value["serverKey"], str) and re.fullmatch(r"[0-9a-f]{64}", value["serverKey"])
             and isinstance(value["expiresAt"], (int, float)) and not isinstance(value["expiresAt"], bool)
             and isinstance(value["dataRootKey"], str) and re.fullmatch(r"[0-9a-f]{16}", value["dataRootKey"])
             and isinstance(value["launcherInstanceId"], str)
             and re.fullmatch(r"[0-9a-f]{32}", value["launcherInstanceId"]))
    if not valid:
        raise CliError("DX_CREDENTIAL_UNSAFE", f"{path} does not match {CREDENTIAL_SCHEMA} with a loopback base URL.")
    if data_dir is not None and value["dataRootKey"] != data_root_key(data_dir):
        raise CliError("DX_CREDENTIAL_UNSAFE", f"{path} belongs to another data root than {data_dir}; select the "
                       "launcher's data root with --data-dir.")
    return value


# -- HTTP ----------------------------------------------------------------------------------------------

class Response:
    def __init__(self, status: int, headers: dict, data: bytes):
        self.status = status
        self.headers = headers
        self.data = data
        try:
            self.value = strict_json(data) if data else None
        except (ValueError, UnicodeDecodeError):
            self.value = None

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


class StudioClient:
    """Section 4 headers; on 401 re-read the credential once and retry the same request once.

    Successor r2 (review X5R2-01, erratum E-19): the launcher identity proof binds the TCP connection that
    carried it. Every authenticated request is sent on that same persistent HTTP/1.1 connection; when it is
    closed (by either side, after an error, after an idle period or when the peer has closed it) the next
    request opens a new connection and proves the listener again before any cookie or CSRF token is sent.
    `http.client`'s implicit reconnect is disabled (`auto_open = 0`), so no request leaves on an unproved
    connection."""

    def __init__(self, credential_dir: Path, data_dir: Path | None, *, timeout: float = REQUEST_TIMEOUT_SECONDS):
        self.credential_dir = Path(credential_dir)
        self.data_dir = data_dir
        self.timeout = timeout
        self.credential = read_credential(self.credential_dir, data_dir)
        self.rereads = 0
        self.proofs = 0           # identity proofs performed (one per connection)
        self._connection = None   # the proved connection, or None
        self._proved = None       # (host, serverKey, launcherInstanceId) proved on self._connection
        self._last_used = 0.0

    @property
    def host(self) -> str:
        return self.credential["host"]

    def _identity(self):
        return (self.credential["host"], self.credential["serverKey"], self.credential["launcherInstanceId"])

    def reload(self) -> None:
        self.credential = read_credential(self.credential_dir, self.data_dir)
        self.rereads += 1

    def close(self) -> None:
        """Drop the proved connection; the next request proves a new one."""
        connection, self._connection, self._proved = self._connection, None, None
        if connection is not None:
            connection.close()

    def _usable(self, identity) -> bool:
        connection = self._connection
        if connection is None or connection.sock is None or self._proved != identity:
            return False
        if time.monotonic() - self._last_used > IDLE_REPROVE_SECONDS:
            return False  # well below the server's keep-alive timeout: never race its idle close
        try:
            readable, _writable, _error = select.select([connection.sock], [], [], 0)
        except (OSError, ValueError):
            return False
        return not readable  # EOF (peer closed) or unsolicited bytes: never reuse

    def _open(self, host: str):
        connection = http.client.HTTPConnection("127.0.0.1", int(host.rsplit(":", 1)[1]), timeout=self.timeout)
        connection.auto_open = 0  # no silent reconnect to whatever listens on the port later
        try:
            connection.connect()
        except OSError as error:
            connection.close()
            raise TransportError(f"Studio is unreachable at {host} (connect: {type(error).__name__}).",
                                 details={"method": "GET", "path": "/dx/identity"}) from None
        return connection

    def verify_identity(self) -> None:
        """Erratum E-18 (review X5-02), E-19 (X5R2-01): before any cookie or CSRF token is sent on a
        connection, the listener at its other end must prove knowledge of the credential's per-launch
        serverKey for a fresh random challenge; a squatting process cannot, and receives nothing secret."""
        identity = self._identity()
        if self._usable(identity):
            return
        self.close()
        connection = self._open(identity[0])
        challenge = secrets.token_hex(32)
        try:
            response = self._exchange(connection, "GET", "/dx/identity?challenge=" + challenge, None, {},
                                      authenticated=False)
        except TransportError:
            connection.close()
            raise
        port = int(identity[0].rsplit(":", 1)[1])
        message = f"{IDENTITY_SCHEMA}\n{challenge}\n{port}\n{identity[2]}".encode("ascii")
        expected = hmac.new(bytes.fromhex(identity[1]), message, hashlib.sha256).hexdigest()
        value = response.value if isinstance(response.value, dict) else {}
        proof = value.get("proof")
        # Review X5R2-05: a proof of any other shape (non-ASCII text included) is unverified, never an
        # internal error; the comparison is made on ASCII bytes of the fixed 64-hex form.
        if (response.status != 200 or value.get("schemaVersion") != IDENTITY_SCHEMA
                or value.get("launcherInstanceId") != identity[2] or not isinstance(proof, str)
                or PROOF.fullmatch(proof) is None or not hmac.compare_digest(proof.encode("ascii"),
                                                                              expected.encode("ascii"))):
            connection.close()
            raise CliError("DX_STUDIO_UNVERIFIED", f"The process listening on {identity[0]} did not prove it is "
                           "the launcher that wrote the local client credential (a Studio started without "
                           "xverse-studio-dx --local-client cannot prove it either); no credential was sent. Start "
                           "xverse-studio-dx --local-client for this data root.",
                           http_status=response.status, server_code=server_code_of(response.value),
                           details={"serverCode": server_code_of(response.value)})
        if connection.sock is None:
            # The listener closed the proved connection: the proof cannot cover another one.
            raise TransportError(f"Studio at {identity[0]} closed the connection after proving its identity; "
                                 "no credential was sent.", details={"method": "GET", "path": "/dx/identity"})
        self.proofs += 1
        self._connection, self._proved = connection, identity

    def _exchange(self, connection, method, path, body, headers, *, authenticated):
        host = self.credential["host"]
        merged = {"Host": host, "Accept": "application/json", "x-studio-contract-version": CONTRACT_VERSION}
        if authenticated:
            merged.update({"Origin": "http://" + host, "Cookie": "studio_session=" + self.credential["sessionCookie"]})
            if method not in ("GET", "HEAD"):
                merged["x-csrf-token"] = self.credential["csrfToken"]
        payload = None
        if body is not None:
            payload = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            merged["Content-Type"] = "application/json"
        merged.update(headers or {})
        try:
            connection.request(method, path, body=payload, headers=merged)
            response = connection.getresponse()
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise TransportError(f"{method} {path}: response exceeds {MAX_RESPONSE_BYTES} bytes.")
            if not response.isclosed():
                connection.close()  # an unread remainder: the connection cannot carry another request
            self._last_used = time.monotonic()
            return Response(response.status, {key.lower(): value for key, value in response.getheaders()}, data)
        except (TransportError, OSError, http.client.HTTPException) as error:
            # Any transport failure ends the connection and its proof (review X5R2-01).
            connection.close()
            if connection is self._connection:
                self._connection, self._proved = None, None
            if isinstance(error, TransportError):
                raise
            raise TransportError(f"Studio is unreachable at {host} ({method} {path}: {type(error).__name__}).",
                                 details={"method": method, "path": path}) from None

    def _send(self, method, path, body, headers):
        self.verify_identity()
        return self._exchange(self._connection, method, path, body, headers, authenticated=True)

    def request(self, method: str, path: str, body=None, *, idempotency_key: str | None = None,
                if_match: int | None = None) -> Response:
        headers = {}
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        if if_match is not None:
            headers["If-Match"] = f'"{if_match}"'
        response = self._send(method, path, body, headers)
        if response.status != 401:
            return response
        self.reload()  # a relaunch writes another serverKey: _send proves the new identity before re-sending
        response = self._send(method, path, body, headers)
        if response.status == 401:
            raise CliError("DX_AUTH_FAILED", "Studio refused the local client credential twice; " + AUTH_HINT + ".",
                           http_status=401, server_code=server_code_of(response.value),
                           details={"serverCode": server_code_of(response.value)})
        return response

    def get(self, path: str) -> Response:
        return self.request("GET", path)

    def json(self, method: str, path: str, body=None, **kwargs):
        """The 2xx JSON value, or a mapped CliError."""
        response = self.request(method, path, body, **kwargs)
        if not response.ok:
            raise error_from_response(response)
        return response.value
