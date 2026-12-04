"""Bundle completeness at a commit (reviews X9R3-02, X9R4-05; errata E-31, E-32): every file listed in a bundle's
SHA256SUMS must be in the given commit's tree, and the committed blob (git cat-file, not the working tree) must have the
listed SHA-256. Run from the repository root:
    python3 -I <path to this script> <commit> <bundle directory relative to the root>...
Prints one line per bundle and every problem; exit 0 only if all bundles pass."""
import hashlib
import subprocess
import sys


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


commit, bundles = sys.argv[1], sys.argv[2:]
failed = 0
for bundle in bundles:
    root = bundle.rstrip("/")
    listing = git("cat-file", "blob", f"{commit}:{root}/SHA256SUMS").decode().splitlines()
    tree = set(git("ls-tree", "-r", "--name-only", commit, "--", root + "/").decode().splitlines())
    missing, mismatched, listed = [], [], 0
    for line in listing:
        if not line.strip():
            continue
        digest, name = line.split(None, 1)
        name = name.strip().lstrip("*")
        if name.startswith("./"):
            name = name[2:]
        path = f"{root}/{name}"
        listed += 1
        if path not in tree:
            missing.append(path)
            continue
        if hashlib.sha256(git("cat-file", "blob", f"{commit}:{path}")).hexdigest() != digest:
            mismatched.append(path)
    print(f"{root} @ {commit}: listed {listed}, not in the commit {len(missing)}, committed blob mismatch {len(mismatched)}")
    for path in missing + mismatched:
        print(f"  problem: {path}")
    failed += bool(missing or mismatched)
sys.exit(1 if failed else 0)
