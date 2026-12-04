#!/usr/bin/env python3
"""STV-T010 successor r1 runner.

n: the A-007 node, 20 runs on the candidate alternating with 20 on base 00569aa + the same patch (detached
   worktree), per-run time/load recorded.
a3: A-002 section 9 item 3 on the candidate, after waiting (poll 60 s, up to 3 h) until no pytest/Playwright/
   Renode process *of ours* (cwd or argv under the DX build root) exists; external processes are recorded only.
p: platform RV-T003 profile tests.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(os.environ["VSDX_ROOT"]) / "scratch" / "stv-t010"))
import run_acceptance as ra  # noqa: E402

ROOT = str(ra.VSDX)
NODE = ("tests/contract/test_autoverse_platform_mode.py::"
        "test_public_service_start_cancellation_releases_actual_owned_children")
BASE_WT = Path(ROOT) / "scratch" / "stv-t010-r1" / "base-wt"


def classify_all():
    """{'ours': {kind: n}, 'external': {kind: n}} excluding this runner's tree."""
    mine = ra.own_tree()
    out = {"ours": {}, "external": {}}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit() or int(proc.name) in mine:
            continue
        try:
            argv = [a.decode(errors="replace") for a in (proc / "cmdline").read_bytes().split(b"\0") if a]
            kind = ra.classify(argv)
            if not kind:
                continue
            try:
                cwd = os.readlink(proc / "cwd")
            except OSError:
                cwd = ""
        except OSError:
            continue
        side = "ours" if (cwd.startswith(ROOT) or any(ROOT in a for a in argv)) else "external"
        out[side][kind] = out[side].get(kind, 0) + 1
    return out


def sample():
    return f"{ra.now()} load1={ra.loadavg()} {json.dumps(classify_all(), sort_keys=True)}"


# Concurrency traces record ours and external separately.
ra.foreign = lambda: {k: [None] * v for k, v in classify_all()["ours"].items()}


class Monitor(ra.Monitor):
    def loop(self):
        with self.path.open("w") as f:
            while not self.stop:
                f.write(sample() + "\n")
                f.flush()
                for _ in range(20):
                    if self.stop:
                        break
                    time.sleep(1)


ra.Monitor = Monitor


def wait_idle_ours(out, label, limit_s=3 * 3600):
    start = time.monotonic()
    with (out / f"idle-{label}.txt").open("w") as f:
        while True:
            seen = classify_all()
            f.write(sample() + "\n")
            f.flush()
            if not seen["ours"]:
                f.write(f"{ra.now()} IDLE (ours): no pytest/playwright/renode process of ours\n")
                return True
            if time.monotonic() - start > limit_s:
                f.write(f"{ra.now()} TIMEOUT\n")
                return False
            time.sleep(60)


def stage_n(out, tmp):
    rows = []
    argv = [str(ra.STUDIO / ".venv/bin/python"), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE", NODE]
    ident = subprocess.run([str(ra.STUDIO / ".venv/bin/python"), "-c",
                            "import xverse_studio;print(xverse_studio.__file__)"], cwd=BASE_WT,
                           env=dict(ra.studio_env(tmp), PYTHONPATH=str(BASE_WT / "services/studio-api/src")),
                           capture_output=True, text=True)
    (out / "n-base-import-identity.txt").write_text(ident.stdout + ident.stderr)
    for i in range(1, 21):
        for side, cwd, env in (("base", BASE_WT, dict(ra.studio_env(tmp), PYTHONPATH=str(BASE_WT / "services/studio-api/src"))),
                               ("candidate", ra.STUDIO, ra.studio_env(tmp))):
            cid = f"n-{i:02d}-{side}"
            load0, t0 = ra.loadavg(), time.monotonic()
            code = ra.run(out, cid, argv, cwd, env, timeout=900)
            rows.append({"run": i, "side": side, "exit": code, "seconds": round(time.monotonic() - t0, 2),
                         "load1AtStart": load0, "startedAt": json.loads((out / cid / "times.json").read_text())["startedAt"]})
            (out / "n-summary.json").write_text(json.dumps(rows, indent=1) + "\n")


def stage_a3(out, tmp):
    if not wait_idle_ours(out, "a3"):
        return
    env = ra.studio_env(tmp)
    (tmp / "owned-3").mkdir(parents=True, exist_ok=True)
    ra.git_state(ra.STUDIO, out, "a3-git-before")
    args = [*ra.PFX, "--owned-failure-dir", str(tmp / "owned-3"), "--deselect", ra.X1, "--deselect", ra.X2,
            f"--junitxml={tmp}/full.xml", "tests"]
    code = ra.run(out, "a3-full", [str(ra.STUDIO / ".venv/bin/python"), *args], ra.STUDIO, env, timeout=3 * 3600)
    (out / "a3-full" / "pytest-argv.json").write_text(json.dumps(args) + "\n")
    ra.git_state(ra.STUDIO, out, "a3-git-after")
    v = subprocess.run(["python3", "-I", str(ra.A2 / "failure_signatures.py"), "check", "--junit", f"{tmp}/full.xml",
                        "--argv", str(out / "a3-full" / "pytest-argv.json"), "--exit-code", str(code), "--baseline",
                        str(ra.A2 / "failure-signatures.json"), "--scope", "full"], capture_output=True, text=True)
    (out / "a3-full" / "verdict.json").write_text(v.stdout)
    (out / "a3-full" / "verdict.stderr").write_text(v.stderr)
    (out / "a3-full" / "verdict.exit").write_text(f"{v.returncode}\n")
    if (tmp / "full.xml").exists():
        (out / "full.xml").write_bytes((tmp / "full.xml").read_bytes())


def stage_p(out, tmp):
    penv = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH"):
        penv.pop(key, None)
    penv.update(PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(tmp))
    ra.git_state(ra.PLATFORM, out, "p-platform-git")
    ra.run(out, "p-rtl-profile", [str(ra.PLATFORM / ".venv/bin/python"), "-m", "pytest", "-q", "-p", "no:cacheprovider",
                                  f"--junitxml={tmp}/p.xml", "tests/test_rtl_verification_profile.py"], ra.PLATFORM, penv)
    if (tmp / "p.xml").exists():
        (out / "p.xml").write_bytes((tmp / "p.xml").read_bytes())


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for stage in sys.argv[2:]:
        tmp = out / f"tmp-{stage}"
        subprocess.run(["rm", "-rf", str(tmp)], check=True)
        tmp.mkdir()
        with (out / "stages.log").open("a") as f:
            f.write(f"{ra.now()} stage {stage} start\n")
        {"n": stage_n, "a3": stage_a3, "p": stage_p}[stage](out, tmp)
        with (out / "stages.log").open("a") as f:
            f.write(f"{ra.now()} stage {stage} end\n")


if __name__ == "__main__":
    main()
