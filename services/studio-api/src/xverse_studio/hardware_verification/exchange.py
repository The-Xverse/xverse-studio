"""Inert normalized external hardware evidence import (STV-T008; platform 024 import-result.md).

An import retains the exact decoded original bytes plus one explicitly **user-normalized** report
of one canonical reference case and its two fixed phases. Nothing here parses a vendor grammar,
follows a URL, executes a command/script/binary, or confers provider, process or execution
authority. The derived assessment uses the fixed reference oracle only; file integrity never
attests that Palladium (or any producer) produced the data or that the supplied mapping is right.

Persistence: one Store record of kind ``hardwareEvidenceImport`` (closed private wrapper) plus a
private managed directory ``hardware-evidence-imports/<bundleId>/`` with exactly ``raw.bin`` and
``report.json``. The original record is immutable; ``current`` integrity is recomputed on every read
(including identical idempotent retries) and never rewrites history.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import re
import secrets
import stat
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, ValidationError, model_validator

from xverse_studio.security.managed_io import (
    SafeIOError,
    create_directory,
    make_directory,
    open_write,
    publish_directory,
    read_bounded,
    remove_tree,
    stat_file,
)
from xverse_studio.storage.core import Problem, canonical, uid
from .models import Closed

# -- fixed vocabulary and bounds -------------------------------------------------------------

KIND = "hardwareEvidenceImport"
DIRECTORY = "hardware-evidence-imports"
RAW_FILE, REPORT_FILE = "raw.bin", "report.json"
REPORT_SCHEMA = "xverse.external-hardware-result/1.0"
RECORD_SCHEMA = "xverse.hardware-import/1.0"
STORAGE_SCHEMA = "xverse.hardware-import-storage/1.0"
VIEW_SCHEMA = "xverse.hardware-import-view/1.0"
REFERENCE_SCHEMA = "xverse.hardware-import-reference/1.0"
LIST_SCHEMA = "xverse.hardware-import-list/1.0"
LIST_ITEM_SCHEMA = "xverse.hardware-import-list-item/1.0"
CONTRACT_REF = "urn:xverse:verification:m55-apb3-reference:v1"
ROUTE = "POST /api/v1/hardware-evidence/imports"

MAX_IMPORTS = 128
MAX_RAW_BYTES = 4_194_304
MAX_BASE64_CHARS = 5_592_408
MAX_REQUEST_BYTES = 6_291_456
MAX_REPORT_BYTES = 16_384
MAX_RECORD_BYTES = 24_576
MAX_STORAGE_BYTES = 32_768
MAX_VIEW_BYTES = 65_536
DEFAULT_LIMIT, MAX_LIMIT = 50, 100
MAX_SAFE_INTEGER = 9_007_199_254_740_991

RAW_FIELDS = ("verdictWord", "irqCount", "mailboxResult", "stage", "ipStatus", "ipResult", "pending")
PHASES = ("after-run", "after-settle")
EXPECTED_OUTCOMES = {"poll-and-irq": "firmware-pass", "irq-disconnected": "missing-irq-failure"}
# The fixed reference oracle (0x600d600d / 0xbad00008 / 0x23456789) in seven-field order.
ORACLES = {
    "poll-and-irq": {"verdictWord": 1611489293, "irqCount": 1, "mailboxResult": 591751049, "stage": 8,
                     "ipStatus": 2, "ipResult": 591751049, "pending": 0},
    "irq-disconnected": {"verdictWord": 3134193672, "irqCount": 0, "mailboxResult": 1, "stage": 6,
                         "ipStatus": 2, "ipResult": 591751049, "pending": 1},
}
QUALIFICATION = {"normalizationAuthority": "user-supplied", "producerAuthenticity": "not-attested",
                 "executionAllowed": False, "timing": "not-evaluated", "fullSystemEquivalence": "not-evaluated"}
FILE_REASONS = ("RAW_CHANGED", "RAW_INVALID", "RAW_UNAVAILABLE", "REPORT_CHANGED", "REPORT_INVALID",
                "REPORT_UNAVAILABLE")

STATUS = {"HARDWARE_IMPORT_INVALID": 422, "HARDWARE_IMPORT_HASH_MISMATCH": 422, "HARDWARE_IMPORT_UNSUPPORTED": 422,
          "HARDWARE_IMPORT_RECORD_INVALID": 409, "RTL_LIMIT_EXCEEDED": 413}
MESSAGES = {
    "HARDWARE_IMPORT_INVALID": "The normalized external report or its Base64 original bytes violate the closed "
                               "import contract. Nothing was retained or executed.",
    "HARDWARE_IMPORT_HASH_MISMATCH": "The decoded original bytes do not match rawSha256. Nothing was retained.",
    "HARDWARE_IMPORT_UNSUPPORTED": "This normalized report or retained import version is unsupported.",
    "HARDWARE_IMPORT_RECORD_INVALID": "A retained external import record fails its closed schema or digest "
                                      "checks; it is not presented as trustworthy history.",
    "RTL_LIMIT_EXCEEDED": "The external evidence exceeds a fixed import bound (4 MiB original bytes, 16 KiB "
                          "normalized report, 128 retained imports).",
}


def problem(code, **details):
    return Problem(code, MESSAGES[code], STATUS[code], **details)


# -- closed public shapes (import-result.schema.json) -----------------------------------------

_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:[0-5]\d\.\d{3}Z")


def _nonzero_digest(value):
    if _DIGEST.fullmatch(value) is None or value == "sha256:" + "0" * 64:
        raise ValueError("A digest is sha256: plus 64 lowercase hex and never an all-zero placeholder.")
    return value


def _timestamp(value):
    if _TIMESTAMP.fullmatch(value) is None:
        raise ValueError("Timestamps are UTC YYYY-MM-DDTHH:MM:SS.mmmZ.")
    datetime.strptime(value[:19], "%Y-%m-%dT%H:%M:%S")  # calendar-valid, not only the pattern
    return value


def _no_controls(value):
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        raise ValueError("Control characters are not admitted.")
    return value


Digest = Annotated[str, Field(min_length=71, max_length=71, pattern=r"^sha256:[0-9a-f]{64}$"),
                   AfterValidator(_nonzero_digest)]
BundleId = Annotated[str, Field(min_length=42, max_length=42,
                                pattern=r"^hwimp-[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")]
Timestamp = Annotated[str, Field(min_length=24, max_length=24), AfterValidator(_timestamp)]
U32 = Annotated[int, Field(ge=0, le=4294967295)]
CaseId = Literal["poll-and-irq", "irq-disconnected"]
Phase = Literal["after-run", "after-settle"]
FirmwareVerdict = Literal["pass", "fail", "unknown"]
Completeness = Literal["complete", "partial", "unknown"]
Availability = Literal["available", "unavailable"]
Integrity = Literal["valid", "invalid", "unavailable"]
ImportReason = Literal["RAW_CHANGED", "RAW_INVALID", "RAW_UNAVAILABLE", "REPORT_CHANGED", "REPORT_INVALID",
                       "REPORT_UNAVAILABLE"]


def decode_verdict(word):
    """Exactly 0x600d600d is pass; the 0xbad0_0000 family is fail; anything else, including null, unknown."""
    if type(word) is not int:
        return "unknown"
    if word == 0x600D600D:
        return "pass"
    if word & 0xFFF00000 == 0xBAD00000:
        return "fail"
    return "unknown"


class ExternalRawWords(Closed):
    verdictWord: U32 | None
    irqCount: U32 | None
    mailboxResult: U32 | None
    stage: U32 | None
    ipStatus: U32 | None
    ipResult: U32 | None
    pending: U32 | None


class ExternalClock(Closed):
    """An observation in its own declared domain; never aligned with another simulator's clock."""

    domain: str = Field(min_length=1, max_length=128)
    unit: str = Field(min_length=1, max_length=128)
    value: str = Field(min_length=1, max_length=64, pattern=r"^(0|[1-9][0-9]*)$")


