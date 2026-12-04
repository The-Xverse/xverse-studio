# DX-T005 successor r2 evidence — repairs of review round 2

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T005. Status: **successor r2 implemented;
pending focused re-review**. Review input: `dx-t005-review-round2.md` (A DX-T005 r1 0/0/7: X5R2-01…X5R2-07; B and C
acceptable). Exploratory verification of the exact candidate; not acceptance (all DX-AC remain NOT_RUN). Run only
after no pytest process of the STV-T010 acceptance suite (studio-002 worktree) was left on the host.

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `b72b08247ccf3e300a3da81bb7e4e3b6ea0eb299` |
| Commits | `a9010a14` CLI repairs (X5R2-01…06); `9d1433ea` tests (X5R2-07); `b72b0824` test fix after the targeted pre-run |
| Platform DX worktree HEAD at the run | `e480db3a3` (errata E-19 for this successor, E-20 for DX-T007) |
| Run window (UTC) | 2026-11-29T09:45:24Z – 10:09:23Z; tree clean before and after; surviving launchers 0; sign-in page removers left 0 |
| Scope | `tests/contract/test_dx_cli.py` in full (CL-17 and LC-16 at 600 s). The repairs touch only `SDX/cli/{client,main,workspace}.py`; no DX-T004/DX-T006 file changed since `dx-t005-r1/`, whose 341 DX-T004/DX-T006 cases stand for those files. The full DX suite is re-run on the DX-T007 candidate (`../dx-t007/`). |

## Repairs (finding → change → test) — erratum E-19

| Finding | Change | Tests |
| --- | --- | --- |
| X5R2-01 | The identity proof binds its TCP connection: one persistent HTTP/1.1 connection (`auto_open = 0`, no implicit reconnect); every authenticated request is sent on the proved connection; transport error, peer-closed/readable socket, > 2 s idle (below uvicorn's 5 s keep-alive) or an identity change end it and the next request proves a new connection first. Chosen over "clear the cached proof on a transport error", which leaves a launcher that died *between* requests uncovered. | `test_r2_x5r2_01_proof_binds_the_connection_*` (listener swapped after a close: impostor gets only the challenge), `…_transport_error_drops_the_proof_*` (swap after a dropped response), `…_idle_and_peer_closed_*`, `…_cli_stop_retry_*` (every relayed request sat on a connection that had just been proved); the relay now speaks keep-alive and records the connection of each proof and request |
| X5R2-02 | Published bwrap path (and gdb path) must be absolute; resolved once, checked, opened `O_NOFOLLOW`, inode compared, executed through `/proc/self/fd/N` | `test_r2_x5r2_02_doctor_executes_exactly_the_checked_bwrap_across_a_symlink_swap`, `…_gdb_probe_executes_the_checked_file_and_refuses_a_replaced_one`, `…_root_owned_rules_for_links_and_group_writable_parents` |
| X5R2-03 | Group-writable components trusted only for the user's own private group (no other member, no other account with it as primary group) | `test_r2_x5r2_03_gdb_trust_rules` (inside workspace, private/shared group, other-writable, `group_is_private` with substituted databases) |
| X5R2-04 | Page not deleted on its first read; detached remover deletes it at token expiry (≤ 120 s) or on SIGTERM; argv holds no URL/token; base = private runtime dir, else sticky/private `$TMPDIR`/`/tmp`/`/var/tmp`, never the cwd; directory-descriptor operations; path always printed. **Deviation:** "delete after a sign-in observed via the launcher" needs a route the contract does not have (erratum candidate in E-19). | CL-33 (page survives the stand-in browser's read, removed at shortened expiry), `test_r2_x5r2_04_page_survives_reads_without_a_browser_*` (no GUI: `opened:false`, path printed, three reads, SIGTERM removal), `…_opener_argv_and_page_base_selection` |
| X5R2-05 | Proof must be 64 lowercase hex before the constant-time compare (on ASCII bytes) | `test_r2_x5r2_05_a_malformed_proof_is_unverified` ×5 (non-ASCII, uppercase, integer, null, 63 hex) |
| X5R2-06 | Ownership of the per-worktree and common git directories; `status`/`diff` with `--ignore-submodules=all`; E-18 residual withdrawn | `test_r2_x5r2_06_source_facts_driver_guard_submodules_and_linked_worktrees` (driver config, submodule driver, linked-worktree common config, common dir not owned, `GIT_CEILING_DIRECTORIES`); no test driver ever ran |
| X5R2-07 | Test gaps | the 16 `test_r2_*` cases above |

## Results (exit 0; 60 passed, 0 failed, 0 skipped) — `results.json`, `junit.xml`
CL 35 (incl. CL-22 ×2, CL-23 ×3), CL-STATIC 2, LC-08/LC-16 via the CLI client 2, successor cases 21 (r1 5, r2 16).
CL-17: 5 605 `xverse-dx status` subprocesses over 600 s across a rotation about every second, all exit 0. LC-16
(CLI client): 10 436 requests over 600 s, 276 credential re-reads. Real Renode/Verilator sessions wherever a case
needs one; CL-09 with real launcher subprocesses.

## History (not passing evidence)
A targeted pre-run on `9d1433ea` (no evidence retained) failed one case: the second relay rule of
`test_r2_x5r2_01_transport_error_*` used `nth=2`, but a new rule counts its own matches; repaired in `b72b0824`.

## Dispositions without a product change
- X5R2-05 second part: the `DX_NOT_CONFIGURED` branch of `dx_status` is kept as a defence; with a credential a
  Studio without DX routes is reported `DX_STUDIO_UNVERIFIED`, whose message now names that case (E-19).
- E-18 residual for drivers "configured otherwise (e.g. system-wide)" withdrawn (system/global config are off).

## Limitations
- Focused re-review pending. A confined browser (e.g. snap) may not read the runtime directory; the printed path
  allows manual opening; DX-T008 UI-11 adds the real-browser check. The page lives until token expiry (≤ 120 s)
  unless its remover is signalled; the remover is a detached `python -I` process of the same user.
- Logs sanitized (paths, user name); run, launcher and workspace IDs are random.

## Files
`README.md`, `commands.sh`, `results.json`, `tool-identity.json`, `junit.xml`, `pytest.log`, `uv-lock-check.log`,
`SHA256SUMS`. Supersedes `../dx-t005-r1/` for DX-T005 (see its `SUPERSEDED.md`).
