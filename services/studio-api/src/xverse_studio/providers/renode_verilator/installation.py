"""Provider-owned verification primitives for the host-enrolled RTL reference.

Platform 024 contracts: trust-record.md, installation-identity.md, build-receipt.md,
verification-receipt.md, rtl-source-identity.md and runtime-and-evidence.md. This module
implements Studio's own independent checks; it never imports the native reference runner.

Every filesystem read walks native directory descriptors without following links,
requires lone regular files and enforces byte bounds before and while hashing. Nothing in
this module starts a process, opens a network connection, downloads or loads native code.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import struct

from xverse_studio.security.managed_io import SafeIOError, open_directory
from xverse_studio.storage.core import canonical

PROVIDER_ID = "renode.verilator"
PROVIDER_VERSION = "0.1.0"
CONTRACT_REF = "urn:xverse:verification:m55-apb3-reference:v1"
RENODE_VERSION = "1.17.0"
RENODE_ARCHIVE_SHA256 = "sha256:4ba7c68b59e2447f188ef4b4b112fcccd2802582c460beedceb63b84e5605a5f"
RENODE_LINKS = ({"path": "plugins/SystemCModule/lib/socket-cpp", "target": "../../IntegrationLibrary/libs/socket-cpp"},)
RENODE_APPHOST = "renode"
INTEGRATION_PREFIX = "plugins/IntegrationLibrary/"
MIB = 1024 * 1024

DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
ZERO_DIGEST = "sha256:" + "0" * 64
REVISION = re.compile(r"[0-9a-f]{40}")
DECIMAL = re.compile(r"0|[1-9][0-9]{0,19}")
FILE_PIN_PATH = re.compile(r"(?!/)(?!.*(?:^|/)\.\.?(?:/|$))[A-Za-z0-9_+.-]+(?:/[A-Za-z0-9_+.-]+)*")
# Stricter safe generated-token grammar of runtime-and-evidence.md for host roots.
HOST_PATH = re.compile(r"/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+")
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")


class InstallationError(ValueError):
    """Closed admission refusal: a contract code plus a stable, path-free reason token."""

    def __init__(self, code, reason):
        self.code, self.reason = code, reason
        super().__init__(f"{code}:{reason}")


def refuse(reason, code="RTL_ARTIFACT_MISMATCH"):
    raise InstallationError(code, reason)


def need(condition, reason, code="RTL_ARTIFACT_MISMATCH"):
    if not condition:
        raise InstallationError(code, reason)


# -- canonical identity functions (installation-identity.md section 2) ----------------

def canonical_bytes(value):
    """C(value): Studio storage.core.canonical, UTF-8, no BOM or trailing newline."""
    try:
        return canonical(value).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError):
        refuse("CANONICAL_VALUE_INVALID")


def bytes_digest(data):
    """H(bytes)."""
    return "sha256:" + hashlib.sha256(data).hexdigest()


def object_digest(value):
    """J(value) = H(C(value))."""
    return bytes_digest(canonical_bytes(value))


def is_digest(value):
    return type(value) is str and DIGEST.fullmatch(value) is not None and value != ZERO_DIGEST


def is_int(value, low, high):
    return type(value) is int and low <= value <= high


def is_revision(value):
    return type(value) is str and REVISION.fullmatch(value) is not None


def is_pin_path(value):
    return (type(value) is str and FILE_PIN_PATH.fullmatch(value) is not None
            and len(value.encode("utf-8")) <= 240)


def valid_timestamp(value):
    if type(value) is not str or TIMESTAMP.fullmatch(value) is None:
        return False
    try:
        datetime.strptime(value[:-1], "%Y-%m-%dT%H:%M:%S.%f")
    except ValueError:
        return False
    return True


def closed(value, keys, reason):
    if not isinstance(value, dict) or set(value) != set(keys):
        refuse(reason)
    return value


def strict_json(data, limit, reason):
    """Bounded strict UTF-8 JSON: no BOM, duplicates, floats, nonfinite or lone surrogates."""
    if len(data) > limit:
        refuse(reason + "_LIMIT", "RTL_LIMIT_EXCEEDED")
    if data.startswith(b"\xef\xbb\xbf"):
        refuse(reason + "_BOM")

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                refuse(reason + "_DUPLICATE_KEY")
            result[key] = value
        return result

    def reject(_text):
        refuse(reason + "_NUMBER")

    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_float=reject,
                           parse_constant=reject)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        refuse(reason + "_SYNTAX")
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, str):
            try:
                item.encode("utf-8")
            except UnicodeEncodeError:
                refuse(reason + "_UNICODE")
    return value


# -- host paths and descriptor-bound reads --------------------------------------------

def host_path(value, reason):
    """The launcher's lexical absolute path: no NUL, '..', aliases or unsafe tokens."""
    raw = os.fspath(value)
    if "\x00" in raw:
        refuse(reason, "RTL_INSTALLATION_UNAVAILABLE")
    path = PurePosixPath(str(Path(raw).absolute()))
    text = str(path)
    if ".." in path.parts or HOST_PATH.fullmatch(text) is None or len(text.encode("utf-8")) > 4096:
        refuse(reason, "RTL_INSTALLATION_UNAVAILABLE")
    return Path(text)


