"""Inject a slow write into the actual pinned child script used by the fixture."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path

import pytest

TEST = "test_unknown_cleanup_cannot_be_retired"
PREFIX = r'''
from pathlib import Path
import time

def write_prefix_then_finish(path, message, *args, **kwargs):
    with path.open("w", encoding="utf-8") as stream:
        stream.write(message[:1])
        stream.flush()
        time.sleep(0.35)
        stream.write(message[1:])
    Path("wrote-readiness-witness").touch()
    return len(message)

Path.write_text = write_prefix_then_finish
'''


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item):
    if item.name != TEST:
        yield
        return
    from test_runtime import OwnedProvider

    original = OwnedProvider.__init__

    def delayed(self, *args, **kwargs):
        original(self, *args, **kwargs)
        pin = next(pin for pin in self.installation.files if pin.path.name == "owned_fixture.py")
        script = pin.path
        script.write_text(PREFIX + script.read_text(), encoding="utf-8")
        new_pin = replace(pin, digest="sha256:" + hashlib.sha256(script.read_bytes()).hexdigest())
        self.installation = replace(self.installation, files=tuple(
            new_pin if value == pin else value for value in self.installation.files
        ))

    OwnedProvider.__init__ = delayed
    try:
        yield
    finally:
        OwnedProvider.__init__ = original


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    response = yield
    if item.name != TEST or call.when != "call":
        return
    result = response.get_result()
    provider = item._request.getfixturevalue("runtime")[-1]
    row = {
        "outcome": result.outcome,
        "readinessNameExists": provider.output.exists(),
        "childFinishedWriting": (provider.root / "wrote-readiness-witness").exists(),
        "dispatchAndCleanup": provider.calls,
    }
    Path(os.environ["DX_SLOW_PUBLISH_WITNESS"]).write_text(json.dumps(row, indent=2) + "\n")
