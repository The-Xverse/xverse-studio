#!/bin/bash
# E-32 measurement: GDB/MI request-response latency (stub round trips) during the PA module, plain and under 14
# self-started busy loops. Output retained per run (logs, latency jsonl, junit).
export VSDX_ROOT=<VSDX_ROOT>
. $VSDX_ROOT/dx-test-env.sh
OUT=$VSDX_ROOT/scratch/dx-t009-r4/latency; cd "$STUDIO_DX_WT"
DX_RUN_PID=$$ python3 -I $VSDX_ROOT/scratch/dx-t009-r3/kit/hostcheck.py sample "$OUT" "$OUT/STOP" > "$OUT/host-samples.log" 2>&1 & S=$!
for mode in plain load14; do
  pids=(); [ $mode = load14 ] && for i in $(seq 1 14); do (while :; do :; done) & pids+=($!); done
  echo "$mode start $(date -u +%FT%TZ)" >> "$OUT/progress.txt"
  DX_GDB_LATENCY_LOG="$OUT/$mode-latency.jsonl" PYTHONDONTWRITEBYTECODE=1 timeout 3600 .venv/bin/python -m pytest -p no:cacheprovider -q -rA \
    --basetemp="$TMPDIR/dx-lat-$mode" --junitxml="$OUT/$mode-junit.xml" tests/integration/test_dx_pause_native.py > "$OUT/$mode.log" 2>&1
  echo "$mode exit $? $(date -u +%FT%TZ)" >> "$OUT/progress.txt"
  [ ${#pids[@]} -gt 0 ] && { kill "${pids[@]}"; wait "${pids[@]}" 2>/dev/null; }
  chmod -R u+w "$TMPDIR/dx-lat-$mode" 2>/dev/null; rm -rf "$TMPDIR/dx-lat-$mode"
done
touch "$OUT/STOP"; wait $S; echo done >> "$OUT/progress.txt"
