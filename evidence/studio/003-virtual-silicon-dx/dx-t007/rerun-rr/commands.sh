#!/bin/bash
# Supplementary re-run of tests/contract/test_dx_roots.py (DX-T006 RR cases) on the same DX-T007 candidate after
# RR-01 failed once with stopReason startup-timeout in the full run (host load). Outside every repository.
. $VSDX_ROOT/dx-test-env.sh; cd "$STUDIO_DX_WT"
PYTHONDONTWRITEBYTECODE=1 timeout 1200 .venv/bin/python -m pytest -p no:cacheprovider -rA -v --basetemp=$TMPDIR/dx-t007-rr \
  --junitxml=$VSDX_ROOT/scratch/dx-t007-run/rerun-rr/junit.xml tests/contract/test_dx_roots.py > $VSDX_ROOT/scratch/dx-t007-run/rerun-rr/pytest.log 2>&1
