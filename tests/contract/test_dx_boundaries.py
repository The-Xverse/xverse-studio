"""DX-T004 BD-01..BD-04: the formal inventory, platform pin and import boundaries (design.md 2.3)."""

from __future__ import annotations

import ast
import importlib.util
import json
from importlib.metadata import distribution
from pathlib import Path
import re
import subprocess

from xverse_studio.providers.renode_verilator import installation

REPO = Path(__file__).resolve().parents[2]
SDX = REPO / "services/studio-api/src/xverse_studio_dx"
FORMAL_BASELINE = REPO / "evidence/studio/003-virtual-silicon-dx/dx-t011-e38-public-formal-identity.json"
FORBIDDEN_IMPORTS = {f"xverse_studio.providers.renode_verilator.{name}" for name in
                     ("owner", "adapter", "preparation", "enrollment")}


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, timeout=60)


def modules():
    return sorted(SDX.rglob("*.py"))


def test_bd01_formal_inventory_unchanged_and_sdk_pin_equals_the_base():
    studio_base = json.loads(FORMAL_BASELINE.read_bytes())["studioCommit"]
    assert git("merge-base", "--is-ancestor", studio_base, "HEAD").returncode == 0
    result = git("diff", "--quiet", studio_base, "--", "services/studio-api/src/xverse_studio")
    assert result.returncode == 0, "xverse_studio differs from the Studio base"
    untracked = git("status", "--porcelain", "--untracked-files=all", "--", "services/studio-api/src/xverse_studio")
    assert [line for line in untracked.stdout.splitlines() if "__pycache__" not in line] == []
    source = git("show", f"{studio_base}:services/studio-api/src/xverse_studio/xdl/__init__.py").stdout
    [revision] = re.findall(r'^PLATFORM_REVISION\s*=\s*"([0-9a-f]{40})"', source, re.M)
    direct = json.loads(distribution("xverse-xdl").read_text("direct_url.json"))
    assert direct["vcs_info"]["commit_id"] == revision


def test_bd02_no_formal_owner_adapter_preparation_enrollment_import_and_no_formal_writes():
    for path in modules():
        tree = ast.parse(path.read_text(), str(path))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module] + [f"{node.module}.{alias.name}" for alias in node.names]
            assert not FORBIDDEN_IMPORTS & set(names), (path, names)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "__import__":
                raise AssertionError(f"dynamic import in {path}")
            # No path into the formal package is constructed (writes under SP/ are impossible without one).
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert "src/xverse_studio/" not in node.value, path
            if isinstance(node, ast.Attribute) and node.attr == "__file__":
                assert isinstance(node.value, ast.Name) is False or node.value.id != "xverse_studio", path


def test_bd03_formal_implementation_inventory_contains_no_dx_path():
    files = installation.implementation_files()
    assert files and not any(item["path"].startswith("studio-dx/") or "xverse_studio_dx" in item["path"]
                             for item in files)
    assert {item["path"].split("/", 1)[0] for item in files} == {"studio", "platform-xverse", "platform-xdl"}


def test_bd04_studio_architecture_checker_reports_nothing_for_dx_modules():
    spec = importlib.util.spec_from_file_location("studio_check_architecture", REPO / "scripts/check_architecture.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    paths = modules()
    assert len(paths) >= 13
    for path in paths:
        assert checker.inspect_source(path.read_text(), str(path.relative_to(REPO))) == [], path
