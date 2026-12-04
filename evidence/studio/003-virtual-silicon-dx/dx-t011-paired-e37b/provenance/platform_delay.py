"""Delay the launch thread before entry to the production runtime."""
import threading
import time

from xverse.maestro.execution import PublicExecutionService


_start = PublicExecutionService.start


def _delayed_start(self, *args, **kwargs):
    if threading.current_thread() is not threading.main_thread():
        time.sleep(3.2)
    return _start(self, *args, **kwargs)


def pytest_configure(config):
    PublicExecutionService.start = _delayed_start
