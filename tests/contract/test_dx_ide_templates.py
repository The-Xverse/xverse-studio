"""DX-T007: VS Code templates and `xverse-dx ide-init` (platform 025 contracts/ide-templates.md section 5).

IT-01..IT-11. Every case runs the installed console script `xverse-dx` as a subprocess against a real
`xverse-studio-dx` launcher subprocess (dev lane, `--local-client`; `tests/dx_native.py`), on fresh workspace
directories. IT-06 replays the generated attach configuration as GDB/MI stimuli against a real Renode/Verilator
debug session started by `xverse-dx debug` (live MI, not a recorded replay). IT-11 starts its own launcher without
`XDG_RUNTIME_DIR`, so the backend publishes the `/tmp/xverse-dx-<uid>` socket base. Expected files are rendered by
the test from the contract template files (not from the module under test). Every `--json` output is validated
against the Studio schema copy. Nothing here runs a task of a generated or sample `tasks.json`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

import dx_native as N
import xverse_studio_dx
from xverse_studio_dx.cli import ide
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

XDX = N.BIN / "xverse-dx"
SCHEMAS = Path(xverse_studio_dx.__file__).parent / "schemas"
LABEL = "build firmware-v1"
ELF = "build/firmware-v1.elf"
FORBIDDEN = ("clientSecret", "cookie", "csrf", "svdFile", "svdPath", "rtos", "graphConfig", '"request": "launch"',
             "monitor reset", "loadFiles", "flash")
POST_ATTACH = ["set mem inaccessible-by-default on", "mem 0x00000000 0x00010000 rw", "mem 0x20000000 0x20010000 rw",
               "monitor start"]
GENERATED_LABELS = ["xverse-dx: debug session", "xverse-dx: stop session"]
JSONC_LAUNCH = b'{\n  // my own configuration\n  "version": "0.2.0",\n  "configurations": []\n}\n'
JSONC_TASKS = (b'{\n  // build\n  "version": "2.0.0",\n  "tasks": [{"label": "build firmware-v1", "type": "shell", '
               b'"command": "make"},]\n}\n')


# -- schema and strict JSON ---------------------------------------------------------------------------------------

def _registry():
    output = json.loads((SCHEMAS / "cli-output.schema.json").read_text())
    readiness = json.loads((SCHEMAS / "debug-readiness.schema.json").read_text())
    registry = Registry().with_resources([(output["$id"], Resource.from_contents(output)),
                                          (readiness["$id"], Resource.from_contents(readiness))])
    return output, registry


OUTPUT, REGISTRY = _registry()
VALIDATOR = Draft202012Validator(OUTPUT, registry=REGISTRY)
CONFIG_VALIDATOR = Draft202012Validator({"$ref": OUTPUT["$id"] + "#/$defs/workspaceConfig"}, registry=REGISTRY)


def strict(data: bytes):
    def pairs(items):
        result = {}
        for key, value in items:
            assert key not in result, f"duplicate key {key}"
            result[key] = value
        return result

    def constant(name):
        raise AssertionError(f"non-finite number {name}")

    return json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)


def expected(template_name: str, values: dict) -> bytes:
    """The contract template file with each token replaced by its JSON-escaped value (test-side rendering)."""
    text = (N.env_path("DX_PLATFORM_CONTRACTS") / "ide-templates" / template_name).read_text()
    for token, value in values.items():
        text = text.replace("{{" + token + "}}", json.dumps(value, ensure_ascii=False)[1:-1])  # as the generator (X7-06)
    assert "{{" not in text
    return text.encode()


def H(data: bytes) -> str:
    return N.H(data)


# -- CLI runner -----------------------------------------------------------------------------------------------------

class Result:
    def __init__(self, argv, completed):
        self.argv, self.code, self.stdout, self.stderr = argv, completed.returncode, completed.stdout, completed.stderr
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        assert len(lines) == 1, f"exactly one JSON object expected on stdout: {completed.stdout!r} {completed.stderr}"
        self.value = json.loads(lines[0])
        errors = [error.message for error in VALIDATOR.iter_errors(self.value)]
        assert not errors, (errors, self.value)
        assert self.value["exitCode"] == self.code and self.value["command"] in ("ide-init", "debug", "stop")
        assert len(completed.stderr.splitlines()) <= 200

    @property
    def result(self):
        return self.value["result"]

    @property
    def error(self):
        return self.value["error"]


def cli_env(extra=None):
    environment = {**os.environ, "BROWSER": "true", "PYTHONDONTWRITEBYTECODE": "1"}
    environment.pop("DISPLAY", None)
    environment.update(extra or {})
    return environment


def xdx(launcher, workspace: Path, *args, env=None, executable=XDX, timeout=240) -> Result:
    argv = [str(executable), *args, "--workspace", str(workspace), "--data-dir", str(launcher.data),
            "--local-client-dir", str(launcher.credential), "--json"]
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env or cli_env())
    return Result(argv, completed)


def ide_init(launcher, workspace: Path, *extra, label=LABEL, **kwargs) -> Result:
    return xdx(launcher, workspace, "ide-init", "--build-task", label, "--elf", ELF, *extra, **kwargs)


def config_of(workspace: Path) -> dict:
    return strict((workspace / ".xverse-dx" / "config.json").read_bytes())


def snapshot(directory: Path) -> dict:
    return {str(path.relative_to(directory)): path.read_bytes() for path in sorted(directory.rglob("*"))
            if path.is_file()}


def new_workspace(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    path.mkdir()
    return path


# -- fixtures -------------------------------------------------------------------------------------------------------

def _stop(launcher):
    if launcher.process.poll() is None:
        launcher.stop(signal.SIGTERM, timeout=30)


@pytest.fixture(scope="module")
def launcher(tmp_path_factory):
    instance = N.Launcher(tmp_path_factory.mktemp("it-launcher")).wait_up()
    yield instance
    _stop(instance)
    assert N.reap_survivors() == 0


@pytest.fixture(scope="module")
def fw():
    return N.firmware()


@pytest.fixture(scope="module")
def initialized(launcher, tmp_path_factory):
    """IT-01's stimulus: `ide-init --write` in an empty workspace (shared by IT-01, IT-03 and IT-06)."""
    workspace = tmp_path_factory.mktemp("it01") / "ws"
    workspace.mkdir()
    return workspace, ide_init(launcher, workspace, "--write")


