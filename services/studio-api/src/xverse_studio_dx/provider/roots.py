"""Per-launch dev runtime roots (contracts/runtime-roots.md section 2; D-DX19).

DX-T004 creates and locks the root of this launch at enrollment. Inventory and the offline prune mode
are added by DX-T006.
"""

from __future__ import annotations

from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import time

from xverse_studio.providers.renode_verilator.installation import InstallationError

PROVIDER_ID = "renode.verilator.dev"
ROOT_SCHEMA = "xverse.rtl-dev-runtime-root/1.0"
NAME = re.compile(r"^l-\d{8}T\d{6}Z-[0-9a-f]{8}$")


@dataclass(frozen=True)
class RuntimeRoot:
    name: str
    path: Path
    lock_fd: int
    created_at: float

    @property
    def service_root(self) -> Path:
        return self.path / "service"

    @property
    def staging_root(self) -> Path:
        return self.path / "staging"

    @property
    def ledger_path(self) -> Path:
        return self.path / "owner-claims.json"


class RootNameCollision(Exception):
    """The per-launch root name exists already (clock collision); regenerate the launcher id."""


def runtime_parent(data_root: Path) -> Path:
    return Path(data_root) / "platform-runtime" / PROVIDER_ID


def root_name(launcher_instance_id: str, now: float) -> str:
    return "l-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now)) + "-" + launcher_instance_id[:8]


def _private_directory(path: Path, *, private=True) -> None:
    path.mkdir(mode=0o700, exist_ok=True)
    info = os.stat(path, follow_symlinks=False)
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or (private and stat.S_IMODE(info.st_mode) & 0o077)):
        raise InstallationError("RTL_DEV_RUNTIME_ROOT_UNAVAILABLE", "RUNTIME_PARENT_UNSAFE")


def _write_exclusive(path: Path, data: bytes, mode: int) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, mode)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(descriptor, view):]
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def create_runtime_root(data_root: Path, launcher_instance_id: str, identity: dict, *, now=None) -> RuntimeRoot:
    """Create `<data-root>/platform-runtime/renode.verilator.dev/<name>/` exclusively and lock it.

    `identity` = {installationDigest, implementationDigest, hdkManifestDigest}. Raises
    RootNameCollision when the name exists, InstallationError(RTL_DEV_RUNTIME_ROOT_UNAVAILABLE) otherwise.
    """
    created = time.time() if now is None else now
    name = root_name(launcher_instance_id, created)
    try:
        parent = runtime_parent(data_root)
        _private_directory(parent.parent, private=False)
        _private_directory(parent)
        path = parent / name
        try:
            os.mkdir(path, 0o700)
        except FileExistsError:
            raise RootNameCollision(name) from None
        record = {"schemaVersion": ROOT_SCHEMA, "name": name, "launcherInstanceId": launcher_instance_id,
                  "createdAt": created, **{key: identity[key] for key in
                                           ("installationDigest", "implementationDigest", "hdkManifestDigest")}}
        _write_exclusive(path / "root.json", json.dumps(record, sort_keys=True, separators=(",", ":")).encode(), 0o600)
        lock_fd = os.open(path / "owner.lock", os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                          0o600)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(lock_fd)
            raise
        for child in ("service", "staging"):
            os.mkdir(path / child, 0o700)
        return RuntimeRoot(name, path, lock_fd, created)
    except (RootNameCollision, InstallationError):
        raise
    except OSError:
        raise InstallationError("RTL_DEV_RUNTIME_ROOT_UNAVAILABLE", "RUNTIME_ROOT_CREATE_FAILED") from None


def list_roots(data_root: Path) -> list[str]:
    try:
        return sorted(name for name in os.listdir(runtime_parent(data_root)) if NAME.fullmatch(name))
    except OSError:
        return []


# -- DX-T006: offline inventory, pruning and dead-run settlement (runtime-roots.md sections 5 and 7) ---

ROOT_FIELDS = ("schemaVersion", "name", "launcherInstanceId", "createdAt", "installationDigest",
               "implementationDigest", "hdkManifestDigest")
LEDGER_SCHEMA = "xverse.rtl-dev-owner-claims/1.0"
PRUNED_SCHEMA = "xverse.dx-pruned-roots/1.0"
PRUNED_LIMIT = 4096
ACTIVE_STATES = ("requested", "preparing", "ready", "running", "paused", "stopping", "reconciling", "unknown")
PRUNING = re.compile(r"^(l-\d{8}T\d{6}Z-[0-9a-f]{8})\.pruning-[0-9a-f]{16}$")


