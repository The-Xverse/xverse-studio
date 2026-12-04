# Counted Maestro unknown cleanup observation

The first valid platform attempt counted 206 passes and one failure. The
E-37 Stop-during-launch case passed. The separate
`test_unknown_cleanup_cannot_be_retired` case reported cleanup `released`
where it required `unknown`. The assertion failed before opening a successor
service or attempting retirement. See the [bounded JUnit projection](e37b-maestro-unknown-retirement-junit.json).

The case does not assert that Start reached `running` before setting its
simulated unknown-cleanup flag. Inspecting the otherwise unchanged candidate
fixture also found that the child creates `consumed.json` before its complete
JSON bytes are necessarily visible, while readiness reads the file immediately
once the name exists. If Start aborts and releases its child, an ensuing Stop
returns that already terminal released snapshot. The traceback and captured
JUnit do not contain the preceding Start outcome. Both the possible partial
read and unrelated pre-launch failure are kept as hypotheses.

The non-counted comparison is prepared to capture safe Start, Stop and phase
projections for both exact revisions with the normal fixture and the
neighboring ownership and retirement cases. Controlled runs separately simulate
an empty readiness observation and failure to open the evidence writer. The
first valid platform outcome remains counted.
