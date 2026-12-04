#!/bin/bash
# DX-T010 successor r1 counted run (errata E-34 window rule for every part, E-35) on the r1 candidate, outside every
# repository. Every counted part runs under the numeric load gate of E-30 (A-002 E2/E2a): it starts only when the host
# is quiet and load1 and load5 are both <= 6.0 (bounded wait, 3 h); a part during which any 1-minute sample exceeds 8.0
# is void (retained, labelled, repeated, neither pass nor fail); a sample with another worktree's process or another
# workload's reservation makes it invalid (retained, labelled, repeated). Verdicts come from the samples only.
# E-31: a foreign process is any process outside this run's tree whose cwd, executable or arguments point into another
# worktree under $VSDX_ROOT/worktrees or into $VSDX_ROOT/toolchains (the 024 gate_v2 rule; hostcheck.py), each sample
# records them by executable and place; the verdict window ends 10 s after a part; the reservation marker is handled by
# reservation.sh, whose kill check runs first. E-32: the process rule is exactly gate_v2's (hostcheck.py); on abort the
# trap stops the run's whole process tree and records survivors before it releases the marker. E-33 (6): every long
# step runs in the background with `wait` (interruptible); the trap also stops escaped processes of the run's worktrees.
# DX-T010: DX_PARTS selects parts for the abort trials only (the counted run runs all); start with start.py.
# Parts: PA module until three consecutive valid runs (a void or invalid run resets the count; cap 9); R-1 Studio,
# R-1 platform, R-1 browser (hardware-verification + developer-session), live L-01/L-16b/L-12/L-17, live L-07/L-11h
# (each cap 3). A host reservation marker is held for the whole run.
set -u
. $VSDX_ROOT/dx-test-env.sh
KIT=$VSDX_ROOT/scratch/dx-t010-r1/kit
OUT=$VSDX_ROOT/scratch/dx-t010-r1/run/out
NATIVE=$PLATFORM_DX_WT/build/dx-t010r1-sdk-native
export DX_VSCODE_PROFILE=$VSDX_ROOT/scratch/dx-t009-r1/vscode/profile
rm -rf "$OUT"; mkdir -p "$OUT"
cd "$STUDIO_DX_WT"
export DX_OWN_WORKTREES="studio-dx,platform-dx"
# E-33 (6): until the marker exists, an abort stops the run's tree (no marker to release); arm_release replaces this.
. "$KIT/reservation.sh"
export DX_ABORT_RECORD="$OUT/abort-record.txt"
trap 'trap - INT TERM HUP; trap "" INT TERM HUP; stop_tree $$; exit 143' INT TERM HUP
python3 -I "$KIT/sanitize.py" --self-test > "$OUT/sanitize-self-test.txt" 2>&1 & wait $!; echo $? > "$OUT/sanitize-self-test.exit"
timeout 200 "$KIT/reservation-check.sh" > "$OUT/reservation-check.txt" 2>&1 & wait $!; echo $? > "$OUT/reservation-check.exit"
python3 -I "$KIT/gate.py" wait "$OUT/gate-log.txt" run-start 10800 & wait $!; GATE=$?
python3 -I "$KIT/hostcheck.py" check > "$OUT/quiet-before.txt" 2>&1 & wait $!; echo $? > "$OUT/quiet-before.exit"
if [ $GATE != 0 ] || [ "$(cat "$OUT/quiet-before.exit")" != 0 ]; then echo "gate not met; not started"; exit 99; fi
export DX_OWN_RESERVATION="owner: DX-T010 successor r1 evidence run (studio-dx / platform-dx)
purpose: counted run of every part under the E-30/E-32 gate and the E-34 window rule
started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
export DX_RESERVATION_PATH="$VSDX_ROOT/HOST-RESERVED"
export DX_ABORT_RECORD="$OUT/abort-record.txt"  # E-32: on abort, the stopped process tree and its survivors
reserve || { echo "reservation present"; exit 98; }
arm_release
git rev-parse HEAD > "$OUT/studio-head.txt"
candidate_check() {  # E-34: the repeat runs on the product trees of Studio f079818f and platform 30a90b028
  echo "checked: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "studio HEAD $(git rev-parse HEAD); diff to the r1 candidate 789df803 outside evidence/ and specs/ (must be empty):"
  git diff --stat 789df8035031b9cedc692fb4339eebfa92a67573 HEAD -- . ':!evidence' ':!specs'; git status --porcelain --untracked-files=all
  echo "platform-dx HEAD $(git -C "$PLATFORM_DX_WT" rev-parse HEAD); diff to fd14eb83f outside specs/025-virtual-silicon-dx (must be empty):"
  git -C "$PLATFORM_DX_WT" diff --stat fd14eb83f HEAD -- . ':!specs/025-virtual-silicon-dx'
  git -C "$PLATFORM_DX_WT" status --porcelain --untracked-files=no
  echo end
}
candidate_check > "$OUT/candidate-before.txt" 2>&1
git status --porcelain --untracked-files=all > "$OUT/studio-status.txt"
git -C "$PLATFORM_DX_WT" rev-parse HEAD > "$OUT/platform-dx-head.txt"
git -C "$PLATFORM_DX_WT" status --porcelain --untracked-files=no > "$OUT/platform-dx-status.txt"
git -C "$PLATFORM_WT" rev-parse HEAD > "$OUT/platform-024-head.txt"
ls "$XDG_RUNTIME_DIR/xverse-dx" 2>/dev/null | wc -l > "$OUT/runtime-dirs-before.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/started.txt"
DX_RUN_PID=$$ python3 -I "$KIT/hostcheck.py" sample "$OUT" "$OUT/.sampler-stop" > "$OUT/host-samples.log" 2>&1 &
SAMPLER=$!
( .venv/bin/python --version; .venv/bin/python -m pytest --version; git --version; node --version; npm --version;
  npx playwright --version; npx tsc --version; npx vite --version; ls "$PLAYWRIGHT_BROWSERS_PATH"; cmake --version | head -1;
  ninja --version; arm-none-eabi-gdb --version | head -1; bwrap --version; code --version | head -1;
  bwrap --dev-bind / / --unshare-net /usr/share/code/bin/code --user-data-dir="$DX_VSCODE_PROFILE/ud" \
    --extensions-dir="$DX_VSCODE_PROFILE/exts" --list-extensions --show-versions ) > "$OUT/tool-versions.txt" 2>&1 & wait $!