class ExternalNormalization(Closed):
    kind: Literal["user-supplied"]
    version: Literal["1.0"]
    description: str = Field(min_length=1, max_length=1024)


class ExternalObservation(Closed):
    caseId: CaseId
    phase: Phase
    raw: ExternalRawWords
    firmwareVerdict: FirmwareVerdict
    completeness: Completeness
    clock: ExternalClock | None
    unknowns: list[Annotated[str, Field(max_length=256)]] = Field(max_length=16)

    @model_validator(mode="after")
    def decoded_and_complete(self):
        if self.completeness == "complete" and any(getattr(self.raw, name) is None for name in RAW_FIELDS):
            raise ValueError("A complete observation has all seven raw words.")
        if self.firmwareVerdict != decode_verdict(self.raw.verdictWord):
            raise ValueError("firmwareVerdict must equal the decoding of this phase's raw verdictWord.")
        return self


class ExternalHardwareReport(Closed):
    """User-normalized report of exactly one canonical reference case and its two fixed phases."""

    schemaVersion: Literal["xverse.external-hardware-result/1.0"]
    producer: Literal["palladium", "other"]
    toolVersion: str = Field(min_length=1, max_length=128)
    originalName: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    rawSha256: Digest
    normalization: ExternalNormalization
    firmwareDigest: Digest
    rtlSourceDigest: Digest
    functionalConfigDigest: Digest
    contractRef: Literal["urn:xverse:verification:m55-apb3-reference:v1"]
    caseId: CaseId
    cases: list[ExternalObservation] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def one_case_two_phases(self):
        if [item.phase for item in self.cases] != list(PHASES):
            raise ValueError("cases are exactly after-run then after-settle.")
        if any(item.caseId != self.caseId for item in self.cases):
            raise ValueError("Both observations repeat the report's one canonical caseId.")
        return self


