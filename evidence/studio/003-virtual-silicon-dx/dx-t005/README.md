# DX-T005 evidence — `xverse-dx` CLI core

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T005 (Studio allocation
`specs/003-virtual-silicon-dx/`). Status: **implemented; pending independent review**. Exploratory verification
of the exact candidate below with real Renode 1.17.0 + Verilator sessions in the owned bwrap sandbox wherever a
case needs a session; not acceptance (all DX-AC remain NOT_RUN until DX-T009).

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `33ea19a918d49ce9050e265d26ca3f04e32ea9e2` |
| DX-T005 commits | `177f73c0` CLI package (+ schema copy, erratum E-16); `33ea19a9` tests |
| Builds on | DX-T004 successor r3 and DX-T006 successor r1 (`d3ff1c84`, records `c30622a7`; both pending focused re-review) |
| Platform DX worktree HEAD at the run | `ec2085736` (errata E-16, E-17) |
| Run window (UTC) | 2026-11-29T04:08:05Z – 05:09:22Z; tree clean before and after; surviving launchers: 0 |

## What was implemented (`services/studio-api/src/xverse_studio_dx/cli/`, standard library only)
- `client.py`: credential location (`--local-client-dir`, `XVERSE_DX_LOCAL_CLIENT_DIR`, XDG state + `dataRootKey`),
  strict validation (O_NOFOLLOW, regular, owner, 0600, ≤ 4 KiB, exact schema, loopback `baseUrl`, matching
  `dataRootKey`), headers of `local-client-credential.md` §4, one re-read and retry on 401 (`DX_AUTH_FAILED` with
  the resume hint), the total code table of `cli.md` §3.1 and its HTTP fallback.
- `workspace.py`: `.xverse-dx/` files with closed stdlib validators equal to the `workspaceConfig`,
  `workspacePending`, `workspaceSession` `$defs`, git-tracked-config refusal, 20 s / 100 ms `flock` lock,
  pending/handle lifecycle, admitted ELF copy (0400, verified), inbox staging (`elf-admission.md` §2.1).
- `main.py`: commands `doctor` (13 checks with the dependency rules), `prepare`, `run`, `debug`, `status`, `stop`,
  `studio [--open]`, `maintenance firmware-prune --plan|--apply`; Studio response mapping of §3.2 (preflight 200
  diagnostics, `422 ADMISSION_REJECTED` diagnostics, `PROVIDER_TASK_PREPARATION_FAILED` → the projection's
  `RTL_DEV_*` reason code, else `DX_DISPATCH_REFUSED`; reported code, HTTP status and server code kept);
  §6 pending resolution; debug step 1 with owner generations (`DX_SESSION_ORPHANED`, `DX_SESSION_STALE`);
  generation-checked stop; published-socket check (`DX_ATTACH_PATH_MISMATCH`); SIGINT/SIGTERM → exit 5
  `DX_CANCELLED` with the handle kept; `--json` prints exactly one `xverse.dx-cli-output/1.0` object; stderr
  ≤ 200 lines. `ide-init`, `retarget` (DX-T007) and `test` (DX-T010) answer exit 2 `DX_USAGE`.

## Decisions (autonomous, per the user's instruction)
1. `stop` without a handle and without `--run-id` succeeds with `result: null` (a VS Code `postDebugTask` after a
   failed start must not fail).
2. A transport failure of the stop command is retried once with the same Idempotency-Key; if still unconfirmed,
   the CLI observes the run for the wait period (exit 0 iff terminal and released, else 5 `DX_STOP_UNCONFIRMED`).
3. A `STATE_CONFLICT` after which the run is terminal or `stopping` is not retried; a run in state `unknown` is
   reported 5 `DX_CLEANUP_UNKNOWN` without a command.
4. The handle is deleted when a command observes the run terminal; `stop` keeps it on exit 5 (CL-08).
5. `status` deletes a terminal handle only under a non-blocking workspace lock (never races a running `debug`).
6. `maintenance` takes the workspace lock only when the workspace has a configuration.
7. `doctor` warns when the credential file is past its rotation point (rotation health has no status slot,
   erratum E-14); the `capacity` check reports claims, roots vs `keep`, stranded runs, formal claims and store.
8. Workspace `git` runs with system/global configuration disabled and `core.fsmonitor`, hooks, external diff and
   textconv off, so repository-configured helpers of an imported project do not run (residual: filter drivers
   defined in a repository-local `.git/config`).
9. The browser launched by `studio --open` inherits `/dev/null` as fds 1/2, so neither the JSON stdout nor the
   terminal receives browser output; the JSON `url` is the deep link, the sign-in URL is only handed to the browser.
