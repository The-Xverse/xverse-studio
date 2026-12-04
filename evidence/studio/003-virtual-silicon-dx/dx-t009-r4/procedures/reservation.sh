# Host reservation marker and abort cleanup of a DX evidence run (errata E-30, E-31, E-32; reviews X9R3-04, X9R4-03).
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
  python3 -I - "$1" "${DX_ABORT_RECORD:-/dev/null}" <<'PY'
import os, signal, sys, time
root, record = int(sys.argv[1]), sys.argv[2]
def tree():
    children = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                ppid = int(open(f"/proc/{entry}/stat").read().rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
            children.setdefault(ppid, []).append(int(entry))
    found, todo = [], list(children.get(root, []))
    while todo:
        pid = todo.pop()
        if pid != os.getpid() and pid not in found:
            found.append(pid)
            todo += children.get(pid, [])
    return found
def name(pid):
    try:
        return open(f"/proc/{pid}/comm").read().strip()
    except OSError:
        return None
started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
first = tree()
names_before = sorted(n for n in (name(p) for p in first) if n)
for pid in first:
    try: os.kill(pid, signal.SIGTERM)
    except OSError: pass
end = time.monotonic() + 30
while time.monotonic() < end and [p for p in first if name(p)]:
    time.sleep(0.5)
left = [p for p in first + tree() if name(p)]
for pid in left:
    try: os.kill(pid, signal.SIGKILL)
    except OSError: pass
time.sleep(1)
survivors = sorted(n for n in (name(p) for p in set(first + tree())) if n and n != "python3")
with open(record, "a") as stream:
    stream.write(f"abort-stop started: {started}\nprocesses signalled (names): {' '.join(names_before) or '-'}\n"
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