# Review X9R2-07: the computed VSIX hashes themselves, and their check against the toolchain list.
(cd "$VSDX_ROOT/toolchains/vscode-extensions-dx" && sha256sum *.vsix) > "$OUT/vsix-sha256.txt" 2>&1
(cd "$VSDX_ROOT/toolchains/vscode-extensions-dx" && sha256sum -c SHA256SUMS) > "$OUT/vsix-sha256-check.txt" 2>&1
uv lock --check --offline > "$OUT/uv-lock-check.log" 2>&1 & wait $!; echo $? > "$OUT/uv-lock-check.exit"
npm run typecheck > "$OUT/typecheck.log" 2>&1 & wait $!; echo $? > "$OUT/typecheck.exit"
npm run build > "$OUT/build.log" 2>&1 & wait $!; echo $? > "$OUT/build.exit"
(cd apps/studio-web/dist && find . -type f | sort | xargs sha256sum) > "$OUT/dist-SHA256SUMS" & wait $!

# One gated attempt of a part: gate wait, run "$@" (with $ATT the attempt directory), verdict into $ATT/verdict.txt.
# E-32 (abort): it runs in the main shell (never inside a command substitution) and every long step runs in the
# background with `wait`, so a SIGINT/SIGTERM/SIGHUP to the run interrupts the wait and the trap stops the whole tree.
attempt() { # part n cmd...
  local part=$1 n=$2; shift 2
  ATT="$OUT/$part/attempt-$n"; mkdir -p "$ATT"; export ATT
  python3 -I "$KIT/gate.py" wait "$OUT/gate-log.txt" "$part-$n" 10800 & wait $! || { echo gate-timeout > "$ATT/verdict.txt"; return; }
  local start end
  start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  "$@" & wait $!; echo $? > "$ATT/exit"
  # E-34 window rule: the verdict window starts at the part's start and ends when its tests exit ($ATT/tests-ended.txt,
  # written by the part right after pytest) plus the one-sample tail of gate.py (10 s); post-test housekeeping runs
  # after the window has closed and the verdict is computed; its samples are recorded, labelled outside the window.
  end=$(cat "$ATT/tests-ended.txt" 2>/dev/null || date -u +%Y-%m-%dT%H:%M:%SZ)
  sleep 11 & wait $!  # the verdict window ends 10 s after the tests (gate.py); wait for that sample
  python3 -I "$KIT/gate.py" verdict "$OUT/host-samples.log" "$start" "$end" "$ATT/verdict.json" > /dev/null & wait $!
  python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["verdict"])' "$ATT/verdict.json" > "$ATT/verdict.txt"
  if declare -F "${part}_housekeeping" > /dev/null; then
    local hk_start hk_end
    hk_start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    "${part}_housekeeping" & wait $!
    hk_end=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    sleep 11 & wait $!
    python3 -I - "$OUT/host-samples.log" "$hk_start" "$hk_end" > "$ATT/housekeeping-samples.txt" <<'PY' & wait $!
