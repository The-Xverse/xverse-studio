#!/usr/bin/env python3
"""Logging wrapper for arm-none-eabi-gdb (DX-T009 r1, L-07 raw log): relays stdin/stdout unchanged, appends every
line Cortex-Debug writes to GDB (its MI commands) to $DX_GDB_LOG, and asks GDB to log the remote protocol packets
to $DX_GDB_LOG.remote (`set remotelogfile`). It executes nothing but the real GDB."""
import os, subprocess, sys, threading
real = os.environ["DX_REAL_GDB"]
log = os.environ["DX_GDB_LOG"]
argv = [real, "-iex", f"set remotelogfile {log}.remote", *sys.argv[1:]]
with open(log, "a") as stream:
    stream.write("ARGV " + " ".join(sys.argv[1:]) + "\n")
child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=sys.stdout.fileno(), stderr=sys.stderr.fileno())
def pump():
    with open(log, "a", buffering=1) as stream:
        for line in iter(sys.stdin.buffer.readline, b""):
            stream.write(line.decode("utf-8", "replace"))
            try:
                child.stdin.write(line); child.stdin.flush()
            except OSError:
                break
    try:
        child.stdin.close()
    except OSError:
        pass
threading.Thread(target=pump, daemon=True).start()
sys.exit(child.wait())
