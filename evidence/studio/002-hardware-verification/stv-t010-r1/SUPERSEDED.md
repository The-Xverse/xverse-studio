# Superseded by `../stv-t010-r2/`

This bundle verifies Studio `831282f8` with platform `1f3c4c75c`. STV-T010 review round 1
(`../reviews/stv-t010-review-round1.md`, 0/1/7) was repaired in successor r2 (Studio `026f1f68`, platform
`f00552dd3`); see `../stv-t010-r2/`. This bundle's bytes are unchanged; this note is not in its `SHA256SUMS`.

- **Item-3 result (T10-01):** the run here did not meet A-002 §9's literal precondition "no other pytest
  process on the host": an external pytest (outside this work) overlapped 24 of 148 samples. Under **A-002
  erratum E1** (platform `601acd017`), which scopes the precondition to this work's processes and other
  acceptance runs, this run **passes** (`check` exit 0; K1–K9 matched; nothing unmatched). E1 is pending
  explicit user acceptance with A-002. The README's unqualified "PASS" is to be read with this qualification.
- **Errata (T10-08):** the load1 median of `commands/a3-full/concurrency.txt` is 5.09, not 5.2 (min 1.93 and
  max 18.38 are correct). This bundle retains no import-identity witness for the a3 run itself; its environment
  came from the same `run_acceptance.studio_env` that `../stv-t010/run/a-import-identity.txt` witnessed for r0.
- **Executed revisions (T10-07):** the "Results carried from `../stv-t010/`" ran on Studio `a0dcd109` with
  platform `db3f533fb`, not on this bundle's pair.
