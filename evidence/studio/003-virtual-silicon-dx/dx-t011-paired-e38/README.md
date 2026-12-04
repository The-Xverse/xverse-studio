# DX-T011 E-38 paired successor verification

The local candidate under test was Studio `a55f73fb0e1322e20213c4573b227aef0cdf5475` and platform `9b471a35d855413649aee0b05f3d98491e9bcdd2`. Both revisions were clean before and after the counted run. The two additional failures in the earlier assembled pair are retained under `../dx-t011-paired-main/`. E-37 addresses them through the Studio 001 and platform 022 owning amendments.

| Part | Counted result |
| --- | --- |
| Studio | 1,238 passed, one failed, zero skipped. The failure repeats A2-K5's extra `observations` readiness fact. The earlier two-run owner and CL-13 cases passed. The new CL-36 case verified that an unknown pending Start remains recoverable. |
| Platform | 207 passed. The Stop-during-launch case passed, including released cleanup and an inert same-key retry. The retirement fixture verified refusal after its original running witness and unknown cleanup. |
| Browser | 30 passed. |
| Live | L-01, L-16b, L-12, L-17, L-07 and L-11h passed. The two JU-11 assessments passed, including the case that expected a firmware failure. |
| Dedicated pause | All three consecutive eight-case attempts passed with identical observations. PA-08 again measured zero handler entries in 400 steps for `stepWithPendingIrq`, which remains UNSUPPORTED. |

The host recorded 8 valid windows, 0 void and 0 invalid attempts. There were 721 samples, 0 busy samples, maximum one-minute load 3.76 and longest interval 11 seconds. NS-22 recorded a median 3.853 s over ten developer-session starts. The host reservation was released and the survivor counters were zero. The terminal audit and comparison both exited 0.

## Focused evidence

The earlier E-37b counted failures, before/after socket baseline, and non-counted diagnostics are retained in the committed companion bundle `../dx-t011-paired-e37b/`. E-38 preserves CL-13's exact 10-second HTTP budget. CL-36 proves that an immediate retry while the original current-owner run is unknown preserves pending state and sends neither Stop nor another Start. After Studio establishes the original owner, a later retry adopts that run. The same fixture failed before the CLI repair by attempting a second Start. E-38 also verifies the actual Maestro child under a split write. Its readiness file stays private until complete and the retirement case confirms the original run was running before testing unknown cleanup.

The live FP-02 check revalidates the 264 installed formal file pins against the independently repaired Studio 002 predecessor. The original accepted inventory differs only in the two E-37b Studio 001 owner files. The updated 024 implementation digest is `sha256:a1310b2bc55d01b22c160b32e16366fa048c0815d584dd3c4ed8f5052cb2c658`. The SDK pin remains `6b8c536715af8a978615fcfba9638855fc137e21`. 024 uses the entire formal inventory in its installation digest. Upgrade uses normal explicit enrollment and a fresh preflight.

The browser and native Linux artifact identities, host-pressure diagnostic samples, targeted results, whole-count reports and comparison are retained here.

## Disposition

The paired run exercised the Linux reference stack and retained the same browser build, VSIX, regression selections with the added CL-36 case, and pause observations as the original accepted DX count. DX-AC16a and the all-pass part of DX-AC16f still report the A2-K5 failure. The successor requires a new exact-head acceptance decision for the changed Studio ownership and CLI recovery bytes, Maestro fixtures and formal digest. Windows remains NOT_RUN under ADR-0069. The accepted predecessor evidence retains its original scope.

The launch kit, configuration identities, prior ownership diagnostics, terminal reports and comparison are retained here. The exact manifest and Git blob check cover the committed public-safe evidence.
