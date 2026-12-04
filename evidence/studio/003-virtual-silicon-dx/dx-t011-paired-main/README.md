# DX-T011 paired main verification

The user separately authorized Studio `main` to adopt the already accepted Studio 002 lineage through `2ff1bbaab28df523eb2ef686c3ec1318f0fe23a6` as part of the accepted Studio 003 delivery. The authorization is recorded in [the lineage decision](provenance/lineage-decision.json).

| Repository | Revision tested | Revision lineage |
| --- | --- | --- |
| Studio | `e43895e6563a1fd1fe637efccb7bf8e2acd87d2b` | First parent is Studio main `9b1d5fe0772feb8bf6110eae5eddb2c1d393588d`. Second parent is accepted Studio 003 `26e7b033a6daea98fdf62f3ea5fb478c2cff548e`, with exactly the same tree. |
| Platform | `ba1f2e845008b8f4449e6baad88b4fc96a074393` | Canonical platform main at verification. The previous platform-only qualification tested the exact merge parent `3d16e4e61299ab43c6b855af9cfe0b3cbc1cea97` and passed all 207 cases. The difference is delivery records. |

## Counted results

| Part | Result |
| --- | --- |
| Studio | 1,236 passed, two failed, zero errors and skips. The A2-K5 readiness mismatch reproduced. The two-run platform-owner fixture added one failure. |
| Platform | 206 passed, one failed, zero errors and skips. The Maestro stop-during-launch fixture timed out awaiting its launch witness. |
| Browser | 30 passed, zero failed or skipped. |
| Live | L-01, L-16b, L-12, L-17, L-07, L-11h passed. The Studio sweep also retained the two passing JU-11 case assessments, including the expected firmware failure. |
| Pause | Three consecutive valid attempts passed eight cases each. PA-08 measured zero interrupt handler entries in 400 steps for `stepWithPendingIrq`, which remains UNSUPPORTED. |

All eight attempt windows were valid. The 721 samples had zero busy samples, peak one-minute load 3.68 and a longest interval of 11 seconds. The reservation and runtime survivor checks were clean at exit. The compared Studio and platform test identities, pause observations, browser and live case outcomes, frontend build and VSIX digests match the accepted configuration, with the two additional failures recorded above. The supplemental auditor exited 1 for these two findings. The launcher exit of 0 records completion of the planned procedure.

## Findings

- **DX11-AM-01, Studio.** The second owned-child run made an unknown runtime observation. The recorded router cleanup and public execution state were unknown. The Core reported `MPX-RUNTIME-UNKNOWN` and its evidence writer failed. The counted assertion expected exit 0 from the second run and received 1. The first run stopped and released its child. See [the bounded fixture record](provenance/owner-fixture-first-count.json).
- **DX11-AM-02, platform.** `test_stop_during_launch_never_advances_to_running_or_replays` did not see its launch event within three seconds. The assertion precedes the Stop request in the fixture, which leaves that test's Stop outcome unmeasured in the counted attempt. The test passed in the accepted DX count and the previous assembled platform-only run. See the [paired comparison](provenance/qualification-comparison.json).

The diagnostic comparison repeated each specific failing node three times on the assembled revision and three times on the accepted revision. Each of the two targets passed all six repetitions. In one assembled Studio repetition, the neighboring `test_original_service_survives_two_distinct_input_runs_and_retires_only_released_contexts` expected cleanup `complete` and saw `unknown`. DX-T010 had recorded a failure of that neighbor in a void window. The diagnostic window was valid, with peak one-minute load 2.27. The two counted causes remain undetermined. The supplemental diagnostics retain their own exits and the first valid counts above remain authoritative for this run. [Diagnostic records](provenance/diagnostic-results.json).

The new failures block paired assembled-main verification. Studio `main` remains at the first parent named above. The earlier exact-pair acceptance, A2-K5 exception and successful platform-only delivery retain their original scope. Windows remains NOT_RUN under ADR-0069.

## Evidence identity

The launch kit reuses the admitted DX-T011 r2 selections, timing, tools and gate. The template changes identify the isolated assembled worktrees, profile, rebuilt HDK and outputs. The two Studio lock files, SDK pin, rebuilt HDK inputs, installed versions and normalized Studio environment comparison are retained under `setup/`. The captured commands, gates, results and native browser or CLI witnesses are under `run/`. The hash-locked launch kit, comparison record and separate terminal audit are retained under `procedures/` and `provenance/`. The evidence manifest covers the sanitized artifacts.
