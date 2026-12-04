# Host reservation marker of a DX evidence run (errata E-30, E-31; review X9R3-04). Sourced by commands.sh.
# The marker's exact text is $DX_OWN_RESERVATION; it is created exclusively and removed only when its content is
# still exactly that text (compared in Python, byte for byte). The traps remove it on a normal exit and on
# SIGINT/SIGTERM/SIGHUP (SIGKILL cannot be trapped; the marker then names the run and its start time).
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
arm_release() {
  trap 'release' EXIT
  trap 'release; trap - EXIT; exit 130' INT
  trap 'release; trap - EXIT; exit 143' TERM
  trap 'release; trap - EXIT; exit 129' HUP
}
