"""`xverse-dx` entry point and commands (platform 025 contracts/cli.md; DX-T005 core).

Commands: `doctor`, `ide-init`, `retarget` (DX-T007), `prepare`, `run`, `debug`, `status`, `stop`, `studio`,
`maintenance firmware-prune` and (DX-T010) `test`, the headless formal regression with its JUnit projection
(`junit-mapping.md`, `junit.py`). With `--json` exactly one `xverse.dx-cli-output/1.0` object is printed on stdout; diagnostics go to
stderr (at most 200 lines). Studio's real responses are mapped by section 3.2: preflight 200 diagnostics,
`422 ADMISSION_REJECTED` diagnostics and dispatch refusals (`PROVIDER_TASK_PREPARATION_FAILED` -> the
`RTL_DEV_*` code of the projection). Standard library only.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import glob
import grp
import json
import os
from pathlib import Path
import platform
import pwd
import re
import secrets
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
import urllib.parse

from .client import (CODE_EXITS, Cancelled, CliError, StudioClient, TransportError, credential_directory,
                     default_data_dir, error_from_response, informational, server_code_of)
from . import ide, junit
from .workspace import (KEY_DIRECTORY_NAME, KEY_LOCK_NAME, lock_held_by_anyone, stale_key_directory_shape,
                        C, CONFIG_SCHEMA, ELF_PATH, H, ID, PRINTABLE, Workspace, git_tracked, source_facts,
                        stage_elf, utc_now, valid_config)

PROG = "xverse-dx"
OUTPUT_SCHEMA = "xverse.dx-cli-output/1.0"
PROVIDER_ID = "renode.verilator.dev"
COMMANDS = ("doctor", "ide-init", "retarget", "prepare", "run", "debug", "status", "stop", "studio", "test",
            "maintenance")
LATER: dict = {}  # commands not available in this build (DX-T010 added `test`)
TERMINAL = frozenset({"stopped", "failed"})
UNSETTLED_CLEANUP = frozenset({"in-progress", "not_started"})
RELEASED = frozenset({"released", "not-acquired"})
POLL_SECONDS = 0.25
READY_WAIT_SECONDS = 30.0
RUN_GRACE_SECONDS = 30.0
STOP_ATTEMPTS = 3
STALE_RECHECK_SECONDS = 1.0
MAX_STDERR_LINES = 200
DEFAULTS = {"virtualDurationNs": 110000000, "wallTimeoutSeconds": 30, "leaseSeconds": 1800,
            "attachTimeoutSeconds": 120}
RANGES = {"virtualDurationNs": (1000000, 1000000000), "wallTimeoutSeconds": (1, 300), "leaseSeconds": (60, 3540),
          "attachTimeoutSeconds": (10, 600), "waitSeconds": (1, 60), "keepNewest": (0, 64)}
PLAN_ID = re.compile(r"dxfrp-[0-9a-f-]{36}")
MAX_RUN_PAGES = 1000
SIGN_IN_PAGE_SECONDS = 120.0
SIGN_IN_POLL_SECONDS = 1.0
USERNS_PREREQUISITE = ("unprivileged user and network namespaces must be available to this user (e.g. "
                       "kernel.apparmor_restrict_unprivileged_userns = 0 or an AppArmor profile allowing bwrap)")
RETARGET_HINT = "run `xverse-dx retarget --write`"
ROTATION_OVERDUE_SECONDS = 43200 - 300  # launcher rotates below 12 h left, checked every 60 s


class UsageError(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


class Diagnostics:
    """Bounded stderr: at most 200 lines per invocation."""

    def __init__(self):
        self.lines = 0

    def __call__(self, message: str) -> None:
        for line in str(message).splitlines() or [""]:
            if self.lines >= MAX_STDERR_LINES:
                return
            self.lines += 1
            if self.lines == MAX_STDERR_LINES:
                line = "xverse-dx: further diagnostics suppressed."
            try:
                print(line, file=sys.stderr, flush=True)
            except (OSError, ValueError):
                return


class Context:
    def __init__(self, args, diag: Diagnostics):
        self.args = args
        self.diag = diag
        self.workspace = Workspace(args.workspace or os.getcwd(), warn=diag)
        self.run_id = None
        self.ignore_config = False  # doctor with an invalid config: locate the credential without it
        self.check_test_stop_on_request = False
        self._config = None
        self._client = None

    def config(self) -> dict:
        if self._config is None:
            value = self.workspace.load_config()
            # Review X7R2-02: an `ide-init` interrupted before its project was recorded leaves a provisional config;
            # only `ide-init` (which completes it) and `doctor` (which reports it) accept it.
            if value["projectId"] == PENDING_PROJECT and self.args.command not in ("ide-init", "doctor"):
                raise CliError("DX_CONFIG_MISSING", "`xverse-dx ide-init` was interrupted before its Studio project "
                               "was recorded; run it again in this workspace (it reuses the workspace key).")
            self._config = value
        return self._config

    def optional_config(self):
        return self.config() if self.workspace.has_config() else None

    def data_dir(self) -> Path:
        if self.args.data_dir:
            return Path(os.path.abspath(self.args.data_dir))
        if self.ignore_config:
            return default_data_dir()
        config = self.optional_config()
        if config is not None:
            return Path(config["dataDir"])
        return default_data_dir()

    def check_test_stop(self) -> None:
        if _DEFERRAL["pending"] is not None:
            _DEFERRAL["pending"] = None
            raise Cancelled(self.run_id)

    def client(self) -> StudioClient:
        if self.check_test_stop_on_request:
            self.check_test_stop()
        if self._client is None:
            data_dir = self.data_dir()
            self._client = StudioClient(credential_directory(self.args.local_client_dir, data_dir), data_dir)
        return self._client


# -- argument parsing -----------------------------------------------------------------------------------

def build_parser() -> Parser:
    common = Parser(add_help=False, allow_abbrev=False)
    common.add_argument("--json", action="store_true", help="print exactly one JSON object on stdout")
    common.add_argument("--data-dir", metavar="DIR", help="Studio data root of the launcher to address")
    common.add_argument("--workspace", metavar="DIR", help="developer workspace (default: current directory)")
    common.add_argument("--local-client-dir", metavar="DIR", help="local client credential directory")
    parser = Parser(prog=PROG, allow_abbrev=False, description="X-Verse Virtual Silicon developer CLI.")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", parser_class=Parser)
    commands.required = True
    add = lambda name, text: commands.add_parser(name, parents=[common], allow_abbrev=False, help=text)  # noqa: E731
    add("doctor", "check credential, Studio, developer lane, sandbox, GDB and workspace")
    ide_init = add("ide-init", "create the dev project, config.json and VS Code files (non-destructive)")
    ide_init.add_argument("--build-task", required=True, metavar="LABEL")
    ide_init.add_argument("--elf", required=True, metavar="RELPATH")
    ide_init.add_argument("--project", metavar="ID")
    ide_init.add_argument("--irq-disconnected", action="store_true")
    ide_init.add_argument("--write", action="store_true")
    ide_init.add_argument("--merge-tasks", action="store_true")
    retarget = add("retarget", "rebind the workspace after an HDK upgrade, socket-base change or data-root move")
    target = retarget.add_mutually_exclusive_group()
    target.add_argument("--project", metavar="ID")
    target.add_argument("--new-project", action="store_true")
    retarget.add_argument("--write", action="store_true")
    for name in LATER:
        later = add(name, f"not available before {LATER[name]}")
        later.add_argument("rest", nargs=argparse.REMAINDER)
    prepare = add("prepare", "admit the ELF and set it as the project's firmware")
    prepare.add_argument("--elf", metavar="RELPATH")
    run = add("run", "run an admitted ELF without debugger and print the observation")
    run.add_argument("--elf", metavar="RELPATH")
    run.add_argument("--virtual-ns", type=int, metavar="N")
    run.add_argument("--wall-seconds", type=int, metavar="N")
    debug = add("debug", "start a debug session and wait until GDB may attach")
    debug.add_argument("--elf", metavar="RELPATH")
    debug.add_argument("--lease-seconds", type=int, metavar="N")
    debug.add_argument("--attach-timeout", type=int, metavar="N")
    debug.add_argument("--allow-mmio-debugger-reads", action="store_true")
    status = add("status", "show the session projection")
    status.add_argument("--run-id", metavar="ID")
    stop = add("stop", "stop the session and wait for its cleanup")
    stop.add_argument("--run-id", metavar="ID")
    stop.add_argument("--wait-seconds", type=int, default=15, metavar="N")
    studio = add("studio", "print the Studio deep link; --open signs a browser in once")
    studio.add_argument("--open", action="store_true")
    test = add("test", "run the formal reference suite on a disposable data root and write a JUnit file")
    test.add_argument("--suite", required=True, choices=[junit.SUITE])
    test.add_argument("--junit", required=True, metavar="PATH")
    test.add_argument("--project", metavar="ID")
    test.add_argument("--enrollment-id", metavar="ID")
    maintenance = commands.add_parser("maintenance", allow_abbrev=False, help="firmware store maintenance")
    tasks = maintenance.add_subparsers(dest="task", metavar="TASK", parser_class=Parser)
    tasks.required = True
    prune = tasks.add_parser("firmware-prune", parents=[common], allow_abbrev=False,
                             help="plan or apply removal of unreferenced admitted firmware")
    mode = prune.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--apply", metavar="PLAN_ID")
    prune.add_argument("--keep-newest", type=int, default=1, metavar="N")
    prune.add_argument("--include-inbox", action="store_true")
    return parser


def in_range(name: str, value: int) -> int:
    low, high = RANGES[name]
    if not isinstance(value, int) or not low <= value <= high:
        raise CliError("DX_USAGE", f"{name} must be within {low}..{high}.")
    return value


# -- Studio helpers ---------------------------------------------------------------------------------------

def dx_status(ctx, *, require_dev=True) -> dict:
    response = ctx.client().get("/api/v1/dx/status")
    if response.status == 404:
        raise CliError("DX_NOT_CONFIGURED", f"Studio at {ctx.client().host} has no DX routes; start it with "
                       "xverse-studio-dx.", http_status=404, server_code=server_code_of(response.value))
    if not response.ok:
        raise error_from_response(response)
    value = response.value
    if not isinstance(value, dict) or value.get("schemaVersion") != "xverse.dx-status/1.0":
        raise CliError("DX_UNAVAILABLE", "GET /api/v1/dx/status returned an unexpected document.")
    if require_dev and not value.get("available"):
        code = value.get("unavailableCode") or "RTL_DEV_INSTALLATION_UNAVAILABLE"
        if code == "DX_NOT_CONFIGURED":
            raise CliError(code, "The launcher runs without the developer lane (no --dx-* options).",
                           details={"unavailableCode": code})
        raise CliError("PROVIDER_UNAVAILABLE", f"The developer lane is unavailable on this launcher: {code}.",
                       details={"unavailableCode": code})
    return value


def get_session(ctx, run_id: str) -> dict:
    return ctx.client().json("GET", f"/api/v1/dx/runs/{urllib.parse.quote(run_id, safe='')}/session")


def get_run(ctx, run_id: str) -> dict:
    return ctx.client().json("GET", f"/api/v1/runs/{urllib.parse.quote(run_id, safe='')}")


def settled(projection: dict) -> bool:
    return projection["state"] in TERMINAL and projection["cleanup"] not in UNSETTLED_CLEANUP


def sleep_until(deadline: float) -> None:
    time.sleep(max(0.0, min(POLL_SECONDS, deadline - time.monotonic())))


def inputs_fingerprint(project) -> str | None:
    """Digest of the project's firmware and session leaves (dev-xdl.md section 3); None if not readable."""
    try:
        documents = project["documents"]
        deployment = scenario = None
        for document in documents.values():
            if document["path"].endswith("deployment.xdl.json"):
                deployment = json.loads(document["content"])
            elif document["path"].endswith("scenario.xdl.json"):
                scenario = json.loads(document["content"])
        artifact = deployment["spec"]["artifacts"][0]
        return H(C({"firmware": [artifact.get("sourceRef"), artifact.get("digest")],
                    "sessionKind": scenario["spec"]["initialConditions"].get("sessionKind"),
                    "parameters": scenario["extensions"]["io.xverse.experiment"].get("parameters")}))
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        return None


def get_project(ctx, project_id: str) -> dict:
    response = ctx.client().get(f"/api/v1/projects/{urllib.parse.quote(project_id, safe='')}")
    if response.status == 404:
        raise CliError("NOT_FOUND", f"Project {project_id} is not on this data root; {RETARGET_HINT} "
                       "(or select the launcher's data root with --data-dir).", http_status=404,
                       server_code=server_code_of(response.value), details={"serverCode": server_code_of(
                           response.value)})
    if not response.ok:
        raise error_from_response(response)
    return response.value


def put_inputs(ctx, project_id: str, admission_id, session) -> dict:
    """One `PUT .../inputs` with If-Match; on 412 re-GET once and retry once if our leaves are unchanged."""
    project = get_project(ctx, project_id)
    before = inputs_fingerprint(project)
    path = f"/api/v1/dx/projects/{urllib.parse.quote(project_id, safe='')}/inputs"
    body = {"firmwareAdmissionId": admission_id, "session": session}
    response = ctx.client().request("PUT", path, body, if_match=project["revision"])
    if response.status == 412:
        again = get_project(ctx, project_id)
        if before is None or inputs_fingerprint(again) != before:
            raise error_from_response(response, code="REVISION_CONFLICT",
                                      message="The project's firmware or session inputs changed concurrently; "
                                      "review the project and retry.")
        ctx.diag("xverse-dx: the project changed concurrently (other fields only); retrying once.")
        response = ctx.client().request("PUT", path, body, if_match=again["revision"])
        if response.status == 412:
            raise error_from_response(response, code="REVISION_CONFLICT")
    if not response.ok:
        raise error_from_response(response)
    return response.value


def report_diagnostic(ctx, diagnostic: dict) -> None:
    ctx.diag(f"xverse-dx: {diagnostic.get('code')}: {diagnostic.get('message', '')}")
    if diagnostic.get("remediation"):
        ctx.diag(f"xverse-dx: remedy: {diagnostic['remediation']}")


def code_from_diagnostics(diagnostics, fallback: str):
    """Section 3.2: the first `severity == error` diagnostic whose code is in the table, else `fallback`."""
    for diagnostic in diagnostics if isinstance(diagnostics, list) else []:
        if (isinstance(diagnostic, dict) and diagnostic.get("severity") == "error"
                and diagnostic.get("code") in CODE_EXITS and not informational(diagnostic["code"])):
            return diagnostic["code"], diagnostic
    return fallback, None


def bounded(diagnostics) -> list:
    return [{key: value for key, value in item.items() if key in ("code", "severity", "reason", "message",
                                                                  "remediation")}
            for item in (diagnostics if isinstance(diagnostics, list) else [])[:16] if isinstance(item, dict)]


def preflight(ctx, project: dict) -> dict:
    """Section 3.2 (1): body exactly {revision, providerId}; 412 -> re-GET, retry once if our leaves hold."""
    expected = inputs_fingerprint(project)
    path = f"/api/v1/projects/{urllib.parse.quote(project['projectId'], safe='')}/preflights"
    response = ctx.client().request("POST", path, {"revision": project["revision"], "providerId": PROVIDER_ID})
    if response.status == 412:
        again = get_project(ctx, project["projectId"])
        if expected is None or inputs_fingerprint(again) != expected:
            raise error_from_response(response, code="REVISION_CONFLICT",
                                      message="The project's firmware or session inputs changed before preflight.")
        response = ctx.client().request("POST", path, {"revision": again["revision"], "providerId": PROVIDER_ID})
    if not response.ok:
        raise error_from_response(response)
    value = response.value
    if value.get("status") != "ready":
        code, diagnostic = code_from_diagnostics(value.get("diagnostics"), "PREFLIGHT_BLOCKED")
        if diagnostic is not None:
            report_diagnostic(ctx, diagnostic)
        raise CliError(code, (diagnostic or {}).get("message") or f"Preflight is {value.get('status')}.",
                       http_status=response.status, server_code=None,
                       details={"preflightId": value.get("preflightId"), "preflightStatus": value.get("status"),
                                "diagnostics": bounded(value.get("diagnostics")), "serverCode": None})
    return value


