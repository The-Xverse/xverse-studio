#!/bin/bash
# E-36 (3), review X10R2-04: start.py gives the run its own session. Trial: a caller session (as a harness shell) holds a
# bystander process without the run tag; start.py starts a stand-in run (reserves a scratch marker, arms the abort trap);
# the stand-in is aborted with SIGTERM. The bystander must survive, the marker must be gone, the stand-in's tree must be
# stopped, and start-command.txt must say that the run leads its own session. Never touches the real reservation marker.
KIT=$(cd "$(dirname "$0")" && pwd)
DIR=$(mktemp -d)
BTAG="dx-start-trial-bystander-$$-$RANDOM"
mkdir -p "$DIR/run"
cat > "$DIR/standin.sh" <<'EOS'
. "$KIT/reservation.sh"
export DX_ABORT_RECORD="$DIR/abort.txt" DX_RESERVATION_PATH="$DIR/HOST-RESERVED" DX_OWN_RESERVATION="owner: start-trial"
reserve || exit 98
arm_release
python3 -c "import time; time.sleep(300)" "$DIR/standin-child" &
touch "$DIR/ready"; wait
EOS
export KIT DIR
setsid bash -c '
  env -u DX_RUN_TAG python3 -c "import time; time.sleep(300)" "$3" &   # the bystander: in the caller session, no run tag
  python3 -I "$1/start.py" "$2/standin.sh" "$2/run/out" &
  wait' _ "$KIT" "$DIR" "$BTAG" < /dev/null > "$DIR/start.out" 2>&1 &
sleep 1
for _ in $(seq 1 100); do [ -e "$DIR/ready" ] && break; sleep 0.1; done
echo "stand-in-ready=$([ -e "$DIR/ready" ] && echo yes || echo no)"
RUNPID=$(cat "$DIR/run/run-pid.txt" 2>/dev/null)
echo "marker-present-before=$([ -e "$DIR/HOST-RESERVED" ] && echo yes || echo no)"
before=$(pgrep -fc -- "$BTAG" || true)
[ -n "$RUNPID" ] && kill -s TERM "$RUNPID"
for _ in $(seq 1 400); do [ -e "$DIR/HOST-RESERVED" ] || break; sleep 0.1; done
sleep 2
after=$(pgrep -fc -- "$BTAG" || true)
echo "bystander before=$before after=$after survived-the-abort=$([ "$after" -ge 1 ] && echo yes || echo no)"
echo "marker-present-after=$([ -e "$DIR/HOST-RESERVED" ] && echo yes || echo no)"
echo "stand-in tree stopped=$([ "$(pgrep -fc -- "$DIR/standin-child" || true)" = 0 ] && echo yes || echo no)"
echo "--- start-command.txt ---"; cat "$DIR/run/out/start-command.txt" 2>/dev/null || cat "$DIR/run/start-command.txt"
echo "--- abort record ---"; sed 's/^/  /' "$DIR/abort.txt" 2>/dev/null
pkill -f -- "$BTAG" 2>/dev/null
rm -rf "$DIR"
[ "$after" -ge 1 ] && [ -n "$RUNPID" ]
