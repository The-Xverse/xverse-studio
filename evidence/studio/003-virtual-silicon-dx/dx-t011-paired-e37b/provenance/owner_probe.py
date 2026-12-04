"""Bounded observation of the owned child fixture on the exact Studio predecessor."""
import inspect
import json
import os
from pathlib import Path

import psutil

from xverse_studio.storage.core import digest


_original_create_time = psutil.Process.create_time
_original_cmdline = psutil.Process.cmdline
_log = Path(os.environ["DX_OWNER_PROBE_LOG"])


def _active_call():
    frame = inspect.currentframe().f_back.f_back
    while frame is not None:
        if "/providers/autoverse/" in frame.f_code.co_filename:
            if frame.f_code.co_name in {"launch", "_process", "cleanup_resources"}:
                record = frame.f_locals.get("record") or {}
                return frame.f_code.co_name, record
        frame = frame.f_back
    return None, {}


def _record(kind, value, error):
    caller, record = _active_call()
    if caller is None:
        return
    row = {"caller": caller, "field": kind}
    if error is not None:
        row["error"] = type(error).__name__
    elif kind == "birth" and record.get("createTime") is not None:
        row["observedDeltaSeconds"] = value - record["createTime"]
    elif kind == "argv" and record.get("argvDigest") is not None:
        row["identityMatches"] = digest(value) == record["argvDigest"]
    if len(row) > 2:
        with _log.open("a") as sink:
            sink.write(json.dumps(row) + "\n")


def _create_time(self):
    try:
        value = _original_create_time(self)
    except psutil.Error as error:
        _record("birth", None, error)
        raise
    _record("birth", value, None)
    return value


def _cmdline(self):
    try:
        value = _original_cmdline(self)
    except psutil.Error as error:
        _record("argv", None, error)
        raise
    _record("argv", value, None)
    return value


def pytest_configure(config):
    psutil.Process.create_time = _create_time
    psutil.Process.cmdline = _cmdline
