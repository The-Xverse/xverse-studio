# Superseded by `../stv-t010-r4/`

This bundle's bytes are unchanged; this note is not in its `SHA256SUMS`. STV-T010 closure review round 2
(`../reviews/stv-t010-review-round2.md`, 0/1/3) found the following, corrected in `../stv-t010-r4/README.md`:

- **T10R2-01:** "stopped by the author …; partial logs only" for `prior-aborted-9ca16354/` hides two test failures
  of the A-008 node (n2, n3: `poll-and-irq` missed 10 ms on all 3 attempts at load1 ≈ 12). The README claim "A-008
  removes the sampling-gap flake" is withdrawn: A-008 bounds the flake only at low load (load1 ≥ 8: 17 of 33
  gap-evaluated attempts missed; load1 2–4: 0 of 12). The S-R advice "moderate host load" is replaced by A-002
  erratum E2 (numeric load gate).
- **T10R2-02:** in `prior-a245886a/` the owner startup-budget test in `o` failed on `childState` (None), not on its
  wall-time bound; the `o2-2` elapsed time was 9.99 s against 9.5 s (12.1 s is the testcase duration); the native
  `RTL_STARTUP_TIMEOUT` cause is unconfirmed.
- **T10R2-04:** the A-008 test edit (`9ca16354`) preceded its allowlist row (`a744e28e0`) by 19 s; the probes here
  are not bound to a recorded git state.

The final `ed78dd1f` results in this bundle (A-008 node 5/5, owner/native set 54 passed, at load1 2–4) stand.
