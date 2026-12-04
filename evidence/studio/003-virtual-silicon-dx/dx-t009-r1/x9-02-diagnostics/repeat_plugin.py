"""pytest plugin (diagnostics only, review X9-02): interleaves N copies of one test (DX_REPEAT_NODE, DX_REPEAT_COUNT)
among the collected tests of the session, so the case runs repeatedly in the full-module context."""
import os
import pytest


def pytest_collection_modifyitems(session, config, items):
    target, count = os.environ.get("DX_REPEAT_NODE"), int(os.environ.get("DX_REPEAT_COUNT", "0"))
    if not target or count <= 0:
        return
    [original] = [item for item in items if item.nodeid == target]
    copies = [pytest.Function.from_parent(original.parent, name=f"{original.name}[repeat-{index:03d}]",
                                          callobj=original.obj, originalname=original.originalname)
              for index in range(count)]
    result, per = [], max(1, -(-count // max(1, len(items))))
    for item in items:
        result.append(item)
        for _ in range(per):
            if copies:
                result.append(copies.pop(0))
    result.extend(copies)
    items[:] = result
