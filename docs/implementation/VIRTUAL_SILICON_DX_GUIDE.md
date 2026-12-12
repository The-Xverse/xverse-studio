# Virtual Silicon DX: operator and developer guide

Status: prototype release guide for platform feature 025 (Virtual Silicon Developer Experience) and Studio feature 003.
It describes what the code of this branch does; the contracts live in the platform repository under
`specs/025-virtual-silicon-dx/` (`design.md`, `contracts/`). Nothing here is a formal verification claim: developer-lane
results are exploratory evidence (`evidenceScope = exploratory_developer`) and are never a formal verdict.

Scope: Linux x86_64 only, one workstation, one Unix account. Windows is not run (ADR-0069). Distributing HDKs between
hosts is out of scope.

## 1. What you get

| Piece | Purpose |
| --- | --- |
| `xverse-studio-dx` | Studio launcher with a second ("developer") lane next to the formal one. Every Studio option works unchanged. |
| `xverse-dx` | Command line for the developer: `doctor`, `ide-init`, `retarget`, `prepare`, `run`, `debug`, `status`, `stop`, `studio`, `test`, `maintenance`. |
| Virtual HDK | An immutable release (`build_hdk.py` in the platform repository) of the reference RTL model, two reviewed Renode platform descriptions and a C header. |
| IDE templates | VS Code `tasks.json` and `launch.json` for Cortex-Debug (attach to the session's GDB socket). |

Two lanes, never mixed in results:

- **Formal lane** (`renode.verilator`): unchanged from features 024/002. Studio's formal implementation identity is the same
  with and without DX installed.
- **Developer lane** (`renode.verilator.dev`): your own firmware on the reference HDK, run (`xverse-dx run`) or debugged
  (`xverse-dx debug`) inside a sandbox, with an observation record. Its reports are marked exploratory.

## 2. Prerequisites

- Linux x86_64, a Studio checkout installed with `uv sync --frozen` (this installs both new console scripts).
- Unprivileged user namespaces: the sandbox is `bwrap` (bubblewrap, not setuid) started with a private user and network
  namespace. `xverse-dx doctor` runs `bwrap --unshare-user --unshare-net --ro-bind / / -- /bin/true` and fails with the
  prerequisite text when the kernel or an AppArmor/sysctl setting forbids it. The reference host had
  `kernel.apparmor_restrict_unprivileged_userns = 0`.
- Renode 1.17.0 portable (the pinned runtime), the qualified RTL reference bundle of feature 024 and its operator trust
  record (the same ones the formal lane uses).
- `arm-none-eabi-gdb` 15.2 (Arm GNU Toolchain 14.2.Rel1) and a cross compiler for your firmware; `doctor` warns when GDB is
  not 15.2.
- For the IDE: VS Code with Cortex-Debug 1.12.1 (section 7.1).

## 3. Data roots and why they are separate

A **data root** is the directory passed with `--data-dir` (default: Studio's default root). Use three kinds:

1. **Development root**: launched with the developer options and **without** the formal flags. This is the supported
   configuration for developers.
2. **Verification engineer's formal root**: launched as before with the formal flags only.
3. **Disposable headless root** for `xverse-dx test`: a fresh root launched with the formal flags, `--local-client` and
   `--formal-disposable-root`; discarded after the job.

Why: after any restart of a launcher, Studio fences a formal root that already holds formal runs (the 024 post-restart
rule); developers restart often, so a root that serves both lanes would lose its formal lane at the first restart.
Running both lanes on one root is accepted by the launcher but is **not** a supported configuration; it exists only as a
test fixture in the acceptance cases.

Browser use: Studio's session cookie is shared by every Studio instance on one host name in a browser profile, so signing
into one instance replaces the session of another. Use **one interactive Studio instance per browser profile** (for a
developer: the development instance). A second interactive instance needs another browser profile, or is opened as
`localhost:<port>` while the other uses `127.0.0.1:<port>`. Disposable instances are headless only.

## 4. Operator setup (once)

1. Verify that the 024 bundle and the formal trust record work with plain `xverse-studio`.
2. Build the HDK from the qualified bundle (run from a clean checkout of the platform repository):

   ```text
   python3 examples/rtl-cosim/virtual-hdk/m55-apb3/build_hdk.py --bundle <bundle> --formal-trust <formal trust> \
       --renode-root <renode> --hdk-version <version> --output <hdk>
   ```

   (`--hdk-id` is optional.) The builder also writes `<hdk>.trust-candidate.json`. Review it, then copy it to a trust file
   outside the HDK; that independent copy is what the launcher trusts (`--dx-hdk-trust`).
3. Write the developer policy (`xverse.dx-policy/1.0`, schema in the platform contracts): `principalUid` is the output of
   `id -u`; `allowedHdks` names the HDK id, version and manifest digest the builder printed; `sandbox.bwrapPath` and
   `sandbox.bwrapSha256` pin the sandbox binary; `firmware`, `run`, `debug` hold the limits (for example
   `run.maxWallTimeoutSeconds` at most 300 and `debug.maxLeaseSeconds` at most 3540); `runtimeRoots.keep` (1 to 64,
   default 16) is how many runtime roots pruning keeps (section 9). Setting `debug.enabled` to false disables debugging:
   `xverse-dx debug` then exits 3 with `RTL_DEV_POLICY_LIMIT`.
4. Start the development launcher on its own data root and keep it running:

   ```text
   xverse-studio-dx --data-dir <dev root> --dx-renode-root <renode> --dx-hdk <hdk> \
       --dx-hdk-trust <trust> --dx-policy <policy> --local-client
   ```

   Output: Studio's three stdout lines are unchanged; DX writes only to stderr (`DX: developer lane available (runtime
   root <name>)`, or `DX: developer lane unavailable: <CODE>`, and the credential path). The four developer options must
   be given together; `--dx-renode-root` may be the same directory as the formal `--renode-root`.
5. Sign a browser in: use the launcher's one-use bootstrap within its 300 s window as with plain Studio, or at any later
   time `xverse-dx studio --open` (section 6.3), without restarting.

A launcher kept running reaches the 128-session limit of its runtime root after about three days at 40 sessions per day,
then asks for a restart; restarting each working day avoids this.

## 5. `xverse-studio-dx` versus `xverse-studio`

`xverse-studio-dx` accepts every `xverse-studio` option and passes it through unchanged and in order. Options **must be
spelled in full**: an abbreviation of any Studio or DX option (a shortened form of `--data-dir`, say) is refused with exit 2. DX consumes
these options and never forwards them:

| Option | Meaning |
| --- | --- |
| `--dx-renode-root DIR`, `--dx-hdk DIR`, `--dx-hdk-trust FILE`, `--dx-policy FILE` | Enable the developer lane; all four or none. |
| `--local-client` | Write a local client credential for `xverse-dx` (independent of the developer lane). |
| `--local-client-dir DIR` | Credential directory; absolute, private (0700), outside the data root; requires `--local-client`. |
| `--formal-disposable-root` | Declare a data root without formal claims for `xverse-dx test`; requires the formal trio and `--local-client`; the launcher refuses a root that already holds a formal claim (exit 2). |
| `--dx-prune-runtime-roots {plan,apply}` with `--dx-prune-fingerprint FP` | Offline: prune old developer runtime roots (section 9). |
| `--dx-settle-dead-dev-runs {plan,apply}` with `--dx-settle-fingerprint FP` | Offline: settle stranded developer runs (section 10). |

A backup, restore or migration option cannot be combined with a DX option (exit 2); without DX options the call is a pure
pass-through. The two offline modes need the data-root lock, so Studio must be stopped (`DX_ROOT_IN_USE`, exit 4,
otherwise).

## 6. The local client delta

### 6.1 What `--local-client` adds

A ready-made CLI session file instead of a hand-made database record. It is a convenience, not a new capability: the same
Unix account can already read the data root. The launcher keeps at most two live CLI sessions, rotates them when less
than 12 hours of their 24 hours are left (checked every 60 s by wall clock, so a suspend is detected after resume), purges
the sessions it issued earlier at start and at stop, and removes the file at stop.

### 6.2 Where the credential is, and logout

`local-client.json` (mode 0600) is written to `--local-client-dir`, otherwise to
`${XDG_STATE_HOME:-~/.local/state}/xverse-studio-dx/<dataRootKey>/` (`dataRootKey` = first 16 hex of the SHA-256 of the data
root's real path). It is deliberately **not** under `$XDG_RUNTIME_DIR`, which the login manager removes when your last
session ends; the directory therefore survives logout, and a launcher that outlives your login keeps working. The CLI finds
the file from the data root (`--data-dir`, else the workspace config, else Studio's default root), or from
`--local-client-dir`, or from `$XVERSE_DX_LOCAL_CLIENT_DIR`. It re-reads the file once on a 401 (rotation); a second 401 is
`DX_AUTH_FAILED` (exit 4). The CLI never prints the cookie or token.

### 6.3 Browser sign-in

`xverse-dx studio` prints the deep link `http://127.0.0.1:<port>/?project=<id>&run=<id>`. `xverse-dx studio --open` first asks
the launcher for a one-use sign-in token (120 s, kept in memory, carried in the URL fragment that browsers never send to a
server) and opens it in the default browser, which signs in and lands on Studio. If the launcher was started without
`--local-client`, the command fails with `DX_SIGN_IN_UNAVAILABLE`.

## 7. Developer setup (once per workspace)

### 7.1 IDE

Install the pinned Cortex-Debug VSIX: `marus25.cortex-debug` 1.12.1, SHA-256
`f315306b5d964c1e40d2802fdf8aa2ec86c62c0a73477d46964666a8381da71f` (check with `sha256sum`, then
`code --install-extension <file>`). It also installs four extension dependencies from the extension registry
(`mcu-debug.debug-tracker-vscode` 0.0.15, `mcu-debug.memory-view` 0.0.24, `mcu-debug.rtos-views` 0.0.7,
`mcu-debug.peripheral-viewer` 1.4.6 were the set verified); these are not pinned by the product (limitation, section 14).
The generated configuration enables none of their features (no RTOS view, no SVD, no live watch).

### 7.2 Commands

1. `xverse-dx doctor`: checks the credential, Studio, the developer provider, HDK, policy, capacity (claims of the current
   root, number and size of runtime roots against `keep`, stranded runs, firmware store), owner, socket path, sandbox, GDB,
   Cortex-Debug and the workspace files. Run it first and after every upgrade.
2. `xverse-dx ide-init --build-task "<label>" --elf <relpath> --write [--merge-tasks]`: creates (or reuses by name) the
   developer project through the DX route, writes `.xverse-dx/config.json` (including the GDB socket path published by
   Studio) and the VS Code files. Without `--write` it writes nothing and shows previews. It never overwrites an existing
   file; `--merge-tasks` merges `tasks.json` only for strict JSON (a file with comments is refused with
   `DX_TASKS_JSON_UNSUPPORTED`). `--irq-disconnected` creates the project with the IRQ not connected.

### 7.3 Absolute paths in `.vscode` files

`.vscode/launch.json` and `.vscode/tasks.json` contain absolute host paths (the `xverse-dx` executable, the toolchain
directory, the GDB socket path). **Do not commit them**; `ide-init` says so on stderr. `.xverse-dx/` is created with mode
0700 and a `.gitignore`; `config.json` must stay untracked, owned by you and mode 0600, or the CLI refuses it
(`DX_CONFIG_UNSAFE`). After a data-root move or an HDK upgrade the paths change; use `retarget` (section 12).

## 8. Daily loop

- Build, then `xverse-dx debug` (F5 does this through the generated `preLaunchTask`), attach with Cortex-Debug, debug, then
  stop or disconnect. `debug` exits 0 when the session is ready, never "firmware passed".
- Without a debugger: `xverse-dx run [--elf <relpath>] [--virtual-ns N] [--wall-seconds N]` runs the admitted ELF and prints
  the observation; the exit code reports the session outcome, not a verdict.
- `xverse-dx prepare` only admits the ELF and sets it as the project's firmware. `xverse-dx status [--run-id ID]` shows
  the session projection (lane, identities, state, observed debug state, refused-MMIO count, owner state, pause
  qualification, stranded runs). `xverse-dx stop [--run-id ID] [--wait-seconds N]` ends the session and waits for its
  cleanup; it exits 0 only when cleanup is `released` or `not-acquired`.
- `xverse-dx studio --open` shows the same run in Studio: a lane badge, the session facts, and a table of sessions.
- Every command takes `--json` (exactly one JSON object on stdout), `--data-dir`, `--workspace` and
  `--local-client-dir`. Exit codes: 0 success; 1 `test` ran and a case failed; 2 usage or local input; 3 admission,
  identity, policy or revision conflict; 4 unavailable, runtime failure, capacity, timeout or unexpected error; 5 cancelled
  or cleanup not confirmed.
- Ctrl+C or SIGTERM during a CLI wait sends no stop; the session handle stays and exit 5 `DX_CANCELLED` names the run. The
  next `debug` or `stop` in that workspace resolves it. A second `debug` in the same workspace waits up to 20 s for the
  first to finish tearing down.
- Debugger memory reads of the reference IP's register window are refused by default (the debugger could otherwise change
  device state); `debug --allow-mmio-debugger-reads` opts in when the policy allows it.