def stage_and_admit(ctx, config: dict, data: bytes) -> dict:
    staged = stage_elf(ctx.data_dir(), data)
    body = {"sha256": H(data), "sizeBytes": len(data), "hdkId": config["hdkId"], "hdkVersion": config["hdkVersion"],
            "source": source_facts(ctx.workspace.root, ctx.diag)}
    try:
        response = ctx.client().request("POST", "/api/v1/dx/firmware-admissions", body,
                                        idempotency_key="dx-" + secrets.token_hex(16))
    except BaseException:
        staged.discard()
        raise
    staged.discard()  # the route unlinked it; only a leftover with this invocation's identity is removed
    if not response.ok:
        raise error_from_response(response)
    record = response.value
    if not isinstance(record, dict) or record.get("firmwareSha256") != H(data):
        raise CliError("DX_FIRMWARE_DIGEST_MISMATCH", "The admission record names other bytes than were staged.")
    return record


# -- stop (cli.md section 5 `stop`) ------------------------------------------------------------------------

def orphaned(ctx, run_id: str, projection: dict, handle) -> dict:
    """A run started by a previous launcher: discard the handle if terminal/unknown, else DX_SESSION_STALE."""
    if projection["state"] not in TERMINAL and projection["state"] != "unknown":
        time.sleep(STALE_RECHECK_SECONDS)
        projection = get_session(ctx, run_id)
        if projection["state"] not in TERMINAL and projection["state"] != "unknown":
            raise CliError("DX_SESSION_STALE", f"Studio has not reconciled run {run_id} yet; retry.",
                           details={"runId": run_id, "state": projection["state"]}, result=projection)
    if handle is not None:
        ctx.workspace.delete_session()
    ctx.diag(f"DX_SESSION_ORPHANED: run {run_id} was started by a previous Studio launcher (state "
             f"{projection['state']}, cleanup {projection['cleanup']}); handle discarded.")
    return projection


def send_stop(ctx, run_id: str) -> bool:
    """Up to three attempts, a fresh Idempotency-Key per attempt (reused only for one transport retry).

    Returns False when the command's acceptance could not be confirmed (transport), True otherwise."""
    path = f"/api/v1/runs/{urllib.parse.quote(run_id, safe='')}/commands"
    for attempt in range(STOP_ATTEMPTS):
        run = get_run(ctx, run_id)
        if run["state"] in TERMINAL or run["state"] == "stopping":
            return True
        body = {"kind": "stop", "expectedStateVersion": run["stateVersion"]}
        key = "dx-" + secrets.token_hex(16)
        try:
            try:
                response = ctx.client().request("POST", path, body, idempotency_key=key)
            except TransportError:
                response = ctx.client().request("POST", path, body, idempotency_key=key)
        except TransportError:
            ctx.diag(f"xverse-dx: the stop command for run {run_id} was not confirmed; observing the run.")
            return False
        if response.ok:
            return True
        if response.status == 409 and server_code_of(response.value) == "STATE_CONFLICT":
            if attempt + 1 < STOP_ATTEMPTS:
                time.sleep(0.1)
            continue
        raise error_from_response(response)
    raise CliError("STATE_CONFLICT", f"Run {run_id} changed state during three stop attempts; retry.",
                   http_status=409, server_code="STATE_CONFLICT", details={"serverCode": "STATE_CONFLICT"})


def stop_run(ctx, run_id: str, wait_seconds: float, generation: str, *, handle=None) -> dict:
    """Generation-checked stop; returns the terminal projection with cleanup released/not-acquired."""
    projection = get_session(ctx, run_id)
    if projection.get("ownerGeneration") != generation or (
            handle is not None and handle["ownerGeneration"] != generation):
        projection = orphaned(ctx, run_id, projection, handle)
        return finish_stop(projection, run_id)
    if projection["state"] == "unknown":
        raise CliError("DX_CLEANUP_UNKNOWN", f"Run {run_id} is in state unknown (cleanup unknown); restart the "
                       "launcher.", details={"runId": run_id}, result=projection)
    confirmed = True
    if not settled(projection):
        confirmed = send_stop(ctx, run_id)
    deadline = time.monotonic() + wait_seconds
    while not settled(projection) and projection["state"] != "unknown":
        if time.monotonic() >= deadline:
            raise CliError("DX_STOP_UNCONFIRMED", f"Run {run_id} did not end within {wait_seconds:g} s "
                           f"(state {projection['state']}, cleanup {projection['cleanup']})"
                           + ("" if confirmed else "; the stop command was not confirmed") + ".",
                           details={"runId": run_id}, result=projection)
        sleep_until(deadline)
        projection = get_session(ctx, run_id)
    return finish_stop(projection, run_id)


def finish_stop(projection: dict, run_id: str) -> dict:
    cleanup = projection["cleanup"]
    if projection["state"] in TERMINAL and cleanup in RELEASED:
        return projection
    if cleanup == "failed":
        raise CliError("DX_CLEANUP_FAILED", f"Run {run_id} ended with cleanup failed.", details={"runId": run_id},
                       result=projection)
    if cleanup == "unknown" or projection["state"] == "unknown":
        raise CliError("DX_CLEANUP_UNKNOWN", f"Run {run_id} ended with cleanup unknown; the developer owner is "
                       "fenced for this launch (restart the launcher).", details={"runId": run_id},
                       result=projection)
    raise CliError("DX_STOP_UNCONFIRMED", f"Run {run_id} is not settled (state {projection['state']}, cleanup "
                   f"{cleanup}).", details={"runId": run_id}, result=projection)


# -- run / debug ---------------------------------------------------------------------------------------

def handle_step(ctx, generation: str) -> None:
    """`debug` step 1 (also used by `run`)."""
    workspace = ctx.workspace
    handle = workspace.read_session()
    if handle is None:
        return
    run_id = handle["runId"]
    response = ctx.client().get(f"/api/v1/dx/runs/{urllib.parse.quote(run_id, safe='')}/session")
    if response.status in (404, 422):
        workspace.delete_session()
        ctx.diag(f"xverse-dx: the session handle named run {run_id}, which is not a developer run on this data "
                 "root; handle discarded.")
        return
    if not response.ok:
        raise error_from_response(response)
    projection = response.value
    if handle["ownerGeneration"] != generation or projection.get("ownerGeneration") != generation:
        orphaned(ctx, run_id, projection, handle)
        return
    if projection["state"] in TERMINAL:
        workspace.delete_session()
        return
    ctx.diag(f"xverse-dx: stopping the previous session {run_id} of this workspace.")
    stop_run(ctx, run_id, 15, generation, handle=handle)
    workspace.delete_session()


def session_inputs(ctx, kind: str, config: dict, policy: dict) -> dict:
    args = ctx.args
    if kind == "run":
        virtual = args.virtual_ns if args.virtual_ns is not None else min(
            DEFAULTS["virtualDurationNs"], policy["maxVirtualDurationNs"])
        wall = args.wall_seconds if args.wall_seconds is not None else min(
            DEFAULTS["wallTimeoutSeconds"], policy["maxWallTimeoutSeconds"])
        return {"kind": "run", "irqConnected": config["irqConnected"],
                "virtualDurationNs": in_range("virtualDurationNs", virtual),
                "wallTimeoutSeconds": in_range("wallTimeoutSeconds", wall)}
    lease = args.lease_seconds if args.lease_seconds is not None else min(
        DEFAULTS["leaseSeconds"], policy["maxLeaseSeconds"])
    attach = args.attach_timeout if args.attach_timeout is not None else min(
        DEFAULTS["attachTimeoutSeconds"], policy["maxAttachTimeoutSeconds"])
    return {"kind": "debug", "irqConnected": config["irqConnected"], "workspaceKey": config["workspaceKey"],
            "attachTimeoutSeconds": in_range("attachTimeoutSeconds", attach),
            "leaseSeconds": in_range("leaseSeconds", lease),
            "mmioDebuggerReads": "allow" if args.allow_mmio_debugger_reads else "refuse"}


def new_handle(config, run_id, generation, kind, firmware_sha256, admission_id) -> dict:
    return {"schemaVersion": "xverse.dx-workspace-session/1.0", "workspaceKey": config["workspaceKey"],
            "runId": run_id, "projectId": config["projectId"], "ownerGeneration": generation, "sessionKind": kind,
            "firmwareSha256": firmware_sha256, "admissionId": admission_id, "socketPath": None,
            "createdAtUtc": utc_now(), "phase": "starting"}


def adopt(ctx, config, run_id, generation, kind, firmware_sha256) -> str:
    projection = get_session(ctx, run_id)
    ctx.workspace.write_session(new_handle(config, run_id, generation, kind, firmware_sha256,
                                           projection["firmware"]["admissionId"]))
    ctx.workspace.delete_pending()
    ctx.diag(f"xverse-dx: adopted run {run_id} of an earlier invocation with the same inputs.")
    return run_id


def find_run(ctx, project_id: str, snapshot_id: str):
    cursor, seen = None, set()
    for _page in range(MAX_RUN_PAGES):
        query = {"projectId": project_id, "limit": "200", **({"cursor": cursor} if cursor else {})}
        page = ctx.client().json("GET", "/api/v1/runs?" + urllib.parse.urlencode(query))
        for item in page.get("items", []):
            if item.get("snapshotId") == snapshot_id:
                return item
        cursor = page.get("nextCursor")
        if not cursor or cursor in seen:  # review X5-10: a repeated cursor ends the scan
            return None
        seen.add(cursor)
    return None


def definitive(response) -> bool:
    return 400 <= response.status < 500 and server_code_of(response.value) is not None


def start_refusal(response) -> CliError:
    """Section 3.2 (2): 422 ADMISSION_REJECTED -> first table code of its diagnostics; 409 own codes."""
    server = server_code_of(response.value)
    if response.status == 422 and server == "ADMISSION_REJECTED":
        code, _diagnostic = code_from_diagnostics((response.value or {}).get("diagnostics"), "ADMISSION_REJECTED")
        return error_from_response(response, code=code)
    return error_from_response(response)


def resolve_pending(ctx, config, kind, firmware_sha256, inputs_digest, generation):
    """Section 6 resolution before staging; returns an adopted run ID or None (continue fresh)."""
    workspace = ctx.workspace
    pending = workspace.read_pending()
    if pending is None:
        return None
    same = (pending["firmwareSha256"] == firmware_sha256 and pending["sessionKind"] == kind
            and pending["sessionInputsDigest"] == inputs_digest and pending["projectId"] == config["projectId"])
    found = find_run(ctx, pending["projectId"], pending["snapshotId"])
    if found is not None:
        run_id = found["runId"]
        if found["state"] not in TERMINAL:
            projection = get_session(ctx, run_id)
            current_owner = projection.get("ownerGeneration") == generation
            state = projection["state"]
            if state == "unknown" and current_owner:
                raise CliError(
                    "DX_CLEANUP_UNKNOWN",
                    f"Studio cannot confirm the state of pending run {run_id}. "
                    "pending.json is kept. Retry after Studio updates the run state.",
                    details={"runId": run_id},
                    result=projection,
                )
            if state not in TERMINAL and state != "unknown":
                if same and current_owner:
                    return adopt(ctx, config, run_id, generation, kind, firmware_sha256)
                ctx.diag(f"xverse-dx: the pending start {run_id} has other inputs; stopping it.")
                stop_run(ctx, run_id, 15, generation)
        workspace.delete_pending()
        return None
    if same:
        try:
            response = ctx.client().request("POST", "/api/v1/runs", {"snapshotId": pending["snapshotId"],
                                                                     "preflightId": pending["preflightId"]},
                                            idempotency_key=pending["idempotencyKey"])
        except TransportError as error:
            raise CliError("DX_STUDIO_UNREACHABLE", "The pending start could not be resolved (Studio unreachable); "
                           "pending.json kept.", details=error.details) from None
        if response.ok:
            run_id = response.value["runId"]
            workspace.write_session(new_handle(config, run_id, generation, kind, firmware_sha256,
                                               get_session(ctx, run_id)["firmware"]["admissionId"]))
            workspace.delete_pending()
            ctx.diag(f"xverse-dx: the pending start was replayed and adopted (run {run_id}).")
            return run_id
        if not definitive(response):
            raise error_from_response(response, message="The pending start could not be resolved; pending.json kept.")
        ctx.diag(f"xverse-dx: the pending start was refused ({server_code_of(response.value)}); starting fresh.")
    workspace.delete_pending()
    return None


def start_run(ctx, config, preflighted, kind, firmware_sha256, inputs_digest, admission_id, generation) -> str:
    workspace = ctx.workspace
    key = "dx-" + secrets.token_hex(16)
    workspace.write_pending({"schemaVersion": "xverse.dx-workspace-pending/1.0", "idempotencyKey": key,
                             "projectId": config["projectId"], "snapshotId": preflighted["snapshotId"],
                             "preflightId": preflighted["preflightId"], "firmwareSha256": firmware_sha256,
                             "sessionKind": kind, "sessionInputsDigest": inputs_digest,
                             "createdAtUtc": utc_now()})
    try:
        response = ctx.client().request("POST", "/api/v1/runs", {"snapshotId": preflighted["snapshotId"],
                                                                 "preflightId": preflighted["preflightId"]},
                                        idempotency_key=key)
    except TransportError as error:
        raise CliError("DX_STUDIO_UNREACHABLE", "The start request got no response; Studio may have created the "
                       "run. pending.json is kept and the next run/debug resolves it.",
                       details=error.details) from None
    if response.ok:
        run_id = response.value["runId"]
        ctx.run_id = run_id
        workspace.write_session(new_handle(config, run_id, generation, kind, firmware_sha256, admission_id))
        workspace.delete_pending()
        return run_id
    if definitive(response):
        workspace.delete_pending()
        error = start_refusal(response)
        for diagnostic in bounded((response.value or {}).get("diagnostics")):
            if diagnostic.get("code") == error.code:
                report_diagnostic(ctx, diagnostic)
                break
        raise error
    raise error_from_response(response, message="The start request failed ambiguously; pending.json is kept and the "
                              "next run/debug resolves it.")