# == IT-01 .. IT-05 =================================================================================================

def test_it01_empty_workspace_write_creates_both_files_equal_to_the_templates(launcher, initialized):
    workspace, result = initialized
    assert result.code == 0, (result.value, result.stderr)
    value = result.result
    assert value["applied"] is True and value["tasksMerged"] is False
    assert value["previewFiles"] == [".xverse-dx/ide/launch.json", ".xverse-dx/ide/tasks.json"]
    assert set(value["written"]) == {".xverse-dx/.gitignore", ".xverse-dx/config.json", ".xverse-dx/ide/launch.json",
                                     ".xverse-dx/ide/tasks.json", ".vscode/launch.json", ".vscode/tasks.json"}
    config = config_of(workspace)
    assert not list(CONFIG_VALIDATOR.iter_errors(config))
    status = launcher.status()
    key = config["workspaceKey"]
    assert re.fullmatch(r"w-[0-9a-f]{16}", key) and value["workspaceKey"] == key
    assert config["socketPath"] == f"{status['socketBase']}/xverse-dx/{key}/gdb.sock"
    assert (config["hdkId"], config["hdkVersion"]) == (status["hdk"]["hdkId"], status["hdk"]["version"])
    assert config["armToolchainDir"] == os.path.dirname(os.path.abspath(shutil.which("arm-none-eabi-gdb")))
    assert config["xverseDxPath"] == str(XDX.resolve()) and config["dataDir"] == str(launcher.data)
    assert config["projectId"] == value["projectId"] and config["irqConnected"] is True
    assert (config["buildTaskLabel"], config["elfPath"]) == (LABEL, ELF)
    launch = (workspace / ".vscode" / "launch.json").read_bytes()
    tasks = (workspace / ".vscode" / "tasks.json").read_bytes()
    assert launch == expected("launch.json.template", {"GDB_SOCKET_PATH": config["socketPath"],
                                                       "ARM_TOOLCHAIN_DIR": config["armToolchainDir"]})
    assert tasks == expected("tasks.json.template", {"XVERSE_DX": config["xverseDxPath"], "BUILD_TASK_LABEL": LABEL})
    strict(launch), strict(tasks)
    assert (workspace / ".xverse-dx" / "ide" / "launch.json").read_bytes() == launch
    assert (workspace / ".xverse-dx" / "ide" / "tasks.json").read_bytes() == tasks
    assert (config["generatedLaunchSha256"], config["generatedTasksSha256"]) == (H(launch), H(tasks))
    modes = {name: stat.S_IMODE(os.stat(workspace / name).st_mode)
             for name in (".xverse-dx", ".xverse-dx/config.json", ".xverse-dx/.gitignore", ".xverse-dx/ide",
                          ".xverse-dx/ide/launch.json")}
    assert modes == {".xverse-dx": 0o700, ".xverse-dx/config.json": 0o600, ".xverse-dx/.gitignore": 0o644,
                     ".xverse-dx/ide": 0o700, ".xverse-dx/ide/launch.json": 0o600}
    assert (workspace / ".xverse-dx" / ".gitignore").read_bytes() == b"*\n"
    assert "absolute host paths" in result.stderr
    project = launcher.get(f"/api/v1/projects/{value['projectId']}")[1]
    assert project["name"] == f"ws (DX) {key}"


