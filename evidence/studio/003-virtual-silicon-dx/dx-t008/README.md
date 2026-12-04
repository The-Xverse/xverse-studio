# DX-T008 evidence — Studio UI (frontend only)

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T008 (`design.md` §7.11, `contracts/debug-readiness.schema.json`,
`contracts/cli-output.schema.json#/$defs/dxStatus`, `contracts/local-client-credential.md` §6, E-17…E-19). Status: **implemented;
pending independent review** (Terra visual review and the reviewer named in tasks.md). Exploratory verification of the exact candidate;
not acceptance (DX-AC05 and every other DX-AC remain NOT_RUN).

## Candidate and bases

| Item | Value |
| --- | --- |
| Studio candidate (tests run on this clean commit) | `200e2f13240602ff03af594d48abeed267471440` |
| Commits | `5eb9c0d3` panel, typed client, lane routing, deep link (`DeveloperSessionPanel.tsx`, `dxApi.ts`, `HardwareVerificationPanel.tsx`, `hardware.css`, `App.tsx`); `200e2f13` tests (`tests/e2e/developer-session.spec.ts`, `tests/contract/test_dx_ui_types.py`) |
| Includes | DX-T007 (`3776ca2b`, `7a49be7a`) and every earlier DX task; no backend file changed (`git diff b36723e4..200e2f13 --stat` touches only the seven DX-T008 files) |
| Platform DX worktree HEAD at the run | `5e3f388dc` (decisions recorded afterwards as erratum E-21) |
| Platform 024 worktree HEAD at the run | `c3b6d765` |
| Run window (UTC) | 2026-11-29T13:35:41Z – 13:39:05Z; Studio tree clean before and after (`studio-status*.txt` empty in `results.json`) |
| Commit identity | Studio commits of this task use `sim <sim@localhost>` (E-21 (6)) |

## Done condition (all passed, none skipped)

| Step | Result | Files |
| --- | --- | --- |
| `npm run typecheck` | exit 0 | `typecheck.log`, `typecheck.exit` |
| `npm run build` | exit 0 (bundle digests `dist-SHA256SUMS`) | `build.log`, `build.exit` |
| UI-10 `tests/contract/test_dx_ui_types.py` | 4 passed, 0 failed, 0 skipped | `ui10-junit.xml`, `ui10-pytest.log` |
| `npm run test:e2e -- tests/e2e/developer-session.spec.ts` | 6 passed, 0 failed, 0 skipped (UI-01…UI-09, UI-11) | `developer-session-e2e.log`, `developer-session-report.json` |
| UI-07 non-regression `tests/e2e/hardware-verification.spec.ts` (unchanged file) | 13 passed, 0 failed, 0 skipped (real native formal runs) | `hardware-verification-e2e.log`, `hardware-verification-report.json` |

| Case | Stimulus → observation (real backend; nothing fabricated) |
| --- | --- |
| UI-11 | fresh browser context without a cookie; `xverse-dx studio --open --json` with `BROWSER` = a capturing stand-in → opener argv is only a `file://` page path (no token); the page's `/dx/sign-in#<43>` URL is opened in headless Chromium: document has Studio's CSP (`script-src 'self'`), `/dx/sign-in.js` 200 `text/javascript`, no CSP violation or page error in the console, exactly one `POST /dx/sign-in` with `Origin: http://127.0.0.1:<port>` answered 204, the address bar is `/` without the token or `#`, `GET /api/v1/session` from the page 200, Studio home visible; the same URL in a new context shows "This sign-in link is invalid or expired; run `xverse-dx studio --open` again." and sets no cookie |
| UI-01 | `xverse-dx run` then the CLI's `studio` link (`/?project=&run=`): project selected, Deployment view, the run's row `aria-current`, parameters removed from the address; no further run created |
| UI-02 | "Developer lane · exploratory · no verdict" badge; no column header matches `verdict`/`assessment` |
| UI-03 | runId, projectId, snapshotId, kind, state, stop reason, cleanup, firmware SHA-256/admission/size, HDK id/version/manifest/model/installation digests, owner generation, runtime root, requested/observed debug state, refused MMIO reads, evidence facts and the four mailbox words equal `xverse-dx status --run-id <run> --json` (`{0x600d600d,1,0x23456789,8}`) |
| UI-04 | `xverse-dx debug`: panel `attach-allowed` / `listening`, CPU state "not observed by Studio", the published socket; a real `arm-none-eabi-gdb` (regions, `-target-select extended-remote <socket>`, `^connected`) → panel `attached` |
| UI-06 | the connected run event stream is cut by a test-side fetch wrapper and every reconnection is refused; reload → the same run selected and shown (`attached`), still one run record |
| UI-05 | Stop reached by Tab and activated with Enter → panel `stopped` / `released` / `user-stop`, Stop disabled; `xverse-dx status --run-id` agrees |
| UI-07 | in the dev launcher, the "M55 + RTL reference" example renders the unchanged formal panel; no lane badge, no developer panel; plus the full unchanged `hardware-verification.spec.ts` (13 cases) |
| UI-08 | unknown project, another project with this project's run, unknown run, malformed run ID: notice "The link names a project or session that is not available on this Studio; nothing was selected.", address `/`, home view, `studio.projectId`/`studio.lastRun` unset |
| UI-09 | run session: refused MMIO reads, remaining claims "`<remaining>` of 128" of the current root, owner `available`, pause-qualification modes and stranded-run count equal `GET /api/v1/dx/status`; second dev launcher whose runtime root's `owner-claims.json` names an unresolved claim before the owner's first read (as OW-02): status `fenced`/`RTL_DEV_OWNER_RECOVERY_REQUIRED`, panel alert with "Restart the launcher; a new runtime root is used." |
| UI-10 | `DxSession` (12 object types incl. `debug`, `lease`, `observation`, `evidence`) and `DxStatus` (9 incl. `hdk`, `policy`, `devClaims`, `runtimeRoot`(+`roots`), `pauseQualification`, `firmwareStore`, `localClient`) property sets equal the Studio schema copies; a dropped or added member is detected |