class HardwareImportRequest(Closed):
    report: ExternalHardwareReport
    rawBase64: str = Field(max_length=MAX_BASE64_CHARS,
                           pattern=r"^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$")


class HardwareImportAssessment(Closed):
    expectedOutcome: Literal["firmware-pass", "missing-irq-failure"]
    firmwareVerdict: FirmwareVerdict
    caseAssessment: Literal["pass", "fail", "indeterminate"]
    completeness: Completeness


class HardwareImportQualification(Closed):
    normalizationAuthority: Literal["user-supplied"]
    producerAuthenticity: Literal["not-attested"]
    executionAllowed: Literal[False]
    timing: Literal["not-evaluated"]
    fullSystemEquivalence: Literal["not-evaluated"]


class HardwareImportRecord(Closed):
    """Immutable original public facts of one import."""

    schemaVersion: Literal["xverse.hardware-import/1.0"]
    bundleId: BundleId
    createdAt: Timestamp
    requestDigest: Digest
    rawDigest: Digest
    rawSizeBytes: int = Field(ge=0, le=MAX_RAW_BYTES)
    reportDigest: Digest
    reportSizeBytes: int = Field(ge=1, le=MAX_REPORT_BYTES)
    report: ExternalHardwareReport
    assessment: HardwareImportAssessment
    qualification: HardwareImportQualification


class StoredHardwareImport(Closed):
    """Private Store value; never serialized as an HTTP response."""

    schemaVersion: Literal["xverse.hardware-import-storage/1.0"]
    recordDigest: Digest
    record: HardwareImportRecord
    importedBy: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def principal(self):
        _no_controls(self.importedBy)
        return self


class HardwareImportReference(Closed):
    schemaVersion: Literal["xverse.hardware-import-reference/1.0"]
    bundleId: BundleId
    recordDigest: Digest


class HardwareImportFileState(Closed):
    availability: Availability
    integrity: Integrity
    observedDigest: Digest | None
    observedSizeBytes: int | None = Field(ge=0, le=MAX_SAFE_INTEGER)
    reasonCodes: list[ImportReason] = Field(max_length=6)


class HardwareImportFiles(Closed):
    raw: HardwareImportFileState
    report: HardwareImportFileState


class HardwareImportCurrent(Closed):
    checkedAt: Timestamp
    availability: Availability
    integrity: Integrity
    completeness: Completeness
    caseAssessment: Literal["pass", "fail", "indeterminate"]
    files: HardwareImportFiles
    reasonCodes: list[ImportReason] = Field(max_length=6)


class HardwareImportView(Closed):
    """POST and GET-detail body: immutable original record plus a fresh current projection."""

    schemaVersion: Literal["xverse.hardware-import-view/1.0"]
    recordDigest: Digest
    record: HardwareImportRecord
    current: HardwareImportCurrent


class HardwareImportListStatus(Closed):
    checkedAt: Timestamp
    availability: Availability
    integrity: Integrity
    completeness: Completeness
    caseAssessment: Literal["pass", "fail", "indeterminate"]


class HardwareImportListItem(Closed):
    schemaVersion: Literal["xverse.hardware-import-list-item/1.0"]
    bundleId: BundleId
    producer: Literal["palladium", "other"]
    createdAt: Timestamp
    recordDigest: Digest
    rawDigest: Digest
    reportDigest: Digest
    status: HardwareImportListStatus