def test_it02_existing_jsonc_files_are_left_byte_identical_and_previews_written(launcher, tmp_path):
    workspace = new_workspace(tmp_path, "jsonc")
    (workspace / ".vscode").mkdir()
    (workspace / ".vscode" / "launch.json").write_bytes(JSONC_LAUNCH)
    (workspace / ".vscode" / "tasks.json").write_bytes(JSONC_TASKS)
    before = {name: H((workspace / ".vscode" / name).read_bytes()) for name in ("launch.json", "tasks.json")}
    result = ide_init(launcher, workspace, "--write")
    assert result.code == 0, (result.value, result.stderr)
    assert {name: H((workspace / ".vscode" / name).read_bytes()) for name in ("launch.json", "tasks.json")} == before
    assert result.result["applied"] is False and result.result["tasksMerged"] is False
    assert not {".vscode/launch.json", ".vscode/tasks.json"} & set(result.result["written"])
    config = config_of(workspace)
    assert config["generatedLaunchSha256"] is None and config["generatedTasksSha256"] is None
    strict((workspace / ".xverse-dx" / "ide" / "launch.json").read_bytes())
    strict((workspace / ".xverse-dx" / "ide" / "tasks.json").read_bytes())
    assert "not strict JSON" in result.stderr and "build-task check was skipped" in result.stderr
    assert "left unchanged" in result.stderr


def test_it03_generated_files_hold_no_secret_svd_rtos_launch_flash_or_reset(initialized):
    workspace, result = initialized
    assert result.code == 0
    files = [workspace / ".vscode" / "launch.json", workspace / ".vscode" / "tasks.json",
             workspace / ".xverse-dx" / "ide" / "launch.json", workspace / ".xverse-dx" / "ide" / "tasks.json"]
    for path in files:
        text = path.read_text()
        for needle in FORBIDDEN:
            assert needle.lower() not in text.lower(), (path.name, needle)
    (configuration,) = strict(files[0].read_bytes())["configurations"]
    assert configuration["liveWatch"] == {"enabled": False} and configuration["request"] == "attach"
    assert configuration["postAttachCommands"] == POST_ATTACH
    assert configuration["servertype"] == "external" and configuration["debuggerArgs"] == ["-nx", "-iex", "set remotetimeout 30"]  # E-32
    assert configuration["overrideAttachCommands"] == [] and configuration["breakAfterReset"] is True
    assert configuration["rttConfig"] == {"enabled": False} and configuration["swoConfig"] == {"enabled": False}
    template = strict((N.env_path("DX_PLATFORM_CONTRACTS") / "ide-templates" / "launch.json.template").read_bytes())
    assert configuration["postAttachCommands"] == template["configurations"][0]["postAttachCommands"]


