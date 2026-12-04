# Superseded

This bundle verifies the original STV-T007 candidate `0a00ba6614c1f945921229f518c95dfb7e07c31a` (code
commits `1c421098`, `e380a176`, `0a00ba66`). It remains valid evidence for that exact revision only.

It is **superseded** by `../stv-t007-r1/`. That bundle verifies the repair successor addressing the
independent review `stv-t007-review-round1.md` (0 Blocker / 4 Major / 4 Nit) on the merged feature head.
The successor's repair commits are `6fd6a51c` and `436cc9b7`; see `../stv-t007-r1/README.md`.

T7-01 was repaired by the orchestrator in `b077a208`, which force-added the 20 command logs that the
`*.log` ignore rule had excluded. On a clean `git archive` of `bf6a0b1a`, all 24 entries of this
bundle's `SHA256SUMS` verify (`sha256sum -c`: 24 OK, 0 failed). This file is not listed in
`SHA256SUMS`; the original bundle bytes are unchanged.
