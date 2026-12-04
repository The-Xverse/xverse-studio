# E-37 first paired attempt interrupted for a stale baseline witness

Studio `689dc31095213090e962954d76408e06554bbc65` and platform `36da1a45d8b1bde9f0fc4bfb236be72854015560` started clean on 2026-12-03. All three dedicated pause attempts passed. The Studio sweep passed both original owner cases and reached BD-01, which failed while asserting against the previously accepted 002 commit. FP-02 and E-37 require comparison with the independently repaired 002 predecessor. The existing `git diff` and installed SDK check must use that exact baseline as well. A2-K5 also reproduced.

The launch was interrupted after this deterministic witness mismatch was identified. Preserve the partial observations, launcher disposition and reservation teardown. The attempt does not provide complete paired verification. Amend the allowed BD-01 witness before editing, perform targeted red and green checks, and start a fresh full count on the successor.
