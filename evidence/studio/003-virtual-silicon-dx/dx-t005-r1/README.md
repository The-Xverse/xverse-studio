# DX-T005 successor r1 evidence — repairs of review round 1 (with DX-T004 r4 and DX-T006 r2)

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T005. Status: **successor r1 implemented;
pending focused re-review**. Review input: `dx-t005-review-round1.md` (A DX-T005 0/2/9, B DX-T004 r3 0/0/1,
C DX-T006 r1 0/0/3) and the coordinator's decisions for X5-01/X5-02. Exploratory verification of the exact
candidate; not acceptance (all DX-AC remain NOT_RUN). Run only after the STV-T010 idle-host flag existed.

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `3baba3178f164df2d09477271bcde9d9ce2125a2` |
| Commits | `c2ec62a0` identity proof + issued-list lock (DX-T005 r1 / DX-T004 r4); `07628360` DX-T006 r2; `807bb5f4` CLI repairs; `92c14c79` tests; `a244e138` doctor gdb trust, CL-12 serverKey; `3baba317` prefix patterns and test fixes after the first targeted run |
| Platform DX worktree HEAD at the run | `d82ea9d67` (erratum E-18, `cli.md` §3.1 rows, allowlist amendments) |
| Run window (UTC) | 2026-11-29T07:50:44Z – 08:53:53Z; tree clean before and after; surviving launchers: 0 |

## Repairs (finding → change → test)

| Finding | Change | Test |
| --- | --- | --- |
| X5-01 Major | `studio --open` writes a one-shot 0600 page (fresh 0700 directory under `$XDG_RUNTIME_DIR`) that redirects to the fragment URL; only its `file://` path reaches the detached opener; deleted after the first load (≤ 120 s) | CL-11/CL-12 capture the opener's whole argv (path only; no token, no sign-in URL); CL-33 checks modes, deletion and the URL inside the page |
| X5-02 Major | credential 2.1 `serverKey`; `GET /dx/identity` HMAC proof verified before any cookie/CSRF is sent (`DX_STUDIO_UNVERIFIED`); doctor runs bwrap only when root-owned along the whole path | `test_r1_x5_02_impostor_*` (squatter gets no cookie/CSRF, runs nothing, every command exit 4), `test_r1_x5_02_doctor_never_runs_*`, `test_r5_identity_*` (2) |
| X5-03 | git: owner check of the git dir; filter/diff/merge drivers or includes → commit only; `GIT_CEILING_DIRECTORIES` kept; gdb probe only outside the workspace from trusted directories | code; E-18 records the residual |
| X5-04 | `Cancelled` is a `BaseException`; stop signals ignored once the outcome is decided | CL-22 ×2 (SIGINT, SIGTERM) |
| X5-05 | doctor aggregate exit 4; invalid config reported only under `workspace` | `test_r1_x5_05_*` |
| X5-06 | full matches for every closed pattern | `test_r1_x5_06_*` |
| X5-07 | `DX_STUDIO_UNVERIFIED`, `DX_STORE_UNAVAILABLE` exit 4, `DX_STARTUP_REFUSED` informational; `sources.md` scanned | `test_code_table_is_total` |
| X5-08 | E-18 records decisions 1–6 and harness D1–D4; allowlist amended | records |
| X5-09 | opener started detached, never waited for | CL-11 |
| X5-10 | unlocked readers never delete documents; symlinked lock → `DX_CONFIG_UNSAFE`; bounded page scan; explicit write checks | code |
| X5-11 | SIGTERM, double-401, doctor fail paths, opener argv, CL-19 exit 0 | listed cases |
| X4R3-01 | issued-list read-modify-write under `dx/local-client-issued.lock` across processes | `test_r5_issued_list_updates_are_serialized_*` |
| X6R2-01 | attach publication flags under the forwarder lock; `attached` never after `detached` | `test_r2_x6r2_01_*`, MM/NS/IS natively |
| X6R2-02 | failed history write after removals reports them (exit 4) | `test_r2_x6r2_02_*` |
| X6R2-03 | out-of-range MMIO value refused before rendering with `RTL_DEV_POLICY_LIMIT` | `test_r2_x6r2_03_*` |

## Results (exit 0; 385 passed, 0 failed, 0 skipped) — `results.json`, `junit.xml`
DX-T005: 44 cases (CL 35 incl. CL-22 ×2 and CL-23 ×3; LC-08/LC-16 via the CLI client 2, LC-16 600 s with 286
re-reads; code table and stdlib imports 2; successor cases 5). CL-17: 7 550 `xverse-dx status` subprocesses over
600 s across a rotation every ~1 s, all exit 0. DX-T004/DX-T006 re-run on the candidate: 341 cases incl. the r4/r2
additions (identity ×2, list lock, prune history, MMIO render, attach ordering), FP-01 274 formal tests, LC-16
600 s (DX-T004 fixture). Real Renode/Verilator sessions wherever a case needs one (as in `../dx-t005/`), real
launcher subprocesses for CL-09 and the DX-T004/T006 native groups.

## History (not passing evidence)
A targeted pre-run on `a244e138` (no evidence retained) failed: the `^/` prefix rules became exact under full
matching (every config refused) and three test assertions were wrong (SC-01 count, CL-33 unpacking, a newline case
that the schema itself admits); repaired in `3baba317`.

## Limitations
- Focused re-review pending. A browser confined from the runtime directory (e.g. some snap packages) cannot load
  the page; DX-T008 (UI-11) adds the real-browser check of this path; `hidepid=2` is recommended host hardening.
- Filter drivers configured outside the repository (e.g. system-wide) are not detected (E-18).
- Logs sanitized (paths, user name); run, launcher and workspace IDs are random.

## Files
`README.md`, `commands.sh`, `results.json`, `tool-identity.json`, `junit.xml`, `pytest.log`, `uv-lock-check.log`,
`SHA256SUMS`. Supersedes `../dx-t005/` (see its `SUPERSEDED.md`); for DX-T004 and DX-T006 this run is the current
re-run evidence after `../dx-t004-r3/` and `../dx-t006-r1/`.
