"""X9-01 experiment: a stall of the session's Renode process (SIGSTOP for STALL seconds) while GDB single-steps with a
breakpoint inserted, as heavy host load can cause. With GDB's default `remotetimeout` (2 s) GDB times out waiting for
the stub's acknowledgement and retransmits; with `set remotetimeout 30` it waits. Usage:
    python stall.py OUT REMOTETIMEOUT(default|<seconds>) STALL_SECONDS
Records the MI transcript, the RSP packet log and the outcome to OUT."""
import json, os, signal, sys, time
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["STUDIO_DX_WT"], "tests"))
sys.path.insert(0, os.path.join(os.environ["STUDIO_DX_WT"], "tests", "integration"))
import dx_native as N
import test_dx_pause_native as PA

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
timeout_setting, stall = sys.argv[2], float(sys.argv[3])
os.environ["DX_GDB_REMOTELOG_DIR"] = str(out / "rsp")
paths = N.firmware()
fw = {name: path.read_bytes() for name, path in paths.items()} | {"paths": paths}
launcher = N.Launcher(out / "launch").wait_up()
result = {"remotetimeout": timeout_setting, "stallSeconds": stall}
try:
    debug = PA.Debug(launcher, fw, "firmware-probe-live-irq")
    if timeout_setting != "default":
        debug.cli(f"set remotetimeout {timeout_setting}")
    result["remotetimeoutShown"] = debug.cli("show remotetimeout")[1]
    debug.cli("monitor start")
    debug.run_to("dx_probe_irq_armed")
    debug.mi("-break-insert IP_IRQHandler")
    renode = [p.pid for p in launcher.descendants() if p.name().startswith(("renode", "Renode", "mono"))]
    result["renodeProcesses"] = len(renode)
    steps, errors = 0, []
    while steps < 60:
        if steps == 20:
            # the stall begins while GDB is waiting: send the step, then stop the stub process
            for pid in renode:
                os.kill(pid, signal.SIGSTOP)
            debug.gdb.process.stdin.write("777-exec-step-instruction\n")
            debug.gdb.process.stdin.flush()
            time.sleep(stall)
            for pid in renode:
                os.kill(pid, signal.SIGCONT)
            stopped, lines = debug.gdb.wait_stopped(60)
            if not stopped:
                errors.append({"step": steps, "lines": lines[-6:]})
                break
        else:
            r, lines = debug.mi("-exec-step-instruction")
            if not r or "^running" not in r:
                errors.append({"step": steps, "result": r, "lines": lines[-6:]})
                break
            stopped, lines = debug.gdb.wait_stopped(60)
            if not stopped:
                errors.append({"step": steps, "lines": lines[-6:]})
                break
        steps += 1
        try:
            debug.pc()
        except Exception as error:  # a desynchronized reply
            errors.append({"step": steps, "pcError": repr(error)})
            break
    result.update(steps=steps, errors=errors)
    result["transcriptTail"] = debug.gdb.transcript[-80:] if hasattr(debug.gdb, "transcript") else None
    try:
        launcher.command(debug.run_id, "stop")
        launcher.wait_terminal(debug.run_id)
    except Exception as error:
        result["stopError"] = repr(error)
    debug.gdb.close()
finally:
    launcher.stop()
    (out / "result.json").write_text(json.dumps(result, indent=1, default=str))
    print(json.dumps({k: result.get(k) for k in ("remotetimeout", "stallSeconds", "steps", "errors")}, default=str)[:3000])
