# DX-T007 evidence — IDE templates, `ide-init` and `retarget`

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T007 (`contracts/ide-templates.md`,
`contracts/cli.md` §4/§5/§7). Status: **implemented; pending independent review**. Exploratory verification of the
exact candidate; not acceptance (DX-AC06 and all other DX-AC remain NOT_RUN; DX-AC07 needs live VS Code in DX-T009).
Run only after no pytest process of the STV-T010 acceptance suite (studio-002 worktree) was on the host.

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `7a49be7a699022c0a05261e9fbf38a5e0053905b` |
| Commits | `3776ca2b` `cli/ide.py`, `ide-init`, `retarget`, doctor task-path warning; `7a49be7a` tests (IT-01…IT-11, CL-31, CL-32, CL-02/CL-11/CL-12 updates) |
| Includes | DX-T005 successor r2 (`a9010a14`, `9d1433ea`, `b72b0824`; `../dx-t005-r2/`) |
| Platform DX worktree HEAD at the run | `707a75d67` (errata E-19, E-20) |
| Run window (UTC) | 2026-11-29T10:40:25Z – 11:41:56Z; tree clean before and after; surviving launchers 0; sign-in page removers left 0 |
| Scope | `tests/contract/test_dx_ide_templates.py` (IT) and `tests/contract/test_dx_cli.py` in full (CL-17/LC-16 at 600 s), plus every DX-T004 and DX-T006 test file (FP-01 274 formal tests included) as regression on the combined candidate |

## Done condition (IT-01…IT-11, CL-31, CL-32 pass, none skipped)

| Case | Stimulus → observation |
| --- | --- |
| IT-01 | empty workspace, `ide-init --write`: both `.vscode` files equal the contract templates rendered by the test; strict JSON; `applied:true`, `tasksMerged:false`; `config.json` valid (`workspaceConfig`), 0600; `.gitignore` `*\n` 0644; previews 0600 equal; digests recorded; project `ws (DX) <key>` |
| IT-02 | JSONC `launch.json`/`tasks.json`: SHA-256 unchanged; previews strict JSON; digests `null`; stderr warns (check skipped, files left unchanged) |
| IT-03 | none of `clientSecret`, cookie, CSRF, `svdFile`, `svdPath`, `rtos`, `graphConfig`, `"request": "launch"`, `monitor reset`, `loadFiles`, `flash` (case-insensitive) in the four generated files; `liveWatch.enabled == false`; `postAttachCommands` exactly the template's |
| IT-04 | label `build "fw" \ v1`: escaped (`\"`, `\\`), `dependsOn` round-trips |
| IT-05 | embedded constants byte-identical to the contract files |
| IT-06 | live MI on a real session of the reference ELF (`$RTL_BUNDLE/firmware.elf`, reset vector 0x5d) started by `xverse-dx debug`: generated `gdbTarget` = published socket path; `^connected`, frame `0x00000000`/`vectors` before `monitor start`; the three region commands and `monitor start` from the generated `postAttachCommands`; after `maintenance flush register-cache` PC = `0x5c` (Thumb bit shown: no; recorded, not asserted); `x/4wx 0x20000000` all zero; `xverse-dx stop` exit 0 |
| IT-07 | sample workspace copy, `--write --merge-tasks`: `tasks.json.before` = original (0600); merged = original tasks + the two `xverse-dx:` tasks, 2-space indent, final newline; `tasksMerged:true` |
| IT-08 ×2 | `--merge-tasks` on JSONC and on a strict file that already has an `xverse-dx:` task: exit 2 `DX_TASKS_JSON_UNSUPPORTED`; the workspace byte-identical, nothing created |
| IT-09 | strict `tasks.json` without the label: exit 2 `DX_BUILD_TASK_UNKNOWN`; nothing written |
| IT-10 | `PATH` without the venv: task `command` = absolute path of the venv console script (exists, executable) |
| IT-11 | launcher without `XDG_RUNTIME_DIR`: published base `/tmp/xverse-dx-<uid>`; `gdbTarget` = `config.json.socketPath` under it; no `${env:` |
| CL-31 | fixture HDK 1.1.0, same data root relaunched: `retarget --write` → one revision (`retargetHdk`), config `hdkVersion 1.1.0`, key kept, unmodified `launch.json`/`tasks.json` regenerated; a second `retarget --write` changes nothing; `run` exit 0 with the reference observation |
| CL-32 | new data root (launcher with the `/tmp` base): without `--new-project` exit 3 `DX_RETARGET_CONFLICT`; plan-only run writes nothing and creates no project; `--write --new-project` creates the project, updates `dataDir`/`projectId`/`socketPath`, keeps the user-modified `launch.json` byte-identical and writes its preview with the new `gdbTarget` (stderr names the line) |

