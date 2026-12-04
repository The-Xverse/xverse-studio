"""Developer session templates (contracts/debug-session.md section 6; D-DX16: DX-package code).

ASCII `bytes` constants rendered with the reused formal `execution.render_template` (the token set must
equal the supplied set; `*_PATH`/`*_DIRECTORY` values follow the path grammar, all others the value
grammar). Nothing here is executed by the backend: the rendered `run.resc` and `session.py` are
interpreted only by the enrolled Renode inside the owned sandbox.

`RSP_FILTER_SOURCE` is the forwarder's GDB Remote Serial Protocol filter (layer 2 of the MMIO policy).
It is written in the subset whose semantics are identical in Python 2.7 (Renode 1.17's embedded
IronPython 2.7.12) and CPython 3.13: `bytearray` packet data only, `int` arithmetic with `//`, explicit
hexadecimal parsing through a digit table, no `bytes`/`str` mixing, no f-strings, no `print`, no
`nonlocal`, no underscore digit separators; the caller passes the lock object. The same constant is
concatenated verbatim into `DEV_SESSION_DEBUG_PY` and executed by the tests under CPython (TT-7,
MM-06..MM-09) and inside the pinned Renode (MM-10).

The session scripts read only the four RAM mailbox words; aperture bounds appear only as decimal
integers inside the filter (TT-1, TT-2, TT-6).
"""

from __future__ import annotations

TOKENS_RESC = ("PLATFORM_PATH", "MODEL_PATH", "FIRMWARE_PATH", "SESSION_SCRIPT_PATH")
TOKENS_DEBUG_PY = ("OUTPUT_DIRECTORY", "SOCKET_PATH", "RUN_ID", "SNAPSHOT_ID", "SESSION_NONCE", "PLAN_DIGEST",
                   "INPUT_SEMANTIC_DIGEST", "INSTALLATION_DIGEST", "FIRMWARE_DIGEST", "MODEL_DIGEST",
                   "WATCHDOG_MILLISECONDS", "MMIO_POLICY")
TOKENS_RUN_PY = ("OUTPUT_DIRECTORY", "RUN_ID", "SNAPSHOT_ID", "SESSION_NONCE", "PLAN_DIGEST",
                 "INPUT_SEMANTIC_DIGEST", "INSTALLATION_DIGEST", "FIRMWARE_DIGEST", "MODEL_DIGEST",
                 "WATCHDOG_MILLISECONDS", "VIRTUAL_DURATION_SECONDS")

DEV_DEBUG_RESC = b"""\
:name: X-Verse developer session (debug, template v1)
mach create "m55-rtl-developer"
using sysbus
machine LoadPlatformDescription @%%PLATFORM_PATH%%
ip SimulationFilePathLinux @%%MODEL_PATH%%
sysbus LoadELF @%%FIRMWARE_PATH%%
machine StartGdbServer 3333 false
include @%%SESSION_SCRIPT_PATH%%
"""

DEV_RUN_RESC = b"""\
:name: X-Verse developer session (run, template v1)
mach create "m55-rtl-developer"
using sysbus
machine LoadPlatformDescription @%%PLATFORM_PATH%%
ip SimulationFilePathLinux @%%MODEL_PATH%%
sysbus LoadELF @%%FIRMWARE_PATH%%
include @%%SESSION_SCRIPT_PATH%%
"""

