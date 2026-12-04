#!/usr/bin/env python3
"""STV-T010 stage e: base-check of failing selected browser specs at the pinned Studio browser base 00569aa.

run_stage_e.py OUT SPEC [SPEC ...]
A `git archive` of 00569aa is extracted, its frontend is built with the candidate's identical node_modules
(package files unchanged since the base), and a reference launcher runs the archive's sources
(PYTHONPATH=<archive>/services/studio-api/src, no -I) with the candidate .venv. Classification only.
"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run_acceptance as ra  # noqa: E402

BASE = "00569aaef5bf5a52de5199cd6ffa947656af7989"


def main():
    out, specs = Path(sys.argv[1]), sys.argv[2:]
    tmp = out / "tmp-e"
    os.system(f"rm -rf '{tmp}'")
    tmp.mkdir(parents=True)
    with (out / "stages.log").open("a") as f:
        f.write(f"{ra.now()} stage e start\n")
    if not ra.wait_idle(out, "e"):
        return
    arch = tmp / "base"
    arch.mkdir()
    subprocess.run(f"git -C '{ra.STUDIO}' archive {BASE} | tar -x -C '{arch}'", shell=True, check=True)
    (arch / "node_modules").symlink_to(ra.STUDIO / "node_modules")
    # Specs call <cwd>/.venv/bin/python for fixtures; PYTHONPATH below makes non-isolated (-I-free) children
    # import the base sources. Children started with -I import the candidate's editable install (limitation).
    (arch / ".venv").symlink_to(ra.STUDIO / ".venv")
    env = ra.studio_env(tmp)
    env.pop("PYTHONPATH")
    ra.run(out, "e0-base-build", ["npm", "run", "build"], arch, env)
    # Same data-root rule as the candidate rerun: fixtures accept only <checkout>/.studio-local/browser-tests/*.
    port, data = ra.free_port(), arch / ".studio-local/browser-tests/stv-t010-e1"
    data.mkdir(parents=True)
    lenv = dict(env, PYTHONPATH=str(arch / "services/studio-api/src"))
    largv = [str(ra.STUDIO / ".venv/bin/python"), "-m", "xverse_studio.host.launcher", "--data-dir", str(data),
             "--port", str(port), "--static-dir", str(arch / "apps/studio-web/dist")]
    d = out / "e1-base-browser"
    d.mkdir(exist_ok=True)
    (d / "launcher-argv.json").write_text(__import__("json").dumps(largv) + "\n")
    with (d / "launcher.log").open("wb") as log:
        proc = subprocess.Popen(largv, cwd=arch, env=lenv, stdout=log, stderr=subprocess.STDOUT)
        for _ in range(90):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as response:
                    if response.status == 200 and (data / "bootstrap.json").exists():
                        break
            except OSError:
                pass
            time.sleep(1)
        ident = subprocess.run([str(ra.STUDIO / ".venv/bin/python"), "-c",
                                "import xverse_studio;print(xverse_studio.__file__)"], cwd=arch, env=lenv,
                               capture_output=True, text=True)
        (d / "import-identity.txt").write_text(ident.stdout + ident.stderr)
        benv = dict(env, PYTHONPATH=str(arch / "services/studio-api/src"), STUDIO_BASE_URL=f"http://127.0.0.1:{port}", STUDIO_BROWSER_DATA=str(data),
                    STUDIO_BROWSER_REPORT=str(tmp / "e1.browser-report.json"),
                    STUDIO_BROWSER_OUTPUT=str(tmp / "e1-browser"))
        try:
            ra.run(out, "e1-base-browser", ["npx", "playwright", "test", "-c", "tests/e2e/playwright.config.ts", *specs],
                   arch, benv, timeout=3600)
        finally:
            (d / "launcher.exit").write_text(f"{ra.stop_launcher(proc)}\n")
    if (tmp / "e1.browser-report.json").exists():
        (out / "e1.browser-report.json").write_bytes((tmp / "e1.browser-report.json").read_bytes())
    with (out / "stages.log").open("a") as f:
        f.write(f"{ra.now()} stage e end\n")


if __name__ == "__main__":
    main()
