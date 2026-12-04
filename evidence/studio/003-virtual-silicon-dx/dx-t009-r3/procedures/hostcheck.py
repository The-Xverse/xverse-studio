"""Host state for DX evidence runs (reviews X7-04, X7R2-05, X9R3-03; errata E-30, E-31).

`hostcheck.py check`  -> exit 0 when quiet: no reservation of another workload ($VSDX_ROOT/HOST-RESERVED whose text is not
this run's own, $DX_OWN_RESERVATION) and no foreign process; prints one line.
`hostcheck.py sample OUT STOP` -> every 10 s one line (UTC, load averages, reservation, foreign processes) until STOP
exists; the first time a reservation appears its content and mtime are copied to OUT/reservation-<n>.txt.
Foreign process (the 024 A-002 E2a corrected rule, `gate_v2.py`): any process outside this run's process tree
($DX_RUN_PID and its descendants) whose working directory or any argument lies under `$VSDX_ROOT/worktrees/<name>/`
for a worktree other than the run's own ($DX_OWN_WORKTREES, matched with a trailing "/"), or whose executable lies
under `$VSDX_ROOT/toolchains/`; plain shell and coreutils helpers are ignored. Each sample records the foreign
processes as executable@place counts (place = the worktree name or "toolchains"), with no PID, argument or user name,
so a run can be re-evaluated afterwards.
"""
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(os.environ["VSDX_ROOT"])
WORKTREES = str(ROOT / "worktrees") + "/"
TOOLCHAINS = str(ROOT / "toolchains") + "/"
OWN = tuple(WORKTREES + name.strip("/") + "/" for name in
            os.environ.get("DX_OWN_WORKTREES", "studio-dx,platform-dx").split(",") if name.strip())
HELPERS = {"bash", "sh", "dash", "zsh", "sleep", "cat", "tail", "head", "grep", "sed", "awk", "gawk", "mawk", "tee",
           "timeout", "env", "xargs", "sort", "uniq", "wc", "ls", "find", "cut", "tr", "date", "stat", "readlink",
           "dirname", "basename", "true", "false", "test", "nohup", "flock", "printf", "echo"}


def ancestors_of(pid: int) -> set:
    chain = set()
    while pid > 1 and pid not in chain:
        chain.add(pid)
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return chain


def place_of(path: str):
    """The foreign place a path points into: another worktree's name, "toolchains", or None."""
    if path.startswith(TOOLCHAINS):
        return "toolchains"
    if path.startswith(WORKTREES) and not any(path.startswith(own) or path + "/" == own for own in OWN):
        return path[len(WORKTREES):].split("/", 1)[0]
    return None


def foreign():
    """{executable@place: count} of the foreign processes (see the module text)."""
    found = {}
    run = int(os.environ.get("DX_RUN_PID", "0") or 0)
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) == os.getpid():
            continue
        try:
            argv = [part.decode("utf-8", "replace") for part in Path(f"/proc/{entry}/cmdline").read_bytes().split(b"\0")
                    if part]
        except OSError:
            continue
        try:
            exe = os.readlink(f"/proc/{entry}/exe")
        except OSError:
            exe = argv[0] if argv else ""
        name = os.path.basename(exe).split(" ")[0] or (os.path.basename(argv[0]) if argv else "?")
        if name in HELPERS:
            continue
        try:
            cwd = os.readlink(f"/proc/{entry}/cwd")
        except OSError:
            cwd = ""
        places = [place_of(exe), place_of(cwd)]
        for arg in argv:
            for start in (arg.find(WORKTREES), arg.find(TOOLCHAINS)):
                if start >= 0:
                    places.append(place_of(arg[start:]))
        places = sorted({place for place in places if place})
        if not places or (run and run in ancestors_of(int(entry))):
            continue
        key = f"{name}@{places[0]}"
        found[key] = found.get(key, 0) + 1
    return found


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
    procs = foreign()
    load = Path("/proc/loadavg").read_text().split()[:3]
    busy = text is not None or bool(procs)
    listed = ",".join(f"{key}:{value}" for key, value in sorted(procs.items())) or "-"
    return busy, (f"{now()} load={' '.join(load)} reserved={int(text is not None)} foreign={sum(procs.values())} "
                  f"procs={listed} busy={int(busy)}")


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
