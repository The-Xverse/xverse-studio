#!/usr/bin/env python3
"""STV-T010 r2: affected tests on the clean candidate (no full suite; item 3 repeats after S-R)."""
import os, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(os.environ["VSDX_ROOT"]) / "scratch" / "stv-t010-r1"))
import run_r1 as r1  # noqa: E402  (reuses the ours/external concurrency sampling)
ra = r1.ra
NODE = r1.NODE

def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    tmp = out / "tmp"; subprocess.run(["rm", "-rf", str(tmp)], check=True); tmp.mkdir()
    with (out / "stages.log").open("a") as f: f.write(f"{ra.now()} r2 start\n")
    r1.wait_idle_ours(out, "r2")
    ra.git_state(ra.STUDIO, out, "git-before")
    env = ra.studio_env(tmp); py = str(ra.STUDIO / ".venv/bin/python")
    base = [py, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE"]
    for i in range(1, 6):
        ra.run(out, f"n-a007-node-{i}", [*base, f"--junitxml={tmp}/n{i}.xml", NODE], ra.STUDIO, env, timeout=900)
    ra.run(out, "r-rerun", [*base, f"--junitxml={tmp}/r.xml", "tests/integration/test_hardware_rerun.py"],
           ra.STUDIO, env, timeout=3600)
    ra.run(out, "o-owner-execution", [*base, f"--junitxml={tmp}/o.xml", "tests/contract/test_renode_verilator_owner.py",
           "tests/integration/test_renode_verilator_execution.py"], ra.STUDIO, env, timeout=3600)
    ra.run(out, "l-ruff", [str(ra.STUDIO / ".venv/bin/ruff"), "check", "--no-cache",
           "services/studio-api/src/xverse_studio/providers/renode_verilator/owner.py",
           "services/studio-api/src/xverse_studio/providers/renode_verilator/execution.py",
           "tests/integration/test_hardware_rerun.py", "tests/contract/test_autoverse_platform_mode.py"], ra.STUDIO, env)
    ra.git_state(ra.STUDIO, out, "git-after")
    for x in tmp.glob("*.xml"): (out / x.name).write_bytes(x.read_bytes())
    with (out / "stages.log").open("a") as f: f.write(f"{ra.now()} r2 end\n")

if __name__ == "__main__":
    main()