10. A schema-invalid `pending.json`/`session.json` is discarded with a stderr warning (no wedge); an unsafe one
    (link, mode, owner) is `DX_CONFIG_UNSAFE`.
11. `firmwarePruneResult.outcomes[].target` is the route's `admissionId`, inbox `name` or orphan `sha256`.

## Deviations and errata (minimal, intent preserved)
- **E-16** (platform `ec2085736`): `cli-output.schema.json` `firmwarePruneResult.planId` `^dxret-` → `^dxfrp-` (the
  server prefix since review round 3); Studio byte copy changed with it (SCH-01 re-run green).
- **E-17**: CL-33's expected URL carries the token in the fragment (`/dx/sign-in#<43>`), as
  `local-client-credential.md` §6 and LC-19; CL-33 also asserts the token is on neither stdout nor stderr.
- **D1** (harness): "fault binding" cases are realized as instance-level patches of the real installed binding
  (`readiness` for CL-20, `admit_dispatch` for CL-25/CL-34, the socket witness `sandbox.wait_socket_refuses` for
  CL-08) and a wrapper of Studio's `RunService.read` for CL-25's permanently `reconciling` run (Studio cannot
  produce that state durably); no product test hook exists.
- **D2** (harness): the relay credential is a copy in a separate 0700 directory (rewriting the issuer's own file
  would trigger a rotation); CL-07/CL-29 hold the workspace lock from the test itself; CL-15 expires the
  preflight by editing its Studio record; CL-27 rewrites the first command's `expectedStateVersion` in the relay
  to cause the `STATE_CONFLICT`.
- **D3**: CL-01 runs `studio --open` (plain `studio` makes no request) and `status`/`stop` with `--run-id`.
- **D4**: CL-19's first `stop` may already observe the terminal run (decision 2); the test asserts the transport
  retry reused the key, exactly one stop operation exists, and the second `stop --run-id` reports terminal.

## Commands
`commands.sh` (sanitized): `uv lock --check --offline` (exit 0), then one pytest session over
`tests/contract/test_dx_cli.py` and every DX-T004 and DX-T006 test file (schema copy changed; shared harness),
`DX_CL17_SECONDS=600`, `DX_LC16_SECONDS=600`, `PYTHONDONTWRITEBYTECODE=1`, `--junitxml`. No surviving launcher.

## Results (exit 0; 373 passed, 0 failed, 0 skipped) — `results.json`, `junit.xml`

| Group (DX-T005) | Test functions | Passed | Native |
| --- | --- | --- | --- |
| CL-01…CL-25, CL-27…CL-30, CL-33…CL-35 | 34 (CL-23 ×3) | 34 | CL-06, 08, 09, 11/12, 13–19, 21, 22, 27–30, 35 |
| LC-08, LC-16 through the CLI client | 2 | 2 | no (LC-16 600 s: 10 169 requests, 270 re-reads) |
| `test_code_table_is_total`, `test_cli_imports_stdlib_only` | 2 | 2 | no |
| **DX-T005 subtotal** | **38** | **38** | |
| DX-T004 r3 + DX-T006 r1 set re-run on this candidate | 335 | 335 | as `../dx-t006-r1/` (FP-01 274 formal tests, LC-16 600 s) |
| **Total** | **373** | **373** | |

CL-17: 600 s, 6 686 consecutive `xverse-dx status` subprocesses across a rotation every ~1 s, all exit 0.
Native sessions: the CLI cases drive about 30 real sessions (`run` and `debug`) through the in-process Studio with
the real dev binding (sandbox processes are children of the test process; each Studio close asserts none
survives) and CL-09 runs two real `xverse-studio-dx` launcher subprocesses (SIGKILL, relaunch, orphaned handle
discarded, socket directory reclaimed). GDB 15.2 attaches in CL-28 (parent shell exited before the stop).

## Limitations and open issues
- Independent review of DX-T005 not yet performed; DX-T004 r3 and DX-T006 r1 await their focused re-reviews.
- `ide-init`/`retarget` (DX-T007) and `test` (DX-T010) are not implemented; their CL cases (CL-26, CL-31, CL-32)
  belong to those tasks.
- `doctor`'s `sandbox` and `gdb` checks execute host tools named by the operator policy / workspace configuration
  (bwrap, arm-none-eabi-gdb), never a project-supplied command.
- No real VS Code session here (DX-T007/DX-T009).
- Logs sanitized (paths, user name); run, launcher and workspace IDs are random.

## Files
`README.md`, `commands.sh`, `results.json`, `tool-identity.json`, `junit.xml`, `pytest.log`, `uv-lock-check.log`,
`SHA256SUMS`.
