"""X9-01 experiment 2: under heavy self-generated CPU load a debug session can miss its 10 s startup budget
(startup-timeout). The PA helper's wait_ready also returns on a failed session, after which GDB connects to the
published path. Records, per attempt, the projection outcome and GDB's connect result. Usage: refused.py OUT N"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["STUDIO_DX_WT"], "tests"))
import dx_native as N

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
paths = N.firmware()
data = paths["firmware-probe"].read_bytes()
launcher = N.Launcher(out / "launch").wait_up()
attempts = []
try:
    for index in range(int(sys.argv[2])):
        run_id, _p = launcher.session(data, N.debug_session(N.workspace_key()))
        value = launcher.wait_ready(run_id)  # returns on ready OR on stopped/failed (the PA helper's predicate)
        entry = {"readiness": value["readiness"]["status"], "state": value["state"], "stopReason": value.get("stopReason")}
        attach = (value.get("debug") or {}).get("attach")
        entry["attach"] = bool(attach)
        if attach:
            gdb = N.GdbMi(paths["firmware-probe"])
            result, lines = gdb.command(f"-target-select extended-remote {attach['socketPath']}")
            entry["connect"] = result
            gdb.close()
        final = launcher.wait_terminal(run_id, timeout=180)
        entry["final"] = [final["state"], final.get("stopReason"), final["cleanup"], final.get("reasonCodes")]
        attempts.append(entry)
        print(json.dumps(entry), flush=True)
finally:
    launcher.stop()
    (out / "attempts.json").write_text(json.dumps(attempts, indent=1))
