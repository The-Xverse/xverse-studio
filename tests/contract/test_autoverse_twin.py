"""AEB E/E digital twin provider: blueprint, admission, enrollment guards and status parsing.

Offline contract tests; they start nothing and make no live-demo acceptance claim.
"""
import json
import socket
import subprocess
import tempfile
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from xverse_studio.blueprints import autoverse_twin
from xverse_studio.blueprints.autoverse_twin import NAMESPACE, documents, example, resources
from xverse_studio.connections import admission_diagnostics, admit_connections
from xverse_studio.providers.autoverse import twin_installation
from xverse_studio.providers.autoverse.installation import InstallationError
from xverse_studio.providers.autoverse.twin_adapter import EXTERNAL_CONTRACT, configuration
from xverse_studio.providers.autoverse.twin_worker import ready, vc_status
from xverse_studio.xdl import XDLAdapter
from xverse_studio.xdl.examples import dump_yaml

STATUS_LINE = ("vc-hpc: armed=1 cfg=0 src=1 stage=4 brake=1.00 ttc=-1.00 | radar sub age=14ms dist=4.8 | adas sub "
               "age=7ms | motion sub age=4ms 0.0 km/h | rx ok/rej radar 857/0 adas 1116/0 motion 1562/0 | subs state=1 brake=1")


def test_twin_blueprint_compiles_and_maps_exactly():
    source = documents()
    compiled = XDLAdapter().compile(source)
    assert compiled["valid"], compiled
    config = configuration(source, compiled)
    assert config["inputSurface"] == "external-driver" and config["durationSeconds"] == 600
    assert configuration({"xdl/" + k: v for k, v in source.items()}, compiled)
    assert configuration({**source, "other/system.xdl.yaml": source["system.xdl.yaml"]}, compiled) is None


@pytest.mark.parametrize("change", ["duration-ok", "duration-high", "surface", "route"])
def test_twin_admission_rejects_semantic_edits(change):
    source = documents()
    yaml = YAML(typ="safe")
    scenario, system = yaml.load(source["scenario.xdl.yaml"]), yaml.load(source["system.xdl.yaml"])
    if change == "duration-ok":
        scenario["extensions"][NAMESPACE]["durationSeconds"] = 30
    elif change == "duration-high":
        scenario["extensions"][NAMESPACE]["durationSeconds"] = 1801
    elif change == "surface":
        scenario["extensions"][NAMESPACE]["inputSurface"] = "native-pygame"
    else:
        system["spec"]["flows"] = system["spec"]["flows"][1:]
    source["scenario.xdl.yaml"], source["system.xdl.yaml"] = dump_yaml(scenario), dump_yaml(system)
    compiled = XDLAdapter().compile(source)
    result = configuration(source, compiled)
    assert (result is not None and result["durationSeconds"] == 30) if change == "duration-ok" else result is None


def test_twin_external_contract_admission_and_example_registration():
    source = documents()
    provider = {"providerId": "autoverse.ee-twin", "connectionContracts": {"externalRuntime": EXTERNAL_CONTRACT}}
    assert not admission_diagnostics(admit_connections(source, {"diagnostics": []}, provider))
    assert admission_diagnostics(admit_connections(source, {"diagnostics": []}, {**provider, "providerId": "autoverse.demo"}))
    from xverse_studio.xdl.examples import examples
    ids = [entry["id"] for entry in examples()]
    assert "autoverse-ee-twin" in ids and "autoverse-classic" in ids
    assert example()["providerId"] == "autoverse.ee-twin"


def test_twin_blueprint_has_no_machine_paths_or_commands():
    text = json.dumps(resources()) + (Path(autoverse_twin.__file__).with_name(autoverse_twin.CONTRACT_FILE)).read_text()
    for forbidden in ("/home/", "/media/", "/tmp/", "docker ", "bash", "zenohd", "python"):
        assert forbidden not in text


def test_vc_status_parsing_and_readiness():
    status = vc_status("noise\n" + STATUS_LINE + "\nvc-e2e: radar ok=1\n")
    assert status["armed"] == 1 and status["source"] == 1 and status["brake"] == 1.0 and status["adas_ok"] == 1116
    assert ready(status)
    assert not ready(vc_status(STATUS_LINE.replace("adas sub", "adas unsub")))
    assert not ready(vc_status(STATUS_LINE.replace("subs state=1", "subs state=0")))
    assert vc_status("vc-hpc: starting") is None and not ready(None)


