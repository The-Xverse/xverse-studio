#!/bin/bash
# Scripted check of reservation.sh (review X9R3-04): a stand-in run reserves a scratch marker, is killed with
# SIGTERM, SIGINT and SIGHUP, and ends normally; after each, no marker may remain. Prints one line per case; exit 0
# only if every case left no marker. Never touches the real $VSDX_ROOT/HOST-RESERVED.
KIT=$(cd "$(dirname "$0")" && pwd)
DIR=$(mktemp -d)
export DX_RESERVATION_PATH="$DIR/HOST-RESERVED"
export DX_OWN_RESERVATION="owner: reservation-check
started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
status=0
for how in TERM INT HUP normal; do
  # started with default signal dispositions (a background job of a non-interactive shell ignores SIGINT)
  python3 -I -c 'import os, signal, sys
signal.signal(signal.SIGINT, signal.SIG_DFL); signal.signal(signal.SIGQUIT, signal.SIG_DFL)
os.execvp("bash", ["bash", "-c", sys.argv[1], "_", *sys.argv[2:]])' \
    '. "$1/reservation.sh"; reserve || exit 98; arm_release; [ "$2" = normal ] && exit 0; while :; do sleep 0.2; done' "$KIT" "$how" &
  pid=$!
  for _ in $(seq 1 50); do [ -e "$DX_RESERVATION_PATH" ] && break; sleep 0.1; done
  created=$([ -e "$DX_RESERVATION_PATH" ] && echo yes || echo no)
  [ "$how" != normal ] && kill -s "$how" "$pid"
  wait "$pid" 2>/dev/null
  left=$([ -e "$DX_RESERVATION_PATH" ] && echo yes || echo no)
  echo "case=$how marker-created=$created marker-left=$left"
  [ "$left" = no ] || status=1
  rm -f "$DX_RESERVATION_PATH"
done
# a foreign marker (other text) is never removed
printf 'owner: someone else' > "$DX_RESERVATION_PATH"
bash -c '. "$1/reservation.sh"; release' _ "$KIT"
kept=$([ -e "$DX_RESERVATION_PATH" ] && echo yes || echo no)
echo "case=foreign-marker kept=$kept"; [ "$kept" = yes ] || status=1
rm -rf "$DIR"
exit $status
