"""Numeric load gate for counted DX evidence runs (DX-T009 r2, erratum E-30; the A-002 E2/E2a rule of 024).

`gate.py wait LOG LABEL [MAX_SECONDS]`: waits (bounded, default 3 h) until the host is quiet (`hostcheck.py check`:
no reservation of another workload, no process of another worktree) and the 1- and 5-minute load averages are both
<= 6.0; appends one line to LOG; exit 0 when the run may start, 3 on timeout.
`gate.py verdict SAMPLES START END OUT`: the verdict of a run from the 10 s samples (`hostcheck.py sample`) whose
time lies in [START, END]: `void` if any 1-minute sample exceeds 8.0 or no sample fell in the window; `invalid` if a
sample shows a process of another worktree or another workload's reservation (quiet-host rule); else `valid`.
The verdict is decided from the samples only, never from the test outcome. Writes OUT (JSON) and prints it.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
START_LIMIT, VOID_LIMIT, POLL = 6.0, 8.0, 30


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def wait(log, label, max_seconds):
    end = time.monotonic() + max_seconds
    while True:
        check = subprocess.run([sys.executable, "-I", str(HERE / "hostcheck.py"), "check"], capture_output=True,
                               text=True)
        load1, load5 = (float(value) for value in Path("/proc/loadavg").read_text().split()[:2])
        ready = check.returncode == 0 and load1 <= START_LIMIT and load5 <= START_LIMIT
        if ready or time.monotonic() >= end:
            with open(log, "a") as stream:
                stream.write(f"{now()} {label} {'start' if ready else 'gate-timeout'} load1={load1} load5={load5} "
                             f"quiet={int(check.returncode == 0)}\n")
            return 0 if ready else 3
        time.sleep(POLL)


def verdict(samples, start, end, out):
    rows, loads, busy = [], [], 0
    for line in Path(samples).read_text().splitlines():
        parts = line.split()
        if len(parts) < 3 or not parts[1].startswith("load=") or not (start <= parts[0] <= end):
            continue
        load1 = float(parts[1][len("load="):])
        rows.append(parts[0])
        loads.append(load1)
        busy += int("busy=1" in line)
    above = [value for value in loads if value > VOID_LIMIT]
    if not loads or above:
        result = "void"
    elif busy:
        result = "invalid"
    else:
        result = "valid"
    value = {"verdict": result, "start": start, "end": end, "samples": len(loads),
             "load1Max": max(loads) if loads else None, "samplesAbove8": len(above), "busySamples": busy,
             "rule": "start load1 and load5 <= 6.0 (gate wait); void if any 1-minute sample > 8.0 or no sample; "
                     "invalid if another worktree's process or reservation was sampled"}
    Path(out).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    print(json.dumps(value, sort_keys=True))
    return 0


if __name__ == "__main__":
    if sys.argv[1] == "wait":
        sys.exit(wait(sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) > 4 else 10800))
    sys.exit(verdict(*sys.argv[2:6]))
