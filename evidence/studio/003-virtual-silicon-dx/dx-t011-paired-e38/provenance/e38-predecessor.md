# Counted E-37b predecessor

The Studio evidence commit
`9b89e3ae34a938e3eb0d27b93282d2a547307fa5` stores the complete counted
E-37b run at `evidence/studio/003-virtual-silicon-dx/dx-t011-paired-e37b/`.
All 564 listed artifacts were committed with matching digests. The counted
Studio and platform revisions were
`73ae2692c1fad02b049bb15b4c0928657c0113ae` and
`faf16bacc691e2689e8a8e702dd22516a6544935`. The two additional failed
checks, socket baseline and transfer, ordinary comparisons, and controlled
reproductions retain the original audit dispositions.

E-38 adds CL-36 in the existing Studio CLI contract file. It holds local
dispatch across a real timeout and an immediate retry, verifies the same
pending record and absence of an extra Start or Stop, then verifies
adoption of the very same run. E-38 also changes the owned test process
to publish complete readiness atomically and verifies a running
prerequisite before the Maestro retirement refusal. Platform runtime
source and the 024 formal inventory are outside these changes.
