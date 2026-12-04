# Superseded

This bundle (DX-T009 successor r2 on Studio `9cadbb8dc25966820a4e537090a95eb3e21aab6a`) is superseded by `../dx-t009-r3/`
(DX-T009 successor r3, erratum E-31). Its files are unchanged and remain evidence only for that candidate and the claims they
state. Corrections (E-31): its 39 hash-listed `*.log` files were not committed at first and are now tracked unchanged (Studio
`d2cc2b3d`); its process-overlap verdict ("0 busy") is **not established**, because its samples used the narrow kind-based
process check, not the 024 E2a rule; README line 5 has a stray `****`; `procedures/commands.sh`'s reservation-marker trap could
not match its own marker (removed by hand at the end of that run). This file is not covered by `SHA256SUMS`.
