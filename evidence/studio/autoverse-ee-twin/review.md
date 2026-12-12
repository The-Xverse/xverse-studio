<!-- Saved verbatim from the separate read-only review pass (subagent), 2026-12-12, before any repair. -->
# Review: Studio provider autoverse.ee-twin (separate pass)

**Scope:** uncommitted change on `feat/autoverse-ee-twin` (base `de49bc8e`) in `<worktree>`. This covers the new files `twin_installation.py`, `twin_adapter.py`, `twin_worker.py`, `blueprints/autoverse_twin.py`, `autoverse-twin-contract.json`, the twin contract tests and the user doc. It also covers the changes to `launcher.py`, `examples.py`, the native-runtime schema, `RunControls.tsx`, `check_architecture.py`, the ADR-0033 amendment and `platform-compatibility.json`. I compared them with the classic provider (`installation.py`, `adapter.py`, `worker.py`).

**Method:** static reading only, plus these read-only checks:
- I ran `tests/contract/test_autoverse_twin.py`: **13 passed**.
- I recomputed the two changed compatibility digests. Both match the sources: the schema is `bdfd6de0…`, and studio.reference is `7f27a6b3…`, which changed because of `examples.py`.
- I read the retained live-run artefacts in `…/aeb-twin/evidence/studio/final-182640/`.
- I read the twin installer `ee_twin/twin_ctl.py` and the housing scripts in the Autoverse installation.
- I ran a local AF_UNIX socket probe in the scratchpad.

Nothing was modified or started. I ran no Docker, CARLA or launcher command.

Paths below are relative to `services/studio-api/src/xverse_studio/providers/autoverse/` unless stated otherwise.

---

## Findings

### SR-001 — Retained container output mixes in earlier runs' logs (MAJOR)
**Where:** `twin_worker.py:162-172`, in `cleanup`, which runs `docker logs --tail 4000 <id>`.

**Problem:** The twin containers are pre-created and only ever started and stopped, never re-created. Docker keeps one log stream per container across restarts, so `docker logs --tail N` returns earlier runs' output along with this run's. The worker saves that output as `<role>.container.private.log` in the run directory, as this run's container output.

**Verified on the live artefacts:**
- In `final-182640/check-2-run/vc-hpc.container.private.log`, lines 1–3865 are byte-identical to lines 136–4000 of `check-1-run/vc-hpc.container.private.log`.
- So 3865 of the 4000 "retained" lines (96.6%) come from run 1 or earlier, and only the last 135 lines belong to run 2.
- The same file also contains raw MACsec key lines from older runs, before the X-COM tool's redaction was added. See SR-011.

**Consequence:** The ADR says "Container output is retained with the run". In practice it is mostly attributed to the wrong run, and nothing marks where one run ends and the next begins.

**Fix direction:** Pass `--since <claim["startedAt"]>` (and `--timestamps`). Retain output only for claims with a confirmed `startedAt`.

### SR-002 — Status readiness and live observations can use stale log lines (MINOR)
**Where:**
- `twin_worker.py:51-57`: `docker logs --tail 8`, with no `--since` and no timestamps.
- `twin_worker.py:114-124`: the readiness gate.
- `twin_worker.py:155-160`: the running-phase observation.

**Problem:** This has the same root cause as SR-001, but it is a gate and freshness problem rather than a retention problem.

- **Readiness:** If vc-hpc has printed fewer than about 8 new lines since `docker start`, for example because it is slow or blocked before its first status line, the tail still holds the previous run's final status lines. Those lines show `radar/adas/motion sub … subs state=1 brake=1`, so `ready()` returns true. The vehicle phase then starts on stale data.
  - This did not happen in the two retained checks: the first status read showed run-local counters, `motion_ok=225`/`220`.
  - The window is real, though. It depends only on output volume, not on which process wrote the line.