def failure_of(ctx, projection: dict) -> CliError:
    """Outcome of a session that ended without success (section 5 `run`; section 3.2 (3))."""
    run_id = projection["runId"]
    cleanup, reason = projection["cleanup"], projection["stopReason"]
    if cleanup == "unknown" or projection["state"] == "unknown":
        return CliError("DX_CLEANUP_UNKNOWN", f"Run {run_id} ended with cleanup unknown; restart the launcher.",
                        details={"runId": run_id, "reasonCodes": projection["reasonCodes"]}, result=projection)
    if cleanup == "failed":
        return CliError("DX_CLEANUP_FAILED", f"Run {run_id} ended with cleanup failed.",
                        details={"runId": run_id, "reasonCodes": projection["reasonCodes"]}, result=projection)
    if reason in ("user-stop", "user-cancel"):
        return CliError("DX_CANCELLED", f"Run {run_id} was ended by {reason}.", details={"runId": run_id},
                        result=projection)
    record = get_run(ctx, run_id)
    if record.get("reason") == "PROVIDER_TASK_PREPARATION_FAILED":
        code = next((item for item in projection["reasonCodes"] if item.startswith("RTL_DEV_")),
                    "DX_DISPATCH_REFUSED")
        return CliError(code, f"Studio refused to dispatch run {run_id} before any acquisition ({code}).",
                        server_code="PROVIDER_TASK_PREPARATION_FAILED",
                        details={"runId": run_id, "serverCode": "PROVIDER_TASK_PREPARATION_FAILED",
                                 "reasonCodes": projection["reasonCodes"]}, result=projection)
    return CliError("DX_SESSION_FAILED", f"Run {run_id} ended {projection['state']} (stopReason {reason}, reasons "
                    f"{', '.join(projection['reasonCodes']) or 'none'}).",
                    details={"runId": run_id, "stopReason": reason, "reasonCodes": projection["reasonCodes"]},
                    result=projection)


def wait_run(ctx, run_id: str, wall_seconds: int) -> dict:
    deadline = time.monotonic() + wall_seconds + RUN_GRACE_SECONDS
    while True:
        projection = get_session(ctx, run_id)
        if settled(projection):
            ctx.workspace.delete_session()
            if projection["state"] == "stopped" and projection["stopReason"] == "run-completed" and \
                    projection["cleanup"] == "released":
                return projection
            raise failure_of(ctx, projection)
        if projection["state"] == "unknown":
            raise failure_of(ctx, projection)
        if time.monotonic() >= deadline:
            raise CliError("DX_READY_TIMEOUT", f"Run {run_id} did not end within {wall_seconds} s + "
                           f"{RUN_GRACE_SECONDS:g} s; the handle is kept (xverse-dx stop).",
                           details={"runId": run_id}, result=projection)
        sleep_until(deadline)


def wait_debug(ctx, config, run_id: str, generation: str, data: bytes) -> dict:
    deadline = time.monotonic() + READY_WAIT_SECONDS
    while True:
        projection = get_session(ctx, run_id)
        if settled(projection):
            ctx.workspace.delete_session()
            raise failure_of(ctx, projection)
        if projection["state"] == "unknown":
            raise failure_of(ctx, projection)
        if projection["readiness"]["status"] == "ready" and projection["debug"]["attach"] is not None:
            break
        if time.monotonic() >= deadline:
            raise CliError("DX_READY_TIMEOUT", f"Debug session {run_id} was not ready within "
                           f"{READY_WAIT_SECONDS:g} s; the handle is kept so the next invocation stops it.",
                           details={"runId": run_id}, result=projection)
        sleep_until(deadline)
    published = projection["debug"]["attach"]["socketPath"]
    if published != config["socketPath"]:
        ctx.diag(f"xverse-dx: the published GDB socket {published} differs from config.json socketPath "
                 f"{config['socketPath']}; {RETARGET_HINT}.")
        try:
            stop_run(ctx, run_id, 15, generation, handle=ctx.workspace.read_session())
            ctx.workspace.delete_session()
        except CliError as error:
            ctx.diag(f"xverse-dx: stopping run {run_id} failed: {error.code}.")
        raise CliError("DX_ATTACH_PATH_MISMATCH", f"The published GDB socket path differs from the workspace "
                       f"configuration; the session was stopped. {RETARGET_HINT}.",
                       details={"runId": run_id, "publishedSocketPath": published,
                                "configuredSocketPath": config["socketPath"]})
    handle = ctx.workspace.read_session()
    ctx.workspace.write_session_elf(data, projection["firmware"]["sha256"])
    ctx.workspace.write_session({**handle, "phase": "ready", "socketPath": published})
    return projection


def session_command(ctx, kind: str) -> dict:
    config = ctx.config()
    with ctx.workspace.lock():
        status = dx_status(ctx)
        generation = status["ownerGeneration"]
        handle_step(ctx, generation)
        session = session_inputs(ctx, kind, config, status["policy"])
        _path, data = ctx.workspace.read_elf(ctx.args.elf or config["elfPath"])
        firmware_sha256, inputs_digest = H(data), H(C(session))
        run_id = resolve_pending(ctx, config, kind, firmware_sha256, inputs_digest, generation)
        if run_id is None:
            admission = stage_and_admit(ctx, config, data)
            project = put_inputs(ctx, config["projectId"], admission["admissionId"], session)
            preflighted = preflight(ctx, project)
            run_id = start_run(ctx, config, preflighted, kind, firmware_sha256, inputs_digest,
                               admission["admissionId"], generation)
        ctx.run_id = run_id
        if kind == "run":
            return wait_run(ctx, run_id, session["wallTimeoutSeconds"])
        return wait_debug(ctx, config, run_id, generation, data)


# -- commands ------------------------------------------------------------------------------------------

# -- ide-init / retarget (DX-T007; contracts/ide-templates.md section 3, cli.md section 5) -------------------

LAUNCH, TASKS = "launch.json", "tasks.json"
VSCODE_LAUNCH, VSCODE_TASKS = ".vscode/launch.json", ".vscode/tasks.json"
PREVIEW_LAUNCH, PREVIEW_TASKS = ".xverse-dx/ide/launch.json", ".xverse-dx/ide/tasks.json"
HOST_PATHS_NOTE = ("xverse-dx: .vscode/launch.json and .vscode/tasks.json contain absolute host paths; do not commit "
                   "them.")
MAX_PROJECT_NAME = 120


def project_name(workspace, key: str) -> str:
    """`<workspace basename> (DX) <workspaceKey>`; the basename is shortened to keep the 120-character limit."""
    suffix = f" (DX) {key}"
    return workspace.root.name[:MAX_PROJECT_NAME - len(suffix)] + suffix


def create_dx_project(ctx, key: str, irq_connected: bool):
    """`POST /api/v1/dx/projects` (create-or-get by exact name, no Idempotency-Key); (project, created)."""
    response = ctx.client().request("POST", "/api/v1/dx/projects",
                                    {"name": project_name(ctx.workspace, key), "irqConnected": irq_connected})
    if not response.ok:
        raise error_from_response(response)
    value = response.value
    if not isinstance(value, dict) or not isinstance(value.get("projectId"), str):
        raise CliError("DX_UNAVAILABLE", "POST /api/v1/dx/projects returned an unexpected document.")
    return value, response.status == 201


def socket_path_for(status: dict, key: str) -> str:
    base = status.get("socketBase")
    if not isinstance(base, str) or not base.startswith("/"):
        raise CliError("DX_UNAVAILABLE", "Studio published no socket base.")
    path = f"{base}/xverse-dx/{key}/gdb.sock"
    ide.check_value("GDB socket path", path)
    # `sun_path` is limited in bytes, not characters (review X7-10).
    if len(path.encode("utf-8")) > 107:
        raise CliError("RTL_DEV_SOCKET_PATH_TOO_LONG", f"The GDB socket path {path} exceeds 107 bytes; start the "
                       "launcher with a shorter XDG_RUNTIME_DIR.")
    return path


def kept_digest(config, key: str, data) -> str | None:
    """The recorded digest of a file not generated by this invocation, while the file still holds it."""
    recorded = (config or {}).get(key)
    return recorded if recorded is not None and data is not None and H(data) == recorded else None


IDE_DIGESTS = ((LAUNCH, "generatedLaunchSha256"), (TASKS, "generatedTasksSha256"))


def reconcile_digests(workspace, config: dict, previous: dict | None = None) -> dict:
    """Successor r1 (review X7-02, erratum E-23): `config.json` is written before the `.vscode` files with the
    digests the files are about to receive; afterwards (also after a failure) each recorded digest is kept only
    while the file on disk holds exactly those bytes (else the previous digest while the file still holds the
    previous generated bytes, else null). A generator-owned file is therefore always one whose bytes equal its
    recorded digest, whichever step an interruption hit."""
    result = dict(config)
    for name, key in IDE_DIGESTS:
        _present, data = workspace.read_ide_file(name)
        result[key] = kept_digest(config, key, data) or kept_digest(previous, key, data)
    if result != config:
        workspace.write_config(result)
    return result


def config_limits(config: dict) -> None:
    """Every field of the provisional `config.json` within the schema and encodable as UTF-8 before any mutating
    call (reviews X7-01, X7R2-04)."""
    try:
        C(config)
    except (UnicodeEncodeError, ValueError):
        raise CliError("DX_USAGE", "A path in .xverse-dx/config.json (for example the data directory) is not valid "
                       "UTF-8.") from None
    if not valid_config(config):
        raise CliError("DX_USAGE", "A path or label exceeds the limits of .xverse-dx/config.json "
                       f"({CONFIG_SCHEMA}); use shorter paths.")


PENDING_PROJECT = "pending-project"


def recover_journal(ctx, config: dict, *, write: bool = True) -> dict:
    """Review X7R2-01: a journal left by an `ide-init`/`retarget` that was killed (SIGKILL, power loss) inside its
    write section names, per `.vscode` file, the generated digest it held before and the one it was to receive. A
    file that holds either is generator-owned with that digest; any other file is not (null). With `write` the
    recovered `config.json` is written and the journal removed; otherwise the result is only planned."""
    try:
        journal = ctx.workspace.read_journal()
    except CliError as unsafe:  # review X7R3-03: an unsafe journal file names its remedy
        raise CliError(unsafe.code, f"{unsafe.message} Remove .xverse-dx/ide-pending.json, then run `xverse-dx "
                       "retarget --write`.") from None
    if journal is None:
        return config
    result = dict(config)
    for name, key in IDE_DIGESTS:
        _present, data = ctx.workspace.read_ide_file(name)
        entry = journal.get(name) or {}
        held = H(data) if data is not None else None
        known = [digest for digest in (entry.get("after"), entry.get("before"), config.get(key)) if digest]
        result[key] = held if held is not None and held in known else None
    ctx.diag("xverse-dx: an earlier ide-init/retarget was interrupted while writing the IDE files; generator "
             "ownership was recovered from .xverse-dx/ide-pending.json" + ("." if write else " (planned)."))
    if write:
        with deferred_stop_signals():
            if result != config:
                ctx.workspace.write_config(result)
            ctx.workspace.clear_journal()
    return result


@contextlib.contextmanager
def ide_write_section(workspace, config: dict, previous: dict | None, journal: dict):
    """The critical section of an IDE write (reviews X7-02, X7R2-01): stop signals deferred; the journal and the
    intended `config.json` written first; the body's file writes; then the reconciliation and the journal
    removed, also after a failure of the body. A kill (SIGKILL, power loss) inside leaves the journal, which the
    next `ide-init`/`retarget` recovers and `doctor` reports."""
    with deferred_stop_signals():
        workspace.write_journal(journal)
        workspace.write_config(config)
        try:
            yield
        finally:
            reconcile_digests(workspace, config, previous)
            workspace.clear_journal()


def _ide_init_plan(ctx, existing) -> dict:
    """Every `ide-init` refusal and every derived value, read-only (reviews X7-01, X7R3-01): arguments, substituted
    values (`{{`, `${`, UTF-8), an unsafe `.xverse-dx`, a symbolic-link `.vscode`, `tasks.json` checks, the
    read-only `GET /api/v1/dx/status`, the socket-path length in bytes, the config schema limits and UTF-8, and,
    with `--project`, the read-only lookup of that project. Nothing is written and nothing is created in Studio."""
    args, workspace = ctx.args, ctx.workspace
    label = args.build_task
    xverse = ide.xverse_dx_path()
    toolchain = ide.toolchain_directory(existing["armToolchainDir"] if existing else None)
    for name, value in (("--build-task label", label), ("xverse-dx path", xverse),
                        ("ARM toolchain directory", toolchain)):
        ide.check_value(name, value)
    workspace.check_directory()
    workspace.check_vscode()
    launch_present, launch_bytes = workspace.read_ide_file(LAUNCH)
    tasks_present, tasks_bytes = workspace.read_ide_file(TASKS)
    tasks_file = ide.TasksFile(tasks_bytes or b"") if tasks_present else None
    if tasks_file is not None:
        if tasks_file.strict is not None:
            if label not in tasks_file.labels():
                raise CliError("DX_BUILD_TASK_UNKNOWN", f"{VSCODE_TASKS} has no task labelled {label!r}; pass "
                               "the label of your build task with --build-task.")
        else:
            ctx.diag(f"xverse-dx: warning: {VSCODE_TASKS} is not strict JSON ({{\"version\": \"2.0.0\", "
                     "\"tasks\": [...]} without comments); the build-task check was skipped.")
        if args.merge_tasks and (tasks_file.strict is None or tasks_file.has_generated()):
            reason = ("is not strict JSON" if tasks_file.strict is None
                      else "already has a task labelled 'xverse-dx: ...'")
            raise CliError("DX_TASKS_JSON_UNSUPPORTED", f"--merge-tasks refused: {VSCODE_TASKS} {reason}; merge "
                           f"the tasks from {PREVIEW_TASKS} by hand. Nothing was written in .vscode.")
    tasks_new = ide.tasks_json(xverse, label)
    combined = tasks_file.merged(xverse, label) if tasks_present and args.merge_tasks else None
    status = dx_status(ctx)
    key = existing["workspaceKey"] if existing else "w-" + secrets.token_hex(8)
    irq_connected = not args.irq_disconnected
    socket = socket_path_for(status, key)
    launch_new = ide.launch_json(socket, toolchain)
    creates_launch = args.write and not launch_present
    creates_tasks = args.write and not tasks_present
    merges_tasks = args.write and combined is not None
    # Review X7R3-01: a named project is looked up (read-only) before anything is written; a missing or foreign ID
    # is refused with the workspace unchanged.
    project = get_project(ctx, args.project) if args.project is not None else None
    config = {"schemaVersion": "xverse.dx-workspace/1.0", "workspaceKey": key,
              "projectId": project["projectId"] if project else (existing or {}).get("projectId") or PENDING_PROJECT,
              "elfPath": args.elf, "hdkId": status["hdk"]["hdkId"], "hdkVersion": status["hdk"]["version"],
              "buildTaskLabel": label, "armToolchainDir": toolchain, "dataDir": str(ctx.data_dir()),
              "socketPath": socket, "irqConnected": irq_connected, "xverseDxPath": xverse,
              "generatedLaunchSha256": H(launch_new) if creates_launch
              else kept_digest(existing, "generatedLaunchSha256", launch_bytes),
              "generatedTasksSha256": H(tasks_new) if creates_tasks else H(combined) if merges_tasks
              else kept_digest(existing, "generatedTasksSha256", tasks_bytes)}
    config_limits(config)
    provisional = {**config, "generatedLaunchSha256": kept_digest(existing, "generatedLaunchSha256", launch_bytes),
                   "generatedTasksSha256": kept_digest(existing, "generatedTasksSha256", tasks_bytes)}
    return {"key": key, "irq": irq_connected, "project": project, "config": config, "provisional": provisional,
            "launch_new": launch_new, "tasks_new": tasks_new, "combined": combined, "launch_present": launch_present,
            "tasks_present": tasks_present, "tasks_bytes": tasks_bytes, "creates_launch": creates_launch,
            "creates_tasks": creates_tasks, "merges_tasks": merges_tasks}