- If an IDE crashes while its GDB survives, `xverse-dx stop` ends the session at once; otherwise it ends when the lease
  (`--lease-seconds`, at most the policy limit) runs out.
- Code that must execute from RAM is refused at admission (`DX_ELF_REJECTED`); see the limitations.

## 9. Per-launch runtime roots, pruning and disk checks

Every launch of `xverse-studio-dx` with the developer lane creates and locks a fresh runtime root under
`<data root>/platform-runtime/renode.verilator.dev/l-<UTC start>-<8 hex>/`. Each holds at most 128 claims (sessions);
a working day (about 40 sessions) fits one launch. On `RTL_DEV_RUN_ROOT_FULL` restart the launcher; the next launch uses a
new root, with no retirement step. Old roots stay readable for history: each run names its root.

Pruning removes old roots, offline, with the launcher stopped:

```text
xverse-studio-dx --data-dir <dev root> --dx-policy <policy> --dx-prune-runtime-roots plan
xverse-studio-dx --data-dir <dev root> --dx-policy <policy> --dx-prune-runtime-roots apply --dx-prune-fingerprint <fp>
```

`plan` prints a JSON object and a fingerprint; `apply` refuses a stale plan (`DX_PRUNE_PLAN_STALE`, exit 3) and removes only
roots classed removable. It keeps the newest `runtimeRoots.keep` roots that hold at least one claim, and never removes a
live root, a root with an unresolved claim or a root still referenced by an active run. After pruning, a run of a removed
root shows `DX_RUNTIME_ROOT_PRUNED` and "integrity unavailable"; its Studio record stays until Studio's retention retires it.
An interrupted `apply` leaves a `*.pruning-*` directory that the next `apply` removes. Stranded or unresolved roots are never
removed automatically; inspect them and delete them by hand if you must.