def test_it04_a_label_with_quote_and_backslash_is_escaped_and_round_trips(launcher, tmp_path):
    label = 'build "fw" \\ v1'
    workspace = new_workspace(tmp_path, "escape")
    result = ide_init(launcher, workspace, "--write", label=label)
    assert result.code == 0, (result.value, result.stderr)
    raw = (workspace / ".vscode" / "tasks.json").read_bytes()
    assert b'"build \\"fw\\" \\\\ v1"' in raw
    tasks = strict(raw)["tasks"]
    assert tasks[0]["dependsOn"] == [label] and config_of(workspace)["buildTaskLabel"] == label
    assert raw == expected("tasks.json.template", {"XVERSE_DX": str(XDX.resolve()), "BUILD_TASK_LABEL": label})


def test_it05_embedded_templates_match_contract():
    """`test_embedded_templates_match_contract` of ide-templates.md (IT-05)."""
    contracts = N.env_path("DX_PLATFORM_CONTRACTS") / "ide-templates"
    assert ide.LAUNCH_TEMPLATE.encode("utf-8") == (contracts / "launch.json.template").read_bytes()
    assert ide.TASKS_TEMPLATE.encode("utf-8") == (contracts / "tasks.json.template").read_bytes()


# == IT-06: the generated attach configuration replayed as live MI stimuli against a real session ==================

def _mi_cli(gdb, command):
    return gdb.command('-interpreter-exec console "' + command + '"')


def test_it06_generated_attach_commands_against_a_real_session(launcher, initialized):
    """The session runs the reference ELF of the admitted M0 bundle (`$RTL_BUNDLE/firmware.elf`, reset vector
    0x5d, elf-admission.md E-01), the ELF IT-06 names; the sample firmware's reset vector is 0x65."""
    workspace, result = initialized
    assert result.code == 0
    (workspace / "build").mkdir(exist_ok=True)
    reference = workspace / "build" / "reference-firmware.elf"
    shutil.copyfile(N.env_path("RTL_BUNDLE") / "firmware.elf", reference)
    # elf-admission.md E-01 names this ELF (review X7-11): a different bundle fails here, not as a PC mismatch.
    assert H(reference.read_bytes()) == "sha256:0945be9ea768b0b12e466097697bea590062af332de65270e45b0758a72f43ef"
    debug = xdx(launcher, workspace, "debug", "--elf", "build/reference-firmware.elf")
    assert debug.code == 0, (debug.value, debug.stderr)
    gdb = None
    try:
        (configuration,) = strict((workspace / ".vscode" / "launch.json").read_bytes())["configurations"]
        target = configuration["gdbTarget"]
        assert target == debug.result["debug"]["attach"]["socketPath"] == config_of(workspace)["socketPath"]
        elf = workspace / ".xverse-dx" / "session" / "firmware.elf"
        assert configuration["executable"] == "${workspaceFolder}/.xverse-dx/session/firmware.elf"
        assert H(elf.read_bytes()) == H(reference.read_bytes())
        gdb = N.GdbMi(elf)  # -iex "set remotetimeout 30" --interpreter=mi2 -nx, as debuggerArgs (E-32, E-33 (4))
        connected, lines = gdb.command(f"-target-select extended-remote {target}")
        assert connected and "^connected" in connected, lines
        frame = re.search(r'frame=\{[^}]*addr="(0x[0-9a-f]+)"[^}]*func="([^"]*)"', "\n".join(lines))
        assert frame and frame.groups() == ("0x00000000", "vectors"), lines  # before monitor start
        *regions, start = configuration["postAttachCommands"]
        for command in regions:
            answer, lines = _mi_cli(gdb, command)
            assert answer and "^done" in answer, (command, lines)
        answer, lines = _mi_cli(gdb, start)
        assert answer and "^done" in answer, lines
        answer, lines = _mi_cli(gdb, "maintenance flush register-cache")
        assert answer and "^done" in answer, lines
        registers, lines = gdb.command("-data-list-register-values x 15")
        found = re.search(r'\{number="15",value="(0x[0-9a-f]+)"\}', registers or "")
        assert found and found.group(1) in ("0x5c", "0x5d"), lines
        print(f"IT-06 PC after monitor start: {found.group(1)} (Thumb bit shown: {found.group(1) == '0x5d'})")
        answer, lines = _mi_cli(gdb, "x/4wx 0x20000000")
        assert answer and "^done" in answer, lines
        dump = "".join(re.findall(r'^~"(.*)"$', "\n".join(lines), re.M)).replace("\\t", " ").replace("\\n", "\n")
        words = re.findall(r"0x[0-9a-f]{8}", dump.split(":", 1)[1] if ":" in dump else "")
        assert words == ["0x00000000"] * 4, dump
    finally:
        if gdb is not None:
            gdb.close()
        stop = xdx(launcher, workspace, "stop")
        assert stop.code == 0, (stop.value, stop.stderr)
        assert stop.result["state"] == "stopped" and stop.result["cleanup"] in ("released", "not-acquired")