def cmd_ide_init(ctx) -> dict:
    """Successors r1-r3 (reviews X7-01/02/07/08/10, X7R2-01/02/04, X7R3-01/02/06; errata E-23, E-25, E-26):
    every refusal happens in `_ide_init_plan`, read-only, before anything is written. Then `.xverse-dx/` is
    created and the workspace lock is taken (the lock file is created under the lock protocol), so concurrent
    `ide-init`s serialize; inside the lock the config is re-read, a journal left by a killed write is recovered,
    and the plan is recomputed if another invocation changed the config meanwhile (it then reuses that key and
    project). A provisional `config.json` with the key precedes the only mutating Studio call; the journaled
    write section follows."""
    args, workspace = ctx.args, ctx.workspace
    label = args.build_task
    if not PRINTABLE.fullmatch(label) or len(label) > 128:
        raise CliError("DX_USAGE", "--build-task must be 1..128 printable ASCII characters.")
    if not ELF_PATH.fullmatch(args.elf) or len(args.elf) > 1024:
        raise CliError("DX_USAGE", "--elf must be a relative path inside the workspace (no '.', '..' or leading "
                       "'/').")
    if args.project is not None and not ID.fullmatch(args.project):
        raise CliError("DX_USAGE", "--project must be a project ID.")
    if not os.path.isdir(workspace.root):
        raise CliError("DX_WORKSPACE_INVALID", f"The workspace {workspace.root} is not a directory.")
    seen = ctx.config() if workspace.has_config() else None
    plan = _ide_init_plan(ctx, recover_journal(ctx, seen, write=False) if seen is not None else None)
    with deferred_stop_signals():
        workspace.ensure_directory()
    with workspace.lock(create=True):
        ctx._config = None
        existing = ctx.config() if workspace.has_config() else None
        if existing is not None:
            existing = recover_journal(ctx, existing)
        if existing != seen:  # another invocation (or the recovery) changed the config: plan again from it
            plan = _ide_init_plan(ctx, existing)
        config, provisional = plan["config"], plan["provisional"]
        key, launch_new, tasks_new, combined = plan["key"], plan["launch_new"], plan["tasks_new"], plan["combined"]
        launch_present, tasks_present, tasks_bytes = plan["launch_present"], plan["tasks_present"], plan["tasks_bytes"]
        # Review X7R2-02: the key is persisted before the only mutating Studio call (a provisional config with the
        # kept digests), so an interruption or a lost response leads to reuse of the same project by its name.
        with deferred_stop_signals():
            workspace.write_gitignore()
            workspace.write_config(provisional)
        written = [".xverse-dx/.gitignore", ".xverse-dx/config.json"]
        project = plan["project"]
        if project is None:
            project, _created = create_dx_project(ctx, key, plan["irq"])
        config["projectId"] = provisional["projectId"] = project["projectId"]
        journal = {LAUNCH: {"before": provisional["generatedLaunchSha256"],
                            "after": H(launch_new) if plan["creates_launch"] else None},
                   TASKS: {"before": provisional["generatedTasksSha256"],
                           "after": H(tasks_new) if plan["creates_tasks"] else H(combined) if plan["merges_tasks"]
                           else None}}
        applied = merged = False
        with ide_write_section(workspace, config, provisional, journal):
            workspace.write_preview(LAUNCH, launch_new)
            workspace.write_preview(TASKS, tasks_new)
            written += [PREVIEW_LAUNCH, PREVIEW_TASKS]
            if args.write:
                if not launch_present and workspace.create_ide_file(LAUNCH, launch_new):
                    applied = True
                    written.append(VSCODE_LAUNCH)
                else:
                    ctx.diag(f"xverse-dx: {VSCODE_LAUNCH} exists and was left unchanged; copy the configuration "
                             f"from {PREVIEW_LAUNCH} into it.")
                if not tasks_present and workspace.create_ide_file(TASKS, tasks_new):
                    written.append(VSCODE_TASKS)
                    ctx.diag(f"xverse-dx: {VSCODE_TASKS} was created; add your build task labelled {label!r} to it "
                             "(the debug task depends on it).")
                elif tasks_present and args.merge_tasks:
                    workspace.write_preview("tasks.json.before", tasks_bytes)
                    written.append(".xverse-dx/ide/tasks.json.before")
                    workspace.replace_ide_file(TASKS, combined, tasks_bytes)
                    merged = True
                    written.append(VSCODE_TASKS)
                else:
                    ctx.diag(f"xverse-dx: {VSCODE_TASKS} exists and was left unchanged; merge the two "
                             f"'xverse-dx: ...' tasks from {PREVIEW_TASKS} (or run ide-init again with "
                             "--merge-tasks).")
    ctx.diag(HOST_PATHS_NOTE)
    return {"projectId": project["projectId"], "workspaceKey": key, "written": written,
            "previewFiles": [PREVIEW_LAUNCH, PREVIEW_TASKS], "applied": applied, "tasksMerged": merged}


def hdk_leaves_differ(project: dict, hdk: dict) -> bool:
    """The project's model and HDK artifacts (Deployment `artifacts` `model`, `hdk`) against the enrolled HDK."""
    try:
        deployment = next(json.loads(document["content"]) for document in project["documents"].values()
                          if document["path"].endswith("deployment.xdl.json"))
        artifacts = {item["id"]: item for item in deployment["spec"]["artifacts"]}
        current = (artifacts["model"]["sourceRef"], artifacts["model"]["digest"], artifacts["hdk"]["sourceRef"],
                   artifacts["hdk"]["digest"])
    except (KeyError, TypeError, ValueError, AttributeError, StopIteration):
        raise CliError("RTL_DEV_PROFILE_UNSUPPORTED", f"Project {project.get('projectId')} is not a developer "
                       "project.") from None
    return current != (hdk["modelUri"], hdk["modelSha256"], hdk["hdkUri"], hdk["manifestDigest"])


def retarget_hdk(ctx, project: dict, hdk: dict) -> dict:
    """One `PUT …/inputs {"retargetHdk": true}` with If-Match; on 412 re-GET once and retry while needed."""
    path = f"/api/v1/dx/projects/{urllib.parse.quote(project['projectId'], safe='')}/inputs"
    body = {"firmwareAdmissionId": None, "session": None, "retargetHdk": True}
    response = ctx.client().request("PUT", path, body, if_match=project["revision"])
    if response.status == 412:
        again = get_project(ctx, project["projectId"])
        if not hdk_leaves_differ(again, hdk):
            return again
        response = ctx.client().request("PUT", path, body, if_match=again["revision"])
        if response.status == 412:
            raise error_from_response(response, code="REVISION_CONFLICT")
    if not response.ok:
        raise error_from_response(response)
    return response.value


def cmd_retarget(ctx) -> dict:
    """Successor r1 (reviews X7-01, X7-02, X7-03, X7-08, X7-09; erratum E-23) and r2 (X7R2-01, X7R2-03, X7R2-04;
    erratum E-25): the workspace directory and `config.json` are checked before the lock is taken (missing →
    `DX_CONFIG_MISSING`, unsafe or a symbolic link → `DX_CONFIG_UNSAFE`, nothing created), then the config is
    re-read inside the lock; without `--write` the lock file is not created and nothing in the workspace or in
    Studio changes. A journal left by an interrupted write is recovered first (planned only in a dry run). The
    IDE files are rendered, the planned digests computed with the reconciliation rule and the planned config
    checked against the schema before Studio is changed; with `--write` the journaled write section follows."""
    args, workspace = ctx.args, ctx.workspace
    if args.project is not None and not ID.fullmatch(args.project):
        raise CliError("DX_USAGE", "--project must be a project ID.")
    ctx.config()  # directory and config checks before the lock (review X7R2-04)
    with workspace.lock(create=bool(args.write)):
        ctx._config = None
        on_disk = ctx.config()
        config = recover_journal(ctx, on_disk, write=bool(args.write))
        status = dx_status(ctx)
        hdk = status["hdk"]
        socket = socket_path_for(status, config["workspaceKey"])
        plans = []
        for name, digest_key in IDE_DIGESTS:
            present, current = workspace.read_ide_file(name)
            owned = present and current is not None and config[digest_key] is not None and H(
                current) == config[digest_key]
            tasks_file = ide.TasksFile(current) if owned and name == TASKS else None
            if name == LAUNCH:
                data = ide.launch_json(socket, config["armToolchainDir"])
            elif tasks_file is not None and tasks_file.strict is not None:
                data = tasks_file.regenerated(config["xverseDxPath"], config["buildTaskLabel"])
            else:
                owned = owned and name != TASKS
                data = ide.tasks_json(config["xverseDxPath"], config["buildTaskLabel"])
            plans.append((name, digest_key, owned, current, data))
        if args.write:
            workspace.check_directory()
            workspace.check_vscode()
        # The planned config: owned files get the digest of their regenerated bytes; every other recorded digest
        # follows the reconciliation rule (null when the file no longer holds it; review X7R2-03).
        updated = {**config, "dataDir": str(ctx.data_dir()), "projectId": args.project or config["projectId"],
                   "hdkId": hdk["hdkId"], "hdkVersion": hdk["version"], "socketPath": socket}
        for name, digest_key, owned, current, data in plans:
            updated[digest_key] = H(data) if owned else kept_digest(config, digest_key, current)
        config_limits(updated)  # before any Studio change (review X7R2-04)
        created = False
        if args.project is not None:
            project = get_project(ctx, args.project)
        else:
            response = ctx.client().get(f"/api/v1/projects/{urllib.parse.quote(config['projectId'], safe='')}")
            if response.ok:
                project = response.value
                if args.new_project:
                    ctx.diag(f"xverse-dx: project {config['projectId']} exists on this data root; --new-project "
                             "is not needed and was ignored.")
            elif response.status == 404:
                if not args.new_project:
                    raise CliError("DX_RETARGET_CONFLICT", f"Project {config['projectId']} is not on this data root; "
                                   "pass --new-project or --project.", http_status=404,
                                   server_code=server_code_of(response.value),
                                   details={"serverCode": server_code_of(response.value)})
                if args.write:
                    project, created = create_dx_project(ctx, config["workspaceKey"], config["irqConnected"])
                else:
                    project, created = None, True  # planned
            else:
                raise error_from_response(response)
        retargeted = project is not None and hdk_leaves_differ(project, hdk)
        if retargeted and args.write:
            project = retarget_hdk(ctx, project, hdk)
        if project is not None:
            updated["projectId"] = project["projectId"]
        files = [{"path": f".vscode/{name}", "action": "regenerated" if owned else "preview"}
                 for name, _key, owned, _current, _data in plans]
        # Review X7R3-05: compared with the config as it was on disk before any recovery of this invocation.
        config_action = "config-updated" if updated != on_disk else "unchanged"
        files.insert(0, {"path": ".xverse-dx/config.json", "action": config_action})
        written = False
        if args.write:
            workspace.ensure_directory()
            journal = {name: {"before": config[digest_key] if owned else None, "after": H(data) if owned else None}
                       for name, digest_key, owned, _current, data in plans}
            written = True
            with ide_write_section(workspace, updated, config, journal):
                for name, digest_key, owned, current, data in plans:
                    if owned:
                        workspace.replace_ide_file(name, data, current)
                    else:
                        workspace.write_preview(name, data)
                        line = (f'"gdbTarget": "{socket}"' if name == LAUNCH
                                else f'the "command" of the two "xverse-dx: ..." tasks ({config["xverseDxPath"]})')
                        ctx.diag(f"xverse-dx: .vscode/{name} was changed by you (or is absent) and was left unchanged; "
                                 f"the new version is in .xverse-dx/ide/{name}" + (f"; change the line to {line}."
                                                                                  if name == LAUNCH
                                                                                  else f"; check {line}."))
        revision = project["revision"] if project is not None else 0
        return {"projectId": updated["projectId"], "projectCreated": created, "hdkRetargeted": retargeted,
                "revision": revision, "dataDir": updated["dataDir"], "socketPath": socket, "files": files,
                "written": written}


def cmd_prepare(ctx) -> dict:
    config = ctx.config()
    with ctx.workspace.lock():
        dx_status(ctx)
        _path, data = ctx.workspace.read_elf(ctx.args.elf or config["elfPath"])
        admission = stage_and_admit(ctx, config, data)
        project = put_inputs(ctx, config["projectId"], admission["admissionId"], None)
        return {"admission": admission, "projectId": config["projectId"], "revision": project["revision"]}


def cmd_run(ctx) -> dict:
    return session_command(ctx, "run")


def cmd_debug(ctx) -> dict:
    return session_command(ctx, "debug")


def cmd_status(ctx) -> dict:
    run_id, handle = ctx.args.run_id, None
    if run_id is None:
        ctx.config()
        handle = ctx.workspace.read_session(discard=False)
        if handle is None:
            raise CliError("DX_USAGE", "No session handle in this workspace; pass --run-id.")
        run_id = handle["runId"]
    projection = get_session(ctx, run_id)
    if settled(projection) and ctx.workspace.has_config():
        with contextlib.suppress(CliError):
            with ctx.workspace.lock(wait_seconds=0):
                current = ctx.workspace.read_session()
                if current is not None and current["runId"] == run_id:
                    ctx.workspace.delete_session()
    return projection


def cmd_stop(ctx):
    wait_seconds = in_range("waitSeconds", ctx.args.wait_seconds)
    config = ctx.config() if ctx.args.run_id is None or ctx.workspace.has_config() else None
    lock = ctx.workspace.lock() if config is not None else contextlib.nullcontext()
    with lock:
        status = dx_status(ctx, require_dev=False)
        handle = ctx.workspace.read_session() if config is not None else None
        run_id = ctx.args.run_id or (handle or {}).get("runId")
        if run_id is None:
            ctx.diag("xverse-dx: no session handle in this workspace; nothing to stop.")
            return None
        ctx.run_id = run_id
        own = handle if handle is not None and handle["runId"] == run_id else None
        projection = stop_run(ctx, run_id, wait_seconds, status["ownerGeneration"], handle=own)
        if own is not None:
            ctx.workspace.delete_session()
        return projection


def _private_runtime_directory():
    """`$XDG_RUNTIME_DIR` when it is a real 0700 directory of this user, else None."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and os.path.isabs(runtime):
        try:
            info = os.stat(runtime, follow_symlinks=False)
        except OSError:
            return None
        if stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700:
            return runtime
    return None


def _safe_base(path) -> bool:
    """A real directory in which no other user can rename or replace our entries: owned by this user and not
    group/other-writable, or sticky (owned by root or this user)."""
    try:
        info = os.stat(path, follow_symlinks=False)
    except (OSError, TypeError, ValueError):
        return False
    return _safe_base_info(info)


def _safe_base_info(info) -> bool:
    """The `_safe_base` rule applied to a stat result (also to the `fstat` of the opened base; review X5R3-04)."""
    if not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.geteuid()):
        return False
    if info.st_mode & stat.S_ISVTX:
        return True
    return info.st_uid == os.geteuid() and not info.st_mode & 0o022


def _safe_ancestors(path) -> bool:
    """Review X5R4-01: no other user can re-point the path after the check: it holds no symbolic link, and every
    ancestor is a directory owned by root or this user that is not other-writable and group-writable only by
    this user's own private group without a POSIX ACL (the gdb-probe rule), unless it is sticky."""
    try:
        if os.path.realpath(path) != os.path.normpath(path):
            return False
        for ancestor in Path(path).parents:
            info = os.stat(ancestor, follow_symlinks=False)
            if not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.geteuid()):
                return False
            if info.st_mode & stat.S_ISVTX:
                continue
            if info.st_mode & 0o002:
                return False
            if info.st_mode & 0o020 and (info.st_gid != os.getegid() or not group_is_private(info.st_gid)
                                         or _has_access_acl(ancestor)):
                return False
    except (OSError, TypeError, ValueError):
        return False
    return True


