# Addendum to SUPERSEDED.md (erratum E-32, review X9R4-07)

`SUPERSEDED.md` is not rewritten; this note adds the later corrections to this bundle (outside `SHA256SUMS`, like it):
- Its 50 hash-listed `*.log` files, ignored by Studio's `.gitignore`, were not committed with the bundle; they were force-added
  unchanged in Studio `d2cc2b3d` (erratum E-31 (2)). Every listed file is now committed with its listed hash (see
  `../dx-t009-r4.tracked-check.txt`).
- Its PA run 2 is void under the E-30 gate (`../dx-t009-r2/r1-reclassification/`).
- Its process-overlap statement rested on the narrow kind-based check; under the 024 E2a rule it is not established
  (erratum E-31 (3)).