@contextmanager
def directory(path, reason):
    """Directory descriptor acquired from '/' with O_NOFOLLOW at every component."""
    try:
        with open_directory(Path("/"), path) as descriptor:
            yield descriptor
    except SafeIOError:
        refuse(reason, "RTL_INSTALLATION_UNAVAILABLE")


def _state(info):
    return (info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode), info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns, stat.S_IMODE(info.st_mode))


def read_member(dir_fd, name, limit, reason, *, keep=True, sparse_check=False, deadline=None, lone=True):
    """Hash one lone regular file below an acquired directory descriptor.

    Returns (bytes-or-None, sizeBytes, sha256). Links, devices, FIFOs, hard-link aliases,
    world-writable, sparse (when requested), oversized and concurrently changed files refuse.
    `lone=False` admits package-manager hard links for installed backend source only.
    """
    try:
        info = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        refuse(reason + "_MISSING")
    except OSError:
        refuse(reason + "_UNSAFE")
    if not stat.S_ISREG(info.st_mode):
        refuse(reason + "_NOT_REGULAR")
    if lone and info.st_nlink != 1:
        refuse(reason + "_HARD_LINK")
    if info.st_mode & 0o002:
        refuse(reason + "_WORLD_WRITABLE")
    if info.st_size > limit:
        refuse(reason + "_LIMIT", "RTL_LIMIT_EXCEEDED")
    if sparse_check and info.st_size > 4096 and info.st_blocks * 512 < info.st_size:
        refuse(reason + "_SPARSE")
    try:
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                             dir_fd=dir_fd)
    except OSError:
        refuse(reason + "_UNSAFE")
    try:
        opened = os.fstat(descriptor)
        if _state(opened) != _state(info):
            refuse(reason + "_CHANGED")
        hasher, chunks, size = hashlib.sha256(), [], 0
        while True:
            if deadline is not None:
                deadline()
            chunk = os.read(descriptor, min(MIB, limit + 1 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                refuse(reason + "_LIMIT", "RTL_LIMIT_EXCEEDED")
            hasher.update(chunk)
            if keep:
                chunks.append(chunk)
        if (size != opened.st_size or _state(os.fstat(descriptor)) != _state(opened)
                or _state(os.stat(name, dir_fd=dir_fd, follow_symlinks=False)) != _state(opened)):
            refuse(reason + "_CHANGED")
    except OSError:
        refuse(reason + "_UNSAFE")
    finally:
        os.close(descriptor)
    return (b"".join(chunks) if keep else None), size, "sha256:" + hasher.hexdigest()


def read_file(path, limit, reason, **options):
    path = Path(path)
    with directory(path.parent, reason + "_PARENT_UNSAFE") as parent:
        return read_member(parent, path.name, limit, reason, **options)


def _open_child(dir_fd, name, reason):
    try:
        expected = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dir_fd)
    except OSError:
        refuse(reason)
    actual = os.fstat(child)
    if (actual.st_dev, actual.st_ino) != (expected.st_dev, expected.st_ino):
        os.close(child)
        refuse(reason)
    return child


def _walk(dir_fd, prefix, visit, depth=0):
    if depth > 32:
        refuse("TREE_TOO_DEEP")
    for name in sorted(os.listdir(dir_fd)):
        relative = prefix + name
        info = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        kind = visit(dir_fd, name, relative, info)
        if kind == "descend":
            child = _open_child(dir_fd, name, "TREE_DIRECTORY_CHANGED")
            try:
                _walk(child, relative + "/", visit, depth + 1)
            finally:
                os.close(child)


# -- independent runtime closure (trust-record.md "renode") ---------------------------

def runtime_closure(root, *, deadline=None):
    """Enumerate every regular file and the declared archive link of the selected runtime."""
    files, links, directories = [], [], set()
    total = 0

    def visit(dir_fd, name, relative, info):
        nonlocal total
        if stat.S_ISLNK(info.st_mode):
            target = os.readlink(name, dir_fd=dir_fd)
            links.append({"path": relative, "target": target})
            return "skip"
        if stat.S_ISDIR(info.st_mode):
            need(name != "__pycache__", "RUNTIME_MUTABLE_CACHE")
            need(is_pin_path(relative), "RUNTIME_PATH_UNSUPPORTED")
            directories.add(relative)
            return "descend"
        need(is_pin_path(relative), "RUNTIME_PATH_UNSUPPORTED")
        need(len(files) < 4096, "RUNTIME_TOO_MANY_FILES", "RTL_LIMIT_EXCEEDED")
        _data, size, value = read_member(dir_fd, name, 256 * MIB, "RUNTIME_FILE", keep=False,
                                         deadline=deadline)
        total += size
        need(total <= 1024 * MIB, "RUNTIME_TOO_LARGE", "RTL_LIMIT_EXCEEDED")
        files.append({"path": relative, "sizeBytes": size, "sha256": value})
        return "file"

    with directory(root, "RUNTIME_ROOT_UNSAFE") as descriptor:
        try:
            _walk(descriptor, "", visit)
        except OSError:
            refuse("RUNTIME_TREE_UNSAFE")
    need(1 <= len(files), "RUNTIME_EMPTY")
    need(links == [dict(link) for link in RENODE_LINKS], "RUNTIME_LINKS_DIFFER")
    for link in links:
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(link["path"]), link["target"]))
        need(not resolved.startswith("../") and resolved != ".." and not resolved.startswith("/")
             and resolved in directories, "RUNTIME_LINK_ESCAPES")
        need(not link["path"].startswith(INTEGRATION_PREFIX), "RUNTIME_LINK_IN_INTEGRATION")
    files.sort(key=lambda item: item["path"])
    return {"files": files, "links": links}


