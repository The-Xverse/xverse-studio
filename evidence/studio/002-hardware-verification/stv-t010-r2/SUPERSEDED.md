# Superseded by `../stv-t010-r3/`

This bundle verifies Studio `026f1f68` with platform `f00552dd3`. It is superseded by `../stv-t010-r3/`, the
verification of Studio `ed78dd1f` (amendment A-008 applied to
`tests/integration/test_renode_verilator_execution.py`, test only) with platform `a744e28e0` (A-008 allowlist row).
This bundle's bytes are unchanged; this note is not in its `SHA256SUMS`.

- Its results for the A-007 node (5/5), `test_hardware_rerun.py` (24 passed) and ruff remain valid for
  `ed78dd1f`: between `026f1f68` and `ed78dd1f` only the A-008 test file changed, which those commands do not
  select.
- Its owner/native execution result (53 passed, 1 failed on the sampling-gap bound) is superseded by the r3
  runs of that set under A-008 (54 passed on `ed78dd1f`).