@dataclass(frozen=True)
class RootEntry:
    name: str
    path: Path
    root_class: str
    created_at: float | None
    claims: int
    launcher_instance_id: str | None


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def _fingerprint(value) -> str:
    import hashlib

    return "sha256:" + hashlib.sha256(_canonical(value)).hexdigest()


def _strict(path: Path, limit: int):
    """Bounded no-follow read; JSON without duplicate keys or NaN/Infinity (createdAt is a float)."""
    from xverse_studio.providers.renode_verilator.installation import read_file

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    def constant(_text):
        raise ValueError("constant")

    data, _size, _value = read_file(path, limit, "ROOT_RECORD")
    return json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)


def store_records(data_root: Path, kind: str) -> list[dict]:
    """Read-only committed records (seam CN-04); a missing database is an empty store; errors raise."""
    import sqlite3
    from contextlib import closing

    path = Path(data_root) / "studio.sqlite"
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        rows = db.execute("SELECT body FROM records WHERE kind=?", (kind,)).fetchall()
    return [json.loads(row[0]) for row in rows]


def _lock_free(path: Path) -> bool:
    try:
        descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False
    finally:
        os.close(descriptor)


def _describe(path: Path):
    """(root.json, ledger entries) or None when unreadable."""
    try:
        info = os.stat(path, follow_symlinks=False)
        if not stat.S_ISDIR(info.st_mode):
            return None
        record = _strict(path / "root.json", 4096)
        if (type(record) is not dict or set(record) != set(ROOT_FIELDS) or record["schemaVersion"] != ROOT_SCHEMA
                or record["name"] != path.name or not isinstance(record["createdAt"], (int, float))):
            return None
        ledger_path = path / "owner-claims.json"
        entries = []
        if os.path.lexists(ledger_path):
            ledger = _strict(ledger_path, 64 * 1024)
            if (type(ledger) is not dict or ledger.get("schemaVersion") != LEDGER_SCHEMA
                    or ledger.get("providerId") != PROVIDER_ID or type(ledger.get("claims")) is not list):
                return None
            entries = ledger["claims"]
            if any(type(item) is not dict or item.get("status") not in ("attempted", "released", "unresolved")
                   for item in entries):
                return None
        return record, entries
    except Exception:
        return None


def inventory(data_root: Path, keep: int, runs: list[dict] | None = None) -> list[RootEntry]:
    """Every directory entry under the dev runtime parent with exactly one class (section 5 precedence)."""
    parent = runtime_parent(data_root)
    try:
        names = sorted(os.listdir(parent))
    except FileNotFoundError:
        return []
    runs = store_records(data_root, "run") if runs is None else runs
    active_roots = {run.get("dxRuntimeRootName") for run in runs
                    if run.get("providerId") == PROVIDER_ID and run.get("state") in ACTIVE_STATES}
    described = {}
    for name in names:
        if PRUNING.fullmatch(name):
            continue  # interrupted apply leftovers are handled by apply, never listed
        path = parent / name
        described[name] = None if path.is_symlink() else _describe(path)
    holding = sorted((value[0]["createdAt"], name) for name, value in described.items()
                     if value is not None and value[1])
    recent = {name for _created, name in holding[-keep:]} if keep > 0 else set()
    result = []
    for name in names:
        if PRUNING.fullmatch(name):
            continue
        path = parent / name
        value = described[name]
        if value is None:
            result.append(RootEntry(name, path, "unreadable", None, 0, None))
            continue
        record, entries = value
        if not _lock_free(path / "owner.lock"):
            root_class = "live"
        elif name in active_roots:
            root_class = "active-run"
        elif any(item["status"] in ("attempted", "unresolved") for item in entries):
            root_class = "unresolved"
        elif name in recent:
            root_class = "kept-recent"
        else:
            root_class = "removable"
        result.append(RootEntry(name, path, root_class, float(record["createdAt"]), len(entries),
                                record["launcherInstanceId"]))
    return result


