"""SYNTHETIC probe: a wrong oracle makes attempt 1 fail a product assertion; A-008 must fail at once, recorded."""
import sys
def pytest_collection_modifyitems(items):
    for item in items:
        module = sys.modules.get(item.module.__name__)
        if hasattr(module, "ORACLE"):
            module.ORACLE = {key: "SYNTHETIC-WRONG" for key in module.ORACLE}
