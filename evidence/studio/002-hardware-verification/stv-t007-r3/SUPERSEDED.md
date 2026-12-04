# Superseded

This bundle verifies the STV-T007 repair r3 candidate `67b758ad42f7fda860e93e13a39e5fa8d689cab4` (repair
commits `9818fd58` and `67b758ad`). It remains valid evidence for that exact revision only.

It is **superseded** by `../stv-t007-r4/`. That bundle verifies repair r4 (`3c79ff0b`) for the independent
review `stv-t007-review-round4.md` (0 Blocker / 2 Major / 3 Nit).

## Corrections to this bundle's manifest (T7R4-05)

These corrections do not change a hash, a count or a claimed result.

- **`notRun` wording.** The entry "Existing STV-T005 browser spec … not re-run in r2" applies equally to r3:
  the spec was not re-run in r3 either.
- **Empty `reviewFindings`.** The array is `[]`, but the round-3 findings T7R3-01..05 and their dispositions
  are recorded in this bundle's README and in the manifest's `review.dispositions`.

The bundle bytes are unchanged; this file is not listed in `SHA256SUMS`.
