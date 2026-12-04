"""VS Code templates and their non-destructive generation (platform 025 contracts/ide-templates.md, DX-T007).

The two templates are embedded byte-identically (`test_embedded_templates_match_contract`, IT-05). Generation
substitutes `{{GDB_SOCKET_PATH}}`, `{{ARM_TOOLCHAIN_DIR}}`, `{{BUILD_TASK_LABEL}}` and `{{XVERSE_DX}}`, each
JSON-escaped inside its string, and checks that the result is strict JSON without `{{`. Nothing here runs a
task or copies a command from Studio or imported content. Standard library only.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys

from .client import CliError, strict_json

GDB_REMOTE_TIMEOUT_SECONDS = 30  # DX-T009 r4 (erratum E-32): set before GDB connects, in every DX-generated GDB launch

LAUNCH_TEMPLATE = """{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "X-Verse DX: attach (M55 + RTL reference HDK)",
      "type": "cortex-debug",
      "request": "attach",
      "servertype": "external",
      "gdbTarget": "{{GDB_SOCKET_PATH}}",
      "executable": "${workspaceFolder}/.xverse-dx/session/firmware.elf",
      "cwd": "${workspaceFolder}",
      "armToolchainPath": "{{ARM_TOOLCHAIN_DIR}}",
      "toolchainPrefix": "arm-none-eabi",
      "debuggerArgs": ["-nx", "-iex", "set remotetimeout 30"],
      "overrideAttachCommands": [],
      "postAttachCommands": ["set mem inaccessible-by-default on", "mem 0x00000000 0x00010000 rw", "mem 0x20000000 0x20010000 rw", "monitor start"],
      "overrideRestartCommands": ["echo xverse-dx: restart is not supported in a developer session; the target was NOT reset. Stop debugging and press F5 for a new session.\\\\n"],
      "overrideResetCommands": ["echo xverse-dx: reset is not supported in a developer session; the target was NOT reset. Stop debugging and press F5 for a new session.\\\\n"],
      "breakAfterReset": true,
      "liveWatch": {"enabled": false},
      "rttConfig": {"enabled": false},
      "swoConfig": {"enabled": false},
      "showDevDebugOutput": "none",
      "preLaunchTask": "xverse-dx: debug session",
      "postDebugTask": "xverse-dx: stop session"
    }
  ]
}
"""

TASKS_TEMPLATE = """{
  "version": "2.0.0",
  "tasks": [
    {
      "label": "xverse-dx: debug session",
      "type": "process",
      "command": "{{XVERSE_DX}}",
      "args": ["debug", "--workspace", "${workspaceFolder}", "--json"],
      "dependsOn": ["{{BUILD_TASK_LABEL}}"],
      "dependsOrder": "sequence",
      "problemMatcher": [],
      "presentation": {"reveal": "silent", "panel": "dedicated", "clear": true}
    },
    {
      "label": "xverse-dx: stop session",
      "type": "process",
      "command": "{{XVERSE_DX}}",
      "args": ["stop", "--workspace", "${workspaceFolder}", "--json"],
      "problemMatcher": [],
      "presentation": {"reveal": "silent", "panel": "dedicated", "clear": true}
    }
  ]
}
"""

GENERATED_PREFIX = "xverse-dx:"
TOKEN = re.compile(r"\{\{(GDB_SOCKET_PATH|ARM_TOOLCHAIN_DIR|BUILD_TASK_LABEL|XVERSE_DX)\}\}")
TASKS_VERSION = "2.0.0"


def _escaped(value: str) -> str:
    """The JSON string body of `value` (without the quotes)."""
    return json.dumps(value, ensure_ascii=False)[1:-1]


def check_value(name: str, value: str) -> str:
    """A value substituted into the IDE files (successor r1, reviews X7-01/X7-07/X7-10, erratum E-23): no `{{`
    (ide-templates.md section 3), no `${` (VS Code would expand `${env:...}`/`${command:...}` in it) and
    encodable as UTF-8 (a surrogate-escaped host path cannot be written). Exit 2 `DX_USAGE` otherwise; callers
    check every value before any mutating Studio call or workspace write."""
    if "{{" in value:
        raise CliError("DX_USAGE", f"The {name} contains '{{{{', which the generated IDE files cannot hold.")
    if "${" in value:
        raise CliError("DX_USAGE", f"The {name} contains '${{', which VS Code would expand as a variable.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise CliError("DX_USAGE", f"The {name} is not valid UTF-8.") from None
    return value


def render(template: str, values: dict) -> bytes:
    """Substitute every `{{TOKEN}}` in one pass (each sits inside a JSON string) and verify the result: strict
    JSON and no `{{` (a value that itself contains `{{` is refused, ide-templates.md section 3)."""
    for name, value in values.items():
        check_value(name, value)
    text = TOKEN.sub(lambda match: _escaped(values[match.group(1)]), template)
    if "{{" in text:
        raise CliError("DX_USAGE", "A path or label contains '{{', which the generated IDE files cannot hold.")
    data = text.encode("utf-8")
    try:
        strict_json(data)
    except (ValueError, UnicodeDecodeError):
        raise CliError("DX_INTERNAL_ERROR", "A generated IDE file is not strict JSON.") from None
    return data


def launch_json(socket_path: str, toolchain_dir: str) -> bytes:
    return render(LAUNCH_TEMPLATE, {"GDB_SOCKET_PATH": socket_path, "ARM_TOOLCHAIN_DIR": toolchain_dir})


def tasks_json(xverse_dx: str, build_task_label: str) -> bytes:
    return render(TASKS_TEMPLATE, {"XVERSE_DX": xverse_dx, "BUILD_TASK_LABEL": build_task_label})


def generated_tasks(xverse_dx: str, build_task_label: str) -> list:
    """The two generated task objects (for a merge)."""
    return strict_json(tasks_json(xverse_dx, build_task_label))["tasks"]


# -- the developer's tasks.json -----------------------------------------------------------------------------

class TasksFile:
    """An existing `.vscode/tasks.json`: `strict` is the parsed `{"version": "2.0.0", "tasks": [...]}` value or
    None (JSONC, another shape, or not JSON at all)."""

    def __init__(self, data: bytes):
        self.data = data
        self.strict = None
        try:
            value = strict_json(data)
        except (ValueError, UnicodeDecodeError, RecursionError):
            return
        if (isinstance(value, dict) and value.get("version") == TASKS_VERSION
                and isinstance(value.get("tasks"), list)):
            self.strict = value

    def labels(self) -> list:
        return [task.get("label") for task in self.strict["tasks"] if isinstance(task, dict)
                and isinstance(task.get("label"), str)]

    def has_generated(self) -> bool:
        return any(label.startswith(GENERATED_PREFIX) for label in self.labels())

    def merged(self, xverse_dx: str, build_task_label: str) -> bytes:
        """Original tasks + the two generated tasks; 2-space indent and a final newline."""
        value = dict(self.strict)
        value["tasks"] = list(self.strict["tasks"]) + generated_tasks(xverse_dx, build_task_label)
        return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    def regenerated(self, xverse_dx: str, build_task_label: str) -> bytes:
        """Retarget of a generator-owned file: the generated tasks replaced, every other task kept. A file that
        holds only the generated tasks is rendered from the template again."""
        kept = [task for task in self.strict["tasks"] if not (isinstance(task, dict) and isinstance(
            task.get("label"), str) and task["label"].startswith(GENERATED_PREFIX))]
        if not kept and set(self.strict) == {"version", "tasks"}:
            return tasks_json(xverse_dx, build_task_label)
        value = dict(self.strict)
        value["tasks"] = kept + generated_tasks(xverse_dx, build_task_label)
        return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


# -- the running console script and the toolchain --------------------------------------------------------------

def _executable_file(path: Path) -> bool:
    try:
        info = os.stat(path)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and bool(info.st_mode & 0o111) and os.access(path, os.X_OK)


def xverse_dx_path(argv0: str | None = None) -> str:
    """The absolute real path of the running `xverse-dx` console script (`Path(sys.argv[0]).resolve()`, an
    executable regular file named `xverse-dx`), else `shutil.which("xverse-dx")` resolved; else exit 2.
    The name check (erratum E-20) keeps another program that imported the CLI (e.g. a test runner) from being
    written into `tasks.json`."""
    argv0 = sys.argv[0] if argv0 is None else argv0
    if argv0:
        candidate = Path(argv0).resolve()
        if Path(argv0).name == "xverse-dx" and _executable_file(candidate):
            return str(candidate)
    found = shutil.which("xverse-dx")
    if found:
        candidate = Path(found).resolve()
        if _executable_file(candidate):
            return str(candidate)
    raise CliError("DX_USAGE", "cannot determine the absolute path of xverse-dx")


def toolchain_directory(fallback: str | None = None) -> str:
    """The absolute directory of `arm-none-eabi-gdb` found on `PATH` (else the configured one)."""
    found = shutil.which("arm-none-eabi-gdb")
    if found:
        return os.path.dirname(os.path.abspath(found))
    if fallback:
        return fallback
    raise CliError("DX_GDB_NOT_FOUND", "arm-none-eabi-gdb was not found on PATH (Arm GNU Toolchain 14.2, GDB "
                   "15.2); install it or put its bin directory on PATH, then run ide-init again.")
