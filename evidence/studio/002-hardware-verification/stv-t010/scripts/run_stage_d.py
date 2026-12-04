#!/usr/bin/env python3
"""STV-T010 stage d: setup repair and isolated reruns (after stages a-c).

d1/d2: build the SDK test-owned native exchange from the platform candidate and rerun the exact 78-node SDK
selection with XVERSE_MPX_NATIVE_EXCHANGE set (b1 failed at setup without it).
d3: rerun the one A-002 unmatched node alone, three times (informational; the item-3 verdict stands).
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run_acceptance as ra  # noqa: E402

OUT = Path(sys.argv[1])
TOOL = ra.VSDX / "toolchains"
NODE = ("tests/contract/test_autoverse_platform_mode.py::"
        "test_public_service_start_cancellation_releases_actual_owned_children")


def main():
    tmp = OUT / "tmp-d"
    if tmp.exists():
        os.system(f"rm -rf '{tmp}'")
    tmp.mkdir()
    with (OUT / "stages.log").open("a") as f:
        f.write(f"{ra.now()} stage d start\n")
    if not ra.wait_idle(OUT, "d"):
        return
    build = OUT / "sdk-native-build"
    penv = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH"):
        penv.pop(key, None)
    penv.update(PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(tmp))
    ra.git_state(ra.PLATFORM, OUT, "d-platform-git-before")
    ra.run(OUT, "d1a-native-configure", ["cmake", "-S", str(ra.PLATFORM), "-B", str(build), "-G", "Ninja",
                                         f"-DXVERSE_XCOM_TOOLCHAIN={TOOL}/xcom-prefix-7e6",
                                         f"-DXVERSE_XCOM_PACKAGE_MANIFEST={TOOL}/xcom-packages-7e6/package-manifest.json"],
           ra.PLATFORM, penv)
    ra.run(OUT, "d1b-native-build", ["cmake", "--build", str(build), "--target",
                                     "xverse_maestro_public_native_exchange"], ra.PLATFORM, penv)
    exchange = build / "tests/maestro_public/native/xverse_maestro_public_native_exchange"
    penv["XVERSE_MPX_NATIVE_EXCHANGE"] = str(exchange)
    sel = json.loads(ra.SELECTION.read_text())
    ra.run(OUT, "d2-sdk-selection", [str(ra.PLATFORM / ".venv/bin/python"), "-m", "pytest", "-q", "-p",
                                     "no:cacheprovider", f"--junitxml={tmp}/d2.xml",
                                     *sel["python"]["xverse-platform"]["nodeIds"]], ra.PLATFORM, penv, timeout=3600)
    ra.git_state(ra.PLATFORM, OUT, "d-platform-git-after")
    senv = ra.studio_env(tmp)
    for i in (1, 2, 3):
        ra.run(OUT, f"d3-autoverse-node-rerun{i}", [str(ra.STUDIO / ".venv/bin/python"), "-m", "pytest", "-q", "-p",
                                                   "no:cacheprovider", "-o", "xfail_strict=true", "-rfE",
                                                   f"--junitxml={tmp}/d3-{i}.xml", NODE], ra.STUDIO, senv, timeout=900)
    ra.git_state(ra.STUDIO, OUT, "d-studio-git-after")
    for xml in tmp.glob("d*.xml"):
        (OUT / xml.name).write_bytes(xml.read_bytes())
    (OUT / "d-exchange-sha256.txt").write_text(os.popen(f"sha256sum '{exchange}'").read().split()[0] + "\n")
    with (OUT / "stages.log").open("a") as f:
        f.write(f"{ra.now()} stage d end\n")


if __name__ == "__main__":
    main()