- **Running:** If vc_hpc hangs while its container keeps running, the same last line is re-emitted every second as a new `observation.available` with a fresh `recordedAt`. The projection then labels it `live` (`connections/projections.py` derives freshness from receipt time). A frozen `brake=…/stage=…` is reported as current.

The `scope: "owned_container_status_line"` label is also inaccurate in the stale case.

**Fix direction:** Use `--since startedAt --timestamps`. Only accept a status line timestamped after the claim's `startedAt`, and include the line's timestamp in the observation.

### SR-003 — Twin journal events are attributed to the classic provider (MAJOR)
**Where:** `worker.py:56`, which `Demo.emit` reuses unchanged via `TwinDemo`.

**Problem:** The source is hard-coded as `{"providerId": "autoverse.demo", "version": "0.1.0"}`.

**Verified:** All 57 events in `final-182640/check-2-run/evidence.jsonl` carry `"source":{"providerId":"autoverse.demo",…}`, while `run.providerId` is `autoverse.ee-twin`.

**Consequence:**
- The journal is hash-chained and immutable, so the misattribution is permanent in every twin run recorded so far.
- `connections/projections.py:172` displays `last_source.providerId`, so observed flows show the classic provider as their source.
- This contradicts the ADR's claim that the twin is "a second installed provider … with its own … worker" with separate identity.

**Fix direction:** Derive the source from the class or the snapshot's provider identity, for example a `PROVIDER_ID` class attribute that `TwinDemo` overrides. Record that already-recorded runs carry the wrong attribution.

### SR-004 — The stale-socket check treats a live but busy listener as stale and deletes it (MINOR)
**Where:** `twin_installation.py:105-113` (`plant_socket_free`) and `twin_worker.py:82-85` (`plant.unlink()`).

**Problem:** Any `OSError` from `connect()` is classified as `"stale"`, and the worker then unlinks the path. ECONNREFUSED is the only error that actually means "no listener".

**Verified locally:** With `settimeout(0.5)`, connecting to an AF_UNIX listener whose backlog is full raises `BlockingIOError` (EAGAIN, errno 11). That is classified as stale.

**Failure scenario:** A router that the operator started with `twin_ctl.py start` and a manual zenohd is under connect load. Studio unlinks its live socket, which orphans that router's clients. Studio then binds its own router to the same path. The other process's resource has been removed without ownership.

Other cases:
- EACCES is also classified as stale.
- If `zenoh.sock` is a directory, `unlink()` raises `IsADirectoryError` and the run fails with the non-specific `AUTOVERSE_WORKER_FAILED_IsADirectoryError`.

**Fix direction:** Treat only `ConnectionRefusedError` (and possibly ENOENT) as stale. Treat everything else as busy or unknown. Use `lstat` and require `S_ISSOCK` before unlinking.

### SR-005 — The enrollment privilege guard and the ADR's "every host file they mount" claim are narrower than stated (MINOR)
**Where:** `twin_installation.py:79-83` and lines 51-58; ADR-0033 amendment, first bullet.

**Privilege guard:** Only `HostConfig.Privileged` and a label are checked. The label is not an authenticity check, because anyone who creates a container can set it. A container with `--cap-add ALL`, `--pid host`, `--network host`, `-v /:/host` or `-v /var/run/docker.sock:…` would pass. The real twin containers (`ee_twin/twin_ctl.py:40-79`) use:
- `--cap-add NET_ADMIN` and `--device /dev/net/tun`;
- `seccomp=unconfined` on adas-hpc;
- a shared PID namespace with the hub;
- a read-write host bind of `/tmp/aebtwin-physics`. The containers run as root and the directory is created 0755, so a compromised container could place root-owned files there that other local users can reach.

None of this is checked or disclosed. The guard is stricter than the classic provider, which has none, but weaker than the ADR wording suggests.

**Mount pinning:** The containers mount the whole `ee_twin/` tree and the whole `cc_s-core/` tree read-only, plus the named volume `eclipse-s-core-bazel-cache`. Enrollment pins a curated list:
- `TWIN_FILES`;
- `.sh`/`.py` files under `housing`, `common` and `models`;
- five S-CORE host files;
- five files inside the volume.

