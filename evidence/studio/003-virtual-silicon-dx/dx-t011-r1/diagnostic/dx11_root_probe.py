"""Inject an anonymous localhost homepage request before the CLI fixture runs."""
from http.client import HTTPConnection

import pytest


@pytest.hookimpl(trylast=True)
def pytest_runtest_setup(item):
    if not item.name.startswith("test_r1_x5_02_impostor_on_the_port"):
        return
    original = item.module.Impostor.__init__

    def start(listener, *args, **kwargs):
        original(listener, *args, **kwargs)
        http = HTTPConnection("127.0.0.1", listener.port, timeout=5)
        try:
            http.request("GET", "/", headers={"Accept-Encoding": "gzip", "Connection": "close"})
            response = http.getresponse()
            response.read()
        finally:
            http.close()

    item.addfinalizer(lambda: setattr(item.module.Impostor, "__init__", original))
    item.module.Impostor.__init__ = start
