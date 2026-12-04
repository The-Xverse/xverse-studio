"""Typed functional comparison of one native run and one external import (STV-T008).

Platform 024 comparison-result.md. Exact equality only for the seven admitted unsigned 32-bit
functional words and the phase-specific firmware verdict, under explicit case/phase mappings and
verified compatible identities. Missing values are never zero, wildcard or match. No timing,
throughput, cycle parity, event order or Palladium equivalence is computed; the external
normalization stays a user-supplied, unattested assertion even when every value matches.

The native side is read only through the existing typed hardware-result reader over the run's two
retained public Argus sources and the bounded original files they index. Nothing here starts,
re-enrolls, re-renders or contacts a simulator; the current installation never fills a gap.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError, model_validator

from xverse_studio.security.managed_io import SafeIOError, read_bounded
from xverse_studio.storage.core import Problem, digest, uid
from .exchange import (
    C,
    H,
    PHASES,
    RAW_FIELDS,
    CaseId,
    Digest,
    HardwareEvidenceImports,
    Phase,
    Timestamp,
    decode_verdict,
    now_timestamp,
    strict_json,
)
from .models import Closed

KIND = "hardwareComparison"
RECORD_SCHEMA = "xverse.hardware-comparison/1.0"
STORAGE_SCHEMA = "xverse.hardware-comparison-storage/1.0"
VIEW_SCHEMA = "xverse.hardware-comparison-view/1.0"
CONTRACT_REF = "urn:xverse:verification:m55-apb3-reference:v1"
ROUTE = "POST /api/v1/hardware-comparisons"
MAX_COMPARISONS = 128
MAX_REQUEST_BYTES = 16_384
MAX_STORAGE_BYTES = 32_768
MAX_VIEW_BYTES = 65_536
MAX_REASONS = 16
QUALIFICATION = {"scope": "selected-functional-fields", "normalizationAuthority": "user-supplied",
                 "producerAuthenticity": "not-attested", "timing": "not-evaluated",
                 "fullSystemEquivalence": "not-evaluated"}
STATUS_ORDER = ("indeterminate", "incompatible", "different", "equal-for-selected-functional-fields")
COMPATIBILITY = (("firmwareDigest", "FIRMWARE_IDENTITY_MISMATCH"), ("rtlSourceDigest", "RTL_IDENTITY_MISMATCH"),
                 ("functionalConfigDigest", "FUNCTIONAL_CONFIG_MISMATCH"))
# Retained originals whose observed byte digest is pinned for later current-integrity rechecks.
PINNED_FILES = ("lifecycleManifestDigest", "hardwareManifestDigest", "captureDigest", "provenanceDigest")
IDENTITY_PINS = ("snapshotId", "caseId", "contractRef", "planDigest", "inputSemanticDigest", "firmwareDigest",
                 "modelDigest", "installationDigest", "rtlSourceDigest", "functionalConfigDigest")

STATUS = {"HARDWARE_COMPARISON_UNSUPPORTED": 422, "HARDWARE_COMPARISON_RECORD_INVALID": 409,
          "RTL_LIMIT_EXCEEDED": 413, "REQUEST_INVALID": 422}
MESSAGES = {
    "HARDWARE_COMPARISON_UNSUPPORTED": "Select one admitted hardware run, one external import, one or two unique "
                                       "after-run/after-settle mappings naming each source's actual canonical case, "
                                       "and a subset of the seven functional fields. Timing comparison is not "
                                       "supported. No comparison was recorded.",
    "HARDWARE_COMPARISON_RECORD_INVALID": "A retained hardware comparison fails its closed schema or digest checks; "
                                          "it is not presented as trustworthy history.",
    "RTL_LIMIT_EXCEEDED": "The comparison exceeds a fixed bound (128 retained comparisons, 32 KiB record).",
    "REQUEST_INVALID": "The request does not match the versioned schema.",
}


def problem(code, **details):
    return Problem(code, MESSAGES[code], STATUS[code], **details)


# -- closed shapes (comparison-result.schema.json) --------------------------------------------

Id = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")]
FieldName = Literal["verdictWord", "irqCount", "mailboxResult", "stage", "ipStatus", "ipResult", "pending"]
U32 = Annotated[int, Field(ge=0, le=4294967295)]
Status = Literal["equal-for-selected-functional-fields", "different", "incompatible", "indeterminate"]
ValueStatus = Literal["equal", "different", "indeterminate", "not-compared"]
FirmwareVerdict = Literal["pass", "fail", "unknown"]
CaseAssessment = Literal["pass", "fail", "indeterminate", "error"]
ReasonCode = Literal[
    "NATIVE_SOURCE_UNAVAILABLE", "NATIVE_SOURCE_INTEGRITY_INVALID", "EXTERNAL_SOURCE_UNAVAILABLE",
    "EXTERNAL_SOURCE_INTEGRITY_INVALID", "NATIVE_OBSERVATION_MISSING", "EXTERNAL_OBSERVATION_MISSING",
    "PARTIAL_COVERAGE", "COVERAGE_UNKNOWN", "UNKNOWN_FIRMWARE_VERDICT", "IDENTITY_UNAVAILABLE", "CONTRACT_MISMATCH",
    "CASE_MISMATCH", "FIRMWARE_IDENTITY_MISMATCH", "RTL_IDENTITY_MISMATCH", "FUNCTIONAL_CONFIG_MISMATCH",
    "FIELD_DIFFERENCE", "FIRMWARE_VERDICT_DIFFERENCE", "NATIVE_SOURCE_CHANGED", "EXTERNAL_SOURCE_CHANGED",
    "SOURCE_NOT_PINNED"]
Reasons = Annotated[list[ReasonCode], Field(max_length=MAX_REASONS)]


def _sorted_unique(values, label="reasonCodes"):
    if list(values) != sorted(set(values)):
        raise ValueError(f"{label} are unique and lexicographically sorted.")


class ComparisonMapping(Closed):
    runCaseId: CaseId
    externalCaseId: CaseId
    phase: Phase


class HardwareComparisonRequest(Closed):
    runId: Id
    bundleId: Id
    mappings: list[ComparisonMapping] = Field(min_length=1, max_length=2)
    fields: list[FieldName] = Field(min_length=1, max_length=7)

    @model_validator(mode="after")
    def unique(self):
        if len({item.phase for item in self.mappings}) != len(self.mappings):
            raise ValueError("A phase is mapped at most once.")
        if len(set(self.fields)) != len(self.fields):
            raise ValueError("Each field is selected at most once.")
        return self


class NativePins(Closed):
    runId: Id
    snapshotId: Id
    caseId: CaseId
    contractRef: Literal["urn:xverse:verification:m55-apb3-reference:v1"]
    lifecycleSourceId: str = Field(pattern=r"^lc-[0-9a-f]{32}$")
    hardwareSourceId: str = Field(pattern=r"^hw-[0-9a-f]{32}$")
    planDigest: Digest | None
    inputSemanticDigest: Digest | None
    lifecycleManifestDigest: Digest | None
    hardwareManifestDigest: Digest | None
    captureDigest: Digest | None
    provenanceDigest: Digest | None
    firmwareDigest: Digest | None
    modelDigest: Digest | None
    installationDigest: Digest | None
    rtlSourceDigest: Digest | None
    functionalConfigDigest: Digest | None


class ExternalPins(Closed):
    bundleId: Id
    caseId: CaseId
    contractRef: str = Field(min_length=1, max_length=256, pattern=r"^urn:xverse:verification:[A-Za-z0-9][A-Za-z0-9:._-]*$")
    producer: Literal["palladium", "other"]
    toolVersion: str = Field(min_length=1, max_length=128)
    reportDigest: Digest
    rawDigest: Digest
    firmwareDigest: Digest
    rtlSourceDigest: Digest
    functionalConfigDigest: Digest


class ComparisonSources(Closed):
    native: NativePins
    external: ExternalPins


class ComparisonSourceState(Closed):
    availability: Literal["available", "unavailable"]
    integrity: Literal["valid", "invalid", "unavailable"]
    completeness: Literal["complete", "partial", "unknown"]
    reasonCodes: Reasons

    @model_validator(mode="after")
    def ordered(self):
        _sorted_unique(self.reasonCodes)
        return self


class ComparisonSourceStates(Closed):
    native: ComparisonSourceState
    external: ComparisonSourceState


class ComparisonField(Closed):
    name: FieldName
    native: U32 | None
    external: U32 | None
    status: ValueStatus


class ComparisonFirmwareVerdicts(Closed):
    native: FirmwareVerdict
    external: FirmwareVerdict
    status: ValueStatus


class ComparisonCaseAssessments(Closed):
    native: CaseAssessment
    external: CaseAssessment


class ComparisonRow(Closed):
    mapping: ComparisonMapping
    status: Status
    fields: list[ComparisonField] = Field(min_length=1, max_length=7)
    firmwareVerdicts: ComparisonFirmwareVerdicts
    caseAssessments: ComparisonCaseAssessments
    reasonCodes: Reasons

    @model_validator(mode="after")
    def ordered(self):
        _sorted_unique(self.reasonCodes)
        return self


class ComparisonQualification(Closed):
    scope: Literal["selected-functional-fields"]
    normalizationAuthority: Literal["user-supplied"]
    producerAuthenticity: Literal["not-attested"]
    timing: Literal["not-evaluated"]
    fullSystemEquivalence: Literal["not-evaluated"]


class HardwareComparisonRecord(Closed):
    """The immutable original decision; byte-identical across reads."""

    schemaVersion: Literal["xverse.hardware-comparison/1.0"]
    comparisonId: Id
    createdAt: Timestamp
    request: HardwareComparisonRequest
    requestDigest: Digest
    sources: ComparisonSources
    sourceStates: ComparisonSourceStates
    overallStatus: Status
    rows: list[ComparisonRow] = Field(min_length=1, max_length=2)
    qualification: ComparisonQualification
    reasonCodes: Reasons

    @model_validator(mode="after")
    def relations(self):
        _sorted_unique(self.reasonCodes)
        if [row.mapping for row in self.rows] != self.request.mappings:
            raise ValueError("Rows follow the exact request mappings.")
        if any([item.name for item in row.fields] != self.request.fields for row in self.rows):
            raise ValueError("Row fields follow the exact request fields.")
        if self.overallStatus != min((row.status for row in self.rows), key=STATUS_ORDER.index):
            raise ValueError("The overall status is the highest-precedence row status.")
        if self.request.runId != self.sources.native.runId or self.request.bundleId != self.sources.external.bundleId:
            raise ValueError("Source pins name the requested sources.")
        return self


class StoredHardwareComparison(Closed):
    schemaVersion: Literal["xverse.hardware-comparison-storage/1.0"]
    recordDigest: Digest
    record: HardwareComparisonRecord


class HardwareComparisonCurrent(Closed):
    checkedAt: Timestamp
    integrity: Literal["valid", "invalid", "unavailable"]
    status: Status
    sources: ComparisonSourceStates
    reasonCodes: Reasons

    @model_validator(mode="after")
    def ordered(self):
        _sorted_unique(self.reasonCodes)
        return self


class HardwareComparisonView(Closed):
    """POST and GET body: the original record plus a separately rechecked current projection."""

    schemaVersion: Literal["xverse.hardware-comparison-view/1.0"]
    recordDigest: Digest
    record: HardwareComparisonRecord
    current: HardwareComparisonCurrent


# -- request admission ------------------------------------------------------------------------

def admit_request(body: bytes):
    if len(body) > MAX_REQUEST_BYTES:
        raise problem("RTL_LIMIT_EXCEEDED")
    try:
        value = strict_json(body)
    except (ValueError, UnicodeError, RecursionError):
        raise problem("REQUEST_INVALID") from None
    if type(value) is not dict:
        raise problem("REQUEST_INVALID")
    # Unsupported members (e.g. a timing selection) and unknown field names are refused explicitly.
    if set(value) - {"runId", "bundleId", "mappings", "fields"}:
        raise problem("HARDWARE_COMPARISON_UNSUPPORTED")
    fields = value.get("fields")
    if isinstance(fields, list) and any(not isinstance(name, str) or name not in RAW_FIELDS for name in fields):
        raise problem("HARDWARE_COMPARISON_UNSUPPORTED")
    mappings = value.get("mappings")
    if isinstance(mappings, list):
        for item in mappings:
            if isinstance(item, dict) and (set(item) - {"runCaseId", "externalCaseId", "phase"}
                                           or item.get("phase") not in PHASES):
                raise problem("HARDWARE_COMPARISON_UNSUPPORTED")
        phases = [item.get("phase") for item in mappings if isinstance(item, dict)]
        if len(phases) != len(set(phases)):
            raise problem("HARDWARE_COMPARISON_UNSUPPORTED")
    try:
        admitted = HardwareComparisonRequest.model_validate(value, strict=True)
    except ValidationError as error:
        raise Problem("REQUEST_INVALID", MESSAGES["REQUEST_INVALID"], 422, diagnostics=[
            {"code": "SCHEMA_INVALID", "severity": "error",
             "location": "/" + "/".join(str(p) for p in item["loc"]), "message": item["msg"][:256]}
            for item in error.errors(include_url=False, include_input=False)[:20]]) from None
    request = admitted.model_dump(mode="json")
    if request != value:
        raise problem("REQUEST_INVALID")
    return request


# -- native source: retained originals through the public typed reader --------------------------

def _observed(store_root, path, cap):
    """(digest|None, condition) of one retained original; condition is ok|missing|invalid."""
    try:
        data = read_bounded(store_root, path, cap)
    except SafeIOError as error:
        return None, "missing" if error.code == "FILE_MISSING" else "invalid"
    return H(data), "ok"


class NativeUnsupported(Exception):
    """The selected run has no admitted typed hardware result contract."""


def native_source(runs, run_id):
    """Facts of the native source: pins, source state, phase observations and case assessment.

    At creation an unknown run is 404 and a run without the admitted hardware contract is refused.
    On recheck these become an unavailable/invalid source instead of an HTTP error.
    """
    from xverse_studio.providers.renode_verilator import evidence
    from .reader import LIFECYCLE_LIMITS, build_hardware_result, frozen_context

    store = runs.store
    run = runs.read(run_id)
    snapshot = store.get("snapshot", run["snapshotId"])
    runs.verify_snapshot(snapshot)
    try:
        context = frozen_context(run, snapshot)
    except Problem:
        raise NativeUnsupported() from None
    lifecycle, hardware = evidence.lifecycle_root(store.root, run_id), evidence.hardware_root(store.root, run_id)
    files = {
        "lifecycleManifestDigest": (lifecycle / "manifest.json", LIFECYCLE_LIMITS["max_manifest_bytes"]),
        "hardwareManifestDigest": (hardware / "manifest.json", evidence.LIMITS.max_manifest_bytes),
        "captureDigest": (hardware / evidence.FILES["capture"][0], evidence.FILES["capture"][1]),
        "provenanceDigest": (hardware / evidence.FILES["provenance"][0], evidence.FILES["provenance"][1]),
    }
    before = {key: _observed(store.root, *spec) for key, spec in files.items()}
    try:
        result = build_hardware_result(run, snapshot, store.root)
    except Problem:
        # A known hardware run whose retained source names another identity, declares a schema version
        # this Studio cannot read (RTL_PROFILE_UNSUPPORTED) or exceeds its projection bound: its original
        # bytes cannot be interpreted, so the comparison is retained indeterminate with
        # NATIVE_SOURCE_INTEGRITY_INVALID (design §10 decision table), never refused as a bad request.
        result = None
    after = {key: _observed(store.root, *spec) for key, spec in files.items()}
    observed = {key: value[0] for key, value in after.items()}

    reasons = set()
    invalid = result is None or before != after or any(cond == "invalid" for _d, cond in after.values())
    unavailable = any(cond == "missing" for _d, cond in after.values())
    capture = provenance = None
    lc = hw = None
    if result is not None:
        lc, hw = result["sources"]
        invalid = invalid or "invalid" in (lc["integrity"], hw["integrity"])
        unavailable = unavailable or "unavailable" in (lc["availability"], hw["availability"])
        capture, provenance = result["capture"], result["provenance"]
        if capture is not None and capture["byteDigest"] != observed["captureDigest"]:
            invalid = True
        if provenance is not None and provenance["digest"] != observed["provenanceDigest"]:
            invalid = True
    if invalid:
        reasons.add("NATIVE_SOURCE_INTEGRITY_INVALID")
        integrity = "invalid"
    elif unavailable or capture is None or provenance is None:
        reasons.add("NATIVE_SOURCE_UNAVAILABLE")
        if capture is None:
            reasons.add("NATIVE_OBSERVATION_MISSING")
        integrity = "unavailable"
    else:
        integrity = "valid"
    availability = "available" if not unavailable and capture is not None and provenance is not None \
        and all(observed.values()) else "unavailable"
    completeness = "unknown"
    if integrity == "valid" and availability == "available":
        assessed = (lc["assessedStatus"], hw["assessedStatus"])
        if assessed == ("complete", "complete") and len(capture["data"]["snapshots"]) == 2:
            completeness = "complete"
        else:
            completeness = "partial"
            reasons.add("PARTIAL_COVERAGE")
    observations = {}
    if capture is not None and integrity != "invalid":
        observations = {item["phase"]: dict(item["raw"]) for item in capture["data"]["snapshots"]}
    pins = {
        "runId": run_id, "snapshotId": context["snapshotId"], "caseId": context["caseId"],
        "contractRef": context["contractRef"],
        "lifecycleSourceId": evidence.source_id("lifecycle", run_id),
        "hardwareSourceId": evidence.source_id("hardware-verification", run_id),
        "planDigest": context["planDigest"], "inputSemanticDigest": context["inputSemanticDigest"],
        # Manifest/capture/provenance pins only from reader-verified originals; never from changed bytes.
        "lifecycleManifestDigest": observed["lifecycleManifestDigest"] if lc and lc["integrity"] == "valid"
        and not invalid else None,
        "hardwareManifestDigest": observed["hardwareManifestDigest"] if hw and hw["integrity"] == "valid"
        and not invalid else None,
        "captureDigest": capture["byteDigest"] if capture is not None and not invalid else None,
        "provenanceDigest": provenance["digest"] if provenance is not None and not invalid else None,
        "firmwareDigest": context["firmwareDigest"], "modelDigest": context["modelDigest"],
        "installationDigest": context["installationDigest"], "rtlSourceDigest": context["rtlSourceDigest"],
        "functionalConfigDigest": context["functionalConfigDigest"],
    }
    return {
        "pins": pins, "observed": observed,
        "state": {"availability": availability, "integrity": integrity, "completeness": completeness,
                  "reasonCodes": sorted(reasons)},
        "observations": observations,
        "caseAssessment": result["caseAssessment"] if result is not None and integrity == "valid" else "indeterminate",
    }


# -- external source: the import view (record + fresh current) ----------------------------------

EXTERNAL_REASONS_AT_CREATION = {"CHANGED": "EXTERNAL_SOURCE_INTEGRITY_INVALID",
                                "INVALID": "EXTERNAL_SOURCE_INTEGRITY_INVALID",
                                "UNAVAILABLE": "EXTERNAL_SOURCE_UNAVAILABLE"}
EXTERNAL_REASONS_ON_RECHECK = {"CHANGED": "EXTERNAL_SOURCE_CHANGED",
                               "INVALID": "EXTERNAL_SOURCE_INTEGRITY_INVALID",
                               "UNAVAILABLE": "EXTERNAL_SOURCE_UNAVAILABLE"}


def external_source(view, mapping):
    record, current = view["record"], view["current"]
    report = record["report"]
    reasons = {mapping[code.split("_", 1)[1]] for code in current["reasonCodes"]}
    integrity = current["integrity"]
    completeness = record["assessment"]["completeness"] if integrity == "valid" else "unknown"
    if integrity == "valid" and completeness == "partial":
        reasons.add("PARTIAL_COVERAGE")
    elif integrity == "valid" and completeness == "unknown":
        reasons.add("COVERAGE_UNKNOWN")
    observations = {item["phase"]: dict(item["raw"]) for item in report["cases"]} if integrity == "valid" else {}
    pins = {"bundleId": record["bundleId"], "caseId": report["caseId"], "contractRef": report["contractRef"],
            "producer": report["producer"], "toolVersion": report["toolVersion"],
            "reportDigest": record["reportDigest"], "rawDigest": record["rawDigest"],
            "firmwareDigest": report["firmwareDigest"], "rtlSourceDigest": report["rtlSourceDigest"],
            "functionalConfigDigest": report["functionalConfigDigest"]}
    return {
        "pins": pins,
        "state": {"availability": current["availability"], "integrity": integrity, "completeness": completeness,
                  "reasonCodes": sorted(reasons)},
        "observations": observations,
        "caseAssessment": record["assessment"]["caseAssessment"] if integrity == "valid" else "indeterminate",
    }


# -- deterministic decision ------------------------------------------------------------------------

def _bounded(reasons):
    return sorted(set(reasons))[:MAX_REASONS]


def decide_row(mapping, fields, native, external):
    phase = mapping["phase"]
    sides = {"native": native, "external": external}
    observations = {side: facts["observations"].get(phase) for side, facts in sides.items()}
    values = {side: {name: (obs or {}).get(name) for name in fields} for side, obs in observations.items()}
    verdicts = {side: decode_verdict((obs or {}).get("verdictWord")) for side, obs in observations.items()}
    reasons = set()
    indeterminate = False
    for side, facts in sides.items():
        state = facts["state"]
        if (state["integrity"], state["availability"], state["completeness"]) != ("valid", "available", "complete"):
            indeterminate = True
            reasons.update(state["reasonCodes"])
        obs = observations[side]
        if state["integrity"] != "valid":
            continue  # the source-state reasons above already explain why no admitted pair exists
        if obs is None or any(values[side][name] is None for name in fields) or obs.get("verdictWord") is None:
            indeterminate = True
            reasons.add(side.upper() + "_OBSERVATION_MISSING")
        elif verdicts[side] == "unknown":
            indeterminate = True
            reasons.add("UNKNOWN_FIRMWARE_VERDICT")
    if any(native["pins"][key] is None for key, _code in COMPATIBILITY):
        indeterminate = True
        reasons.add("IDENTITY_UNAVAILABLE")
    if indeterminate:
        status, value_status = "indeterminate", "indeterminate"
    else:
        if native["pins"]["contractRef"] != external["pins"]["contractRef"]:
            reasons.add("CONTRACT_MISMATCH")
        if mapping["runCaseId"] != mapping["externalCaseId"]:
            reasons.add("CASE_MISMATCH")
        for key, code in COMPATIBILITY:
            if native["pins"][key] != external["pins"][key]:
                reasons.add(code)
        if reasons:
            status, value_status = "incompatible", "not-compared"
        else:
            value_status = None
            status = "equal-for-selected-functional-fields"
    rows = []
    for name in fields:
        if value_status is None:
            equal = values["native"][name] == values["external"][name]
            item_status = "equal" if equal else "different"
            if not equal:
                reasons.add("FIELD_DIFFERENCE")
        else:
            item_status = value_status
        rows.append({"name": name, "native": values["native"][name], "external": values["external"][name],
                     "status": item_status})
    if value_status is None:
        firmware_status = "equal" if verdicts["native"] == verdicts["external"] else "different"
        if firmware_status == "different":
            reasons.add("FIRMWARE_VERDICT_DIFFERENCE")
        if reasons:
            status = "different"
    else:
        firmware_status = value_status
    return {"mapping": dict(mapping), "status": status, "fields": rows,
            "firmwareVerdicts": {"native": verdicts["native"], "external": verdicts["external"],
                                 "status": firmware_status},
            "caseAssessments": {"native": native["caseAssessment"], "external": external["caseAssessment"]},
            "reasonCodes": _bounded(reasons)}


def decide(comparison_id, created_at, request, native, external):
    rows = [decide_row(mapping, request["fields"], native, external) for mapping in request["mappings"]]
    reasons = set()
    for row in rows:
        reasons.update(row["reasonCodes"])
    return {
        "schemaVersion": RECORD_SCHEMA, "comparisonId": comparison_id, "createdAt": created_at,
        "request": request, "requestDigest": H(C(request)),
        "sources": {"native": native["pins"], "external": external["pins"]},
        "sourceStates": {"native": native["state"], "external": external["state"]},
        "overallStatus": min((row["status"] for row in rows), key=STATUS_ORDER.index),
        "rows": rows, "qualification": dict(QUALIFICATION), "reasonCodes": _bounded(reasons),
    }


# -- current integrity against the original pins -------------------------------------------------

def native_current(runs, pins):
    unavailable = {"availability": "unavailable", "integrity": "unavailable", "completeness": "unknown",
                   "reasonCodes": ["NATIVE_SOURCE_UNAVAILABLE"]}
    try:
        fresh = native_source(runs, pins["runId"])
    except Problem as error:
        if error.status == 404:
            return unavailable
        return {"availability": "unavailable", "integrity": "invalid", "completeness": "unknown",
                "reasonCodes": ["NATIVE_SOURCE_INTEGRITY_INVALID"]}
    except NativeUnsupported:
        return {"availability": "unavailable", "integrity": "invalid", "completeness": "unknown",
                "reasonCodes": ["NATIVE_SOURCE_INTEGRITY_INVALID"]}
    state = dict(fresh["state"])
    changed = not_pinned = vanished = False
    for key in PINNED_FILES:
        original, observed = pins[key], fresh["observed"][key]
        if original is not None and observed is not None and observed != original:
            changed = True
        elif original is not None and observed is None:
            vanished = True
        elif original is None and observed is not None:
            not_pinned = True
    if any(fresh["pins"][key] != pins[key] for key in IDENTITY_PINS):
        changed = True
    reasons = set(state["reasonCodes"]) | ({"NATIVE_SOURCE_UNAVAILABLE"} if vanished else set())
    if changed:
        reasons = {"NATIVE_SOURCE_CHANGED"} | ({"NATIVE_SOURCE_UNAVAILABLE"} if vanished else set())
        state.update(integrity="invalid", completeness="unknown")
    elif not_pinned:
        reasons = {"SOURCE_NOT_PINNED"} | (reasons - {"PARTIAL_COVERAGE", "COVERAGE_UNKNOWN"})
        if state["integrity"] == "valid":
            state["integrity"] = "unavailable"
        state["completeness"] = "unknown"
    state["reasonCodes"] = _bounded(reasons)
    return state


def external_current(imports, pins):
    try:
        view = imports.view(pins["bundleId"])
    except Problem as error:
        if error.status == 404:
            return {"availability": "unavailable", "integrity": "unavailable", "completeness": "unknown",
                    "reasonCodes": ["EXTERNAL_SOURCE_UNAVAILABLE"]}
        return {"availability": "unavailable", "integrity": "invalid", "completeness": "unknown",
                "reasonCodes": ["EXTERNAL_SOURCE_INTEGRITY_INVALID"]}
    facts = external_source(view, EXTERNAL_REASONS_ON_RECHECK)
    state = facts["state"]
    if any(facts["pins"][key] != pins[key] for key in pins):
        state = {"availability": state["availability"], "integrity": "invalid", "completeness": "unknown",
                 "reasonCodes": ["EXTERNAL_SOURCE_CHANGED"]}
    return state


def current_projection(runs, imports, record):
    sources = {"native": native_current(runs, record["sources"]["native"]),
               "external": external_current(imports, record["sources"]["external"])}
    integrities = [state["integrity"] for state in sources.values()]
    integrity = "invalid" if "invalid" in integrities else "unavailable" if "unavailable" in integrities else "valid"
    reasons = set()
    for state in sources.values():
        reasons.update(state["reasonCodes"])
    if integrity == "valid":
        reasons.update(record["reasonCodes"])
    return {"checkedAt": now_timestamp(), "integrity": integrity,
            "status": record["overallStatus"] if integrity == "valid" else "indeterminate",
            "sources": sources, "reasonCodes": _bounded(reasons)}


# -- stored history --------------------------------------------------------------------------------

def verify_stored(comparison_id, stored):
    if type(stored) is not dict:
        raise problem("HARDWARE_COMPARISON_RECORD_INVALID")
    record = stored.get("record")
    for value, expected in ((stored.get("schemaVersion"), STORAGE_SCHEMA),
                            (record.get("schemaVersion") if isinstance(record, dict) else None, RECORD_SCHEMA)):
        if isinstance(value, str) and value != expected:
            raise problem("HARDWARE_COMPARISON_UNSUPPORTED")
    try:
        StoredHardwareComparison.model_validate(stored, strict=True)
    except ValidationError:
        raise problem("HARDWARE_COMPARISON_RECORD_INVALID") from None
    if (record["comparisonId"] != comparison_id or len(C(stored)) > MAX_STORAGE_BYTES
            or stored["recordDigest"] != H(C(record)) or record["requestDigest"] != H(C(record["request"]))
            or record["qualification"] != QUALIFICATION):
        raise problem("HARDWARE_COMPARISON_RECORD_INVALID")
    return record


class HardwareComparisons:
    def __init__(self, store, runs):
        self.store, self.runs = store, runs
        self.imports = HardwareEvidenceImports(store)

    def view(self, comparison_id):
        try:
            stored = self.store.get(KIND, comparison_id)
        except ValueError:
            raise problem("HARDWARE_COMPARISON_RECORD_INVALID") from None
        record = verify_stored(comparison_id, stored)
        view = {"schemaVersion": VIEW_SCHEMA, "recordDigest": stored["recordDigest"], "record": record,
                "current": current_projection(self.runs, self.imports, record)}
        HardwareComparisonView.model_validate(view, strict=True)
        if len(C(view)) > MAX_VIEW_BYTES:
            raise problem("RTL_LIMIT_EXCEEDED")
        return view

    def _replayed(self, principal, key, request):
        """Existing idempotency reference for this exact request, before any source is read.

        Same scope/fingerprint rules as Store.idempotent (which re-checks atomically on insert). Sources
        are not resolved inside that write transaction because the run reader opens its own Store
        transactions; resolving them there would self-deadlock on the SQLite write lock.
        """
        if not key or len(key) > 128:
            raise Problem("IDEMPOTENCY_REQUIRED", "Supply an Idempotency-Key of at most 128 characters.", 428)
        with self.store.tx() as db:
            row = db.execute("SELECT fingerprint,result FROM idempotency WHERE scope=? AND key=?",
                             (principal + ":" + ROUTE, key)).fetchone()
        if row is None:
            return None
        if row[0] != digest(request):
            raise Problem("IDEMPOTENCY_CONFLICT", "This key already identifies a different request.", 409)
        return json.loads(row[1])

    def _finish(self, reference, created):
        if not isinstance(reference, dict) or set(reference) != {"comparisonId", "recordDigest"}:
            raise problem("HARDWARE_COMPARISON_RECORD_INVALID")
        view = self.view(reference["comparisonId"])
        if view["recordDigest"] != reference["recordDigest"]:
            raise problem("HARDWARE_COMPARISON_RECORD_INVALID")
        return view, created

    def create(self, principal, key, body: bytes):
        request = admit_request(body)
        # An identical retry returns the stored original with a freshly rechecked current projection
        # (200) even when a source has since become unresolvable; sources are read only for new records.
        replayed = self._replayed(principal, key, request)
        if replayed is not None:
            return self._finish(replayed, False)
        # Both sources must exist (404 otherwise); malformed import history fails selection (409/422).
        try:
            native = native_source(self.runs, request["runId"])
        except NativeUnsupported:
            raise problem("HARDWARE_COMPARISON_UNSUPPORTED") from None
        external = external_source(self.imports.view(request["bundleId"]), EXTERNAL_REASONS_AT_CREATION)
        for mapping in request["mappings"]:
            if (mapping["runCaseId"] != native["pins"]["caseId"]
                    or mapping["externalCaseId"] != external["pins"]["caseId"]):
                raise problem("HARDWARE_COMPARISON_UNSUPPORTED")

        def record(db):
            count = db.execute("SELECT COUNT(*) FROM records WHERE kind=?", (KIND,)).fetchone()[0]
            if count >= MAX_COMPARISONS:
                raise problem("RTL_LIMIT_EXCEEDED")
            comparison_id = uid("hwcmp-")
            decision = decide(comparison_id, now_timestamp(), request, native, external)
            stored = {"schemaVersion": STORAGE_SCHEMA, "recordDigest": H(C(decision)), "record": decision}
            if len(C(stored)) > MAX_STORAGE_BYTES:
                raise problem("RTL_LIMIT_EXCEEDED")
            verify_stored(comparison_id, stored)
            self.store.put(KIND, comparison_id, stored, db)
            return {"comparisonId": comparison_id, "recordDigest": stored["recordDigest"]}

        reference, created = self.store.idempotent(principal, ROUTE, key, request, record)
        return self._finish(reference, created)
