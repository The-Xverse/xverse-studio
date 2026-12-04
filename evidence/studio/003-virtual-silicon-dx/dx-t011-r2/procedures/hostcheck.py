"""Host state for DX evidence runs (reviews X7-04, X7R2-05, X9R3-03, X9R4-02; errata E-30, E-31, E-32).

`hostcheck.py check`  -> exit 0 when quiet: no reservation of another workload ($VSDX_ROOT/HOST-RESERVED whose text is not
this run's own, $DX_OWN_RESERVATION) and no process of this work outside the run; prints one line.
`hostcheck.py sample OUT STOP` -> every 10 s one line (UTC, load averages, reservation, processes) until STOP exists;
the first time a reservation appears its content and mtime are copied to OUT/reservation-<n>.txt.
The process rule is exactly the 024 A-002 E2a `gate_v2.py` rule: every process outside this run's process tree
($DX_RUN_PID and its descendants) whose argv[0] basename is not a shell/coreutils helper is placed: its working
directory under `$VSDX_ROOT/worktrees/<w>/` -> <w>; else the first argument containing that prefix -> <w>; else an
argv[0] under `$VSDX_ROOT/toolchains/` or anywhere under `$VSDX_ROOT` -> "toolchain". A placed process whose worktree is
one of the run's own ($DX_OWN_WORKTREES; single-writer rule: no other agent uses them during a run) is skipped; any other
placed process is "ours" (it makes the sample busy). Unplaced pytest/playwright/renode processes are recorded as
"external" (not gating). Each sample records both as name@place and kind counts, with no PID, argument or user name.
"""
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(os.environ["VSDX_ROOT"])
ROOT_TEXT = str(ROOT)
WORKTREES = str(ROOT / "worktrees") + "/"
TOOLCHAINS = str(ROOT / "toolchains") + "/"
OWN = {name.strip("/") for name in os.environ.get("DX_OWN_WORKTREES", "studio-dx,platform-dx").split(",") if name.strip()}
HELPERS = {"bash", "sh", "dash", "zsh", "sleep", "timeout", "tail", "grep", "sed", "awk", "cut", "sort", "uniq", "wc",
           "head", "cat", "ls", "ps", "pgrep", "date", "tee", "find", "watch", "less"}  # gate_v2.py HELPERS


def ancestors_of(pid: int) -> set:
    chain = set()
    while pid > 1 and pid not in chain:
        chain.add(pid)
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return chain


def worktree_of(path: str) -> str:
    return path[len(WORKTREES):].split("/", 1)[0]


def external_kind(argv):
    """run_acceptance.classify (024): pytest / playwright / renode / None."""
    base = os.path.basename(argv[0])
    for index, token in enumerate(argv):
        if token == "-m" and index + 1 < len(argv) and argv[index + 1] == "pytest":
            return "pytest"
    if base in {"pytest", "py.test"}:
        return "pytest"
    joined = [os.path.basename(token) for token in argv[:3]]
    if any("playwright" in token for token in joined) or any("/@playwright/" in t or "playwright/cli" in t for t in argv[:3]):
        return "playwright"
    if "headless_shell" in base or "chrome-headless-shell" in base or "/ms-playwright/" in argv[0]:
        return "playwright"
    if base.lower().startswith("renode") or any(token.endswith("Renode.dll") for token in argv[:3]):
        return "renode"
    return None


def foreign():
    """({name@place: count} of this work's processes outside the run, {kind: count} of external test processes)."""
    ours, external = {}, {}
    run = int(os.environ.get("DX_RUN_PID", "0") or 0)
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) == os.getpid():
            continue
        try:
            argv = [part.decode("utf-8", "replace") for part in Path(f"/proc/{entry}/cmdline").read_bytes().split(b"\0")
                    if part]
            cwd = os.readlink(f"/proc/{entry}/cwd")
        except OSError:
            continue
        if not argv or (run and run in ancestors_of(int(entry))):
            continue
        base = os.path.basename(argv[0].split(" ")[0])[:40]
        if base in HELPERS:
            continue
        where = None
        if cwd.startswith(WORKTREES):
            where = worktree_of(cwd)
        else:
            hit = next((arg for arg in argv if WORKTREES in arg), None)
            if hit is not None:
                where = worktree_of(hit[hit.index(WORKTREES):])
            elif argv[0].startswith(TOOLCHAINS) or argv[0].startswith(ROOT_TEXT):
                where = "toolchain"
        if where is not None and where in OWN:
            continue
        if where is not None:
            key = f"{base}@{where}"
            ours[key] = ours.get(key, 0) + 1
        else:
            kind = external_kind(argv)
            if kind:
                external[kind] = external.get(kind, 0) + 1
    return ours, external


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
    procs, external = foreign()
    load = Path("/proc/loadavg").read_text().split()[:3]
    busy = text is not None or bool(procs)
    listed = ",".join(f"{key}:{value}" for key, value in sorted(procs.items())) or "-"
    outside = ",".join(f"{key}:{value}" for key, value in sorted(external.items())) or "-"
    return busy, (f"{now()} load={' '.join(load)} reserved={int(text is not None)} foreign={sum(procs.values())} "
                  f"procs={listed} external={outside} busy={int(busy)}")


def run_temporaries(run_pid: int, marker: str) -> int:
    """E-35 (7), review X10-03: processes naming the run's temporary paths that are not in the run's own tree."""
    own = set()
    for entry in os.listdir("/proc"):
        if entry.isdigit() and run_pid in ancestors_of(int(entry)):
            own.add(int(entry))
    own |= ancestors_of(run_pid)
    count = 0
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) in own or int(entry) == os.getpid():
            continue
        try:
            argv = Path(f"/proc/{entry}/cmdline").read_bytes().decode("utf-8", "replace")
        except OSError:
            continue
        if marker in argv:
            count += 1
    return count


if sys.argv[1] == "run-temporaries":
    print(run_temporaries(int(sys.argv[2]), sys.argv[3]))
    sys.exit(0)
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