For the current housing scripts the list covers what is executed; I checked the `/twin/...` references in `housing/*.sh`. But the list is not derived from `Mounts`, and other content in the volume, such as shared libraries in runfiles, is unpinned. A future housing change that reads a new file would run unpinned without any error.

**Fix direction:**
- Allowlist the `HostConfig` fields: `CapAdd` within {NET_ADMIN}, `PidMode` either empty or the enrolled hub, `NetworkMode` = none, the bind sources and modes, `SecurityOpt` and `Devices`.
- Reword the ADR to say "pins the files the twin's entrypoints execute or read".

### SR-006 — Log capture runs before stopping and delays stop by up to about 140 s (MINOR)
**Where:** `twin_worker.py:162-172`, which then calls `super().cleanup()`.

**Problem:** Seven sequential `docker logs` calls, each with a 20 s timeout, run before any process or container is stopped.

**Consequences:**
- After a Stop, the router, vehicle, VCU and containers keep running, and an external driver can keep driving the vehicle, until the capture finishes.
- Combined with the inherited per-process waits (8+3 s) and `docker stop --time 10` per container, the worst-case cleanup exceeds the launcher's 45 s shutdown wait (`runs/service.py`, `shutdown`). The worker survives in its own session, but the launcher exits before cleanup is confirmed.
- Shutdown output such as `node-down` is never captured.

**Fix direction:** `docker logs` works on stopped containers. Capture the logs after the container-stop loop, with `--since` (see SR-001), and before the lock is released. This needs a hook in `Demo.cleanup` before `self.lock.close()`.

### SR-007 — Data from container output or a slow daemon can crash the worker with non-specific codes (MINOR)
**Where:** `twin_worker.py:40` and `twin_worker.py:53`.

**Problem:**
- The pattern `[-0-9.]+` accepts `-`, `.` or `1.2.3`, and `float()` then raises `ValueError`. The error escapes `run()`, and the run fails with `AUTOVERSE_WORKER_FAILED_ValueError` (verified: `float('-')` raises).
- `subprocess.run(..., timeout=10)` raises `TimeoutExpired`, which is likewise not caught in `vc_status`. A transient daemon stall fails the run with `AUTOVERSE_WORKER_FAILED_TimeoutExpired`.

In both cases, observation data from container output decides whether the run fails. No command comes from the output, so there is no security impact; this is a robustness and error-code issue.

**Fix direction:** Use stricter numeric patterns, and have `vc_status` return `None` on parse or timeout failure, keeping the readiness deadline as the authority.

### SR-008 — Readiness and vehicle waits ignore exits of owned processes (MINOR)
**Where:** the `twin_worker.py:114-122` loop (and `129-133`).

**Problem:** During `ecu-service-discovery` the loop checks only the containers' `Running` state. If `router`, `carla` or `vcu` exits, the worker waits the full 150 s, or 120 s in the telemetry wait, and then reports `AUTOVERSE_TWIN_SERVICES_NOT_READY` or `AUTOVERSE_VEHICLE_TELEMETRY_UNAVAILABLE` instead of `AUTOVERSE_COMPONENT_EXITED_<role>`.

The loop also does not compare `StartedAt` with the claim, unlike the running loop at line 146 onward.

The classic worker has the same gap in its telemetry wait, but the twin adds a new 150 s wait.

### SR-009 — Cancelling during `docker start` can leave a twin container running with cleanup "unknown" (MINOR, inherited)
**Where:** `worker.py:184-198` (`start_container` calls `execute`, which calls `tick(cancellable=True)`) and `worker.py:363` (cleanup refuses claims with `startedAt is None`).

