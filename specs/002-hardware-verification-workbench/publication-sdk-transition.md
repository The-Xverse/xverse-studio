# Public SDK transition for Studio hardware verification

The public platform release publishes the accepted 024 tree at
e1d5e77e00614b332c0e488be00c1c697233c968 with public Maestro ancestry.
The SDK package sources, public exports, profile schemas and test sources
match the previously admitted platform pin
6b8c536715af8a978615fcfba9638855fc137e21. The Studio public release
requires this new reachable Git revision at each active pin.

The Studio snapshot starts with the exact tree of accepted 002 revision
2ff1bbaab28df523eb2ef686c3ec1318f0fe23a6. Scope is limited to the four
active pin files, validation records and the subsequent DX preservation
witness on the DX branch. The prior installation digest and historical
records retain their own revisions. The new SDK revision changes the
formal implementation and installation identity. Upgrade requires
ordinary enrollment and a fresh preflight.

Verify a frozen installation from the public Git object, verify the
installed package against the admitted SDK file pins, and exercise the
formal lifecycle and enrollment tests on Linux. Before public
integration, review the exact successor and obtain acceptance of the
new configuration and recorded limits. This transition leaves the
Studio authoring draft under its own review.