def integration_manifest(closure_files):
    files = sorted(({"path": item["path"][len(INTEGRATION_PREFIX):], "sizeBytes": item["sizeBytes"],
                     "sha256": item["sha256"]} for item in closure_files
                    if item["path"].startswith(INTEGRATION_PREFIX)), key=lambda item: item["path"])
    return {"schemaVersion": "xverse.integration-library-source/1.0", "root": "plugins/IntegrationLibrary",
            "files": files}


COMPAT_ORIGINAL_SHA256 = "sha256:4ec89bb22cbcb85b000ea4635fa7bff2cc90f729d4a120dce9a7381a7e32f2e2"
COMPAT_OLD = b"channel->connect(receiverPort, senderPort, address);"
COMPAT_NEW = b"SocketConnectionArgs args{receiverPort, senderPort, address, 3000};\n    channel->connect(&args);"


def compatibility_source(original):
    """Reproduce build-receipt.md section 4 in memory from verified runtime bytes."""
    need(bytes_digest(original) == COMPAT_ORIGINAL_SHA256, "COMPATIBILITY_ORIGINAL_DIFFERS")
    need(original.count(COMPAT_OLD) == 1, "COMPATIBILITY_MATCH_COUNT")
    return original.replace(COMPAT_OLD, COMPAT_NEW)


# -- ELF identities (expected firmware/model/apphost and native dependencies) ---------

PT_LOAD, PT_DYNAMIC, PT_INTERP = 1, 2, 3
DT_NULL, DT_NEEDED, DT_STRTAB, DT_STRSZ, DT_RPATH, DT_RUNPATH = 0, 1, 5, 10, 15, 29
SHT_ARM_ATTRIBUTES = 0x70000003
SYSTEM_LIBRARIES = frozenset({"libc.so.6", "libm.so.6", "libdl.so.2", "libpthread.so.0", "librt.so.1",
                              "libstdc++.so.6", "libgcc_s.so.1", "ld-linux-x86-64.so.2"})
