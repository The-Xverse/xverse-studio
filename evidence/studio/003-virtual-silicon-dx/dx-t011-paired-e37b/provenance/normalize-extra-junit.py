"""Preserve valid XML when copied diagnostic JUnit contains a truncated path."""
import hashlib
from pathlib import Path
import runpy
import sys
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
kit = runpy.run_path("kit/sanitize.py")
pairs, host, user = kit["patterns"]()
tracked = Path("extras/provenance/diagnostic-junit-source.tsv")
with tracked.open("w", encoding="utf-8") as log:
    log.write("artifact\traw_sha256\tpublic_projection_sha256\n")
    for name in ("owner-tests.xml", "bd01-red.xml"):
        path = Path("extras/provenance/diagnosis") / name
        before = path.read_bytes()
        ET.fromstring(before)
        xml = kit["xml_escape_placeholders"](kit["sanitize"](before.decode(), pairs, host, user))
        for token in ("VOLUME", "UID"):
            xml = xml.replace("<" + token + ">", "&lt;" + token + "&gt;")
        ET.fromstring(xml)
        after = xml.encode()
        path.write_bytes(after)
        log.write(f"{name}\t{hashlib.sha256(before).hexdigest()}\t{hashlib.sha256(after).hexdigest()}\n")
