#!/usr/bin/env python3
"""STV-T010 r3: A-008 node x5 and the owner/native execution set once (clean candidate; waits until no
process of this work runs)."""
import os, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(os.environ["VSDX_ROOT"]) / "scratch" / "stv-t010-r1"))
import run_r1 as r1  # noqa: E402
ra = r1.ra
NODE = "tests/integration/test_renode_verilator_execution.py::test_native_direct_renode_run_retains_actual_two_phase_capture"

def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    tmp = out / "tmp"; subprocess.run(["rm", "-rf", str(tmp)], check=True); tmp.mkdir()
    with (out / "stages.log").open("a") as f: f.write(f"{ra.now()} r3 start\n")
    r1.wait_idle_ours(out, "r3")
    ra.git_state(ra.STUDIO, out, "git-before"); ra.git_state(ra.PLATFORM, out, "platform-git")
    env = ra.studio_env(tmp); py = str(ra.STUDIO / ".venv/bin/python")
    base = [py, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE", "-rP"]
    for i in range(1, 6):
        ra.run(out, f"n-a008-node-{i}", [*base, f"--junitxml={tmp}/n{i}.xml", NODE], ra.STUDIO, env, timeout=1800)
    ra.run(out, "o-owner-execution", [*base, f"--junitxml={tmp}/o.xml", "tests/contract/test_renode_verilator_owner.py",
           "tests/integration/test_renode_verilator_execution.py"], ra.STUDIO, env, timeout=3600)
    ra.run(out, "l-ruff", [str(ra.STUDIO / ".venv/bin/ruff"), "check", "--no-cache",
           "tests/integration/test_renode_verilator_execution.py"], ra.STUDIO, env)
    ra.git_state(ra.STUDIO, out, "git-after")
    for x in tmp.glob("*.xml"): (out / x.name).write_bytes(x.read_bytes())
    with (out / "stages.log").open("a") as f: f.write(f"{ra.now()} r3 end\n")

if __name__ == "__main__":
    main()
