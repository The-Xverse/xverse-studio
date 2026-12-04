#!/bin/bash
# Scripted check of reservation.sh (reviews X9R3-04, X9R4-03, X10-06: a foreign build-root process survives; X10R2-04: a bystander sharing the caller's session survives): a stand-in run reserves a scratch marker and starts child
# and grandchild processes (long-running processes tagged with a unique argument); it is killed with SIGTERM, SIGINT and SIGHUP or
# ends normally. Case "escaped" (DX-T010, review X9R5-03): a grandchild double-forks out of the tree (re-parented) with
# its cwd in the studio-dx worktree; its inherited run tag identifies it after detachment. Each case must have created the marker; after an abort no tagged process and no marker may remain; after
# a normal exit no marker. A foreign marker is never removed. Prints one line per case; exit 0 only if every case passed.
# Never touches the real $VSDX_ROOT/HOST-RESERVED.
KIT=$(cd "$(dirname "$0")" && pwd)
DIR=$(mktemp -d)
cd "$VSDX_ROOT/worktrees/studio-main-dx" || exit 1  # Bystanders inherit the run worktree, as in the rejected preflight.
export DX_RESERVATION_PATH="$DIR/HOST-RESERVED" DX_ABORT_RECORD="$DIR/abort.txt"
export DX_OWN_RESERVATION="owner: reservation-check
started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
TAG="dx-reservation-check-$$-$RANDOM"
export DX_RUN_TAG="check-$RANDOM$RANDOM" DX_RUN_START="$(date +%s)"  # E-35 (4): the stand-in run's tag
status=0
# E-35 (4), review X10-06: a foreign process whose executable is under the build root (not the run's: no tag, its own
# session, started outside the stand-in) must survive every abort.
FTAG="dx-reservation-foreign-$$-$RANDOM"
env -u DX_RUN_TAG setsid "$VSDX_ROOT/toolchains/node-24.22.1/bin/node" -e "setTimeout(() => {}, 600000)" "$FTAG" < /dev/null > /dev/null 2>&1 &
sleep 1
for how in TERM INT HUP escaped normal; do
  rm -f "$DIR/ready" "$DIR/go"
  python3 -I -c 'import os, signal, sys
signal.signal(signal.SIGINT, signal.SIG_DFL); signal.signal(signal.SIGQUIT, signal.SIG_DFL)
os.setsid()  # its own session, as start.py gives the real run (start_new_session=True; E-36 (3)): the stand-in must be started the same way
os.execvp("bash", ["bash", "-c", sys.argv[1], "_", *sys.argv[2:]])' \
    'KIT="$1"; . "$1/reservation.sh"; reserve || exit 98; arm_release
     python3 -c "import time; time.sleep(300)" "$3" &
     bash -c "python3 -c \"import time; time.sleep(300)\" $3 & wait" &
     if [ "$2" = escaped ]; then (cd "$VSDX_ROOT/worktrees/studio-main-dx" && python3 -c "import os, time; os.fork() and os._exit(0); os.setsid(); os.fork() and os._exit(0); time.sleep(300)" "$3"); fi
     sleep 0.5; touch "$4/ready"
     if [ "$2" = normal ]; then while [ ! -e "$4/go" ]; do sleep 0.1; done; kill %1 %2 2>/dev/null; exit 0; fi; wait' "$KIT" "$how" "$TAG" "$DIR" &
  pid=$!
  for _ in $(seq 1 100); do [ -e "$DIR/ready" ] && [ -e "$DX_RESERVATION_PATH" ] && break; sleep 0.1; done
  created=$([ -e "$DX_RESERVATION_PATH" ] && echo yes || echo no)
  children=$(pgrep -fc -- "$TAG" || true)
  if [ "$how" = normal ]; then touch "$DIR/go"; elif [ "$how" = escaped ]; then kill -s TERM "$pid"; else kill -s "$how" "$pid"; fi
  wait "$pid" 2>/dev/null
  sleep 0.5
  left=$([ -e "$DX_RESERVATION_PATH" ] && echo yes || echo no)
  orphans=$(pgrep -fc -- "$TAG" || true)
  echo "case=$how marker-created=$created children-before=$children marker-left=$left tagged-processes-left=$orphans"
  [ "$created" = yes ] && [ "$left" = no ] || status=1
  [ "$how" = normal ] || [ "$orphans" = 0 ] || status=1
  [ "$how" = normal ] || [ "$children" -ge 2 ] || status=1
  pkill -f -- "$TAG" 2>/dev/null; rm -f "$DX_RESERVATION_PATH"