def sign_in_base():
    """Review X5R2-04: `$XDG_RUNTIME_DIR` (private 0700), else the first of `$TMPDIR`, `/tmp`, `/var/tmp` that is
    a safe base; never the current directory. Review X5R4-01: a base qualifies only when its path cannot be
    re-pointed by another user after the check (`_safe_ancestors`). None when no base qualifies."""
    runtime = _private_runtime_directory()
    if runtime is not None and _safe_ancestors(runtime):
        return runtime
    for candidate in (os.environ.get("TMPDIR"), "/tmp", "/var/tmp"):
        if candidate and os.path.isabs(candidate) and _safe_base(candidate) and _safe_ancestors(candidate):
            return candidate
    return None


class SignInPage:
    """The one-shot page of erratum E-18, handled through directory descriptors (review X5R2-04): the base and
    the fresh 0700 directory are opened `O_NOFOLLOW|O_DIRECTORY` once; the page is created, and later unlinked,
    relative to the directory descriptor."""

    NAME = "sign-in.html"

    def __init__(self, sign_in_url: str):
        base = sign_in_base()
        if base is None:
            raise CliError("DX_SIGN_IN_UNAVAILABLE", "No private runtime directory and no sticky or private "
                           "temporary directory whose every parent is owned by root or you and not writable by "
                           "others (unless sticky) is available for the one-use sign-in page; unset TMPDIR or point "
                           "it at such a directory.")
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        self.base_fd = os.open(base, flags)
        self.directory_fd = None
        try:
            # Review X5R3-04: the base was checked by path and opened separately; the opened directory itself is
            # checked again (the rule of its kind), so a base swapped between the check and the open is refused.
            opened = os.fstat(self.base_fd)
            runtime = base == _private_runtime_directory()
            safe = (stat.S_ISDIR(opened.st_mode) and opened.st_uid == os.geteuid()
                    and stat.S_IMODE(opened.st_mode) == 0o700) if runtime else _safe_base_info(opened)
            if not safe:
                raise CliError("DX_SIGN_IN_UNAVAILABLE", "The directory opened for the sign-in page is not the "
                               "checked private or sticky directory.")
            self.name = "xverse-dx-sign-in-" + secrets.token_hex(8)
            os.mkdir(self.name, 0o700, dir_fd=self.base_fd)
            self.directory_fd = os.open(self.name, flags, dir_fd=self.base_fd)
            info = os.fstat(self.directory_fd)
            if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                raise CliError("DX_SIGN_IN_UNAVAILABLE", "The sign-in page directory is not a private directory.")
            text = ('<!doctype html>\n<meta charset="utf-8">\n<title>X-Verse Studio sign-in</title>\n'
                    '<p>Signing in to X-Verse Studio…</p>\n<script>location.replace(' + json.dumps(sign_in_url)
                    + ');</script>\n')
            descriptor = os.open(self.NAME, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                                 0o600, dir_fd=self.directory_fd)
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(text)
            self.path = Path(base) / self.name / self.NAME
            # The printed/opened path must still name the opened base (identity of the final component).
            named = os.stat(base, follow_symlinks=False)
            if (named.st_dev, named.st_ino) != (opened.st_dev, opened.st_ino):
                raise CliError("DX_SIGN_IN_UNAVAILABLE", "The sign-in page base directory changed while it was used.")
        except BaseException:
            self.remove()
            raise

    def remove(self) -> None:
        if self.directory_fd is not None:
            with contextlib.suppress(OSError):
                os.unlink(self.NAME, dir_fd=self.directory_fd)
            with contextlib.suppress(OSError):
                os.rmdir(self.name, dir_fd=self.base_fd)
        for descriptor in (self.directory_fd, self.base_fd):
            if descriptor is not None:
                with contextlib.suppress(OSError):
                    os.close(descriptor)
        self.directory_fd = self.base_fd = None

    def hand_over(self, seconds: float) -> bool:
        """Start the detached remover (it inherits only the two directory descriptors; its argv holds a marker,
        two descriptor numbers and the lifetime, no secret). The random directory name reaches it on stdin, not in
        its argv (review X5R4-01). The name is not secret: the opener's argv (`xdg-open`/`$BROWSER`) carries the
        page path, which other local users can read through `/proc`; the page is protected by its 0700 directory
        and the ancestor rule of `sign_in_base` (review X5R5-01). It removes the page when the token expires
        (<= 120 s) or at once on SIGTERM/SIGINT/SIGHUP. False if it cannot be started."""
        argv = [sys.executable, "-I", "-c", SIGN_IN_REMOVER, SIGN_IN_REMOVER_MARKER, str(self.base_fd),
                str(self.directory_fd), f"{max(0.0, seconds):.3f}"]
        try:
            remover = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True,
                                       pass_fds=(self.base_fd, self.directory_fd))
        except OSError:
            return False
        try:
            remover.stdin.write((self.name + "\n").encode("ascii"))
            remover.stdin.close()
        except OSError:
            with contextlib.suppress(OSError):
                remover.kill()
            return False
        for descriptor in (self.directory_fd, self.base_fd):
            with contextlib.suppress(OSError):
                os.close(descriptor)
        self.directory_fd = self.base_fd = None
        return True


SIGN_IN_REMOVER_MARKER = "xverse-dx-sign-in-remover"
# Constant program text of the remover (standard library only; run with `python -I -c`).
SIGN_IN_REMOVER = """
import os, signal, sys, time
_marker, base_fd, directory_fd, seconds = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4])
name = ""
def own_name():
    if name:
        return name
    info = os.fstat(directory_fd)
    for entry in os.listdir(base_fd):
        try:
            found = os.stat(entry, dir_fd=base_fd, follow_symlinks=False)
        except OSError:
            continue
        if (found.st_dev, found.st_ino) == (info.st_dev, info.st_ino):
            return entry
    return ""
def remove(*_args):
    try:
        os.unlink("sign-in.html", dir_fd=directory_fd)
    except OSError:
        pass
    try:
        target = own_name()
        if target:
            os.rmdir(target, dir_fd=base_fd)
    except OSError:
        pass
    os._exit(0)
for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    signal.signal(number, remove)
name = sys.stdin.readline().strip()
deadline = time.monotonic() + seconds
while time.monotonic() < deadline:
    time.sleep(min(1.0, max(0.0, deadline - time.monotonic())))
remove()
"""


