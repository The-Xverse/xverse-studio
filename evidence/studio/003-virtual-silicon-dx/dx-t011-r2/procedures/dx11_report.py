"""Record bounded diagnostic fields for the two unexpected DX-T011 r1 outcomes."""
import json
import os
from pathlib import Path
import urllib.parse

import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    result = yield
    report = result.get_result()
    if not report.failed or not call.excinfo or item.name not in {
        "test_r1_x5_02_impostor_on_the_port_receives_no_credential_and_runs_nothing",
        "test_pa08_step_with_an_enabled_pending_irq",
    }:
        return
    row = {"node": item.nodeid, "phase": report.when}
    trace = call.excinfo.value.__traceback__
    while trace is not None:
        frame = trace.tb_frame
        locals_ = frame.f_locals
        name = frame.f_code.co_name
        if name == "__init__" and frame.f_code.co_filename.endswith("test_dx_pause_native.py"):
            value = locals_.get("value")
            if isinstance(value, dict):
                row.update(state=value.get("state"), stopReason=value.get("stopReason"),
                           cleanup=value.get("cleanup"), reasonCodes=value.get("reasonCodes"),
                           readiness=value.get("readiness", {}).get("status"))
        if name == "test_r1_x5_02_impostor_on_the_port_receives_no_credential_and_runs_nothing":
            listener = locals_.get("impostor")
            if listener is not None:
                rows = []
                for headers in listener.requests:
                    path = urllib.parse.urlsplit(headers.get(":path", "")).path
                    path_kind = "identity" if path == "/dx/identity" else "root" if path == "/" else "other"
                    rows.append({"kind": path_kind, "cookie": "cookie" in headers,
                                 "csrf": "x-csrf-token" in headers})
                row["observedRequests"] = rows
        trace = trace.tb_next
    path = Path(os.environ["DX11_DIAGNOSTICS"])
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(row, sort_keys=True) + "\n")
