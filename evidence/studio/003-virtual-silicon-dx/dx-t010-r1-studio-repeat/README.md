# DX-T010 R-1 Studio repeat — and the combined DX-T010 result

Canonical task: platform `specs/025-virtual-silicon-dx/tasks.md` § DX-T010, `acceptance.md`. Decisions: errata E-33 and
**E-34** (forward window rule; repeat of the R-1 Studio part only, on the same candidate; DX-AC16a FAIL on A2-K5 only).
Status: **executed**; the counted R-1 Studio part is valid; pending independent review and the visual re-review.
The first DX-T010 run is `../dx-t010/` (hash-locked; its pointer note `REPEAT.md`). **The AC verdicts below combine
both:** PA, R-1 platform, R-1 browser and the live procedures come from `../dx-t010/` (2026-12-01T15:10–21:48Z);
R-1 Studio comes from this repeat (21:56–23:13Z). `../dx-t010/` Studio attempts 1–3 stay void as stored (E-34 (1)).

## Candidate and run

| Item | Value |
| --- | --- |
| Candidate (product trees) | Studio `f079818f12d9e21674998dfdc1892e7cdc1e80a4`, platform `30a90b028dbadfb1ac534d37efc6b0da764ad5ee` — the same as `../dx-t010/`. At the repeat the branch heads were Studio `abe4cf17` and platform `b8b7a566d` (E-34), whose differences to the candidate are only `evidence/` and `specs/`: `run/candidate-before.txt` and `run/candidate-after.txt` show empty diffs outside them and clean trees |
| Kit | `kit-r1` = the `../dx-t010/` kit plus the E-34 window rule, Studio part only, cap 6; the full diff is `kit/repeat-kit.diff`; `procedures/` as executed (unsanitized; `sanitize.py` as used at assembly, with the volume-prefix rule: `assembly-sanitize-self-test.txt`) |
| Window rule (E-34 (1)) | verdict window = part start … tests' exit (`run/studio/attempt-1/tests-ended.txt`) + one 10 s sample; the test-directory deletion ran after the verdict (`housekeeping-samples.txt`, labelled outside the window: 0 samples above 8.0) |
| Gate | quiet host, load1 and load5 ≤ 6.0 at the start (`run/gate-log.txt`); `run/host-samples.log` 459 samples, **0 busy**, **0 above 8.0** (load1 max 6.97); external pytest processes outside the build root were sampled in 51 samples (recorded, not gating) |
| Window (UTC) | 2026-12-01T21:56:33Z – 23:13:18Z; run exit 0; `run/marker-after-exit.txt`: marker absent |
| Platform git storage | moved by the coordinator before this repeat (E-33 (16)); commit IDs unchanged |

## Results

| Part | Attempts | Counted | Result |
| --- | --- | --- | --- |
| R-1 Studio (this repeat) | 1 valid, exit 1 | attempt 1 | **1203 passed, 1 failed, 0 skipped**: the failure is A2-K5 (`test_preflight.py::test_ready_preflight_advertises_independent_facts_and_exact_frozen_plan`), the accepted 024 M2 residual (E-33 (13)); NS-22 median 3.888 s; `PA-RESULT` equal to the counted PA attempts |

DX-T010 cases in this valid attempt: `test_dx_junit.py` 20/20 passed (JU-01…JU-17, the mapping fixtures, live **JU-11** —
`tests=2 failures=0 errors=0 skipped=0`, `irq-disconnected` `firmwareVerdict=fail` `caseAssessment=pass`, documents equal
the blueprint substitution, leaves restored — and live **LC-15**); CL-26; LA-13; the GDB launch-site scan (X9R5-01).
Disclosed observations of `../dx-t010/` (E-34 (3)): the 024 `test_platform_owner.py::test_original_service_survives_two_distinct_input_runs_and_retires_only_released_contexts`
failed under load in void Studio attempt 2, and PA-07 failed in void PA attempt 2; **both passed in this valid
attempt** (and PA-07 in counted PA attempts 5–7 of `../dx-t010/`); neither recurred in a valid attempt. The probabilistic
024 baseline test passed.

From `../dx-t010/` (counted there): PA attempts 5–7 8/8 identical, `PAUSE_QUALIFICATION` unchanged; R-1 platform 207
passed; R-1 browser 30 passed (`hardware-verification` 13, `developer-session` 9, `hardware-artifacts`,
`hardware-comparison`); L-01, L-16b, L-12, L-17, L-07 (a, b; with the step-0 retarget), L-11h all checks passed.

## Acceptance — combined DX-T010 result (this host, this candidate)

