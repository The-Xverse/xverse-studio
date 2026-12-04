#!/usr/bin/env python3
"""RV-AC22 exact-pair browser clause under the A-002 E1+E2 gate (evidence tooling, no product code).

Usage: browser_gate.py OUT

Runs, on the clean Studio checkout and platform F (or its specs-only descendant):
  b0 SDK Linux selection (78 node IDs; test-owned native exchange from the earlier STV-T010 build, native sources
     unchanged since 7e6f91e3 by the S-R native-bridge guard)
  c0 npm run build
  c1 the six ledger browser files on a reference launcher whose data root is <studio>/.studio-local/browser-tests/*
  c2 hardware-verification, c3 hardware-artifacts, c4 hardware-comparison (own native launchers)
  c5 the four frozen-rerun specs on a reference launcher
  c6 the STV-T009 hardware rerun probe
The whole set is one gated run: HOST-RESERVED marker present; start only with load1, load5 <= 6.0, nothing of this
work and no studio-dx npm/node process running; load sampled every 10 s; any load1 sample > 8.0 makes the whole set
VOID (retained, repeated, at most MAX_RUNS times).
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import gate_run as g  # noqa: E402  (marker, gate wait, 10 s load log, ours/external classification)

ra = g.ra
MAX_RUNS = 3
EXCHANGE = ra.VSDX / "scratch/stv-t010/run1/sdk-native-build-g/tests/maestro_public/native/xverse_maestro_public_native_exchange"


def reference_set(out, tmp, cid, specs, data):
    env = ra.studio_env(tmp)
    env.pop("PYTHONPATH")
    env["STUDIO_BROWSER_REPORT"] = str(tmp / f"{cid}.browser-report.json")
    env["STUDIO_BROWSER_OUTPUT"] = str(tmp / f"{cid}-browser")
    d = out / cid
    d.mkdir(parents=True, exist_ok=True)
    subprocess.run(["rm", "-rf", str(data)], check=True)
    port = ra.free_port()
    with (d / "launcher.log").open("wb") as log:
        proc, largv = ra.launcher(data, port, ra.STUDIO / "apps/studio-web/dist", ra.STUDIO, env, log)
        (d / "launcher-argv.json").write_text(json.dumps(largv) + "\n")
        env.update(STUDIO_BASE_URL=f"http://127.0.0.1:{port}", STUDIO_BROWSER_DATA=str(data))
        try:
            ra.run(out, cid, ["npm", "run", "test:e2e", "--", *specs], ra.STUDIO, env, timeout=3 * 3600)
        finally:
            (d / "launcher.exit").write_text(f"{ra.stop_launcher(proc)}\n")
    subprocess.run(["rm", "-rf", str(data)], check=True)  # private session data is never retained
    report = tmp / f"{cid}.browser-report.json"
    if report.exists():
        (out / f"{cid}.browser-report.json").write_bytes(report.read_bytes())


def one_set(out, n):
    run = out / f"set{n}"
    tmp = run / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    ra.git_state(ra.STUDIO, run, "studio-git-before")
    ra.git_state(ra.PLATFORM, run, "platform-git-before")
    sel = json.loads(ra.SELECTION.read_text())
    with g.LoadLog(out / f"set{n}-load.jsonl") as log:
        penv = dict(os.environ)
        for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH"):
            penv.pop(key, None)
        penv.update(PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(tmp), XVERSE_MPX_NATIVE_EXCHANGE=str(EXCHANGE))
        ra.run(run, "b0-sdk-selection", [str(ra.PLATFORM / ".venv/bin/python"), "-m", "pytest", "-q", "-p", "no:cacheprovider",
               f"--junitxml={tmp}/b0.xml", *sel["python"]["xverse-platform"]["nodeIds"]], ra.PLATFORM, penv, timeout=3600)
        env = ra.studio_env(tmp)
        env.pop("PYTHONPATH")
        ra.run(run, "c0-build", ["npm", "run", "build"], ra.STUDIO, env)
        linux6 = sel["browser"]["argv"][4:]
        reference_set(run, tmp, "c1-linux-selection", linux6, ra.STUDIO / ".studio-local/browser-tests/rv-ac22-c1")
        ra.browser(run, tmp, "c2-hardware-verification", ["tests/e2e/hardware-verification.spec.ts"])
        ra.browser(run, tmp, "c3-hardware-artifacts", ["tests/e2e/hardware-artifacts.spec.ts"])
        ra.browser(run, tmp, "c4-hardware-comparison", ["tests/e2e/hardware-comparison.spec.ts"])
        reference_set(run, tmp, "c5-frozen-rerun", ["tests/e2e/frozen-rerun-acknowledgements.spec.ts",
                                                    "tests/e2e/frozen-rerun-completion.spec.ts",
                                                    "tests/e2e/frozen-rerun-receipt-guards.spec.ts",
                                                    "tests/e2e/frozen-rerun-rejections.spec.ts"],
                      ra.STUDIO / ".studio-local/browser-tests/rv-ac22-c5")
        ra.browser(run, tmp, "c6-hardware-rerun-probe", None,
                   config="evidence/studio/002-hardware-verification/stv-t009/probe/playwright.config.ts")
    ra.git_state(ra.STUDIO, run, "studio-git-after")
    if (tmp / "b0.xml").exists():
        (run / "b0.xml").write_bytes((tmp / "b0.xml").read_bytes())
    peak = max((s["load1"] for s in log.samples), default=None)
    verdict = {"set": n, "samples": len(log.samples), "maxLoad1": peak, "voidAbove": g.VOID_ABOVE,
               "void": peak is None or peak > g.VOID_ABOVE,
               "loadLogSha256": "sha256:" + hashlib.sha256((out / f"set{n}-load.jsonl").read_bytes()).hexdigest(),
               "exits": {d.name: (d / "exit").read_text().strip() for d in sorted(run.iterdir()) if (d / "exit").exists()}}
    (out / f"gate-set{n}.json").write_text(json.dumps(verdict, indent=1) + "\n")
    return verdict


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    started = ra.now()
    g.MARKER.write_text(f"purpose: RV-AC22 exact-pair browser clause (STV-T010) under A-002 errata E1/E2\nstarted: {started}\n")
    summary = {"markerCreated": started, "sets": []}
    try:
        for n in range(1, MAX_RUNS + 1):
            if not g.wait_gate(out / f"gate-wait-set{n}.jsonl", load_gated=True):
                summary["sets"].append({"set": n, "gate": "TIMEOUT"})
                break
            verdict = one_set(out, n)
            summary["sets"].append(verdict)
            if not verdict["void"]:
                break
    finally:
        g.MARKER.unlink(missing_ok=True)
        summary["markerRemoved"] = ra.now()
        (out / "gate-summary.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main()
