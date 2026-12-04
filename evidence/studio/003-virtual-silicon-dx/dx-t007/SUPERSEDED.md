# Superseded

This bundle (DX-T007 r0, candidate `7a49be7a`) is superseded by `../dx-t007-r1/` (successor r1, review round 1
`dx-t007-review-round1.md`: X7-01…X7-12, erratum E-23). Its files stay unchanged and hash-locked by its `SHA256SUMS`.

**Withdrawn statement (review X7-04).** The README's "`stv-overlap.log` is empty: no STV-T010 pytest process ran during
the window" is withdrawn: the empty file was produced before the run window by no retained command, and an independent
host monitor recorded two external pytest processes (one with Renode at first) from 10:38Z to 10:46Z with load1 between
18 and 29, overlapping the start of this run (10:40:25Z) and the RR-01 failure (about 10:41–10:44Z). The quiet-host
precondition is therefore not shown for this run, the identity of the external processes is not established, and the
RR-01 explanation "under host load … at the end of the run" is replaced by "under host load (not isolated; cause not
established)". The test results themselves (414 passed, 1 failed, 0 skipped) are reported as recorded.
