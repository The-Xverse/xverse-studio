"""Owned lifecycle of the AEB E/E digital twin. Fixed public entry points; no imported commands.

Reuses the classic demo's ownership, journal, cleanup and finish logic. The twin differs in what
it starts: a Zenoh router that also listens on the plant socket mounted into the sensor/actuator
model containers, CARLA, the VCU and the vehicle in their ``--ee-twin`` mode, and the seven
pre-created ECU containers in dependency order. Studio publishes no driver input; the driver
bridge observes only.
"""
from pathlib import Path
import hashlib
import os
import re
import signal
import subprocess
import sys
import time

from xverse_studio.storage.core import atomic, canonical, digest
from .installation import InstallationError, inspect, container_fact
from .twin_adapter import configuration
from .twin_installation import CONTAINERS, plant_socket_free, verify
from .worker import Cancelled, Demo, JournalOpenFailed, finish

NUMBER = r"-?\d+(?:\.\d+)?"
STATUS = re.compile(
    r"vc-hpc: armed=(?P<armed>\d) cfg=(?P<configuration>\d+) src=(?P<source>\d+) stage=(?P<stage>\d+) "
    rf"brake=(?P<brake>{NUMBER}) ttc=(?P<ttc>{NUMBER}) \| radar (?P<radar>\w+) age=\d+ms dist=(?P<distance>{NUMBER}) \| "
    rf"adas (?P<adas>\w+) age=\d+ms \| motion (?P<motion>\w+) age=\d+ms (?P<speed>{NUMBER}) km/h \| "
    r"rx ok/rej radar (?P<radar_ok>\d+)/(?P<radar_rej>\d+) adas (?P<adas_ok>\d+)/(?P<adas_rej>\d+) "
    r"motion (?P<motion_ok>\d+)/(?P<motion_rej>\d+) \| subs state=(?P<state_subs>\d+) brake=(?P<brake_subs>\d+)")
# Docker's --timestamps prefix (RFC 3339 with nanoseconds, UTC).
STAMP = re.compile(r"^(?P<time>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z) ")
KEY_MATERIAL = re.compile(rb"(\bkey\s+\S+\s+)[0-9A-Fa-f]{16,}")
READY_TIMEOUT_S = 150
CONTAINER_LOG_LINES = 4000
LOG_TIMEOUT_S = 5


def vc_status(text):
    """Parse the last Vehicle Control HPC status line into typed fields (None when absent or malformed).

    With Docker timestamps, the line's own time is kept as ``statusLineTime``: observations then carry
    the time the ECU printed the line, not the time Studio read it (SR-002)."""
    for line in reversed(text.splitlines()[-16:]):
        stamp = STAMP.match(line)
        match = STATUS.search(line)
        if match:
            value = match.groupdict()
            try:
                status = {key: (float(item) if key in ("brake", "ttc", "distance", "speed") else
                                item if key in ("radar", "adas", "motion") else int(item)) for key, item in value.items()}
            except ValueError:
                return None
            status["statusLineTime"] = stamp.group("time") if stamp else None
            return status
    return None


def redact(data):
    """Bounded safeguard for retained output: hide MACsec/SecOC key material if a tool echoes it (SR-011)."""
    return KEY_MATERIAL.sub(rb"\1<redacted>", data)


def ready(status):
    return bool(status) and status["radar"] == status["adas"] == status["motion"] == "sub" and \
        status["state_subs"] >= 1 and status["brake_subs"] >= 1


