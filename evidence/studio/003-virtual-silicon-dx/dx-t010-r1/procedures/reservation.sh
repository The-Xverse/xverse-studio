# Host reservation marker and abort cleanup of a DX evidence run (errata E-30, E-31, E-32, E-33; reviews X9R3-04, X9R4-03,
# X9R5-03, X10-06).
# Sourced by commands.sh. The marker's exact text is $DX_OWN_RESERVATION; it is created exclusively and removed only when
# its content is still exactly that text (compared in Python, byte for byte).
# On SIGINT/SIGTERM/SIGHUP the trap first stops the run's whole process tree (every descendant of this shell: parts,
# pytest, launchers, bwrap and the sandboxes under them, GDB, the sampler): SIGTERM, up to 30 s, then SIGKILL; it records
# the processes still alive afterwards (names only, no PID) in $DX_ABORT_RECORD, and only then releases the marker. On a
# normal exit the marker is released. SIGKILL of the run itself cannot be trapped.
reserve() {
  python3 -I -c 'import os, sys
fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
os.write(fd, os.environ["DX_OWN_RESERVATION"].encode()); os.close(fd)' "$DX_RESERVATION_PATH"
}
release() {
  python3 -I -c 'import os, sys
try:
    text = open(sys.argv[1], encoding="utf-8").read()
except OSError:
    sys.exit(0)
if text == os.environ["DX_OWN_RESERVATION"]:
    os.remove(sys.argv[1])' "$DX_RESERVATION_PATH"
}
stop_tree() {  # $1: root PID whose descendants are stopped; writes the record to ${DX_ABORT_RECORD:-/dev/null}
  python3 -I - "$1" "${DX_ABORT_RECORD:-/dev/null}" "$KIT/hostcheck.py" <<'PY'
# DX-T010 (E-33 (6), review X9R5-03): identities are (PID, start time); only the trap's own process is excluded; after
# the tree stop, processes that left the tree but are placed in the run's own worktrees or the build root (the gate_v2
# placement of hostcheck.py; helper shells and the run's ancestors excepted) are stopped and recorded too.
import importlib.util, os, signal, sys, time
root, record, hostcheck_path = int(sys.argv[1]), sys.argv[2], sys.argv[3]
spec = importlib.util.spec_from_file_location("hostcheck", hostcheck_path)
hostcheck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hostcheck)
ME = os.getpid()
def stat(pid):
    try:
        fields = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
        return int(fields[1]), fields[19]  # ppid, start time (field 22)
    except (OSError, ValueError, IndexError):
        return None
def name(pid):
    try:
        return open(f"/proc/{pid}/comm").read().strip()
    except OSError:
        return None
def alive(identity):
    pid, start = identity
    current = stat(pid)
    return current is not None and current[1] == start
def tree():
    children = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            info = stat(int(entry))
            if info:
                children.setdefault(info[0], []).append(int(entry))
    found, todo = [], list(children.get(root, []))
    while todo:
        pid = todo.pop()
        if pid != ME and pid not in found:
            found.append(pid)
            todo += children.get(pid, [])
    return [(pid, stat(pid)[1]) for pid in found if stat(pid)]
RUN_TAG = os.environ.get("DX_RUN_TAG", "")
RUN_START = float(os.environ.get("DX_RUN_START", "0") or 0)
BOOT = next(float(line.split()[1]) for line in open("/proc/stat") if line.startswith("btime "))
TICKS = os.sysconf("SC_CLK_TCK")
def session_of(pid):
    try:
        return int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[3])
    except (OSError, ValueError, IndexError):
        return None
ROOT_SESSION = session_of(root)
def tagged(pid):
    try:
        return bool(RUN_TAG) and f"DX_RUN_TAG={RUN_TAG}".encode() in open(f"/proc/{pid}/environ", "rb").read().split(b"\0")
    except OSError:
        return False
