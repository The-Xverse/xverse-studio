#!/bin/bash
# DX-T009 successor r1 integration QA run (M1-DX) on the committed final candidate, outside every repository
# (erratum E-28): first three consecutive pause-measurement (PA) module runs (the PAUSE_QUALIFICATION rule), then
# R-1 (DX-AC16a) = Studio pytest (024 Linux regression selection: 81 Studio node IDs + the five 024 M1 Studio test files,
# plus every DX Studio test file) + platform pytest (78 SDK node IDs + examples/rtl-cosim/m55-apb3/tests +
# examples/rtl-cosim/virtual-hdk/tests, see OI-A) + the browser part (hardware-verification and developer-session
# e2e); the DX-T009 re-run list (NS-01, NS-09, UI-02, UI-03, EV-01, XS-06, XS-07) is contained in it. Then the live
# procedures L-01/L-16b, L-12 (with the L-07 workspace preparation) and L-17 (live.py). hostcheck.py samples every 10 s.
set -u
. $VSDX_ROOT/dx-test-env.sh
KIT=$VSDX_ROOT/scratch/dx-t009-r1/kit
OUT=$VSDX_ROOT/scratch/dx-t009-r1/run/out
BASETEMP=$TMPDIR/dx-t009-basetemp
export DX_VSCODE_PROFILE=$VSDX_ROOT/scratch/dx-t009-r1/vscode/profile
NATIVE=$PLATFORM_DX_WT/build/dx-t009-sdk-native
rm -rf "$OUT" "$BASETEMP"; mkdir -p "$OUT"
cd "$STUDIO_DX_WT"
python3 -I "$KIT/hostcheck.py" check > "$OUT/quiet-before.txt" 2>&1; echo $? > "$OUT/quiet-before.exit"
if [ "$(cat "$OUT/quiet-before.exit")" != 0 ]; then echo "host not quiet; not started"; exit 99; fi
git rev-parse HEAD > "$OUT/studio-head.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status.txt"
git -C "$PLATFORM_DX_WT" rev-parse HEAD > "$OUT/platform-dx-head.txt"
git -C "$PLATFORM_DX_WT" status --porcelain --untracked-files=no > "$OUT/platform-dx-status.txt"
git -C "$PLATFORM_WT" rev-parse HEAD > "$OUT/platform-024-head.txt"
ls "$XDG_RUNTIME_DIR/xverse-dx" 2>/dev/null | wc -l > "$OUT/runtime-dirs-before.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/started.txt"
DX_RUN_PID=$$ python3 -I "$KIT/hostcheck.py" sample "$OUT" "$OUT/.sampler-stop" > "$OUT/host-samples.log" 2>&1 &
SAMPLER=$!
{ .venv/bin/python --version; .venv/bin/python -m pytest --version; git --version; node --version; npm --version;
  npx playwright --version; npx tsc --version; npx vite --version; ls "$PLAYWRIGHT_BROWSERS_PATH"; cmake --version | head -1;
  ninja --version; arm-none-eabi-gdb --version | head -1; bwrap --version; code --version | head -1;
  bwrap --dev-bind / / --unshare-net /usr/share/code/bin/code --user-data-dir="$DX_VSCODE_PROFILE/ud" \
    --extensions-dir="$DX_VSCODE_PROFILE/exts" --list-extensions --show-versions; } > "$OUT/tool-versions.txt" 2>&1
(cd "$VSDX_ROOT/toolchains/vscode-extensions-dx" && sha256sum -c SHA256SUMS) > "$OUT/vsix-sha256-check.txt" 2>&1
uv lock --check --offline > "$OUT/uv-lock-check.log" 2>&1; echo $? > "$OUT/uv-lock-check.exit"
npm run typecheck > "$OUT/typecheck.log" 2>&1; echo $? > "$OUT/typecheck.exit"
npm run build > "$OUT/build.log" 2>&1; echo $? > "$OUT/build.exit"
(cd apps/studio-web/dist && find . -type f | sort | xargs sha256sum) > "$OUT/dist-SHA256SUMS"
# PA: three consecutive complete pause-measurement runs (review X9-01 rule; GDB RSP logs kept for a failing run).
for n in 1 2 3; do
  PYTHONDONTWRITEBYTECODE=1 DX_GDB_REMOTELOG_DIR="$OUT/pa-$n-rsp" timeout 3600 .venv/bin/python -m pytest -p no:cacheprovider -rA -v \
    --basetemp="$TMPDIR/dx-t009-pa-$n" --junitxml="$OUT/pa-$n-junit.xml" tests/integration/test_dx_pause_native.py \
    > "$OUT/pa-$n-pytest.log" 2>&1
  echo $? > "$OUT/pa-$n.exit"
  if [ "$(cat "$OUT/pa-$n.exit")" = 0 ]; then rm -rf "$OUT/pa-$n-rsp"; else cp -a "$TMPDIR/dx-t009-pa-$n" "$OUT/pa-$n-basetemp"; fi
  chmod -R u+w "$TMPDIR/dx-t009-pa-$n" 2>/dev/null; rm -rf "$TMPDIR/dx-t009-pa-$n"
done
# R-1 Studio part (relay per-connection records, review X9-02).
STUDIO_SEL=$(python3 -I -c 'import json,sys; print(" ".join(a for a in json.load(open(sys.argv[1])) if a.startswith("tests/")))' "$KIT/s0-argv.json")
DX_FILES=$(ls tests/contract/test_dx_*.py tests/integration/test_dx_*.py | sort | tr '\n' ' ')
PYTHONDONTWRITEBYTECODE=1 DX_RELAY_DIAG_DIR="$OUT/relays" DX_LC16_SECONDS=600 DX_CL17_SECONDS=600 timeout 21600 .venv/bin/python -m pytest -p no:cacheprovider -rA -v \
  --basetemp="$BASETEMP" --junitxml="$OUT/studio-junit.xml" $STUDIO_SEL $DX_FILES > "$OUT/studio-pytest.log" 2>&1
