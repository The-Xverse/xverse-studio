#!/usr/bin/env python3
"""STV-T010 idle-host acceptance runner (Studio 002 / platform 024).

Usage: run_acceptance.py OUT STAGE [STAGE ...]   (stages: a, b, c, base)
Every command records argv.json, exit, console log, start/finish times and a concurrency trace.
Before each stage it waits (poll 60 s, up to 3 h) until no foreign pytest/playwright/renode process exists.
"""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

VSDX = Path(os.environ["VSDX_ROOT"])
STUDIO = Path(os.environ["STUDIO_WT"])
PLATFORM = Path(os.environ["PLATFORM_WT"])
A2 = PLATFORM / "specs/024-rtl-verification-studio/egm/amendments/A-002"
SELECTION = PLATFORM / "specs/024-rtl-verification-studio/contracts/linux-regression-selection.json"
X1 = "tests/contract/test_capabilities.py::test_studio_required_hosts_and_verified_hosts_are_separate_from_provider_declarations"
X2 = "tests/contract/test_platform_argus.py::test_unsupported_host_reports_actionable_integration_limit"
PFX = ["-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "xfail_strict=true", "-rfE"]
SHELLS = {"bash", "sh", "dash", "zsh", "tail", "grep", "sed", "awk", "pgrep", "less", "cat", "watch", "tee", "head"}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def own_tree():
    """PIDs of this runner and all its descendants."""
    children = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            ppid = int((proc / "stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            continue
        children.setdefault(ppid, []).append(int(proc.name))
    mine, stack = set(), [os.getpid()]
    while stack:
        pid = stack.pop()
        if pid in mine:
            continue
        mine.add(pid)
        stack.extend(children.get(pid, ()))
    return mine


def classify(argv):
    """Return 'pytest' / 'playwright' / 'renode' / None for one process argv (token based)."""
    if not argv:
        return None
    base = os.path.basename(argv[0])
    if base in SHELLS:
        return None
    for i, token in enumerate(argv):
        if token == "-m" and i + 1 < len(argv) and argv[i + 1] == "pytest":
            return "pytest"
    if base in {"pytest", "py.test"}:
        return "pytest"
    joined = [os.path.basename(t) for t in argv[:3]]
    if any("playwright" in t for t in joined) or any("/@playwright/" in t or "playwright/cli" in t for t in argv[:3]):
        return "playwright"
    if "headless_shell" in base or "chrome-headless-shell" in base or "/ms-playwright/" in argv[0]:
        return "playwright"
    if base.lower().startswith("renode") or any(t.endswith("Renode.dll") for t in argv[:3]):
        return "renode"
    return None


def foreign():
    mine = own_tree()
    found = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit() or int(proc.name) in mine:
            continue
        try:
            argv = [a.decode(errors="replace") for a in (proc / "cmdline").read_bytes().split(b"\0") if a]
        except OSError:
            continue
        kind = classify(argv)
        if kind:
            found.setdefault(kind, []).append(os.path.basename(argv[0]))
    return found


def loadavg():
    return Path("/proc/loadavg").read_text().split()[0]


def wait_idle(out, label, limit_s=3 * 3600):
    log = out / f"idle-{label}.txt"
    start = time.monotonic()
    with log.open("w") as f:
        while True:
            seen = foreign()
            f.write(f"{now()} load1={loadavg()} foreign={json.dumps({k: len(v) for k, v in seen.items()})}\n")
            f.flush()
            if not seen:
                f.write(f"{now()} IDLE: no foreign pytest/playwright/renode process\n")
                return True
            if time.monotonic() - start > limit_s:
                f.write(f"{now()} TIMEOUT: host not idle after {limit_s} s\n")
                return False
            time.sleep(60)


class Monitor:
    def __init__(self, path):
        self.path, self.stop = path, False

    def __enter__(self):
        import threading
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()
        return self

    def loop(self):
        with self.path.open("w") as f:
            while not self.stop:
                seen = foreign()
                f.write(f"{now()} load1={loadavg()} foreign={json.dumps({k: len(v) for k, v in seen.items()})}\n")
                f.flush()
                for _ in range(20):
                    if self.stop:
                        break
                    time.sleep(1)

    def __exit__(self, *exc):
        self.stop = True
        self.thread.join()


def run(out, cid, argv, cwd, env, timeout=None):
    d = out / cid
    d.mkdir(parents=True, exist_ok=True)
    (d / "argv.json").write_text(json.dumps(argv) + "\n")
    (d / "cwd.txt").write_text(str(cwd) + "\n")
    t0 = now()
    with Monitor(d / "concurrency.txt"), (d / "console.log").open("wb") as log:
        try:
            code = subprocess.run(argv, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                  timeout=timeout).returncode
            timed_out = False
        except subprocess.TimeoutExpired:
            code, timed_out = 124, True
    (d / "exit").write_text(f"{code}\n")
    (d / "times.json").write_text(json.dumps({"startedAt": t0, "finishedAt": now(), "timedOut": timed_out}) + "\n")
    return code


def studio_env(tmp):
    env = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
        env.pop(key, None)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(STUDIO / "services/studio-api/src"), TMPDIR=str(tmp))
    return env


def git_state(repo, out, name):
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout
    status = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout
    (out / f"{name}.txt").write_text(f"head {head}status-porcelain-lines {len(status.splitlines())}\n{status}")


def stage_a(out, tmp):
    if not wait_idle(out, "a"):
        return
    env = studio_env(tmp)
    py = str(STUDIO / ".venv/bin/python")
    git_state(STUDIO, out, "a-git-before")
    ident = subprocess.run([py, "-c", "import os,sys,xverse_studio,pytest;print(xverse_studio.__file__);"
                            "print(sys.version.split()[0], pytest.__version__);"
                            "print({k:os.environ.get(k) for k in ('PYTEST_ADDOPTS','PYTEST_PLUGINS',"
                            "'PYTEST_DISABLE_PLUGIN_AUTOLOAD','PYTHONPATH')})"],
                           cwd=STUDIO, env=env, capture_output=True, text=True)
    (out / "a-import-identity.txt").write_text(ident.stdout + ident.stderr)
    for sub in ("owned-1", "owned-3"):
        (tmp / sub).mkdir(parents=True, exist_ok=True)
    six = ["tests/contract/test_profiles.py", "tests/integration/test_model_roundtrip.py",
           "tests/integration/test_project_import.py", "tests/integration/test_project_inspection.py",
           "tests/integration/test_deployment_variants.py", "tests/platform/test_root_ownership.py"]
    run(out, "a1-edited", [py, *PFX, "--owned-failure-dir", str(tmp / "owned-1"),
                           f"--junitxml={tmp}/edited.xml", *six], STUDIO, env)
    run(out, "a2-checker", [py, "scripts/check_platform_compatibility.py"], STUDIO, env)
    run(out, "a4-typecheck", ["npm", "run", "typecheck"], STUDIO, env)
    full_args = [*PFX, "--owned-failure-dir", str(tmp / "owned-3"), "--deselect", X1, "--deselect", X2,
                 f"--junitxml={tmp}/full.xml", "tests"]
    if not wait_idle(out, "a3"):
        return
    code = run(out, "a3-full", [py, *full_args], STUDIO, env, timeout=3 * 3600)
    (out / "a3-full" / "pytest-argv.json").write_text(json.dumps(full_args) + "\n")
    git_state(STUDIO, out, "a-git-after")
    verdict = subprocess.run(["python3", "-I", str(A2 / "failure_signatures.py"), "check", "--junit",
                              f"{tmp}/full.xml", "--argv", str(out / "a3-full" / "pytest-argv.json"),
                              "--exit-code", str(code), "--baseline", str(A2 / "failure-signatures.json"),
                              "--scope", "full"], capture_output=True, text=True)
    (out / "a3-full" / "verdict.json").write_text(verdict.stdout)
    (out / "a3-full" / "verdict.stderr").write_text(verdict.stderr)
    (out / "a3-full" / "verdict.exit").write_text(f"{verdict.returncode}\n")
    for name in ("edited.xml", "full.xml"):
        if (tmp / name).exists():
            (out / name).write_bytes((tmp / name).read_bytes())


def stage_b(out, tmp):
    if not wait_idle(out, "b"):
        return
    sel = json.loads(SELECTION.read_text())
    git_state(PLATFORM, out, "b-platform-git-before")
    git_state(STUDIO, out, "b-studio-git-before")
    penv = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH"):
        penv.pop(key, None)
    penv.update(PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(tmp))
    ppy = str(PLATFORM / ".venv/bin/python")
    base = ["-m", "pytest", "-q", "-p", "no:cacheprovider"]
    run(out, "b1-sdk-selection", [ppy, *base, f"--junitxml={tmp}/b1.xml", *sel["python"]["xverse-platform"]["nodeIds"]],
        PLATFORM, penv, timeout=3600)
    run(out, "b2-m55-fixture", [ppy, *base, f"--junitxml={tmp}/b2.xml", "examples/rtl-cosim/m55-apb3/tests/"],
        PLATFORM, penv, timeout=3600)
    run(out, "b3-rtl-profile", [ppy, *base, f"--junitxml={tmp}/b3.xml", "tests/test_rtl_verification_profile.py"],
        PLATFORM, penv, timeout=3600)
    nodes = sel["python"]["xverse-studio"]["nodeIds"]
    assert not {e["nodeId"] for e in sel["excluded"]} & set(nodes)
    run(out, "b4-studio-selection", [str(STUDIO / ".venv/bin/python"), *base, f"--junitxml={tmp}/b4.xml", *nodes],
        STUDIO, studio_env(tmp), timeout=3600)
    git_state(PLATFORM, out, "b-platform-git-after")
    git_state(STUDIO, out, "b-studio-git-after")
    for name in ("b1.xml", "b2.xml", "b3.xml", "b4.xml"):
        if (tmp / name).exists():
            (out / name).write_bytes((tmp / name).read_bytes())


def launcher(data, port, static, cwd, env, log):
    data.mkdir(parents=True, exist_ok=True)
    argv = [str(STUDIO / ".venv/bin/python"), "-I", "-m", "xverse_studio.host.launcher", "--data-dir", str(data),
            "--port", str(port), "--static-dir", str(static)]
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"launcher exited {proc.returncode}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as response:
                if response.status == 200 and (data / "bootstrap.json").exists():
                    return proc, argv
        except OSError:
            pass
        time.sleep(1)
    proc.send_signal(signal.SIGINT)
    raise RuntimeError("launcher readiness timed out")


def stop_launcher(proc):
    proc.send_signal(signal.SIGINT)
    try:
        return proc.wait(timeout=60)
    except subprocess.TimeoutExpired:
        proc.terminate()
        return proc.wait(timeout=30)


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def browser(out, tmp, cid, specs, reference=False, config=None):
    env = studio_env(tmp)
    env.pop("PYTHONPATH")  # launchers run with -I from the checkout's editable install
    env["STUDIO_BROWSER_REPORT"] = str(tmp / f"{cid}.browser-report.json")
    env["STUDIO_BROWSER_OUTPUT"] = str(tmp / f"{cid}-browser")
    proc = None
    d = out / cid
    d.mkdir(parents=True, exist_ok=True)
    if reference:
        port, data = free_port(), tmp / f"{cid}-reference.private"
        with (d / "launcher.log").open("wb") as log:
            proc, largv = launcher(data, port, STUDIO / "apps/studio-web/dist", STUDIO, env, log)
            (d / "launcher-argv.json").write_text(json.dumps(largv) + "\n")
            env.update(STUDIO_BASE_URL=f"http://127.0.0.1:{port}", STUDIO_BROWSER_DATA=str(data))
            try:
                code = run(out, cid, ["npm", "run", "test:e2e", "--", *specs], STUDIO, env, timeout=3 * 3600)
            finally:
                (d / "launcher.exit").write_text(f"{stop_launcher(proc)}\n")
    elif config:
        code = run(out, cid, ["npx", "playwright", "test", "-c", config], STUDIO, env, timeout=3600)
    else:
        code = run(out, cid, ["npm", "run", "test:e2e", "--", *specs], STUDIO, env, timeout=3 * 3600)
    report = tmp / f"{cid}.browser-report.json"
    if report.exists():
        (out / f"{cid}.browser-report.json").write_bytes(report.read_bytes())
    return code


def stage_c(out, tmp):
    if not wait_idle(out, "c"):
        return
    git_state(STUDIO, out, "c-git-before")
    env = studio_env(tmp)
    env.pop("PYTHONPATH")
    run(out, "c0-build", ["npm", "run", "build"], STUDIO, env)
    linux6 = json.loads(SELECTION.read_text())["browser"]["argv"][4:]
    browser(out, tmp, "c1-linux-selection", linux6, reference=True)
    browser(out, tmp, "c2-hardware-verification", ["tests/e2e/hardware-verification.spec.ts"])
    browser(out, tmp, "c3-hardware-artifacts", ["tests/e2e/hardware-artifacts.spec.ts"])
    browser(out, tmp, "c4-hardware-comparison", ["tests/e2e/hardware-comparison.spec.ts"])
    browser(out, tmp, "c5-frozen-rerun", ["tests/e2e/frozen-rerun-acknowledgements.spec.ts",
                                          "tests/e2e/frozen-rerun-completion.spec.ts",
                                          "tests/e2e/frozen-rerun-receipt-guards.spec.ts",
                                          "tests/e2e/frozen-rerun-rejections.spec.ts"], reference=True)
    browser(out, tmp, "c6-hardware-rerun-probe", None,
            config="evidence/studio/002-hardware-verification/stv-t009/probe/playwright.config.ts")
    git_state(STUDIO, out, "c-git-after")


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for stage in sys.argv[2:]:
        tmp = out / f"tmp-{stage}"
        if tmp.exists():
            subprocess.run(["rm", "-rf", str(tmp)], check=True)
        tmp.mkdir()
        with (out / "stages.log").open("a") as f:
            f.write(f"{now()} stage {stage} start\n")
        {"a": stage_a, "b": stage_b, "c": stage_c}[stage](out, tmp)
        with (out / "stages.log").open("a") as f:
            f.write(f"{now()} stage {stage} end\n")


if __name__ == "__main__":
    main()