## Results (exit 1; DX-T007 14/14 passed; session 414 passed, 1 failed, 0 skipped) — `results.json`, `junit.xml`
DX-T007's own cases: **14 of 14 passed, none skipped** — IT 12 (IT-01…IT-11, IT-08 ×2) and CL-31, CL-32.
Whole session: 415 cases, 414 passed, **1 failed** (DX-T006 RR-01, see below), 0 skipped; `pytest` exit 1.
`test_dx_cli.py` 62/62 (CL 37 incl. CL-31/CL-32, static 2, LC 2, successor 21); every other DX-T004/DX-T006 file
passed except RR-01. CL-17: 6 140 `xverse-dx status` calls over 600 s across rotation; LC-16 (CLI client) 7 381
requests / 202 re-reads; LC-16 (DX-T004 fixture) 11 042 requests / 285 re-reads. `stv-overlap.log` is empty: no
STV-T010 pytest process ran during the window.

**RR-01 (DX-T006, unchanged files)** failed once: the first launch's run ended `startup-timeout` instead of
`run-completed` (Renode start-up exceeded the provider's bound while the host was loaded — load average about 25
over 5 min at the end of the run, other host workloads included). DX-T007 changes only `SDX/cli/*` and tests; the
provider, launcher and session code are byte-identical to the DX-T006 r2 candidate. Supplementary re-run on the same
clean candidate (`rerun-rr/`, 2026-11-29T11:42Z): `tests/contract/test_dx_roots.py` 19 passed, 0 failed, 0 skipped,
RR-01 included. The failed case is not hidden: the full session's evidence stays as recorded (exit 1); RR-01's
start-up bound under host load is reported as an open item for DX-T006/DX-T009, not repaired here.

## Deviations and decisions (erratum E-20, platform `e480db3a3`)
- IT-06 uses the M0 bundle's reference ELF, the ELF whose PC the case names; the sample firmware's reset vector is
  0x65 (observed PC 0x64 in a pre-run), so "the reference ELF" cannot mean the sample build.
- `{{XVERSE_DX}}` from `argv[0]` only when it is named `xverse-dx` (else `which`); a substituted value containing `{{`
  is exit 2; strict JSON of another shape is treated like JSONC; `--merge-tasks` without `--write` only checks.
- `retarget` file actions: `regenerated` whenever the file equals its recorded digest (rewritten even if the bytes
  do not change), `preview` otherwise (also when absent); without `--write` neither files nor Studio change and the
  planned project creation/HDK retarget is reported. Other decisions: E-20 (1)–(10).
- CL-31's HDK 1.1.0 is a copy of the reference HDK with only the manifest `version` changed (own trust record and
  policy entry); CL-32's second root is a launcher started without `XDG_RUNTIME_DIR` so that `socketPath` changes.

## History (not passing evidence)
Targeted pre-runs on the uncommitted DX-T007 tree (no evidence retained): IT-06 failed once with PC 0x64 because it
ran the sample firmware (repaired: reference ELF); the frame assertion was widened to the frame record anywhere in
the `-target-select` output. These pre-runs (about 10:10–10:14 UTC) overlapped the start of an STV-T010 pytest
session that began at 10:10:09 UTC, after the quiet-host check; recorded as a process deviation. While this README was being
written (about 11:43 UTC, after the run), a shell quoting error started a bare `pytest` in the worktree, which
stopped at once on an import error (no test collected, no process left).

## Limitations
- Independent review pending. DX-AC06 is evidenced by IT-01…IT-11 only on this host; DX-AC07 (real VS Code F5 with
  Cortex-Debug 1.12.1) is DX-T009. Flatpak/Snap VS Code packagings are untested (ide-templates.md §2).
- Logs sanitized (paths, user name); run, launcher and workspace IDs are random.

## Files
`README.md`, `commands.sh`, `results.json`, `tool-identity.json`, `junit.xml`, `pytest.log`, `uv-lock-check.log`,
`stv-overlap.log`, `rerun-rr/` (`commands.sh`, `results.json`, `junit.xml`, `pytest.log`,
`tool-identity.json`), `SHA256SUMS`.
