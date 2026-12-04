"""Sanitize evidence text files in place: absolute host paths, user name, home and host name to placeholders."""
import os, re, socket, sys
from pathlib import Path
VSDX = os.environ["VSDX_ROOT"]
user = os.environ.get("USER") or Path.home().name
pairs = [(VSDX, "<VSDX_ROOT>"), (str(Path.home()), "<HOME>"), ("/run/user/%d" % os.getuid(), "<XDG_RUNTIME_DIR>")]
host = socket.gethostname()
for name in sys.argv[1:]:
    path = Path(name)
    text = path.read_text(encoding="utf-8", errors="replace")
    for old, new in pairs:
        text = text.replace(old, new)
    text = re.sub(r'hostname="HOST-REDACTED"]*"', 'hostname="HOST-REDACTED"', text)
    if host:
        text = re.sub(r"\b%s\b" % re.escape(host), "HOST-REDACTED", text)
    text = re.sub(r"\b%s\b" % re.escape(user), "<USER>", text)
    # Review X9-07 (d): process IDs in tool logs (VS Code/Electron, node, GDB) become a placeholder.
    text = re.sub(r"(?i)\b(pid[ =:]+|process )\d+", lambda m: m.group(1) + "<PID>", text)
    text = re.sub(r"\((node|exe|code):\d+\)", r"(\1:<PID>)", text)
    path.write_text(text, encoding="utf-8")