Disk checks: `xverse-dx doctor` reports the number and total size of runtime roots against `keep` (`warn` when there are
more), the current root's claims (`warn` below 16 left) and the firmware store (`warn` above 90 percent). Per session the
evidence is small (up to 128 events, a 4 KiB observation, 64 KiB each of provenance and session log), but the data-root
volume should have room for the kept roots and the firmware store (`maxStoreBytes`, at most 4 GiB by policy). Firmware
maintenance: `xverse-dx maintenance firmware-prune --plan [--keep-newest N] [--include-inbox]`, then `--apply <plan id>`;
the inbox holds at most 8 files.

## 10. Stranded runs and their remedy

A developer session is never stranded by SIGINT, SIGTERM, SIGHUP or a second Ctrl+C of the launcher. It is stranded only by
a hard kill (SIGKILL) of the launcher, power loss or a kernel crash, or a third Ctrl+C during the launcher's close. A
stranded run is a Studio record in state `unknown`; it does not block the developer lane but occupies one of Studio's four
active-run slots on that data root (at four, Studio refuses every start). `doctor` warns at one stranded run and fails at
four.

Remedy for developer runs, with Studio stopped:

```text
xverse-studio-dx --data-dir <dev root> --dx-settle-dead-dev-runs plan
xverse-studio-dx --data-dir <dev root> --dx-settle-dead-dev-runs apply --dx-settle-fingerprint <fp>
```