import sys
from datetime import datetime, timedelta
log, start, end = sys.argv[1:4]
parse = lambda text: datetime.strptime(text[:20], "%Y-%m-%dT%H:%M:%SZ")
low, high = parse(start), parse(end) + timedelta(seconds=10)
print(f"housekeeping {start} .. {end} (+10 s): OUTSIDE the verdict window (E-34); recorded, not part of the verdict")
for line in open(log):
    try:
        stamp = parse(line.split(" ", 1)[0])
    except ValueError:
        continue
    if low <= stamp <= high:
        print(line.rstrip())
PY
  fi
}
counted() { # part cap cmd...  -> first valid attempt counts
  local part=$1 cap=$2 n verdict; shift 2
  for n in $(seq 1 "$cap"); do
    attempt "$part" "$n" "$@"; verdict=$(cat "$OUT/$part/attempt-$n/verdict.txt")
    echo "$part attempt-$n $verdict exit=$(cat "$OUT/$part/attempt-$n/exit" 2>/dev/null)" >> "$OUT/parts.txt"
    if [ "$verdict" = valid ]; then echo "attempt-$n" > "$OUT/$part/counted.txt"; return; fi
    [ "$verdict" = gate-timeout ] && break
  done
  echo NOT_RUN > "$OUT/$part/counted.txt"
}

