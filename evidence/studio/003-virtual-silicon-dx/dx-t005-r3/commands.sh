#!/bin/bash
# Evidence run for DX-T005 successor r3 and DX-T007 successor r1 on the committed candidate (outside every
# repository): the whole DX pytest session (every DX-T004..DX-T008 test file, test_dx_cli.py and the DX-T007 tests
# included, FP-01's formal tests included) and the developer-session e2e (UI-11 exercises the changed sign-in page).
# A sampler records host load and foreign processes every 15 s for the whole window (review X7-04).
set -u
. $VSDX_ROOT/dx-test-env.sh
KIT=$VSDX_ROOT/scratch/dx-repairs/kit
OUT=$VSDX_ROOT/scratch/dx-repairs/run/out
BASETEMP=$TMPDIR/dx-repairs-basetemp
rm -rf "$OUT" "$BASETEMP"; mkdir -p "$OUT"
cd "$STUDIO_DX_WT"
"$KIT/quiet.sh" > "$OUT/quiet-before.txt" 2>&1; echo $? > "$OUT/quiet-before.exit"
if [ "$(cat "$OUT/quiet-before.exit")" != 0 ]; then echo "host not quiet; not started"; exit 99; fi
git rev-parse HEAD > "$OUT/studio-head.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status.txt"
git -C "$PLATFORM_DX_WT" rev-parse HEAD > "$OUT/platform-dx-head.txt"
git -C "$PLATFORM_WT" rev-parse HEAD > "$OUT/platform-024-head.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/started.txt"
"$KIT/sampler.sh" "$OUT/.sampler-stop" > "$OUT/host-samples.log" 2>&1 &
SAMPLER=$!
pgrep -c -f xverse-dx-sign-in-remover > "$OUT/remover-count-before.txt" || true
{ .venv/bin/python --version; .venv/bin/python -m pytest --version; git --version; node --version; npx playwright --version;
  ls "$PLAYWRIGHT_BROWSERS_PATH"; arm-none-eabi-gdb --version | head -1; bwrap --version; } > "$OUT/tool-versions.txt" 2>&1
uv lock --check --offline > "$OUT/uv-lock-check.log" 2>&1; echo $? > "$OUT/uv-lock-check.exit"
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
pgrep -c -f xverse-dx-sign-in-remover > "$OUT/remover-count-after-pytest.txt" || true
npm run build > "$OUT/build.log" 2>&1; echo $? > "$OUT/build.exit"
STUDIO_BROWSER_OUTPUT="$TMPDIR/dx-repairs-browser" STUDIO_BROWSER_REPORT="$OUT/developer-session-report.json" \
  timeout 3600 npm run test:e2e -- tests/e2e/developer-session.spec.ts > "$OUT/developer-session-e2e.log" 2>&1
echo $? > "$OUT/developer-session-e2e.exit"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/finished.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status-after.txt"
# Survivors (counts only): processes whose arguments name this worktree or the run's temporary roots, Renode and
# bwrap executables started from this worktree's runs, and sign-in page removers (review X5R3-05).
{ echo "studio-dx-worktree=$(ps -eo args | grep -F "$STUDIO_DX_WT" | grep -v grep | grep -vc shell-snapshots)";
  echo "basetemp=$(ps -eo args | grep -F "$BASETEMP" | grep -v grep | grep -vc shell-snapshots)";
  echo "bwrap=$(ps -eo comm | grep -c '^bwrap$')";
  echo "arm-none-eabi-gdb=$(ps -eo comm | grep -c '^arm-none-eabi-g')";
  echo "sign-in-remover=$(pgrep -c -f xverse-dx-sign-in-remover || true)"; } > "$OUT/survivors.txt"
touch "$OUT/.sampler-stop"; wait $SAMPLER; rm -f "$OUT/.sampler-stop"
"$KIT/quiet.sh" > "$OUT/quiet-after.txt" 2>&1; echo $? > "$OUT/quiet-after.exit"
rm -rf "$BASETEMP" "$TMPDIR/dx-repairs-browser"
.venv/bin/python -I "$KIT/assemble.py" "$OUT"