def escaped(known):
    """E-35 (4), review X10-06: outside the tree, only processes proven to be the run's: the run tag in their
    environment, the run's session, or an own-worktree placement and a start after the run began. A process placed
    only by an executable under the build root is recorded, never signalled."""
    ancestors = hostcheck.ancestors_of(root)
    ours, unplaced = [], []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid == ME or pid in ancestors or any(pid == item[0] for item in known):
            continue
        info = stat(pid)
        if not info:
            continue
        try:
            argv = [part.decode("utf-8", "replace") for part in open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0") if part]
            cwd = os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            argv, cwd = [], ""
        where = None
        if cwd.startswith(hostcheck.WORKTREES):
            where = hostcheck.worktree_of(cwd)
        else:
            hit = next((arg for arg in argv if hostcheck.WORKTREES in arg), None)
            if hit is not None:
                where = hostcheck.worktree_of(hit[hit.index(hostcheck.WORKTREES):])
            elif argv and (argv[0].startswith(hostcheck.TOOLCHAINS) or argv[0].startswith(hostcheck.ROOT_TEXT)):
                where = "toolchain"
        started_after = BOOT + int(info[1]) / TICKS >= RUN_START
        helper = bool(argv) and os.path.basename(argv[0].split(" ")[0])[:40] in hostcheck.HELPERS
        if tagged(pid):
            ours.append(((pid, info[1]), f"{name(pid)}@run-tag"))
        elif ROOT_SESSION is not None and session_of(pid) == ROOT_SESSION:
            ours.append(((pid, info[1]), f"{name(pid)}@run-session"))
        elif where in hostcheck.OWN and started_after and not helper:
            ours.append(((pid, info[1]), f"{name(pid)}@{where}"))
        elif where == "toolchain" and not helper:
            unplaced.append(f"{name(pid)}@toolchain")
    return ours, unplaced
def stop(identities):
    for identity in identities:
        if alive(identity):
            try: os.kill(identity[0], signal.SIGTERM)
            except OSError: pass
    end = time.monotonic() + 30
    while time.monotonic() < end and any(alive(i) for i in identities):
        time.sleep(0.5)
    left = [i for i in identities if alive(i)]
    for identity in left:
        if alive(identity):  # identity re-checked: a reused PID is never killed
            try: os.kill(identity[0], signal.SIGKILL)
            except OSError: pass
    return left
started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
first = tree()
names_before = sorted(n for n in (name(i[0]) for i in first) if n)
left = stop(first)
late = [i for i in tree() if i not in first]
left += stop(late)
outside, unplaced = escaped(first + late)
left += stop([item[0] for item in outside])
time.sleep(1)
everything = first + late + [item[0] for item in outside] + tree()
survivors = sorted(n for n in (name(i[0]) for i in set(everything) if alive(i)) if n)
with open(record, "a") as stream:
    stream.write(f"abort-stop started: {started}\nprocesses signalled (names): {' '.join(names_before) or '-'}\n"
                 f"started during the stop (names): {' '.join(sorted(n for n in (name(i[0]) for i in late) if n)) or '-'}\n"
                 f"outside the tree, proven the run's (name@reason, stopped): "
                 f"{' '.join(sorted(item[1] for item in outside)) or '-'}\n"
                 f"build-root processes not proven the run's (name@place, recorded, not signalled): "
                 f"{' '.join(sorted(unplaced)) or '-'}\n"
                 f"needed SIGKILL after 30 s (count): {len(left)}\nsurvivors after SIGKILL (names): {' '.join(survivors) or 'none'}\n"
                 f"finished: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n")
PY
}
on_abort() {  # $1: exit status
  trap - EXIT INT TERM HUP
  trap '' INT TERM HUP
  stop_tree $$
  release
  exit "$1"
}
arm_release() {
  trap 'release' EXIT
  trap 'on_abort 130' INT
  trap 'on_abort 143' TERM
  trap 'on_abort 129' HUP
}
