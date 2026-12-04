"""SYNTHETIC probe: make every attempt miss the sampling-gap bound to exercise A-008's retry-then-fail path."""
import sys
def pytest_collection_modifyitems(items):
    for item in items:
        module = sys.modules.get(item.module.__name__)
        if hasattr(module, "SAMPLE_SECONDS"):
            module.SAMPLE_SECONDS = 1e-9
