# dx-t010 — corrections (DX-T010 successor r1, erratum E-35; review `dx-t010-review-round1.md`)

This bundle stays hash-locked: `SHA256SUMS` and every file it lists are unchanged; this note is outside `SHA256SUMS`.

## X10-03 — the survivor counter `dx-t010-temporary`
The counter counts every process whose arguments contain the run path, including the run's own processes still alive
when the survivor block runs (`start.py`, `commands.sh`, its subshell, the sampler); agent-shell commands are already
excluded (`shell-snapshots`). Its value 6 therefore says nothing about survivors, and the README's attribution to the
operator's polling commands is not supported. The "no Renode/toolchain process left" clause rests on `run/quiet-after.txt`
(exit 0: no foreign or build-root process outside the run). From DX-T010 r1 the counter counts only processes outside the
run's own tree that name the run's temporary paths.

## X10-04 — the end-of-attempt load: cause not identified
README rows "while the part deleted its basetemp" (Studio attempt 3) and OI-T10-1 ("a likely contributor is in the
kit") are not supported by the samples: in attempt 3 load1 rose before the tests ended (7.51 at 21:18:53Z, pytest session
end 21:19:21Z), and in the repeat the same deletion produced load1 ≤ 2.02. The cause of the load is not identified; the
sample counts include the run's own processes. E-34's window rule was not decisive for the repeat's verdict (the repeat
is valid under the earlier window as well).

## X10-12 — record slips
- "On the candidate the scan passes with 9 sites": it finds 8.
- The kit's reservation marker text still read "owner: DX-T009 r4 evidence run" (`procedures/commands.sh`).
