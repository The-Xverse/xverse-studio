#!/usr/bin/env python3
"""STV-T010 stage g (after e).

g1: configure/build the SDK test-owned native exchange from the platform candidate (with the admitted T025 test
    toolchain prefix that RV-T001 used) and rerun the exact 78-node SDK selection with XVERSE_MPX_NATIVE_EXCHANGE.
g2: classify the A-002 unmatched autoverse node: alternate 4 isolated runs at the Studio base archive 00569aa
    (from stage e, PYTHONPATH to its sources) and 4 at the candidate. Informational; the item-3 verdict stands.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run_acceptance as ra  # noqa: E402

NODE = ("tests/contract/test_autoverse_platform_mode.py::"
        "test_public_service_start_cancellation_releases_actual_owned_children")


def main():
    out = Path(sys.argv[1])
    tmp = out / "tmp-g"
    os.system(f"rm -rf '{tmp}'")
    tmp.mkdir()
    with (out / "stages.log").open("a") as f:
        f.write(f"{ra.now()} stage g start\n")
    if not ra.wait_idle(out, "g"):
        return
    tool = ra.VSDX / "toolchains"
    build = out / "sdk-native-build-g"
    os.system(f"rm -rf '{build}'")
    penv = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH"):
        penv.pop(key, None)
    penv.update(PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(tmp),
                XVERSE_XCOM_T025_TEST_TOOLCHAIN=str(Path.home() / ".cache/xverse-xcom-t025-gtest-prefix"))
    ra.git_state(ra.PLATFORM, out, "g-platform-git-before")
    ra.run(out, "g1a-native-configure", ["cmake", "-S", str(ra.PLATFORM), "-B", str(build), "-G", "Ninja",
                                         f"-DXVERSE_XCOM_TOOLCHAIN={tool}/xcom-prefix-7e6",
                                         f"-DXVERSE_XCOM_PACKAGE_MANIFEST={tool}/xcom-packages-7e6/package-manifest.json"],
           ra.PLATFORM, penv)
    ra.run(out, "g1b-native-build", ["cmake", "--build", str(build), "--target",
                                     "xverse_maestro_public_native_exchange"], ra.PLATFORM, penv)
    exchange = build / "tests/maestro_public/native/xverse_maestro_public_native_exchange"
    if exchange.exists():
        (out / "g-exchange-sha256.txt").write_text(os.popen(f"sha256sum '{exchange}'").read().split()[0] + "\n")
        penv["XVERSE_MPX_NATIVE_EXCHANGE"] = str(exchange)
        sel = json.loads(ra.SELECTION.read_text())
        ra.run(out, "g1c-sdk-selection", [str(ra.PLATFORM / ".venv/bin/python"), "-m", "pytest", "-q", "-p",
                                          "no:cacheprovider", f"--junitxml={tmp}/g1c.xml",
                                          *sel["python"]["xverse-platform"]["nodeIds"]], ra.PLATFORM, penv,
               timeout=3600)
    ra.git_state(ra.PLATFORM, out, "g-platform-git-after")
    base = out / "tmp-e" / "base"
    argv = [str(ra.STUDIO / ".venv/bin/python"), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE", NODE]
    for i in (1, 2, 3, 4):
        if base.exists():
            benv = dict(ra.studio_env(tmp), PYTHONPATH=str(base / "services/studio-api/src"))
            ra.run(out, f"g2-node-base-{i}", argv, base, benv, timeout=900)
        ra.run(out, f"g2-node-candidate-{i}", argv, ra.STUDIO, ra.studio_env(tmp), timeout=900)
    ra.git_state(ra.STUDIO, out, "g-studio-git-after")
    for xml in tmp.glob("*.xml"):
        (out / xml.name).write_bytes(xml.read_bytes())
    with (out / "stages.log").open("a") as f:
        f.write(f"{ra.now()} stage g end\n")


if __name__ == "__main__":
    main()
