"""Start a DX evidence run (erratum E-33 (6), E-36 (3); reviews X9R5-03, X9R5-06, X10R2-04).

Starts `commands.sh` with SIGINT, SIGHUP and SIGTERM at their default dispositions (a shell started with a signal
ignored, for example in the background of a non-interactive shell or under nohup, cannot trap it), waits for it, and
afterwards records whether the host reservation marker is gone (`marker-after-exit.txt`, outside the run's own
records because the run's exit trap removes the marker after its last write). Usage:
    python3 -I start.py <commands.sh> <run out dir>      (environment: VSDX_ROOT, optional DX_PARTS)
E-36 (3), review X10R2-04: the run is started in its OWN SESSION (`start_new_session=True`, setsid), so the abort trap's
session-wide stop (reservation.sh, `run-session`) can never reach processes of the invoking shell or harness. The exact
start command and the session facts are written to `<run dir>/start-command.txt, copied to <out>/start-command.txt after the run` (no process numbers).
"""

import os
import secrets
import shlex
import signal
import subprocess
import sys
import time


def defaults():
    for sig in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM, signal.SIGQUIT):
        signal.signal(sig, signal.SIG_DFL)


def main():
    script, out = sys.argv[1], sys.argv[2]
    # E-35 (4): the run tag and start time that let the abort trap prove a process is the run's
    os.environ["DX_RUN_TAG"] = secrets.token_hex(8)
    os.environ["DX_RUN_START"] = str(time.time())
    argv = ["bash", script]
    child = subprocess.Popen(argv, preexec_fn=defaults, start_new_session=True)
    own_session = os.getsid(child.pid) == child.pid and os.getpgid(child.pid) == child.pid
    record = os.path.join(os.path.dirname(out.rstrip("/")), "start-command.txt")  # commands.sh recreates <out> at its start
    with open(record, "w") as stream:
        stream.write(f"start command: {shlex.join(sys.orig_argv)}\n"
                     f"child argv: {shlex.join(argv)}\n"
                     "child started with: start_new_session=True (setsid), signal dispositions at default\n"
                     f"child is leader of its own session and process group: {'yes' if own_session else 'NO'}\n"
                     f"DX_PARTS: {os.environ.get('DX_PARTS', '(unset: every part)')}\n"
                     f"start time (epoch seconds): {os.environ['DX_RUN_START']}\n")
    with open(os.path.join(os.path.dirname(out.rstrip("/")), "run-pid.txt"), "w") as stream:
        stream.write(f"{child.pid}\n")  # for an abort trial only (scratch; never part of a bundle)
    code = child.wait()
    os.makedirs(out, exist_ok=True)
    with open(record) as source, open(os.path.join(out, "start-command.txt"), "w") as target:
        target.write(source.read())  # retained with the run's records (E-36 (3))
    marker = os.path.join(os.environ["VSDX_ROOT"], "HOST-RESERVED")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "marker-after-exit.txt"), "w") as stream:
        stream.write(f"checked: {stamp}\nrun exit status: {code}\nhost reservation marker present: "
                     f"{'yes' if os.path.lexists(marker) else 'no'}\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
