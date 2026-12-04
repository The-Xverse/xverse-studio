"""Start a DX-T010 evidence run (erratum E-33 (6), reviews X9R5-03, X9R5-06).

Starts `commands.sh` with SIGINT, SIGHUP and SIGTERM at their default dispositions (a shell started with a signal
ignored, for example in the background of a non-interactive shell or under nohup, cannot trap it), waits for it, and
afterwards records whether the host reservation marker is gone (`marker-after-exit.txt`, outside the run's own
records because the run's exit trap removes the marker after its last write). Usage:
    python3 -I start.py <commands.sh> <run out dir>      (environment: VSDX_ROOT, optional DX_PARTS)
"""

import os
import secrets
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
    child = subprocess.Popen(["bash", script], preexec_fn=defaults)
    with open(os.path.join(os.path.dirname(out.rstrip("/")), "run-pid.txt"), "w") as stream:
        stream.write(f"{child.pid}\n")  # for an abort trial only (scratch; never part of a bundle)
    code = child.wait()
    marker = os.path.join(os.environ["VSDX_ROOT"], "HOST-RESERVED")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "marker-after-exit.txt"), "w") as stream:
        stream.write(f"checked: {stamp}\nrun exit status: {code}\nhost reservation marker present: "
                     f"{'yes' if os.path.lexists(marker) else 'no'}\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