done
# E-36 (3), review X10R2-04: a stand-in run started WITHOUT its own session (as start.py did before E-36, when started
# without an external setsid) must never stop a bystander that shares its session; the bystander has no run tag.
BTAG="dx-reservation-bystander-$$-$RANDOM"
rm -f "$DIR/ready" "$DIR/go" "$DIR/spid"
setsid bash -c '. "$1/reservation.sh"
  env -u DX_RUN_TAG python3 -c "import time; time.sleep(300)" "$3" &
  bash -c "KIT=\"\$1\"; . \"\$1/reservation.sh\"; reserve || exit 98; arm_release; echo \$\$ > \"\$2/spid\"; touch \"\$2/ready\"; sleep 300 & wait" _ "$1" "$2" &
  sleep 3; wait %2' _ "$KIT" "$DIR" "$BTAG" < /dev/null > /dev/null 2>&1 &
for _ in $(seq 1 100); do [ -e "$DIR/ready" ] && [ -e "$DX_RESERVATION_PATH" ] && break; sleep 0.1; done
records_before=$(grep -c "abort-stop started" "$DX_ABORT_RECORD" 2>/dev/null || true); records_before=${records_before:-0}
spid=$(cat "$DIR/spid" 2>/dev/null)
bystander=$(pgrep -fc -- "$BTAG" || true)
[ -n "$spid" ] && kill -s TERM "$spid"
for _ in $(seq 1 400); do [ -e "$DX_RESERVATION_PATH" ] || break; sleep 0.1; done  # the trap finishes (its stop takes up to 30 s)
sleep 1
bystander_after=$(pgrep -fc -- "$BTAG" || true)
records_after=$(grep -c "abort-stop started" "$DX_ABORT_RECORD" 2>/dev/null || true)
stopped=$([ "${records_after:-0}" -gt "$records_before" ] && echo yes || echo no)
echo "case=bystander-in-the-callers-session before=$bystander abort-stop-ran=$stopped survived-an-abort=$([ "$bystander_after" -ge 1 ] && echo yes || echo no) marker-left=$([ -e "$DX_RESERVATION_PATH" ] && echo yes || echo no)"
[ "$bystander" -ge 1 ] && [ "$bystander_after" -ge 1 ] || status=1
[ -e "$DX_RESERVATION_PATH" ] && status=1
[ -n "$spid" ] && [ "$stopped" = yes ] || status=1
pkill -f -- "$BTAG" 2>/dev/null; pkill -f -- "$DIR" 2>/dev/null; rm -f "$DX_RESERVATION_PATH"
foreign=$(pgrep -fc -- "$FTAG" || true)
echo "case=foreign-build-root-process survived-every-abort=$([ "$foreign" -ge 1 ] && echo yes || echo no)"
[ "$foreign" -ge 1 ] || status=1
pkill -f -- "$FTAG" 2>/dev/null
printf 'owner: someone else' > "$DX_RESERVATION_PATH"
bash -c '. "$1/reservation.sh"; release' _ "$KIT"
kept=$([ -e "$DX_RESERVATION_PATH" ] && echo yes || echo no)
echo "case=foreign-marker kept=$kept"; [ "$kept" = yes ] || status=1
echo "--- abort records ---"; sed 's/^/  /' "$DX_ABORT_RECORD" 2>/dev/null
rm -rf "$DIR"
exit $status
