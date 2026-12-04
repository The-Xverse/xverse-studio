# Superseded

This bundle verifies the STV-T007 repair r2 candidate `e172925b7068c5d193d7b07e04888d36b8f246cc`. It remains
valid evidence for that exact revision only.

It is **superseded** by `../stv-t007-r3/`, which verifies repair r3 at revision `67b758ad` (repair commits `9818fd58` and `67b758ad`; corrected per T7R4-05) for the independent review
`stv-t007-review-round3.md` (0 Blocker / 2 Major / 3 Nit). Repair r3 replaces the per-file bindings with
one complete run-record binding table.

## Corrections (T7R3-04)

- **A-006 citation.** This bundle's README said "All are recorded in platform amendment A-006
  (`e4b8010ba`)". Its own last row (`tests/integration/test_hardware_verification_evidence.py`) was not
  recorded until platform `94d17e7b9`, after this bundle was committed.
- **Stale command reference.** The manifest's `m0-final` role text names suites "b/c/i", but r2 has no
  command `i`.

The bundle bytes are unchanged; this file is not listed in `SHA256SUMS`.