class HardwareImportListPage(Closed):
    schemaVersion: Literal["xverse.hardware-import-list/1.0"]
    items: list[HardwareImportListItem] = Field(max_length=MAX_LIMIT)
    nextCursor: Annotated[str, Field(min_length=1, max_length=3, pattern=r"^(0|[1-9][0-9]*)$")] | None


# -- pure helpers ----------------------------------------------------------------------------

def H(data: bytes):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def C(value):
    """Studio canonical JSON as UTF-8 bytes (sorted keys, compact, ensure_ascii=false, no NaN)."""
    return canonical(value).encode("utf-8")


def now_timestamp():
    moment = datetime.now(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def strict_json(data: bytes):
    """Strict UTF-8 JSON: duplicate keys and nonfinite constants are refused; floats stay floats."""

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def nonfinite(_value):
        raise ValueError("nonfinite JSON constant")

    def finite_float(text):
        number = float(text)
        if not math.isfinite(number):
            raise ValueError("nonfinite JSON number")
        return number

    return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=nonfinite,
                      parse_float=finite_float)


def diagnostics(error: ValidationError):
    """Bounded, value-free schema diagnostics."""
    return [{"code": "SCHEMA_INVALID", "severity": "error",
             "location": "/" + "/".join(str(part) for part in item["loc"]), "message": item["msg"][:256]}
            for item in error.errors(include_url=False, include_input=False)[:20]]


def assess(report: dict):
    """The fixed two-phase reference assessment; derived, never a request override."""
    case_id, phases = report["caseId"], report["cases"]
    verdicts = [decode_verdict(item["raw"]["verdictWord"]) for item in phases]
    if "fail" in verdicts:
        verdict = "fail"
    elif verdicts == ["pass", "pass"]:
        verdict = "pass"
    else:
        verdict = "unknown"
    declared = [item["completeness"] for item in phases]
    filled = all(item["raw"][name] is not None for item in phases for name in RAW_FIELDS)
    if declared == ["complete", "complete"] and filled:
        completeness = "complete"
    elif "unknown" in declared:
        completeness = "unknown"
    else:
        completeness = "partial"
    if completeness != "complete":
        assessment = "indeterminate"
    else:
        oracle = ORACLES[case_id]
        assessment = "pass" if all(item["raw"][name] == oracle[name] for item in phases for name in RAW_FIELDS) \
            else "fail"
    return {"expectedOutcome": EXPECTED_OUTCOMES[case_id], "firmwareVerdict": verdict,
            "caseAssessment": assessment, "completeness": completeness}


def decode_raw(encoded: str):
    """Strict standard padded Base64 with exactly one admitted spelling."""
    try:
        data = base64.b64decode(encoded.encode("ascii"), validate=True)
    except (ValueError, UnicodeError):
        raise problem("HARDWARE_IMPORT_INVALID") from None
    if base64.b64encode(data).decode("ascii") != encoded:
        raise problem("HARDWARE_IMPORT_INVALID")
    if len(data) > MAX_RAW_BYTES:
        raise problem("RTL_LIMIT_EXCEEDED")
    return data


def admit_request(body: bytes):
    """Admit one import request; returns (canonical request dict, decoded raw bytes, canonical report bytes)."""
    if len(body) > MAX_REQUEST_BYTES:
        raise problem("RTL_LIMIT_EXCEEDED")
    try:
        value = strict_json(body)
    except (ValueError, UnicodeError, RecursionError):
        raise problem("HARDWARE_IMPORT_INVALID") from None
    if type(value) is not dict:
        raise problem("HARDWARE_IMPORT_INVALID")
    report = value.get("report")
    if isinstance(report, dict):
        version = report.get("schemaVersion")
        normalization = report.get("normalization")
        if (isinstance(version, str) and version != REPORT_SCHEMA) or (
                isinstance(normalization, dict) and isinstance(normalization.get("version"), str)
                and normalization["version"] != "1.0"):
            raise problem("HARDWARE_IMPORT_UNSUPPORTED")
    encoded = value.get("rawBase64")
    if isinstance(encoded, str) and len(encoded) > MAX_BASE64_CHARS:
        raise problem("RTL_LIMIT_EXCEEDED")
    try:
        admitted = HardwareImportRequest.model_validate(value, strict=True)
    except ValidationError as error:
        raise problem("HARDWARE_IMPORT_INVALID", diagnostics=diagnostics(error)) from None
    request = admitted.model_dump(mode="json")
    if request != value:  # no coercion may survive admission
        raise problem("HARDWARE_IMPORT_INVALID")
    raw = decode_raw(request["rawBase64"])
    if H(raw) != request["report"]["rawSha256"]:
        raise problem("HARDWARE_IMPORT_HASH_MISMATCH")
    report_bytes = C(request["report"])
    if len(report_bytes) > MAX_REPORT_BYTES:
        raise problem("RTL_LIMIT_EXCEEDED")
    return request, raw, report_bytes