pa_run() {
  PYTHONDONTWRITEBYTECODE=1 DX_GDB_REMOTELOG_DIR="$ATT/rsp" timeout 3600 .venv/bin/python -m pytest -p no:cacheprovider -rA -v \
    --basetemp="$TMPDIR/dx-t010r1-pa" --junitxml="$ATT/junit.xml" tests/integration/test_dx_pause_native.py > "$ATT/pytest.log" 2>&1
  local code=$?
  date -u +%Y-%m-%dT%H:%M:%SZ > "$ATT/tests-ended.txt"  # E-34 window end (E-35 (9): every part)
  return $code
}
pa_housekeeping() {  # after the verdict window; a failed attempt's data root is retained outside the bundle input
  if [ "$(cat "$ATT/exit")" = 0 ]; then rm -rf "$ATT/rsp"; else
    mkdir -p "$VSDX_ROOT/scratch/dx-t010-r1/retained" && cp -a "$TMPDIR/dx-t010r1-pa" "$VSDX_ROOT/scratch/dx-t010-r1/retained/pa-$(basename "$ATT")" 2>/dev/null; fi
  chmod -R u+w "$TMPDIR/dx-t010r1-pa" 2>/dev/null; rm -rf "$TMPDIR/dx-t010r1-pa"
}
studio_run() {
  local sel dx
  sel=$(python3 -I -c 'import json,sys; print(" ".join(a for a in json.load(open(sys.argv[1])) if a.startswith("tests/")))' "$KIT/s0-argv.json")
  # DX-T010 (E-33 (12)): "all 024 Studio test files" on the accepted M2 = the Python Studio tests of the 024 allowlist.
  local m2
  m2=$(python3 -I -c 'import json,sys; print(" ".join(sorted(e["path"] for e in json.load(open(sys.argv[1]))["files"] if e.get("repository") == "xverse-studio" and e["path"].startswith("tests/") and e["path"].endswith(".py"))))' "$PLATFORM_DX_WT/specs/024-rtl-verification-studio/implementation-files.json")
  echo "$sel $m2" | tr ' ' '\n' > "$ATT/studio-selection.txt"
  sel="$sel $m2"
  dx=$(ls tests/contract/test_dx_*.py tests/integration/test_dx_*.py | sort | tr '\n' ' ')
  PYTHONDONTWRITEBYTECODE=1 DX_RELAY_DIAG_DIR="$ATT/relays" DX_LC16_SECONDS=600 DX_CL17_SECONDS=600 timeout 21600 \
    .venv/bin/python -m pytest -p no:cacheprovider -rA -v --basetemp="$TMPDIR/dx-t010r1-basetemp" \
    --junitxml="$ATT/studio-junit.xml" $sel $dx > "$ATT/studio-pytest.log" 2>&1
  local code=$?
  date -u +%Y-%m-%dT%H:%M:%SZ > "$ATT/tests-ended.txt"  # E-34: the verdict window ends here (+ the tail)
  return $code
}
studio_housekeeping() {  # E-34: after the verdict window
  chmod -R u+w "$TMPDIR/dx-t010r1-basetemp" 2>/dev/null; rm -rf "$TMPDIR/dx-t010r1-basetemp"
}
platform_run() {
  local sel code
  (cd "$PLATFORM_DX_WT" && XVERSE_XCOM_TOOLCHAIN=$VSDX_ROOT/toolchains/xcom-prefix-7e6 \
    XVERSE_XCOM_PACKAGE_MANIFEST=$VSDX_ROOT/toolchains/xcom-packages-7e6/package-manifest.json XVERSE_XCOM_T025_TEST_TOOLCHAIN=/ \
    cmake -S . -B "$NATIVE" -G Ninja -DBUILD_TESTING=ON > "$ATT/native-configure.log" 2>&1 &&
    cmake --build "$NATIVE" --target xverse_maestro_public_native_exchange > "$ATT/native-build.log" 2>&1) || return 90
  sel=$(python3 -I -c 'import json,sys; print(" ".join(a for a in json.load(open(sys.argv[1])) if a.startswith(("tests/","examples/"))))' "$KIT/p0-argv.json")
  (cd "$PLATFORM_DX_WT" && PYTHONDONTWRITEBYTECODE=1 XVERSE_MPX_NATIVE_EXCHANGE=$NATIVE/tests/maestro_public/native/xverse_maestro_public_native_exchange \
    XVERSE_RTL_BUILD_DIR=$PLATFORM_WT/build/rtl-verification timeout 10800 .venv/bin/python -m pytest -p no:cacheprovider -rA -v \
    --basetemp="$TMPDIR/dx-t010r1-platform-basetemp" --junitxml="$ATT/platform-junit.xml" $sel examples/rtl-cosim/virtual-hdk/tests \
    > "$ATT/platform-pytest.log" 2>&1); code=$?
  date -u +%Y-%m-%dT%H:%M:%SZ > "$ATT/tests-ended.txt"
  return $code
}
platform_housekeeping() {
  chmod -R u+w "$TMPDIR/dx-t010r1-platform-basetemp" 2>/dev/null; rm -rf "$TMPDIR/dx-t010r1-platform-basetemp" "$NATIVE"
}
e2e_run() {
  DX_SCREENSHOT_DIR="$ATT/screenshots" STUDIO_BROWSER_OUTPUT="$TMPDIR/dx-t010r1-browser" STUDIO_BROWSER_REPORT="$ATT/e2e-report.json" \
    timeout 7200 npm run test:e2e -- tests/e2e/hardware-verification.spec.ts tests/e2e/developer-session.spec.ts \
    tests/e2e/hardware-artifacts.spec.ts tests/e2e/hardware-comparison.spec.ts > "$ATT/e2e.log" 2>&1
  local code=$?; date -u +%Y-%m-%dT%H:%M:%SZ > "$ATT/tests-ended.txt"; return $code
}
e2e_housekeeping() { rm -rf "$TMPDIR/dx-t010r1-browser"; }
live_run() {
  mkdir -p "$ATT/live"
  "$STUDIO_DX_WT/.venv/bin/python" -I "$KIT/live.py" "$ATT/live" l01-l16b l12 l17 > "$ATT/live.log" 2>&1
  local code=$?; date -u +%Y-%m-%dT%H:%M:%SZ > "$ATT/tests-ended.txt"; return $code
}
live_vscode_run() {
  mkdir -p "$ATT/live-vscode"
  bwrap --dev-bind / / --unshare-net --die-with-parent "$STUDIO_DX_WT/.venv/bin/python" -I "$KIT/live.py" "$ATT/live-vscode" l07 l11h \
    > "$ATT/live-vscode.log" 2>&1
  local code=$?; date -u +%Y-%m-%dT%H:%M:%SZ > "$ATT/tests-ended.txt"; return $code
}

