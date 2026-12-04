#!/usr/bin/env python3
"""Assemble the sanitized STV-T010 evidence bundle from run1 into DST (stv-t010 directory).

Writes commands/<id>/{argv.json,exit,times.json,concurrency.txt,console.log,...}, reports/, idle/, and
transform.json (original/retained sha256+size of every redacted file). README, manifest and SHA256SUMS are
written separately.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
RUN = HERE / "run1"
DST = Path(sys.argv[1])
SAN = [sys.executable, "-I", str(HERE / "sanitize.py")]
COPY_FILES = ("argv.json", "pytest-argv.json", "cwd.txt", "exit", "times.json", "concurrency.txt", "console.log",
              "launcher-argv.json", "launcher.log", "launcher.exit", "verdict.json", "verdict.exit", "verdict.stderr",
              "import-identity.txt")
transform = {}


def put(src, rel):
    dst = DST / rel
    out = subprocess.run([*SAN, str(src), str(dst)], capture_output=True, text=True, check=True)
    transform[rel] = json.loads(out.stdout)


def main():
    if DST.exists():
        shutil.rmtree(DST)
    DST.mkdir(parents=True)
    for cmd in sorted(p for p in RUN.iterdir() if p.is_dir() and not p.name.startswith(("tmp-", "sdk-native"))):
        for name in COPY_FILES:
            if (cmd / name).exists():
                put(cmd / name, f"commands/{cmd.name}/{name}")
    for f in sorted(RUN.glob("*.xml")):
        put(f, f"reports/{f.name}")
    for f in sorted(RUN.glob("*.browser-report.json")):
        put(f, f"reports/{f.name}")
    for f in sorted(RUN.glob("*.txt")) + [RUN / "stages.log"]:
        put(f, f"run/{f.name}")
    (DST / "transform.json").write_text(json.dumps(transform, indent=1, sort_keys=True) + "\n")
    files = [str(p) for p in DST.rglob("*") if p.is_file()]
    check = subprocess.run([*SAN, "--check", *files], capture_output=True, text=True)
    print(check.stdout[-4000:])
    print("leftover-check exit", check.returncode)


if __name__ == "__main__":
    main()
