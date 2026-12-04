# Superseded by `../stv-t010-r1/`

This bundle is the STV-T010 verification of Studio `a0dcd109`. It is superseded by `../stv-t010-r1/`, the
verification of successor `831282f8`, which applies platform amendment A-007 to
`tests/contract/test_autoverse_platform_mode.py` (test only; product, frontend and contract code unchanged).

- Its A-002 §9 item 3 verdict (STOP, `UNMATCHED_FAILURES`) stays the recorded result for `a0dcd109`. The
  platform investigation (`autoverse-cancel-regression-investigation.md`, DX build area `evidence/reviews/`)
  classified the unmatched node as a pre-existing host-sensitive flake (base `00569aa` fails at the same rate).
- Its other results remain valid for `831282f8`, because `git diff a0dcd109 831282f8` changes only that test
  file, which none of those commands selects except the full suite: Linux selections, browser candidate,
  base classification of the 10 browser failures, m55-apb3 tests.
- Its RV-T003 profile result (1 failed at platform `db3f533fb`) is superseded by the r1 run at platform
  `1f3c4c75c` (contains the fix `12d53f2fb`): 72 passed.

This note is not listed in this bundle's `SHA256SUMS`; the bundle's bytes are unchanged.
