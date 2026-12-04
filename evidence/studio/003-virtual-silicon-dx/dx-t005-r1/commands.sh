#!/bin/bash
# DX-T005 successor r1 evidence run (CLI core repairs; DX-T004 r4, DX-T006 r2) with every DX-T004/DX-T006 case re-run on the committed candidate (outside every repository).
set -u
. $VSDX_ROOT/dx-test-env.sh
OUT=$VSDX_ROOT/scratch/dx-t005-r1-run/out
rm -rf "$OUT"; mkdir -p "$OUT"
cd "$STUDIO_DX_WT"
git rev-parse HEAD > "$OUT/studio-head.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status.txt"
git -C "$PLATFORM_DX_WT" rev-parse HEAD > "$OUT/platform-dx-head.txt"
git -C "$PLATFORM_WT" rev-parse HEAD > "$OUT/platform-024-head.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/started.txt"
uv lock --check --offline > "$OUT/uv-lock-check.log" 2>&1; echo $? > "$OUT/uv-lock-check.exit"
# DX-T005 (tests/contract/test_dx_cli.py, CL-17 and LC-16 at 600 s) plus every DX-T004 and DX-T006 test file
# FP-01 (formal native tests) included, LC-16 at its full 600 s.
PYTHONDONTWRITEBYTECODE=1 DX_LC16_SECONDS=600 DX_CL17_SECONDS=600 timeout 18000 .venv/bin/python -m pytest -p no:cacheprovider -rA -v \
  --basetemp="$TMPDIR/dx-t005r1-basetemp" --junitxml="$OUT/junit.xml" \
  tests/contract/test_dx_owner.py tests/contract/test_dx_roots.py tests/contract/test_dx_session_templates.py \
  tests/integration/test_dx_session_native.py tests/integration/test_dx_isolation_native.py \
  tests/integration/test_dx_pause_native.py tests/integration/test_dx_mmio_native.py \
  tests/integration/test_dx_evidence.py \
  tests/contract/test_dx_launcher.py tests/contract/test_dx_boundaries.py tests/contract/test_dx_studio_seams.py \
  tests/contract/test_dx_router.py tests/contract/test_dx_reference_contract.py tests/contract/test_dx_local_client.py \
  tests/contract/test_dx_policy_hdk.py tests/contract/test_dx_elf_admission.py tests/contract/test_dx_firmware_retention.py \
  tests/contract/test_dx_preparation.py tests/integration/test_dx_formal_preservation.py tests/contract/test_dx_cli.py > "$OUT/pytest.log" 2>&1
echo $? > "$OUT/pytest.exit"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/finished.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status-after.txt"
pgrep -af "$TMPDIR/dx-t005r1-basetemp" | sed 's/^[0-9]* //' > "$OUT/survivors.txt" || true
pgrep -c -f "$TMPDIR/dx-t005r1-basetemp" > "$OUT/survivor-count.txt" || true
rm -rf "$TMPDIR/dx-t005r1-basetemp"