# --------------------------------------------------------------------------------------------------
# RSP filter: common Python 2.7 / 3.13 subset (debug-session.md section 6.3).
#
# RspFilter(lock, memory_rule) keeps the per-connection framing state. `client(data)` consumes bytes
# received from the debugger, `stub(data)` bytes received from the Renode stub; both take a bytearray
# and return a list of actions [kind, bytearray-or-None] with kind "stub" (send to the stub), "client"
# (send to the debugger through the single writer) or "close" (close the debugger connection). The
# lock passed in serializes every decision and must be re-entrant for the caller (the forwarder holds
# it while it performs the client writes, which makes the writer single).
# --------------------------------------------------------------------------------------------------
RSP_FILTER_SOURCE = """\
ACK = 43
NAK = 45
DOLLAR = 36
HASH = 35
ESCAPE = 125
INTERRUPT = 3
APERTURE_LOW = 1073741824
APERTURE_HIGH = 1073742080
ADDRESS_LIMIT = 4294967296
MAX_PACKET = 16384
MAX_DIGITS = 16
E01_REPLY = bytearray([36, 69, 48, 49, 35, 97, 54])
EMPTY_REPLY = bytearray([36, 35, 48, 48])
OK_REPLY = bytearray([36, 79, 75, 35, 57, 97])
ACK_BYTES = bytearray([43])


def _ascii(text):
    return bytearray([ord(character) for character in text])


HEX_DIGITS = {}
for _index in range(10):
    HEX_DIGITS[48 + _index] = _index
for _index in range(6):
    HEX_DIGITS[65 + _index] = 10 + _index
    HEX_DIGITS[97 + _index] = 10 + _index

EXACT = [_ascii(text) for text in ("!", "?", "g", "qC", "qfThreadInfo", "qsThreadInfo", "qOffsets", "qTStatus",
                                   "vCont?", "vMustReplyEmpty", "QStartNoAckMode", "qAttached", "qSupported",
                                   "qSymbol::")]
PREFIXES = [_ascii(text) for text in ("G", "p", "P", "c", "C", "s", "S", "H", "T", "Z0,", "Z1,", "Z2,", "Z3,",
                                      "Z4,", "z0,", "z1,", "z2,", "z3,", "z4,", "vCont;", "qSupported:",
                                      "qAttached:", "qThreadExtraInfo,", "qSymbol:", "qXfer:features:read:",
                                      "qXfer:threads:read:", "qXfer:memory-map:read:", "qRcmd,")]
NO_ACK_REQUEST = _ascii("QStartNoAckMode")
OK_PAYLOAD = _ascii("OK")
KILL = _ascii("k")
VKILL = _ascii("vKill;")
VRUN = _ascii("vRun;")
MEMORY_LETTERS = (109, 77, 120, 88)
WRITE_LETTERS = (77, 88)
DETACH = 68
RESTART = 82


def _starts(data, prefix):
    if len(data) < len(prefix):
        return False
    for position in range(len(prefix)):
        if data[position] != prefix[position]:
            return False
    return True


def _equal(data, other):
    return len(data) == len(other) and _starts(data, other)


def parse_memory(payload):
    # Strict grammar of debug-session.md 6.3 step 1. Returns [letter, address, length] or None.
    if len(payload) < 4 or payload[0] not in MEMORY_LETTERS:
        return None
    letter = payload[0]
    position = 1
    values = []
    for field in range(2):
        value = 0
        digits = 0
        while position < len(payload) and payload[position] in HEX_DIGITS:
            value = value * 16 + HEX_DIGITS[payload[position]]
            digits = digits + 1
            position = position + 1
        if digits < 1 or digits > MAX_DIGITS:
            return None
        values.append(value)
        if field == 0:
            if position >= len(payload) or payload[position] != 44:
                return None
            position = position + 1
    if letter in WRITE_LETTERS:
        if position >= len(payload) or payload[position] != 58:
            return None
    elif position != len(payload):
        return None
    return [letter, values[0], values[1]]


def memory_allowed(payload):
    # Steps 1-3: grammar, 32-bit normalization, aperture intersection.
    parsed = parse_memory(payload)
    if parsed is None:
        return False
    address = parsed[1]
    length = parsed[2]
    if address >= ADDRESS_LIMIT or length >= ADDRESS_LIMIT or address + length > ADDRESS_LIMIT:
        return False
    if length > 0 and address < APERTURE_HIGH and address + length > APERTURE_LOW:
        return False
    return True


def packet_allowed(payload):
    for exact in EXACT:
        if _equal(payload, exact):
            return True
    for prefix in PREFIXES:
        if _starts(payload, prefix):
            return True
    return False


class RspFilter(object):
    def __init__(self, lock, memory_rule):
        self.lock = lock
        self.memory_rule = memory_rule
        self.no_ack = False
        self.awaiting_ok = False
        self.swallow = 0
        self.pending = None
        self.refused_mmio = 0
        self.unsupported = 0
        self.last_unsupported = None
        self.closed = False
        self._client_state = 0
        self._client_escape = False
        self._client_raw = bytearray()
        self._client_payload = bytearray()
        self._client_checksum = 0
        self._stub_state = 0
        self._stub_escape = False
        self._stub_payload = bytearray()
        self._stub_checksum = 0

    def _emit(self, actions, kind, data):
        if len(actions) > 0 and actions[-1][0] == kind and kind != "close":
            actions[-1][1].extend(data)
        else:
            actions.append([kind, bytearray(data)])

    def _inject(self, actions, reply):
        if not self.no_ack:
            self._emit(actions, "client", ACK_BYTES)
            self.swallow = self.swallow + 1
        self._emit(actions, "client", reply)
        self.pending = bytearray(reply)

    def _close(self, actions):
        self.closed = True
        actions.append(["close", None])

    def _packet(self, actions, raw, payload):
        self.pending = None
        self.swallow = 0
        if len(payload) > 0 and payload[0] in MEMORY_LETTERS:
            if self.memory_rule and not memory_allowed(payload):
                self.refused_mmio = self.refused_mmio + 1
                self._inject(actions, E01_REPLY)
            else:
                self._emit(actions, "stub", raw)
            return
        if _equal(payload, KILL):
            if not self.no_ack:
                self._emit(actions, "client", ACK_BYTES)
            self._close(actions)
            return
        if _starts(payload, VKILL):
            if not self.no_ack:
                self._emit(actions, "client", ACK_BYTES)
            self._emit(actions, "client", OK_REPLY)
            self._close(actions)
            return
        if (len(payload) > 0 and payload[0] == RESTART) or _starts(payload, VRUN):
            self._inject(actions, E01_REPLY)
            return
        if len(payload) > 0 and payload[0] == DETACH:
            self._emit(actions, "stub", raw)
            return
        if packet_allowed(payload):
            if _equal(payload, NO_ACK_REQUEST):
                self.awaiting_ok = True
            self._emit(actions, "stub", raw)
            return
        self.unsupported = self.unsupported + 1
        self.last_unsupported = bytearray(payload[0:24])
        self._inject(actions, EMPTY_REPLY)

    def client(self, data):
        actions = []
        self.lock.acquire()
        try:
            for value in data:
                if self.closed:
                    break
                state = self._client_state
                if state == 0:
                    if value == DOLLAR:
                        self._client_state = 1
                        self._client_escape = False
                        self._client_raw = bytearray([value])
                        self._client_payload = bytearray()
                    elif value == ACK:
                        self.pending = None
                        if self.swallow > 0:
                            self.swallow = self.swallow - 1
                        else:
                            self._emit(actions, "stub", bytearray([value]))
                    elif value == NAK:
                        if self.pending is not None:
                            self._emit(actions, "client", self.pending)
                        else:
                            self._emit(actions, "stub", bytearray([value]))
                    elif value == INTERRUPT:
                        self._emit(actions, "stub", bytearray([value]))
                elif state == 1:
                    self._client_raw.append(value)
                    if self._client_escape:
                        self._client_payload.append(value ^ 32)
                        self._client_escape = False
                    elif value == ESCAPE:
                        self._client_escape = True
                    elif value == HASH:
                        self._client_state = 2
                        self._client_checksum = 2
                    else:
                        self._client_payload.append(value)
                    if self._client_state == 1 and len(self._client_raw) - 1 > MAX_PACKET:
                        self._close(actions)
                else:
                    self._client_raw.append(value)
                    self._client_checksum = self._client_checksum - 1
                    if self._client_checksum == 0:
                        self._client_state = 0
                        self._packet(actions, self._client_raw, self._client_payload)
        finally:
            self.lock.release()
        return actions

    def stub(self, data):
        actions = []
        self.lock.acquire()
        try:
            if not self.closed:
                self._emit(actions, "client", data)
            for value in data:
                state = self._stub_state
                if state == 0:
                    if value == DOLLAR:
                        self._stub_state = 1
                        self._stub_escape = False
                        self._stub_payload = bytearray()
                elif state == 1:
                    if self._stub_escape:
                        self._stub_payload.append(value ^ 32)
                        self._stub_escape = False
                    elif value == ESCAPE:
                        self._stub_escape = True
                    elif value == HASH:
                        self._stub_state = 2
                        self._stub_checksum = 2
                    elif len(self._stub_payload) <= MAX_PACKET:
                        self._stub_payload.append(value)
                else:
                    self._stub_checksum = self._stub_checksum - 1
                    if self._stub_checksum == 0:
                        self._stub_state = 0
                        if self.awaiting_ok:
                            self.awaiting_ok = False
                            if _equal(self._stub_payload, OK_PAYLOAD):
                                self.no_ack = True
        finally:
            self.lock.release()
        return actions
"""

