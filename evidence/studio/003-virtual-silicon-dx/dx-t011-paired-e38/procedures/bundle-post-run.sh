#!/bin/bash
# Post-run evidence bundle assembly for DX-T011 (errata E-32, E-33, E-36; reviews X9R4-04, X9R4-05, X9R4-07, X9R5-06/07). Run from anywhere:
#   bundle.sh <run out dir> <extras dir> <README> <bundle name>
# Stages and verifies the evidence in scratch before placing it in Studio. Sanitizes text except the procedures.
# (copied as executed), re-parses every XML/JSON/JSONL file, refuses a README with a "****" or a "{{" left, writes
# SHA256SUMS, commits the bundle (identity sim), then checks at that commit that every listed file is committed with the
# listed hash (git cat-file) and writes the result next to the bundle; any failure stops with a non-zero exit.
set -eu
RUNOUT=$1; EXTRAS=$2; README=$3; NAME=$4
SCRATCH=$(cd "$(dirname "$0")" && pwd)
KIT=$SCRATCH/kit
STUDIO=$VSDX_ROOT/worktrees/studio-main-dx
REL=evidence/studio/003-virtual-silicon-dx/$NAME
DEST=$STUDIO/$REL
[ ! -e "$DEST" ] || { echo "bundle destination exists"; exit 2; }
(cd "$KIT" && sha256sum --quiet -c "$SCRATCH/run/kit-at-launch.sha256")
B=$(mktemp -d "$SCRATCH/bundle-staging.XXXXXXXX")
mkdir -p "$B/procedures/vscode-driver/ext"
cp -a "$RUNOUT" "$B/run"; rm -f "$B/run/.sampler-stop"
cp -a "$EXTRAS"/. "$B/"
cp "$README" "$B/README.md"
find "$B" -type f ! -name "*.png" -print0 | xargs -0 python3 -I "$KIT/sanitize.py"
for f in assemble.py browser.spec.ts bundle.sh commands.sh gate.py hostcheck.py live.py playwright.config.ts sanitize.py \
         io-pressure.py p0-argv.json s0-argv.json reservation.sh reservation-check.sh tracked-check.py start.py privacy-scan.py start-trial.sh candidate.env dx11_report.py paired-env.sh; do cp "$KIT/$f" "$B/procedures/"; done
cp "$KIT/vscode-driver/run.js" "$KIT/vscode-driver/gdb-wrapper.py" "$B/procedures/vscode-driver/"
cp "$KIT"/vscode-driver/ext/* "$B/procedures/vscode-driver/ext/"
cp "$SCRATCH/bundle-post-run.sh" "$SCRATCH/audit-run.py" "$B/procedures/"
cp "$SCRATCH/run/kit-at-launch.sha256" "$B/provenance/kit-at-launch.sha256"
python3 -I - "$B" <<'PY'
import json, sys, xml.etree.ElementTree as ET
from pathlib import Path
bad = []
for path in Path(sys.argv[1]).rglob("*"):
    try:
        if path.suffix == ".xml":
            ET.parse(path)
        elif path.suffix == ".json":
            json.loads(path.read_text())
        elif path.suffix == ".jsonl":
            [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    except Exception as error:
        bad.append(f"{path}: {error}")
readme = (Path(sys.argv[1]) / "README.md").read_text()
if "****" in readme or "{{" in readme:
    bad.append("README.md: '****' or '{{' present")
print("parse/README check:", "ok" if not bad else bad)
sys.exit(1 if bad else 0)
PY
python3 -I "$KIT/privacy-scan.py" "$B" "$B/run/privacy-scan.txt"  # E-36 (8): stops on any finding (the report holds counts only)
(cd "$B" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS && sha256sum -c --quiet SHA256SUMS)
chmod 755 "$B"
mv -T --no-clobber "$B" "$DEST"
[ ! -e "$B" ]
cd "$STUDIO"
git add -f "$REL"
git -c user.name=sim -c user.email=sim@localhost commit -q -m "DX-T011 E-38 paired successor evidence ($NAME/)" -m "Assembled by Codex from the completed exact-candidate run." -- "$REL"
COMMIT=$(git rev-parse HEAD)
OUTFILE=$REL.tracked-check.txt
{ echo "commit: $COMMIT"
  echo "command (from the Studio repository root): python3 -I $REL/procedures/tracked-check.py $COMMIT evidence/studio/003-virtual-silicon-dx/dx-t009-r1 evidence/studio/003-virtual-silicon-dx/dx-t009-r2 evidence/studio/003-virtual-silicon-dx/dx-t009-r3 evidence/studio/003-virtual-silicon-dx/dx-t009-r4 evidence/studio/003-virtual-silicon-dx/dx-t010 evidence/studio/003-virtual-silicon-dx/dx-t010-r1-studio-repeat evidence/studio/003-virtual-silicon-dx/dx-t010-r1 evidence/studio/003-virtual-silicon-dx/dx-t011 evidence/studio/003-virtual-silicon-dx/dx-t011-r1 evidence/studio/003-virtual-silicon-dx/dx-t011-r2 evidence/studio/003-virtual-silicon-dx/dx-t011-paired-main evidence/studio/003-virtual-silicon-dx/dx-t011-paired-e37b $REL"
  echo "--- output ---"
  python3 -I "$REL/procedures/tracked-check.py" "$COMMIT" evidence/studio/003-virtual-silicon-dx/dx-t009-r1 \
    evidence/studio/003-virtual-silicon-dx/dx-t009-r2 evidence/studio/003-virtual-silicon-dx/dx-t009-r3 evidence/studio/003-virtual-silicon-dx/dx-t009-r4 evidence/studio/003-virtual-silicon-dx/dx-t010 evidence/studio/003-virtual-silicon-dx/dx-t010-r1-studio-repeat evidence/studio/003-virtual-silicon-dx/dx-t010-r1 evidence/studio/003-virtual-silicon-dx/dx-t011 evidence/studio/003-virtual-silicon-dx/dx-t011-r1 evidence/studio/003-virtual-silicon-dx/dx-t011-r2 evidence/studio/003-virtual-silicon-dx/dx-t011-paired-main evidence/studio/003-virtual-silicon-dx/dx-t011-paired-e37b "$REL"
  echo "exit=$?"; } > "$OUTFILE" 2>&1 || true
cat "$OUTFILE"
grep -q "^exit=0$" "$OUTFILE"
