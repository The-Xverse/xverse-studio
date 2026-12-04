#!/bin/bash
# DX-T004 successor r2 evidence run on the committed candidate (outside every repository).
set -u
. $VSDX_ROOT/dx-test-env.sh
OUT=$VSDX_ROOT/scratch/dx-t004r2-run/out
rm -rf "$OUT"; mkdir -p "$OUT"
cd "$STUDIO_DX_WT"
git rev-parse HEAD > "$OUT/studio-head.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status.txt"
git -C "$PLATFORM_DX_WT" rev-parse HEAD > "$OUT/platform-dx-head.txt"
git -C "$PLATFORM_WT" rev-parse HEAD > "$OUT/platform-024-head.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/started.txt"
uv lock --check --offline > "$OUT/uv-lock-check.log" 2>&1; echo $? > "$OUT/uv-lock-check.exit"
PYTHONDONTWRITEBYTECODE=1 DX_LC16_SECONDS=600 .venv/bin/python -m pytest -p no:cacheprovider -rA -v \
  --basetemp="$TMPDIR/dx-t004r2-basetemp" --junitxml="$OUT/junit.xml" \
  tests/contract/test_dx_launcher.py tests/contract/test_dx_boundaries.py tests/contract/test_dx_studio_seams.py \
  tests/contract/test_dx_router.py tests/contract/test_dx_reference_contract.py tests/contract/test_dx_local_client.py \
  tests/contract/test_dx_policy_hdk.py tests/contract/test_dx_elf_admission.py tests/contract/test_dx_firmware_retention.py \
  tests/contract/test_dx_preparation.py tests/integration/test_dx_formal_preservation.py > "$OUT/pytest.log" 2>&1
echo $? > "$OUT/pytest.exit"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/finished.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status-after.txt"
pgrep -f "xverse-studio-dx --data-dir $TMPDIR/dx-t004r2-basetemp" > "$OUT/survivors.txt" || true
rm -rf "$TMPDIR/dx-t004r2-basetemp"
