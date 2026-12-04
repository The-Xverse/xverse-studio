#!/usr/bin/env python3
"""A-002 section 9 repeat after S-R, under errata E1 (process scope) and E2 (numeric load gate).

Usage: gate_run.py OUT

E2 gate (evidence tooling, not product code):
- a host reservation marker `<build root>/HOST-RESERVED` (purpose and start time only) exists from before the
  first wait until the end;
- a gated run starts only when load1 <= 6.0 and load5 <= 6.0, no pytest/Playwright/Renode process of this work's
  other worktrees or build root runs, and no npm/node/npx process from the studio-dx worktree runs;
- load1/5/15 are sampled every 10 s for the whole gated run into a retained log (hashed in gate-*.json);
- a run with any load1 sample > 8.0 is VOID (neither pass nor fail; retained; repeated, at most MAX_RUNS times);
- otherwise the run counts as is, and the failure_signatures.py check result stands as computed.
Items 1, 2 and 4 run first (process-isolated, not load-gated); item 3 runs under the gate.
"""
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(os.environ["VSDX_ROOT"]) / "scratch" / "stv-t010-r1"))
import run_r1 as r1  # noqa: E402  (ours/external classification and the 20 s concurrency monitor)

ra = r1.ra
ROOT = Path(os.environ["VSDX_ROOT"])
MARKER = ROOT / "HOST-RESERVED"
DX = str(ROOT / "worktrees" / "studio-dx")
START_MAX, VOID_ABOVE, SAMPLE_S, MAX_RUNS, WAIT_S = 6.0, 8.0, 10, 4, 3 * 3600


def loads():
    return [float(x) for x in Path("/proc/loadavg").read_text().split()[:3]]


def dx_node_processes():
    mine, n = ra.own_tree(), 0
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit() or int(proc.name) in mine:
            continue
        try:
            argv = [a.decode(errors="replace") for a in (proc / "cmdline").read_bytes().split(b"\0") if a]
            cwd = os.readlink(proc / "cwd")
        except OSError:
            continue
        if argv and os.path.basename(argv[0]) in {"npm", "node", "npx"} and (cwd.startswith(DX) or any(DX in a for a in argv)):
            n += 1
    return n


def state():
    seen = r1.classify_all()
    l1, l5, l15 = loads()
    return {"t": ra.now(), "load1": l1, "load5": l5, "load15": l15, "ours": seen["ours"], "external": seen["external"],
            "dxNode": dx_node_processes()}


def wait_gate(path, load_gated):
    start = time.monotonic()
    with path.open("w") as f:
        while True:
            s = state()
            f.write(json.dumps(s, sort_keys=True) + "\n")
            f.flush()
            ok = not s["ours"] and not s["dxNode"] and (not load_gated or (s["load1"] <= START_MAX and s["load5"] <= START_MAX))
            if ok:
                f.write(json.dumps({"t": ra.now(), "gate": "OPEN"}) + "\n")
                return True
            if time.monotonic() - start > WAIT_S:
                f.write(json.dumps({"t": ra.now(), "gate": "TIMEOUT"}) + "\n")
                return False
            time.sleep(10 if load_gated else 30)


class LoadLog:
    def __init__(self, path):
        self.path, self.stop, self.samples = path, threading.Event(), []

    def __enter__(self):
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()
        return self

    def loop(self):
        with self.path.open("w") as f:
            while not self.stop.is_set():
                s = state()
                self.samples.append(s)
                f.write(json.dumps(s, sort_keys=True) + "\n")
                f.flush()
                self.stop.wait(SAMPLE_S)

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()