# --------------------------------------------------------------------------------------------------
# Shared IronPython prologue: constants, publication, bounded session log, JSON builders.
# --------------------------------------------------------------------------------------------------
_PROLOGUE = """\
import System
from System.IO import File, FileInfo
from System.Threading import Thread, ThreadStart

_WATCH = System.Diagnostics.Stopwatch.StartNew()
_POLL_MILLISECONDS = 10
_STOP_MAXIMUM_BYTES = 1024
_LOG_MAXIMUM_BYTES = 65536

_DIRECTORY = "%%OUTPUT_DIRECTORY%%/"
_RUN_ID = "%%RUN_ID%%"
_SNAPSHOT_ID = "%%SNAPSHOT_ID%%"
_SESSION_NONCE = "%%SESSION_NONCE%%"
_PLAN_DIGEST = "%%PLAN_DIGEST%%"
_INPUT_SEMANTIC_DIGEST = "%%INPUT_SEMANTIC_DIGEST%%"
_INSTALLATION_DIGEST = "%%INSTALLATION_DIGEST%%"
_FIRMWARE_DIGEST = "%%FIRMWARE_DIGEST%%"
_MODEL_DIGEST = "%%MODEL_DIGEST%%"
_WATCHDOG_MILLISECONDS = %%WATCHDOG_MILLISECONDS%%

_BUS = monitor.Machine.SystemBus


def _log(text):
    try:
        path = _DIRECTORY + "session.log"
        size = 0
        if File.Exists(path):
            size = FileInfo(path).Length
        line = str(text)[:240] + "\\n"
        if size + len(line) <= _LOG_MAXIMUM_BYTES:
            File.AppendAllText(path, line)
    except Exception:
        pass


def _string(name, value):
    return '"' + name + '":"' + value + '"'


def _number(name, value):
    return '"' + name + '":' + str(value)


def _object(members):
    return "{" + ",".join([text for name, text in sorted(members)]) + "}"


def _publish(name, text):
    temporary = _DIRECTORY + name + ".tmp"
    File.WriteAllText(temporary, text)
    File.Move(temporary, _DIRECTORY + name, True)


def _identity():
    return [("firmwareDigest", _string("firmwareDigest", _FIRMWARE_DIGEST)),
            ("modelDigest", _string("modelDigest", _MODEL_DIGEST)),
            ("runId", _string("runId", _RUN_ID)),
            ("sessionNonce", _string("sessionNonce", _SESSION_NONCE)),
            ("snapshotId", _string("snapshotId", _SNAPSHOT_ID))]


def _publish_ready(kind, socket):
    _publish("ready.json", _object(_identity() + [
        ("inputSemanticDigest", _string("inputSemanticDigest", _INPUT_SEMANTIC_DIGEST)),
        ("installationDigest", _string("installationDigest", _INSTALLATION_DIGEST)),
        ("planDigest", _string("planDigest", _PLAN_DIGEST)),
        ("schemaVersion", _string("schemaVersion", "xverse.dx-ready/1.0")),
        ("sessionKind", _string("sessionKind", kind)),
        ("socket", _string("socket", socket) if socket is not None else '"socket":null'),
    ]))


def _u32(value):
    return long(value) & 0xFFFFFFFF


def _publish_observation(phase):
    # The four RAM mailbox words; nothing else is ever read by this script.
    words = [("verdictWord", _number("verdictWord", _u32(_BUS.ReadDoubleWord(0x20000000)))),
             ("irqCount", _number("irqCount", _u32(_BUS.ReadDoubleWord(0x20000004)))),
             ("mailboxResult", _number("mailboxResult", _u32(_BUS.ReadDoubleWord(0x20000008)))),
             ("stage", _number("stage", _u32(_BUS.ReadDoubleWord(0x2000000C))))]
    _publish("observation.json", _object(_identity() + [
        ("phase", _string("phase", phase)),
        ("schemaVersion", _string("schemaVersion", "xverse.dx-observation/1.0")),
        ("words", '"words":' + _object(words)),
    ]))


def _expected_stop():
    return _object([("runId", _string("runId", _RUN_ID)),
                    ("schemaVersion", _string("schemaVersion", "xverse.dx-stop/1.0")),
                    ("sessionNonce", _string("sessionNonce", _SESSION_NONCE))])


def _stop_received(expected):
    path = _DIRECTORY + "stop.json"
    if not File.Exists(path):
        return False
    try:
        if FileInfo(path).Length > _STOP_MAXIMUM_BYTES:
            return False
        return File.ReadAllText(path) == expected
    except Exception:
        return False


def _quit():
    _log("phase quit")
    monitor.Parse("quit")
"""

