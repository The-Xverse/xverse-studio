"""Privacy scan of an evidence bundle (erratum E-36 (8)): no process numbers, private IP addresses, user or host names,
e-mail addresses, absolute host paths or storage-volume prefix in any text file. Usage:
    python3 -I privacy-scan.py <bundle dir> [<report file>]      (environment: VSDX_ROOT)
Prints and writes COUNTS and `file:line` places only (never the matching text); exit 0 only when every category is 0.
Exempt (stated in the report): `procedures/sanitize.py` (its self-test holds synthetic user, path and process-number text),
PNG files (binary), and the report itself. The generic commit trailer address `noreply@anthropic.com` is not a finding."""
import os
import re
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sanitize  # noqa: E402  (the kit's own module)

bundle = Path(sys.argv[1])
report = Path(sys.argv[2]) if len(sys.argv) > 2 else None
volume = sanitize.volume_pattern(os.environ["VSDX_ROOT"])
user = os.environ.get("USER") or Path.home().name
host = socket.gethostname()
CATEGORIES = {
    "process-number": re.compile(r'(?i)(\bpid[ =:]+\d+|\bprocess \d+|"p?pid"\s*:\s*\d+|\((?:node|exe|code):\d+\)|\[pid \d+\])'),
    "private-ip": re.compile(r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z][A-Za-z0-9-]*)*\.[A-Za-z]{2,}\b"),
    "absolute-host-path": re.compile(r"(?<![A-Za-z0-9_.-])/(?:home|media|mnt|root|Users|run/user)/"),
    "uid-bearing-path": re.compile(r"/xverse-dx-\d{3,}|/run/user/\d+"),
    "user-name": re.compile(r"\b%s\b" % re.escape(user)) if user else None,
    "host-name": re.compile(r"\b%s\b" % re.escape(host)) if host else None,
    "volume-prefix": volume,
}
EXEMPT_FILES = {"procedures/sanitize.py", "procedures/privacy-scan.py"}
ALLOWED_EMAIL = {"noreply@anthropic.com"}
counts = {name: 0 for name in CATEGORIES}
places = {name: [] for name in CATEGORIES}
scanned = skipped = 0
for path in sorted(bundle.rglob("*")):
    if not path.is_file() or path.suffix == ".png" or (report is not None and path == report):
        continue
    relative = path.relative_to(bundle).as_posix()
    if relative in EXEMPT_FILES:
        skipped += 1
        continue
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        skipped += 1
        continue
    scanned += 1
    for number, line in enumerate(text.splitlines(), 1):
        for name, pattern in CATEGORIES.items():
            if pattern is None:
                continue
            for match in pattern.finditer(line):
                if name == "email" and match.group(0) in ALLOWED_EMAIL:
                    continue
                counts[name] += 1
                if len(places[name]) < 5:
                    places[name].append(f"{relative}:{number}")
lines = [f"privacy scan of the bundle: {scanned} text files scanned, {skipped} exempt or binary (sanitize.py's synthetic self-test, PNG)"]
for name in CATEGORIES:
    lines.append(f"{name}: {counts[name]}" + (f"  first places: {', '.join(places[name])}" if counts[name] else ""))
lines.append("result: " + ("clean" if not any(counts.values()) else "FINDINGS"))
text = "\n".join(lines) + "\n"
print(text, end="")
if report is not None:
    report.write_text(text)
sys.exit(0 if not any(counts.values()) else 1)