def item3(out, n, env):
    tmp = out / f"tmp-a3-{n}"
    (tmp / "owned-3").mkdir(parents=True, exist_ok=True)
    cid = f"a3-full-run{n}"
    args = [*ra.PFX, "--owned-failure-dir", str(tmp / "owned-3"), "--deselect", ra.X1, "--deselect", ra.X2,
            f"--junitxml={tmp}/full.xml", "tests"]
    ra.git_state(ra.STUDIO, out, f"{cid}-git-before")
    with LoadLog(out / f"{cid}-load.jsonl") as log:
        code = ra.run(out, cid, [str(ra.STUDIO / ".venv/bin/python"), *args], ra.STUDIO, env, timeout=3 * 3600)
    ra.git_state(ra.STUDIO, out, f"{cid}-git-after")
    (out / cid / "pytest-argv.json").write_text(json.dumps(args) + "\n")
    v = subprocess.run(["python3", "-I", str(ra.A2 / "failure_signatures.py"), "check", "--junit", f"{tmp}/full.xml",
                        "--argv", str(out / cid / "pytest-argv.json"), "--exit-code", str(code), "--baseline",
                        str(ra.A2 / "failure-signatures.json"), "--scope", "full"], capture_output=True, text=True)
    (out / cid / "verdict.json").write_text(v.stdout)
    (out / cid / "verdict.exit").write_text(f"{v.returncode}\n")
    if (tmp / "full.xml").exists():
        (out / f"{cid}.xml").write_bytes((tmp / "full.xml").read_bytes())
    peak = max((s["load1"] for s in log.samples), default=None)
    gate = {"run": n, "samples": len(log.samples), "maxLoad1": peak, "voidAbove": VOID_ABOVE,
            "void": peak is None or peak > VOID_ABOVE, "pytestExit": code, "checkExit": v.returncode,
            "loadLogSha256": "sha256:" + hashlib.sha256((out / f"{cid}-load.jsonl").read_bytes()).hexdigest()}
    (out / f"gate-{cid}.json").write_text(json.dumps(gate, indent=1) + "\n")
    return gate


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    started = ra.now()
    MARKER.write_text(f"purpose: A-002 section 9 acceptance run (STV-T010, after S-R) under errata E1/E2\nstarted: {started}\n")
    summary = {"markerCreated": started, "runs": []}
    try:
        tmp = out / "tmp-items"
        (tmp / "owned-1").mkdir(parents=True, exist_ok=True)
        env = ra.studio_env(tmp)
        py = str(ra.STUDIO / ".venv/bin/python")
        if not wait_gate(out / "gate-wait-items.jsonl", load_gated=False):
            summary["result"] = "TIMEOUT before items 1/2/4"
            return
        ra.git_state(ra.STUDIO, out, "items-git-before")
        ident = subprocess.run([py, "-c", "import os,sys,xverse_studio,pytest,json,glob;print(xverse_studio.__file__);"
                                "print(sys.version.split()[0], pytest.__version__);"
                                "print(json.load(open(glob.glob(os.path.join(os.path.dirname(os.path.dirname(pytest.__file__)),'xverse_xdl-*.dist-info','direct_url.json'))[0]))['vcs_info']['commit_id'])"],
                               cwd=ra.STUDIO, env=env, capture_output=True, text=True)
        (out / "import-identity.txt").write_text(ident.stdout + ident.stderr)
        six = ["tests/contract/test_profiles.py", "tests/integration/test_model_roundtrip.py",
               "tests/integration/test_project_import.py", "tests/integration/test_project_inspection.py",
               "tests/integration/test_deployment_variants.py", "tests/platform/test_root_ownership.py"]
        ra.run(out, "a1-edited", [py, *ra.PFX, "--owned-failure-dir", str(tmp / "owned-1"),
                                  f"--junitxml={tmp}/edited.xml", *six], ra.STUDIO, env)
        if (tmp / "edited.xml").exists():
            (out / "edited.xml").write_bytes((tmp / "edited.xml").read_bytes())
        ra.run(out, "a2-checker", [py, "scripts/check_platform_compatibility.py"], ra.STUDIO, env)
        ra.run(out, "a4-typecheck", ["npm", "run", "typecheck"], ra.STUDIO, env)
        for n in range(1, MAX_RUNS + 1):
            if not wait_gate(out / f"gate-wait-a3-run{n}.jsonl", load_gated=True):
                summary["runs"].append({"run": n, "gate": "TIMEOUT"})
                break
            (out / f"tmp-env-{n}").mkdir(parents=True, exist_ok=True)
            gate = item3(out, n, ra.studio_env(out / f"tmp-env-{n}"))
            summary["runs"].append(gate)
            if not gate["void"]:
                break
    finally:
        MARKER.unlink(missing_ok=True)
        summary["markerRemoved"] = ra.now()
        (out / "gate-summary.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main()
