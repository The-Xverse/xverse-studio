#!/bin/bash
# DX-T009 r1 diagnostics (reviews X9-01, X9-02; soak cases CL-17/LC-16 shortened to 30 s here, full in R-1): CLI module sessions with the X5R2-01 case repeated 300 times, and
# repeated pause-measurement (PA) modules, plain and under self-started CPU load. Every failure keeps its basetemp.
set -u
export VSDX_ROOT=<VSDX_ROOT>
. $VSDX_ROOT/dx-test-env.sh
OUT=$VSDX_ROOT/scratch/dx-t009-r1/diag/out; mkdir -p "$OUT"; cd "$STUDIO_DX_WT"
CASE=tests/contract/test_dx_cli.py::test_r2_x5r2_01_cli_stop_retry_after_a_dropped_response_proves_a_new_connection
MOD=tests/contract/test_dx_cli.py
args=("$MOD"); for r in 1 2 3; do for i in $(seq 1 100); do args+=("$CASE"); done; [ $r -lt 3 ] && args+=("$MOD"); done
DX_RUN_PID=$$ python3 -I $VSDX_ROOT/scratch/dx-final/kit/hostcheck.py sample "$OUT/host-samples.log" "$OUT/STOP" & SAMPLER=$!
load() { PIDS=(); for i in $(seq 1 "$1"); do (while :; do :; done) & PIDS+=($!); done; }
unload() { for p in "${PIDS[@]}"; do kill $p 2>/dev/null; done; wait "${PIDS[@]}" 2>/dev/null; PIDS=(); }
PIDS=()
session() { # name load
  local name=$1; load "$2"
  echo "$name start $(date -u +%FT%TZ) load=$2" >> "$OUT/progress.txt"
  DX_CL17_SECONDS=30 DX_LC16_SECONDS=30 DX_RELAY_DIAG_DIR="$OUT/$name-relays" PYTHONDONTWRITEBYTECODE=1 timeout 5400 .venv/bin/python -m pytest -p no:cacheprovider \
    --keep-duplicates -q -rA --basetemp="$TMPDIR/dx-diag-$name" --junitxml="$OUT/$name-junit.xml" "${args[@]}" > "$OUT/$name.log" 2>&1
  echo "$name exit $? $(date -u +%FT%TZ)" >> "$OUT/progress.txt"; unload
  if grep -q "failed" "$OUT/$name.log"; then cp -a "$TMPDIR/dx-diag-$name" "$OUT/$name-basetemp" 2>/dev/null; fi
  chmod -R u+w "$TMPDIR/dx-diag-$name" 2>/dev/null; rm -rf "$TMPDIR/dx-diag-$name"
}
pa() { # name load
  local name=$1; load "$2"
  echo "$name start $(date -u +%FT%TZ) load=$2" >> "$OUT/progress.txt"
  DX_GDB_REMOTELOG_DIR="$OUT/$name-rsp" PYTHONDONTWRITEBYTECODE=1 timeout 3600 .venv/bin/python -m pytest -p no:cacheprovider -q -rA \
    --basetemp="$TMPDIR/dx-diag-$name" --junitxml="$OUT/$name-junit.xml" tests/integration/test_dx_pause_native.py > "$OUT/$name.log" 2>&1
  local code=$?
  echo "$name exit $code $(date -u +%FT%TZ)" >> "$OUT/progress.txt"; unload
  if [ $code != 0 ]; then cp -a "$TMPDIR/dx-diag-$name" "$OUT/$name-basetemp" 2>/dev/null; else rm -rf "$OUT/$name-rsp"; fi
  chmod -R u+w "$TMPDIR/dx-diag-$name" 2>/dev/null; rm -rf "$TMPDIR/dx-diag-$name"
}
for n in 1 2 3; do pa pa-load-$n 14; done
session cli-plain 0
session cli-load 14
touch "$OUT/STOP"; wait $SAMPLER 2>/dev/null
echo done >> "$OUT/progress.txt"
