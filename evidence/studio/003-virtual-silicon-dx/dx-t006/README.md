# DX-T006 evidence — runtime: owner, per-launch roots, session, sandbox, templates, evidence writer

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T006 (Studio allocation
`specs/003-virtual-silicon-dx/`). Status: **implemented; pending independent review** (Astra/high per the task).
Exploratory verification of the exact candidate below with real Renode 1.17.0 + Verilator model sessions inside
the owned bwrap sandbox and real GDB 15.2; it is not acceptance (all DX-AC remain NOT_RUN until DX-T009).

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `62fbc180445afc05187108d4d5e1d8fec4edcbf5` |
| DX-T006 commits | `c163c933` runtime modules; `b73be711` evidence writer, offline modes, wiring; `1f61197f` tests; `62fbc180` attach-race repair |
| Builds on | DX-T004 successor r2 `3b3dcbac` (records `f3ee0978`) |
| Platform DX worktree HEAD at the run | `691ee6f0b` (errata E-9..E-13, allowlist amendment `tests/dx_native.py`) |
| Platform 024 worktree HEAD (bundles) | `4698ddbd7` |
| HDK (`DX_HDK`) | reviewed DX-T003 r3 HDK, manifest `sha256:08262d0a…8eb6` |
| Run window (UTC) | 2026-11-29T01:21:43Z – 01:55:28Z; tree clean before and after; surviving launchers: 0 |

## What was implemented

- `DEV/owner.py`: `DevOwner` (one `PublicExecutionService` per launch over `<RR>/service`, `max_runtime_seconds`
  3600, cleanup 5 s, no recovery bindings), `DevClaimLedger` (`xverse.rtl-dev-owner-claims/1.0`, ≤ 128, refusal
  before the SDK with the restart remedy), `DevRuntimeRouter`, fence latching (unresolved claim, lost backend task,
  failed socket witness), `close()` cancelling an active session (`user-cancel`) and waiting for its cleanup.
- `DEV/session.py`: `DevRun` (nine phases: staging with re-hash, platform pin check, template rendering, closed
  A-001 child environment, socket directory, generated-script freeze `xverse.rtl-dev-generated-scripts/1.0`,
  `FixedProcessInstallation` of the outer bwrap with seven pins, marker validation, cleanup with cooperative stop,
  public `OwnedChild.stop`, socket witness), `DevStudioReport`, `DevRunDriver` (supervisor, owner triggers of
  §7.1, settlement), `classify_dev` (§7.2), `dev_code` (§10.5), `LiveSessionState`.
- `DEV/sandbox.py`: exact argv of §4, socket base status, socket directory create/reclaim/busy/unsafe, readiness
  check, 20 ms socket witness, removal.
- `DEV/session_templates.py`: `DEV_DEBUG_RESC`, `DEV_RUN_RESC`, `DEV_SESSION_DEBUG_PY` (in-process Unix-socket
  forwarder, single writer, `attach.json`, stop wait, watchdog, bounded `session.log`), `DEV_SESSION_RUN_PY`,
  `RSP_FILTER_SOURCE` (common Python 2.7/3.13 subset).
- `DEV/qualification.py`: `PAUSE_QUALIFICATION`, all four modes `unqualified` (DX-T009 edits it).
- `DEV/evidence.py`: `DevEvidenceWriter` (public Argus writer, `io.xverse.dx.session` 1.0: `initialized`,
  `attach-observed` ≤ 64, `stop-observed`, `run-finalized`), `build_provenance` (`xverse.dx-provenance/1.0`),
  integrity read through `EvidenceStore.read_run` with every artifact re-hashed.
- `DEV/roots.py`: `inventory`, `prune_plan`, `prune` (rename + no-follow removal, `pruned-roots.json`, leftover
  cleanup), `settle_plan`, `settle` (one Studio `Store` transaction).
- `DEV/adapter.py`: owner wiring, readiness ownership/capacity/socket-path rule, dispatch refusals recorded.
- `SDX/launcher.py`: `--dx-prune-runtime-roots plan|apply` and `--dx-settle-dead-dev-runs plan|apply` (Studio's
  `prepare_root`/`own_root`; `DX_ROOT_IN_USE` exit 4; stale fingerprint exit 3), option rules of §7.2 (LA-11);
  `dx_close` closes the dev owner and then releases the runtime root (built on the X4-02 fix of DX-T004 r2).

## Commands
`commands.sh` (sanitized run script): `uv lock --check --offline` (exit 0), then one pytest session over every
DX-T006 test file plus every DX-T004 file (shared files changed; DP-03/FR-04 updated), `DX_LC16_SECONDS=600`,
`PYTHONDONTWRITEBYTECODE=1`, `--junitxml`. Afterwards a process scan found no surviving launcher.

## Results (exit 0; 317 passed, 0 failed, 0 skipped) — `results.json`, `junit.xml`