SYSTEM_LIBRARY_DIRECTORIES = ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu", "/lib64", "/usr/lib64")
INTERPRETER = "/lib64/ld-linux-x86-64.so.2"


def _unpack(fmt, data, offset, reason):
    size = struct.calcsize(fmt)
    need(0 <= offset and offset + size <= len(data), reason)
    return struct.unpack_from(fmt, data, offset)


def parse_elf(data, reason):
    """Closed little-endian ELF header, program and section header facts."""
    need(len(data) >= 52 and data[:4] == b"\x7fELF" and data[5] == 1 and data[6] == 1, reason + "_HEADER")
    bits = {1: 32, 2: 64}.get(data[4])
    need(bits is not None, reason + "_CLASS")
    if bits == 64:
        (e_type, e_machine, _version, entry, phoff, shoff, flags, _ehsize, phentsize, phnum, shentsize,
         shnum, shstrndx) = _unpack("<HHIQQQIHHHHHH", data, 16, reason + "_HEADER")
        ph_format, sh_format = "<IIQQQQQQ", "<IIQQQQIIQQ"
    else:
        (e_type, e_machine, _version, entry, phoff, shoff, flags, _ehsize, phentsize, phnum, shentsize,
         shnum, shstrndx) = _unpack("<HHIIIIIHHHHHH", data, 16, reason + "_HEADER")
        ph_format, sh_format = "<IIIIIIII", "<IIIIIIIIII"
    need(phnum <= 128 and shnum <= 4096 and (phnum == 0 or phentsize == struct.calcsize(ph_format))
         and (shnum == 0 or shentsize == struct.calcsize(sh_format)), reason + "_TABLES")
    segments = []
    for index in range(phnum):
        row = _unpack(ph_format, data, phoff + index * phentsize, reason + "_PROGRAM")
        if bits == 64:
            p_type, _flags, offset, vaddr, _paddr, filesz, memsz, _align = row
        else:
            p_type, offset, vaddr, _paddr, filesz, memsz, _flags, _align = row
        need(offset + filesz <= len(data) and filesz <= memsz, reason + "_PROGRAM")
        segments.append({"type": p_type, "offset": offset, "vaddr": vaddr, "filesz": filesz, "memsz": memsz})
    sections = []
    for index in range(shnum):
        row = _unpack(sh_format, data, shoff + index * shentsize, reason + "_SECTIONS")
        name, sh_type, _flags, _addr, offset, size = row[:6]
        sections.append({"name": name, "type": sh_type, "offset": offset, "size": size})
    return {"bits": bits, "type": e_type, "machine": e_machine, "entry": entry, "flags": flags,
            "segments": segments, "sections": sections, "shstrndx": shstrndx}


def _string(data, offset, reason):
    end = data.find(b"\x00", offset)
    need(0 <= offset < len(data) and end >= 0 and end - offset <= 4096, reason)
    try:
        return data[offset:end].decode("ascii")
    except UnicodeDecodeError:
        refuse(reason)


def _dynamic(data, elf, reason):
    loads = [s for s in elf["segments"] if s["type"] == PT_LOAD]

    def file_offset(address):
        for segment in loads:
            if segment["vaddr"] <= address < segment["vaddr"] + segment["filesz"]:
                return segment["offset"] + address - segment["vaddr"]
        refuse(reason + "_DYNAMIC_ADDRESS")

    dynamic = [s for s in elf["segments"] if s["type"] == PT_DYNAMIC]
    if not dynamic:
        return [], []
    need(len(dynamic) == 1 and elf["bits"] == 64, reason + "_DYNAMIC")
    entries, offset = [], dynamic[0]["offset"]
    end = offset + dynamic[0]["filesz"]
    while offset + 16 <= end:
        tag, value = struct.unpack_from("<qQ", data, offset)
        offset += 16
        if tag == DT_NULL:
            break
        entries.append((tag, value))
        need(len(entries) <= 4096, reason + "_DYNAMIC")
    table = [value for tag, value in entries if tag == DT_STRTAB]
    need(len(table) == 1, reason + "_DYNAMIC_STRTAB")
    base = file_offset(table[0])
    needed = [_string(data, base + value, reason + "_DYNAMIC_STRING") for tag, value in entries if tag == DT_NEEDED]
    paths = [_string(data, base + value, reason + "_DYNAMIC_STRING") for tag, value in entries
             if tag in (DT_RPATH, DT_RUNPATH)]
    return needed, paths


