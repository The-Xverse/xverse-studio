# DX-T011 E-37b counted successor with additional failures

The local candidate was Studio `73ae2692c1fad02b049bb15b4c0928657c0113ae`
and platform `faf16bacc691e2689e8a8e702dd22516a6544935`.
Both revisions were clean before and after the full qualification. The
launcher completed. The independent audit failed. Its results support the
specific passing checks and preserve the failed attempt.

| Part | Counted result |
| --- | --- |
| Studio | 1,236 passed, two failed, zero skipped or errors. A2-K5 reproduced. CL-13 recorded an unanswered replacement Start. |
| Platform | 206 passed and one failed, zero skipped or errors. The revised Stop-during-launch case passed. The separate unknown-cleanup recovery case failed before exercising retirement. |
| Browser | 30 passed. |
| Live | L-01, L-16b, L-12, L-17, L-07 and L-11h passed. The Studio sweep also retained the passing JU-11 reference case assessments. |
| Dedicated pause | All three consecutive attempts passed eight cases. The observed pending-IRQ step remains unsupported. |

All eight windows were valid. The 713 samples had zero busy samples and
peak one-minute load 4.13. The launcher closed its reservation and its
survivor counters were zero. Before and after this run, the shared test
runtime base contained one prior test bucket and one prior workspace socket
directory. After terminal audit the socket directory was identified in one
configuration of the interrupted E-37 test root. It had zero listening
sockets or observed file descriptors under the bucket, and its advisory
owner lock was available. The bucket was moved intact out of the active
runtime base while that lock was held. The count still records the original
two observations. [Runtime baseline and move](provenance/e37b-runtime-baseline-observation.json).

## Additional findings

- CL-13 recovered its original pending run as terminal after the expected
  attach timeout. Studio admitted one new run and the relay forwarded its
  Start. The CLI's replacement command exited 4 with
  `DX_STUDIO_UNREACHABLE` and retained the new pending record. The
  replacement reached Maestro 12.812 s after the relay saw the POST, beyond
  the CLI contract's 10 s per-request limit. Its launch point was recorded
  10.345 s after Studio created the run row. Fixture teardown canceled it and
  recorded cleanup complete. The evidence identifies where time passed and
  leaves the underlying source of the I/O delay open.
  [JUnit witness](provenance/e37b-cl13-junit-projection.json),
  [Clock correlation](provenance/e37b-cl13-clock-correlation.json).
- Maestro's `test_unknown_cleanup_cannot_be_retired` expected cleanup
  `unknown` and received `released`. It failed before opening a successor
  service or attempting retirement. The fixture did not assert that Start
  reached `running`. The original Start projection was unrecorded in the
  counted sweep. [Read-only finding](provenance/e37b-maestro-unknown-retirement-review.md).

## Owning repairs and installed identity

All affected owner cases that failed in earlier attempts passed in the full
Studio sweep. The first E-37 attempt exposed BD-01's stale predecessor
comparison. The E-37a attempt exposed a retained inherited command line in
another Studio 001 child. Both interruptions remain under `provenance/`.
The owning repair retains an original-process identity across epoch
adjustments and bounds observation of transient empty or inherited command
lines. The prior 31 ownership tests, 256-child stress check, and 15 formal
and boundary cases passed on the relevant exact revisions. For the Maestro
test-only repair a controlled pre-entry delay failed the former fixture and
passed the revised witness. Its 22 affected cases passed.

On the exact E-37b pair the 264 installed formal file pins match the separately
installed repaired Studio 002 predecessor. The prior accepted inventory
differs in exactly the two Studio 001 owner files. The SDK pin remains
`6b8c536715af8a978615fcfba9638855fc137e21`. 024 uses the entire installed
Studio implementation inventory in its installation digest. E-37b's
implementation digest is
`sha256:a1310b2bc55d01b22c160b32e16366fa048c0815d584dd3c4ed8f5052cb2c658`.
Adopting it follows existing re-enrollment and fresh-preflight procedures.

## Delivery disposition

These counted outcomes leave the exact successor's paired acceptance open.
The accepted predecessor and platform-only main delivery retain their original
scope. A2-K5 remains the earlier scoped exception. The candidate worktrees
and the recorded test revisions identify the repairs pending completion.

## Non-counted matched comparisons

All six unforced CL-13 repetitions and all eight Maestro diagnostic groups
passed across the original and E-37b revisions. A 10.25-second replacement
dispatch delay reproduced the CLI response timeout on both. An immediate
retry omitted the pending record, attempted another Start and received
`RTL_DEV_OWNER_BUSY`. Starting the retry 2.5 seconds later adopted the
existing replacement on both revisions. The controlled CL-13 wrapper still
reports the expected failure of its original assertion for the unanswered
second Start. [CLI diagnostic records](provenance/focused-followup/).

Both revisions reproduced the Maestro assertion under controlled failure
to open the evidence writer and a controlled empty readiness read. An
actual split child write exposed the final readiness file before it was
complete. In that case the fixture began cleanup before the child finished
publishing, and the original assertion received `released`. This is a
separate test fixture defect. The counted failure has no Start projection
with which to distinguish its historical trigger.
[Maestro diagnostic records](provenance/focused-followup/).
