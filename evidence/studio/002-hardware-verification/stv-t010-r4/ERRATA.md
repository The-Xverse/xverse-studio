# Errata for `stv-t010-r4/` (not in its `SHA256SUMS`; the bundle's bytes are unchanged)

- **Wording (STV-T010 reviews T10R3-04 and T10R4-06):** `README.md` ("A-008 bounds the flake only at moderate load") and
  `candidate-evidence-manifest.json` (`assessment`) should read: A-008 bounds the sampling-gap flake only at **low** load
  (observed load1 2–4: 0 of 12 attempts missed). At load1 ≥ 8 it does not (17 of 33 missed). The wording "moderate" is
  withdrawn; see also platform `A-008.md` (wording erratum).