def short_directory():
    # AF_UNIX paths are limited to 107 bytes and the check runner points TMPDIR at a long path; this
    # Linux-only provider's tests therefore use a short, removed-afterwards directory under /tmp.
    return tempfile.TemporaryDirectory(prefix="xs-", dir="/tmp" if Path("/tmp").is_dir() else None)


def test_plant_socket_guard():
    # A short directory: AF_UNIX paths are limited to 107 bytes, and the check runner's base temp is long.
    with short_directory() as short:
        _plant_socket_guard(Path(short))


def _plant_socket_guard(tmp_path):
    assert twin_installation.plant_socket_free(tmp_path) == "absent"
    path = tmp_path / "zenoh.sock"
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    listener.listen(1)
    with pytest.raises(InstallationError, match="PLANT_SOCKET_BUSY"):
        twin_installation.plant_socket_free(tmp_path)
    listener.close()
    assert twin_installation.plant_socket_free(tmp_path) == "stale"
    with pytest.raises(InstallationError, match="PLANT_SOCKET_DIR_UNAVAILABLE"):
        twin_installation.plant_socket_free(tmp_path / "missing")


def _row(name, running=False, label="aeb-ee-twin", privileged=False, restart="no", host=None, mounts=()):
    # The host configuration the twin's installer creates: no network, NET_ADMIN, the hub's PID namespace.
    config = {"RestartPolicy": {"Name": restart}, "Privileged": privileged, "NetworkMode": "none", "IpcMode": "private",
              "CapAdd": ["CAP_NET_ADMIN"], "PidMode": "" if name == "aebtwin-hub" else "container:id-aebtwin-hub"}
    return {"Id": "id-" + name, "Image": "sha256:img", "Name": "/" + name, "State": {"Running": running},
            "Config": {"Labels": {"io.xverse.twin": label} if label else {}},
            "HostConfig": {**config, **(host or {})}, "Mounts": list(mounts)}


@pytest.mark.parametrize("fault,code", [
    ({"running": True}, "BUSY_OR_RESTARTING"), ({"restart": "always"}, "BUSY_OR_RESTARTING"),
    ({"label": None}, "UNRECOGNIZED"), ({"privileged": True}, "UNRECOGNIZED"),
    # SR-005: the label is not trusted; a wider host configuration is refused.
    ({"host": {"CapAdd": ["ALL"]}}, "UNRECOGNIZED"), ({"host": {"PidMode": "host"}}, "UNRECOGNIZED"),
    ({"host": {"NetworkMode": "host"}}, "UNRECOGNIZED"), ({"host": {"SecurityOpt": ["seccomp=unconfined"]}}, "UNRECOGNIZED"),
    ({"host": {"Devices": [{"PathOnHost": "/dev/mem"}]}}, "UNRECOGNIZED"),
    ({"mounts": [{"Type": "bind", "Source": "/var/run/docker.sock", "RW": True}]}, "UNRECOGNIZED")])
def test_enrollment_refuses_running_restarting_unlabelled_or_privileged_containers(tmp_path, monkeypatch, fault, code):
    root = tmp_path / "autoverse"
    for relative in (twin_installation.TWIN_FILES + [twin_installation.SCORE + "/" + f for f in twin_installation.SCORE_HOST_FILES]
                     + twin_installation.COMPONENT_FILES):
        (root / relative if not relative.startswith(twin_installation.TWIN + "/") else root / relative).parent.mkdir(parents=True, exist_ok=True)
    for relative in twin_installation.TWIN_FILES:
        (root / twin_installation.TWIN / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / twin_installation.TWIN / relative).write_bytes(b"x")
    for relative in [twin_installation.SCORE + "/" + f for f in twin_installation.SCORE_HOST_FILES] + twin_installation.COMPONENT_FILES:
        (root / relative).write_bytes(b"x")
    carla = tmp_path / "carla-simulator"
    (carla / "CarlaUE4/Binaries/Linux").mkdir(parents=True)
    (carla / "CarlaUE4.sh").write_bytes(b"x")
    (carla / "CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping").write_bytes(b"x")
    monkeypatch.setattr(twin_installation.shutil, "which", lambda name: "/usr/bin/true")
    monkeypatch.setattr(twin_installation, "command", lambda argv, timeout=15: json.dumps(
        {"python": "3", "packages": {}, "moduleFiles": {}}).encode())
    monkeypatch.setattr(twin_installation, "file_digest", lambda path: "sha256:0")
    rows = {name: _row(name) for name in twin_installation.CONTAINERS.values()}
    rows["aebtwin-chassis-zone"] = _row("aebtwin-chassis-zone", **fault)
    monkeypatch.setattr(twin_installation, "inspect", lambda docker, name: rows[name])
    monkeypatch.setattr(twin_installation, "container_file_digest", lambda *a: "sha256:0")
    monkeypatch.setenv("DISPLAY", ":0")
    with pytest.raises(InstallationError, match=code):
        twin_installation.enroll(root)


