# dx-t009-r4 — corrections (DX-T010, erratum E-33; review `dx-t009-review-round5.md`)

This bundle stays hash-locked: `SHA256SUMS` and every file it lists are unchanged. This note is outside `SHA256SUMS`.
It is the M1-DX evidence basis before the M2 integration (DX-T009 closed after review rounds 1–5); DX-T010 re-runs
every M1-DX case on the integrated pair (`../dx-t010/`).

## X9R5-02 — void Studio attempts: cause not identified
The README's Parts table ("external pytest") and History ("two Studio attempts void (external load)") read as a cause.
The samples (`run/host-samples.log`) do not support one:
- Studio attempt 1 (09:07:21–10:17:27Z): 206 samples above 8.0; 64 samples recorded an external pytest; 50 of the 206
  coincide with one. Load first exceeded 8.0 at 09:19:37Z, before the first external sample (09:19:57Z); between
  09:37 and 09:48Z, 14 of the 15 samples with an external pytest had load1 at or below 8.0 (recomputed for this note).
- Studio attempt 2 (10:19:08–11:26:44Z): 15 samples above 8.0 (11:17:03–11:19:24Z), none with an external process;
  its 21 external-pytest samples (10:24–10:47Z) all had load1 at or below 8.0.

The cause of both voids is not identified. The gate rule records only pytest, playwright and renode processes outside
the build root; any other workload is invisible to it. The Gate row's sentence is literally true and stays.

## X9R5-06 — statements without retained support
- "It supersedes `../dx-t009-r3/` …, which is unchanged": only r3's hash-listed files are unchanged; `eec56291`
  changed `../dx-t009-r3/SUPERSEDED.md` (its corrections, +20 lines).
- "The reservation marker was removed by the run's exit trap" (Survivors): no retained observation supports it;
  `run/quiet-after.txt` runs before the exit trap and does not report the run's own marker. The operator's check
  after the run (2026-12-01T12:50:51Z, `ls HOST-RESERVED`: absent) was not retained in the bundle. DX-T010's start
  wrapper writes `marker-after-exit.txt` after the run's exit.
- `aborted-run-1/ABORTED.txt` names no stop command and keeps no output. Transcribed from the operator session (not
  a retained file): the processes were selected with `ps -eo pid,ppid,comm,args`, filtered by the patterns
  `dx-t009r4|test_dx_pause|renode|bwrap --unshare|arm-none-eabi-gdb|xverse-studio-dx`, sent SIGTERM, and after 10 s any
  remaining match was sent SIGKILL; the output was the name count (arm-none-eabi-gdb 1, bwrap 2, python 2, python3 1,
  renode 1, timeout 1), then 0 matching processes, and `hostcheck.py check` reported `foreign=0 busy=0`.

## X9R5-07 — record slips
- E-32 (3) cites "(`pred/`)": in this bundle the directory is `predecessor-checks/`.
- `latency/run.sh` is sanitized (`<VSDX_ROOT>` placeholders) like every file outside `procedures/`; it is not the
  script byte for byte as executed.
- The stale comment in `tests/contract/test_dx_ide_templates.py` (`as debuggerArgs ["-nx"]`) is corrected in DX-T010.

## X9R5-04, X9R5-05
The `remotetimeout` trade-off (a stub that keeps its socket open but stops answering now holds GDB for minutes), the
supporting non-counted data (every GDB-based DX case passed in void Studio attempt 1 at load1 up to 48.35) and the
latency run's source tree are recorded in E-33 (7). The forwarder wording is narrowed in E-33 (8): byte-transparent
for well-formed allowed traffic within one connection; a forwarder-originated refusal can interleave inside a stub
packet split across two reads; a session accepts a single attach.
