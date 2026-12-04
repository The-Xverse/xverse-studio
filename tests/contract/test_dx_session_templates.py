"""DX-T006 TT-1..TT-7 and MM-06..MM-09: session templates and the RSP filter under CPython.

contracts/debug-session.md sections 6 and 9. `RSP_FILTER_SOURCE` is executed here from the very constant
that is concatenated into the debug session script; MM-10 runs the same corpora inside the pinned Renode.

MM-08 differential model: the Renode 1.17 stub (renode-infrastructure `cd4b002aac2398994c4a61a34a8b31b5700facf2`,
the submodule of renode `f1dd1b4af`) parses memory packets in
`src/Emulator/Main/Utilities/GDB/Command.cs::HandleArgumentNotResolved` (substring up to the separator,
`ulong.Parse(value, NumberStyles.HexNumber)` / `uint.Parse` for the `M`/`X` length), with the mnemonic matched
by longest prefix (`PacketData.MatchMnemonicFromList`), `}` escapes decoded by `PacketData.AddByte`, and
`ReadMemoryCommand.Execute` (`m`: address `,` length) / `WriteDataToMemoryCommand` (`M`/`X`: address `,`
length `:` data). `NumberStyles.HexNumber` admits leading/trailing white space and any number of hexadecimal
digits whose value fits the type; no sign and no `0x` prefix. `stub_accepts` below models exactly that.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import threading

import pytest

from dx_native import SESSION_STREAM, corpus, mm10_corpus, packet

from xverse_studio.providers.renode_verilator.execution import render_template
from xverse_studio_dx.provider import session_templates as T

SDX = Path(__file__).resolve().parents[2] / "services/studio-api/src/xverse_studio_dx"
DEV = SDX / "provider"
RAM_WORDS = {0x20000000, 0x20000004, 0x20000008, 0x2000000C}
APERTURE = (0x40000000, 0x40000100)
TEMPLATE_TOKENS = {"DEV_DEBUG_RESC": {"PLATFORM_PATH", "MODEL_PATH", "FIRMWARE_PATH", "SESSION_SCRIPT_PATH"},
                   "DEV_RUN_RESC": {"PLATFORM_PATH", "MODEL_PATH", "FIRMWARE_PATH", "SESSION_SCRIPT_PATH"},
                   "DEV_SESSION_DEBUG_PY": {"OUTPUT_DIRECTORY", "SOCKET_PATH", "RUN_ID", "SNAPSHOT_ID",
                                            "SESSION_NONCE", "PLAN_DIGEST", "INPUT_SEMANTIC_DIGEST",
                                            "INSTALLATION_DIGEST", "FIRMWARE_DIGEST", "MODEL_DIGEST",
                                            "WATCHDOG_MILLISECONDS", "MMIO_POLICY"},
                   "DEV_SESSION_RUN_PY": {"OUTPUT_DIRECTORY", "RUN_ID", "SNAPSHOT_ID", "SESSION_NONCE", "PLAN_DIGEST",
                                          "INPUT_SEMANTIC_DIGEST", "INSTALLATION_DIGEST", "FIRMWARE_DIGEST",
                                          "MODEL_DIGEST", "WATCHDOG_MILLISECONDS", "VIRTUAL_DURATION_SECONDS"}}


def filter_namespace():
    namespace = {}
    exec(compile(T.RSP_FILTER_SOURCE, "RSP_FILTER_SOURCE", "exec"), namespace)  # noqa: S102 - the test executes it
    return namespace


NS = filter_namespace()


def new_filter(memory_rule=True):
    return NS["RspFilter"](threading.RLock(), memory_rule)


def decisions(flt, chunks):
    """Merged decision record of a client byte stream: stub bytes, client bytes, close, counters."""
    stub, client, closed = bytearray(), bytearray(), False
    for chunk in chunks:
        for kind, data in flt.client(bytearray(chunk)):
            if kind == "stub":
                stub.extend(data)
            elif kind == "client":
                client.extend(data)
            else:
                closed = True
    return bytes(stub), bytes(client), closed, flt.refused_mmio, flt.unsupported


# -- TT ---------------------------------------------------------------------------------------------

def test_tt1_no_aperture_integer_constant_in_any_dev_module():
    for path in sorted(DEV.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(), str(path))):
            if isinstance(node, ast.Constant) and type(node.value) is int:
                assert not APERTURE[0] <= node.value <= 0x400000FF, (path, node.value)


def test_tt2_read_double_word_only_on_the_four_ram_words():
    for name, (template, _tokens) in T.TEMPLATES.items():
        text = template.decode("ascii")
        arguments = re.findall(r"ReadDoubleWord\(([^)]*)\)", text)
        for argument in arguments:
            assert int(argument, 0) in RAM_WORDS, (name, argument)
    debug = T.DEV_SESSION_DEBUG_PY.decode()
    assert sorted(int(a, 0) for a in re.findall(r"ReadDoubleWord\(([^)]*)\)", debug)) == sorted(RAM_WORDS)


def test_tt3_token_sets_equal_the_contract():
    for name, (template, tokens) in T.TEMPLATES.items():
        assert set(re.findall(r"%%([A-Z_]+)%%", template.decode("ascii"))) == TEMPLATE_TOKENS[name] == set(tokens)


def test_tt4_session_scripts_start_no_process_and_import_no_os():
    for template in (T.DEV_SESSION_DEBUG_PY, T.DEV_SESSION_RUN_PY):
        text = template.decode("ascii")
        for forbidden in ("import os", "subprocess", "System.Diagnostics.Process"):
            assert forbidden not in text


def test_tt5_gdb_server_only_in_the_debug_resc():
    assert T.DEV_DEBUG_RESC.decode().count("machine StartGdbServer 3333 false") == 1
    assert "StartGdbServer" not in T.DEV_RUN_RESC.decode()
    assert T.DEV_DEBUG_RESC.replace(b"machine StartGdbServer 3333 false\n", b"").replace(b"debug,", b"run,") == \
        T.DEV_RUN_RESC


def test_tt6_read_double_word_appears_only_in_session_templates():
    for path in sorted(SDX.rglob("*.py")):
        if path.name != "session_templates.py":
            assert "ReadDoubleWord" not in path.read_text(), path


def test_tt7_filter_source_is_in_the_common_subset():
    tree = ast.parse(T.RSP_FILTER_SOURCE)
    for node in ast.walk(tree):
        assert not isinstance(node, (ast.Div, ast.JoinedStr, ast.Nonlocal)), node
        if isinstance(node, ast.Constant):
            assert not isinstance(node.value, bytes), node.value
        if isinstance(node, ast.Name):
            assert node.id not in ("bytes", "print", "str", "exec", "eval"), node.id
    assert "_" not in "".join(re.findall(r"\b\d[\d_]*\b", T.RSP_FILTER_SOURCE))
    assert T.RSP_FILTER_SOURCE in T.DEV_SESSION_DEBUG_PY.decode()
    assert NS["E01_REPLY"] == bytearray(b"$E01#a6") and NS["EMPTY_REPLY"] == bytearray(b"$#00")
    assert NS["OK_REPLY"] == bytearray(b"$OK#9a")
    assert (NS["APERTURE_LOW"], NS["APERTURE_HIGH"]) == (1073741824, 1073742080)


def test_tt_templates_render_with_the_reused_formal_renderer():
    values = {name: "/x/y" for name in TEMPLATE_TOKENS["DEV_DEBUG_RESC"]}
    assert b"@/x/y" in render_template(T.DEV_DEBUG_RESC, values)


# -- MM-06 .. MM-09 ---------------------------------------------------------------------------------

def test_mm06_split_at_every_byte_boundary_equals_the_unsplit_stream():
    stream = b"".join(SESSION_STREAM)
    reference = decisions(new_filter(), [stream])
    assert reference[3] == 2 and reference[4] == 1
    for cut in range(1, len(stream)):
        assert decisions(new_filter(), [stream[:cut], stream[cut:]]) == reference, cut
    assert decisions(new_filter(), [bytes([value]) for value in stream]) == reference
    # No-ack mode: after the stub's OK no acks are injected or swallowed.
    flt = new_filter()
    flt.client(bytearray(packet(b"QStartNoAckMode")))
    flt.stub(bytearray(b"+" + packet(b"OK")))
    assert flt.no_ack is True
    assert decisions(flt, [packet(b"m40000000,4")])[1] == b"$E01#a6"


@pytest.mark.parametrize("payload,expected", [
    (b"m40000010", "refused"), (b"m4000,", "refused"), (b"m 40000010,4", "refused"), (b"m+4,4", "refused"),
    (b"m40000010,4,", "refused"), (b"m" + b"1" * 17 + b",4", "refused"), (b"m100000000,4", "refused"),
    (b"mfffffffc,8", "refused"), (b"M40000010,4:00000000", "refused"), (b"X40000000,0:", "relayed"),
    (b"m20000000,4", "relayed"), (b"M20000000,4:01020304", "relayed"), (b"x20000000,4", "relayed"),
    (b"m3ffffffc,4", "relayed"), (b"m40000100,4", "relayed"), (b"m400000ff,1", "refused"),
    (b"R00", "refused-restart"), (b"vRun;", "refused-restart")])
def test_mm07_memory_and_restart_packets(payload, expected):
    flt = new_filter()
    stub, client, closed, refused, _unsupported = decisions(flt, [packet(payload)])
    if expected == "relayed":
        assert stub == packet(payload) and client == b"" and refused == 0
    else:
        assert stub == b"" and client == b"+$E01#a6" and not closed
        assert refused == (1 if expected == "refused" else 0)
    # The client's ack of an injected reply is swallowed; an ack of a stub reply is relayed.
    assert decisions(flt, [b"+"])[0] == (b"+" if expected == "relayed" else b"")


def test_mm07_kill_vkill_and_nak_resend():
    stub, client, closed, _r, _u = decisions(new_filter(), [packet(b"k")])
    assert (stub, client, closed) == (b"", b"+", True)
    stub, client, closed, _r, _u = decisions(new_filter(), [packet(b"vKill;1")])
    assert (stub, client, closed) == (b"", b"+$OK#9a", True)
    flt = new_filter()
    decisions(flt, [packet(b"m40000010,4")])
    stub, client, _closed, _r, _u = decisions(flt, [b"-"])
    assert stub == b"" and client == b"$E01#a6"
    assert decisions(flt, [b"+"])[0] == b""
    assert decisions(flt, [b"-"])[0] == b"-"  # no pending injected reply: relayed


def stub_accepts(payload: bytes):
    """Model of the Renode 1.17 stub parser (module docstring); (address, length) or None."""
    data = bytes(payload)
    letter = chr(data[0])
    text = data[1:].decode("latin-1")

    def hex_number(value, bits):
        stripped = value.strip(" \t\n\r\v\f")
        if not stripped or not re.fullmatch(r"[0-9A-Fa-f]+", stripped):
            return None
        number = int(stripped, 16)
        return number if number < (1 << bits) else None

    if letter in "mx":
        address, separator, length = text.partition(",")
        if not separator:
            return None
        a, n = hex_number(address, 64), hex_number(length, 64)
    elif letter in "MX":
        address, separator, rest = text.partition(",")
        length, colon, _data = rest.partition(":")
        if not separator or not colon:
            return None
        a, n = hex_number(address, 64), hex_number(length, 32)
    else:
        return None
    return None if a is None or n is None else (a, n)


def test_mm08_every_relayed_memory_packet_is_accepted_by_the_stub_with_the_same_range():
    inputs = corpus()
    assert len(inputs) >= 200
    relayed = 0
    for payload in inputs:
        flt = new_filter(memory_rule=True)
        stub, _client, _closed, _refused, _u = decisions(flt, [packet(payload)])
        if not stub:
            continue
        relayed += 1
        parsed = NS["parse_memory"](bytearray(payload))
        model = stub_accepts(payload)
        assert model is not None, payload
        assert (parsed[1], parsed[2]) == model, payload
        a, n = model
        assert a + n <= 1 << 32 and (n == 0 or a + n <= APERTURE[0] or a >= APERTURE[1]), payload
    assert relayed >= 50


@pytest.mark.parametrize("payload", [b"qCRC:40000000,100", b"qSearch:memory:40000000;100;00",
                                     b"vFile:open:2f6574632f706173737764,0,0", b"Qfoo", b"j", b"vAttach;1",
                                     b"QPassSignals:0e", b"qGetTLSAddr:1,0,0", b"qCRC", b"qCx"])
def test_mm09_unknown_families_get_the_empty_reply_and_g_still_relays(payload):
    flt = new_filter()
    stub, client, closed, _refused, unsupported = decisions(flt, [packet(payload)])
    assert stub == b"" and client == b"+$#00" and not closed and unsupported == 1
    assert decisions(flt, [b"+", packet(b"g")])[0] == packet(b"g")


def test_mm_oversized_packet_closes_the_connection():
    flt = new_filter()
    _stub, _client, closed, _r, _u = decisions(flt, [b"$" + b"q" * 16385])
    assert closed


def test_mm10_corpus_is_json_serializable():
    json.dumps([[mode, [chunk.hex() for chunk in chunks]] for mode, chunks in mm10_corpus()])


def test_r1_x6_05_mmio_rule_fails_closed_for_any_value_but_allow():
    from xverse_studio_dx.provider import session_templates

    source = session_templates.DEV_SESSION_DEBUG_PY
    source = source.decode() if isinstance(source, bytes) else source
    assert '_MEMORY_RULE = "%%MMIO_POLICY%%" != "allow"' in source
    for value, refuse in (("refuse", True), ("allow", False), ("Allow", True), ("", True), ("bogus", True)):
        assert eval('"%%MMIO_POLICY%%" != "allow"'.replace("%%MMIO_POLICY%%", value)) is refuse


def test_r2_x6r2_03_render_refuses_an_mmio_value_outside_refuse_allow(tmp_path):
    from xverse_studio_dx.provider import session as session_module

    run = session_module.DevRun.__new__(session_module.DevRun)
    run.kind = "debug"
    run.session = {"kind": "debug", "mmioDebuggerReads": "bogus", "leaseSeconds": 60}
    run.identity = {key: "x" for key in ("runId", "snapshotId", "sessionNonce", "planDigest", "inputSemanticDigest",
                                         "installationDigest", "firmwareDigest", "modelDigest")}
    run.staged = {"ip": tmp_path / "m", "firmware": tmp_path / "f"}
    run.socket_directory = tmp_path / "s"
    with pytest.raises(session_module.RunFailure) as info:
        run._render(tmp_path, "platform.repl")
    assert (info.value.code, info.value.reason) == ("RTL_DEV_POLICY_LIMIT", "MMIO_POLICY_INVALID")
    run.session["mmioDebuggerReads"] = "allow"
    rendered = run._render(tmp_path, "platform.repl")
    text = rendered[1].decode() if isinstance(rendered[1], bytes) else rendered[1]
    assert '_MEMORY_RULE = "allow" != "allow"' in text


def test_r2_x6r2_01_attached_is_never_republished_after_detach_and_flags_change_under_the_lock():
    from xverse_studio_dx.provider import session_templates

    source = session_templates.DEV_SESSION_DEBUG_PY
    source = source.decode() if isinstance(source, bytes) else source
    publish = source[source.index("def _publish_attach(state):"):source.index("def _to_array")]
    assert 'if state == "attached" and _STATE["detached"]:' in publish
    for name in ("def _flush_attach():", "def _counters_changed():"):
        body = source[source.index(name):].split("\ndef ", 1)[0]
        assert body.index("_LOCK.acquire()") < body.index('_STATE["flushing"]'), name
    pump = source[source.index("def _pump("):].split("\ndef ", 1)[0]
    assert '_STATE["pending"]' not in pump and "_counters_changed()" in pump


def test_r4_x9r4_01_the_forwarder_relays_allowed_traffic_byte_transparently():
    """DX-T009 r4 (erratum E-32, review X9R4-01): the forwarder keeps no RSP retransmission or acknowledgement state.
    For allowed traffic it is a byte relay in both directions: identical consecutive packets, "+", "-", the interrupt
    byte and no-ack mode all pass unchanged, so its behaviour equals GDB connected directly to Renode. (Only the
    contract's refusals -- aperture memory reads, restart, unsupported families, kill -- are answered by it.)"""
    flt = new_filter()
    stream = (packet(b"g") + packet(b"g") + b"+" + b"-" + packet(b"Z0,f4,2") + packet(b"Z0,f4,2") + b"\x03" + b"+"
              + packet(b"m20000000,4") + b"-" + packet(b"m20000000,4") + packet(b"vCont;s:1") + packet(b"vCont;s:1"))
    stub, client, closed, refused, unsupported = decisions(flt, [stream])
    assert (stub, client, closed, refused, unsupported) == (stream, b"", False, 0, 0)
    for cut in range(1, len(stream)):  # independent of how the bytes are split into reads
        assert decisions(new_filter(), [stream[:cut], stream[cut:]])[0] == stream, cut
    replies = b"+" + packet(b"S05") + b"+" + packet(b"OK") + b"-" + packet(b"OK") + packet(b"O48690a") + b"+"
    assert flt.stub(bytearray(replies)) == [["client", bytearray(replies)]]  # stub to GDB: unchanged
    # no-ack mode: still a relay (identical packets twice, no ack handling)
    quiet = new_filter()
    assert decisions(quiet, [packet(b"QStartNoAckMode")])[0] == packet(b"QStartNoAckMode")
    quiet.stub(bytearray(b"+" + packet(b"OK")))
    assert quiet.no_ack is True
    later = packet(b"g") + packet(b"g") + b"\x03" + packet(b"m20000000,4")
    assert decisions(quiet, [later])[0] == later
    # the filter holds no retransmission/deduplication state any more
    assert not any(hasattr(flt, name) for name in ("retransmits", "inflight", "outstanding", "unacked", "naks_dropped"))
