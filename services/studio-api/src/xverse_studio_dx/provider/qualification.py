"""Pause qualification per mode (contracts/debug-session.md sections 2 and 8).

DX-T006 creates the constant with every mode `unqualified`. Only DX-T009 (and DX-T010 at its re-baseline)
may edit this constant, setting a mode `qualified` (its PA cases passed) or `unsupported` (measured deviation,
listed as a limitation; DX-FR-007). The edit changes the dev implementationDigest, so the editing task re-runs
NS-01, NS-09, UI-02, UI-03, EV-01, XS-06, XS-07 and R-1 on the edited candidate.
"""

# DX-T009 (2026-11-30): set from the PA measurements (evidence/studio/003-virtual-silicon-dx/dx-t009/): PA-01..PA-03
# and PA-09 passed with equal baselines (P = 3); PA-06 and PA-07 classified their modes qualified; PA-08 observed no
# entry into IP_IRQHandler while stepping (400 instruction steps, irqCount 1 and P unchanged at the end): unsupported.
PAUSE_QUALIFICATION = {
    "breakpointHalt": "qualified",
    "instructionStep": "qualified",
    "pendingIrqHalt": "qualified",
    "stepWithPendingIrq": "unsupported",
}
