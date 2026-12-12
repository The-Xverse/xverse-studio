# Attempt on the repaired preview (19:18): not counted

Both vehicles stopped before the obstacle (4.92 m and 5.04 m). Check 1 reported cleanup `unknown` for
the ADAS/AD HPC container: its stop took about 20 s because `someipd` ignores SIGTERM (consumer
finding TF-005). The S-CORE entrypoint now bounds the shutdown. The preview was restarted, so that
enrollment pins the changed entrypoint, and the two checks were repeated.