def _interpreter(data, elf, reason):
    found = [s for s in elf["segments"] if s["type"] == PT_INTERP]
    if not found:
        return None
    need(len(found) == 1 and 1 <= found[0]["filesz"] <= 4096, reason + "_INTERPRETER")
    return _string(data, found[0]["offset"], reason + "_INTERPRETER")


def _system_library(name):
    for base in SYSTEM_LIBRARY_DIRECTORIES:
        try:
            info = os.stat(os.path.join(base, name))
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode) and not info.st_mode & 0o002:
            return True
    return False


def _native_dependencies(needed, reason):
    for name in needed:
        need(name in SYSTEM_LIBRARIES, reason + "_DEPENDENCY_UNADMITTED")
        need(_system_library(name), reason + "_DEPENDENCY_MISSING", "RTL_INSTALLATION_UNAVAILABLE")


def check_model(data):
    """The native RTL model: x86-64 shared object needing only admitted host libraries."""
    elf = parse_elf(data, "MODEL_ELF")
    need(elf["bits"] == 64 and elf["type"] == 3 and elf["machine"] == 62, "MODEL_ELF_IDENTITY")
    needed, paths = _dynamic(data, elf, "MODEL_ELF")
    need(not paths, "MODEL_ELF_SEARCH_PATH")
    need(_interpreter(data, elf, "MODEL_ELF") is None, "MODEL_ELF_INTERPRETER")
    _native_dependencies(needed, "MODEL_ELF")
    return {"needed": needed}


def check_apphost(data):
    """The direct portable Renode apphost: x86-64 executable using the system loader."""
    elf = parse_elf(data, "APPHOST_ELF")
    need(elf["bits"] == 64 and elf["type"] in (2, 3) and elf["machine"] == 62, "APPHOST_ELF_IDENTITY")
    need(_interpreter(data, elf, "APPHOST_ELF") == INTERPRETER, "APPHOST_ELF_INTERPRETER")
    needed, paths = _dynamic(data, elf, "APPHOST_ELF")
    for entry in paths:
        for item in entry.split(":"):
            need(item == "$ORIGIN" or (item.startswith("$ORIGIN/") and is_pin_path(item[len("$ORIGIN/"):])),
                 "APPHOST_ELF_SEARCH_PATH")
    need(os.path.isfile(INTERPRETER), "APPHOST_LOADER_MISSING", "RTL_INSTALLATION_UNAVAILABLE")
    _native_dependencies(needed, "APPHOST_ELF")
    return {"needed": needed}


def _uleb(data, offset, end, reason):
    value = shift = 0
    while True:
        need(offset < end and shift <= 63, reason)
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return value, offset


def _ntbs(data, offset, end, reason):
    stop = data.find(b"\x00", offset, end)
    need(stop >= 0, reason)
    return data[offset:stop].decode("latin-1"), stop + 1


def arm_attributes(data, elf):
    """File-scope 'aeabi' build attributes from the single .ARM.attributes section."""
    reason = "FIRMWARE_ELF_ATTRIBUTES"
    found = [s for s in elf["sections"] if s["type"] == SHT_ARM_ATTRIBUTES]
    need(len(found) == 1, reason)
    start, end = found[0]["offset"], found[0]["offset"] + found[0]["size"]
    need(end <= len(data) and data[start:start + 1] == b"A", reason)
    offset, result = start + 1, {}
    while offset < end:
        (length,) = _unpack("<I", data, offset, reason)
        sub_end = offset + length
        need(length >= 5 and sub_end <= end, reason)
        vendor, cursor = _ntbs(data, offset + 4, sub_end, reason)
        if vendor == "aeabi":
            while cursor < sub_end:
                tag = data[cursor]
                (size,) = _unpack("<I", data, cursor + 1, reason)
                block_end = cursor + size
                need(size >= 5 and block_end <= sub_end, reason)
                if tag == 1:  # Tag_File
                    position = cursor + 5
                    while position < block_end:
                        attribute, position = _uleb(data, position, block_end, reason)
                        if attribute in (4, 5) or (attribute > 32 and attribute % 2 == 1):
                            value, position = _ntbs(data, position, block_end, reason)
                        elif attribute == 32:
                            value, position = _uleb(data, position, block_end, reason)
                            _name, position = _ntbs(data, position, block_end, reason)
                        else:
                            value, position = _uleb(data, position, block_end, reason)
                        need(attribute not in result, reason)
                        result[attribute] = value
                cursor = block_end
        offset = sub_end
    return result


