#!/usr/bin/env bash
# Execute both targeted diagnoses after the counted run relinquishes the reservation.
set -euo pipefail
VSDX_ROOT=$(realpath -- "$1")
export VSDX_ROOT
scratch="$VSDX_ROOT/scratch/dx-t011-paired-r3"
KIT="$scratch/kit"
out="$scratch/cl13-diagnostics/measurements"
target=tests/contract/test_dx_cli.py::test_cl13_pending_run_ended_by_attach_timeout_is_terminal_then_fresh
mkdir "$out"
export DX_OWN_WORKTREES=studio-main-dx,studio-dx,platform-dx-main-verify,platform-dx
export DX_RUN_PID=$$
export DX_RUN_START
DX_RUN_START=$(date +%s)
export DX_RUN_TAG=dx-t011-e37b-cl13-diagnostics
export DX_RESERVATION_PATH="$VSDX_ROOT/HOST-RESERVED"
export DX_ABORT_RECORD="$out/abort.txt"
export DX_OWN_RESERVATION="DX-T011 non-counted CL-13 and recovery diagnostics, $(date -u +%Y-%m-%dT%H:%M:%SZ)"
source "$KIT/reservation.sh"
python3 -I "$KIT/gate.py" wait "$out/gate.log" cl13-diagnostics 1800
reserve
arm_release
sha256sum "$0" "$scratch/cl13-diagnostics/cl13_timing.py" "$scratch/cl13-diagnostics/mpx_recovery_timing.py" "$KIT/gate.py" "$KIT/hostcheck.py" > "$out/inputs.sha256"
python3 -I "$KIT/hostcheck.py" sample "$out" "$out/.stop" > "$out/host-samples.log" &
sampler=$!
start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
run_trial() (
  side=$1
  suffix=$2
  delay=$3
  cd "$out"
  mkdir "$side-$suffix"
  local trial="$out/$side-$suffix"
  if [ "$side" = initial ]; then
    source "$VSDX_ROOT/dx-test-env.sh"
  else
    source "$KIT/paired-env.sh"
  fi
  cd "$STUDIO_DX_WT"
  git rev-parse HEAD 'HEAD^{tree}' > "$trial/studio-revision.txt"
  git -C "$PLATFORM_DX_WT" rev-parse HEAD 'HEAD^{tree}' > "$trial/platform-revision.txt"
  test -z "$(git status --porcelain --untracked-files=all)"
  test -z "$(git -C "$PLATFORM_DX_WT" status --porcelain --untracked-files=all)"
  { .venv/bin/python --version; .venv/bin/python -m pytest --version; sha256sum "$DX_HDK_TRUST"; } > "$trial/environment.txt"
  local code=0
  DX_CL13_TIMING="$trial/timing.json" DX_CL13_DISPATCH_DELAY="$delay" \
    PYTHONPATH="$scratch/cl13-diagnostics" PYTHONDONTWRITEBYTECODE=1 timeout 180 .venv/bin/python -m pytest \
      -p no:cacheprovider -p cl13_timing -rA -v --tb=short --basetemp="$trial/fixtures" \
      --junitxml="$trial/junit.xml" "$target" > "$trial/pytest.log" 2>&1 || code=$?
  printf '%s\t%s\t%s\t%s\n' "$side" "$suffix" "$delay" "$code" >> "$out/status.tsv"
)
for repetition in 1 2 3; do
  run_trial initial "$repetition" 0
  run_trial successor "$repetition" 0
done
run_trial initial controlled 10.25
run_trial successor controlled 10.25
platform_recovery() (
  side=$1
  suffix=$2
  fault=$3
  cd "$out"
  mkdir "maestro-$side-$suffix"
  local trial="$out/maestro-$side-$suffix"
  if [ "$side" = initial ]; then
    source "$VSDX_ROOT/dx-test-env.sh"
  else
    source "$KIT/paired-env.sh"
  fi
  cd "$PLATFORM_DX_WT"
  git rev-parse HEAD 'HEAD^{tree}' > "$trial/platform-revision.txt"
  test -z "$(git status --porcelain --untracked-files=all)"
  { .venv/bin/python --version; .venv/bin/python -m pytest --version; } > "$trial/environment.txt"
  local code=0
  local target=tests/maestro_public/test_recovery.py::test_unknown_cleanup_cannot_be_retired
  local selectors=("$target")
  if [ "$fault" = none ]; then
    selectors=(
      tests/maestro_public/test_runtime.py::test_unknown_cleanup_does_not_claim_stopped_and_can_never_signal_by_pid
      tests/maestro_public/test_recovery.py::test_actual_released_predecessor_retirement_preserves_source_and_allows_distinct_new_run
      "$target"
    )
  fi
  DX_MPX_RECOVERY_TIMING="$trial/timing.jsonl" DX_MPX_RECOVERY_FAULT="$fault" \
    PYTHONPATH="$scratch/cl13-diagnostics" PYTHONDONTWRITEBYTECODE=1 timeout 180 .venv/bin/python -m pytest \
      -p no:cacheprovider -p mpx_recovery_timing -rA -v --tb=short --basetemp="$trial/fixtures" \
      --junitxml="$trial/junit.xml" "${selectors[@]}" > "$trial/pytest.log" 2>&1 || code=$?
  printf '%s\t%s\t%s\t%s\n' "$side" "$suffix" "$fault" "$code" >> "$out/maestro-status.tsv"
)
for repetition in 1 2 3 4; do
  platform_recovery initial "$repetition" none
  platform_recovery successor "$repetition" none
done
for fault in before-launch empty-readiness; do
  platform_recovery initial "$fault" "$fault"
  platform_recovery successor "$fault" "$fault"
done
end=$(date -u +%Y-%m-%dT%H:%M:%SZ)
sleep 11
touch "$out/.stop"
wait "$sampler"
python3 -I "$KIT/gate.py" verdict "$out/host-samples.log" "$start" "$end" "$out/verdict.json"
release
