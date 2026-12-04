#!/usr/bin/env python3
"""STV-T010 stage f: rerun of the six-file Linux browser selection with the reference backend data root under
<studio>/.studio-local/browser-tests/ (c1 used a scratch root, which the run-reconnect fixture refuses)."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run_acceptance as ra  # noqa: E402


def main():
    out = Path(sys.argv[1])
    tmp = out / "tmp-f"
    os.system(f"rm -rf '{tmp}'")
    tmp.mkdir()
    with (out / "stages.log").open("a") as f:
        f.write(f"{ra.now()} stage f start\n")
    if not ra.wait_idle(out, "f"):
        return
    ra.git_state(ra.STUDIO, out, "f-git-before")
    data = ra.STUDIO / ".studio-local/browser-tests/stv-t010-c1r"
    os.system(f"rm -rf '{data}'")
    env = ra.studio_env(tmp)
    env.pop("PYTHONPATH")
    env["STUDIO_BROWSER_REPORT"] = str(tmp / "c1r.browser-report.json")
    env["STUDIO_BROWSER_OUTPUT"] = str(tmp / "c1r-browser")
    d = out / "c1r-linux-selection"
    d.mkdir(exist_ok=True)
    port = ra.free_port()
    with (d / "launcher.log").open("wb") as log:
        proc, largv = ra.launcher(data, port, ra.STUDIO / "apps/studio-web/dist", ra.STUDIO, env, log)
        (d / "launcher-argv.json").write_text(json.dumps(largv) + "\n")
        env.update(STUDIO_BASE_URL=f"http://127.0.0.1:{port}", STUDIO_BROWSER_DATA=str(data))
        linux6 = json.loads(ra.SELECTION.read_text())["browser"]["argv"][4:]
        try:
            ra.run(out, "c1r-linux-selection", ["npm", "run", "test:e2e", "--", *linux6], ra.STUDIO, env, timeout=3600)
        finally:
            (d / "launcher.exit").write_text(f"{ra.stop_launcher(proc)}\n")
    if (tmp / "c1r.browser-report.json").exists():
        (out / "c1r.browser-report.json").write_bytes((tmp / "c1r.browser-report.json").read_bytes())
    ra.git_state(ra.STUDIO, out, "f-git-after")
    with (out / "stages.log").open("a") as f:
        f.write(f"{ra.now()} stage f end\n")


if __name__ == "__main__":
    main()
