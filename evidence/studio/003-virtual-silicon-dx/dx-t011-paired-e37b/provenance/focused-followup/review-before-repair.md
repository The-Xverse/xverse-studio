# E-37b additional read-only findings before repair

The tested pair remains Studio `73ae2692c1fad02b049bb15b4c0928657c0113ae`
and platform `faf16bacc691e2689e8a8e702dd22516a6544935`.
The original accepted pair for non-counted comparison is Studio
`26e7b033a6daea98fdf62f3ea5fb478c2cff548e` and platform
`49f946904041075025a83aa6bf2370173ba5eb0a`.

- The CL-13 counted replacement POST was admitted and its response timed out
  while dispatch lagged. Six unforced comparisons passed, three on each
  pair. A restrained 10.25 s delay in replacement owner-key publication
  reproduces exit 4 with the pending start retained on both pairs. Controlled
  immediate retries on both revisions subsequently clear the pending record,
  submit another Start, and receive
  `RTL_DEV_OWNER_BUSY` / `ADMISSION_REJECTED` while the replacement's
  original run is preparing. Inspection of `Runs.read`, the generic list
  route, and the CLI shows how this can happen. Missing original ownership
  proof while a run is `requested` can surface as `unknown` before the
  dispatch handoff. The current CLI skips such a match instead of making a
  safe current-owner decision. The production 10 s request limit and the
  shared service's conservative original-owner checks should remain intact.
- All eight platform fixture comparisons passed in normal conditions, four
  on each revision, including the neighboring unknown-cleanup test and
  actual positive retirement. Forced writer-open failure and an empty
  readiness read both produce the counted `released` assertion on both
  revisions. The readiness file is currently opened for direct writing
  under its final name. The separately instrumented real-child experiment
  splits the write and should distinguish that file-publication weakness
  from the unrelated writer-open condition. The historical counted cause
  remains unestablished. The retirement fixture should also state its
  running prerequisite explicitly so any earlier failure keeps its own
  projection and is attributed to the correct stage.
