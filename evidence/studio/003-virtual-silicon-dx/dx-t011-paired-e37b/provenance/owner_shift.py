"""Inject a one-second epoch offset for the requested child checks only."""
import inspect

from psutil import _pslinux


_boot_time = _pslinux.boot_time


def _shifted_epoch():
    time = _boot_time()
    frame = inspect.currentframe().f_back
    while frame is not None:
        if "/providers/autoverse/" in frame.f_code.co_filename:
            if frame.f_code.co_name in {"_process", "cleanup_resources"}:
                return time + 1
            if frame.f_code.co_name == "launch":
                return time
        frame = frame.f_back
    return time


def pytest_configure(config):
    _pslinux.boot_time = _shifted_epoch
