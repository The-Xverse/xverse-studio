# Repairs for the separate review of provider `autoverse.ee-twin`

- **Input:** `review.md` (SR-001..SR-014), saved verbatim before any repair.
- **Dispositions:** each one is the implementer's decision under the author's standing delegation. None of them is an acceptance.
- **Pre-repair copies:** `worker.py`, `adapter.py`, `twin_worker.py`, `twin_installation.py`, `twin_adapter.py` and the test file were kept outside the repository and used for the check in `review-regression-without-repair.txt`.
- **Regression check:** run against those pre-repair copies, each of the 11 new test cases fails and the 13 original cases pass.

| ID | Disposition | Change |
|---|---|---|
| SR-001 | Repaired | Container output is read with `docker logs --timestamps --since <recorded StartedAt>`, so only the run's own output is retained. Claims with no recorded start are skipped. |
| SR-002 | Repaired | Readiness and observations read only lines printed since the container's recorded start. Each observation carries the line's own time (`statusLineTime`). An unchanged line is not re-emitted, so a frozen ECU no longer looks live. |
| SR-003 | Repaired | `Demo.SOURCE` class attribute; `TwinDemo.SOURCE = autoverse.ee-twin`. The classic journal output is unchanged. **Runs recorded before this repair** (`final-182428`, `final-182640`) permanently carry `source.providerId = autoverse.demo`; their run records still name `autoverse.ee-twin`. |
| SR-004 | Repaired | `lstat` must show an owned socket inode, and only `ConnectionRefusedError` counts as stale. EAGAIN, EACCES and non-socket paths report `PLANT_SOCKET_BUSY` and are never removed. |
| SR-005 | Repaired | Enrollment allowlists the host configuration: not privileged; `NetworkMode none`; only `NET_ADMIN`; the hub's PID namespace; `/dev/net/tun`; read-only binds of the twin and S-CORE trees and a writable bind of the plant socket directory only; `seccomp=unconfined` only for the ADAS/AD HPC; Docker-managed volumes. The label is no longer trusted alone. The ADR amendment now says enrollment pins "the files the twin's entrypoints execute or read", not every mounted file. All seven real containers pass the allowlist, and widened configurations are refused (tests). |
| SR-006 | Repaired | Output is retained through a new `Demo.retain_outputs()` hook. The hook runs after every owned process and container is stopped and before the lock is released; it is a no-op in the classic provider. Stop is therefore no longer delayed by log capture, and shutdown output is included. |
| SR-007 | Repaired | Strict numeric pattern. A parse or Docker timeout yields "no status"; the readiness deadline stays the authority. |
| SR-008 | Repaired | The readiness wait checks the owned router, CARLA and VCU, and each container's `StartedAt`. The telemetry wait checks every owned process. |
| SR-009 | Repaired in the twin | The twin's `docker start` is not cancellable, so a Stop during a start always leaves a recorded start time that cleanup can use. The same inherited gap in the classic provider is **not** changed (outside this change's scope) and is recommended for the classic provider's owner. |
| SR-010 | Repaired | The classic digest excludes `twin_*.py`. The twin digest adds `adapter.py`, `input.py`, `working_state.py` and the twin blueprint and contract. |
| SR-011 | Repaired | Retained output is limited to this run (SR-001). A bounded redaction of `key <id> <hex>` is added as a safeguard. |
| SR-012 | Partly repaired | New tests cover SR-001/002/003/004/005/007/010/011. Not added: a lifecycle test of `TwinDemo.run` with fake processes and containers. The lifecycle is exercised by the live Studio checks repeated after this repair (`live-checks.json`). Also not added: launcher wiring with both roots, and web rendering of `external-driver`. |
| SR-013 | Partly repaired | `tick()` runs between per-container Docker calls in the readiness and running loops, and the status read timeout is 5 s. The shared `inspect` timeout (15 s, classic `installation.py`) is unchanged. |
| SR-014 | Repaired | The user guide documents recreating `/tmp/aebtwin-physics` with `ee_twin/twin_ctl.py create`, and declares the containers' capabilities. |

**Affected verification:**
- twin contract tests: 24 passed;
- all Autoverse provider tests: 93 passed;
- architecture check: passed;
- full backend suite and two Studio live checks: repeated on a newly staged preview of the repaired source (see `verification.json`).