# == IT-07 .. IT-11 =================================================================================================

def test_it07_sample_workspace_merge_keeps_the_original_and_appends_two_tasks(launcher, tmp_path):
    workspace = tmp_path / "sample"
    shutil.copytree(N.env_path("DX_SAMPLE_WORKSPACE"), workspace, ignore=shutil.ignore_patterns("build"))
    original = (workspace / ".vscode" / "tasks.json").read_bytes()
    result = ide_init(launcher, workspace, "--write", "--merge-tasks")
    assert result.code == 0, (result.value, result.stderr)
    assert result.result["tasksMerged"] is True and result.result["applied"] is True
    assert {".xverse-dx/ide/tasks.json.before", ".vscode/tasks.json"} <= set(result.result["written"])
    before = workspace / ".xverse-dx" / "ide" / "tasks.json.before"
    assert before.read_bytes() == original and stat.S_IMODE(before.stat().st_mode) == 0o600
    merged_bytes = (workspace / ".vscode" / "tasks.json").read_bytes()
    merged = strict(merged_bytes)
    source = strict(original)
    generated = strict(expected("tasks.json.template", {"XVERSE_DX": str(XDX.resolve()),
                                                        "BUILD_TASK_LABEL": LABEL}))["tasks"]
    assert merged == {**source, "tasks": source["tasks"] + generated}
    assert [task["label"] for task in merged["tasks"]][-2:] == GENERATED_LABELS
    assert merged_bytes == (json.dumps(merged, indent=2, ensure_ascii=False) + "\n").encode()  # 2-space, newline
    assert config_of(workspace)["generatedTasksSha256"] == H(merged_bytes)


@pytest.mark.parametrize("variant", ["jsonc", "existing-xverse-dx-label"])
def test_it08_merge_tasks_on_unsupported_tasks_json_is_refused_and_nothing_written(launcher, tmp_path, variant):
    workspace = new_workspace(tmp_path, variant)
    (workspace / ".vscode").mkdir()
    data = JSONC_TASKS if variant == "jsonc" else json.dumps(
        {"version": "2.0.0", "tasks": [{"label": LABEL, "type": "shell", "command": "make"},
                                       {"label": "xverse-dx: debug session", "type": "process",
                                        "command": "/old/xverse-dx"}]}).encode()
    (workspace / ".vscode" / "tasks.json").write_bytes(data)
    before = snapshot(workspace)
    result = ide_init(launcher, workspace, "--write", "--merge-tasks")
    assert result.code == 2 and result.error["code"] == "DX_TASKS_JSON_UNSUPPORTED", result.value
    assert snapshot(workspace) == before and not (workspace / ".vscode" / "launch.json").exists()


def test_it09_strict_tasks_json_without_the_build_label_is_refused(launcher, tmp_path):
    workspace = new_workspace(tmp_path, "nolabel")
    (workspace / ".vscode").mkdir()
    (workspace / ".vscode" / "tasks.json").write_text(json.dumps(
        {"version": "2.0.0", "tasks": [{"label": "build something else", "type": "shell", "command": "make"}]}))
    before = snapshot(workspace)
    result = ide_init(launcher, workspace, "--write")
    assert result.code == 2 and result.error["code"] == "DX_BUILD_TASK_UNKNOWN", result.value
    assert snapshot(workspace) == before