def build_record(bundle_id, created_at, request, raw, report_bytes):
    return {
        "schemaVersion": RECORD_SCHEMA,
        "bundleId": bundle_id,
        "createdAt": created_at,
        "requestDigest": H(C(request)),
        "rawDigest": H(raw),
        "rawSizeBytes": len(raw),
        "reportDigest": H(report_bytes),
        "reportSizeBytes": len(report_bytes),
        "report": request["report"],
        "assessment": assess(request["report"]),
        "qualification": dict(QUALIFICATION),
    }


def verify_stored(bundle_id, stored):
    """Validate the private wrapper and original record; 409 invalid history, 422 unsupported version."""
    if type(stored) is not dict:
        raise problem("HARDWARE_IMPORT_RECORD_INVALID")
    record = stored.get("record")
    report = record.get("report") if isinstance(record, dict) else None
    for value, expected in ((stored.get("schemaVersion"), STORAGE_SCHEMA),
                            (record.get("schemaVersion") if isinstance(record, dict) else None, RECORD_SCHEMA),
                            (report.get("schemaVersion") if isinstance(report, dict) else None, REPORT_SCHEMA)):
        if isinstance(value, str) and value != expected:
            raise problem("HARDWARE_IMPORT_UNSUPPORTED")
    try:
        StoredHardwareImport.model_validate(stored, strict=True)
    except ValidationError:
        raise problem("HARDWARE_IMPORT_RECORD_INVALID") from None
    record_bytes, report_bytes = C(record), C(report)
    if (record["bundleId"] != bundle_id or len(record_bytes) > MAX_RECORD_BYTES
            or len(C(stored)) > MAX_STORAGE_BYTES or stored["recordDigest"] != H(record_bytes)
            or record["reportDigest"] != H(report_bytes) or record["reportSizeBytes"] != len(report_bytes)
            or record["rawDigest"] != report["rawSha256"] or record["assessment"] != assess(report)
            or record["qualification"] != QUALIFICATION):
        raise problem("HARDWARE_IMPORT_RECORD_INVALID")
    return record


# -- private managed files ---------------------------------------------------------------------

def bundle_root(store_root: Path, bundle_id: str):
    return Path(store_root) / DIRECTORY / bundle_id


def _verify_member(anchor, path, data):
    if read_bounded(anchor, path, len(data)) != data:
        raise SafeIOError("SOURCE_CHANGED")


def publish_bundle(store, db, bundle_id, raw, report_bytes):
    """Exclusively stage raw.bin/report.json, verify, publish without replacement; rollback-owned."""
    root = store.root
    base = Path(root) / DIRECTORY
    target = base / bundle_id
    staging = base / (".staging-" + secrets.token_hex(16))
    try:
        make_directory(root, base, parents=True)
        with create_directory(root, staging) as staged:
            info = os.fstat(staged.descriptor)
            identity = (info.st_dev, info.st_ino)
            try:
                for name, data in ((RAW_FILE, raw), (REPORT_FILE, report_bytes)):
                    with open_write(staged, staging / name) as stream:
                        if stream.write(data) != len(data):
                            raise SafeIOError("WRITE_FAILED")
                for name, data in ((RAW_FILE, raw), (REPORT_FILE, report_bytes)):
                    _verify_member(staged, staging / name, data)
            except BaseException:
                _discard(root, staging, identity)
                raise
        try:
            publish_directory(root, staging, target, expected_identity=identity)
        except BaseException:
            _discard(root, staging, identity)
            raise
    except SafeIOError:
        raise Problem("INTERNAL_ERROR", "The external evidence could not be retained safely.", 500) from None
    store.on_rollback(db, lambda: _discard(root, target, identity))
    for name, data in ((RAW_FILE, raw), (REPORT_FILE, report_bytes)):
        try:
            _verify_member(root, target / name, data)
        except SafeIOError:
            raise Problem("INTERNAL_ERROR", "The external evidence could not be retained safely.", 500) from None