ROM = (0, 65536)
RAM = (536870912, 536870912 + 65536)


def check_firmware(data):
    """The admitted M55 firmware: ELF32 Arm EABI5 executable for v8.1-M.main inside ROM/RAM."""
    elf = parse_elf(data, "FIRMWARE_ELF")
    need(elf["bits"] == 32 and elf["type"] == 2 and elf["machine"] == 40
         and elf["flags"] & 0xFF000000 == 0x05000000, "FIRMWARE_ELF_IDENTITY")
    need(ROM[0] <= elf["entry"] < ROM[1], "FIRMWARE_ELF_ENTRY")
    loads = [s for s in elf["segments"] if s["type"] == PT_LOAD]
    need(loads and not any(s["type"] in (PT_DYNAMIC, PT_INTERP) for s in elf["segments"]), "FIRMWARE_ELF_SEGMENTS")
    for segment in loads:
        low, high = segment["vaddr"], segment["vaddr"] + segment["memsz"]
        need(any(base <= low and high <= limit for base, limit in (ROM, RAM)), "FIRMWARE_ELF_MEMORY_MAP")
    attributes = arm_attributes(data, elf)
    need(attributes.get(5, "").lower() == "cortex-m55" and attributes.get(6) == 21 and attributes.get(7) == ord("M"),
         "FIRMWARE_ELF_ISA")
    return {"cpu": "cortex-m55", "architecture": "v8.1-M.main", "profile": "M"}


# -- implementation bytes and host binding (installation-identity.md sections 3-4) ----

PACKAGE_ROLES = (("xverse_studio", "studio/"), ("xverse", "platform-xverse/"), ("xverse_xdl", "platform-xdl/"))


def package_root(module):
    spec = importlib.util.find_spec(module)
    locations = list(getattr(spec, "submodule_search_locations", None) or []) if spec else []
    need(len(locations) == 1, "IMPLEMENTATION_PACKAGE_ROOT", "RTL_INSTALLATION_UNAVAILABLE")
    return host_path(locations[0], "IMPLEMENTATION_PACKAGE_PATH")


def implementation_files(roots=None):
    """Exact sorted FilePin collection of installed .py/.json source files."""
    roots = roots if roots is not None else [(package_root(module), prefix) for module, prefix in PACKAGE_ROLES]
    files, total = [], 0

    def collector(prefix):
        def visit(dir_fd, name, relative, info):
            nonlocal total
            selected = name.endswith((".py", ".json"))
            if stat.S_ISDIR(info.st_mode):
                return "skip" if name == "__pycache__" else "descend"
            if stat.S_ISLNK(info.st_mode):
                refuse("IMPLEMENTATION_LINK", "RTL_INSTALLATION_UNAVAILABLE")
            if not selected:
                return "skip"
            path = prefix + relative
            need(is_pin_path(path), "IMPLEMENTATION_PATH", "RTL_INSTALLATION_UNAVAILABLE")
            _data, size, value = read_member(dir_fd, name, 4 * MIB, "IMPLEMENTATION_FILE", keep=False, lone=False)
            total += size
            need(len(files) < 1024 and total <= 64 * MIB, "IMPLEMENTATION_BOUNDS", "RTL_INSTALLATION_UNAVAILABLE")
            files.append({"path": path, "sizeBytes": size, "sha256": value})
            return "file"
        return visit

    try:
        for root, prefix in roots:
            with directory(root, "IMPLEMENTATION_ROOT_UNSAFE") as descriptor:
                _walk(descriptor, "", collector(prefix))
            # A bytecode-only or empty package root has no hashable source identity.
            need(any(item["path"].startswith(prefix) and item["path"].endswith(".py") for item in files),
                 "IMPLEMENTATION_SOURCE_MISSING", "RTL_INSTALLATION_UNAVAILABLE")
    except InstallationError as error:
        raise InstallationError("RTL_INSTALLATION_UNAVAILABLE", error.reason) from None
    except OSError:
        refuse("IMPLEMENTATION_TREE_UNSAFE", "RTL_INSTALLATION_UNAVAILABLE")
    files.sort(key=lambda item: item["path"])
    paths = [item["path"] for item in files]
    need(files and len(paths) == len(set(paths)), "IMPLEMENTATION_INVENTORY", "RTL_INSTALLATION_UNAVAILABLE")
    return files


