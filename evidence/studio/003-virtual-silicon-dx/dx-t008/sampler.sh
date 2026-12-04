#!/bin/bash
# Host sampler for an evidence run (review X7-04): every 15 s one line with the UTC time, load averages,
# HOST-RESERVED presence and the number of processes of the studio-002/platform-024 worktrees (pytest/renode/any).
# No PID, argument or user name is written. Stops when the file named by $1 (stop flag) exists.
VSDX_ROOT=${VSDX_ROOT:?source env.sh first}
STOP="$1"
while [ ! -e "$STOP" ]; do
  others=$(ps -eo args | grep -E 'studio-002|platform-024' | grep -v grep)
  any=$(printf '%s' "$others" | grep -c .)
  pytest=$(printf '%s' "$others" | grep -c pytest)
  renode=$(printf '%s' "$others" | grep -ci renode)
  reserved=0; [ -e "$VSDX_ROOT/HOST-RESERVED" ] && reserved=1
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) load=$(cut -d' ' -f1-3 /proc/loadavg) reserved=$reserved other=$any pytest=$pytest renode=$renode"
  sleep 15
done
