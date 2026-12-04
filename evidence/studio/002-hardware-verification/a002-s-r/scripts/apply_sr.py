#!/usr/bin/env python3
"""A-002 section 7.2 S-R rows 1, 3, 4, 6 (mechanical) and row 5 (after uv lock/sync). Usage: apply_sr.py <studio> <A-002 dir> <F> rows|row5"""
import hashlib, json, sys
from pathlib import Path
studio, a2, F, step = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
OLD = "ba3439a7fe110c818aa370f5477dd4f07aeae45c"

def once(path, old, new, count=1):
    s = path.read_text(); assert s.count(old) == count, (path, old[:60], s.count(old)); path.write_text(s.replace(old, new))

if step == "rows":
    once(studio / "services/studio-api/pyproject.toml", OLD, F)                                   # row 1
    once(studio / "services/studio-api/src/xverse_studio/xdl/__init__.py",
         f'PLATFORM_REVISION = "{OLD}"', f'PLATFORM_REVISION = "{F}"')                             # row 3
    base = studio / "docs/implementation/baseline.md"                                             # row 4
    lines = base.read_text().split("\n")
    assert lines[14].count(OLD) == 2 and sum(l.count(OLD) for l in lines) == 2
    lines[14] = lines[14].replace(OLD, F); base.write_text("\n".join(lines))
    guide = studio / "docs/user/autoverse-from-scratch.md"                                        # row 6
    assert hashlib.sha256(guide.read_bytes()).hexdigest() == "89211a31bcc9a4e9b083407e91e7c12e5fb6daf5ab48564b9a666de9291c55e5"
    text = guide.read_text()
    for n in range(1, 6):
        old = (a2 / f"sr/guide-g{n}.old").read_text(); new = (a2 / f"sr/guide-g{n}.new").read_text().replace("<F>", F)
        assert text.count(old) == 1, n; text = text.replace(old, new)
    guide.write_text(text)
    print("rows 1, 3, 4, 6 applied")
elif step == "row5":
    sys.path.insert(0, str(studio / "services/studio-api/src"))
    from xverse_studio.providers import registry as d                                             # noqa: E402
    digest = d.descriptors()[0]["implementationDigest"]
    path = studio / "config/platform-compatibility.json"
    raw = path.read_text(); c = json.loads(raw)
    c["sourceRevisions"]["xverse-platform"]["revision"] = F
    c["xdl"]["identity"]["revision"] = F
    c["dependencies"]["lockFiles"]["uv.lock"] = "sha256:" + hashlib.sha256((studio / "uv.lock").read_bytes()).hexdigest()
    c["providerDescriptorSnapshots"][0]["implementationDigest"] = digest
    indent = 2 if raw.startswith("{\n  \"") else 1
    out = json.dumps(c, indent=indent, ensure_ascii=False) + ("\n" if raw.endswith("\n") else "")
    path.write_text(out)
    print("row 5:", c["dependencies"]["lockFiles"]["uv.lock"], digest)