echo $? > "$OUT/studio-pytest.exit"
chmod -R u+w "$BASETEMP" 2>/dev/null; rm -rf "$BASETEMP"
# R-1 platform part (native helper as in DX-T003-D3; XVERSE_RTL_BUILD_DIR read-only).
(cd "$PLATFORM_DX_WT" && XVERSE_XCOM_TOOLCHAIN=$VSDX_ROOT/toolchains/xcom-prefix-7e6 \
  XVERSE_XCOM_PACKAGE_MANIFEST=$VSDX_ROOT/toolchains/xcom-packages-7e6/package-manifest.json XVERSE_XCOM_T025_TEST_TOOLCHAIN=/ \
  cmake -S . -B "$NATIVE" -G Ninja -DBUILD_TESTING=ON > "$OUT/native-configure.log" 2>&1; echo $? > "$OUT/native-configure.exit"
  cmake --build "$NATIVE" --target xverse_maestro_public_native_exchange > "$OUT/native-build.log" 2>&1; echo $? > "$OUT/native-build.exit")
PLATFORM_SEL=$(python3 -I -c 'import json,sys; print(" ".join(a for a in json.load(open(sys.argv[1])) if a.startswith(("tests/","examples/"))))' "$KIT/p0-argv.json")
(cd "$PLATFORM_DX_WT" && PYTHONDONTWRITEBYTECODE=1 XVERSE_MPX_NATIVE_EXCHANGE=$NATIVE/tests/maestro_public/native/xverse_maestro_public_native_exchange \
  XVERSE_RTL_BUILD_DIR=$PLATFORM_WT/build/rtl-verification timeout 10800 .venv/bin/python -m pytest -p no:cacheprovider -rA -v \
  --basetemp="$TMPDIR/dx-t009-platform-basetemp" --junitxml="$OUT/platform-junit.xml" $PLATFORM_SEL examples/rtl-cosim/virtual-hdk/tests \
  > "$OUT/platform-pytest.log" 2>&1; echo $? > "$OUT/platform-pytest.exit")
chmod -R u+w "$TMPDIR/dx-t009-platform-basetemp" 2>/dev/null; rm -rf "$TMPDIR/dx-t009-platform-basetemp" "$NATIVE"
# R-1 browser part.
DX_SCREENSHOT_DIR="$OUT/screenshots" STUDIO_BROWSER_OUTPUT="$TMPDIR/dx-t009-browser" STUDIO_BROWSER_REPORT="$OUT/e2e-report.json" \
  timeout 7200 npm run test:e2e -- tests/e2e/hardware-verification.spec.ts tests/e2e/developer-session.spec.ts > "$OUT/e2e.log" 2>&1
echo $? > "$OUT/e2e.exit"
rm -rf "$TMPDIR/dx-t009-browser"
# Live procedures.
mkdir -p "$OUT/live"
"$STUDIO_DX_WT/.venv/bin/python" -I "$KIT/live.py" "$OUT/live" l01-l16b l12 l17 > "$OUT/live.log" 2>&1; echo $? > "$OUT/live.exit"
# L-07 and L-11h (E-28 (1)): VS Code with the pinned extensions, in a network namespace with loopback only.
mkdir -p "$OUT/live-vscode"
bwrap --dev-bind / / --unshare-net --die-with-parent "$STUDIO_DX_WT/.venv/bin/python" -I "$KIT/live.py" "$OUT/live-vscode" l07 l11h \
  > "$OUT/live-vscode.log" 2>&1; echo $? > "$OUT/live-vscode.exit"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/finished.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status-after.txt"
git -C "$PLATFORM_DX_WT" status --porcelain --untracked-files=no > "$OUT/platform-dx-status-after.txt"
ls "$XDG_RUNTIME_DIR/xverse-dx" 2>/dev/null | wc -l > "$OUT/runtime-dirs-after.txt"
{ echo "studio-dx-worktree=$(ps -eo args | grep -F "$STUDIO_DX_WT" | grep -v grep | grep -vc shell-snapshots)";
  echo "dx-t009-temporary=$(ps -eo args | grep -F dx-t009 | grep -v grep | grep -vc shell-snapshots)";
  echo "bwrap=$(ps -eo comm | grep -c '^bwrap$')";
  echo "arm-none-eabi-gdb=$(ps -eo comm | grep -c '^arm-none-eabi-g')";
  echo "vscode=$(ps -eo args | grep -F /usr/share/code/ | grep -v grep | grep -vc shell-snapshots)";
  echo "sign-in-remover=$(pgrep -c -f xverse-dx-sign-in-remover || true)";
  echo "xverse-dx-runtime-dirs-before=$(cat "$OUT/runtime-dirs-before.txt")";
  echo "xverse-dx-runtime-dirs-after=$(cat "$OUT/runtime-dirs-after.txt")"; } > "$OUT/survivors.txt"
touch "$OUT/.sampler-stop"; wait $SAMPLER; rm -f "$OUT/.sampler-stop"
python3 -I "$KIT/hostcheck.py" check > "$OUT/quiet-after.txt" 2>&1; echo $? > "$OUT/quiet-after.exit"
.venv/bin/python -I "$KIT/assemble.py" "$OUT"
