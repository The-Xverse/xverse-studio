"""Non-counted Maestro recovery fixture observations and one pre-launch fault."""
from functools import wraps
import json
import os
from pathlib import Path
import threading
import time

import pytest

TARGETS = {
    "test_actual_released_predecessor_retirement_preserves_source_and_allows_distinct_new_run",
    "test_unknown_cleanup_cannot_be_retired",
    "test_unknown_cleanup_does_not_claim_stopped_and_can_never_signal_by_pid",
}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    if item.name not in TARGETS:
        yield
        return

    from xverse.argus import EvidenceStore
    from xverse.maestro.execution import PublicExecutionService

    origin = time.monotonic()
    guard = threading.Lock()
    observations = []
    fault = os.environ.get("DX_MPX_RECOVERY_FAULT")
    provider = item.funcargs["runtime"][-1]
    pending_read = fault == "empty-readiness"

    def record(stage, **facts):
        with guard:
            observations.append({
                "elapsedSeconds": round(time.monotonic() - origin, 6), "stage": stage, **facts,
            })

    def retain_outcome(stage, function):
        @wraps(function)
        def wrapper(*args, **kwargs):
            record(stage + ".begin")
            result = function(*args, **kwargs)
            keys = ("state", "cleanup", "failureCode", "evidenceWriter")
            record(stage + ".end", **{key: result.get(key) for key in keys})
            return result
        return wrapper

    original_record = PublicExecutionService._record

    @wraps(original_record)
    def capture_event(self, run, **kwargs):
        phase = kwargs.get("phase")
        record("lifecycle", kind=kwargs["kind"], phase=phase.phase_id if phase else None,
               outcome=kwargs.get("outcome"), observationFailureCode=(kwargs.get("observation") or {}).get("failureCode"))
        return original_record(self, run, **kwargs)

    def prevent_writer(*_args, **_kwargs):
        record("injected-writer-open-failure")
        raise OSError("controlled diagnostic before child launch")

    read_bytes = Path.read_bytes

    @wraps(read_bytes)
    def read_readiness(path):
        nonlocal pending_read
        if path == provider.output:
            if pending_read:
                pending_read = False
                record("injected-empty-readiness")
                return b""
            observed = read_bytes(path)
            record("readiness-read", bytes=len(observed))
            return observed
        return read_bytes(path)

    patch = item._request.getfixturevalue("monkeypatch")
    patch.setattr(PublicExecutionService, "start", retain_outcome("start", PublicExecutionService.start))
    patch.setattr(PublicExecutionService, "stop", retain_outcome("stop", PublicExecutionService.stop))
    patch.setattr(PublicExecutionService, "_record", capture_event)
    patch.setattr(Path, "read_bytes", read_readiness)
    if fault == "before-launch":
        patch.setattr(EvidenceStore, "open_run", prevent_writer)
    item._mpx_recovery_timing = observations
    yield


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item):
    yield
    events = getattr(item, "_mpx_recovery_timing", None)
    if events is not None:
        row = {"test": item.name, "observations": events}
        with Path(os.environ["DX_MPX_RECOVERY_TIMING"]).open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, sort_keys=True) + "\n")
