"""Non-counted CL-13 timings and a controlled replacement dispatch delay."""
from functools import wraps
import json
import os
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit

import pytest

TARGET = "test_cl13_pending_run_ended_by_attach_timeout_is_terminal_then_fresh"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    if item.name != TARGET:
        yield
        return

    from xverse_studio.runs import service
    from xverse_studio.storage.core import Store

    workspace = item.funcargs["ws"]
    origin = time.monotonic()
    delay = float(os.environ.get("DX_CL13_DISPATCH_DELAY", "0"))
    guard = threading.Lock()
    events = []
    owner_writes = 0

    def record(stage, **facts):
        with guard:
            events.append({"elapsedSeconds": round(time.monotonic() - origin, 6), "stage": stage, **facts})

    def timed(stage, function, enabled=lambda *_a, **_kw: True):
        @wraps(function)
        def wrapper(*args, **kwargs):
            if not enabled(*args, **kwargs):
                return function(*args, **kwargs)
            record(stage + ".begin")
            try:
                return function(*args, **kwargs)
            finally:
                record(stage + ".end")
        return wrapper

    original_atomic = service.atomic

    def atomic(path, data):
        nonlocal owner_writes
        leaf = Path(path).name
        if leaf not in ("owner.key", "request.json"):
            return original_atomic(path, data)
        record("atomic." + leaf + ".begin")
        try:
            if leaf == "owner.key":
                owner_writes += 1
                if owner_writes == 2 and delay:
                    record("injected-delay.begin", seconds=delay)
                    time.sleep(delay)
                    record("injected-delay.end")
            return original_atomic(path, data)
        finally:
            record("atomic." + leaf + ".end")

    original_cli = item.module.cli

    @wraps(original_cli)
    def cli(*args, **kwargs):
        record("cli.begin")
        result = original_cli(*args, **kwargs)
        error = result.error if isinstance(result.value, dict) else None
        details = (error or {}).get("details") or {}
        record(
            "cli.end",
            exitCode=result.code,
            code=(error or {}).get("code"),
            httpStatus=(error or {}).get("httpStatus"),
            pending=workspace.pending() is not None,
            hasHandle=workspace.session() is not None,
            startRoute=details.get("method") == "POST"
            and urlsplit(str(details.get("path", ""))).path == "/api/v1/runs",
            timedOut="TimeoutError" in (error or {}).get("message", ""),
        )
        if delay and len([entry for entry in events if entry["stage"] == "cli.end"]) == 2:
            if result.code == 4 and (error or {}).get("code") == "DX_STUDIO_UNREACHABLE" and workspace.pending():
                # This third CLI invocation is a diagnostic only. The original
                # test still sees the second result and still requires exit 0.
                replacement_snapshot = workspace.pending()["snapshotId"]
                studio = item.funcargs["studio"]
                wait = float(os.environ.get("DX_CL13_RECOVERY_WAIT", "0"))
                if wait:
                    time.sleep(wait)
                record("controlled-recovery.begin", waitSeconds=wait)
                recovered = original_cli(*args, **kwargs)
                runs = studio.runs(workspace.project["projectId"])
                safe_projections = []
                for run in runs:
                    projection = studio.projection(run["runId"])
                    safe_projections.append({
                        "isReplacement": run["snapshotId"] == replacement_snapshot,
                        "state": projection.get("state"), "cleanup": projection.get("cleanup"),
                        "stopReason": projection.get("stopReason"), "reasonCodes": projection.get("reasonCodes"),
                    })
                recovered_error = recovered.error or {}
                recovery_details = recovered_error.get("details") or {}
                adopted = (recovered.result or {}).get("runId") if recovered.code == 0 else None
                record("controlled-recovery.end", exitCode=recovered.code, totalRuns=len(runs),
                       code=recovered_error.get("code"), serverCode=recovery_details.get("serverCode"),
                       httpStatus=recovered_error.get("httpStatus"), safeProjections=safe_projections,
                       adoptedReplacement=len(runs) == 2 and any(
                           run["runId"] == adopted and run["snapshotId"] == replacement_snapshot for run in runs
                       ),
                       pending=workspace.pending() is not None, hasHandle=workspace.session() is not None)
                if recovered.code == 0:
                    item.module.stop_session(studio, workspace)
        return result

    # Store.commit can end after the CLI deadline. Leave wrappers installed
    # until fixture teardown drains that request.
    undo = item._request.getfixturevalue("monkeypatch")
    undo.setattr(item.module, "cli", cli)
    undo.setattr(service, "atomic", atomic)
    undo.setattr(service.Runs, "start", timed("runs.start", service.Runs.start))
    undo.setattr(service.Runs, "_dispatch", timed("runs.dispatch", service.Runs._dispatch))
    undo.setattr(
        Store, "idempotent",
        timed("store.idempotent", Store.idempotent, lambda _s, _p, route, *_a, **_kw: route == "POST /runs"),
    )
    item._cl13_timing = events
    yield


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item):
    yield
    events = getattr(item, "_cl13_timing", None)
    if events is not None:
        Path(os.environ["DX_CL13_TIMING"]).write_text(json.dumps(events, indent=2) + "\n", encoding="utf-8")
