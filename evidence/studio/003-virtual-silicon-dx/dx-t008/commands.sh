#!/bin/bash
# DX-T008 evidence run (Studio UI, frontend only) on the committed candidate (outside every repository).
# Order: quiet-host check, sampler start, typecheck, build, UI-10, developer-session e2e (UI-01..UI-09, UI-11),
# hardware-verification e2e (UI-07 non-regression), survivors, sampler stop. Each step's exit status is kept.
set -u
. $VSDX_ROOT/dx-test-env.sh
KIT=$VSDX_ROOT/scratch/dx-t008/kit
OUT=$VSDX_ROOT/scratch/dx-t008/run/out
rm -rf "$OUT"; mkdir -p "$OUT"
cd "$STUDIO_DX_WT"
"$KIT/../quiet.sh" > "$OUT/quiet-before.txt" 2>&1; echo $? > "$OUT/quiet-before.exit"
if [ "$(cat "$OUT/quiet-before.exit")" != 0 ]; then echo "host not quiet; not started"; exit 99; fi
git rev-parse HEAD > "$OUT/studio-head.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status.txt"
git -C "$PLATFORM_DX_WT" rev-parse HEAD > "$OUT/platform-dx-head.txt"
git -C "$PLATFORM_WT" rev-parse HEAD > "$OUT/platform-024-head.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/started.txt"
"$KIT/sampler.sh" "$OUT/.sampler-stop" > "$OUT/host-samples.log" 2>&1 &
SAMPLER=$!
{ node --version; npm --version; npx playwright --version; npx tsc --version; npx vite --version;
  ls "$PLAYWRIGHT_BROWSERS_PATH"; .venv/bin/python --version; .venv/bin/python -m pytest --version; } > "$OUT/tool-versions.txt" 2>&1
npm run typecheck > "$OUT/typecheck.log" 2>&1; echo $? > "$OUT/typecheck.exit"
npm run build > "$OUT/build.log" 2>&1; echo $? > "$OUT/build.exit"
(cd apps/studio-web/dist && find . -type f | sort | xargs sha256sum) > "$OUT/dist-SHA256SUMS"
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider -rA -v --junitxml="$OUT/ui10-junit.xml" \
  tests/contract/test_dx_ui_types.py > "$OUT/ui10-pytest.log" 2>&1; echo $? > "$OUT/ui10.exit"
STUDIO_BROWSER_OUTPUT="$TMPDIR/dx-t008-browser-dev" STUDIO_BROWSER_REPORT="$OUT/developer-session-report.json" \
  timeout 3600 npm run test:e2e -- tests/e2e/developer-session.spec.ts > "$OUT/developer-session-e2e.log" 2>&1
echo $? > "$OUT/developer-session-e2e.exit"
pgrep -c -f xverse-dx-sign-in-remover > "$OUT/remover-count-after-dev.txt" || true
STUDIO_BROWSER_OUTPUT="$TMPDIR/dx-t008-browser-hw" STUDIO_BROWSER_REPORT="$OUT/hardware-verification-report.json" \
  timeout 3600 npm run test:e2e -- tests/e2e/hardware-verification.spec.ts > "$OUT/hardware-verification-e2e.log" 2>&1
echo $? > "$OUT/hardware-verification-e2e.exit"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/finished.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status-after.txt"
# Survivors: launchers, Renode, GDB and sign-in page removers left by the run (counts only).
{ echo "xverse-studio-dx=$(pgrep -c -f 'bin/xverse-studio-dx' || true)";
  echo "xverse_studio.host.launcher=$(pgrep -c -f 'xverse_studio.host.launcher' || true)";
  echo "renode=$(pgrep -c -f -i 'renode' || true)";
  echo "arm-none-eabi-gdb=$(pgrep -c -f 'arm-none-eabi-gdb' || true)";
  echo "sign-in-remover=$(pgrep -c -f xverse-dx-sign-in-remover || true)"; } > "$OUT/survivors.txt"
touch "$OUT/.sampler-stop"; wait $SAMPLER; rm -f "$OUT/.sampler-stop"
"$KIT/../quiet.sh" > "$OUT/quiet-after.txt" 2>&1; echo $? > "$OUT/quiet-after.exit"
rm -rf "$TMPDIR/dx-t008-browser-dev" "$TMPDIR/dx-t008-browser-hw"
.venv/bin/python -I "$KIT/assemble.py" "$OUT"
