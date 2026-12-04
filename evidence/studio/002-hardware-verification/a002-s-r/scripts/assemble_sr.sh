#!/bin/bash
# Assemble the sanitized A-002 S-R and section 9 evidence bundle into $1.
set -e
S=$VSDX_ROOT/scratch/stv-t010-sr; B=$1; SAN="python3 -I $VSDX_ROOT/scratch/stv-t010/sanitize.py"
cd $VSDX_ROOT/scratch/stv-t010 && python3 -I assemble_r1.py $B $S/run | tail -1
mkdir -p $B/gate $B/s-r $B/scripts
for f in $S/run/*.jsonl $S/run/gate-*.json $S/run/import-identity.txt; do $SAN $f $B/gate/$(basename $f) > /dev/null; done
for f in guards.txt guide-prehash.txt uv-lock.log uv-lock.exit uv-sync.log uv-sync.exit row5.txt checker.log checker.exit; do $SAN $S/$f $B/s-r/$f > /dev/null; done
for f in apply_sr.py gate_run.py assemble_sr.sh; do $SAN $S/$f $B/scripts/$f > /dev/null; done
$SAN --check $B/gate/* $B/s-r/* $B/scripts/* && echo extra-check-ok