_DEBUG_BODY = """\
import clr
clr.AddReference("System")
clr.AddReference("System.Net.Sockets")
clr.AddReference("System.Net.Primitives")
from System.Net import IPAddress, IPEndPoint
from System.Net.Sockets import (AddressFamily, ProtocolType, Socket, SocketFlags, SocketShutdown, SocketType,
                                UnixDomainSocketEndPoint)

_SOCKET_PATH = "%%SOCKET_PATH%%"
_MEMORY_RULE = "%%MMIO_POLICY%%" != "allow"  # fail closed: only the explicit opt-in relays aperture reads
_STUB_PORT = 3333
_NO_FLAGS = getattr(SocketFlags, "None")


class _MonitorLock(object):
    # Re-entrant .NET monitor: the forwarder holds it while it writes the client socket.
    def __init__(self):
        self._token = System.Object()

    def acquire(self):
        System.Threading.Monitor.Enter(self._token)

    def release(self):
        System.Threading.Monitor.Exit(self._token)


_LOCK = _MonitorLock()
_STATE = {"sequence": 0, "attached": False, "detached": False, "rejected": 0, "filter": None, "families": {},
          "pending": False, "published": 0, "flushing": False}
_PUBLISH_INTERVAL_MS = 50
_COUNTER_LIMIT = 1000000
_FAMILY = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ:;?"


def _log_unsupported(flt):
    # Diagnostics only: the packet family (letters, ':', ';', '?'; never an address) once per family.
    data = flt.last_unsupported
    if data is None:
        return
    name = ""
    for value in data:
        if chr(value) not in _FAMILY:
            break
        name = name + chr(value)
    if name and name not in _STATE["families"] and len(_STATE["families"]) < 32:
        _STATE["families"][name] = 1
        _log("forwarder answered an unsupported packet family: " + name)


def _publish_attach(state):
    # Counters saturate at the marker bound (review X6-08) instead of making the marker invalid. Once the
    # connection ended nothing republishes `attached` (review X6R2-01); every test-and-set is under _LOCK.
    _LOCK.acquire()
    try:
        if state == "attached" and _STATE["detached"]:
            return
        flt = _STATE["filter"]
        _STATE["sequence"] = _STATE["sequence"] + 1
        _STATE["pending"] = False
        _STATE["published"] = System.Environment.TickCount64
        _publish("attach.json", _object([
            ("refusedMmio", _number("refusedMmio", min(flt.refused_mmio if flt is not None else 0,
                                                       _COUNTER_LIMIT))),
            ("rejected", _number("rejected", min(_STATE["rejected"], _COUNTER_LIMIT))),
            ("runId", _string("runId", _RUN_ID)),
            ("schemaVersion", _string("schemaVersion", "xverse.dx-attach/1.0")),
            ("sequence", _number("sequence", _STATE["sequence"])),
            ("sessionNonce", _string("sessionNonce", _SESSION_NONCE)),
            ("state", _string("state", state)),
            ("unsupported", _number("unsupported", min(flt.unsupported if flt is not None else 0,
                                                       _COUNTER_LIMIT))),
        ]))
    finally:
        _LOCK.release()


def _to_array(data):
    return System.Array[System.Byte]([int(value) for value in data])


def _send_all(sock, data):
    array = _to_array(data)
    offset = 0
    while offset < len(array):
        offset = offset + sock.Send(array, offset, len(array) - offset, _NO_FLAGS)


def _close(sock):
    try:
        sock.Shutdown(SocketShutdown.Both)
    except Exception:
        pass
    try:
        sock.Close()
    except Exception:
        pass


def _end_connection(client, stub):
    _LOCK.acquire()
    try:
        first = not _STATE["detached"]
        _STATE["detached"] = True
    finally:
        _LOCK.release()
    _close(client)
    _close(stub)
    if first:
        _log("forwarder detached")
        _publish_attach("detached")


def _execute(actions, client, stub):
    # Runs with _LOCK held: the only writer of the client socket.
    for kind, data in actions:
        if kind == "client":
            _send_all(client, data)
        elif kind == "stub":
            _send_all(stub, data)
        else:
            return False
    return True


def _flush_attach():
    System.Threading.Thread.Sleep(_PUBLISH_INTERVAL_MS)
    _LOCK.acquire()
    try:
        _STATE["flushing"] = False
        if _STATE["pending"] and not _STATE["detached"]:
            _publish_attach("attached")
    finally:
        _LOCK.release()


def _counters_changed():
    # Rate-limited re-publication of counter-only changes (review X6-08), decided under _LOCK (X6R2-01).
    _LOCK.acquire()
    try:
        _STATE["pending"] = True
        if _STATE["detached"]:
            return
        if System.Environment.TickCount64 - _STATE["published"] >= _PUBLISH_INTERVAL_MS:
            _publish_attach("attached")
        elif not _STATE["flushing"]:
            _STATE["flushing"] = True
            _start(_flush_attach)
    finally:
        _LOCK.release()


def _pump(source, client, stub, from_client):
    flt = _STATE["filter"]
    buffer = System.Array.CreateInstance(System.Byte, 65536)
    try:
        while True:
            count = source.Receive(buffer)
            if count <= 0:
                break
            data = bytearray([int(buffer[index]) for index in range(count)])
            _LOCK.acquire()
            try:
                before = (flt.refused_mmio, flt.unsupported)
                actions = flt.client(data) if from_client else flt.stub(data)
                keep = _execute(actions, client, stub)
                changed = before != (flt.refused_mmio, flt.unsupported)
            finally:
                _LOCK.release()
            if changed:
                _log_unsupported(flt)
                # Counter-only changes: at most one publish per 50 ms, a deferred one flushed within 50 ms;
                # state changes and the final detach always publish.
                _counters_changed()
            if not keep:
                break
    except Exception as error:
        _log("forwarder pump ended: " + type(error).__name__)
    _end_connection(client, stub)


def _listen():
    listener = Socket(AddressFamily.Unix, SocketType.Stream, ProtocolType.Unspecified)
    listener.Bind(UnixDomainSocketEndPoint(_SOCKET_PATH))
    File.SetUnixFileMode(_SOCKET_PATH, System.IO.UnixFileMode.UserRead | System.IO.UnixFileMode.UserWrite)
    listener.Listen(1)
    _log("forwarder listening")
    return listener


def _accept(listener):
    while True:
        client = listener.Accept()
        if _STATE["attached"]:
            _close(client)
            _LOCK.acquire()
            try:
                _STATE["rejected"] = _STATE["rejected"] + 1
                state = "detached" if _STATE["detached"] else "attached"
            finally:
                _LOCK.release()
            _log("forwarder rejected a connection")
            _publish_attach(state)
            continue
        stub = Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp)
        stub.Connect(IPEndPoint(IPAddress.Loopback, _STUB_PORT))
        _STATE["filter"] = RspFilter(_LOCK, _MEMORY_RULE)
        _STATE["attached"] = True
        _log("forwarder attached")
        _publish_attach("attached")
        _start(lambda c=client, s=stub: _pump(c, c, s, True))
        _start(lambda c=client, s=stub: _pump(s, c, s, False))


def _guarded(function, name):
    def run():
        try:
            function()
        except Exception as error:
            _log(name + " failed: " + type(error).__name__)
    return run


def _start(function):
    thread = Thread(ThreadStart(_guarded(function, getattr(function, "__name__", "thread"))))
    thread.IsBackground = True
    thread.Start()


def _stop_wait():
    expected = _expected_stop()
    while True:
        if _WATCH.ElapsedMilliseconds >= _WATCHDOG_MILLISECONDS:
            _log("watchdog expired")
            break
        if _stop_received(expected):
            _log("stop marker received")
            try:
                _publish_observation("at-stop")
            except Exception as error:
                _log("observation failed: " + type(error).__name__)
            break
        System.Threading.Thread.Sleep(_POLL_MILLISECONDS)
    _quit()


_log("phase script-start debug")
_LISTENER = _listen()
_start(lambda: _accept(_LISTENER))
_publish_ready("debug", "gdb.sock")
_log("phase ready")
_start(_stop_wait)
"""

