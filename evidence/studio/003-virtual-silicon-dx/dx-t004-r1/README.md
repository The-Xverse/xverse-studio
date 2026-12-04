# DX-T004 successor r1 evidence — Studio DX package (launcher, router, credential, sign-in, enrollment, admission, projection)

Supersedes [`../dx-t004/`](../dx-t004/README.md) (r0, candidate `b8041983`). Successor r1 = erratum E-3 (platform
`99cc13e6d`: `debug-readiness.schema.json` `runtimeRootName` pattern `^l-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$`, the
`runtime-roots.md` §2 grammar; Studio byte copy updated; DP-03 validates the complete projection) and the reviewed
DX-T003 r3 HDK at the `DX_HDK` path. Before the commit, the HDK-dependent groups (PH, E, DP, FR, LA-03) plus SCH,
BD, SC and RC were run on the edited tree: 88 passed, 0 failed, 0 skipped (pre-commit check, not evidence); the
whole done-condition set below then ran once on the clean commit.

Canonical task: `xverse-platform/specs/025-virtual-silicon-dx/tasks.md` § DX-T004 (Studio allocation
`specs/003-virtual-silicon-dx/`). Status: **implemented; pending independent review** (Astra/high review of the
launcher, credential and sign-in is required by the task). This evidence is exploratory verification of the exact
candidate below; it is not acceptance (all DX-AC remain NOT_RUN until DX-T009).

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `0a572cddf8feee9b24a6a53a1b6ca6386e80ab1f` (branch `feature/virtual-silicon-dx`) |
| DX-T004 commits | `7d5c8d25` step 0 record; `5696d47c` package + pyproject; `b8041983` tests; `c1cd629a` r0 evidence; `0a572cdd` successor r1 (E-3 schema copy, DP-03) |
| Studio base | `ed193be7bfc261cb9b9dd70bedd66e8786f447ed` (M1 code `d2f11311…`); DX-T003 Studio records `edc92ca0`, `3dca0676`, `f0239565` (another task) |
| Platform DX worktree HEAD at the run | `99cc13e6dd7b91e3b046566348145673bb714e2a` (erratum E-3; contracts read from `DX_PLATFORM_CONTRACTS`; HDK below) |
| Platform 024 worktree HEAD (bundles) | `7b8234674ff04325be0e7ac14a2e2393cac2b241` |
| HDK used (`DX_HDK`) | reviewed DX-T003 r3 HDK, manifest `sha256:08262d0a74e3036cb10501e27951c8428895ea797b9bc471bc3ad1d9835f8eb6`, `platformRevision` `3057ef029`; trust candidate `sha256:5dfc0949…b2da` |
| Studio platform pin | `PLATFORM_REVISION` `ba3439a7fe110c818aa370f5477dd4f07aeae45c` (unchanged) |
| Run window (UTC) | 2026-11-28T21:33:49Z – 21:49:08Z; tree clean at start; after the run the only change was the untracked `../dx-t004/SUPERSEDED.md` written by this evidence task during the run (no product or test file) |

## Step 0
`../dx-t004-pre-dx-formal-identity.json` (committed in `7d5c8d25` before any DX file existed): formal
`implementationDigest` `sha256:9009702edf78351d7c5049abcba2e2f6c695197ee163748fee676bb7c881175a` over 262 files.
FP-02 (1) re-computes it on the candidate: equal. BD-01: `git diff --quiet ed193be7 -- services/studio-api/src/xverse_studio` clean.

## Test environment
A file outside all repositories (`$VSDX_ROOT/dx-test-env.sh`) sources the toolchain `env.sh` and exports, with
absolute paths: `RENODE_ROOT`, `RVI_ROOT`, `VERILATOR_SRC`, `RTL_BUNDLE`, `RTL_TRUST_CANDIDATE`, `DX_HDK`,
`DX_HDK_TRUST`, `DX_BWRAP`, `DX_PLATFORM_CONTRACTS`, `DX_SAMPLE_WORKSPACE`, `XDG_RUNTIME_DIR`, and
`RTL_BUNDLE_M2` (unused before DX-T010). A missing variable fails the test that names it. Host paths are not
recorded here. Tool versions and input hashes: `tool-identity.json`.

## Commands
`commands.sh` (sanitized copy of the run script): `uv lock --check --offline` (exit 0, `uv-lock-check.log`), then
`pytest -p no:cacheprovider -rA -v --junitxml junit.xml` over the eleven DX-T004 test files with
`PYTHONDONTWRITEBYTECODE=1` and `DX_LC16_SECONDS=600` (the contract duration). Packaging: `uv sync --frozen`
(offline, from cache) installed `xverse-studio-dx` and `xverse-dx`; `uv.lock` is unchanged.

## Results (exit 0; none skipped)

| Group | Cases | Passed | Failed | Skipped |
| --- | --- | --- | --- | --- |
| LA (LA-01…LA-10, LA-12, LA-13) | 20 | 20 | 0 | 0 |
| BD (BD-01…BD-04) | 4 | 4 | 0 | 0 |
| CN (CN-01…CN-11) | 11 | 11 | 0 | 0 |
| SC (SC-01, SC-02 ×10 routes, SC-03) | 12 | 12 | 0 | 0 |
| SCH (SCH-01 ×6 schemas) | 6 | 6 | 0 | 0 |
| RC (RC-01) | 1 | 1 | 0 | 0 |
| LC (LC-01…LC-14, LC-16…LC-25) | 24 | 24 | 0 | 0 |
| PH (PH-01…PH-22) | 24 | 24 | 0 | 0 |
| E (E-01…E-24) | 24 | 24 | 0 | 0 |
| FR (FR-01…FR-06, FR-08) | 7 | 7 | 0 | 0 |
| DP (DP-01…DP-07) | 9 | 9 | 0 | 0 |
| FP (FP-01, FP-02, FP-04) | 3 | 3 | 0 | 0 |
| **Total** | **145** | **145** | **0** | **0** |

