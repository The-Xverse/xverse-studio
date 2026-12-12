# Attempt 1 (18:24): checker defect, not counted

Studio started, enrolled and stopped the twin (cleanup complete), and the vehicle stopped 4.92 m before
the obstacle (`check-1-driver.json`). The checker nevertheless recorded `outcomes: [null]` and
stopped after check 1: it read `runs[i].outcome`, but the driver report nests it as
`runs[i].summary.outcome`. Fixed in `tests/studio_twin_check.py`, then two consecutive checks were
rerun from scratch. This attempt is retained as recorded and does not count toward the two checks.
