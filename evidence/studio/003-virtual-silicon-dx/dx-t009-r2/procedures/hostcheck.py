"""Host state for DX evidence runs (reviews X7-04, X7R2-05; coordinator rule; DX-T009 r2: own reservation, E-30).

`hostcheck.py check`  -> exit 0 when quiet: no $VSDX_ROOT/HOST-RESERVED and no foreign workload process; prints one line.
`hostcheck.py sample OUT STOP` -> every 10 s one line (UTC, load, reservation, foreign process counts by kind) until
the file STOP exists; the first time a reservation appears its content and mtime are copied to OUT/reservation-<n>.txt.
A foreign workload process is one whose command line or working directory lies in another worktree under
$VSDX_ROOT/worktrees (not studio-dx), whose program is pytest, node, playwright, chrome/chromium, Renode or
xverse-studio (by executable name and its first arguments), and which is neither in the studio-dx worktree nor a
descendant of this evidence run ($DX_RUN_PID). No PID, argument or user name is written.
"""
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(os.environ["VSDX_ROOT"])
WORKTREES = str(ROOT / "worktrees") + "/"
OWN = str(ROOT / "worktrees" / "studio-dx")
KINDS = ("pytest", "node", "playwright", "chrom", "renode", "xverse-studio")


def ancestors_of(pid: int) -> set:
    chain = set()
    while pid > 1 and pid not in chain:
        chain.add(pid)
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return chain


def kind_of(argv) -> str | None:
    exe = os.path.basename(argv[0]) if argv else ""
    head = " ".join(argv[:3]).lower()
    if "pytest" in head:
        return "pytest"
    if "playwright" in head:
        return "playwright"
    if "chrome" in exe or "chromium" in exe:
        return "chrom"
    if "renode" in exe.lower() or exe.lower() == "mono":
        return "renode"
    if "xverse-studio" in head or "xverse_studio" in head:
        return "xverse-studio"
    if exe == "node":
        return "node"
    return None


def foreign():
    """Processes of another worktree's workload; the processes of this evidence run (descendants of $DX_RUN_PID)
    and of this worktree are not counted."""
    counts = dict.fromkeys(KINDS, 0)
    run = int(os.environ.get("DX_RUN_PID", "0") or 0)
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) == os.getpid():
            continue
        try:
            argv = [part.decode("utf-8", "replace") for part in Path(f"/proc/{entry}/cmdline").read_bytes().split(b"\0")
                    if part]
        except OSError:
            continue
        kind = kind_of(argv)
        if kind is None:
            continue
        try:
            cwd = os.readlink(f"/proc/{entry}/cwd")
        except OSError:
            cwd = ""
        if cwd.startswith(OWN) or (run and run in ancestors_of(int(entry))):
            continue
        cmdline = " ".join(argv)
        places = re.findall(re.escape(WORKTREES) + r"[^/ ]+", cmdline) + ([cwd] if cwd.startswith(WORKTREES) else [])
        if any(not place.startswith(OWN) for place in places):
            counts[kind] += 1
    return counts


OWN_MARKER = os.environ.get("DX_OWN_RESERVATION", "")  # DX-T009 r2 (E-30): this run's own reservation text


def reservation():
    """A reservation of another workload; this run's own marker (its exact text, $DX_OWN_RESERVATION) is not one."""
    path = ROOT / "HOST-RESERVED"
    try:
        text = path.read_text(errors="replace")
        if OWN_MARKER and text == OWN_MARKER:
            return None, None
        return text, os.stat(path).st_mtime
    except OSError:
        return None, None


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def line():
    text, _mtime = reservation()
    counts = foreign()
    load = Path("/proc/loadavg").read_text().split()[:3]
    busy = text is not None or any(counts.values())
    return busy, (f"{now()} load={' '.join(load)} reserved={int(text is not None)} "
                  + " ".join(f"{kind}={value}" for kind, value in counts.items()) + f" busy={int(busy)}")


if sys.argv[1] == "check":
    busy, text = line()
    print(text)
    sys.exit(1 if busy else 0)
out, stop = Path(sys.argv[2]), Path(sys.argv[3])
seen = 0
last = None
while not stop.exists():
    busy, text = line()
    print(text, flush=True)
    content, mtime = reservation()
    if content is not None and (content, mtime) != last:
        seen += 1
        (out / f"reservation-{seen}.txt").write_text(
            f"observed: {now()}\nmtime: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(mtime))}\n---\n{content}")
        last = (content, mtime)
    time.sleep(10)