| AC | Verdict | Basis (run) |
| --- | --- | --- |
| DX-AC01 | PASS | FP-01…FP-03, IS-09, BD, CN, LA, DP-06, XS-07 (repeat); L-01 (dx-t010) |
| DX-AC02 | PASS | T3-1…T3-12 (platform, dx-t010), PH, RC-01, LA (repeat) |
| DX-AC03 | PASS | E-01…E-24, DP-01…DP-04, NS-09, NS-15, NS-16 (repeat) |
| DX-AC04 | PASS | the listed cases incl. the X5R2-01 relay case and the X9R2-05 control (repeat) |
| DX-AC05 | PASS | UI-01…UI-05, UI-07…UI-11 with the VR5 assertions (browser, dx-t010), SCH-01, NS-01, LC-19, CL-33 (repeat) |
| DX-AC06 | PASS | IT-01…IT-11 and the `remotetimeout` configuration test (repeat) |
| DX-AC07 | PASS | NS-02 (repeat); L-07 (a) and (b) (dx-t010) |
| DX-AC08 | PASS | IS-01…IS-13 (repeat) |
| DX-AC09 | **UNSUPPORTED** | PA-01…PA-03, PA-09 in PA attempts 5–7 (dx-t010) and R-1 (repeat); `stepWithPendingIrq` unsupported; to the user |
| DX-AC10 | PASS | MM-01…MM-10, PA-04, TT-1…TT-7, EV-01, the byte-transparency test (repeat) |
| DX-AC11 | PASS | the listed cases incl. the 6 s stall case (repeat); L-11h (dx-t010) |
| DX-AC12 | PASS | NS-09, NS-14 (repeat), SW-1…SW-4 (platform, dx-t010); L-12 (dx-t010) |
| DX-AC13 | PASS | DP-05, EV-04, FP-04, XS-01…XS-07 (repeat) |
| DX-AC14 | PASS | EV-02, EV-03, EV-05, EV-06, UI-06, RR-08 (repeat, browser) |
| DX-AC15 | PASS | JU-01…JU-17 incl. live JU-11, LC-15, CL-26, LA-13 (repeat) |
| DX-AC16a | **FAIL** | one failure in R-1 Studio, A2-K5 only: the accepted 024 M2 residual (024 `acceptance-decision.md` §3.1; identical on the accepted Studio base `2ff1bbaa`); the user's decision in the DX acceptance request (E-34 (4)) |
| DX-AC16b | PASS | SC-03 (repeat); L-16b (dx-t010) |
| DX-AC16c | PASS | FR-01…FR-08, OW-01, LC-07, LC-16, CL-17, RR-01…RR-07, RR-09, RR-10, NS-22 (3.888 s) (repeat) |
| DX-AC16d | NOT_RUN (expected) | Windows lane (ADR-0069) |
| DX-AC16e | PENDING | independent review; DX acceptance request |
| DX-AC16f | PENDING | DX-T011 (not started) |
| DX-AC17 | PASS | RR-01…RR-08, EV-06 (repeat); L-17 (dx-t010) |

## Survivors and runtime directories
`run/survivors.txt`: no launcher, Renode, bwrap, GDB, VS Code or sign-in page remover. `xverse-dx-runtime-dirs-after=1`:
one stale key directory (socket refusing, lock free) created at 22:14:40Z by an unidentified test of this attempt;
recorded and removed by the operator afterwards (`leftover-runtime-dir.txt`); 0 entries afterwards. `dx-t010-temporary=6`
counts processes whose command text contains the run path; the operator's polling commands match it; none matched
afterwards. Marker: `run/marker-after-exit.txt` (absent after the exit).

## History
E-34 committed (platform `b8b7a566d`) before the repeat; a dry run of `kit-r1` with a 20 s stand-in part (scratch;
`trials/kit-dry-run/`) checked the window end, the housekeeping record, the candidate checks and the marker. The repeat
started at 21:56:33Z on a quiet host; attempt 1 was valid, so no further attempt ran.

## Open items
- OI-T10R-1 DX-AC16a FAIL on A2-K5 (accepted 024 M2 residual): the user's decision in the DX acceptance request.
- OI-T10R-2 DX-AC09 UNSUPPORTED (`stepWithPendingIrq`): to the user.
- OI-T10R-3 A test leaves one stale runtime key directory (not identified; the launcher's reaper removes such directories).
- OI-T10R-4 The survivor check's run-path pattern also matches operator commands; to be narrowed.

## Files
`README.md`, `run/` (`results.json`, `parts.txt`, `gate-log.txt`, `host-samples.log`, `reservation-check.txt`,
`candidate-before.txt`, `candidate-after.txt`, `marker-after-exit.txt`, `studio/attempt-1/` with `verdict.json`,
`tests-ended.txt`, `housekeeping-samples.txt`, the log, JUnit and relay diagnostics), `kit/repeat-kit.diff`,
`trials/kit-dry-run/`, `leftover-runtime-dir.txt`, `assembly-sanitize-self-test.txt`, `procedures/`, `SHA256SUMS`;
`../dx-t010-r1-studio-repeat.tracked-check.txt` next to the bundle.
