"""Exercise repeated real child acquisition and release on a clean owning candidate."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import threading

import psutil

from xverse_studio.providers.autoverse.worker import Demo
from xverse_studio.storage.core import digest


root = Path(sys.argv[1]).resolve()
root.mkdir()
parent = psutil.Process()
parent_argv = parent.cmdline()
actual_cmdline = psutil.Process.cmdline
submitted = [sys.executable, "-I", "-c", "import time; time.sleep(120)"]
observations = Counter()
lock = threading.Lock()


def observe(process):
    argv = actual_cmdline(process)
    if process.pid != parent.pid:
        if not argv:
            category = "empty"
        elif argv == parent_argv:
            category = "parent"
        elif argv == submitted:
            category = "submitted"
        else:
            category = "other"
        with lock:
            observations[category] += 1
    return argv


def one(index):
    directory = root / str(index)
    directory.mkdir()
    (directory / "owner.key").write_bytes(b"x" * 32)
    (directory / "request.json").write_text(json.dumps({
        "runId": f"stress-{index}", "nativeInstallation": {},
        "snapshot": {"snapshotId": f"owned-{index}", "configuration": {"inputSurface": "native-pygame"}},
    }))
    demo = Demo(directory)
    demo.environment = lambda: {}
    try:
        process = demo.launch("owned", submitted)
        assert demo.processes["owned"]["argvDigest"] == digest(submitted)
        assert demo.cleanup_resources()[0]["status"] == "released"
        assert process.poll() is not None
    finally:
        record = demo.processes.get("owned")
        if record:
            process = record["process"]
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
        demo.selector.close()
        demo.journal.close()


psutil.Process.cmdline = observe
with ThreadPoolExecutor(max_workers=2) as pool:
    completed = list(pool.map(one, range(256)))
print(json.dumps({"completed": len(completed), "observations": observations}, indent=2, sort_keys=True))