def prune_plan(entries: list[RootEntry], keep: int) -> dict:
    fingerprint = _fingerprint(sorted([entry.name, entry.root_class, entry.created_at] for entry in entries))
    return {"schemaVersion": "xverse.dx-prune-plan/1.0", "status": "planned", "fingerprint": fingerprint,
            "keep": keep, "roots": [{"name": entry.name, "class": entry.root_class, "createdAt": entry.created_at,
                                     "outcome": "planned" if entry.root_class == "removable" else "kept",
                                     "errno": None} for entry in entries]}


class PrunedHistoryInvalid(Exception):
    """`dx/pruned-roots.json` exists but cannot be read strictly (review X6-09: never overwrite it)."""


def _pruned_entries(data_root: Path) -> list[dict]:
    path = Path(data_root) / "dx" / "pruned-roots.json"
    if not os.path.lexists(path):
        return []
    try:
        value = _strict(path, 1024 * 1024)
    except Exception:
        raise PrunedHistoryInvalid() from None
    entries = value.get("entries") if isinstance(value, dict) else None
    if (not isinstance(value, dict) or value.get("schemaVersion") != PRUNED_SCHEMA or set(value) != {
            "schemaVersion", "entries"} or not isinstance(entries, list)
            or not all(isinstance(entry, dict) for entry in entries)):
        raise PrunedHistoryInvalid()
    return entries


def _write_pruned(data_root: Path, entries: list[dict]) -> None:
    import secrets

    directory = Path(data_root) / "dx"
    directory.mkdir(mode=0o700, exist_ok=True)
    target = directory / "pruned-roots.json"
    temporary = directory / ("pruned-roots.json.tmp-" + secrets.token_hex(8))
    _write_exclusive(temporary, _canonical({"schemaVersion": PRUNED_SCHEMA, "entries": entries[-PRUNED_LIMIT:]}),
                     0o600)
    os.replace(temporary, target)


def prune(data_root: Path, keep: int, fingerprint: str) -> tuple[int, dict]:
    """Apply: (exit code, pruneResult). Leftover `*.pruning-*` directories are removed first."""
    import errno as errno_module
    import secrets
    import shutil

    parent = runtime_parent(data_root)
    try:
        for name in sorted(os.listdir(parent)):
            if PRUNING.fullmatch(name):
                leftover = parent / name
                if os.path.islink(leftover):
                    os.unlink(leftover)  # never followed (review X6-09)
                else:
                    shutil.rmtree(leftover)
    except FileNotFoundError:
        pass
    except OSError:
        return 4, {"code": "DX_PRUNE_FAILED", "reason": "LEFTOVER_REMOVAL_FAILED"}
    entries = inventory(data_root, keep)
    plan = prune_plan(entries, keep)
    if plan["fingerprint"] != fingerprint:
        return 3, {"code": "DX_PRUNE_PLAN_STALE"}
    try:
        pruned = _pruned_entries(data_root)
    except PrunedHistoryInvalid:
        return 4, {"code": "DX_PRUNE_FAILED", "reason": "PRUNED_HISTORY_INVALID"}
    failed = False
    roots = []
    for entry in sorted(entries, key=lambda item: item.name):
        row = {"name": entry.name, "class": entry.root_class, "createdAt": entry.created_at, "outcome": "kept",
               "errno": None}
        if entry.root_class == "removable":
            try:
                renamed = parent / (entry.name + ".pruning-" + secrets.token_hex(8))
                os.rename(entry.path, renamed)
                shutil.rmtree(renamed)  # symlinks inside are unlinked, never followed
                row["outcome"] = "removed"
                pruned.append({"name": entry.name, "prunedAt": time.time(),
                               "launcherInstanceId": entry.launcher_instance_id, "claims": entry.claims})
            except OSError as error:
                failed = True
                row.update(outcome="failed", errno=errno_module.errorcode.get(error.errno, "EIO"))
        roots.append(row)
    result = {"schemaVersion": "xverse.dx-prune-plan/1.0", "status": "applied", "fingerprint": fingerprint,
              "keep": keep, "roots": roots}
    if any(row["outcome"] == "removed" for row in roots):
        try:
            _write_pruned(data_root, pruned)
        except OSError:
            # Review X6R2-02: the removals happened; report them and the failed history write (exit 4).
            return 4, {**result, "_note": "PRUNED_HISTORY_WRITE_FAILED"}
    return (4 if failed else 0), result


