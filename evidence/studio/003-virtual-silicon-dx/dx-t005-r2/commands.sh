#!/bin/bash
# DX-T005 successor r2 evidence run (review round 2 repairs) on the committed candidate (outside every repository).
set -u
. $VSDX_ROOT/dx-test-env.sh
OUT=$VSDX_ROOT/scratch/dx-t005-r2-run/out
rm -rf "$OUT"; mkdir -p "$OUT"
cd "$STUDIO_DX_WT"
git rev-parse HEAD > "$OUT/studio-head.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status.txt"
git -C "$PLATFORM_DX_WT" rev-parse HEAD > "$OUT/platform-dx-head.txt"
git -C "$PLATFORM_WT" rev-parse HEAD > "$OUT/platform-024-head.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/started.txt"
uv lock --check --offline > "$OUT/uv-lock-check.log" 2>&1; echo $? > "$OUT/uv-lock-check.exit"
# DX-T005 (tests/contract/test_dx_cli.py in full: CL cases, CL-17 and LC-16 at 600 s, r1 and r2 cases).
PYTHONDONTWRITEBYTECODE=1 DX_LC16_SECONDS=600 DX_CL17_SECONDS=600 timeout 7200 .venv/bin/python -m pytest -p no:cacheprovider -rA -v \
  --basetemp="$TMPDIR/dx-t005r2-basetemp" --junitxml="$OUT/junit.xml" \
  tests/contract/test_dx_cli.py > "$OUT/pytest.log" 2>&1
echo $? > "$OUT/pytest.exit"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/finished.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status-after.txt"
pgrep -af "$TMPDIR/dx-t005r2-basetemp" | sed 's/^[0-9]* //' > "$OUT/survivors.txt" || true
pgrep -c -f "$TMPDIR/dx-t005r2-basetemp" > "$OUT/survivor-count.txt" || true
pgrep -c -f xverse-dx-sign-in-remover > "$OUT/remover-count.txt" || true
rm -rf "$TMPDIR/dx-t005r2-basetemp"