class TwinDemo(Demo):
    provider_id = "autoverse.ee-twin"  # SR-003: the journal names this provider
    provider_version = "0.1.0"

    def container_output(self, role, lines, timeout):
        """Output of an owned container since this run started it (SR-001/SR-002); None when unavailable."""
        claim = self.containers.get(role)
        if not claim or not claim.get("startedAt"):
            return None
        try:
            result = subprocess.run([self.installation["docker"], "logs", "--timestamps", "--since", claim["startedAt"],
                                     "--tail", str(lines), claim["identity"]["id"]], stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=timeout, check=False)
        except (OSError, subprocess.SubprocessError):
            return None
        return None if result.returncode else result.stdout + result.stderr

    def vc_status(self):
        output = self.container_output("vc-hpc", 8, LOG_TIMEOUT_S)
        if output is None or len(output) > 65536:
            return None
        return vc_status(output.decode(errors="replace"))

    def owned_processes_alive(self, roles):
        for role in roles:
            if role in self.processes and self.processes[role]["process"].poll() is not None:
                raise InstallationError("AUTOVERSE_COMPONENT_EXITED_" + role)

    def start_container(self, role):
        # As the classic provider, but `docker start` is not cancellable: a Stop during the start would
        # otherwise leave a running container whose start time was never recorded (SR-009).
        expected = self.installation["containers"][role]
        row = self.inspect_container(expected["id"])
        if container_fact(row) != expected or row["State"]["Running"]:
            raise InstallationError("AUTOVERSE_CONTAINER_BUSY_OR_CHANGED")
        intent = {"identity": expected, "intentAt": time.time(), "startedAt": None}
        self.containers[role] = intent
        self.register_phase_resource("containers", role)
        self.container_receipt()
        self.execute("start-" + role, [self.installation["docker"], "start", expected["id"]], cancellable=False)
        row = self.inspect_container(expected["id"])
        if not row["State"]["Running"] or container_fact(row) != expected:
            raise InstallationError("AUTOVERSE_CONTAINER_NOT_RUNNING_" + role)
        intent["startedAt"] = row["State"]["StartedAt"]
        self.container_receipt()
        self.state["runtimeStatus"]["components"][role] = "running"
        self.tick()

    def run(self):
        import fcntl  # This provider is admitted only on native Linux.
        from xverse_studio.xdl import XDLAdapter
        compiled = XDLAdapter().compile(self.snapshot["documents"])
        actual = configuration(self.snapshot["documents"], compiled)
        from .twin_adapter import AutoverseTwinProvider
        if digest(AutoverseTwinProvider(self.installation).descriptor()) != digest(self.snapshot.get("providerIdentity")):
            raise InstallationError("AUTOVERSE_PROVIDER_IDENTITY_CHANGED")
        if actual != self.request["configuration"] or compiled.get("planDigest") != self.snapshot["planDigest"] or compiled.get("semanticDigest") != self.snapshot["semanticDigest"]:
            raise InstallationError("EFFECTIVE_INPUT_MISMATCH")
        # The same lock as the classic demo of this Autoverse root: CARLA, ports and the VCU are shared.
        lock_path = Path("/tmp") / ("xverse-autoverse-" + str(os.getuid()) + "-" + hashlib.sha256(self.installation["root"].encode()).hexdigest()[:20] + ".lock")
        self.lock = os.fdopen(os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "a+")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise InstallationError("AUTOVERSE_INSTALLATION_OWNED") from None
        verify(self.installation)
        self.state.update(effectivePlanDigest=compiled["planDigest"], effectiveSemanticDigest=compiled["semanticDigest"])
        self.emit("run.state_changed", {"state": "preparing", "stateVersion": 1, "installationDigest": self.installation["identityDigest"]})
        r, i = Path(self.installation["root"]), self.installation
        plant = Path(i["plantSocketDir"]) / "zenoh.sock"
        self.phase("router")
        if plant_socket_free(i["plantSocketDir"]) == "stale":
            # Verified: an owned socket inode that refuses connections, left by an earlier router (SR-004).
            plant.unlink()
            self.emit("log.appended", {"severity": "info", "message": "Removed a stale plant socket with no listener."})
        self.launch("router", [i["zenohd"], "--listen", "tcp/127.0.0.1:7447", "--listen", "unixsock-stream/" + str(plant),
                               "--no-multicast-scouting", "--cfg", "scouting/gossip/enabled:false"])
        deadline = time.monotonic() + 15
        while not plant.exists():
            self.tick()
            if time.monotonic() > deadline or self.processes["router"]["process"].poll() is not None:
                raise InstallationError("AUTOVERSE_TWIN_ROUTER_NOT_READY")
        self.phase("simulator")
        self.launch("carla", [str(Path(i["carlaRoot"]) / "CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping"), "CarlaUE4", "-prefernvidia", "-quality-level=Epic", "-carla-rpc-port=2000", "-RenderOffScreen"], cwd=i["carlaRoot"])
        deadline = time.monotonic() + 120
        while True:
            try:
                self.execute("carla-probe", [i["python"], "-E", str(Path(__file__).with_name("carla_probe.py"))], timeout=8)
                break
            except InstallationError:
                if time.monotonic() >= deadline or self.processes["carla"]["process"].poll() is not None:
                    raise InstallationError("AUTOVERSE_CARLA_NOT_READY") from None
                self.wait(1)
        self.execute("carla-prepare", [i["python"], "-E", str(Path(__file__).with_name("carla_prepare.py"))], timeout=25)
        self.state["runtimeStatus"]["components"]["carla"] = "ready"
        self.phase("vcu")
        config = self.root / "zenoh.private.json5"
        atomic(config, canonical({"mode": "client", "connect": {"endpoints": ["tcp/127.0.0.1:7447"]}, "listen": {"endpoints": []}, "scouting": {"multicast": {"enabled": False}, "gossip": {"enabled": False}}}).encode())
        self.launch("vcu", [i["python"], "-E", str(r / "vecu/vcu_zenoh/src/main.py"), "--config", str(config), "--ee-twin"], cwd=str(r / "vecu/vcu_zenoh"))
        self.phase("ecu-network")
        for role in CONTAINERS:
            self.start_container(role)
        self.phase("ecu-service-discovery")
        deadline, status = time.monotonic() + READY_TIMEOUT_S, None
        while not ready(status):
            self.wait(1)
            self.owned_processes_alive(("router", "carla", "vcu"))  # SR-008
            for role, claim in self.containers.items():
                row = inspect(i["docker"], claim["identity"]["id"])
                if not row["State"]["Running"] or row["State"]["StartedAt"] != claim["startedAt"]:
                    raise InstallationError("AUTOVERSE_COMPONENT_EXITED_OR_REPLACED_" + role)
                self.tick()  # SR-013: keep commands and the bridge serviced between Docker calls
            status = self.vc_status()
            if time.monotonic() > deadline:
                raise InstallationError("AUTOVERSE_TWIN_SERVICES_NOT_READY")
        self.state["runtimeStatus"]["twin"] = {"vcHpc": status}
        self.emit("observation.available", {"observerId": "twin-vc-hpc", "scope": "owned_container_status_line", **status})
        self.phase("vehicle")
        examples = r / "bridges/carla/examples"
        self.launch("vehicle", [i["python"], "-E", str(Path(__file__).with_name("public_entry.py")), str(examples / "virtual_vehicle.py"), "--verbose", "--sync", "--host", "127.0.0.1", "--port", "2000", "--router", "127.0.0.1", "--res", "1280x960", "--filter", "vehicle.audi.etron", "--rolename", "ego_vehicle", "--signals-config", str(examples / "signals_config.json"), "--enable-camera-display", "--ee-twin"], cwd=str(examples))
        self.launch("driver", [i["python"], "-E", str(Path(__file__).with_name("zenoh_bridge.py")), "--duration", "1800", "--observe-only"], interactive=True)
        deadline = time.monotonic() + 120
        while not self.bridge_ready or self.state["inputTelemetry"].get("items", {}).get("speed", {}).get("status") != "observed":
            self.tick()
            self.owned_processes_alive(("router", "carla", "vcu", "vehicle", "driver"))  # SR-008
            if time.monotonic() > deadline:
                raise InstallationError("AUTOVERSE_VEHICLE_TELEMETRY_UNAVAILABLE")
        self.state.update(state="running", stateVersion=2, startedAt=time.time())
        self.state["runtimeStatus"]["phase"] = "running"
        self.state["runtimeStatus"]["components"].update(router="running", driver="observe_only", vehicle="speed_telemetry_observed", vcu="started")
        self.emit("run.state_changed", {"state": "running", "stateVersion": 2, "evidenceScope": "external_demo", "sourceClockMapping": "unavailable"})
        self.save()
        deadline, last_status, last_line = time.monotonic() + actual["durationSeconds"], 0, status.get("statusLineTime")
        while time.monotonic() < deadline:
            self.tick()
            for role in ("router", "carla", "vcu", "vehicle", "driver"):
                if self.processes[role]["process"].poll() is not None:
                    raise InstallationError("AUTOVERSE_COMPONENT_EXITED_" + role)
            if time.monotonic() - self.last_container_check >= 2:
                for role, claim in self.containers.items():
                    row = inspect(i["docker"], claim["identity"]["id"])
                    if (not row["State"]["Running"] or container_fact(row) != claim["identity"]
                            or row["State"]["StartedAt"] != claim["startedAt"]):
                        raise InstallationError("AUTOVERSE_COMPONENT_EXITED_OR_REPLACED_" + role)
                    self.tick()  # SR-013
                self.last_container_check = time.monotonic()
            if time.monotonic() - self.last_evidence >= 1:
                self.emit("observation.available", {"observerId": "autoverse-telemetry", "scope": "external_interface_receipts", **self.state["inputTelemetry"]})
                self.last_evidence = time.monotonic()
            if time.monotonic() - last_status >= 1:
                status = self.vc_status()
                # Only a new line is a new observation: a frozen ECU must not look live (SR-002).
                if status and status.get("statusLineTime") != last_line:
                    last_line = status.get("statusLineTime")
                    self.state["runtimeStatus"]["twin"] = {"vcHpc": status}
                    self.emit("observation.available", {"observerId": "twin-vc-hpc", "scope": "owned_container_status_line", **status})
                last_status = time.monotonic()

    def retain_outputs(self):
        # After every owned process and container is stopped (SR-006): keep each owned container's output
        # of this run only (since its recorded start, SR-001), bounded and with key material hidden.
        for role in self.containers:
            output = self.container_output(role, CONTAINER_LOG_LINES, 10)
            if output is None:
                continue
            try:
                with (self.root / (role + ".container.private.log")).open("wb") as out:
                    out.write(redact(output[-4 * 1024 * 1024:]))
            except OSError:
                pass


def main():
    try:
        demo = TwinDemo(Path(sys.argv[1]).resolve())
    except JournalOpenFailed:
        return 1
    signal.signal(signal.SIGTERM, lambda *_: setattr(demo, "stop_requested", True))
    signal.signal(signal.SIGINT, lambda *_: setattr(demo, "stop_requested", True))
    failed = False
    try:
        demo.run()
    except Cancelled:
        pass
    except Exception as error:
        failed = True
        demo.state["reason"] = str(error) if isinstance(error, InstallationError) else "AUTOVERSE_WORKER_FAILED_" + type(error).__name__
    return finish(demo, failed)


if __name__ == "__main__":
    raise SystemExit(main())
