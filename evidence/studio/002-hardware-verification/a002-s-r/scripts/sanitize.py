#!/usr/bin/env python3
"""Portable redaction for STV-T010 evidence (A-002 section 9 redaction rule, extended for T7R5-03).

sanitize.py SRC DST   - write the redacted copy of SRC to DST; print original and retained sha256/size.
sanitize.py --check FILE...  - exit 1 if any host-specific fragment remains.
"""
import hashlib
import json
import os
import re
import socket
import sys
from pathlib import Path

VSDX = os.environ["VSDX_ROOT"]
STUDIO = os.environ["STUDIO_WT"]
PLATFORM = os.environ["PLATFORM_WT"]
RUN = str(Path(VSDX) / "scratch" / "stv-t010")
HOME = str(Path.home())
USER = Path.home().name
HOST = socket.gethostname()
MOUNT = str(Path(VSDX).parent.parent)          # the volume mount point
BUILD_AREA = str(Path(VSDX).relative_to(MOUNT))  # private build-area directory names below the mount

ORDERED = [
    (STUDIO + "/.venv/bin/python", "<python>"),
    (STUDIO + "/.venv", "<venv>"),
    (PLATFORM + "/.venv", "<platform-venv>"),
    (STUDIO, "<studio>"),
    (PLATFORM, "<platform>"),
    (RUN, "<scratch>"),
    (VSDX + "/toolchains", "<toolchains>"),
    (VSDX, "<build-root>"),
    (MOUNT, "<mount>"),
    (HOME, "<home>"),
]
PATTERNS = [
    # Truncated reprs (T7R5-03): any remaining fragment of the private build-area names.
    (re.compile(r"/?\<build-area>(?:/[A-Za-z0-9._-]*)?"), "<build-area>"),
    (re.compile(r"virtual-silicon-dx-\d+"), "<build-area>"),
    (re.compile(r"virtua(?:l(?:-s(?:i(?:l(?:i(?:c(?:o(?:n(?:-d(?:x)?)?)?)?)?)?)?)?)?)?\.\.\."), "<build-area>..."),
    (re.compile(r"<mount-id>"), "<mount-id>"),
    (re.compile(r"/media/[A-Za-z0-9._-]+"), "<mount-parent>"),
    (re.compile(r"/tmp/claude-\d+[^\s'\"]*"), "<tmp>"),
    (re.compile(r'hostname="host-redacted"]*"'), 'hostname="host-redacted"'),
    # Process identities recorded by existing tests' JUnit properties (no PIDs are retained).
    (re.compile(r'(&quot;|")(pid|createTime)(&quot;|"): [0-9.]+'), lambda m: f'{m.group(1)}{m.group(2)}{m.group(3)}: {m.group(1)}<{"pid" if m.group(2) == "pid" else "create-time"}>{m.group(3)}'),
]
LEFTOVER = re.compile(r"<user>|<mount-id-prefix>|x-verse-build|virtual-silicon|/media/|/home/|" + re.escape(HOST))


def redact(text, xml=False):
    for old, new in ORDERED:
        text = text.replace(old, new)
    for pattern, new in PATTERNS:
        text = pattern.sub(new, text)
    text = re.sub(rf"\b{re.escape(USER)}\b", "<user>", text)
    text = text.replace(HOST, "<host>")
    if xml:
        text = re.sub(r"<(studio|platform|scratch|tmp|venv|python|platform-venv|toolchains|build-root|mount|home|user|"
                      r"host|build-area|mount-id|mount-parent|pid|create-time)>", r"&lt;\1&gt;", text)
    return text


def main():
    if sys.argv[1] == "--check":
        bad = 0
        for name in sys.argv[2:]:
            for n, line in enumerate(Path(name).read_text(errors="replace").splitlines(), 1):
                if LEFTOVER.search(line):
                    print(f"{name}:{n}: {line[:200]}")
                    bad = 1
        sys.exit(bad)
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    data = src.read_bytes()
    text = redact(data.decode("utf-8", errors="replace"), xml=src.suffix == ".xml")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text)
    out = dst.read_bytes()
    print(json.dumps({"original": {"sha256": "sha256:" + hashlib.sha256(data).hexdigest(), "sizeBytes": len(data)},
                      "retained": {"sha256": "sha256:" + hashlib.sha256(out).hexdigest(), "sizeBytes": len(out)}}))


if __name__ == "__main__":
    main()