_RUN_BODY = """\
_VIRTUAL_DURATION_SECONDS = "%%VIRTUAL_DURATION_SECONDS%%"


class _WatchdogExpired(Exception):
    pass


def _check_watchdog():
    if _WATCH.ElapsedMilliseconds >= _WATCHDOG_MILLISECONDS:
        raise _WatchdogExpired()


def _main():
    _log("phase script-start run")
    _publish_ready("run", None)
    _log("phase ready")
    _check_watchdog()
    if not monitor.Parse('emulation RunFor "' + _VIRTUAL_DURATION_SECONDS + '"'):
        raise Exception("RunFor failed")
    _check_watchdog()
    _publish_observation("after-run")
    _log("phase observation")
    expected = _expected_stop()
    while True:
        _check_watchdog()
        if _stop_received(expected):
            _log("stop marker received")
            return
        System.Threading.Thread.Sleep(_POLL_MILLISECONDS)


try:
    _main()
except _WatchdogExpired:
    _log("watchdog expired")
except Exception as error:
    _log("run script failed: " + type(error).__name__)
finally:
    _quit()
"""

DEV_SESSION_DEBUG_PY = ("# X-Verse developer session script (debug, template v1).\n" + _PROLOGUE + "\n\n"
                        + "# -- RSP filter (RSP_FILTER_SOURCE, verbatim) --\n" + RSP_FILTER_SOURCE + "\n\n"
                        + "# -- forwarder --\n" + _DEBUG_BODY).encode("ascii")
DEV_SESSION_RUN_PY = ("# X-Verse developer session script (run, template v1).\n" + _PROLOGUE + "\n\n"
                      + _RUN_BODY).encode("ascii")

TEMPLATES = {
    "DEV_DEBUG_RESC": (DEV_DEBUG_RESC, TOKENS_RESC),
    "DEV_RUN_RESC": (DEV_RUN_RESC, TOKENS_RESC),
    "DEV_SESSION_DEBUG_PY": (DEV_SESSION_DEBUG_PY, TOKENS_DEBUG_PY),
    "DEV_SESSION_RUN_PY": (DEV_SESSION_RUN_PY, TOKENS_RUN_PY),
}
