# Superseded

This bundle verifies the STV-T007 repair r1 candidate `436cc9b71ff0f6f31f424cdc5397496ee92610c7`
(repair commits `6fd6a51c` and `436cc9b7`). It remains valid evidence for that exact revision only.

It is **superseded** by `../stv-t007-r2/`. That bundle verifies the repair r2 successor (`e172925b`) for
the independent review `stv-t007-review-round2.md` (0 Blocker / 2 Major / 5 Nit).

**Correction (T7R2-02).** This bundle's README said that amendment A-006 records every deviating path,
and so did commit `436cc9b7`. For `providers/renode_verilator/owner.py` that was not yet true when the
bundle was written. The orchestrator added the row afterwards in platform commit `e4b8010ba`. The bundle
bytes are left unchanged; this file is not listed in `SHA256SUMS`.
