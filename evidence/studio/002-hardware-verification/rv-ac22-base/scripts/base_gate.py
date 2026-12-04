#!/usr/bin/env python3
"""RV-AC22 fresh base classification (review T10R3-01): the six-file Linux browser selection on a separate detached
worktree of Studio base 00569aa with its own .venv and node_modules (from its own lockfiles, offline), under the
A-002 E1+E2 gate as extended by erratum E2a (marker, start load1/load5 <= 6.0, nothing of this work running, 10 s
load samples, void above 8.0, at most MAX_SETS sets).

Usage: base_gate.py OUT BASE_WORKTREE
"""
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(os.environ["VSDX_ROOT"]) / "scratch" / "stv-t010-sr"))
import gate_run as g  # noqa: E402
sys.path.insert(0, str(Path(__file__).parent))
import gate_v2  # noqa: E402,F401  (fixed E1 process check: every process of this work)

ra = g.ra
MAX_SETS = 3


def launcher(base, data, port, env, log):
    data.mkdir(parents=True, exist_ok=True)
    argv = [str(base / ".venv/bin/python"), "-I", "-m", "xverse_studio.host.launcher", "--data-dir", str(data),
            "--port", str(port), "--static-dir", str(base / "apps/studio-web/dist")]
    proc = subprocess.Popen(argv, cwd=base, env=env, stdout=log, stderr=subprocess.STDOUT)
    end = time.monotonic() + 90
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"launcher exited {proc.returncode}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as response:
                if response.status == 200 and (data / "bootstrap.json").exists():
                    return proc, argv
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError("launcher readiness timed out")


def one_set(out, base, n):
    run = out / f"set{n}"
    tmp = run / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env = ra.studio_env(tmp)
    env.pop("PYTHONPATH")
    ident = subprocess.run([str(base / ".venv/bin/python"), "-I", "-c",
                            "import xverse_studio,json,glob,os,sys;print(xverse_studio.__file__);print(sys.version.split()[0]);"
                            "p=glob.glob(os.path.join(sys.prefix,'lib','python3.13','site-packages','xverse_xdl-*.dist-info','direct_url.json'));"
                            "print(json.load(open(p[0]))['vcs_info']['commit_id'])"],
                           cwd=base, env=env, capture_output=True, text=True)
    run.mkdir(parents=True, exist_ok=True)
    (run / "base-import-identity.txt").write_text(ident.stdout + ident.stderr)
    ra.git_state(base, run, "base-git-before")
    cid = "c1-linux-selection-base"
    d = run / cid
    d.mkdir(parents=True, exist_ok=True)
    data = base / ".studio-local/browser-tests/rv-ac22-base"
    subprocess.run(["rm", "-rf", str(data)], check=True)
    env["STUDIO_BROWSER_REPORT"] = str(tmp / f"{cid}.browser-report.json")
    env["STUDIO_BROWSER_OUTPUT"] = str(tmp / f"{cid}-browser")
    linux6 = json.loads(ra.SELECTION.read_text())["browser"]["argv"][4:]
    with g.LoadLog(out / f"set{n}-load.jsonl") as log:
        port = ra.free_port()
        with (d / "launcher.log").open("wb") as llog:
            proc, largv = launcher(base, data, port, env, llog)
            (d / "launcher-argv.json").write_text(json.dumps(largv) + "\n")
            env.update(STUDIO_BASE_URL=f"http://127.0.0.1:{port}", STUDIO_BROWSER_DATA=str(data))
            try:
                ra.run(run, cid, ["npm", "run", "test:e2e", "--", *linux6], base, env, timeout=3 * 3600)
            finally:
                (d / "launcher.exit").write_text(f"{ra.stop_launcher(proc)}\n")
    subprocess.run(["rm", "-rf", str(data)], check=True)
    ra.git_state(base, run, "base-git-after")
    if (tmp / f"{cid}.browser-report.json").exists():
        (run / f"{cid}.browser-report.json").write_bytes((tmp / f"{cid}.browser-report.json").read_bytes())
    peak = max((s["load1"] for s in log.samples), default=None)
    ours = sum(1 for s in log.samples if s["ours"])
    verdict = {"set": n, "samples": len(log.samples), "maxLoad1": peak, "voidAbove": g.VOID_ABOVE,
               "void": peak is None or peak > g.VOID_ABOVE, "oursSamplesDuringRun": ours,
               "e1Invalid": ours > 0, "e1Overlap": sorted({k for s in log.samples for k in s["ours"]}),
               "loadLogSha256": "sha256:" + hashlib.sha256((out / f"set{n}-load.jsonl").read_bytes()).hexdigest(),
               "exit": (d / "exit").read_text().strip()}
    (out / f"gate-set{n}.json").write_text(json.dumps(verdict, indent=1) + "\n")
    return verdict


def main():
    out, base = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    started = ra.now()
    g.MARKER.write_text(f"purpose: RV-AC22 fresh base browser classification (STV-T010) under A-002 errata E1/E2/E2a\nstarted: {started}\n")
    summary = {"markerCreated": started, "sets": []}
    try:
        for n in range(1, MAX_SETS + 1):
            if not g.wait_gate(out / f"gate-wait-set{n}.jsonl", load_gated=True):
                summary["sets"].append({"set": n, "gate": "TIMEOUT"})
                break
            verdict = one_set(out, base, n)
            summary["sets"].append(verdict)
            if not verdict["void"] and not verdict["e1Invalid"]:
                break
    finally:
        g.MARKER.unlink(missing_ok=True)
        summary["markerRemoved"] = ra.now()
        (out / "gate-summary.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main()
