#!/usr/bin/env bash
set -euo pipefail
export VSDX_ROOT
VSDX_ROOT=$(realpath -- "$1")
stage=$2
scratch="$VSDX_ROOT/scratch/dx-t011-paired-r3"
KIT="$scratch/kit"
source "$KIT/paired-env.sh"
out="$scratch/focused-e38/$stage"
mkdir "$out"
export DX_OWN_WORKTREES=studio-main-dx,platform-dx-main-verify
export DX_RUN_PID=$$
export DX_RUN_START
DX_RUN_START=$(date +%s)
export DX_RUN_TAG=dx-t011-e38-focused-verification
export DX_RESERVATION_PATH="$VSDX_ROOT/HOST-RESERVED"
export DX_ABORT_RECORD="$out/abort.txt"
export DX_OWN_RESERVATION="DX-T011 non-counted E-38 $stage, $(date -u +%Y-%m-%dT%H:%M:%SZ)"
source "$KIT/reservation.sh"
python3 -I "$KIT/gate.py" wait "$out/gate.log" e38-focused 900
reserve
arm_release
sha256sum "$0" "$KIT/gate.py" "$KIT/hostcheck.py" "$scratch/focused-followup/slow_fixture_publish.py" > "$out/inputs.sha256"
python3 -I "$KIT/hostcheck.py" sample "$out" "$out/.stop" > "$out/host-samples.log" &
sampler=$!
start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
git -C "$STUDIO_DX_WT" rev-parse HEAD 'HEAD^{tree}' > "$out/studio-revision.txt"
git -C "$PLATFORM_DX_WT" rev-parse HEAD 'HEAD^{tree}' > "$out/platform-revision.txt"
test -z "$(git -C "$STUDIO_DX_WT" status --porcelain --untracked-files=all)"
test -z "$(git -C "$PLATFORM_DX_WT" status --porcelain --untracked-files=all)"
export PYTHONDONTWRITEBYTECODE=1
selected=(tests/contract/test_dx_cli.py::test_cl36_pending_unknown_current_owner_is_kept_until_adoption)
if [ "$stage" = green ]; then
  for name in \
    test_cl06_dropped_start_response_then_debug_adopts \
    test_cl13_pending_run_ended_by_attach_timeout_is_terminal_then_fresh \
    test_cl14_pending_active_run_with_old_firmware_is_stopped \
    test_cl15_pending_start_never_reached_studio_replay_refused_then_fresh \
    test_cl16_handle_naming_a_terminal_run_is_replaced \
    test_cl21_pending_allow_session_is_not_adopted_by_a_refuse_request \
    test_cl25_handle_of_another_generation_still_reconciling_is_stale \
    test_cl30_start_answered_502_after_creation_then_debug_adopts; do
    selected+=("tests/contract/test_dx_cli.py::$name")
  done
fi
status=0
(cd "$STUDIO_DX_WT"
  .venv/bin/python --version > "$out/studio-tools.txt"
  timeout 480 .venv/bin/python -m pytest -p no:cacheprovider -rA -v --tb=short \
    --basetemp="$out/studio-fixtures" --junitxml="$out/studio-junit.xml" "${selected[@]}"
) > "$out/studio.log" 2>&1 || status=$?
printf '%s\n' "$status" > "$out/studio.exit"
if [ "$stage" = red ]; then
  status=0
  (cd "$PLATFORM_DX_WT"
    .venv/bin/python --version > "$out/platform-tools.txt"
    DX_SLOW_PUBLISH_WITNESS="$out/slow-publish.json" DX_MPX_RECOVERY_TIMING="$out/platform-timing.jsonl" \
      PYTHONPATH="$scratch/focused-followup" timeout 180 .venv/bin/python -m pytest \
      -p no:cacheprovider -p mpx_recovery_timing -p slow_fixture_publish -rA -v --tb=short \
      --basetemp="$out/platform-fixtures" --junitxml="$out/platform-junit.xml" \
      tests/maestro_public/test_recovery.py::test_unknown_cleanup_cannot_be_retired
  ) > "$out/platform.log" 2>&1 || status=$?
  printf '%s\n' "$status" > "$out/platform.exit"
else
  status=0
  (cd "$PLATFORM_DX_WT"
    native="$PLATFORM_DX_WT/build/dx-t011-e38-focused-native"
    env XVERSE_XCOM_TOOLCHAIN="$VSDX_ROOT/toolchains/xcom-prefix-7e6" \
      XVERSE_XCOM_PACKAGE_MANIFEST="$VSDX_ROOT/toolchains/xcom-packages-7e6/package-manifest.json" \
      XVERSE_XCOM_T025_TEST_TOOLCHAIN=/ cmake -S . -B "$native" -G Ninja -DBUILD_TESTING=ON \
      > "$out/platform-native-configure.log" 2>&1
    cmake --build "$native" --target xverse_maestro_public_native_exchange \
      > "$out/platform-native-build.log" 2>&1
    XVERSE_MPX_NATIVE_EXCHANGE="$native/tests/maestro_public/native/xverse_maestro_public_native_exchange" \
      timeout 480 .venv/bin/python -m pytest -p no:cacheprovider -rA -v --tb=short \
      --basetemp="$out/platform-fixtures" --junitxml="$out/platform-junit.xml" \
      tests/maestro_public/test_runtime.py tests/maestro_public/test_recovery.py
  ) > "$out/platform.log" 2>&1 || status=$?
  printf '%s\n' "$status" > "$out/platform.exit"
fi
end=$(date -u +%Y-%m-%dT%H:%M:%SZ)
sleep 11
touch "$out/.stop"
wait "$sampler"
python3 -I "$KIT/gate.py" verdict "$out/host-samples.log" "$start" "$end" "$out/verdict.json"
release
