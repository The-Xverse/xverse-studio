#!/bin/bash
# DX-T009 r1 X9-02 diagnostics (successor of run.sh, whose cli sessions collapsed duplicate node IDs and whose
# unload waited on the sampler): two full test_dx_cli.py sessions, each with 300 copies of the X5R2-01 case
# interleaved among the module's cases; plain, then under 8 self-started busy loops. Soak cases shortened to 30 s.
set -u
export VSDX_ROOT=<VSDX_ROOT>
. $VSDX_ROOT/dx-test-env.sh
OUT=$VSDX_ROOT/scratch/dx-t009-r1/diag/out2; mkdir -p "$OUT"; cd "$STUDIO_DX_WT"
DX_RUN_PID=$$ python3 -I $VSDX_ROOT/scratch/dx-final/kit/hostcheck.py sample "$OUT" "$OUT/STOP" > "$OUT/host-samples.log" 2>&1 & SAMPLER=$!
session() { # name busy-loops
  local name=$1 n=$2 pids=() i
  for i in $(seq 1 "$n"); do (while :; do :; done) & pids+=($!); done
  echo "$name start $(date -u +%FT%TZ) load=$n" >> "$OUT/progress.txt"
  PYTHONPATH="$VSDX_ROOT/scratch/dx-t009-r1/diag${PYTHONPATH:+:$PYTHONPATH}" DX_REPEAT_NODE="tests/contract/test_dx_cli.py::test_r2_x5r2_01_cli_stop_retry_after_a_dropped_response_proves_a_new_connection" \
    DX_REPEAT_COUNT=300 DX_CL17_SECONDS=30 DX_LC16_SECONDS=30 DX_RELAY_DIAG_DIR="$OUT/$name-relays" PYTHONDONTWRITEBYTECODE=1 \
    timeout 7200 .venv/bin/python -m pytest -p no:cacheprovider -p repeat_plugin -q -rA --basetemp="$TMPDIR/dx-diag2-$name" \
    --junitxml="$OUT/$name-junit.xml" tests/contract/test_dx_cli.py > "$OUT/$name.log" 2>&1
  echo "$name exit $? $(date -u +%FT%TZ)" >> "$OUT/progress.txt"
  if [ ${#pids[@]} -gt 0 ]; then kill "${pids[@]}"; wait "${pids[@]}" 2>/dev/null; fi
  if grep -q " failed" "$OUT/$name.log"; then cp -a "$TMPDIR/dx-diag2-$name" "$OUT/$name-basetemp" 2>/dev/null; fi
  chmod -R u+w "$TMPDIR/dx-diag2-$name" 2>/dev/null; rm -rf "$TMPDIR/dx-diag2-$name"
}
session cli-plain 0
session cli-load 8
touch "$OUT/STOP"; wait $SAMPLER
echo done >> "$OUT/progress.txt"