# --- Review repairs (evidence/studio/autoverse-ee-twin/review.md) ---------------------------------------

def test_plant_socket_guard_never_removes_what_it_cannot_prove_stale(monkeypatch):
    with short_directory() as short:
        directory = Path(short)
        (directory / "zenoh.sock").mkdir()  # not a socket inode: never removed (SR-004)
        with pytest.raises(InstallationError, match="PLANT_SOCKET_BUSY"):
            twin_installation.plant_socket_free(directory)
        (directory / "zenoh.sock").rmdir()
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(directory / "zenoh.sock"))
        listener.close()

        def busy(self, address):
            raise BlockingIOError(11, "Resource temporarily unavailable")
        monkeypatch.setattr(socket.socket, "connect", busy)
        with pytest.raises(InstallationError, match="PLANT_SOCKET_BUSY"):  # EAGAIN is not proof of no listener
            twin_installation.plant_socket_free(directory)
        monkeypatch.undo()
        assert twin_installation.plant_socket_free(directory) == "stale"  # refused: no listener


def test_vc_status_keeps_line_time_and_rejects_malformed_numbers():
    status = vc_status("2026-12-12T18:28:11.123456789Z " + STATUS_LINE + "\n")
    assert status["statusLineTime"] == "2026-12-12T18:28:11.123456789Z" and ready(status)
    assert vc_status(STATUS_LINE)["statusLineTime"] is None
    assert vc_status(STATUS_LINE.replace("brake=1.00", "brake=-")) is None  # SR-007: no ValueError
    assert vc_status(STATUS_LINE.replace("dist=4.8", "dist=1.2.3")) is None


def test_twin_journal_source_is_its_own_provider():
    from xverse_studio.providers.autoverse.worker import Demo
    from xverse_studio.providers.autoverse.twin_worker import TwinDemo
    from xverse_studio.blueprints.autoverse_twin import PROVIDER_ID
    assert TwinDemo.SOURCE["providerId"] == PROVIDER_ID  # SR-003
    assert Demo.SOURCE["providerId"] == "autoverse.demo"


def test_container_output_is_this_runs_only_and_retained_after_stop_with_keys_hidden(tmp_path, monkeypatch):
    from xverse_studio.providers.autoverse import twin_worker
    demo = object.__new__(twin_worker.TwinDemo)
    demo.installation = {"docker": "/usr/bin/docker"}
    demo.root = tmp_path
    demo.containers = {"vc-hpc": {"identity": {"id": "abc"}, "startedAt": "2026-12-12T18:28:10.029989607Z"},
                       "radar": {"identity": {"id": "def"}, "startedAt": None}}
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"+ ip macsec add ms20 tx sa 0 on pn 1 key 00 0123456789abcdef0123456789abcdef\n", b"")
    monkeypatch.setattr(twin_worker.subprocess, "run", run)
    demo.retain_outputs()
    assert calls == [["/usr/bin/docker", "logs", "--timestamps", "--since", "2026-12-12T18:28:10.029989607Z", "--tail", "4000", "abc"]]
    retained = (tmp_path / "vc-hpc.container.private.log").read_bytes()
    assert b"0123456789abcdef" not in retained and b"key 00 <redacted>" in retained  # SR-011
    assert not (tmp_path / "radar.container.private.log").exists()  # no recorded start: nothing attributed (SR-001)


def test_twin_implementation_identity_covers_its_modules_and_is_separate_from_the_classic():
    from xverse_studio.providers.autoverse import twin_adapter
    here = Path(twin_adapter.__file__).parent
    assert all((here / name).is_file() for name in twin_adapter.IMPLEMENTATION_FILES)  # SR-010
    assert "adapter.py" in twin_adapter.IMPLEMENTATION_FILES and "../../blueprints/autoverse_twin.py" in twin_adapter.IMPLEMENTATION_FILES
    source = (here / "adapter.py").read_text()
    assert 'not p.name.startswith("twin_")' in source