A run is settled only if its owner is provably gone (no launcher holds the data-root lock or the run's runtime root, and no
process with the run's recorded identity exists). It becomes `failed` with cleanup `unknown` (never `released`) and reason
`DX_OWNER_GONE_SETTLED`. Formal and Autoverse strands are not touched; they keep the behaviour of plain `xverse-studio`, and
the only remedy for those is a new data root (which loses that root's projects from the active view and needs
`xverse-dx retarget --new-project --write` in each workspace).

A hard kill can also leave a per-session socket directory under the runtime directory; the next launcher start removes those
whose lock is free, and `doctor` reports them.

## 11. `xverse-dx test`, the disposable root and the formal fence

`xverse-dx test --suite reference-formal --junit <path> [--project ID] [--enrollment-id ID] --data-dir <disposable root>`
runs the two required formal cases (`poll-and-irq`, expected pass; `irq-disconnected`, expected firmware failure that the
case assessment accepts) and writes a JUnit file. It consumes up to two of the root's 128 formal claims per invocation.

Start the disposable launcher on a fresh data root with the formal trio, `--local-client` and `--formal-disposable-root`
(no developer options). The launcher refuses a root that already holds a formal claim. **Consequence:** after **any restart**
of that launcher, the formal lane of that root is fenced (`PRIOR_CLAIMS_NOT_RETIRED`) until a formal retirement surface
exists (a recorded follow-up); the root is meant to be discarded after the job. Without `--formal-disposable-root`,
`test` starts nothing, writes a JUnit file with both cases skipped and exits 3 `DX_TEST_ROOT_NOT_DISPOSABLE`.

- The output path must not exist and its directory must be writable, or the command exits 2 (`DX_OUTPUT_EXISTS`,
  `DX_OUTPUT_UNWRITABLE`) before any request. After that check the file is written in every outcome, including a
  cancellation (unfinished cases `NOT_RUN: DX_CANCELLED`, exit 5) and an unexpected error (`NOT_RUN: DX_INTERNAL_ERROR`,
  exit 4). Refusals (fenced owner, capacity below 2) write a skipped-case file.
  A request already in flight can finish after a cancellation. Before starting another case or API call, the command
  handles the stop, restores the leaves and attempts to write JUnit. If the output becomes unwritable, the CLI reports
  the write failure and, in JSON mode, preserves the case outcomes for a normal write-error exit.
- Exit codes: 0 both cases passed; 1 a case failed its assessment with no error or skip; 4 any error or skipped case.
- Without `--project`, the CLI creates or reuses a project named `xverse-dx formal regression` through public Studio routes
  and fills the artifact references of the single enrolled build (`--enrollment-id` selects one when several are enrolled).
  The case leaves it changes in the Scenario are restored afterwards.
- JUnit has no timing attributes (it is byte-identical for identical inputs) and never reports a missing case as passed.

## 12. `xverse-dx retarget` after HDK upgrades or root moves

After an HDK upgrade (a new HDK version enrolled), a change of the published socket base, or a move of the data root, run
`xverse-dx retarget --write` in each workspace (without `--write` it only plans). It keeps the workspace key, rebinds the
project, `config.json` and the IDE files. A generated file that you edited is not overwritten: the new version is written to
`.xverse-dx/ide/` as a preview and the one line to change (`gdbTarget`) is printed. When the project is not on the new data
root, pass `--new-project` (or `--project ID`); otherwise the command exits 3 `DX_RETARGET_CONFLICT`. A debug session whose
published socket path differs from `config.json` stops with `DX_ATTACH_PATH_MISMATCH`; `retarget --write` is the remedy.

## 13. Maintenance and rollback

### 13.1 Routine maintenance

- Firmware store: `xverse-dx maintenance firmware-prune` (section 9).
- Old runtime roots and stranded runs: the offline modes of sections 9 and 10.
- Dev run records follow Studio's own retention.
- After an HDK upgrade or root move: `retarget` (section 12). After a Studio or DX upgrade: `xverse-dx doctor`.
- Restarts, reboots and policy edits need no DX step: they start a new runtime root; earlier sessions stay visible.

### 13.2 Rollback to plain `xverse-studio`

1. Stop `xverse-studio-dx` (Ctrl+C or SIGTERM; a developer session is cancelled and cleaned up).
2. Start `xverse-studio` with the same Studio options as before (`--data-dir` and the formal trio, if any). Studio works as
   before; the DX routes are absent, and there is no developer lane, no CLI credential and no browser sign-in exchange.
   Formal behaviour is unchanged: a root that holds formal runs is fenced after a restart under either launcher (the 024
   rule). Developer history stays on disk and is readable again when you return to `xverse-studio-dx` (a dev run projects
   from its own runtime root).
3. Returning later: start `xverse-studio-dx` with the same options; nothing needs to be repaired.

### 13.3 Remove the developer lane and its roots

Only after step 1 of 13.2:

- Delete the **development** data root (it contains the developer runtime roots under `platform-runtime/renode.verilator.dev/`,
  the firmware store and inbox under `dx/`, and the project). Never delete a formal data root by accident; the development
  root is separate by design (section 3).
- Delete the credential directory (section 6.2), the HDK directory, its trust file and the policy file if they are no longer
  wanted.
- In each workspace delete `.xverse-dx/` and, if unmodified, the generated `.vscode/launch.json` and `tasks.json` (the
  digests recorded in `config.json` tell whether you changed them); uninstall the Cortex-Debug extension and its four
  dependencies if you do not need them.

### 13.4 The CLI-session residual

If the DX launcher crashed (or was killed) and you then run `xverse-studio` instead, the CLI sessions the DX launcher issued
stay valid in the data root until their expiry (at most 24 hours), because only a DX start or stop purges them. They grant
what the CLI credential granted: access as that session to Studio on that data root. To remove them early, start
`xverse-studio-dx` once on that data root (its start purges the sessions it listed in `dx/local-client-issued.json`) and stop
it; or wait for expiry. A plain `xverse-studio` does not use the credential file, so no new session is created by it.

### 13.5 Backing out the DX branches

DX adds the `xverse_studio_dx` package, two console scripts, the developer panel and its tests in Studio, and the HDK sources
and tests in the platform repository. The paired successor also adopts an owning-feature Autoverse child identity repair.
024 hashes the entire installed Studio package, so the repair changes the formal implementation and installation digests.
The public release pins platform SDK revision `e1d5e77e00614b332c0e488be00c1c697233c968`. The [public SDK transition](../../specs/002-hardware-verification-workbench/publication-sdk-transition.md)
records why that Git revision changes the formal implementation and installation identity. For a formal upgrade:

1. Stop Studio and install from the public Studio checkout with `uv sync --frozen`.
2. Start Studio with the approved `--renode-root`, `--rtl-reference-bundle` and `--rtl-trust-record` inputs. Use an eligible
   formal data root for the new enrollment. A restarted root with prior formal claims remains fenced as described in section 3.
3. Generate a new preflight for the intended formal project. Confirm that it is ready and identifies the new formal
   installation before using it to start a run.

Existing run history retains its original identity. Plain Studio and DX use the same formal identity on the public baseline.

- Before the branches are merged: do not merge them, or delete the local branches `feature/virtual-silicon-dx` in the Studio
  and platform repositories (the accepted heads are also named in the acceptance request).
- After a merge: revert the merge commit in each repository (`git revert -m 1 <merge commit>`), run `uv sync --frozen` in
  Studio to drop the console scripts, and remove the HDK build output (`build/virtual-hdk/`) in the platform repository.
  Data created by DX lives in the development data root and the credential and workspace locations of 13.3; nothing in a
  formal data root needs repair.

## 14. Limitations

- **Pause semantics, DX-AC09 (UNSUPPORTED).** Measured on the reference host: the probe baselines are equal, a
  halted session does not advance the reference peripheral and the RTL clock is time-driven, but
  **stepping while an enabled interrupt becomes pending (`stepWithPendingIrq`) is unsupported**: in 400 steps the handler
  was entered 0 times. Do not rely on single-stepping across an interrupt becoming pending. The measured modes are
  published in the provider descriptor and shown as the pause qualification in `status` and the panel; the acceptance
  decision on this limitation is the user's.
- **GDB `remotetimeout` is 30 s in every DX launch path** (the generated Cortex-Debug configuration, the GDB command
  `xverse-dx debug` prints, and the tests). A debugger command that the stub does not answer within that bound is retried by
  GDB; a stalled session shows as GDB errors, not as a quick failure. This 30 s bound is a residual, not a tuned value.
- **Startup budget under heavy host load.** A session has a fixed 10 s startup budget. On the 32-thread reference host,
  sessions missed it (stop reason `startup-timeout`) under 24 or more self-started busy loops, and one session under 14.
  Under heavy load use a quieter host or retry; the budget is part of the contract and is not loosened.
  `xverse-dx debug` from start to ready had a median of 3.9 s on the quiet reference host (budget 8 s).
- **Cortex-Debug and its dependencies.** The IDE path is verified only with Cortex-Debug 1.12.1 (VSIX hash in 7.1) and the four
  `mcu-debug.*` dependency versions listed there, installed from the registry at VSIX install time; the product does not pin
  them. A different set is outside the verified configuration. Verification used a Linux x86_64 VS Code 1.147.0 driven
  headless; other packagings (sandboxed packages, remote or container setups, forks) are not verified.
- **No SVD, RTOS or live-watch views.** The reference HDK ships no SVD; peripheral views are intentionally unavailable.
- **RAM-executed code is refused.** Admission rejects any executable segment outside ROM (`.ramfunc` style code). Instruction
  validity, FPU/MVE use and similar are not checked.
- **Renode console.** Renode's own stdout and stderr are discarded; startup failures carry no Renode diagnostic. A bounded
  `session.log` (phase markers and caught exceptions, up to 64 KiB) is retained instead.
- **GPL-3.0 text not shipped.** The HDK notices carry the LGPL-3.0 text of Verilator; the GPL-3.0 text that it incorporates by
  reference is not in the Verilator 5.032 source tree and is not shipped (stated in the HDK's own README).
- **Reference IP only.** The HDK is the reference Cortex-M55 plus APB3 IP and memory map, not a user SoC.
- **Same-user trust.** The sandbox is a network and lifetime boundary, not confidentiality against your own account.
- **Windows** is not run.

## 15. Quick reference of codes you will meet

| Code | Meaning, remedy |
| --- | --- |
| `DX_NOT_CONFIGURED`, `DX_UNAVAILABLE` | The launcher has no developer lane, or it is unavailable; read `xverse-dx doctor` and the launcher's stderr. |
| `DX_CREDENTIAL_MISSING`, `DX_CREDENTIAL_UNSAFE`, `DX_AUTH_FAILED` | Start the launcher with `--local-client`, or point `--local-client-dir` at its credential directory. |
| `DX_STUDIO_UNVERIFIED` | The listener did not prove it is the launcher that wrote the credential; no credential was sent. |
| `RTL_DEV_OWNER_RECOVERY_REQUIRED`, `RTL_DEV_RUN_ROOT_FULL` | Restart the launcher (a new runtime root is used). |
| `RTL_DEV_SESSION_PATH_BUSY` | Another session of this workspace is still tearing down: `xverse-dx stop`. |
| `DX_ATTACH_PATH_MISMATCH` | `xverse-dx retarget --write`. |
| `DX_WORKSPACE_BUSY` | Another `xverse-dx` command holds the workspace lock for more than 20 s. |
| `DX_FIRMWARE_STORE_FULL` | `xverse-dx maintenance firmware-prune`. |