def test_it10_tasks_call_xverse_dx_by_absolute_path_when_the_venv_is_not_on_path(launcher, tmp_path):
    workspace = new_workspace(tmp_path, "nopath")
    venv = N.BIN.resolve()
    path = os.pathsep.join(entry for entry in os.environ["PATH"].split(os.pathsep)
                           if entry and Path(entry).resolve() != venv)
    assert shutil.which("xverse-dx", path=path) is None and shutil.which("arm-none-eabi-gdb", path=path)
    result = ide_init(launcher, workspace, "--write", env=cli_env({"PATH": path}))
    assert result.code == 0, (result.value, result.stderr)
    tasks = strict((workspace / ".vscode" / "tasks.json").read_bytes())["tasks"]
    commands = {task["command"] for task in tasks}
    assert commands == {str(XDX.resolve())}
    command = Path(commands.pop())
    assert command.is_absolute() and command.is_file() and os.access(command, os.X_OK)


def test_it11_socket_base_fallback_is_written_as_the_published_absolute_path(tmp_path):
    fallback = N.Launcher(tmp_path / "fallback", env={"XDG_RUNTIME_DIR": None}).wait_up()
    try:
        base = fallback.status()["socketBase"]
        assert base == f"/tmp/xverse-dx-{os.getuid()}"
        workspace = new_workspace(tmp_path, "fallback-ws")
        result = ide_init(fallback, workspace, "--write")
        assert result.code == 0, (result.value, result.stderr)
        config = config_of(workspace)
        assert config["socketPath"] == f"{base}/xverse-dx/{config['workspaceKey']}/gdb.sock"
        (configuration,) = strict((workspace / ".vscode" / "launch.json").read_bytes())["configurations"]
        assert configuration["gdbTarget"] == config["socketPath"]
        for path in (workspace / ".vscode").iterdir():
            assert "${env:" not in path.read_text(), path.name
        for path in (workspace / ".xverse-dx" / "ide").iterdir():
            assert "${env:" not in path.read_text(), path.name
    finally:
        _stop(fallback)
        if fallback.process.poll() is None:
            fallback.kill_tree()
        N.LAUNCHED.remove(fallback)  # the module launcher stays registered (reaped at module end)
    assert not fallback.survived and fallback.process.returncode is not None


def test_r4_x9r4_01_every_dx_gdb_launch_sets_remotetimeout_before_the_connect(capsys):
    """DX-T009 r4 (erratum E-32): the generated Cortex-Debug configuration (contract template and module, which IT-05
    keeps byte-identical) passes `-iex "set remotetimeout 30"` in debuggerArgs (Cortex-Debug 1.12.1 puts debuggerArgs
    on GDB's command line, so it applies before any MI command and before the target connect); the CLI's printed GDB
    command does the same; the test GDB launches (PA harness, native tests) use the same value."""
    from xverse_studio_dx.cli import main as cli_main

    for text in (ide.LAUNCH_TEMPLATE,
                 (N.env_path("DX_PLATFORM_CONTRACTS") / "ide-templates" / "launch.json.template").read_text()):
        rendered = json.loads(text.replace("{{GDB_SOCKET_PATH}}", "/s").replace("{{ARM_TOOLCHAIN_DIR}}", "/t"))
        args = rendered["configurations"][0]["debuggerArgs"]
        assert args == ["-nx", "-iex", f"set remotetimeout {ide.GDB_REMOTE_TIMEOUT_SECONDS}"]
    assert ide.GDB_REMOTE_TIMEOUT_SECONDS == N.GDB_REMOTE_TIMEOUT_SECONDS == 30
    session = {"schemaVersion": "xverse.dx-session/1.0", "runId": "run-x", "sessionKind": "debug", "state": "ready",
               "readiness": {"status": "ready"}, "cleanup": "not_started", "stopReason": None,
               "debug": {"attach": {"socketPath": "/run/user/1/xverse-dx/w-0000000000000000/gdb.sock"}},
               "observation": {"words": None}, "reasonCodes": []}
    cli_main.human("debug", session, None, lambda _message: None)
    printed = capsys.readouterr().out
    assert ('gdb: arm-none-eabi-gdb -nx -iex "set remotetimeout 30" -ex "target extended-remote '
            '/run/user/1/xverse-dx/w-0000000000000000/gdb.sock" <elf>') in printed, printed
