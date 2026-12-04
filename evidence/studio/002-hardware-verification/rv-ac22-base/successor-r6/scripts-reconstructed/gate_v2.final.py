"""Fixed E1 process check for the gate wrappers (orchestrator isolation alert, 2026-11-29).

"Ours" is now ANY process outside the runner's own process tree whose working directory or arguments lie under
`<build root>/worktrees/` or whose executable lies under `<build root>/toolchains/` (Renode, Node, the ms-playwright
Chromium children, Verilator, ...). Only plain shell/coreutils helpers are ignored. Every sample records the counts by
executable name and worktree; any such process during a run makes it INVALID under E1 (retained, labelled, repeated).
Importing this module patches `run_r1.classify_all` and `gate_run.dx_node_processes` in place.
"""
import os
import sys
from pathlib import Path

ROOT = os.environ["VSDX_ROOT"]
WT = os.path.join(ROOT, "worktrees") + "/"
TOOLS = os.path.join(ROOT, "toolchains") + "/"
# Worktrees that belong to the run itself (its own processes may be re-parented out of the runner's tree, e.g.
# test backends); E1 concerns processes of worktrees OTHER than the run's own. Set GATE_OWN_WORKTREES="a,b".
OWN = {w for w in os.environ.get("GATE_OWN_WORKTREES", "").split(",") if w}
HELPERS = {"bash", "sh", "dash", "zsh", "sleep", "timeout", "tail", "grep", "sed", "awk", "cut", "sort", "uniq", "wc",
           "head", "cat", "ls", "ps", "pgrep", "date", "tee", "find", "watch", "less"}

sys.path.insert(0, str(Path(ROOT) / "scratch" / "stv-t010-r1"))
sys.path.insert(0, str(Path(ROOT) / "scratch" / "stv-t010-sr"))
import run_r1 as r1  # noqa: E402
import gate_run as g  # noqa: E402


def _worktree(path):
    rest = path[len(WT):]
    return rest.split("/", 1)[0]


def classify_all():
    mine = r1.ra.own_tree()
    out = {"ours": {}, "external": {}}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit() or int(proc.name) in mine:
            continue
        try:
            argv = [a.decode(errors="replace") for a in (proc / "cmdline").read_bytes().split(b"\0") if a]
            cwd = os.readlink(proc / "cwd")
        except OSError:
            continue
        if not argv:
            continue
        base = os.path.basename(argv[0].split(" ")[0])[:40]  # Chromium rewrites argv[0] with its flags
        if base in HELPERS:
            continue
        where = None
        if cwd.startswith(WT):
            where = _worktree(cwd)
        else:
            hit = next((a for a in argv if WT in a), None)
            if hit is not None:
                where = _worktree(hit[hit.index(WT):])
            elif argv[0].startswith(TOOLS) or argv[0].startswith(ROOT):
                where = "toolchain"
        if where is not None and where in OWN:
            continue
        if where is not None:
            key = f"{base}@{where}"
            out["ours"][key] = out["ours"].get(key, 0) + 1
        else:
            kind = r1.ra.classify(argv)
            if kind:
                out["external"][kind] = out["external"].get(kind, 0) + 1
    return out


r1.classify_all = classify_all
g.r1.classify_all = classify_all
g.dx_node_processes = lambda: 0   # covered by classify_all (all studio-dx processes count as ours)
