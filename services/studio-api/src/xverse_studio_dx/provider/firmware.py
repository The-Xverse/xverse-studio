"""Developer ELF rules, inbox admission, store integrity and firmware/inbox retention.

contracts/elf-admission.md sections 2-5. The backend never executes an ELF and never accepts a host
path: the CLI drops bytes into `<data-root>/dx/inbox/` and this module reads them through one no-follow
descriptor, checks the closed ELF rules R1-R14 and stores a content-addressed 0400 copy.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import threading
import time
import uuid
from contextlib import closing
import sqlite3

from xverse_studio.providers.renode_verilator.installation import InstallationError, arm_attributes, parse_elf
from xverse_studio.storage.core import Problem, canonical

from xverse_studio_dx import reference_contract as rc
from .policy import object_digest
from .preparation import DevRefusal

ADMISSION_KIND = "dxFirmwareAdmission"
TOMBSTONE_KIND = "dxFirmwareTombstone"
PLAN_KIND = "dxFirmwareRetentionPlan"
ADMISSION_ROUTE = "POST /dx/firmware-admissions"
APPLY_ROUTE = "POST /dx/firmware-retention/apply"
MAX_INBOX_FILES = 8
INBOX_GRACE_SECONDS = 600
PLAN_SECONDS = 300
MAX_ATTRIBUTES_BYTES = 64 * 1024
HEX = re.compile(r"^[0-9a-f]{64}$")
ACTIVE = {"requested", "preparing", "ready", "running", "paused", "stopping", "reconciling", "unknown"}

PT_NULL, PT_LOAD, PT_NOTE, PT_PHDR = 0, 1, 4, 6
ALLOWED_TYPES = {PT_NULL, PT_LOAD, PT_NOTE, PT_PHDR, 0x70000001, 0x6474E551}
PF_X, PF_W, PF_R = 1, 2, 4
SHT_ARM_ATTRIBUTES = 0x70000003


STORE_READ_TIMEOUT_SECONDS = 2


class StoreReadError(DevRefusal):
    """A committed-record read failed; callers fail closed (never "no records")."""

    def __init__(self):
        super().__init__("RTL_DEV_INSTALLATION_UNAVAILABLE", "STORE_READ_FAILED")


def ro_records(dbpath: Path, kind: str, identifier: str | None = None) -> list[dict]:
    """Committed records through a separate read-only connection.

    Provider callbacks run inside Studio's open write transaction (e.g. `Runs.start` readiness); a
    nested `Store.tx()` there would wait for that transaction. WAL readers never block on the writer;
    the short busy timeout bounds any stall of the caller (which may hold Studio's store lock). Any read
    or decode failure raises `StoreReadError` (review X4-03: fail closed, never an empty result).
    """
    try:
        with closing(sqlite3.connect(Path(dbpath).as_uri() + "?mode=ro", uri=True,
                                     timeout=STORE_READ_TIMEOUT_SECONDS)) as db:
            if identifier is None:
                rows = db.execute("SELECT body FROM records WHERE kind=? ORDER BY rowid DESC", (kind,)).fetchall()
            else:
                rows = db.execute("SELECT body FROM records WHERE kind=? AND id=?", (kind, identifier)).fetchall()
        return [json.loads(row[0]) for row in rows]
    except (sqlite3.Error, ValueError, TypeError, OSError):
        raise StoreReadError() from None


class ElfRejected(Exception):
    def __init__(self, rule: str):
        super().__init__(rule)
        self.rule = rule


def _reject(rule):
    raise ElfRejected(rule)


def _inside(low, high, region):
    return region[0] <= low and high <= region[1]


def _intersects(low, high, region):
    return low < region[1] and region[0] < high


def utc_now() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def check_elf(data: bytes) -> dict:
    """Rules R1-R14 (elf-admission.md section 3); returns the `elf` facts or raises ElfRejected."""
    if (len(data) < 52 or data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1 or data[6] != 1):
        _reject("R1")
    (e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize, e_phentsize, e_phnum,
     e_shentsize, e_shnum, _shstrndx) = struct.unpack_from("<HHIIIIIHHHHHH", data, 16)
    if e_type != 2 or e_machine != 40 or e_version != 1 or e_ehsize != 52:
        _reject("R2")
    if e_flags & 0xFF000000 != 0x05000000:
        _reject("R3")
    float_abi = "soft" if e_flags & 0x200 else "hard" if e_flags & 0x400 else "unspecified"
    if (e_phentsize != 32 or not 1 <= e_phnum <= 16 or e_phoff + e_phnum * 32 > len(data) or e_shnum > 256
            or (e_shnum > 0 and (e_shentsize != 40 or e_shoff + e_shnum * 40 > len(data)))):
        _reject("R4")
    segments = [struct.unpack_from("<IIIIIIII", data, e_phoff + index * 32) for index in range(e_phnum)]
    if any(segment[0] not in ALLOWED_TYPES for segment in segments):
        _reject("R5")
    loads = []
    for p_type, offset, vaddr, paddr, filesz, memsz, flags, _align in segments:
        if p_type != PT_LOAD:
            continue
        if offset + filesz > len(data) or filesz > memsz or paddr + filesz > 1 << 32 or vaddr + memsz > 1 << 32:
            _reject("R6")
        loads.append({"offset": offset, "paddr": paddr, "vaddr": vaddr, "filesz": filesz, "memsz": memsz,
                      "flags": flags})
    if not any(load["filesz"] > 0 for load in loads):
        _reject("R6")
    physical = [(load["paddr"], load["paddr"] + load["filesz"], load) for load in loads if load["filesz"] > 0]
    virtual = [(load["vaddr"], load["vaddr"] + load["memsz"], load) for load in loads if load["memsz"] > 0]
    for low, high, _load in physical + virtual:
        if not any(_inside(low, high, region) for region in rc.LOAD_REGIONS):
            _reject("R9" if _intersects(low, high, rc.MAILBOX) else "R7")
    for ranges in (physical, virtual):
        ordered = sorted(ranges, key=lambda item: item[0])
        if any(left[1] > right[0] for left, right in zip(ordered, ordered[1:])):
            _reject("R8")
    for load in loads:
        if load["flags"] & PF_X:
            phys = (load["paddr"], load["paddr"] + load["filesz"])
            virt = (load["vaddr"], load["vaddr"] + load["memsz"])
            if not (_inside(*phys, rc.ROM) and _inside(*virt, rc.ROM)):
                _reject("R10")

    def word(address):
        for low, high, load in physical:
            if low <= address and address + 4 <= high:
                return struct.unpack_from("<I", data, load["offset"] + address - low)[0]
        return None

    executable = [(low, high) for low, high, load in physical if load["flags"] & PF_X]
    vector = next((load for low, high, load in physical if low <= 0 and 8 <= high), None)
    if vector is None:
        _reject("R11")
    initial_sp, reset = word(0), word(4)
    if not (rc.RAM_USER[0] < initial_sp <= rc.RAM_USER[1] and initial_sp % 8 == 0):
        _reject("R11")
    if reset % 2 != 1 or not any(low <= (reset & ~1) < high for low, high in executable):
        _reject("R12")
    if (e_entry & ~1) != (reset & ~1):
        _reject("R13")
    sections = [struct.unpack_from("<IIIIIIIIII", data, e_shoff + index * 40) for index in range(e_shnum)]
    found = [section for section in sections if section[1] == SHT_ARM_ATTRIBUTES]
    if len(found) != 1 or found[0][5] > MAX_ATTRIBUTES_BYTES:
        _reject("R14")
    try:
        attributes = arm_attributes(data, parse_elf(data, "DX_ELF"))
    except InstallationError:
        _reject("R14")
    if (str(attributes.get(5, "")).lower() != "cortex-m55" or attributes.get(6) != 21
            or attributes.get(7) != ord("M")):
        _reject("R14")
    for address in range(0x08, 0x44, 4):
        value = word(address)
        if value is not None and value != 0 and (value % 2 != 1 or not any(
                low <= (value & ~1) < high and _inside(low, high, rc.ROM) for low, high in executable)):
            _reject("R14")

    def flag_text(flags):
        return ("R" if flags & PF_R else "") + ("W" if flags & PF_W else "") + ("X" if flags & PF_X else "")

    return {"entry": e_entry, "eFlags": e_flags, "floatAbi": float_abi,
            "loads": [{"paddr": load["paddr"], "vaddr": load["vaddr"], "filesz": load["filesz"],
                       "memsz": load["memsz"], "flags": flag_text(load["flags"])} for load in loads],
            "initialSp": initial_sp, "resetVector": reset,
            "attributes": {"cpuName": "cortex-m55", "cpuArch": 21, "profile": "M"}}


def _unsafe(reason):
    raise Problem("DX_INBOX_UNSAFE", "The inbox file is not a private regular file of this user.", 409,
                  details={"reason": reason})


def _open_directory(path: Path):
    try:
        return os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        raise Problem("DX_INBOX_UNSAFE", "The developer inbox is unavailable.", 409,
                      details={"reason": "MISSING"}) from None


class FirmwareStore:
    """Inbox admission, store integrity and retention over one data root (one per launcher)."""

    def __init__(self, data_root: Path, store, projects, *, policy, hdk, pending_admission=lambda: None):
        self.data_root = Path(data_root)
        self.store, self.projects, self.policy, self.hdk = store, projects, policy, hdk
        self.inbox = self.data_root / "dx" / "inbox"
        self.root = self.data_root / "dx" / "firmware"
        self.pending_admission = pending_admission
        self.in_progress: set[str] = set()
        self._lock = threading.Lock()
        # Serializes admission and retention apply end to end (review X4-07).
        self._maintenance = threading.RLock()

    # -- admission -----------------------------------------------------------------------------

    def _record(self, hexdigest, size, elf, source):
        return {"schemaVersion": "xverse.dx-firmware-admission/1.0", "admissionId": "fwa-" + hexdigest[:32],
                "firmwareUri": "urn:xverse:dev-firmware:sha256:" + hexdigest, "firmwareSha256": "sha256:" + hexdigest,
                "sizeBytes": size,
                "hdk": {"hdkId": self.hdk.hdk_id, "version": self.hdk.version,
                        "manifestDigest": self.hdk.manifest_digest},
                "policyDigest": self.policy.digest, "elf": elf, "source": dict(source), "admittedAt": utc_now()}

    def _inbox_count(self, directory_fd) -> int:
        count = 0
        for name in os.listdir(directory_fd):
            try:
                if stat.S_ISREG(os.stat(name, dir_fd=directory_fd, follow_symlinks=False).st_mode):
                    count += 1
            except OSError:
                continue
        return count

    def _store_usage(self, db=None):
        records = self.store.all(ADMISSION_KIND, db)
        return len(records), sum(record["sizeBytes"] for record in records), {r["firmwareSha256"] for r in records}

    def _write_store(self, hexdigest: str, data: bytes):
        directory = self.root / hexdigest
        try:
            os.mkdir(directory, 0o700)
        except FileExistsError:
            info = os.stat(directory, follow_symlinks=False)
            if not stat.S_ISDIR(info.st_mode):
                raise Problem("DX_FIRMWARE_STORE_CORRUPT", "The firmware store entry is not a directory.", 409)
            existing = self._read_store(hexdigest, len(data))
            if existing is None:
                pass  # Directory without file (interrupted earlier write): write it now.
            elif hashlib.sha256(existing).hexdigest() != hexdigest:
                raise Problem("DX_FIRMWARE_STORE_CORRUPT", "The stored firmware differs from its digest.", 409)
            else:
                return
        descriptor = os.open(directory / "firmware.elf",
                             os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o400)
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(descriptor, view):]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def _read_store(self, hexdigest: str, limit: int) -> bytes | None:
        path = self.root / hexdigest / "firmware.elf"
        try:
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        except OSError:
            return b""
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                return b""
            chunks, size = [], 0
            while True:
                chunk = os.read(descriptor, min(1 << 20, limit + 1 - size))
                if not chunk:
                    break
                size += len(chunk)
                chunks.append(chunk)
                if size > limit:
                    break
            return b"".join(chunks)
        finally:
            os.close(descriptor)

    def integrity(self, record: dict) -> str:
        """`valid` | `invalid` | `missing` of the store copy (re-hashed)."""
        hexdigest = record["firmwareSha256"].removeprefix("sha256:")
        data = self._read_store(hexdigest, 16 * 1024 * 1024)
        if data is None:
            return "missing"
        return "valid" if (len(data) == record["sizeBytes"] and hashlib.sha256(data).hexdigest() == hexdigest) \
            else "invalid"

    def store_path(self, record: dict) -> Path:
        return self.root / record["firmwareSha256"].removeprefix("sha256:") / "firmware.elf"

    def _read_inbox(self, body: dict):
        """A2-A10 outside Studio's write transaction (review X4-06): returns (hexdigest, data, elf, identity).

        The store copy is written here; only the admission record (A11) is written inside the
        transaction, and the inbox file is unlinked after that transaction committed.
        """
        if (body["hdkId"], body["hdkVersion"]) != (self.hdk.hdk_id, self.hdk.version) or not self.policy.allows(
                body["hdkId"], body["hdkVersion"], self.hdk.manifest_digest):
            raise Problem("DX_HDK_NOT_ALLOWED", "The firmware targets an HDK that is not enrolled and allowed.", 422)
        size, declared = body["sizeBytes"], body["sha256"]
        if not 1 <= size <= self.policy.firmware["maxElfBytes"]:
            raise Problem("DX_FIRMWARE_TOO_LARGE", "The firmware exceeds the policy size limit.", 413)
        hexdigest = declared.removeprefix("sha256:")
        name = hexdigest + ".elf"
        directory_fd = _open_directory(self.inbox)
        try:
            if self._inbox_count(directory_fd) > MAX_INBOX_FILES:
                raise Problem("DX_INBOX_FULL", "The developer inbox holds more than eight files; prune it.", 409)
            try:
                descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                                     dir_fd=directory_fd)
            except FileNotFoundError:
                _unsafe("MISSING")
            except OSError:
                try:
                    link = stat.S_ISLNK(os.stat(name, dir_fd=directory_fd, follow_symlinks=False).st_mode)
                except OSError:
                    link = False
                _unsafe("LINK" if link else "NOT_REGULAR")
            try:
                info = os.fstat(descriptor)
                if not stat.S_ISREG(info.st_mode):
                    _unsafe("NOT_REGULAR")
                if info.st_uid != os.geteuid():
                    _unsafe("OWNER")
                if info.st_mode & 0o077:
                    _unsafe("MODE")
                if info.st_nlink != 1:
                    _unsafe("LINK_COUNT")
                if info.st_size != size:
                    _unsafe("SIZE")
                chunks, read = [], 0
                while read < size:
                    chunk = os.read(descriptor, min(1 << 20, size - read))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    read += len(chunk)
                data = b"".join(chunks)
                if len(data) != size or os.read(descriptor, 1) or hashlib.sha256(data).hexdigest() != hexdigest:
                    raise Problem("DX_FIRMWARE_DIGEST_MISMATCH", "The inbox bytes differ from the declared digest.", 409)
                try:
                    elf = check_elf(data)
                except ElfRejected as error:
                    raise Problem("DX_ELF_REJECTED", "The ELF violates admission rule " + error.rule + ".", 422,
                                  details={"rule": error.rule}) from None
                self._check_capacity(declared, size)
                self._write_store(hexdigest, data)
                identity = (info.st_dev, info.st_ino)
            finally:
                os.close(descriptor)
        finally:
            os.close(directory_fd)
        return hexdigest, size, elf, identity

    def _check_capacity(self, declared, size, db=None):
        count, total, digests = self._store_usage(db)
        if declared not in digests and (count >= self.policy.firmware["maxAdmittedFirmware"]
                                        or total + size > self.policy.firmware["maxStoreBytes"]):
            raise Problem("DX_FIRMWARE_STORE_FULL", "The firmware store is full; run firmware-prune.", 409)

    def _unlink_inbox(self, name, identity):
        try:
            named = os.stat(self.inbox / name, follow_symlinks=False)
            if (named.st_dev, named.st_ino) == identity:
                os.unlink(self.inbox / name)
        except OSError:
            pass

    def admit(self, principal: str, key: str | None, body: dict):
        """A2-A11; returns (record, created). A1 is the caller's (route) check."""
        if not key or len(key) > 128:
            raise Problem("IDEMPOTENCY_REQUIRED", "Supply an Idempotency-Key of at most 128 characters.", 428)
        name = body["sha256"].removeprefix("sha256:") + ".elf"
        with self._maintenance:
            with self._lock:
                self.in_progress.add(name)
            try:
                staged = None
                if not self._recorded(principal, ADMISSION_ROUTE, key):
                    staged = self._read_inbox(body)

                def accepted(db):
                    if staged is None:
                        staged_now = self._read_inbox(body)  # the key vanished meanwhile: admit normally
                    else:
                        staged_now = staged
                    hexdigest, size, elf, _identity = staged_now
                    self._check_capacity(body["sha256"], size, db)
                    identifier = "fwa-" + hexdigest[:32]
                    try:
                        return {"status": 200, "record": self.store.get(ADMISSION_KIND, identifier, db)}
                    except Problem as error:
                        if error.code != "NOT_FOUND":
                            raise
                    record = self._record(hexdigest, size, elf, body["source"])
                    self.store.put(ADMISSION_KIND, identifier, record, db)
                    return {"status": 201, "record": record}

                result, new = self.store.idempotent(principal, ADMISSION_ROUTE, key, body, accepted)
                if new and staged is not None:
                    self._unlink_inbox(name, staged[3])
            finally:
                with self._lock:
                    self.in_progress.discard(name)
        return result["record"], result["status"]

    def read(self, admission_id: str) -> dict:
        record = self.store.get(ADMISSION_KIND, admission_id)
        return {**record, "current": {"integrity": self.integrity(record)}}

    def find(self, admission_id: str) -> dict | None:
        found = ro_records(self.store.dbpath, ADMISSION_KIND, admission_id)
        return found[0] if found else None

    def by_digest(self, firmware_sha256: str) -> dict | None:
        hexdigest = firmware_sha256.removeprefix("sha256:")
        return self.find("fwa-" + hexdigest[:32]) if HEX.fullmatch(hexdigest) else None

    def tombstone(self, admission_id: str) -> dict | None:
        found = ro_records(self.store.dbpath, TOMBSTONE_KIND, admission_id)
        return found[0] if found else None

    def status(self) -> dict:
        count, total, _ = self._store_usage()
        try:
            inbox = sum(1 for entry in os.scandir(self.inbox) if entry.is_file(follow_symlinks=False))
        except OSError:
            inbox = 0
        return {"entries": count, "bytes": total, "maxEntries": self.policy.firmware["maxAdmittedFirmware"],
                "maxBytes": self.policy.firmware["maxStoreBytes"], "inboxFiles": min(inbox, MAX_INBOX_FILES)}

    # -- retention (elf-admission.md section 5) --------------------------------------------------

    def _references(self, records):
        """{admissionId: set(reasons)} for ACTIVE_RUN, PENDING_SESSION, PROJECT_REFERENCE."""
        reasons = {record["admissionId"]: set() for record in records}
        by_digest = {record["firmwareSha256"]: record["admissionId"] for record in records}
        active_texts = []
        for run in self.store.all("run"):
            if run.get("state") in ACTIVE:
                try:
                    snapshot = self.store.get("snapshot", run["snapshotId"])
                except Problem:
                    continue
                active_texts.append(json.dumps([snapshot.get("documents"), snapshot.get("configuration")]))
        project_texts = []
        for project in self.store.all("project"):
            try:
                current = self.projects.read(project["projectId"])
                project_texts.append(json.dumps(self.projects.sources(current)))
            except Problem:
                continue
        pending = self.pending_admission()
        for digest_value, identifier in by_digest.items():
            if any(digest_value in text for text in active_texts):
                reasons[identifier].add("ACTIVE_RUN")
            if pending == identifier:
                reasons[identifier].add("PENDING_SESSION")
            if any(digest_value in text for text in project_texts):
                reasons[identifier].add("PROJECT_REFERENCE")
        return reasons

    def _inbox_listing(self):
        listing = []
        try:
            for entry in os.scandir(self.inbox):
                info = entry.stat(follow_symlinks=False)
                listing.append({"name": entry.name, "sizeBytes": info.st_size, "mtimeNs": info.st_mtime_ns,
                                "device": info.st_dev, "inode": info.st_ino,
                                "regular": stat.S_ISREG(info.st_mode)})
        except OSError:
            pass
        return sorted(listing, key=lambda item: item["name"])

    def _orphans(self, records):
        known = {record["firmwareSha256"].removeprefix("sha256:") for record in records}
        try:
            names = sorted(os.listdir(self.root))
        except OSError:
            return []
        return [{"sha256": "sha256:" + name} for name in names if HEX.fullmatch(name) and name not in known]

    def _compute(self, select: dict):
        records = sorted(self.store.all(ADMISSION_KIND), key=lambda record: record["admissionId"])
        references = self._references(records)
        listing = self._inbox_listing()
        state = {"admissions": records,
                 "references": {key: sorted(value) for key, value in sorted(references.items())},
                 "inbox": [[item["name"], item["sizeBytes"], item["mtimeNs"]] for item in listing]}
        keep = select.get("keepNewest", 0)
        newest = sorted(records, key=lambda record: (record["admittedAt"], record["admissionId"]), reverse=True)[:keep]
        for record in newest:
            references[record["admissionId"]].add("KEEP_NEWEST")
        if select["select"] == "explicit":
            candidates = [record for record in records if record["admissionId"] in set(select["admissionIds"])]
        else:
            candidates = records
        removals = [{"admissionId": r["admissionId"], "sha256": r["firmwareSha256"], "sizeBytes": r["sizeBytes"]}
                    for r in candidates if not references[r["admissionId"]]]
        protected = [{"admissionId": r["admissionId"], "reasons": sorted(references[r["admissionId"]])}
                     for r in candidates if references[r["admissionId"]]]
        inbox = []
        if select.get("includeInbox"):
            now_ns = time.time_ns()
            for item in listing:
                if (item["regular"] and item["name"] not in self.in_progress
                        and now_ns - item["mtimeNs"] > INBOX_GRACE_SECONDS * 10**9):
                    inbox.append(item)
        return state, removals, protected, inbox, self._orphans(records)

    def plan(self, select: dict) -> dict:
        state, removals, protected, inbox, orphans = self._compute(select)
        plan = {"schemaVersion": "xverse.dx-firmware-retention-plan/1.0", "planId": "dxfrp-" + str(uuid.uuid4()),
                "fingerprint": object_digest(state), "expiresAt": time.time() + PLAN_SECONDS,
                "removals": removals, "protected": protected,
                "inboxRemovals": [{"name": item["name"], "sizeBytes": item["sizeBytes"]} for item in inbox],
                "orphanStore": orphans,
                "counts": {"eligible": len(removals) + len(inbox), "protected": len(protected),
                           "bytes": sum(item["sizeBytes"] for item in removals) + sum(i["sizeBytes"] for i in inbox)}}
        private = {"select": select, "inboxIdentity": {item["name"]: [item["device"], item["inode"]] for item in inbox}}
        self.store.put(PLAN_KIND, plan["planId"], {"plan": plan, "private": private})
        return plan

    def read_plan(self, plan_id: str) -> dict:
        return self.store.get(PLAN_KIND, plan_id)["plan"]

    def apply(self, principal: str, key: str | None, plan_id: str, fingerprint: str) -> dict:
        """Fingerprint check, record transaction and byte removal under one maintenance lock (X4-07).

        Each byte removal re-checks its digest immediately before removing (no re-admission, no active
        run referencing it); the final per-item outcomes replace the stored idempotent result, so a replay
        returns what actually happened.
        """
        stored = self.store.get(PLAN_KIND, plan_id)
        plan, private = stored["plan"], stored["private"]
        route = APPLY_ROUTE + "/" + plan_id
        with self._maintenance:
            if not self._recorded(principal, route, key):
                state, _removals, _protected, _inbox, _orphans = self._compute(private["select"])
                if (fingerprint != plan["fingerprint"] or object_digest(state) != plan["fingerprint"]
                        or plan["expiresAt"] <= time.time()):
                    raise Problem("DX_RETENTION_PLAN_STALE", "The retention plan is stale; plan again.", 409)

            def accepted(db):
                now = utc_now()
                for removal in plan["removals"]:
                    self.store.put(TOMBSTONE_KIND, removal["admissionId"],
                                   {**removal, "planId": plan_id, "retiredAt": now, "bytesRemaining": False}, db)
                    db.execute("DELETE FROM records WHERE kind=? AND id=?", (ADMISSION_KIND, removal["admissionId"]))
                return {"planId": plan_id,
                        "outcomes": [{"admissionId": r["admissionId"], "status": "removed", "reason": None}
                                     for r in plan["removals"]]
                        + [{"name": item["name"], "status": "removed", "reason": None}
                           for item in plan["inboxRemovals"]]
                        + [{"sha256": item["sha256"], "status": "removed", "reason": None}
                           for item in plan["orphanStore"]]}

            result, new = self.store.idempotent(principal, route, key, {"fingerprint": fingerprint}, accepted)
            if not new:
                return result
            outcomes = []
            for outcome in result["outcomes"]:
                failure = None
                if "admissionId" in outcome:
                    hexdigest = next(r["sha256"] for r in plan["removals"]
                                     if r["admissionId"] == outcome["admissionId"]).removeprefix("sha256:")
                    failure = (self._still_unreferenced(hexdigest, outcome["admissionId"])
                               or self._remove_store(hexdigest))
                    if failure:
                        tombstone = self.store.get(TOMBSTONE_KIND, outcome["admissionId"])
                        self.store.put(TOMBSTONE_KIND, outcome["admissionId"], {**tombstone, "bytesRemaining": True})
                elif "name" in outcome:
                    failure = self._remove_inbox(outcome["name"], private["inboxIdentity"].get(outcome["name"]))
                else:
                    hexdigest = outcome["sha256"].removeprefix("sha256:")
                    failure = self._still_unreferenced(hexdigest) or self._remove_store(hexdigest)
                outcomes.append({**outcome, "status": "failed" if failure else "removed", "reason": failure})
            final = {"planId": plan_id, "outcomes": outcomes}
            with self.store.tx() as db:
                db.execute("UPDATE idempotency SET result=? WHERE scope=? AND key=?",
                           (canonical(final), principal + ":" + route, key))
            return final

    def _still_unreferenced(self, hexdigest: str, admission_id: str | None = None) -> str | None:
        """Immediately before a byte removal: None, or the reason the bytes must stay."""
        declared = "sha256:" + hexdigest
        if any(record["firmwareSha256"] == declared for record in self.store.all(ADMISSION_KIND)):
            return "READMITTED"
        if admission_id is not None and self.pending_admission() == admission_id:
            return "PENDING_SESSION"  # review X4R2-06: the owner's current admission keeps its bytes
        for run in self.store.all("run"):
            if run.get("state") in ACTIVE:
                try:
                    snapshot = self.store.get("snapshot", run["snapshotId"])
                except Problem:
                    return "ACTIVE_RUN_UNVERIFIED"  # review X4R2-06: fail closed on an unreadable snapshot
                if declared in json.dumps([snapshot.get("documents"), snapshot.get("configuration")]):
                    return "ACTIVE_RUN"
        return None

    def _recorded(self, principal: str, route: str, key: str | None) -> bool:
        if not key:
            return False
        try:
            with closing(sqlite3.connect(self.store.dbpath.as_uri() + "?mode=ro", uri=True,
                                         timeout=STORE_READ_TIMEOUT_SECONDS)) as db:
                return db.execute("SELECT 1 FROM idempotency WHERE scope=? AND key=?",
                                  (principal + ":" + route, key)).fetchone() is not None
        except sqlite3.Error:
            return False

    def _remove_store(self, hexdigest: str) -> str | None:
        directory = self.root / hexdigest
        try:
            info = os.stat(directory, follow_symlinks=False)
            if not stat.S_ISDIR(info.st_mode):
                os.unlink(directory)
                return None
            for name in os.listdir(directory):
                os.unlink(directory / name)
            os.rmdir(directory)
            return None
        except FileNotFoundError:
            return None
        except OSError as error:
            return "OS_ERROR_" + str(error.errno)

    def _remove_inbox(self, name: str, identity) -> str | None:
        try:
            info = os.stat(self.inbox / name, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if identity is None or [info.st_dev, info.st_ino] != list(identity):
            return "CHANGED"
        try:
            os.unlink(self.inbox / name)
        except OSError as error:
            return "OS_ERROR_" + str(error.errno)
        return None
