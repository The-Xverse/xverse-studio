#!/usr/bin/env bash
# Non-counted same-source fixture comparisons after the full paired run.
set -euo pipefail
root=$1
scratch="$root/scratch/dx-t011-paired-main"
out="$scratch/owner-diagnostics"
KIT="$scratch/kit"
export VSDX_ROOT="$root"
source "$KIT/paired-env.sh"
mkdir "$out"
export DX_OWN_WORKTREES=studio-main-dx,studio-dx,platform-dx-main-verify,platform-dx
export DX_RUN_PID=$$
export DX_RUN_START
DX_RUN_START=$(date +%s)
export DX_RUN_TAG=dx-t011-paired-main-diagnostics
export DX_RESERVATION_PATH="$root/HOST-RESERVED"
export DX_ABORT_RECORD="$out/abort.txt"
export DX_OWN_RESERVATION="DX-T011 non-counted fixture diagnostics, $(date -u +%Y-%m-%dT%H:%M:%SZ)"
source "$KIT/reservation.sh"
python3 -I "$KIT/gate.py" wait "$out/gate.log" owner-diagnostics 1800
reserve
arm_release
sha256sum "$0" "$KIT/gate.py" "$KIT/hostcheck.py" > "$out/inputs.sha256"
python3 -I "$KIT/hostcheck.py" sample "$out" "$out/.stop" > "$out/host-samples.log" &
sampler=$!
start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
target=tests/contract/test_platform_owner.py::test_two_normal_stop_runs_keep_same_core_with_owned_children_only
selector=(tests/contract/test_platform_owner.py::test_original_service_survives_two_distinct_input_runs_and_retires_only_released_contexts
          tests/contract/test_platform_owner.py::test_uncertain_cleanup_retains_original_context_and_blocks_owner_close
          tests/contract/test_platform_owner.py::test_routing_never_invents_original_run_context
          tests/contract/test_platform_owner.py::test_http_backend_task_liveness_requires_original_handle_and_stop_reuses_service
          "$target")
for repetition in 1 2 3; do
  for side in assembled accepted; do
    worktree="$root/worktrees/studio-main-dx"
    if test "$side" = accepted; then worktree="$root/worktrees/studio-dx"; fi
    trial="$out/$side-$repetition"
    mkdir "$trial"
    git -C "$worktree" rev-parse HEAD 'HEAD^{tree}' > "$trial/identity.txt"
    test -z "$(git -C "$worktree" status --porcelain --untracked-files=all)"
    status=0
    (cd "$worktree" && PYTHONDONTWRITEBYTECODE=1 timeout 180 .venv/bin/python -m pytest \
      -p no:cacheprovider -rA -v --tb=short --basetemp="$trial/fixtures" \
      --junitxml="$trial/junit.xml" "${selector[@]}") > "$trial/pytest.log" 2>&1 || status=$?
    if test "$status" != 0 && test -d "$trial/fixtures/test_two_normal_stop_runs_keep0"; then
      if ! python3 -I "$scratch/capture-owner-fixture.py" "$trial/fixtures/test_two_normal_stop_runs_keep0" \
        > "$trial/terminal-fixture.pending" 2> "$trial/terminal-fixture.stderr"; then
        printf '%s\n' 'Terminal fixture capture was incomplete.' > "$trial/terminal-fixture.status"
      else
        mv "$trial/terminal-fixture.pending" "$trial/terminal-fixture.json"
      fi
    fi
    printf '%s\t%s\t%s\n' "$side" "$repetition" "$status" >> "$out/status.tsv"
  done
done
platform_selection=(
  tests/maestro_public/test_runtime.py::test_read_is_inert_and_runtime_observation_detects_actual_exit
  tests/maestro_public/test_runtime.py::test_permit_expiry_triggers_owned_cleanup_without_a_browser
  tests/maestro_public/test_runtime.py::test_stop_during_launch_never_advances_to_running_or_replays
)
for repetition in 1 2 3; do
  for side in assembled accepted; do
    worktree="$root/worktrees/platform-dx-main-verify"
    if test "$side" = accepted; then worktree="$root/worktrees/platform-dx"; fi
    trial="$out/platform-$side-$repetition"
    mkdir "$trial"
    git -C "$worktree" rev-parse HEAD 'HEAD^{tree}' > "$trial/identity.txt"
    test -z "$(git -C "$worktree" status --porcelain --untracked-files=all)"
    status=0
    (cd "$worktree" && PYTHONDONTWRITEBYTECODE=1 timeout 180 .venv/bin/python -m pytest \
      -p no:cacheprovider -rA -v --tb=short --basetemp="$trial/fixtures" \
      --junitxml="$trial/junit.xml" "${platform_selection[@]}") > "$trial/pytest.log" 2>&1 || status=$?
    printf '%s\t%s\t%s\n' "$side" "$repetition" "$status" >> "$out/platform-status.tsv"
  done
done
end=$(date -u +%Y-%m-%dT%H:%M:%SZ)
sleep 11
touch "$out/.stop"
wait "$sampler"
python3 -I "$KIT/gate.py" verdict "$out/host-samples.log" "$start" "$end" "$out/verdict.json"
release