**Failure scenario:**
1. A Stop arrives while `docker start aebtwin-…` is in flight.
2. `Cancelled` is raised, and cleanup sends SIGTERM to the docker CLI. The daemon still completes the start.
3. The claim has `startedAt=None`, so cleanup raises `AUTOVERSE_CONTAINER_OWNERSHIP_UNKNOWN` (caught as a `ValueError`) and never stops the container.
4. The next preflight is blocked with `AUTOVERSE_CONTAINER_BUSY` until someone stops it by hand.

The same rule also reports `cleanup: unknown` when a `docker start` simply failed, even though nothing is running.

This pattern exists in the classic provider. The twin raises the exposure from two or three starts to seven, and the HostConfig of the PID-sharing ECUs makes failed starts more likely if the hub misbehaves.

**Fix direction:** Make the `docker start` execute non-cancellable. After a start, re-inspect and adopt any container whose `StartedAt` is later than the recorded intent.

### SR-010 — The implementation-identity boundaries are coupled and incomplete (ADVISORY)
**Where:** `adapter.py:55` and `twin_adapter.py:14-15`.

- The classic descriptor hashes `glob("*.py")` in the package, which now includes `twin_*.py`. Any edit to the twin changes the classic provider's `implementationDigest`, so existing classic snapshots fail with `AUTOVERSE_PROVIDER_IDENTITY_CHANGED`. This change already altered the classic digest without recording it.
- The twin's `IMPLEMENTATION_FILES` omits `adapter.py`, which `worker.py` imports at module load, as well as `working_state.py`, `input.py` and the twin blueprint and contract. Blueprint drift is still caught through the `configuration` comparison, so the practical impact is low.

**Fix direction:** Use an explicit file list for the classic provider too.

### SR-011 — Retained private logs contain MACsec key material (ADVISORY)
**Where:** the output of `twin_worker.py:166`.

**Verified:**
- `vc-hpc.container.private.log` has 6 raw `ip macsec add … key <id> <key>` lines, followed by 24 redacted ones.
- `chassis-zone.container.private.log` has 2 raw lines, followed by 24 redacted ones.

The raw lines come from older runs (SR-001). The keys are documented demonstration material and the files are `*.private.log`; `export_run` packages only the snapshot, run, report and journal. Fixing SR-001 with `--since` removes the raw lines. Bounded redaction at capture time would be a cheap extra safeguard.

### SR-012 — Test coverage does not reach the lifecycle (MINOR)
`tests/contract/test_autoverse_twin.py` covers the blueprint, admission edits, contract admission, the no-machine-paths check, the status regex and `ready`, `plant_socket_free` (absent, busy, stale, missing directory) and four enrollment guard faults.

**Untested:**
- `TwinDemo.run` start order and failure paths.
- `TwinDemo.cleanup`: log retention before `super()`, and cleanup on each failure path. The classic provider has `test_autoverse_cleanup.py`; the twin has no equivalent.
- The worker's stale-socket unlink, and the error branches in SR-004.
- Sharing the lock with the classic provider.
- The readiness timeout and the container-exited branch.
- `verify()`, the provider `descriptor()`, `readiness()` and `run_metadata()`.
- The `plant_socket_free` uid and symlink branches.
- Launcher wiring with both `--autoverse-root` and `--autoverse-ee-twin-root`.
- The rejection of input requests for `external-driver` runs (`runs/service.py:861`).
- The web rendering of the `external-driver` surface.
- `vc_status` on stale or malformed input (SR-002, SR-007).

**Already known:** `test_prepared_examples_onboard_ready_with_exact_bytes[autoverse-ee-twin]` fails, as the classic case does, on the `owned_reference`/`fixture` assertion (recorded in `evidence/studio/autoverse-ee-twin/worktree-rerun-of-failures.txt`). The new example inherits a known failing assertion rather than one adjusted for external demos.

### SR-013 — Blocking Docker calls in the main loop delay stop handling (ADVISORY)
**Where:** `twin_worker.py:114-122` and `142-160`.

**Problem:** Each pass makes up to seven `inspect` calls (15 s timeout each) and one `docker logs` call (10 s). While a call blocks, `tick()` does not run: `command.json` (Stop) is not read and the driver bridge's stdout is not drained, so a full 64 KiB pipe would block the bridge. Under a slow daemon, Stop latency grows to tens of seconds.