def implementation_preimage(platform_revision, files, provider_version=PROVIDER_VERSION):
    need(is_revision(platform_revision), "IMPLEMENTATION_PLATFORM_REVISION", "RTL_INSTALLATION_UNAVAILABLE")
    need(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", provider_version) is not None,
         "IMPLEMENTATION_PROVIDER_VERSION", "RTL_INSTALLATION_UNAVAILABLE")
    return {"schemaVersion": "xverse.rtl-provider-implementation/1.0", "providerId": PROVIDER_ID,
            "providerVersion": provider_version, "platformRevision": platform_revision, "files": files}


def installed_platform_revision():
    """Studio's pinned SDK revision, equal to the installed distribution's recorded commit."""
    from importlib.metadata import PackageNotFoundError, distribution
    from xverse_studio.xdl import PLATFORM_REVISION

    try:
        direct = json.loads(distribution("xverse-xdl").read_text("direct_url.json") or "{}")
    except (PackageNotFoundError, ValueError, OSError):
        refuse("IMPLEMENTATION_SDK_UNVERIFIED", "RTL_INSTALLATION_UNAVAILABLE")
    actual = direct.get("vcs_info", {}).get("commit_id") if isinstance(direct, dict) else None
    need(actual == PLATFORM_REVISION and is_revision(actual), "IMPLEMENTATION_SDK_CHANGED",
         "RTL_INSTALLATION_UNAVAILABLE")
    return actual


def host_binding(anchor, *, bundle_root, renode_root, trust_record):
    """Private anchored-host binding; only its digest leaves enrollment state."""
    info = os.fstat(anchor.descriptor)
    need(stat.S_ISDIR(info.st_mode) and info.st_ino != 0 and info.st_uid == os.geteuid()
         and not stat.S_IMODE(info.st_mode) & 0o077, "DATA_ROOT_UNSAFE", "RTL_INSTALLATION_UNAVAILABLE")
    data_path = host_path(anchor.path, "DATA_ROOT_PATH_UNSAFE")
    with directory(data_path, "DATA_ROOT_PATH_UNSAFE") as named:
        current = os.fstat(named)
        need((current.st_dev, current.st_ino) == (info.st_dev, info.st_ino), "DATA_ROOT_CHANGED",
             "RTL_INSTALLATION_CHANGED")
    values = [str(info.st_dev), str(info.st_ino), str(info.st_uid)]
    need(all(DECIMAL.fullmatch(value) for value in values), "DATA_ROOT_IDENTITY", "RTL_INSTALLATION_UNAVAILABLE")
    return {"schemaVersion": "xverse.rtl-host-binding/1.0", "os": "Linux", "architecture": "x86_64",
            "dataDirectory": {"path": str(data_path), "device": values[0], "inode": values[1],
                              "ownerUid": values[2]},
            "bundleRoot": str(bundle_root), "renodeRoot": str(renode_root), "trustRecord": str(trust_record)}


def installation_preimage(*, implementation_digest, host_binding_digest, trust_record_bytes_digest,
                          selected_build, runtime, fixed_templates):
    """Closed stable installation preimage (installation-identity.md section 5)."""
    preimage = {"schemaVersion": "xverse.rtl-provider-installation/1.0", "providerId": PROVIDER_ID,
                "contractRef": CONTRACT_REF, "implementationDigest": implementation_digest,
                "hostBindingDigest": host_binding_digest, "trustRecordBytesDigest": trust_record_bytes_digest,
                "selectedBuild": selected_build, "runtime": runtime, "fixedTemplates": fixed_templates}
    need(len(canonical_bytes(preimage)) <= 16 * 1024, "INSTALLATION_PREIMAGE_LIMIT", "RTL_LIMIT_EXCEEDED")
    return preimage
