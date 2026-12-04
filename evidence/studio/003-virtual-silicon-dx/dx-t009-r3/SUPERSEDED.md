# Superseded

This bundle (DX-T009 successor r3 on Studio `5ee4afdf64230da514e3c15e75e1227cf326c2eb`) is superseded by `../dx-t009-r4/`
(erratum E-32). Its files are unchanged and remain evidence only for that candidate and the claims they state. Corrections
(E-32; this file is not covered by `SHA256SUMS`):
- `run/studio/attempt-2/studio-junit.xml` is not well-formed XML: the sanitizer wrote `<VSDX_ROOT>` unescaped into a failure
  message (line 50). Escaping the placeholders gives 852 cases, 2 failures, 0 skipped, as the log and README state.
- README line 5 contains a stray `****`.
- "load bursts of a workload outside the build root" is not supported by the samples (they recorded nothing outside the rule);
  the cause of the bursts is not recorded. Its process rule counted build-root executables only under `toolchains/`, not
  anywhere under the build root as the 024 `gate_v2` rule does.
- The aborted counted run 1: its last sample (03:55:59Z) shows `arm-none-eabi-gdb`, two `bwrap`, `python3.13` and `renode`
  (all `@toolchains`) busy: the run's own PA processes, still running after the r3 trap had released the marker and exited
  (the trap did not stop the run's children). They were stopped by hand about 03:56Z with a `kill` of the remaining
  PA/sampler processes; no survivor listing was kept.
- "trials on the r3 candidate" (03:42–03:55Z): the trials before 03:47:02Z ran before `5ee4afdf` was committed, on the
  working tree that became it.
- The 024 explanation should read: the index checksum varies with the index's stat data (ctime, mtime, inode, device)
  recorded after `git checkout -f`, not with commit times.
- `predecessor-checks/x9r3-01-06-07-unit-on-f85072a0.txt` is an edited excerpt (one FAILED line appears twice), not raw output.