PARTS=${DX_PARTS:-"pa studio platform e2e live live-vscode"}  # E-35 (9): every part
want() { case " $PARTS " in *" $1 "*) return 0;; esac; return 1; }
# PA: three consecutive valid runs (E-28 (4), E-30 (1)).
valid=0
want pa && for n in $(seq 1 9); do
  attempt pa "$n" pa_run; verdict=$(cat "$OUT/pa/attempt-$n/verdict.txt")
  echo "pa attempt-$n $verdict exit=$(cat "$OUT/pa/attempt-$n/exit" 2>/dev/null)" >> "$OUT/parts.txt"
  if [ "$verdict" = valid ]; then
    if [ "$(cat "$OUT/pa/attempt-$n/exit")" = 0 ]; then valid=$((valid+1)); else echo "pa attempt-$n failed (counted)" >> "$OUT/parts.txt"; break; fi
  else
    valid=0
    [ "$verdict" = gate-timeout ] && break
  fi
  if [ $valid = 3 ]; then break; fi
done
want pa && echo "$valid" > "$OUT/pa/consecutive-valid.txt"
want studio && counted studio 6 studio_run  # E-34 (2) cap 6 for the Studio part
want platform && counted platform 3 platform_run
want e2e && counted e2e 3 e2e_run
want live && counted live 3 live_run
want live-vscode && counted live-vscode 3 live_vscode_run
echo "$PARTS" > "$OUT/parts-selected.txt"

date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/finished.txt"
git status --porcelain --untracked-files=all > "$OUT/studio-status-after.txt"
candidate_check > "$OUT/candidate-after.txt" 2>&1
git -C "$PLATFORM_DX_WT" status --porcelain --untracked-files=no > "$OUT/platform-dx-status-after.txt"
ls "$XDG_RUNTIME_DIR/xverse-dx" 2>/dev/null | wc -l > "$OUT/runtime-dirs-after.txt"
{ echo "studio-dx-worktree=$(ps -eo args | grep -F "$STUDIO_DX_WT" | grep -v grep | grep -vc shell-snapshots)";
  echo "run-temporary-outside-run=$(python3 -I "$KIT/hostcheck.py" run-temporaries "$$" "$TMPDIR/dx-t010r1-")";  # E-35 (7), X10-03
  echo "bwrap=$(ps -eo comm | grep -c '^bwrap$')";
  echo "arm-none-eabi-gdb=$(ps -eo comm | grep -c '^arm-none-eabi-g')";
  echo "vscode=$(ps -eo args | grep -F /usr/share/code/ | grep -v grep | grep -vc shell-snapshots)";
  echo "sign-in-remover=$(pgrep -c -f xverse-dx-sign-in-remover || true)";
  echo "xverse-dx-runtime-dirs-before=$(cat "$OUT/runtime-dirs-before.txt")";
  echo "xverse-dx-runtime-dirs-after=$(cat "$OUT/runtime-dirs-after.txt")"; } > "$OUT/survivors.txt"
touch "$OUT/.sampler-stop"; wait $SAMPLER; rm -f "$OUT/.sampler-stop"
python3 -I "$KIT/hostcheck.py" check > "$OUT/quiet-after.txt" 2>&1 & wait $!; echo $? > "$OUT/quiet-after.exit"
.venv/bin/python -I "$KIT/assemble.py" "$OUT" & wait $!
