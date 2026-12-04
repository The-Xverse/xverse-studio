# Studio 003 plan — allocation of canonical 025 (successor 5)

Canonical authority: `xverse-platform/specs/025-virtual-silicon-dx/design.md` (sections cited as §N). This plan maps Studio modules to that design; it introduces no requirement, contract or decision. If it disagrees with the canonical documents, they win.

## 1. Module map (`SDX/` = `services/studio-api/src/xverse_studio_dx/`, `DEV/` = `SDX/provider/`)

| Studio module | Canonical section / contract | Task |
| --- | --- | --- |
| `SDX/launcher.py` (`xverse-studio-dx`: hand-off of all non-DX arguments to the unchanged `xverse-studio` launcher, `create_app`/`uvicorn.run` injection, signal handling; `--dx-*`, `--local-client`, `--local-client-dir`, `--formal-disposable-root`, offline `--dx-prune-runtime-roots`), `SDX/api.py` (`install_dx`, DX router mounted before the web catch-all) | §7.2, §7.6 | DX-T004; DX-T006 adds the `--dx-prune-runtime-roots` mode and `dx_close` |
| `SDX/local_client.py` | §7.3; `local-client-credential.md` | DX-T004 |
| `SDX/reference_contract.py`, `SDX/schemas/*.schema.json` (byte copies of the canonical schemas) | §7.4; `hdk.md`, all `*.schema.json` | DX-T004 |
| `DEV/{__init__,policy,hdk,firmware,dev_xdl,preparation,adapter}.py`, `DEV/evidence.py` (projection) | §7.1, §7.4, §7.6; `hdk.md` §7, `dev-policy.schema.json`, `elf-admission.md`, `dev-xdl.md`, `evidence-dev.md` §4 | DX-T004 |
| `DEV/roots.py` (creation DX-T004; inventory/prune DX-T006), `DEV/{owner,session,sandbox,session_templates,qualification}.py`, evidence writer | §7.7–§7.10; `runtime-roots.md`, `debug-session.md` §3–§10, `evidence-dev.md` | DX-T006 (DX-T009/DX-T010 may edit only `PAUSE_QUALIFICATION`) |
| `SDX/cli/{__init__,main,client,workspace}.py`; console script `xverse-dx` | §7.5; `cli.md`, `cli-output.schema.json` | DX-T005 |
| `SDX/cli/ide.py` | `ide-templates.md` | DX-T007 |
| `SDX/cli/junit.py` | §7.12; `junit-mapping.md` | DX-T010 |
| `apps/studio-web/src/features/hardware/{DeveloperSessionPanel.tsx,dxApi.ts}` (new), `{HardwareVerificationPanel.tsx,hardware.css}`, `apps/studio-web/src/app/App.tsx` | §7.11; `evidence-dev.md` §4 | DX-T008 |
| `services/studio-api/pyproject.toml` (wheel packages + two console scripts; dependencies unchanged) | §2.3 | DX-T004 |

Exact paths and actions: the Studio projection of the canonical `implementation-files.json` (62 Studio paths), listed per task in [tasks.md](tasks.md).

## 2. Reuse of existing Studio code
Import-only, from the formal provider at the final M1 base (canonical §3.2, §7.10): pure helpers of `installation` and `execution` and `evidence.studio_baseline`, with formal codes mapped to `RTL_DEV_*` by `session.dev_code`. Identity-carrying formal classes (`ClaimLedger`, `StudioReport`, `RuntimeRouter`, `RenodeRun`, `RunDriver`, `classify`) are **not** reused; dev equivalents are specified in canonical `contracts/debug-session.md` §10. Generic Studio pieces reused unchanged through public calls: `create_app`, `Runs.start/command/read`, `Store.idempotent`, `Projects.create/mutate` with `If-Match`, preflight, SSE/resync, `RunControls`, retention service (dev run records). `scripts/check_architecture.py` is not changed; the DX package's own boundary test is `tests/contract/test_dx_boundaries.py`.

## 3. User flow
Canonical §4.1 (operator one-time setup, developer per-workspace setup, per-F5 loop, restarts without maintenance, offline pruning, retarget). Formal verification stays a separate formal project; no UI control converts a developer project or run. A browser without a session shows the existing sign-in; `xverse-dx studio --open` signs it in through the one-use exchange of canonical D-DX08 (the CLI mints a sign-in token, never a session for the browser directly); one interactive instance per browser profile (canonical §7.3).

## 4. Regression scope
024 `contracts/linux-regression-selection.json` + 024/002 test files + all DX test files (canonical R-1); Windows-policy tests not run.

## 5. Open items with a Studio side
OI-8 (old dev roots accumulate until pruned), OI-10 (RSP filter under IronPython 2.7.12), OI-11 (private Studio seams; canary CN-01…CN-11), FU-1 (formal retirement surface: 024/002 amendment), FU-2 (settling stranded formal/Autoverse `unknown` runs: 002 amendment; dev runs are settled by DX's offline mode), FU-3 (duplicated runner logic), FU-4 (024/002 to run the seam canary) — canonical §16.