## Host state during the run (process observation)
The quiet-host check passed at 13:34:56Z (trial) and at 13:35:41Z (`quiet-before.txt`, before any step). `host-samples.log`
(every 15 s, retained) shows that **another workload reserved the host 15 s after this run started**: `HOST-RESERVED` appeared
at 13:35:55Z ("RV-AC22 exact-pair browser clause (STV-T010)"), and one studio-002/platform-024 Renode process ran from
13:36:26Z to the end of the run (load1 3.9–5.5). This run did not start under a reservation and did not pause; it overlapped
that run for about 3 minutes. Its results are reported as observed; whether the overlap affected the other run is outside this
bundle. `quiet-after.txt` records the reservation at the end.

Survivors (`survivors.txt`, `survivors-recheck.txt`): no `xverse-studio-dx`, formal launcher, GDB, bwrap or sign-in page remover
was left; no process with `worktrees/studio-dx` or the e2e temporary root in its arguments. `survivors.txt` reports `renode=3`
because `pgrep -f -i renode` counted unrelated processes whose arguments contain "renode"; the one Renode executable then on the
host belonged to another project's toolchain and started after this run ended (`survivors-recheck.txt`).

## Deviations and decisions (erratum E-21)
- No contract or allowlist deviation; no backend file. Decisions: the deep link opens the Deployment view for a developer run
  (selection only); an invalid link selects nothing (not even the saved project); Stop uses Studio's existing run command route;
  the UI-06 stimulus is a page init script plus a route refusal (the product code is unchanged); the UI-09 fenced state uses a
  second launcher with an unresolved claim written before the owner's first read; neutral commit identity.

## History (not passing evidence)
Trial runs of `developer-session.spec.ts` on the uncommitted tree before the candidate (12:00–12:03Z, then 13:34:56Z; all
after a passing quiet-host check; outputs in the scratch area, not retained): Origin read from the pre-network request headers
(repaired: `allHeaders()`), an ambiguous "Developer lane" text locator (heading renamed), the event stream not cut by offline
emulation (repaired: fetch wrapper), a `localStorage` read on `about:blank` (UI-08 navigates first); trial 6 passed 6/6. A
reservation (`HOST-RESERVED`, 12:03:31Z–13:34Z) was waited for between trial 5 and trial 6 (polled every 3 min).

## Limitations
- Independent review and the Terra visual review are pending; no screenshot is retained (Playwright keeps them only on failure).
- Headless Chromium 1248 (`chromium_headless_shell`) from the local Playwright cache only; no other browser.
- Logs sanitized (`sanitize.py`: `<VSDX_ROOT>`, `<HOME>`, `<XDG_RUNTIME_DIR>`, `<HOST>`, `<USER>`); ports and run IDs are random.

## Files
`README.md`, `commands.sh`, `quiet.sh`, `sampler.sh`, `assemble.py`, `sanitize.py`, `results.json`, `tool-versions.txt`,
`typecheck.log`, `build.log`, `dist-SHA256SUMS`, `ui10-junit.xml`, `ui10-pytest.log`, `developer-session-e2e.log`,
`developer-session-report.json`, `hardware-verification-e2e.log`, `hardware-verification-report.json`, `host-samples.log`,
`quiet-before.txt`, `quiet-after.txt`, `survivors.txt`, `survivors-recheck.txt`, `remover-count-after-dev.txt`, `*.exit`,
`studio-head.txt`, `platform-dx-head.txt`, `platform-024-head.txt`, `started.txt`, `finished.txt`, `SHA256SUMS`.