def _discard(root, path, identity):
    try:
        remove_tree(root, path, expected_identity=identity)
    except (OSError, SafeIOError):
        pass


# -- fresh current integrity -------------------------------------------------------------------

def _file_state(store_root, path, cap, size, expected, prefix, structural=None):
    """(file state, verified original bytes or None) from ONE bounded stable read."""
    def state(availability, integrity, observed_digest, observed_size, *codes, data=None):
        return {"availability": availability, "integrity": integrity, "observedDigest": observed_digest,
                "observedSizeBytes": observed_size,
                "reasonCodes": sorted({prefix + "_" + c for c in codes})}, data

    try:
        info = stat_file(store_root, path)
    except SafeIOError as error:
        if error.code == "FILE_MISSING":
            return state("unavailable", "unavailable", None, None, "UNAVAILABLE")
        return state("unavailable", "invalid", None, None, "INVALID")
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return state("unavailable", "invalid", None, None, "INVALID")
    observed = info.st_size if 0 <= info.st_size <= MAX_SAFE_INTEGER else None
    if info.st_size > cap:
        return state("unavailable", "invalid", None, observed, "INVALID")
    try:
        data = read_bounded(store_root, path, cap)
    except SafeIOError as error:
        if error.code == "FILE_MISSING":
            return state("unavailable", "unavailable", None, None, "UNAVAILABLE")
        if error.code in ("SOURCE_CHANGED", "LIMIT_EXCEEDED"):
            return state("unavailable", "invalid", None, None, "INVALID")
        return state("unavailable", "unavailable", None, observed, "UNAVAILABLE")
    measured = H(data)
    if len(data) == size and measured == expected:
        return state("available", "valid", measured, len(data), data=data)
    codes = ["CHANGED"]
    if structural is not None and not structural(data):
        codes.append("INVALID")
    return state("available", "invalid", measured, len(data), *codes)


def _report_structure(data):
    try:
        ExternalHardwareReport.model_validate(strict_json(data), strict=True)
        return True
    except (ValueError, UnicodeError, RecursionError, ValidationError):
        return False


def current_projection(store_root, record):
    """Freshly recheck both retained originals against the immutable record; never repairs bytes."""
    root = bundle_root(store_root, record["bundleId"])
    raw, raw_bytes = _file_state(store_root, root / RAW_FILE, MAX_RAW_BYTES, record["rawSizeBytes"],
                                 record["rawDigest"], "RAW")
    report, _report_bytes = _file_state(store_root, root / REPORT_FILE, MAX_REPORT_BYTES, record["reportSizeBytes"],
                                        record["reportDigest"], "REPORT", _report_structure)
    files = (raw, report)
    availability = "available" if all(f["availability"] == "available" for f in files) else "unavailable"
    integrity = ("invalid" if any(f["integrity"] == "invalid" for f in files)
                 else "unavailable" if any(f["integrity"] == "unavailable" for f in files) else "valid")
    valid = integrity == "valid"
    if valid:
        # Both originals verified: rebuild the admitted request from the SAME verified raw bytes (no second
        # read, so a later file change cannot masquerade as invalid history) and check its digest.
        rebuilt = {"report": record["report"], "rawBase64": base64.b64encode(raw_bytes).decode("ascii")}
        if H(C(rebuilt)) != record["requestDigest"]:
            raise problem("HARDWARE_IMPORT_RECORD_INVALID")
    return {
        "checkedAt": now_timestamp(),
        "availability": availability,
        "integrity": integrity,
        "completeness": record["assessment"]["completeness"] if valid else "unknown",
        "caseAssessment": record["assessment"]["caseAssessment"] if valid else "indeterminate",
        "files": {"raw": raw, "report": report},
        "reasonCodes": sorted(set(raw["reasonCodes"]) | set(report["reasonCodes"])),
    }


# -- service ------------------------------------------------------------------------------------

