"""Delay the first service Start call before entry, independently of its thread."""
import time

from xverse.maestro.execution import PublicExecutionService


_start = PublicExecutionService.start
_first = True


def _delayed_start(self, *args, **kwargs):
    global _first
    if _first:
        _first = False
        time.sleep(3.2)
    return _start(self, *args, **kwargs)


def pytest_configure(config):
    PublicExecutionService.start = _delayed_start