def opener_argv(target: str):
    """`$BROWSER` (first entry; `%s` substituted) or `xdg-open` on a graphical session; None otherwise.

    The opener is started detached and never waited for, so a terminal browser cannot block the CLI
    (review X5-09)."""
    browser = os.environ.get("BROWSER")
    if browser:
        command = shlex.split(browser.split(os.pathsep)[0])
        if command:
            argv = [part.replace("%s", target) for part in command]
            return argv if any("%s" in part for part in command) else argv + [target]
    if (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and shutil.which("xdg-open"):
        return ["xdg-open", target]
    return None


def launch_opener(argv) -> bool:
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
        return True
    except OSError:
        return False


def cmd_studio(ctx) -> dict:
    config = ctx.optional_config()
    client = ctx.client()
    query = {}
    if config is not None:
        query["project"] = config["projectId"]
        handle = ctx.workspace.read_session(discard=False)
        if handle is not None:
            query["run"] = handle["runId"]
    url = f"http://{client.host}/" + ("?" + urllib.parse.urlencode(query) if query else "")
    if not ctx.args.open:
        return {"url": url, "opened": False, "signInUrlIssued": False}
    response = client.request("POST", "/api/v1/dx/browser-sign-in", {})
    if response.status == 404:
        raise CliError("DX_SIGN_IN_UNAVAILABLE", "Browser sign-in is unavailable; start the launcher with "
                       "--local-client.", http_status=404, server_code=server_code_of(response.value),
                       details={"serverCode": server_code_of(response.value)})
    if not response.ok:
        raise error_from_response(response)
    sign_in = response.value.get("signInUrl") if isinstance(response.value, dict) else None
    if not isinstance(sign_in, str) or not re.fullmatch(
            re.escape(f"http://{client.host}/dx/sign-in#") + r"[A-Za-z0-9_-]{43}", sign_in):
        raise CliError("DX_SIGN_IN_UNAVAILABLE", "Studio returned an unexpected sign-in URL.")
    expires = response.value.get("expiresAt")
    lifetime = SIGN_IN_PAGE_SECONDS
    if isinstance(expires, (int, float)) and not isinstance(expires, bool):
        lifetime = max(0.0, min(SIGN_IN_PAGE_SECONDS, float(expires) - time.time()))
    page = SignInPage(sign_in)
    handed = False
    try:
        target = page.path.as_uri()
        argv = opener_argv(target)
        opened = argv is not None and launch_opener(argv)
        if opened:
            ctx.diag("xverse-dx: opening a one-use sign-in page in the browser (valid 120 s).")
        else:
            ctx.diag("xverse-dx: no graphical browser was started.")
        # Review X5R2-04: the page is never deleted on its first read (a MIME sniff by the opener reads it
        # too); a detached remover deletes it when the token expires. The path is always printed, for a
        # browser that cannot be started or cannot read the runtime directory (e.g. a snap-confined one).
        ctx.diag(f"xverse-dx: if the browser does not open Studio, open {target} in a browser on this host within "
                 f"{lifetime:.0f} s (one use).")
        handed = page.hand_over(lifetime)
        if not handed:
            ctx.diag("xverse-dx: the page remover could not be started; the page is removed when this command "
                     "ends.")
            deadline = time.monotonic() + lifetime
            while time.monotonic() < deadline:
                time.sleep(min(SIGN_IN_POLL_SECONDS, max(0.0, deadline - time.monotonic())))
    finally:
        if not handed:
            page.remove()
    return {"url": url, "opened": opened, "signInUrlIssued": True}


def prune_result(plan: dict, status: str, outcomes=()) -> dict:
    return {"planId": plan["planId"], "status": status, "removals": list(plan.get("removals", [])),
            "protected": list(plan.get("protected", [])), "inboxRemovals": list(plan.get("inboxRemovals", [])),
            "outcomes": [{"target": item.get("admissionId") or item.get("name") or item.get("sha256") or "",
                          "status": item["status"], "reason": item.get("reason")} for item in outcomes]}


def cmd_maintenance(ctx) -> dict:
    args = ctx.args
    config = ctx.optional_config()
    lock = ctx.workspace.lock() if config is not None else contextlib.nullcontext()
    with lock:
        dx_status(ctx)
        client = ctx.client()
        if args.plan:
            body = {"select": "unreferenced", "keepNewest": in_range("keepNewest", args.keep_newest),
                    "includeInbox": bool(args.include_inbox)}
            plan = client.json("POST", "/api/v1/dx/firmware-retention/plans", body)
            if plan.get("orphanStore"):
                ctx.diag(f"xverse-dx: the plan also removes {len(plan['orphanStore'])} orphaned store "
                         "directories left by an earlier failed removal.")
            return prune_result(plan, "planned")
        if not PLAN_ID.fullmatch(args.apply):
            raise CliError("DX_USAGE", "--apply takes a plan ID printed by --plan (dxfrp-<uuid>).")
        plan = client.json("GET", f"/api/v1/dx/firmware-retention/plans/{args.apply}")
        applied = client.json("POST", f"/api/v1/dx/firmware-retention/plans/{args.apply}/apply",
                              {"fingerprint": plan["fingerprint"]}, idempotency_key="dx-" + secrets.token_hex(16))
        return prune_result(plan, "applied", applied.get("outcomes", []))


# -- doctor --------------------------------------------------------------------------------------------

DOCTOR_ORDER = ("python", "credential", "studio", "dev-provider", "hdk", "policy", "capacity", "owner", "socket",
                "sandbox", "gdb", "cortex-debug", "workspace")
SERVER_CHECKS = ("dev-provider", "hdk", "policy", "capacity", "owner", "socket", "sandbox")


def cmd_doctor(ctx):
    checks, codes = {}, {}

    def put(identifier, status, detail, code=None):
        checks[identifier] = {"id": identifier, "status": status, "detail": detail[:512]}
        if status == "fail":
            codes[identifier] = code or "DX_UNAVAILABLE"

    put("python", "pass" if sys.version_info >= (3, 13) else "warn", "Python " + platform.python_version())
    config, config_error = None, None
    try:
        config = ctx.optional_config()
    except CliError as error:
        config_error = error
        ctx.ignore_config = True  # review X5-05: report the config under `workspace` only
    status = None
    try:
        client = ctx.client()
        remaining = client.credential["expiresAt"] - time.time()
        if remaining < ROTATION_OVERDUE_SECONDS:
            # The launcher rotates at < 12 h left (checked every 60 s); an older file means rotation failed
            # (reported only on the launcher's stderr; erratum E-14).
            put("credential", "warn", f"local client credential for {client.host} expires in "
                f"{max(0, int(remaining))} s and was not rotated; check the launcher's stderr")
        else:
            put("credential", "pass", f"local client credential for {client.host}")
    except CliError as error:
        put("credential", "fail", f"{error.code}: {error.message}", error.code)
        for identifier in ("studio", *SERVER_CHECKS):
            put(identifier, "fail", "skipped: credential unavailable", error.code)
    if "credential" not in codes:
        try:
            status = dx_status(ctx, require_dev=False)
            put("studio", "pass", f"Studio at {client.host} serves the DX routes")
        except CliError as error:
            put("studio", "fail", f"{error.code}: {error.message}", error.code)
            for identifier in SERVER_CHECKS:
                put(identifier, "fail", "skipped: studio unreachable", error.code)
    if status is not None:
        doctor_server_checks(ctx, status, config, put)
    doctor_local_checks(ctx, config, config_error, put)
    result = {"checks": [checks[identifier] for identifier in DOCTOR_ORDER], "status": status}
    failed = [identifier for identifier in DOCTOR_ORDER if checks[identifier]["status"] == "fail"]
    if failed:
        first = failed[0]
        raise CliError(codes[first], f"doctor: {len(failed)} check(s) failed: {', '.join(failed)}.",
                       exit_code=4, details={"failed": failed}, result=result)  # cli.md 5: else 4 (X5-05)
    return result


def doctor_server_checks(ctx, status, config, put):
    available = bool(status["available"])
    if available:
        put("dev-provider", "pass", f"{PROVIDER_ID} available (runtime root {status['runtimeRoot']['name']})")
    else:
        code = status.get("unavailableCode") or "RTL_DEV_INSTALLATION_UNAVAILABLE"
        reported = "DX_NOT_CONFIGURED" if code == "DX_NOT_CONFIGURED" else "PROVIDER_UNAVAILABLE"
        put("dev-provider", "fail", f"developer lane unavailable: {code}", reported)
        for identifier in ("hdk", "policy", "owner", "socket", "sandbox"):
            put(identifier, "fail", f"developer lane unavailable: {code}", reported)
    if available:
        hdk = status["hdk"]
        detail = f"{hdk['hdkId']} {hdk['version']} manifest {hdk['manifestDigest']}"
        if config is not None and (config["hdkId"], config["hdkVersion"]) != (hdk["hdkId"], hdk["version"]):
            put("hdk", "warn", detail + f"; the workspace names {config['hdkId']} {config['hdkVersion']} "
                f"({RETARGET_HINT})")
        else:
            put("hdk", "pass", detail)
        policy = status["policy"]
        enabled = [kind for kind in ("run", "debug") if policy[kind + "Enabled"]]
        put("policy", "pass" if len(enabled) == 2 else "warn",
            f"policy {policy['policyId']}: enabled {', '.join(enabled) or 'none'}; lease <= "
            f"{policy['maxLeaseSeconds']} s; ELF <= {policy['maxElfBytes']} bytes")
        if status["ownerState"] == "fenced":
            put("owner", "fail", f"{status['ownerCode'] or 'RTL_DEV_OWNER_RECOVERY_REQUIRED'}: the developer owner "
                "is fenced for this launch; restart the launcher", status["ownerCode"]
                or "RTL_DEV_OWNER_RECOVERY_REQUIRED")
        else:
            put("owner", "pass", f"owner {status['ownerState']}")
        doctor_socket(status, config, put)
        doctor_sandbox(status, put)
    doctor_capacity(status, put)


def doctor_capacity(status, put):
    parts, level = [], "pass"
    claims, root = status["devClaims"], status["runtimeRoot"]
    if claims is not None and root is not None:
        parts.append(f"root {root['name']}: {claims['used']}/{claims['maximum']} claims used "
                     f"({claims['remaining']} remaining)")
        if claims["remaining"] < 16:
            level = "warn"
            parts.append("fewer than 16 claims left (restart the launcher for a new runtime root)")
        roots = root["roots"]
        parts.append(f"{roots['count']} runtime roots (keep {roots['keep']})")
        if roots["count"] > roots["keep"]:
            level = "warn"
            parts.append("prune old roots offline with xverse-studio-dx --dx-prune-runtime-roots")
    stranded = status["strandedRuns"]
    parts.append(f"{stranded} stranded runs")
    if stranded >= 4:
        level = "fail"
        parts.insert(0, "four stranded runs occupy all of Studio's four active-run slots; use a new data root")
    elif stranded >= 1:
        level = "warn"
        parts.append("each occupies one of Studio's four active-run slots")
    parts.append(f"{status['formalClaims']} formal claims ({status['formalDataRoot']} formal data root)")
    store = status["firmwareStore"]
    if store is not None:
        parts.append(f"firmware store {store['entries']}/{store['maxEntries']} entries, "
                     f"{store['bytes']}/{store['maxBytes']} bytes, inbox {store['inboxFiles']}")
        if store["entries"] > 0.9 * store["maxEntries"] or store["bytes"] > 0.9 * store["maxBytes"]:
            if level == "pass":
                level = "warn"
            parts.append("store above 90 % (xverse-dx maintenance firmware-prune)")
    put("capacity", level, "; ".join(parts), "DX_UNAVAILABLE")


def doctor_socket(status, config, put):
    base = status["socketBase"]
    try:
        info = os.stat(base, follow_symlinks=False)
        private = stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700
    except (OSError, TypeError):
        private = False
    if not private:
        put("socket", "fail", f"the published socket base {base} is not a private 0700 directory of this user",
            "RTL_DEV_RUNTIME_DIR_UNAVAILABLE")
    elif config is None:
        put("socket", "warn", f"socket base {base}; no workspace configuration (run xverse-dx ide-init)")
    elif config["socketPath"] != f"{base}/xverse-dx/{config['workspaceKey']}/gdb.sock":
        put("socket", "warn", f"config.json socketPath differs from the path under the published base {base}; "
            f"{RETARGET_HINT}")
    else:
        stale, irregular, unknown = stale_socket_directories(base)
        if stale or irregular or unknown:  # DX-T009 r1-r3 (E-28, E-30, E-31): key directories whose owner is gone
            parts = []
            if stale:
                parts.append(f"{len(stale)} stale session director{'y' if len(stale) == 1 else 'ies'} under "
                             f"{base}/xverse-dx whose owner is gone (removed at the next launcher start)")
            if irregular:
                parts.append(f"{len(irregular)} session director{'y' if len(irregular) == 1 else 'ies'} without an "
                             f"owner that the launcher will not remove ({', '.join(irregular[:4])}; unexpected "
                             "content, mode or owner, or created less than 2 s ago): inspect and remove by hand")
            if unknown:
                parts.append(f"{len(unknown)} session director{'y' if len(unknown) == 1 else 'ies'} whose lock state is "
                             "unknown here (lock holders are read from /proc/locks, which does not show the locks of "
                             "processes in another PID namespace; run doctor where the launcher runs): not reported as "
                             "stale")
            put("socket", "warn", f"socket {config['socketPath']}; " + "; ".join(parts))
        else:
            put("socket", "pass", f"socket {config['socketPath']}")


def stale_socket_directories(base) -> tuple:
    """(stale, irregular, unknown) key directories under `<base>/xverse-dx/`, read-only (reviews X9R2-04, X9R3-05):
    `stale` have the shape the launcher-start reaper removes (`stale_key_directory_shape`, the same code) and no lock
    holder in /proc/locks; `irregular` are key directories without a lock holder that the reaper will not remove;
    `unknown` are key directories whose lock state cannot be determined here (counted as held, never as stale)."""
    stale, irregular, unknown = [], [], []
    try:
        names = sorted(os.listdir(os.path.join(base, "xverse-dx")))
    except (OSError, TypeError):
        return stale, irregular, unknown
    for name in names:
        if KEY_DIRECTORY_NAME.fullmatch(name) is None:
            continue
        directory = Path(base) / "xverse-dx" / name
        held = lock_held_by_anyone(directory / KEY_LOCK_NAME)
        if held is None:
            unknown.append(name)
        elif not held:
            (stale if stale_key_directory_shape(directory) else irregular).append(name)
    return stale, irregular, unknown


def doctor_sandbox(status, put):
    if status["sandbox"] != "valid":
        put("sandbox", "fail", f"sandbox {status['sandbox']}: the bwrap binary differs from the policy",
            "RTL_DEV_SANDBOX_UNAVAILABLE")
        return
    bwrap = status["policy"]["bwrapPath"]
    checked, reason = open_checked(bwrap, root_owned_executable)
    if checked is None:
        # Review X5-02: a path published by the server is executed only when it is a root-owned system binary.
        put("sandbox", "fail", f"{bwrap} was not executed: {reason}; the sandbox probe runs only a root-owned "
            "bwrap whose directories are root-owned and not group/other-writable", "RTL_DEV_SANDBOX_UNAVAILABLE")
        return
    try:
        completed = run_checked(checked, ["--unshare-user", "--unshare-net", "--ro-bind", "/", "/", "--",
                                          "/bin/true"], capture=False)
        ok = completed.returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    if ok:
        put("sandbox", "pass", f"{bwrap} creates user and network namespaces")
    else:
        put("sandbox", "fail", f"{bwrap} cannot create the sandbox: {USERNS_PREREQUISITE}",
            "RTL_DEV_SANDBOX_UNAVAILABLE")


class Checked:
    """A resolved executable opened `O_NOFOLLOW` after its trust check; `run_checked` executes exactly this
    open file (review X5R2-02)."""

    def __init__(self, real: Path, descriptor: int):
        self.real, self.descriptor = real, descriptor

    def close(self) -> None:
        with contextlib.suppress(OSError):
            os.close(self.descriptor)


def open_checked(path, check):
    """(Checked, None) or (None, reason). The path must be absolute (no `PATH` lookup, no workspace-relative
    resolution). It is resolved once; `check(real)` decides trust on the resolved path, whose parents the check
    requires to be unwritable by other users; the resolved file is then opened without following links and
    must be the inode that was checked. A later change of the published path (e.g. a re-pointed symbolic
    link) therefore cannot change what is executed."""
    if not isinstance(path, str) or not os.path.isabs(path):
        return None, "the path is not absolute"
    try:
        real = Path(os.path.realpath(path))
        before = os.stat(real, follow_symlinks=False)
    except (OSError, ValueError):
        return None, "the path does not resolve"
    trusted, reason = check(str(real))
    if not trusted:
        return None, reason
    try:
        descriptor = os.open(real, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None, "the checked file cannot be opened"
    info = os.fstat(descriptor)
    if ((info.st_dev, info.st_ino) != (before.st_dev, before.st_ino) or not stat.S_ISREG(info.st_mode)
            or not info.st_mode & 0o111):
        os.close(descriptor)
        return None, "the file changed after its check"
    return Checked(real, descriptor), None


def run_checked(checked: Checked, arguments, *, capture: bool):
    """Execute the held file through `/proc/self/fd/N` (argv[0] = its resolved path); without `/proc`, the
    resolved absolute path (no `PATH` lookup)."""
    descriptor = checked.descriptor
    proc = f"/proc/self/fd/{descriptor}"
    executable = proc if os.path.exists(f"/proc/{os.getpid()}/fd/{descriptor}") else str(checked.real)
    try:
        return subprocess.run([str(checked.real), *arguments], executable=executable, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=10, check=False, close_fds=True,
                              pass_fds=(descriptor,))
    finally:
        checked.close()


def root_owned_executable(path):
    """(True, None) when the resolved path and every parent directory are owned by root and not group- or
    other-writable and the file is a regular executable; else (False, reason)."""
    try:
        real = Path(os.path.realpath(path))
        info = os.stat(real)
    except (OSError, TypeError, ValueError):
        return False, "the path does not resolve"
    if not stat.S_ISREG(info.st_mode) or not info.st_mode & 0o111:
        return False, "not a regular executable file"
    for component in (real, *real.parents):
        try:
            entry = os.stat(component, follow_symlinks=False)
        except OSError:
            return False, f"{component} cannot be inspected"
        if entry.st_uid != 0:
            return False, f"{component} is not owned by root"
        if entry.st_mode & 0o022:
            return False, f"{component} is group- or other-writable"
    return True, None


def group_is_private(gid: int) -> bool:
    """Review X5R2-03: the group is this user's private group: its member list holds no other user and no other
    account has it as its primary group (a shared `users`/`staff` group is not private)."""
    try:
        user = pwd.getpwuid(os.geteuid())
        group = grp.getgrgid(gid)
        accounts = pwd.getpwall()
    except (KeyError, OSError):
        return False
    if any(member != user.pw_name for member in group.gr_mem):
        return False
    return all(account.pw_uid == user.pw_uid for account in accounts if account.pw_gid == gid)


def _has_access_acl(path) -> bool:
    """Review X5R3-02: a POSIX access ACL can grant named users write access through the group-class mask; a
    group-writable component that carries one is not trusted. An unreadable attribute fails closed."""
    try:
        os.getxattr(path, "system.posix_acl_access", follow_symlinks=False)
        return True
    except OSError as error:
        return error.errno not in (errno.ENODATA, errno.ENOTSUP, errno.EOPNOTSUPP)


def private_tool(path, workspace_root):
    """Doctor runs a configured tool (`--version`) only outside the workspace and only when the file and every
    parent are owned by root or this user, not other-writable, and group-writable only by the user's own
    private group (reviews X5-03, X5R2-03) and carrying no POSIX access ACL (review X5R3-02). Best effort: the
    private-group rule relies on NSS enumeration, which may be incomplete for directory services (erratum E-22);
    the probe only warns. Returns (trusted, reason)."""
    try:
        real = Path(os.path.realpath(path))
        info = os.stat(real)
    except (OSError, TypeError, ValueError):
        return False, "the path does not resolve"
    workspace = Path(os.path.realpath(workspace_root))
    if real == workspace or workspace in real.parents:
        return False, "it lies inside the workspace"
    if not stat.S_ISREG(info.st_mode):
        return False, "not a regular file"
    private_group = None
    for component in (real, *real.parents):
        try:
            entry = os.stat(component, follow_symlinks=False)
        except OSError:
            return False, f"{component} cannot be inspected"
        if entry.st_uid not in (0, os.geteuid()) or entry.st_mode & 0o002:
            return False, f"{component} is owned by another user or other-writable"
        if entry.st_mode & 0o020:
            if entry.st_gid != os.getegid():
                return False, f"{component} is writable by another group"
            if _has_access_acl(component):
                return False, f"{component} is group-writable and carries a POSIX ACL"
            if private_group is None:
                private_group = group_is_private(entry.st_gid)
            if not private_group:
                return False, f"{component} is writable by a group shared with other users"
    return True, None


def doctor_local_checks(ctx, config, config_error, put):
    gdb = (os.path.join(config["armToolchainDir"], "arm-none-eabi-gdb") if config is not None
           else shutil.which("arm-none-eabi-gdb"))
    version, refused = None, False
    if gdb and os.path.isfile(gdb):
        checked, reason = open_checked(os.path.abspath(gdb) if config is None else gdb,
                                       lambda candidate: private_tool(candidate, ctx.workspace.root))
        if checked is None:
            put("gdb", "warn", f"{gdb} was not executed: {reason}")
            refused = True
        else:
            try:
                completed = run_checked(checked, ["--version"], capture=True)
                version = completed.stdout.decode("utf-8", "replace").splitlines()[0] if completed.stdout else ""
            except (OSError, subprocess.SubprocessError, IndexError):
                version = None
    if refused:
        pass
    elif version is None:
        put("gdb", "warn", "DX_GDB_NOT_FOUND: arm-none-eabi-gdb was not found (Arm GNU Toolchain 14.2, GDB 15.2)")
    else:
        put("gdb", "pass" if "15.2" in version else "warn", version[:200] or "no version output")
    manifests = sorted(glob.glob(os.path.expanduser("~/.vscode/extensions/marus25.cortex-debug-1.12.1*/package.json")))
    found = None
    for manifest in manifests:
        try:
            with open(manifest, "rb") as stream:
                found = json.loads(stream.read(1024 * 1024)).get("version")
        except (OSError, ValueError):
            continue
        if found == "1.12.1":
            break
    put("cortex-debug", "pass" if found == "1.12.1" else "warn",
        "marus25.cortex-debug 1.12.1 installed" if found == "1.12.1"
        else "marus25.cortex-debug 1.12.1 not found in ~/.vscode/extensions (install the pinned VSIX)")
    if config_error is not None:
        put("workspace", "fail", f"{config_error.code}: {config_error.message}", config_error.code)
        return
    if config is None:
        put("workspace", "warn", f"no .xverse-dx/config.json in {ctx.workspace.root} (run xverse-dx ide-init)")
        return
    missing = [name for name, check in (("xverseDxPath", os.path.isfile(config["xverseDxPath"])),
                                        ("armToolchainDir", os.path.isdir(config["armToolchainDir"]))) if not check]
    if missing:
        # Review X7-05: the usual stale case (a moved or deleted venv) names its remedy too.
        put("workspace", "fail", f"config.json names missing paths: {', '.join(missing)}; {STALE_REMEDY}",
            "DX_WORKSPACE_INVALID")
        return
    if config["projectId"] == PENDING_PROJECT:  # review X7R2-02
        put("workspace", "fail", "ide-init was interrupted before its Studio project was recorded; run `xverse-dx "
            "ide-init` again (it reuses the workspace key)", "DX_CONFIG_MISSING")
        return
    tracked = [name for name in (".vscode/launch.json", ".vscode/tasks.json")
               if git_tracked(ctx.workspace.root, name)]
    stale = stale_task_commands(ctx.workspace)
    findings = []
    try:
        journal = ctx.workspace.read_journal()
    except CliError as unsafe:  # review X7R3-03: reported, not fatal for the report
        findings.append(f"{unsafe.message} Remove .xverse-dx/ide-pending.json, then run `xverse-dx retarget --write`")
    else:
        if journal is not None:  # review X7R2-01: a write section was killed
            findings.append("an interrupted ide-init/retarget left .xverse-dx/ide-pending.json; run `xverse-dx "
                            "retarget --write` to recover generator ownership")
    debris = ctx.workspace.temporary_debris()
    if debris:  # review X7R3-04: temporaries of a killed write
        findings.append(f"temporary files of an interrupted write remain ({', '.join(debris[:4])}"
                        f"{', ...' if len(debris) > 4 else ''}) may be left over; if no xverse-dx command is running in this "
                        "workspace, they can be deleted")
    if tracked:
        findings.append(f"{', '.join(tracked)} tracked by git; they contain absolute host paths")
    if stale:
        # ide-templates.md section 3: the xverse-dx path recorded in tasks.json no longer exists.
        findings.append(f".vscode/tasks.json runs {', '.join(stale)}, which no longer exists; {STALE_REMEDY}")
    if findings:
        put("workspace", "warn", "; ".join(findings))
    else:
        put("workspace", "pass", f"workspace {ctx.workspace.root}")


STALE_REMEDY = ("run `xverse-dx ide-init` again with the current xverse-dx (it records the new path), then "
                "`xverse-dx retarget --write` and merge the preview")


def stale_task_commands(workspace) -> list:
    """Commands of the `xverse-dx: ...` tasks in a strict-JSON `.vscode/tasks.json` that are not files."""
    _present, data = workspace.read_ide_file(TASKS)
    tasks = ide.TasksFile(data) if data is not None else None
    if tasks is None or tasks.strict is None:
        return []
    commands = {task.get("command") for task in tasks.strict["tasks"] if isinstance(task, dict)
                and isinstance(task.get("label"), str) and task["label"].startswith(ide.GENERATED_PREFIX)}
    return sorted(command for command in commands if isinstance(command, str) and not os.path.isfile(command))


# -- test (DX-T010; junit-mapping.md) --------------------------------------------------------------------

FORMAL_PROVIDER_ID = "renode.verilator"
FORMAL_PROJECT_NAME = "xverse-dx formal regression"
FORMAL_BLUEPRINT = "m55-rtl-reference"
TEST_RUN_SECONDS = 90.0
NOT_DISPOSABLE_MESSAGE = ("xverse-dx test consumes formal claims; after the next Studio restart this data root's formal "
                          "lane is fenced until a formal retirement surface exists (FU-1). Run it only against a "
                          "disposable data root started with --formal-disposable-root.")
ARTIFACT_TOKENS = {"{{FIRMWARE_URI}}": ("firmwareArtifact", "uri"), "{{FIRMWARE_DIGEST}}": ("firmwareArtifact", "sha256"),
                   "{{MODEL_URI}}": ("modelArtifact", "uri"), "{{MODEL_DIGEST}}": ("modelArtifact", "sha256"),
                   "{{BUILD_RECEIPT_URI}}": ("buildReceipt", "uri"),
                   "{{BUILD_RECEIPT_DIGEST}}": ("buildReceipt", "sha256")}
RTL_EXTENSION = "io.xverse.verification.rtl"


def quoted(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def formal_project(ctx, project_id: str) -> dict:
    response = ctx.client().get(f"/api/v1/projects/{quoted(project_id)}")
    if response.status == 404:
        raise CliError("NOT_FOUND", f"Project {project_id} is not on this data root.", http_status=404,
                       server_code=server_code_of(response.value), details={"serverCode": server_code_of(
                           response.value)})
    if not response.ok:
        raise error_from_response(response)
    return response.value


def list_projects(ctx) -> list:
    items, cursor = [], None
    for _page in range(MAX_RUN_PAGES):
        path = "/api/v1/projects?limit=200" + (f"&cursor={quoted(cursor)}" if cursor else "")
        value = ctx.client().json("GET", path)
        items += [item for item in value.get("items") or [] if isinstance(item, dict)]
        cursor = value.get("nextCursor")
        if not cursor:
            return items
    raise CliError("DX_INTERNAL_ERROR", "GET /api/v1/projects did not end within the page limit.")


def enrolled_build(ctx) -> dict:
    """Section 0.1 step 3: the formal provider's enrolled build (CN-06), selected by --enrollment-id when given."""
    value = ctx.client().json("GET", "/api/v1/providers")
    descriptor = next((item for item in value.get("items") or []
                       if isinstance(item, dict) and item.get("providerId") == FORMAL_PROVIDER_ID), None)
    builds = ((descriptor or {}).get("hardwareVerification") or {}).get("enrolledBuilds") or []
    builds = [build for build in builds if isinstance(build, dict)]
    if ctx.args.enrollment_id:
        builds = [build for build in builds if build.get("enrollmentId") == ctx.args.enrollment_id]
    if not builds:
        raise CliError("DX_FORMAL_PROJECT_UNAVAILABLE", "The formal provider has no enrolled build"
                       + (f" with enrollmentId {ctx.args.enrollment_id}" if ctx.args.enrollment_id else "")
                       + "; start the launcher with the formal flags.")
    if len(builds) > 1:
        raise CliError("DX_FORMAL_PROJECT_AMBIGUOUS", "The formal provider has several enrolled builds; select one "
                       "with --enrollment-id.", details={"enrollmentIds": [b.get("enrollmentId") for b in builds]})
    return builds[0]


def substitute_tokens(value, build: dict):
    """Whole-leaf typed replacement of the six artifact tokens (never text replacement)."""
    if isinstance(value, str) and value in ARTIFACT_TOKENS:
        member, key = ARTIFACT_TOKENS[value]
        replacement = (build.get(member) or {}).get(key)
        if not isinstance(replacement, str) or not replacement:
            raise CliError("DX_FORMAL_PROJECT_UNAVAILABLE", f"The enrolled build has no {member}.{key}.")
        return replacement
    if isinstance(value, list):
        return [substitute_tokens(item, build) for item in value]
    if isinstance(value, dict):
        return {key: substitute_tokens(item, build) for key, item in value.items()}
    return value


def serialize_document(value) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def document_order(item) -> tuple:
    _document_id, document = item
    path = document.get("path", "") if isinstance(document, dict) else ""
    return (0 if path.endswith("deployment.xdl.json") else 1 if path.endswith("scenario.xdl.json") else 2, path)


def put_document(ctx, project: dict, document_id: str, content: str):
    path = f"/api/v1/projects/{quoted(project['projectId'])}/documents/{quoted(document_id)}"
    return ctx.client().request("PUT", path, {"format": "json", "content": content}, if_match=project["revision"])


def headless_project(ctx) -> dict:
    """Section 0.1 steps 1-4 (public Studio routes only)."""
    same = [item for item in list_projects(ctx) if item.get("name") == FORMAL_PROJECT_NAME]
    if len(same) > 1:
        raise CliError("DX_FORMAL_PROJECT_AMBIGUOUS", f"More than one project is named '{FORMAL_PROJECT_NAME}'; "
                       "select one with --project.", details={"projectIds": [item.get("projectId") for item in same]})
    build = enrolled_build(ctx)
    if same:
        project = formal_project(ctx, same[0]["projectId"])
    else:
        try:
            created = ctx.client().request("POST", "/api/v1/projects",
                                           {"name": FORMAL_PROJECT_NAME, "blueprintRef": FORMAL_BLUEPRINT})
        except TransportError:
            # Not idempotent: a creation whose response was lost is found by name (exactly one), else reported.
            again = [item for item in list_projects(ctx) if item.get("name") == FORMAL_PROJECT_NAME]
            if len(again) != 1:
                raise
            created = None
            project = formal_project(ctx, again[0]["projectId"])
        if created is not None:
            if created.status != 201:
                raise error_from_response(created)
            project = created.value
    for document_id, document in sorted((project.get("documents") or {}).items(), key=document_order):
        try:
            value = json.loads(document["content"])
        except (KeyError, TypeError, ValueError):
            continue
        replaced = substitute_tokens(value, build)
        if replaced == value:
            continue
        response = put_document(ctx, project, document_id, serialize_document(replaced))
        if not response.ok:
            raise error_from_response(response, code="REVISION_CONFLICT" if response.status == 412 else None)
        project = response.value  # revisions chain: Deployment, then Scenario
    return project


def formal_readiness(ctx, project: dict) -> dict:
    """Section 0 check (3): one formal preflight; owner and capacity facts before the ready status."""
    path = f"/api/v1/projects/{quoted(project['projectId'])}/preflights"
    value = ctx.client().json("POST", path, {"revision": project["revision"], "providerId": FORMAL_PROVIDER_ID})
    readiness = value.get("readiness") if isinstance(value.get("readiness"), dict) else {}
    resources = readiness.get("resources") if isinstance(readiness.get("resources"), dict) else {}
    ownership = readiness.get("ownership") if isinstance(readiness.get("ownership"), dict) else {}
    if resources.get("status") != "available" or ownership.get("status") != "available":
        # Blocked or fenced: the capacity is then not trusted (a fenced owner reports its default).
        raise CliError("DX_TEST_FORMAL_UNAVAILABLE", "The formal lane is blocked or fenced on this data root "
                       f"(resources {resources.get('status')}, ownership {ownership.get('status')}); use a fresh "
                       "disposable data root.", details={"preflightId": value.get("preflightId"),
                                                         "diagnostics": bounded(value.get("diagnostics"))})
    capacity = ((resources.get("facts") or {}).get("executionCapacity") or {}).get("remaining")
    if not isinstance(capacity, int) or capacity < 2:
        raise CliError("DX_TEST_FORMAL_CAPACITY", f"The formal lane has {capacity} run claims left; the suite needs "
                       "2. Use a fresh disposable data root.", details={"remaining": capacity})
    if value.get("status") != "ready":
        code, diagnostic = code_from_diagnostics(value.get("diagnostics"), "PREFLIGHT_BLOCKED")
        if diagnostic is not None:
            report_diagnostic(ctx, diagnostic)
        raise CliError(code, (diagnostic or {}).get("message") or f"Formal preflight is {value.get('status')}.",
                       details={"preflightId": value.get("preflightId"),
                                "diagnostics": bounded(value.get("diagnostics"))})
    return value


def scenario_of(project: dict):
    for document_id, document in (project.get("documents") or {}).items():
        if isinstance(document, dict) and str(document.get("path", "")).endswith("scenario.xdl.json"):
            return document_id, json.loads(document["content"])
    raise CliError("DX_FORMAL_PROJECT_UNAVAILABLE", "The project has no Scenario document.")


def case_leaves(scenario: dict) -> tuple:
    """The three leaves a case changes (section 2 (1))."""
    try:
        rtl = scenario["extensions"][RTL_EXTENSION]
        return (scenario["spec"]["initialConditions"]["caseId"], rtl["caseId"], rtl["irq"]["connected"])
    except (KeyError, TypeError):
        raise CliError("DX_FORMAL_PROJECT_UNAVAILABLE", "The Scenario is not a formal m55-rtl-reference Scenario.")


def with_leaves(scenario: dict, leaves: tuple) -> dict:
    value = json.loads(json.dumps(scenario))
    value["spec"]["initialConditions"]["caseId"] = leaves[0]
    value["extensions"][RTL_EXTENSION]["caseId"] = leaves[1]
    value["extensions"][RTL_EXTENSION]["irq"]["connected"] = leaves[2]
    return value


def set_case_leaves(ctx, project_id: str, leaves: tuple, *, allowed=None) -> tuple:
    """One revision-checked Scenario PUT; a 412 is retried once after re-reading when the leaves are unchanged (the
    prepare rule, cli.md section 5). `allowed`: write only when the current leaves are one of these (restore).
    Returns (project, written)."""
    project = formal_project(ctx, project_id)
    document_id, scenario = scenario_of(project)
    before = case_leaves(scenario)
    if allowed is not None and before not in allowed:
        return project, False
    if before == leaves:
        return project, False
    response = put_document(ctx, project, document_id, serialize_document(with_leaves(scenario, leaves)))
    if response.status == 412:
        project = formal_project(ctx, project_id)
        document_id, scenario = scenario_of(project)
        if case_leaves(scenario) != before:
            raise error_from_response(response, code="REVISION_CONFLICT",
                                      message="The Scenario case leaves changed concurrently.")
        response = put_document(ctx, project, document_id, serialize_document(with_leaves(scenario, leaves)))
    if not response.ok:
        raise error_from_response(response, code="REVISION_CONFLICT" if response.status == 412 else None)
    return response.value, True


def read_label(prefix: str, error) -> str:
    """E-36 (1), review X10R2-02: the row-2 type of a failed read names an HTTP status only when the server answered THIS
    request with one: a 401 or 403 after the credential re-read (`DX_AUTH_FAILED`). Any other CLI error (a failed identity
    proof, which carries the identity route's status, or the credential file) is `<prefix>_ERROR`; its code goes into
    the message."""
    if error.code == "DX_AUTH_FAILED":
        return f"{prefix}_{error.http_status if isinstance(error.http_status, int) else 401}"
    return f"{prefix}_ERROR"


def read_message(error) -> str:
    return error.message if error.code == "DX_AUTH_FAILED" else f"{error.code}: {error.message}"


def first_code(diagnostics, fallback: str) -> str:
    """E-35 (3): the first diagnostic code of the CLI table, else the first well-formed code, else `fallback`."""
    codes = [item.get("code") for item in diagnostics if isinstance(item, dict)] if isinstance(diagnostics, list) else []
    codes = [code for code in codes if isinstance(code, str) and junit.CODE.fullmatch(code)]
    return next((code for code in codes if code in CODE_EXITS), codes[0] if codes else fallback)


def run_case(ctx, project_id: str, case_id: str, nonce: str, written: list) -> dict:
    """Section 2 for one case. Every failure maps to a row (E-35 (1)): before the start row 1, after it row 2.
    `written` receives the leaves this CLI writes, before the PUT (E-35 (2))."""
    leaves = (case_id, case_id, case_id == "poll-and-irq")
    try:
        written.append(leaves)  # before the PUT: a signal between its answer and this line must not lose it (E-35 (2))
        project, _changed = set_case_leaves(ctx, project_id, leaves)
        path = f"/api/v1/projects/{quoted(project_id)}/preflights"
        response = ctx.client().request("POST", path, {"revision": project["revision"],
                                                       "providerId": FORMAL_PROVIDER_ID})
    except TransportError as error:
        return junit.not_started(case_id, "DX_TEST_NOT_STARTED", error.message)
    except CliError as error:
        return junit.not_started(case_id, error.code, error.message)
    if not response.ok:
        return junit.not_started(case_id, first_code([response.value], "DX_TEST_NOT_STARTED"),
                                 f"Preflight answered HTTP {response.status}.")
    preflighted = response.value if isinstance(response.value, dict) else {}
    if preflighted.get("status") != "ready":
        return junit.not_started(case_id, first_code(preflighted.get("diagnostics"), "PREFLIGHT_BLOCKED"),
                                 f"Preflight is {preflighted.get('status')}.", snapshot_id=preflighted.get("snapshotId"))
    snapshot_id = preflighted.get("snapshotId")
    key = f"dx-test-{nonce}-{case_id}"
    body = {"snapshotId": snapshot_id, "preflightId": preflighted.get("preflightId")}
    try:
        try:
            started = ctx.client().request("POST", "/api/v1/runs", body, idempotency_key=key)
        except TransportError:
            started = ctx.client().request("POST", "/api/v1/runs", body, idempotency_key=key)  # same key: one run
    except TransportError as error:
        return junit.not_started(case_id, "DX_TEST_NOT_STARTED", error.message, snapshot_id=snapshot_id)
    except CliError as error:  # e.g. DX_AUTH_FAILED: the start was not accepted
        return junit.not_started(case_id, error.code, error.message, snapshot_id=snapshot_id)
    if not started.ok:
        return junit.not_started(case_id, first_code([started.value], "DX_TEST_NOT_STARTED"),
                                 f"The start was refused (HTTP {started.status}).", snapshot_id=snapshot_id)
    run_id = (started.value or {}).get("runId") if isinstance(started.value, dict) else None
    if not isinstance(run_id, str):
        return junit.not_started(case_id, "DX_TEST_NOT_STARTED", "The start answer has no runId.",
                                 snapshot_id=snapshot_id)
    ctx.run_id = run_id
    deadline = time.monotonic() + TEST_RUN_SECONDS
    state = None
    while True:
        try:
            response = ctx.client().request("GET", f"/api/v1/runs/{quoted(run_id)}")
        except TransportError:
            response = None  # retried until the bound
        except CliError as error:  # DX_AUTH_FAILED after the credential re-read, or a failed identity proof (E-36)
            return junit.incomplete(case_id, read_label("RUN_READ", error), read_message(error), run_id=run_id,
                                    snapshot_id=snapshot_id)
        if response is not None:
            if not response.ok:
                return junit.incomplete(case_id, f"RUN_READ_{response.status}",
                                        f"GET run answered HTTP {response.status}.", run_id=run_id,
                                        snapshot_id=snapshot_id)
            state = response.value.get("state") if isinstance(response.value, dict) else None
        if state in TERMINAL:
            break
        if time.monotonic() >= deadline:
            return junit.incomplete(case_id, "DX_TEST_INCOMPLETE",
                                    f"Run {run_id} is not terminal after {int(TEST_RUN_SECONDS)} s (state {state}).",
                                    run_id=run_id, snapshot_id=snapshot_id)
        sleep_until(deadline)
    try:
        result = ctx.client().request("GET", f"/api/v1/runs/{quoted(run_id)}/hardware-result")
    except TransportError as error:
        return junit.incomplete(case_id, "HARDWARE_RESULT_TRANSPORT", error.message, run_id=run_id,
                                snapshot_id=snapshot_id)
    except CliError as error:
        return junit.incomplete(case_id, read_label("HARDWARE_RESULT", error), read_message(error), run_id=run_id,
                                snapshot_id=snapshot_id)
    if not result.ok or not isinstance(result.value, dict):
        return junit.incomplete(case_id, f"HARDWARE_RESULT_{result.status}",
                                f"GET hardware-result answered HTTP {result.status}"
                                + (f" ({server_code_of(result.value)})." if server_code_of(result.value) else "."),
                                run_id=run_id, snapshot_id=snapshot_id)
    return junit.from_result(case_id, result.value, run_id, snapshot_id)


def test_result(path: Path, cases: list) -> dict:
    return {"suite": junit.SUITE, "junitPath": str(path), "counts": junit.counts(cases),
            "cases": [{key: case[key] for key in ("caseId", "runId", "outcome", "reason", "firmwareVerdict",
                                                  "caseAssessment")} for case in cases]}


def restore_leaves(ctx, project_id: str, original: tuple, written: list) -> None:
    """E-35 (2): restore the original leaves when the current leaves are the original or leaves this CLI wrote; warn
    only when someone else changed them. E-36 (1): never raises (a cancellation excepted, which is not an Exception): a
    failing restore must not cost the report."""
    try:
        project, _changed = set_case_leaves(ctx, project_id, original, allowed=[original, *written])
        current = case_leaves(scenario_of(project)[1])
        if not _changed and current != original and current not in written:
            ctx.diag("xverse-dx: the Scenario case leaves were changed by someone else during the test; they are left "
                     "as they are.")
    except CliError as error:
        ctx.diag(f"xverse-dx: the Scenario case leaves could not be restored ({error.code}); restore them in Studio.")
    except Exception as unexpected:
        ctx.diag(f"xverse-dx: the Scenario case leaves could not be restored (unexpected {type(unexpected).__name__}); "
                 "restore them in Studio.")


def cmd_test(ctx) -> dict:
    args = ctx.args
    ctx.ignore_config = True  # E-33 (10): address the launcher by data root, without a workspace
    path = Path(os.path.abspath(args.junit))

    def finish(cases: list) -> dict:
        result = test_result(path, cases)
        try:
            junit.write(path, junit.render(cases))
        except junit.OutputExists:
            raise CliError("DX_OUTPUT_EXISTS", f"{path} appeared during the run; nothing was written.",
                           result=result) from None
        except OSError as error:
            raise CliError("DX_TEST_INCOMPLETE", f"The JUnit file {path} could not be written "
                           f"({error.strerror}); the results are in the JSON output.", result=result) from None
        return result

    # DX11-R1-01: no asynchronous cancellation between reservation and settlement. During case work an
    # already-started request can finish, but each subsequent request checks the pending stop before it starts.
    with deferred_stop_signals():
        try:
            junit.reserve(path)  # E-35 (1): an unusable report path must consume no formal claim
        except junit.OutputExists:
            raise CliError("DX_OUTPUT_EXISTS", f"{path} exists; choose a JUnit path that does not exist.") from None
        except junit.OutputUnwritable as reason:
            raise CliError("DX_OUTPUT_UNWRITABLE", f"cannot write the JUnit file {path} ({reason}); nothing was "
                           "started.") from None

        project_id, original = None, None
        written: list = []
        cases: list = []
        outcome = None
        ctx.check_test_stop_on_request = True
        try:
            ctx.check_test_stop()
            status = dx_status(ctx, require_dev=False)
            if status.get("formalDataRoot") != "disposable":
                ctx.diag(f"xverse-dx: {NOT_DISPOSABLE_MESSAGE}")
                raise CliError("DX_TEST_ROOT_NOT_DISPOSABLE", NOT_DISPOSABLE_MESSAGE)
            project = formal_project(ctx, args.project) if args.project else headless_project(ctx)
            formal_readiness(ctx, project)
            _document_id, scenario = scenario_of(project)
            original = case_leaves(scenario)
            nonce = secrets.token_hex(8)
            project_id = project["projectId"]
            for case_id, _expected in junit.CASES:
                ctx.check_test_stop()
                cases.append(run_case(ctx, project_id, case_id, nonce, written))
        except (Cancelled, Exception) as interrupted:
            outcome = interrupted
        finally:
            ctx.check_test_stop_on_request = False

        # E-36: restore and attempt the single report write before re-delivering a stop.
        if written:  # settle completed cases
            restore_leaves(ctx, project_id, original, written)
        if isinstance(outcome, CliError) and project_id is None:
            cases = junit.skipped_suite(outcome.code, outcome.message)
        elif outcome is not None:
            cancelled = isinstance(outcome, Cancelled)
            code = "DX_CANCELLED" if cancelled else "DX_INTERNAL_ERROR"
            message = "Cancelled by a signal." if cancelled else f"Unexpected {type(outcome).__name__}."
            completed = {case["caseId"] for case in cases}
            cases.extend(junit.not_started(case_id, code, message)
                         for case_id, _expected in junit.CASES if case_id not in completed)
        try:
            result = finish(cases)
        except CliError as output_error:
            if isinstance(outcome, Cancelled) or _DEFERRAL["pending"] is not None:
                ctx.diag(f"xverse-dx: {output_error.code}: {output_error.message}")
            if isinstance(outcome, Cancelled):
                raise outcome
            raise
        if isinstance(outcome, Cancelled):
            raise outcome
        if isinstance(outcome, CliError) and project_id is None:
            outcome.result = result
            raise outcome
        if outcome is not None:
            raise CliError("DX_INTERNAL_ERROR", f"Unexpected {type(outcome).__name__}; please report it.",
                           details={"type": type(outcome).__name__}, result=result)
        code = junit.exit_code(cases)
        if code == 0:
            return result
        total = result["counts"]
        if code == 1:
            raise CliError("DX_TEST_FAILED", f"{total['failures']} of 2 cases failed; see {path}.", exit_code=1,
                           result=result)
        raise CliError("DX_TEST_INCOMPLETE", f"{total['errors']} errors and {total['skipped']} skipped of 2 cases; see "
                       f"{path}.", result=result)


HANDLERS = {"doctor": cmd_doctor, "ide-init": cmd_ide_init, "retarget": cmd_retarget, "prepare": cmd_prepare, "run": cmd_run, "debug": cmd_debug,
            "status": cmd_status, "stop": cmd_stop, "studio": cmd_studio, "test": cmd_test,
            "maintenance": cmd_maintenance}


# -- output --------------------------------------------------------------------------------------------

def envelope(command: str, exit_code: int, result, error: CliError | None) -> dict:
    return {"schemaVersion": OUTPUT_SCHEMA, "command": command, "ok": error is None, "exitCode": exit_code,
            "result": result,
            "error": None if error is None else {
                "code": error.code, "message": error.message[:2000], "httpStatus": error.http_status,
                "serverCode": error.server_code, "details": json.loads(json.dumps(error.details, default=str))}}


def human(command: str, result, error: CliError | None, diag: Diagnostics) -> None:
    lines = []
    if isinstance(result, dict) and result.get("schemaVersion") == "xverse.dx-session/1.0":
        lines.append(f"run {result['runId']} ({result['sessionKind']}): state {result['state']}, readiness "
                     f"{result['readiness']['status']}, cleanup {result['cleanup']}, stopReason "
                     f"{result['stopReason']}")
        if result["debug"]["attach"]:
            socket_path = result["debug"]["attach"]["socketPath"]
            lines.append(f"gdb socket: {socket_path}")
            # DX-T009 r4 (E-32): the GDB command a developer runs sets remotetimeout before it connects
            lines.append(f'gdb: arm-none-eabi-gdb -nx -iex "set remotetimeout {ide.GDB_REMOTE_TIMEOUT_SECONDS}" '
                         f'-ex "target extended-remote {socket_path}" <elf>')
        words = result["observation"]["words"]
        if words:
            lines.append("observation ({}): verdictWord 0x{:08x} irqCount {} result 0x{:08x} stage {}".format(
                result["observation"]["phase"], words["verdictWord"], words["irqCount"], words["mailboxResult"],
                words["stage"]))
        if result["reasonCodes"]:
            lines.append("reasonCodes: " + ", ".join(result["reasonCodes"]))
    elif command == "doctor" and isinstance(result, dict):
        lines += [f"{check['status']:4} {check['id']}: {check['detail']}" for check in result["checks"]]
    elif command == "prepare" and isinstance(result, dict):
        lines.append(f"admitted {result['admission']['admissionId']} ({result['admission']['firmwareSha256']}); "
                     f"project {result['projectId']} revision {result['revision']}")
    elif command == "ide-init" and isinstance(result, dict):
        lines.append(f"workspace {result['workspaceKey']} -> project {result['projectId']}; written: "
                     f"{', '.join(result['written'])}; applied {str(result['applied']).lower()}, tasksMerged "
                     f"{str(result['tasksMerged']).lower()}")
    elif command == "retarget" and isinstance(result, dict):
        lines.append(f"project {result['projectId']} (created {str(result['projectCreated']).lower()}, HDK "
                     f"retargeted {str(result['hdkRetargeted']).lower()}, revision {result['revision']}); socket "
                     f"{result['socketPath']}; " + ("written" if result["written"] else "planned (use --write)"))
        lines += [f"{item['action']}: {item['path']}" for item in result["files"]]
    elif command == "studio" and isinstance(result, dict):
        lines.append(result["url"])
    elif command == "test" and isinstance(result, dict):
        total = result["counts"]
        lines.append(f"{result['suite']}: tests {total['tests']}, failures {total['failures']}, errors "
                     f"{total['errors']}, skipped {total['skipped']}; JUnit {result['junitPath']}")
        lines += [f"{case['caseId']}: {case['outcome']}" + (f" ({case['reason']})" if case["reason"] else "")
                  + (f" run {case['runId']}" if case["runId"] else "") for case in result["cases"]]
    elif command == "maintenance" and isinstance(result, dict):
        lines.append(f"plan {result['planId']} {result['status']}: {len(result['removals'])} admissions, "
                     f"{len(result['inboxRemovals'])} inbox files, {len(result['protected'])} protected")
        lines += [f"{item['status']}: {item['target']}" + (f" ({item['reason']})" if item["reason"] else "")
                  for item in result["outcomes"]]
    for line in lines:
        print(line)
    if error is not None:
        diag(f"xverse-dx: {error.code}: {error.message}")


# Successor DX-T007 r2 (review X7R2-01): SIGHUP (a closed terminal) cancels like SIGINT/SIGTERM.
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


_DEFERRAL = {"depth": 0, "pending": None}


@contextlib.contextmanager
def deferred_stop_signals():
    """Defer SIGINT/SIGTERM/SIGHUP across a critical section of workspace writes (reviews X7R2-01, X7R3-02). Nothing
    is blocked at the kernel level: the CLI's handler (installed by `main`) records a signal received while a section
    is open (Python runs signal handlers in the main thread), and the recorded `Cancelled` is re-delivered when the
    outermost section ends - after a successful section and also after a failed one (the section's exception becomes
    its context). Outside `main` (no handler installed) nothing is deferred."""
    _DEFERRAL["depth"] += 1
    try:
        yield
    finally:
        _DEFERRAL["depth"] -= 1
        if _DEFERRAL["depth"] == 0 and _DEFERRAL["pending"] is not None:
            pending, _DEFERRAL["pending"] = _DEFERRAL["pending"], None
            raise pending


def _ignore_stop_signals() -> None:
    """Once the outcome is decided, a further SIGINT/SIGTERM must not cut the single JSON object (X5-04)."""
    for sig in STOP_SIGNALS:
        with contextlib.suppress(Exception):
            signal.signal(sig, signal.SIG_IGN)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    json_mode = "--json" in argv
    diag = Diagnostics()
    holder = {"ctx": None, "command": "usage"}

    def interrupted(_signum, _frame):
        ctx = holder["ctx"]
        cancelled = Cancelled(ctx.run_id if ctx is not None else None)
        if _DEFERRAL["depth"]:
            if _DEFERRAL["pending"] is None:  # inside a write section: re-delivered at its end (review X7R2-01)
                _DEFERRAL["pending"] = cancelled
            return
        _DEFERRAL["pending"] = None  # a signal between a section's end and its re-delivery: deliver once (X7R3-02)
        raise cancelled

    def emit(result, error) -> int:
        _ignore_stop_signals()
        exit_code = 0 if error is None else error.exit_code
        if error is not None and error.code == "DX_CANCELLED" and holder["ctx"] is not None:
            error.details.setdefault("runId", holder["ctx"].run_id)
        if json_mode:
            print(json.dumps(envelope(holder["command"], exit_code, result, error), sort_keys=True,
                             ensure_ascii=False))
        else:
            human(holder["command"], result, error, diag)
        sys.stdout.flush()
        return exit_code

    _DEFERRAL.update(depth=0, pending=None)  # each invocation starts without a recorded signal (review X7R3-02)
    previous = {sig: signal.signal(sig, interrupted) for sig in STOP_SIGNALS}
    try:
        try:
            result, error = None, None
            try:
                args = build_parser().parse_args(argv)
                holder["command"] = args.command
                if args.command in LATER:
                    raise CliError("DX_USAGE", f"`xverse-dx {args.command}` is not available in this build (it is "
                                   f"added by {LATER[args.command]}).")
                ctx = Context(args, diag)
                holder["ctx"] = ctx
                result = HANDLERS[args.command](ctx)
            except UsageError as usage:
                error = CliError("DX_USAGE", f"{PROG}: error: {usage}")
            except CliError as failure:
                error, result = failure, failure.result
            except Cancelled as cancelled:
                error = cancelled
            except KeyboardInterrupt:
                error = Cancelled(holder["ctx"].run_id if holder["ctx"] is not None else None)
            except Exception as unexpected:
                error = CliError("DX_INTERNAL_ERROR", f"Unexpected {type(unexpected).__name__}; please report it.",
                                 details={"type": type(unexpected).__name__})
            return emit(result, error)
        except Cancelled as late:  # a signal between the outcome and the output: still one JSON object
            return emit(None, late)
    finally:
        ctx = holder["ctx"]
        if ctx is not None and ctx._client is not None:
            ctx._client.close()
        for sig, handler in previous.items():
            with contextlib.suppress(Exception):
                signal.signal(sig, handler)


if __name__ == "__main__":
    sys.exit(main())