**Fix direction:** Use shorter timeouts, or interleave `tick()` between the per-container calls.

### SR-014 — The user doc omits recovery of the plant socket directory (ADVISORY)
**Where:** `docs/user/autoverse-ee-twin.md`.

**Problem:** `/tmp/aebtwin-physics` disappears on reboot or `/tmp` cleanup. Preflight then blocks with `AUTOVERSE_TWIN_PLANT_SOCKET_DIR_UNAVAILABLE`, and the remediation text is generic. The fix, rerunning `ee_twin/twin_ctl.py create` (which recreates the directory), is not documented. Blocking is the correct behaviour: it prevents Docker from creating the bind source as root.

---

## No-finding areas (checked)

- **No commands from imported data:** every argv is built from the enrollment receipt and module constants. Container output feeds only regex-typed data, and XDL, metadata and logs cannot select a command or path. The `--ee-twin`/`--observe-only` flags are constants.
- **Input surface:** the bridge in `--observe-only` mode declares no publishers (`zenoh_bridge.py:67`). `Demo.tick` writes input only for `studio-browser`. `runs/service.py:861` refuses input requests unless the surface is `normalized-driver`.
- **Concurrency:** `active_count` is global (`runs/service.py:114`), and start re-runs readiness. The twin takes the same `/tmp` lock as the classic provider, keyed on the resolved root with `O_NOFOLLOW`. The ADR's shared-lock claim holds when both flags name the same Autoverse root, which is how the doc and installer lay it out.
- **Admission:** the exact-source mapping matches the classic provider (only the duration varies; the surface is pinned). The provider identity, plan and semantic digests are rechecked in the worker.
- **Container stop order:** cleanup stops the containers in reverse start order, so the PID-namespace hub stops last.
- **Committed examples, blueprint, contract and evidence:** no machine-specific paths or credentials. The test enforces this for the blueprint and contract, and I grepped the evidence directory.
- **Schema and compatibility digests:** recomputed; they match the sources.
- **`RunControls.tsx`:** renders backend-provided `instructions` as React text (escaped). The branch is on a generic surface kind, not an industry dispatch.
- **`check_architecture.py`:** adding `autoverse_twin.py` to `DATA_MODULES` is consistent with the classic blueprint.
- **Launcher:** both providers can be enrolled together, and enrollment errors map to `parser.error` the same way as the classic provider.

---

## Severity summary

| ID | Severity | Topic |
|---|---|---|
| SR-001 | MAJOR | Retained container logs include earlier runs (verified on live artefacts) |
| SR-002 | MINOR | Stale status lines can satisfy readiness and appear "live" |
| SR-003 | MAJOR | Journal source hard-coded to `autoverse.demo` (verified, 57/57 events) |
| SR-004 | MINOR | Any connect error classified as stale; a live socket can be unlinked |
| SR-005 | MINOR | Privilege and mount pinning narrower than the ADR states |
| SR-006 | MINOR | Log capture before stop delays cleanup; misses shutdown output |
| SR-007 | MINOR | Parse or timeout in `vc_status` fails the run with a generic code |
| SR-008 | MINOR | Readiness waits ignore owned process exits |
| SR-009 | MINOR (inherited) | Cancel during `docker start` leaks the container; cleanup "unknown" |
| SR-010 | ADVISORY | Classic and twin implementation digests coupled and incomplete |
| SR-011 | ADVISORY | Raw MACsec keys from older runs in private logs |
| SR-012 | MINOR | No lifecycle or cleanup tests for the twin worker |
| SR-013 | ADVISORY | Blocking Docker calls delay Stop and bridge draining |
| SR-014 | ADVISORY | Doc omits plant-socket directory recovery |

No BLOCKER found. SR-001 and SR-003 affect evidence integrity and should be fixed before any twin run is cited as evidence.
