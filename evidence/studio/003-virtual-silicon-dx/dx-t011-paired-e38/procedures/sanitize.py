"""Sanitize evidence text files in place: absolute host paths, user name, home and host name to placeholders, and
process IDs (DX-T009 r2, erratum E-30, review X9R2-06: also the JSON forms `"pid": N` and PID lists under the keys
`renode`, `pids`, `processes`; E-36: a scalar under `renode` or `processes` is a count and stays). `sanitize.py --self-test` checks the substitutions; the evidence run runs it first.
Never applied to the procedure files themselves (review X9R2-07). In `.xml` files the placeholders are XML-escaped
(review X9R4-04); assembly re-parses every XML and JSON file afterwards."""
import os
import re
import socket
import sys
from pathlib import Path

PID_KEYS = ("pid", "ppid", "pids", "renode", "processes")  # list form: every key holds PIDs
PID_SCALAR_KEYS = ("pid", "ppid")  # scalar form: only these (E-36, review X10R2-07: "renode": 19 is a SAMPLE COUNT)


VOLUME_RE = None  # DX-T010: the storage volume prefix, also when a tool truncated the path


def volume_pattern(vsdx):
    parts = Path(vsdx).parts  # ("/", "media", "<user>", "<volume id>", ...)
    if len(parts) > 3 and parts[1] == "media":
        return re.compile(r"/media/[^/\s'\"]+/" + re.escape(parts[3][:8]) + r"[0-9A-Za-z-]*")
    return None


def patterns():
    global VOLUME_RE
    vsdx = os.environ["VSDX_ROOT"]
    VOLUME_RE = volume_pattern(vsdx)
    user = os.environ.get("USER") or Path.home().name
    pairs = [(vsdx, "<VSDX_ROOT>"), (str(Path.home()), "<HOME>"), ("/run/user/%d" % os.getuid(), "<XDG_RUNTIME_DIR>")]
    return pairs, socket.gethostname(), user


def sanitize(text, pairs, host, user):
    for old, new in pairs:
        text = text.replace(old, new)
    if VOLUME_RE is not None:
        text = VOLUME_RE.sub("<VOLUME>", text)
    text = re.sub(r"/run/user/\d+", "<XDG_RUNTIME_DIR>", text)  # E-36: a user number in a runtime path is not kept
    text = re.sub(r"/xverse-dx-\d{3,}", "/xverse-dx-<UID>", text)  # the published fallback socket base
    text = re.sub(r'hostname="[^"]*"', 'hostname="HOST-REDACTED"', text)
    if host:
        text = re.sub(r"\b%s\b" % re.escape(host), "HOST-REDACTED", text)
    if user:
        text = re.sub(r"\b%s\b" % re.escape(user), "<USER>", text)
    # process IDs in tool logs (VS Code/Electron, node, GDB)
    text = re.sub(r"(?i)\b(pid[ =:]+|process )\d+", lambda m: m.group(1) + "<PID>", text)
    text = re.sub(r"\((node|exe|code):\d+\)", r"(\1:<PID>)", text)
    # JSON forms: "pid": 123 and "renode": [123, 456]
    keys = "|".join(PID_KEYS)
    scalar_keys = "|".join(PID_SCALAR_KEYS)
    text = re.sub(r'("(?:%s)"\s*:\s*)\d+' % scalar_keys, r'\1"<PID>"', text)
    text = re.sub(r'("(?:%s)"\s*:\s*)\[([\d,\s]*)\]' % keys,
                  lambda m: m.group(1) + "[" + ", ".join('"<PID>"' for _ in re.findall(r"\d+", m.group(2))) + "]", text)
    return text


def self_test():
    global VOLUME_RE
    VOLUME_RE = volume_pattern("/media/userB/abcd1234-0000-1111-2222-333344445555/build")
    assert sanitize("args=['git', '-C', '/media/userB/abcd1234-0000-1111-2222-33", [], "", "userB") == "args=['git', '-C', '<VOLUME>", "volume"
    pairs, host, user = [("/x/root", "<VSDX_ROOT>")], "hostA", "userB"
    cases = {
        "Extension host with pid 11111 exited": "Extension host with pid <PID> exited",
        "(node:22222) [DEP0169]": "(node:<PID>) [DEP0169]",
        '{"pid":33333,"state":"failed"}': '{"pid":"<PID>","state":"failed"}',
        '{"renode": [44444, 55555], "x": 1}': '{"renode": ["<PID>", "<PID>"], "x": 1}',
        '{"renode": []}': '{"renode": []}',
        # E-36 (X10R2-07): sample counts under the keys of PID lists stay numbers
        '{"externalProcessSamples": {"renode": 19, "pytest": 35}, "processes": 4}': '{"externalProcessSamples": {"renode": 19, "pytest": 35}, "processes": 4}',
        '{"ppid": 7, "pid": 8, "renode": 3}': '{"ppid": "<PID>", "pid": "<PID>", "renode": 3}',
        '<testsuite hostname="hostA">': '<testsuite hostname="HOST-REDACTED">',
        "/x/root/worktrees/studio-dx by userB on hostA": "<VSDX_ROOT>/worktrees/studio-dx by <USER> on HOST-REDACTED",
        '"steps": 58, "pBase1": 3': '"steps": 58, "pBase1": 3',
        "socketBase /tmp/xverse-dx-4321 and /run/user/4321/x": "socketBase /tmp/xverse-dx-<UID> and <XDG_RUNTIME_DIR>/x",
    }
    for given, wanted in cases.items():
        got = sanitize(given, pairs, host, user)
        assert got == wanted, (given, got, wanted)
    print(f"sanitize self-test: {len(cases)} cases passed")


def xml_escape_placeholders(text):
    """DX-T009 r4 (erratum E-32, review X9R4-04): in XML files the placeholders are written escaped."""
    for name in ("VSDX_ROOT", "HOME", "XDG_RUNTIME_DIR", "USER", "PID"):
        text = text.replace("<" + name + ">", "&lt;" + name + "&gt;")
    return text


def xml_self_test():
    import xml.etree.ElementTree as ET
    pairs, host, user = [("/x/root", "<VSDX_ROOT>"), ("/home/u", "<HOME>")], "hostA", "userB"
    given = "<testsuite hostname=\"hostA\"><testcase><failure message=\"p\">tmp=PosixPath('/x/root/a') home /home/u userB pid 5</failure></testcase></testsuite>"
    out = xml_escape_placeholders(sanitize(given, pairs, host, user))
    root = ET.fromstring(out)
    assert root.find("testcase/failure").text == "tmp=PosixPath('<VSDX_ROOT>/a') home <HOME> <USER> pid <PID>", out
    print("sanitize XML self-test: passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
        xml_self_test()
        sys.exit(0)
    pairs, host, user = patterns()
    for name in sys.argv[1:]:
        path = Path(name)
        text = sanitize(path.read_text(encoding="utf-8", errors="replace"), pairs, host, user)
        if path.suffix == ".xml":
            text = xml_escape_placeholders(text)
        path.write_text(text, encoding="utf-8")