| Group (DX-T006 cases) | Cases (test functions incl. parameters) | Passed | Native |
| --- | --- | --- | --- |
| OW-01…OW-04 (+1 regression: attach-marker replacement race) | 25 | 25 | no (in-process binding, HTTP) |
| RR-01…RR-13 | 13 | 13 | RR-01, RR-08 real sessions; offline modes as launcher subprocesses |
| TT-1…TT-7 (+ renderer check) | 8 | 8 | no |
| MM-06…MM-09 (+ oversized packet) | 32 | 32 | no (CPython) |
| MM-01…MM-05 (MM-01…03 one session), MM-10 | 5 | 5 | yes (MM-10 inside Renode IronPython 2.7.12) |
| NS-01…NS-24 | 24 | 24 | yes |
| IS-01…IS-13 | 13 | 13 | yes |
| PA-01…PA-09 (PA-02/03 one session) | 8 | 8 | yes |
| EV-01…EV-06 | 6 | 6 | yes |
| XS-01…XS-07 | 7 | 7 | yes (formal + dev) |
| FP-03 | 1 | 1 | yes (both formal cases on a fresh root under the DX launcher) |
| FR-07 | 1 | 1 | yes |
| LA-11 | 11 | 11 | no |
| **DX-T006 subtotal** | **154** | **154** | |
| DX-T004 set re-run on this candidate (LA 29, BD 4, CN 11, SC 12, SCH 6, RC 1, LC 28 incl. LC-16 600 s, PH 24, E 24, FR 10, DP 11, FP-01/02/04 3) | 163 | 163 | FP-01 formal selection: 274 passed, 0 skipped |
| **Total** | **317** | **317** | |

Native sessions: every NS, IS, PA, MM-01…05/10, EV, RR-01/08, XS, FP-03, FR-07, DP-03 and FR-04 case drives real
`xverse-studio-dx` launcher subprocesses that run real Renode 1.17.0 + Verilator-model sessions in the owned
`bwrap → bwrap → renode` sandbox (≈ 120 sandboxed sessions in this run), with real `arm-none-eabi-gdb` 15.2 over
the published 0600 Unix socket.

History: a first full run on `1f61197f` was aborted after 218 passed when PA-08 (400 single steps) ended
`DX_ATTACH_INVALID` (a read racing an atomic `attach.json` re-publication); repaired in `62fbc180` (regression
case added) and the whole set re-run on the clean commit above.

## Decisions (autonomous, per the user's instruction)
1. The session scripts publish markers by `File.WriteAllText(tmp)` + `File.Move(tmp, name, overwrite)` (atomic
   rename on Linux); `attach.json` is re-published on every counter change with a strictly increasing
   `sequence`. The owner tolerates a read that races a replacement (≤ 20 consecutive polls) and otherwise
   fails closed (`DX_ATTACH_INVALID`, reason retained).
2. The forwarder writes the client socket only while holding one re-entrant .NET monitor (`_MonitorLock`) that
   is also the lock passed to `RSP_FILTER_SOURCE`; decisions and writes are therefore one critical section.
3. Bytes outside packets other than `+`, `-` and `0x03` are dropped (deny by default). A client packet clears a
   pending injected reply and the ack-swallow counter.
4. The debug script binds and listens on the socket in the include thread, then starts the accept thread, then
   publishes `ready.json`, so readiness implies a listening 0600 socket; `cpu-ready` additionally requires
   `S_ISSOCK`/owner/0600/0700.
5. The run's staging directory must lie outside `/tmp` and outside the socket base (both are fresh tmpfs mounts
   inside the sandbox); otherwise `RTL_DEV_SANDBOX_UNAVAILABLE` (`STAGING_HIDDEN_BY_SANDBOX`) at `cpu-prepare`.
6. A session that never became ready still gets a finalized dev source (no `initialized` event, `stop-observed`,
   provenance, `run-finalized` with the cleanup), so its projection reports provider-truth cleanup instead of
   the record mapping `complete → not-acquired`.
7. Startup refusals carry `DX_STARTUP_REFUSED` plus the `RTL_DEV_*` code in `reasonCodes` (the schema admits
   `RTL_DEV_*`); the Studio run record's `reason` is the `RTL_DEV_*` code.
8. The cooperative stop is not a failure when it needs the public SIGTERM (NS-13): the dev lane reports cleanup
   `released` and records `signalledByPublicStop` (the formal lane's "escalation = cleanup failed" rule is
   specific to its completed oracle runs).
9. `dx_close` closes the dev owner (cancel `user-cancel`, wait ≤ 10 s for the backend task) and only then releases
   the runtime-root lock; the root lock is kept if a session could still be alive.
10. Prune/settle output: one JSON object on stdout (schemas `pruneResult`/`settleResult`); refusals as
    `CODE: message` on stderr with the documented exit codes.
11. Settlement re-checks every condition inside the Studio transaction and never touches non-dev records.
12. `firmware-probe-live-irq`'s first phase equals the probe's (PA-01 asserts equal unhalted `P` for both).

