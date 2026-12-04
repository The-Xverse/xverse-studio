"""Every file listed in a bundle's SHA256SUMS must be tracked by git and hash-verify (review X9R3-02, erratum E-31).
Usage (from the repository root): python3 -I tracked-check.py <bundle directory>...  Exit 0 only if all pass."""
import hashlib
import subprocess
import sys
from pathlib import Path

failed = 0
for bundle in sys.argv[1:]:
    root = Path(bundle)
    listed = [line.split(None, 1)[1].strip().lstrip("*") for line in (root / "SHA256SUMS").read_text().splitlines() if line.strip()]
    expected = {line.split(None, 1)[1].strip().lstrip("*"): line.split()[0]
                for line in (root / "SHA256SUMS").read_text().splitlines() if line.strip()}
    tracked = set(subprocess.run(["git", "ls-files", "--", str(root)], capture_output=True, text=True, check=True)
                  .stdout.splitlines())
    prefix = str(root).rstrip("/") + "/"
    untracked = [name for name in listed if prefix + name.lstrip("./") not in tracked]
    bad = [name for name, digest in expected.items()
           if not (root / name).is_file() or hashlib.sha256((root / name).read_bytes()).hexdigest() != digest]
    print(f"{bundle}: listed {len(listed)}, untracked {len(untracked)}, hash mismatch or missing {len(bad)}")
    for name in untracked[:50]:
        print(f"  untracked: {name}")
    for name in bad[:50]:
        print(f"  mismatch: {name}")
    failed += bool(untracked or bad)
sys.exit(1 if failed else 0)
