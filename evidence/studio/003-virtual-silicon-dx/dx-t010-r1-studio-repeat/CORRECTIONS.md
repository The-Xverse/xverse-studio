# dx-t010-r1-studio-repeat — corrections (DX-T010 successor r1, erratum E-35; review `dx-t010-review-round1.md`)

This bundle stays hash-locked: `SHA256SUMS` and every file it lists are unchanged; this note is outside `SHA256SUMS`.

- **X10-03:** "the operator's polling commands match it" (`dx-t010-temporary=6`) is not supported: the counter matches the
  run's own processes still alive at the survivor block (`start.py`, `commands.sh`, its subshell, the sampler). No
  toolchain process outside the run remained per `run/quiet-after.txt`.
- **X10-04:** E-34's window rule was not decisive for this repeat's verdict: the samples up to the old window end stay
  at or below 2.46, so the attempt is valid under the earlier window as well.
- **X10-10:** the stale runtime key directory (`leftover-runtime-dir.txt`, 22:14:40Z) was very likely left by CL-09
  (`test_cl09_launcher_killed_relaunch_debug_discards_the_orphaned_handle`, about 22:14:39–22:14:50Z), which SIGKILLs a
  launcher after `debug`; from DX-T010 r1 every DX test runs with its own runtime directory and fails when it leaves a
  stale key directory behind.
- **X10-12:** "the full diff" (`kit/repeat-kit.diff`) covers `commands.sh` and `assemble.py`; `procedures/bundle.sh` also
  differs from `dx-t010`'s copy (the commit message and the tracked-check list; assembly only, not part of the run).