Notable facts from the log: LC-16 polled 600 s (11 158 requests, 291 credential re-reads across ~1 s rotations,
no `DX_AUTH_FAILED`); FP-01 ran the five unchanged formal files as a subprocess: 274 passed, 0 skipped; FP-02
phase A completed one native formal `poll-and-irq` run, and the `xverse-studio-dx` relaunch (formal + `--dx-*` +
`--local-client`) reproduced the phase-A formal `installationDigest`/`implementationDigest` and the phase-B
readiness facts (024 post-restart fence `RTL_OWNER_RECOVERY_REQUIRED`/`OWNER_UNAVAILABLE`) exactly.
Done condition: LA/BD/CN/SC/SCH/RC/LC/PH/E/FR/DP/FP-01/02/04 pass, none skipped; `uv lock --check` passes. **Met.**

## Decisions (autonomous, per the user's instruction)
1. Dev `implementationDigest` = H(C({`xverse.rtl-dev-provider-implementation/1.0`, providerId, providerVersion,
   PLATFORM_REVISION, `implementation_files` over `studio-dx/` + the three formal roles})).
2. Dev `installationDigest` (identity v2) = H(C({implementation, HDK id/version/manifest/model, trusted runtime,
   reviewed platform digests, contractRef})); policy bytes, trust bytes, host paths, root name and launcher id
   excluded (PH-04); `policyDigest` and `hdkTrustBytesDigest` are frozen per run instead.
3. Provider callbacks read Studio records through a separate read-only SQLite connection (Studio calls readiness
   inside the open `Runs.start` write transaction; a nested `Store.tx()` would wait).
4. Firmware-retention apply recomputes the plan state outside Studio's write transaction (it reads projects); a
   replay of an already applied key returns the stored outcome first; byte removals follow the commit.
5. Sandbox (`bwrap`) checks belong to enrollment step (a) (policy), so a policy-or-sandbox error wins (PH-22).
6. The offline modes `--dx-prune-runtime-roots`/`--dx-settle-dead-dev-runs` are consumed and prefix-checked but
   refused until DX-T006 implements them.
7. Ctrl+C accounting: during serving, uvicorn's own `Server.handle_exit` is wrapped (DX-internal; no Studio
   change) to count presses, so a second press that lands after a quick graceful stop does not abandon
   `dx_close`; once a signal-driven exit is decided, late signals cannot change the exit status (LA-08: 130).
8. `read_retained` locates sources across per-launch and pruned roots; reading an existing source's integrity
   arrives with the DX-T006 writer (no source can exist before it).
9. `install_from_launcher` takes `launcher_instance_id` (hdk.md §7; tasks.md omitted it).
10. Problem details `reason`/`rule` are carried in a `details` object of Studio's problem body.
11. The per-launch root parent `platform-runtime/` must be a real directory owned by the user (it may be shared
    with the formal lane); the dev parent and roots are 0700.

## Deviations (minimal; intent preserved)
- **SC-03**: on a plain `xverse-studio` app, GET `/api/v1/dx/*` answers 404 (catch-all) while a mutation finds no
  route and answers 405 (the only match is the GET-only catch-all). The test asserts both and that no DX path is
  registered.
- **Contract defect (projection schema) — closed by E-3 in r1**: `debug-readiness.schema.json` `runtimeRootName` pattern
  `^[a-z0-9][a-z0-9-]{0,31}$` cannot match the root names `l-YYYYmmddTHHMMSSZ-<8 hex>` that `runtime-roots.md` §2
  mandates (uppercase `T`/`Z`; the `dxStatus` schema matches them). The projection carries the exact name; Resolved in
  r1 by erratum E-3; DP-03 now validates the complete projection.
- **LC-12**: the CLI session's CSRF value is part of Studio's ordinary session record in `studio.sqlite` (as for
  browser sessions); the test asserts the cookie secret is absent from the backup, no `local-client.json` is
  present and the issued list holds digest entries only.
- **LC-19**: the contract states the script's behavior, not its literal text; the test compares the served script
  with the module constant and checks every required behavior fragment.
- **LA-09** uses the event stream of a running `studio.reference` run (a dispatch-refused dev run has no journal;
  its stream answers 503). **LA-02/LA-04**: plain `xverse-studio` exits −15 after a graceful SIGTERM (it re-raises
  the signal); the DX launcher's 0 is asserted.

## Limitations and open issues
- No dev owner yet (DX-T006): every dev dispatch is refused `RTL_DEV_INSTALLATION_UNAVAILABLE` before acquisition;
  status `devClaims`, `ownerState`, `pauseQualification` are `null`; no Renode/bwrap session was started.
- Platform DX-T003 successors were committed concurrently by another task; this r1 evidence is bound to the
  reviewed r3 HDK (manifest `sha256:08262d0a…`). Any later HDK rebuild requires re-running PH/E/DP/FR/LA-03.
- Independent review not yet performed; findings must be recorded before repairs (successor candidate, re-run).

## Files
`README.md`, `commands.sh`, `results.json`, `tool-identity.json`, `junit.xml`, `pytest.log`, `uv-lock-check.log`
(sanitized: host paths, user and host names replaced by variable names/placeholders), `SHA256SUMS`.
