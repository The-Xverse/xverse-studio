#!/bin/bash
# Combined evidence run for DX-T005 successor r4, DX-T007 successor r2 and DX-T008 successor r1 on the committed
# candidate (outside every repository): typecheck, build, the whole DX pytest session (UI-10 included), the
# developer-session e2e and the hardware-verification e2e. hostcheck.py samples the host every 10 s for the whole
# window; the run is started only on a quiet host. Retained outputs are copied to bundle/, sanitized by sanitize.py
# and hashed (SHA256SUMS covers every bundle file except itself).
set -u
. $VSDX_ROOT/dx-test-env.sh
KIT=$VSDX_ROOT/scratch/dx-final/kit
OUT=$VSDX_ROOT/scratch/dx-final/run/out
BASETEMP=$TMPDIR/dx-final-basetemp
rm -rf "$OUT" "$BASETEMP"; mkdir -p "$OUT"
cd "$STUDIO_DX_WT"
python3 -I "$KIT/hostcheck.py" check > "$OUT/quiet-before.txt" 2>&1; echo $? > "$OUT/quiet-before.exit"
if [ "$(cat "$OUT/quiet-before.exit")" != 0 ]; then echo "host not quiet; not started"; exit 99; fi
git rev-parse HEAD > "$OUT/studio-head.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status.txt"
git -C "$PLATFORM_DX_WT" rev-parse HEAD > "$OUT/platform-dx-head.txt"
git -C "$PLATFORM_WT" rev-parse HEAD > "$OUT/platform-024-head.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/started.txt"
DX_RUN_PID=$$ python3 -I "$KIT/hostcheck.py" sample "$OUT" "$OUT/.sampler-stop" > "$OUT/host-samples.log" 2>&1 &
SAMPLER=$!
{ .venv/bin/python --version; .venv/bin/python -m pytest --version; git --version; node --version; npm --version;
  npx playwright --version; npx tsc --version; npx vite --version; ls "$PLAYWRIGHT_BROWSERS_PATH";
  arm-none-eabi-gdb --version | head -1; bwrap --version; } > "$OUT/tool-versions.txt" 2>&1
uv lock --check --offline > "$OUT/uv-lock-check.log" 2>&1; echo $? > "$OUT/uv-lock-check.exit"
npm run typecheck > "$OUT/typecheck.log" 2>&1; echo $? > "$OUT/typecheck.exit"
npm run build > "$OUT/build.log" 2>&1; echo $? > "$OUT/build.exit"
(cd apps/studio-web/dist && find . -type f | sort | xargs sha256sum) > "$OUT/dist-SHA256SUMS"
PYTHONDONTWRITEBYTECODE=1 DX_LC16_SECONDS=600 DX_CL17_SECONDS=600 timeout 18000 .venv/bin/python -m pytest -p no:cacheprovider -rA -v \
  --basetemp="$BASETEMP" --junitxml="$OUT/junit.xml" \
  tests/contract/test_dx_owner.py tests/contract/test_dx_roots.py tests/contract/test_dx_session_templates.py \
  tests/integration/test_dx_session_native.py tests/integration/test_dx_isolation_native.py \
  tests/integration/test_dx_pause_native.py tests/integration/test_dx_mmio_native.py \
  tests/integration/test_dx_evidence.py \
  tests/contract/test_dx_launcher.py tests/contract/test_dx_boundaries.py tests/contract/test_dx_studio_seams.py \
  tests/contract/test_dx_router.py tests/contract/test_dx_reference_contract.py tests/contract/test_dx_local_client.py \
  tests/contract/test_dx_policy_hdk.py tests/contract/test_dx_elf_admission.py tests/contract/test_dx_firmware_retention.py \
  tests/contract/test_dx_preparation.py tests/integration/test_dx_formal_preservation.py tests/contract/test_dx_cli.py \
  tests/contract/test_dx_ide_templates.py tests/contract/test_dx_ui_types.py > "$OUT/pytest.log" 2>&1
echo $? > "$OUT/pytest.exit"
STUDIO_BROWSER_OUTPUT="$TMPDIR/dx-final-browser-dev" STUDIO_BROWSER_REPORT="$OUT/developer-session-report.json" \
  timeout 3600 npm run test:e2e -- tests/e2e/developer-session.spec.ts > "$OUT/developer-session-e2e.log" 2>&1
echo $? > "$OUT/developer-session-e2e.exit"
STUDIO_BROWSER_OUTPUT="$TMPDIR/dx-final-browser-hw" STUDIO_BROWSER_REPORT="$OUT/hardware-verification-report.json" \
  timeout 3600 npm run test:e2e -- tests/e2e/hardware-verification.spec.ts > "$OUT/hardware-verification-e2e.log" 2>&1
echo $? > "$OUT/hardware-verification-e2e.exit"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/finished.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status-after.txt"
{ echo "studio-dx-worktree=$(ps -eo args | grep -F "$STUDIO_DX_WT" | grep -v grep | grep -vc shell-snapshots)";
  echo "basetemp=$(ps -eo args | grep -F "$BASETEMP" | grep -v grep | grep -vc shell-snapshots)";
  echo "bwrap=$(ps -eo comm | grep -c '^bwrap$')";
  echo "arm-none-eabi-gdb=$(ps -eo comm | grep -c '^arm-none-eabi-g')";
  echo "sign-in-remover=$(pgrep -c -f xverse-dx-sign-in-remover || true)"; } > "$OUT/survivors.txt"
touch "$OUT/.sampler-stop"; wait $SAMPLER; rm -f "$OUT/.sampler-stop"
python3 -I "$KIT/hostcheck.py" check > "$OUT/quiet-after.txt" 2>&1; echo $? > "$OUT/quiet-after.exit"
chmod -R u+w "$BASETEMP" 2>/dev/null; rm -rf "$BASETEMP" "$TMPDIR/dx-final-browser-dev" "$TMPDIR/dx-final-browser-hw"
.venv/bin/python -I "$KIT/assemble.py" "$OUT"
rm -rf "$OUT/../bundle"; mkdir -p "$OUT/../bundle"
cp "$OUT"/* "$OUT/../bundle/"
cp "$KIT/commands.sh" "$KIT/hostcheck.py" "$KIT/assemble.py" "$KIT/sanitize.py" "$OUT/../bundle/"
(cd "$OUT/../bundle" && python3 -I "$KIT/sanitize.py" $(ls | grep -vx sanitize.py) \
  && ls | grep -vx SHA256SUMS | sort | xargs sha256sum > SHA256SUMS)