## Deviations (minimal; intent preserved; recorded as platform errata)
- **D1 (E-9)**: shared test-support module `tests/dx_native.py` (no test case) outside the original allowlist;
  added to `implementation-files.json` as an amendment.
- **D2 (E-10)**: PA-02/PA-03 and PA-08 use `firmware-probe-live-irq` (the only build with `dx_probe_irq_armed`);
  instruction-level cases locate the MMIO `str`/`ldr` in the driver functions by disassembly; "continue to end"
  is followed by a Studio `stop` whose `at-stop` observation supplies the mailbox; live stimuli use GDB/MI.
- **D3 (E-11)**: XS-07 compares frozen formal preflights across the five launches on one formal-run-free root
  (a comparison of formal *runs* across launchers is refused by the 024 post-restart fence, FU-1). FR-07 asserts
  Studio's existing retention behavior (`owned_run_files`, record and snapshot kept) and that the dev source
  stays and still projects.
- **D4**: IS-02 attributes every connection accepted on the host listener to its peer process; on the reference
  host an unrelated process connects to `127.0.0.1:3333` on its own, so "receives nothing" is asserted for the
  launcher's process tree (no connection from it).
- **D5**: IS-11 runs the probe through `monitor include @<file>` (a typed monitor command, like `monitor python`)
  because the probe needs several statements; the file lies in the session's bound `cpu` directory.
- **D6**: NS-07 cannot force the cancel to land before `cpu-start`; it asserts `user-cancel`, readiness `failed`
  and no surviving sandbox process. NS-10 shows the launching thread alive by the sandbox surviving 30 s after
  startup returned (PDEATHSIG would kill it otherwise) and the session ending `lease-expired`.
- **D7**: DP-03 and FR-04 (DX-T004 files) were updated to the owner's behavior (the admitted session now runs).

## Measurements (exploratory; DX-T009 decides `PAUSE_QUALIFICATION`)
`measurements.json` (exploratory; `PAUSE_QUALIFICATION` stays all `unqualified` until DX-T009 decides):

| Case | Observation | Classification recorded |
| --- | --- | --- |
| PA-01 | `P_base1 == P_base2 == 3` for `firmware-probe` and `firmware-probe-live-irq` | — |
| PA-02 / PA-03 | `P_halt == 3`; after halting across the armed IRQ: `{0x600d600d, 1, 3, 8}` | `breakpointHalt` candidate |
| PA-04 | opted-in reads: `P_read == 1 < 3` (debugger reads advance the RTL) | — |
| PA-05 | `P_delay == 1 < P_base 3` | `time-driven` |
| PA-06 | 58 steps across the START store and a STATUS load, `P_step == 3`, mailbox good | `instructionStep`: qualified-candidate |
| PA-07 | ISPR0 bit 0 set at the halt, handler hit once, `P_pend == 3` | `pendingIrqHalt`: qualified-candidate |
| PA-08 | 400 steps never entered `IP_IRQHandler`; final mailbox good | `stepWithPendingIrq`: unsupported (measured) |
| PA-09 | the `REG_ID` load completed within its instruction (`0x58565254`); run completes with `P == 3` | assumption holds |

NS-22 F5 latency (ten consecutive debug starts, HTTP): median 3.861 s (≤ 8 s), host Linux 6.8.0-149 x86_64, 32 CPUs.
NS-23: three relaunch attempts were refused while `dx_close` ran. MM-10: 261 corpus cases, decisions
byte-identical under CPython and Renode IronPython (`sha256:82999dd2…4014d`). XS-07: (a) = (b) `4bfdbdfc…`,
(c) = (d) = (e) `3cca4b67…`, (a) ≠ (c), every other frozen formal preflight fact equal. GDB 15.2 sends one
unsupported family, `qL`, which GDB tolerates (allow-list unchanged; informational counter only).

## Limitations and open issues
- Independent review (Astra/high) not yet performed; findings must be recorded before repairs.
- `PAUSE_QUALIFICATION` is the DX-T006 constant (all `unqualified`); DX-T009 edits it from its own PA evidence.
- Real VS Code + Cortex-Debug F5 is DX-T009 (DX-AC07); here GDB 15.2 batch/MI stimuli only.
- NS-13's forced SIGTERM path and NS-23's relaunch refusal depend on a monitor-thread sleep issued through GDB.
- IS-10 probes the host's non-loopback addresses only (no remote peer); the host has an unrelated process that
  connects to `127.0.0.1:3333` on its own (IS-02 attributes connections; none came from the launcher's tree).
- Renode's own console output stays unavailable (OI-14); `session.log` carries the script's bounded diagnostics.
- `xverse-dx` (DX-T005) is still absent; all stimuli are HTTP, signals and GDB as the task requires.
- Evidence logs are sanitized (paths, user name); pytest-generated run IDs and launcher IDs are random values.

## Files
`README.md`, `commands.sh`, `results.json`, `tool-identity.json`, `junit.xml`, `pytest.log`, `uv-lock-check.log`,
`measurements.json` (sanitized: host paths, user name replaced by variable names), `SHA256SUMS`.