# -- settlement of dead dev runs (section 7) --------------------------------------------------------

def _process_alive(pid, create_time) -> bool:
    import psutil

    if not isinstance(pid, int):
        return False
    try:
        process = psutil.Process(pid)
        return create_time is None or abs(process.create_time() - float(create_time)) < 0.01
    except (psutil.Error, ValueError, TypeError):
        return False


def _settleable(data_root: Path, run: dict) -> tuple[bool, str | None]:
    name = run.get("dxRuntimeRootName")
    if not isinstance(name, str) or NAME.fullmatch(name) is None:
        return False, "runtime-root-unknown"
    path = runtime_parent(data_root) / name
    if not path.is_dir() or path.is_symlink():
        return False, "runtime-root-missing"
    if not _lock_free(path / "owner.lock"):
        return False, "owner-alive"
    if _process_alive(run.get("pid"), run.get("createTime")):
        return False, "process-alive"
    if run.get("executionKind") != "backend-task":
        return False, "not-backend-task"
    return True, None


def settle_candidates(data_root: Path, runs: list[dict] | None = None) -> list[dict]:
    runs = store_records(data_root, "run") if runs is None else runs
    result = []
    for run in sorted(runs, key=lambda item: item.get("runId", "")):
        if run.get("providerId") != PROVIDER_ID or run.get("state") not in ACTIVE_STATES:
            continue
        settleable, reason = _settleable(data_root, run)
        result.append({"runId": run["runId"], "state": run["state"], "stateVersion": run.get("stateVersion"),
                       "settleable": settleable, "reason": reason})
    return result


def settle_plan(data_root: Path) -> dict:
    candidates = settle_candidates(data_root)
    fingerprint = _fingerprint(sorted([item["runId"], item["state"], item["stateVersion"], item["settleable"]]
                                      for item in candidates))
    return {"schemaVersion": "xverse.dx-settle-plan/1.0", "status": "planned", "fingerprint": fingerprint,
            "runs": [{"runId": item["runId"], "state": item["state"], "settleable": item["settleable"],
                      "reason": item["reason"], "outcome": "planned"} for item in candidates]}


def settle(data_root: Path, fingerprint: str) -> tuple[int, dict]:
    """Apply: each settleable dev run becomes `failed`, cleanup `unknown`, in one Studio transaction."""
    from xverse_studio.storage.core import Store

    plan = settle_plan(data_root)
    if plan["fingerprint"] != fingerprint:
        return 3, {"code": "DX_SETTLE_PLAN_STALE"}
    store = Store(Path(data_root))
    outcomes, failed = [], False
    settleable = {item["runId"]: item for item in plan["runs"] if item["settleable"]}
    try:
        with store.tx() as db:
            for item in plan["runs"]:
                row = {"runId": item["runId"], "state": item["state"], "settleable": item["settleable"],
                       "reason": item["reason"], "outcome": "skipped"}
                if item["runId"] in settleable:
                    run = store.get("run", item["runId"], db)
                    ok, reason = _settleable(data_root, run)
                    if not ok or run.get("state") != item["state"]:
                        row["reason"] = reason or "state-changed"
                        failed = True
                    else:
                        now = time.time()
                        run.update(state="failed", reason="DX_OWNER_GONE_SETTLED", dxSettledAt=now,
                                   stateVersion=int(run.get("stateVersion", 0)) + 1,
                                   observationVersion=int(run.get("observationVersion", 0)) + 1)
                        if run.get("cleanup") != "unknown":
                            run["cleanup"] = "unknown"
                        run.setdefault("endedAt", now)
                        if run.get("endedAt") is None:
                            run["endedAt"] = now
                        store.put("run", run["runId"], run, db)
                        operation_id = run.get("operationId")
                        if isinstance(operation_id, str):
                            try:
                                operation = store.get("operation", operation_id, db)
                                if operation.get("status") not in ("completed", "failed"):
                                    operation["status"] = "failed"
                                    store.put("operation", operation_id, operation, db)
                            except Exception:
                                pass
                        row["outcome"] = "settled"
                outcomes.append(row)
    except Exception:
        return 4, {"code": "DX_SETTLE_FAILED"}
    return (4 if failed else 0), {"schemaVersion": "xverse.dx-settle-plan/1.0", "status": "applied",
                                  "fingerprint": fingerprint, "runs": outcomes}
