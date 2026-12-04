"""Record Linux host I/O pressure for diagnosis, outside the count verdict."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import time

pressure = Path("/proc/pressure/io")
stop = Path(sys.argv[1])
while not stop.exists():
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sample = " | ".join(pressure.read_text().splitlines()) if pressure.is_file() else "unavailable"
    print(f"{timestamp} {sample}", flush=True)
    time.sleep(10)