class HardwareEvidenceImports:
    """Store-backed import service; the only discovery authority is a committed Store record."""

    def __init__(self, store):
        self.store = store

    def load(self, bundle_id):
        """(record, recordDigest) of a valid stored original; 404 unknown, 409/422 invalid history."""
        try:
            stored = self.store.get(KIND, bundle_id)
        except ValueError:
            raise problem("HARDWARE_IMPORT_RECORD_INVALID") from None
        record = verify_stored(bundle_id, stored)
        return record, stored["recordDigest"]

    def view(self, bundle_id):
        record, record_digest = self.load(bundle_id)
        view = {"schemaVersion": VIEW_SCHEMA, "recordDigest": record_digest, "record": record,
                "current": current_projection(self.store.root, record)}
        HardwareImportView.model_validate(view, strict=True)
        if len(C(view)) > MAX_VIEW_BYTES:
            raise problem("RTL_LIMIT_EXCEEDED")
        return view

    def create(self, principal, key, body: bytes):
        """Returns (view, created). Admission precedes the idempotency lookup; current follows it."""
        request, raw, report_bytes = admit_request(body)
        if not isinstance(principal, str) or not 1 <= len(principal) <= 128:
            raise Problem("UNAUTHORIZED", "An authenticated local principal is required.", 401)
        try:
            _no_controls(principal)
        except ValueError:
            raise Problem("UNAUTHORIZED", "An authenticated local principal is required.", 401) from None

        def publish(db):
            count = db.execute("SELECT COUNT(*) FROM records WHERE kind=?", (KIND,)).fetchone()[0]
            if count >= MAX_IMPORTS:
                raise problem("RTL_LIMIT_EXCEEDED")
            bundle_id = uid("hwimp-")
            record = build_record(bundle_id, now_timestamp(), request, raw, report_bytes)
            stored = {"schemaVersion": STORAGE_SCHEMA, "recordDigest": H(C(record)), "record": record,
                      "importedBy": principal}
            if len(C(record)) > MAX_RECORD_BYTES or len(C(stored)) > MAX_STORAGE_BYTES:
                raise problem("RTL_LIMIT_EXCEEDED")
            verify_stored(bundle_id, stored)
            publish_bundle(self.store, db, bundle_id, raw, report_bytes)
            self.store.put(KIND, bundle_id, stored, db)
            return {"schemaVersion": REFERENCE_SCHEMA, "bundleId": bundle_id, "recordDigest": stored["recordDigest"]}

        reference, created = self.store.idempotent(principal, ROUTE, key, request, publish)
        try:
            HardwareImportReference.model_validate(reference, strict=True)
        except ValidationError:
            raise problem("HARDWARE_IMPORT_RECORD_INVALID") from None
        view = self.view(reference["bundleId"])
        if view["recordDigest"] != reference["recordDigest"]:
            raise problem("HARDWARE_IMPORT_RECORD_INVALID")
        return view, created

    def page(self, cursor, limit):
        try:
            offset = int(cursor or "0")
        except ValueError:
            raise Problem("CURSOR_INVALID", "The page cursor is invalid.") from None
        if offset < 0 or not 1 <= limit <= MAX_LIMIT:
            raise Problem("LIMIT_EXCEEDED", "Choose a page of 1–100 external imports.")
        # Same order as Store.all (rowid DESC); only the selected rows are parsed and rechecked.
        with self.store.tx() as db:
            rows = db.execute("SELECT id, body FROM records WHERE kind=? ORDER BY rowid DESC LIMIT ? OFFSET ?",
                              (KIND, limit + 1, offset)).fetchall()
        items = []
        for bundle_id, body in rows[:limit]:
            try:
                stored = json.loads(body)
            except ValueError:
                raise problem("HARDWARE_IMPORT_RECORD_INVALID") from None
            record = verify_stored(bundle_id, stored)
            current = current_projection(self.store.root, record)
            items.append({
                "schemaVersion": LIST_ITEM_SCHEMA, "bundleId": record["bundleId"],
                "producer": record["report"]["producer"], "createdAt": record["createdAt"],
                "recordDigest": stored["recordDigest"], "rawDigest": record["rawDigest"],
                "reportDigest": record["reportDigest"],
                "status": {key: current[key] for key in ("checkedAt", "availability", "integrity", "completeness",
                                                         "caseAssessment")}})
        page = {"schemaVersion": LIST_SCHEMA, "items": items,
                "nextCursor": str(offset + limit) if len(rows) > limit else None}
        HardwareImportListPage.model_validate(page, strict=True)
        if len(C(page)) > MAX_VIEW_BYTES:
            raise problem("RTL_LIMIT_EXCEEDED")
        return page
