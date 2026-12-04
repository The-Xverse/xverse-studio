#!/bin/bash
# Loop the X5R2-01 stop-retry case N times (optionally under CPU load from busy loops started and stopped here).
set -u
export VSDX_ROOT=<VSDX_ROOT>
. $VSDX_ROOT/dx-test-env.sh
OUT=$1; N=$2; LOAD=${3:-0}
mkdir -p "$OUT"; cd "$STUDIO_DX_WT"
PIDS=()
for i in $(seq 1 "$LOAD"); do (while :; do :; done) & PIDS+=($!); done
for i in $(seq 1 "$N"); do
  PYTHONDONTWRITEBYTECODE=1 timeout 600 .venv/bin/python -m pytest -p no:cacheprovider -q -x --basetemp="$TMPDIR/dx-loop-$$" \
    "tests/contract/test_dx_cli.py::test_r2_x5r2_01_cli_stop_retry_after_a_dropped_response_proves_a_new_connection" > "$OUT/run.log" 2>&1
  code=$?
  echo "$i $code $(date -u +%H:%M:%S)" >> "$OUT/exits.txt"
  if [ $code != 0 ]; then cp "$OUT/run.log" "$OUT/fail-$i.log"; fi
  chmod -R u+w "$TMPDIR/dx-loop-$$" 2>/dev/null; rm -rf "$TMPDIR/dx-loop-$$"
done
for p in "${PIDS[@]}"; do kill $p 2>/dev/null; done
wait 2>/dev/null
echo done >> "$OUT/exits.txt"
