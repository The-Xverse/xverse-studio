"""Read-only RTL hardware verification projections.

STV-T002: the pre-run original enrolled build receipt / source provenance read
(platform 024 enrollment-authoring.md section 3). It requires no project, snapshot, run,
permit or evidence store, and never returns executable bytes, the trust file or host paths.
STV-T006: the typed `xverse.hardware-result/1.0` reducer and the read-only run projection over the
two original public Argus sources (Maestro lifecycle and provider hardware verification). It reads
retained original bytes only; it never contacts the simulator, re-enrolls, re-renders or writes.
"""

from __future__ import annotations

import base64
import hashlib
import os as _os
import re
import stat as _stat

from pydantic import ValidationError

from xverse_studio.storage.core import Problem, canonical
from .models import (
    ARTIFACT_SCHEMA_VERSION,
    ENROLLMENT_ID_PATTERN,
    DIGEST_PATTERN,
    FILE_NAMES,
    MAX_ARTIFACT_ENVELOPE_BYTES,
    EnrollmentArtifactResponse,
    MAX_RESULT_BYTES,
    REASON_CODES,
    RESULT_SCHEMA_VERSION,
    STOP_REASONS,
    HardwareResult,
)

PROVIDER_ID = "renode.verilator"
QUERY_FIELD = "enrollmentSetDigest"
STATUS = {
    "REQUEST_INVALID": 422,
    "RTL_ARTIFACT_UNAVAILABLE": 404,
    "RTL_INSTALLATION_CHANGED": 409,
    "RTL_ARTIFACT_MISMATCH": 409,
    "RTL_LIMIT_EXCEEDED": 413,
}
MESSAGES = {
    "REQUEST_INVALID": "Request exactly one enrolled build receipt or source provenance with the current enrollmentSetDigest.",
    "RTL_ARTIFACT_UNAVAILABLE": "No host-enrolled reference build member with this identity is available. Enroll the reference bundle on this host.",
    "RTL_INSTALLATION_CHANGED": "The host enrollment changed or this enrollment set is stale. Refresh enrolled builds; a changed enrollment requires native host re-enrollment.",
    "RTL_ARTIFACT_MISMATCH": "The retained enrolled member no longer matches its admitted identity. Repair the native host enrollment.",
    "RTL_LIMIT_EXCEEDED": "The enrolled member exceeds its bounded read envelope.",
}


def problem(code):
    return Problem(code, MESSAGES[code], STATUS[code])


def request_selection(enrollment_id, artifact_kind, query_items):
    """Closed path/query grammar: one enrollmentSetDigest, nothing else."""
    query_items = list(query_items)
    if (not isinstance(enrollment_id, str) or re.fullmatch(ENROLLMENT_ID_PATTERN, enrollment_id) is None
            or artifact_kind not in FILE_NAMES or len(query_items) != 1 or query_items[0][0] != QUERY_FIELD
            or re.fullmatch(DIGEST_PATTERN, query_items[0][1]) is None):
        raise problem("REQUEST_INVALID")
    return enrollment_id, artifact_kind, query_items[0][1]


def installed_enrollment(binding):
    """The frozen enrollment held by the installed provider binding, if any."""
    from xverse_studio.providers.renode_verilator.enrollment import Enrollment

    enrollment = getattr(binding, "enrollment", None)
    return enrollment if isinstance(enrollment, Enrollment) else None


def read_enrollment_artifact(binding, enrollment_id, artifact_kind, query_items):
    enrollment_id, artifact_kind, set_digest = request_selection(enrollment_id, artifact_kind, query_items)
    enrollment = installed_enrollment(binding)
    if enrollment is None:
        raise problem("RTL_ARTIFACT_UNAVAILABLE")
    from xverse_studio.providers.renode_verilator.installation import InstallationError

    try:
        reference, data = enrollment.read_original_member(enrollment_id, artifact_kind, set_digest)
    except InstallationError as error:
        raise problem(error.code if error.code in STATUS else "RTL_ARTIFACT_MISMATCH") from None
    envelope = {
        "schemaVersion": ARTIFACT_SCHEMA_VERSION,
        "providerId": PROVIDER_ID,
        "enrollmentId": enrollment_id,
        "enrollmentSetDigest": set_digest,
        "artifactKind": artifact_kind,
        "artifact": {**reference, "fileName": FILE_NAMES[artifact_kind], "mediaType": "application/json"},
        "encoding": "base64",
        "contentBase64": base64.b64encode(data).decode("ascii"),
    }
    if len(canonical(envelope).encode("utf-8")) > MAX_ARTIFACT_ENVELOPE_BYTES:
        raise problem("RTL_LIMIT_EXCEEDED")
    try:
        EnrollmentArtifactResponse.model_validate(envelope)
    except ValidationError:
        raise problem("RTL_LIMIT_EXCEEDED" if len(data) > reference["sizeBytes"] else "RTL_ARTIFACT_MISMATCH") from None
    return envelope


# ===================================================================================
# STV-T006 — typed hardware result: pure reducer and read-only run projection
# ===================================================================================

CONTRACT_REF = "urn:xverse:verification:m55-apb3-reference:v1"
EXPECTED_OUTCOMES = {"poll-and-irq": "firmware-pass", "irq-disconnected": "missing-irq-failure"}
# Fixed reference oracles (0x600d600d / 0xbad00008 / 0x23456789); never overridable by a request.
ORACLES = {
    "poll-and-irq": {"verdictWord": 0x600D600D, "irqCount": 1, "mailboxResult": 0x23456789, "stage": 8,
                     "ipStatus": 2, "ipResult": 0x23456789, "pending": 0},
    "irq-disconnected": {"verdictWord": 0xBAD00008, "irqCount": 0, "mailboxResult": 1, "stage": 6,
                         "ipStatus": 2, "ipResult": 0x23456789, "pending": 1},
}
RAW_FIELDS = ("verdictWord", "irqCount", "mailboxResult", "stage", "ipStatus", "ipResult", "pending")
IDENTITY_FIELDS = ("runId", "snapshotId", "planDigest", "inputSemanticDigest", "installationDigest",
                   "firmwareDigest", "modelDigest", "caseId", "contractRef")
RESULT_STATUS = {"RTL_ARTIFACT_UNAVAILABLE": 404, "RTL_ARTIFACT_MISMATCH": 409, "RTL_PROFILE_UNSUPPORTED": 422,
                 "RTL_LIMIT_EXCEEDED": 413}
RESULT_MESSAGES = {
    "RTL_ARTIFACT_UNAVAILABLE": "This run's provider has no admitted typed hardware result.",
    "RTL_ARTIFACT_MISMATCH": "A retained evidence source for this run names another run, plan or provider "
                             "identity, or its root was replaced. The original records are preserved.",
    "RTL_PROFILE_UNSUPPORTED": "The retained hardware evidence declares a schema version this Studio cannot read.",
    "RTL_LIMIT_EXCEEDED": "The hardware result exceeds its 64 KiB projection bound.",
}
# Same bounded reader budget as the existing /platform lifecycle reader.
LIFECYCLE_LIMITS = dict(max_event_bytes=16 * 1024, max_events=4096, max_id_length=128, max_text_length=2048,
                        max_payload_bytes=4096, max_artifacts=64, max_obligations=64, max_diagnostic_count=128,
                        max_manifest_bytes=1024 * 1024, max_causal_index_entries=4096, max_read_records=4096)
# Completeness facts, not integrity failures, when the bytes themselves verified.
COMPLETENESS_CODES = ("ARGUS2-CAUSAL-UNRESOLVED", "ARGUS2-LOSS-KNOWN-DROP", "ARGUS2-LOSS-DEGRADED-INTERVAL",
                      "ARGUS2-LOSS-INVALID-INTERVAL")
RESULT_LIMITATIONS = (
    "Reference-only M55/APB3 contract; no other SoC, user IP, cycle accuracy or Palladium equivalence.",
    "Firmware verdict, case assessment, lifecycle, cleanup and each source's integrity are independent facts; "
    "delivery acceptance also requires completed execution, released cleanup and valid complete sources.",
    "Requested virtual durations are requests, not observed timestamps; no RTL cycle or cross-domain clock "
    "mapping is claimed.",
    "The public OwnedChild handle exposes no process exit code.",
)


def result_problem(code):
    return Problem(code, RESULT_MESSAGES[code], RESULT_STATUS[code])


# -- pure reducer -----------------------------------------------------------------------------

def decode_verdict(word):
    """Exactly 0x600d600d is pass; 0xbad0_0000 family is fail; anything else is unknown."""
    if type(word) is not int or not 0 <= word <= 0xFFFFFFFF:
        return "unknown"
    if word == 0x600D600D:
        return "pass"
    if word & 0xFFF00000 == 0xBAD00000:
        return "fail"
    return "unknown"


def firmware_verdict(snapshots):
    """Run-level verdict over both verified snapshots (fail wins; pass only when both pass)."""
    verdicts = [decode_verdict(item["raw"]["verdictWord"]) for item in snapshots]
    if "fail" in verdicts:
        return "fail"
    return "pass" if len(verdicts) == 2 and all(v == "pass" for v in verdicts) else "unknown"


def assess_case(case_id, snapshots):
    """Every defined expected field in both phases; complete equal -> pass, complete unequal -> fail."""
    oracle = ORACLES[case_id]
    if len(snapshots) != 2 or any(set(item.get("raw", {})) != set(RAW_FIELDS) for item in snapshots):
        return "indeterminate"
    return "pass" if all(item["raw"][name] == oracle[name] for item in snapshots for name in RAW_FIELDS) else "fail"


def reduce_capture(case_id, state, data=None):
    """`state` is verified | missing | unavailable | invalid | malformed.

    Returns (firmwareVerdict, caseAssessment, reasonCodes). An invalid or unavailable original capture
    is indeterminate, a decoding failure is error; neither is ever PASS.
    """
    if state == "verified":
        verdict = firmware_verdict(data["snapshots"])
        assessment = assess_case(case_id, data["snapshots"])
        codes = []
        if verdict == "fail" and EXPECTED_OUTCOMES[case_id] == "firmware-pass":
            codes.append("RTL_FIRMWARE_FAILED")
        if assessment == "fail":
            codes.append("RTL_OBSERVATION_MISMATCH")
        return verdict, assessment, codes
    if state == "malformed":
        return "unknown", "error", ["RTL_RESULT_INVALID"]
    if state == "invalid":
        return "unknown", "indeterminate", ["RTL_RESULT_IDENTITY_MISMATCH"]
    if state == "unavailable":
        return "unknown", "indeterminate", ["RTL_ARTIFACT_UNAVAILABLE"]
    return "unknown", "indeterminate", []


# -- frozen context -----------------------------------------------------------------------------

def frozen_context(run, snapshot):
    """Exact identities from the integrity-checked frozen snapshot; 404 when not this result contract."""
    from xverse_studio.providers.renode_verilator.evidence import functional_config_digest

    try:
        identity = snapshot["providerIdentity"]
        extension = identity["hardwareVerification"]
        configuration = snapshot["configuration"]
        effective = configuration["effectiveConfiguration"]
        profile = effective["profile"]
        bindings = {item["id"]: item["sha256"] for item in effective["artifactBindings"]}
        if (run.get("providerId") != PROVIDER_ID or identity.get("providerId") != PROVIDER_ID
                or configuration.get("providerId") != PROVIDER_ID
                or extension.get("resultSchema") != RESULT_SCHEMA_VERSION
                or CONTRACT_REF not in extension.get("contractRefs", ())
                or configuration.get("contractRef") != CONTRACT_REF or profile.get("caseId") not in ORACLES):
            raise ValueError()
        [build] = [item for item in extension["enrolledBuilds"]
                   if item["enrollmentId"] == configuration["enrollmentId"]]
        context = {
            "runId": run["runId"], "snapshotId": snapshot["snapshotId"], "caseId": profile["caseId"],
            "contractRef": CONTRACT_REF, "planDigest": snapshot["planDigest"],
            "inputSemanticDigest": snapshot["semanticDigest"], "firmwareDigest": bindings["firmware"],
            "modelDigest": bindings["model"], "buildReceiptDigest": bindings["receipt"],
            "installationDigest": configuration["installationDigest"],
            "implementationDigest": configuration["implementationDigest"],
            "rtlSourceDigest": build["rtlSourceDigest"],
            "sourceProvenanceDigest": build["sourceProvenance"]["sha256"],
            "functionalConfigDigest": functional_config_digest(profile),
            "referenceRevision": build["sourceRevision"],
            "traceFormat": (profile.get("trace") or {}).get("format"),
        }
    except (KeyError, TypeError, ValueError, AttributeError):
        raise result_problem("RTL_ARTIFACT_UNAVAILABLE") from None
    if any(not isinstance(context[key], str) for key in context if key != "traceFormat"):
        raise result_problem("RTL_ARTIFACT_UNAVAILABLE")
    return context


# -- original source reads ---------------------------------------------------------------------

def _read_source(root, limits):
    """(available, reader) through public `EvidenceStore.read_run`; 409 if the root was replaced."""
    from xverse.argus import EvidenceStore

    try:
        info = _os.lstat(root)
    except FileNotFoundError:
        return False, None
    except OSError:
        return False, None
    if not _stat.S_ISDIR(info.st_mode):
        raise result_problem("RTL_ARTIFACT_MISMATCH")
    try:
        reader = EvidenceStore.read_run(root, limits=limits)
    except OSError:
        return False, None
    if _os.lstat(root).st_ino != info.st_ino:
        raise result_problem("RTL_ARTIFACT_MISMATCH")
    return True, reader


def _source_projection(role, run_id, available, reader, plan_digest, root):
    from xverse_studio.providers.renode_verilator.evidence import source_id

    projection = {"sourceId": source_id(role, run_id), "role": role, "availability": "unavailable",
                  "integrity": "unavailable", "recordedStatus": None, "assessedStatus": None}
    if not available:
        return projection, None
    manifest = reader.manifest
    codes = {item.code for item in reader.diagnostics}
    if not manifest:
        try:
            retained = bool(_os.listdir(root))
        except OSError:
            retained = False
        if not retained and codes and all(code.startswith("ARGUS2-MISSING") for code in codes):
            return projection, None  # an empty root: nothing was ever published there
        # Retained members without a readable manifest: damaged, never silently "not yet written".
        projection.update(availability="available", integrity="invalid", assessedStatus="incomplete")
        return projection, None
    plan = (manifest.get("plan") or {}).get("semanticDigest") or {}
    if manifest.get("runId") != run_id or plan.get("algorithm") != "sha256" or (
            "sha256:" + str(plan.get("value"))) != plan_digest:
        raise result_problem("RTL_ARTIFACT_MISMATCH")
    recorded = reader.recorded_evidence_status
    assessed = reader.assessed_evidence_status
    projection.update(
        availability="available",
        integrity="invalid" if codes - set(COMPLETENESS_CODES) else "valid",
        recordedStatus=recorded if recorded in ("complete", "incomplete", "unassessed") else None,
        assessedStatus=assessed if assessed in ("complete", "incomplete") else None)
    return projection, manifest


def _retained_bytes(root, name, limit, entry):
    """Original retained member bytes, only if they equal the manifest's recorded size and digest."""
    from xverse_studio.security.managed_io import SafeIOError, read_bounded

    if not isinstance(entry, dict) or type(entry.get("bytes")) is not int or not isinstance(entry.get("sha256"), str):
        return None
    try:
        data = read_bounded(root, root / name, limit)
    except (SafeIOError, OSError):
        return None
    if len(data) != entry["bytes"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
        return None
    return data


def _hardware_facts(root, reader, manifest, context):
    """Closed annotations and their artifact facts; ('invalid', reason) on any disagreement."""
    from xverse_studio.providers.renode_verilator import evidence

    facts = {"artifacts": {}, "reasonCodes": [], "stages": [], "control": None, "invalid": None}
    records = reader.records()
    expected = {"runId": context["runId"], "snapshotId": context["snapshotId"], "planDigest": context["planDigest"],
                "inputSemanticDigest": context["inputSemanticDigest"], "contractRef": CONTRACT_REF,
                "providerId": PROVIDER_ID, "implementationDigest": context["implementationDigest"],
                "installationDigest": context["installationDigest"]}
    final_artifacts = []
    for index, record in enumerate(records, start=1):
        extensions = record.get("extensions")
        extension = extensions.get(evidence.NAMESPACE) if isinstance(extensions, dict) else None
        if isinstance(extension, dict) and "version" in extension and extension["version"] != evidence.EXTENSION_VERSION:
            raise result_problem("RTL_PROFILE_UNSUPPORTED")
        if (record.get("eventKind") != "annotation" or record.get("producerId") != evidence.PRODUCER_ID
                or record.get("producerSequence") != index or record.get("eventId") != f"hw-event-{index}"
                or not isinstance(extensions, dict) or set(extensions) != {evidence.NAMESPACE}
                or "correlationId" in record or "causationId" in record):
            facts["invalid"] = "ANNOTATION_ENVELOPE"
            return facts
        try:
            evidence.validate_extension(extension)
        except ValueError as error:
            facts["invalid"] = str(error)
            return facts
        if any(extension[key] != value for key, value in expected.items()):
            raise result_problem("RTL_ARTIFACT_MISMATCH")
        facts["stages"].append(extension["stage"])
        final_artifacts = extension["artifacts"]
        if extension["controlOperationId"] is not None:
            facts["control"] = (extension["controlOperationId"], extension["controlObservedElapsedNs"])
        if extension["stage"] == "run-finalized":
            facts["reasonCodes"] = list(extension["reasonCodes"])
        facts["captureDigest"], facts["provenanceDigest"] = extension["captureDigest"], extension["provenanceDigest"]
    stages = facts["stages"]
    order = ["initialized", *(["control-observed"] if stages[1:2] == ["control-observed"] else []),
             "capture-retained", "run-finalized"]
    if stages != order[:len(stages)]:
        facts["invalid"] = "ANNOTATION_STAGES"
        return facts
    entries = {entry.get("path"): entry for entry in manifest.get("artifacts") or [] if isinstance(entry, dict)}
    roles = {}
    for item in final_artifacts:
        name, limit = evidence.FILES.get(item["role"], (None, 0))
        entry = entries.get(name)
        if (name is None or item["role"] in roles or entry is None
                or "sha256:" + str(entry.get("sha256")) != item["sha256"] or entry.get("bytes") != item["sizeBytes"]
                or item["artifactId"] != evidence.artifact_id(context["runId"], name, item["sha256"])):
            facts["invalid"] = "ARTIFACT_FACTS"
            return facts
        roles[item["role"]] = {**item, "name": name, "limit": limit, "entry": entry}
    if set(entries) - {evidence.FILES[role][0] for role in roles}:
        facts["invalid"] = "ARTIFACT_UNANNOTATED"
        return facts
    if (facts.get("captureDigest") != (roles["capture"]["sha256"] if "capture" in roles else None)
            or facts.get("provenanceDigest") != (roles["provenance"]["sha256"] if "provenance" in roles else None)):
        facts["invalid"] = "ARTIFACT_DIGESTS"
        return facts
    facts["artifacts"] = roles
    return facts


def _provenance_projection(root, roles, context):
    """Verified retained provenance.json projected with artifact IDs; None if any check fails."""
    from xverse_studio.providers.renode_verilator.evidence import FILES
    from xverse_studio.providers.renode_verilator.installation import InstallationError, strict_json
    from .models import HardwareClocks, HardwareProvenance

    if not {"provenance", "build-receipt", "source-provenance"} <= set(roles):
        return None, None
    member = roles["provenance"]
    data = _retained_bytes(root, member["name"], member["limit"], member["entry"])
    if data is None:
        return None, "PROVENANCE_UNAVAILABLE"
    try:
        value = strict_json(data, FILES["provenance"][1], "RETAINED_PROVENANCE")
    except InstallationError:
        return None, "PROVENANCE_MALFORMED"
    keys = {"schemaVersion", "runId", "snapshotId", "contractRef", "provider", "baselines", "build", "tools",
            "artifacts", "generatedScriptDigest", "clocks", "limitations", "launchDigest"}
    if type(value) is not dict or set(value) != keys:
        return None, "PROVENANCE_FIELDS"
    if value["schemaVersion"] != "xverse.hardware-provenance/1.0":
        raise result_problem("RTL_PROFILE_UNSUPPORTED")
    references = {}
    for key, role in (("receipt", "build-receipt"), ("sourceProvenance", "source-provenance")):
        pin = value["build"].get(key) if isinstance(value["build"], dict) else None
        retained = roles[role]
        if (not isinstance(pin, dict) or set(pin) != {"path", "sizeBytes", "sha256"}
                or pin["path"] != FILES[role][0] or type(pin["sizeBytes"]) is not int
                or pin["sizeBytes"] != retained["sizeBytes"] or pin["sha256"] != retained["sha256"]
                or _retained_bytes(root, retained["name"], retained["limit"], retained["entry"]) is None):
            return None, "PROVENANCE_BUILD_MEMBER"
        references[key] = {"artifactId": retained["artifactId"], "sizeBytes": pin["sizeBytes"], "sha256": pin["sha256"]}
    if not isinstance(value["build"], dict) or set(value["build"]) != {"receipt", "sourceProvenance"}:
        return None, "PROVENANCE_BUILD_MEMBER"
    artifacts = value["artifacts"]
    expected = {key: context[key] for key in ("firmwareDigest", "modelDigest", "installationDigest", "rtlSourceDigest",
                                              "functionalConfigDigest", "buildReceiptDigest",
                                              "sourceProvenanceDigest")}
    if (value["runId"] != context["runId"] or value["snapshotId"] != context["snapshotId"]
            or value["contractRef"] != CONTRACT_REF or artifacts != expected
            or references["receipt"]["sha256"] != expected["buildReceiptDigest"]
            or references["sourceProvenance"]["sha256"] != expected["sourceProvenanceDigest"]
            or not isinstance(value["provider"], dict)
            or value["provider"].get("implementationDigest") != context["implementationDigest"]):
        return None, "PROVENANCE_IDENTITY"
    tools = value["tools"]
    limitations = value["limitations"]
    if (type(tools) is not list or len({item.get("name") for item in tools if isinstance(item, dict)}) != len(tools)
            or type(limitations) is not list or len(limitations) > 16
            or any(type(item) is not str or not 1 <= len(item) <= 256 for item in limitations)):
        return None, "PROVENANCE_FIELDS"
    projection = {"artifactId": member["artifactId"], "digest": member["sha256"], "provider": value["provider"],
                  "baselines": value["baselines"], "build": references, "tools": tools,
                  "generatedScriptDigest": value["generatedScriptDigest"], "launchDigest": value["launchDigest"]}
    try:
        HardwareProvenance.model_validate(projection, strict=True)
        HardwareClocks.model_validate(value["clocks"], strict=True)
    except ValidationError:
        return None, "PROVENANCE_SCHEMA"
    return (projection, value["clocks"]), None


def _capture_state(root, roles, context, execution, lifecycle_codes):
    """(state, data, byteDigest) from the retained original bytes and the provider's own record."""
    from xverse_studio.providers.renode_verilator.execution import RunFailure, parse_capture

    if "capture" not in roles:
        recorded = execution.get("capture") if isinstance(execution, dict) else None
        if "RTL_RESULT_INVALID" in lifecycle_codes or (isinstance(recorded, dict)
                                                       and recorded.get("code") == "RTL_RESULT_INVALID"):
            return "malformed", None, None
        return "missing", None, None
    member = roles["capture"]
    data = _retained_bytes(root, member["name"], member["limit"], member["entry"])
    if data is None:
        return "unavailable", None, None
    try:
        value = parse_capture(data)
    except RunFailure:
        return "malformed", None, None
    if any(value[key] != context[key] for key in IDENTITY_FIELDS):
        return "invalid", None, None
    recorded = execution.get("capture") if isinstance(execution, dict) else None
    if isinstance(recorded, dict):
        # The provider verified the fresh captureNonce against its ready marker at runtime.
        if recorded.get("byteDigest") != member["sha256"]:
            return "invalid", None, None
        if recorded.get("status") != "verified":
            return ("malformed" if recorded.get("code") == "RTL_RESULT_INVALID" else "invalid"), None, None
    return "verified", value, member["sha256"]


# -- STV-T007 round 3: the complete run-record binding table ------------------------------------------
#
# The provider's Studio run record (`runtimeStatus.execution`, kept outside the hardware Argus root) and the
# frozen snapshot pin what the hardware source must hold. Any violation makes the whole hardware source
# integrity-invalid (RTL_ARTIFACT_UNAVAILABLE), so the result says invalid and every download is 409.
#
# | Member / group | Required present when | Bytes / fields bound to |
# | --- | --- | --- |
# | capture.json | hardwareEvidence.state complete and execution.capture.byteDigest set | execution.capture.byteDigest; run identity unless the provider recorded it invalid (capture_disagrees) |
# | provenance group (provenance.json, build-receipt.json, reference-provenance.json) | hardwareEvidence.provenance == "retained" (state complete) | receipt/source-provenance digests (snapshot); provenance runId/snapshotId/contract/provider/artifacts (snapshot); generatedScriptDigest and launchDigest (execution); tools == the retained receipt's tools; baselines.reference == the enrolled build's sourceRevision; clocks.requestedVirtual/host constants; clocks.rtl and limitations == the derivation from the verified trace |
# | trace-status.json, trace.vcd | profile trace vcd and execution.trace records them | execution.trace.statusDigest / traceDigest, status runId/nonce/size, VCD header (trace_projection) |
# | exact retained set | hardwareEvidence.artifacts recorded (runs settled by this Studio) | every role, sha256 and sizeBytes equal; nothing more, nothing less |
# | finalized root | hardwareEvidence.state is complete/incomplete | manifest writerState closed only then, and its evidenceStatus equals the recorded state |
# | anything else | never | trace members on a trace-off run, a member the record says was not retained, or any file in the root other than manifest.json, the event stream and indexed artifacts |
#
# Residual (out of scope): the run record lives in the same data root (studio.sqlite / run state). An actor
# who can rewrite the run record consistently as well can defeat every binding. Fields nothing records
# (provenance baselines.platform/studio and clocks.host.finalObservationValue) are bound only through the
# recorded provenance digest of hardwareEvidence.artifacts, which older runs do not carry.

PROVENANCE_GROUP = ("provenance", "build-receipt", "source-provenance")
# Provider-recorded hardwareEvidence states that settled a finalized root (writer.finalize evidence status).
SETTLED_SOURCE_STATES = ("complete", "incomplete")


def _expected_rtl(context, trace):
    """(rtl clock, limitations) that the provider derives from the verified trace (evidence.trace_members)."""
    from xverse_studio.providers.renode_verilator import evidence

    if context.get("traceFormat") != "vcd":
        rtl_trace = None
    elif trace.get("status") in ("complete", "partial"):
        rtl_trace = {"lastCycle": trace["lastCycle"], "vcdTimescale": "1 ns"}
    else:
        rtl_trace = {"lastCycle": None, "vcdTimescale": None}
    return {**evidence.RTL_CLOCK, **(rtl_trace or {})}, list(evidence.trace_limitations(rtl_trace))


def _provenance_pins(root, roles, context, execution, trace):
    """Field-level pins of a retained provenance.json; returns violation tokens."""
    from xverse_studio.providers.renode_verilator import evidence
    from xverse_studio.providers.renode_verilator.installation import (PROVIDER_VERSION, InstallationError,
                                                                        strict_json)

    member, receipt_member = roles["provenance"], roles.get("build-receipt")
    data = _retained_bytes(root, member["name"], member["limit"], member["entry"])
    receipt = (_retained_bytes(root, receipt_member["name"], receipt_member["limit"], receipt_member["entry"])
               if receipt_member else None)
    try:
        value = strict_json(data, evidence.FILES["provenance"][1], "RETAINED_PROVENANCE") if data else None
        tools = evidence._tools(strict_json(receipt, evidence.FILES["build-receipt"][1], "RETAINED_RECEIPT")) \
            if receipt else None
    except (InstallationError, evidence.HardwareEvidenceError):
        return ["PROVENANCE_UNREADABLE"]
    if type(value) is not dict or type(value.get("clocks")) is not dict:
        return ["PROVENANCE_UNREADABLE"]
    rtl, limitations = _expected_rtl(context, trace)
    clocks = value["clocks"]
    host = clocks.get("host") if isinstance(clocks.get("host"), dict) else {}
    checks = {
        "PROVENANCE_GENERATED_SCRIPT": value.get("generatedScriptDigest") == execution.get("generatedScriptDigest"),
        "PROVENANCE_LAUNCH": value.get("launchDigest") == execution.get("launchDigest"),
        "PROVENANCE_TOOLS": tools is not None and value.get("tools") == tools,
        "PROVENANCE_REFERENCE_BASELINE": (value.get("baselines") or {}).get("reference")
        == {"revision": context["referenceRevision"], "dirtyDiffDigest": None},
        "PROVENANCE_PROVIDER": value.get("provider") == {"providerId": PROVIDER_ID, "version": PROVIDER_VERSION,
                                                          "implementationDigest": context["implementationDigest"]},
        "PROVENANCE_REQUESTED_VIRTUAL": clocks.get("requestedVirtual") == evidence.REQUESTED_VIRTUAL,
        "PROVENANCE_HOST_CLOCK": {k: host.get(k) for k in ("domain", "unit", "origin")}
        == {"domain": evidence.HOST_DOMAIN, "unit": "ns", "origin": "backend-task-entry"},
        "PROVENANCE_RTL_CLOCK": clocks.get("rtl") == rtl,
        "PROVENANCE_LIMITATIONS": value.get("limitations") == limitations,
    }
    return [token for token, ok in checks.items() if not ok]


def binding_violations(root, manifest, roles, context, execution, trace):
    """Violation tokens of the run-record binding table above (empty when every binding holds)."""
    execution = execution if isinstance(execution, dict) else {}
    record = execution.get("hardwareEvidence") if isinstance(execution.get("hardwareEvidence"), dict) else None
    complete = record is not None and record.get("state") == "complete"
    capture_record = execution.get("capture") if isinstance(execution.get("capture"), dict) else None
    present = set(roles)
    violations = []
    # T7R4-02: a finalized (closed) root exists only if the provider recorded settling it, with that status.
    if record is not None and manifest.get("writerState") == "closed":
        if record.get("state") not in SETTLED_SOURCE_STATES:
            violations.append("SOURCE_NOT_IMPLIED")
        elif manifest.get("evidenceStatus") != record.get("state"):
            violations.append("SOURCE_STATE_DISAGREES")
    # (c) nothing the record and mode do not imply.
    stream = (manifest.get("eventStream") or {}).get("path") if isinstance(manifest.get("eventStream"), dict) else None
    allowed = {"manifest.json", stream} | {e.get("path") for e in manifest.get("artifacts") or [] if isinstance(e, dict)}
    try:
        with _os.scandir(root) as entries:
            unknown = sorted(entry.name for entry in entries if entry.name not in allowed)
    except OSError:
        unknown = ["<unreadable>"]
    if unknown:
        violations.append("MEMBER_UNKNOWN")
    if context.get("traceFormat") != "vcd" and present & {"trace", "trace-status"}:
        violations.append("TRACE_NOT_IMPLIED")
    if record is not None and capture_record is None and "capture" in present:
        violations.append("CAPTURE_NOT_IMPLIED")
    if record is not None and record.get("provenance") != "retained" and present & set(PROVENANCE_GROUP):
        violations.append("PROVENANCE_NOT_IMPLIED")
    # (a) presence of what the record says was retained.
    if complete and capture_record is not None and capture_record.get("byteDigest") and "capture" not in present:
        violations.append("CAPTURE_MISSING")
    if complete and record.get("provenance") == "retained" and not set(PROVENANCE_GROUP) <= present:
        violations.append("PROVENANCE_MISSING")
    # (b) bytes and fields equal what the record pins.
    if capture_disagrees(root, roles, context, execution):
        violations.append("CAPTURE_DISAGREES")
    if "provenance" in present:
        violations.extend(_provenance_pins(root, roles, context, execution, trace))
    artifacts = record.get("artifacts") if record is not None else None
    if artifacts is not None:
        expected = ({(item.get("role"), item.get("sha256"), item.get("sizeBytes")) for item in artifacts
                     if isinstance(item, dict)} if isinstance(artifacts, list) else None)
        actual = {(role, item["sha256"], item["sizeBytes"]) for role, item in roles.items()}
        if expected != actual:
            violations.append("ARTIFACT_SET_DISAGREES")
            if "provenance" in present and {e for e in expected or () if e[0] == "provenance"} != {
                    a for a in actual if a[0] == "provenance"}:
                violations.append("PROVENANCE_DIGEST")  # bound by the recorded digest, so not projected
    return violations


def capture_disagrees(root, roles, context, execution):
    """True when a retained capture.json is not the provider-recorded original of this run (T7R2-01).

    The provider's runtime record (`execution.capture.byteDigest/status`) and the run identity bind the
    retained bytes. A recorded digest that differs from the retained member, or a retained capture that
    names another run/plan/installation/case while no provider record shows it was recorded that way
    (record absent or recorded as verified), is a source-integrity disagreement. An honestly retained
    capture that the provider itself recorded as invalid (same digest) stays a result fact only.
    """
    from xverse_studio.providers.renode_verilator.execution import RunFailure, parse_capture

    if "capture" not in roles:
        return False
    member = roles["capture"]
    recorded = execution.get("capture") if isinstance(execution, dict) else None
    recorded = recorded if isinstance(recorded, dict) else None
    if recorded is not None and recorded.get("byteDigest") != member["sha256"]:
        return True
    data = _retained_bytes(root, member["name"], member["limit"], member["entry"])
    if data is None:
        return True
    try:
        value = parse_capture(data)
    except RunFailure:
        return recorded is None or recorded.get("status") == "verified"
    foreign = any(value[key] != context[key] for key in IDENTITY_FIELDS)
    return foreign and (recorded is None or recorded.get("status") == "verified")


def _execution_projection(run):
    execution = (run.get("runtimeStatus") or {}).get("execution")
    execution = execution if isinstance(execution, dict) else {}
    child = execution.get("childState")
    stop = execution.get("stopReason")
    cleanup = execution.get("cleanup")
    maestro = execution.get("maestroState")
    state = run.get("state")
    return execution, {
        "studioState": state if isinstance(state, str) and re.fullmatch(r"[a-z][a-z_-]{0,31}", state) else "unknown",
        "maestroState": maestro if isinstance(maestro, str) and re.fullmatch(r"[a-z][a-z_-]{0,31}", maestro) else None,
        "childState": child if child in ("running", "exited", "unknown", "released") else None,
        "processExitCode": None,
        "exitCodeAvailability": "unsupported-by-public-handle",
        "stopReason": stop if stop in STOP_REASONS else None,
        "cleanup": cleanup if cleanup in ("released", "failed", "unknown") else "unknown",
    }


# -- STV-T007: bounded VCD trace coverage --------------------------------------------------------

TRACE_LIMITATION = ("Trace coverage comes from the native bounded status: partial means the waveform stopped at its "
                    "byte or cycle cap and no later sample is inferred; waveform-dependent claims stay indeterminate.")


def _trace_view(status="disabled", artifact_id=None, size=0, last_cycle=None, reason=None):
    return {"status": status, "artifactId": artifact_id, "bytes": size, "lastCycle": last_cycle,
            "clockDomain": "rtl-reference-rising-edges", "origin": "before-first-reset-tick",
            "includesReset": True, "tickMeaning": "completed-rising-edge", "reason": reason}


def trace_projection(root, roles, context, execution, capture=None):
    """(trace, reasonCodes, sourceInvalid) from the retained native status and waveform only.

    Trace-off is `disabled`. In `vcd` mode a missing status (including cancel before close) is
    `unavailable/missing-status`; any status/waveform disagreement with the manifest, run identity,
    capture nonce, provider record or VCD header is `unavailable/integrity-invalid`. Partial coverage is
    reported as measured (A-004: a normal reference run ends `partial / cycle-cap`).
    """
    from xverse_studio.providers.renode_verilator import execution as provider

    if context.get("traceFormat") != "vcd":
        return _trace_view(), [], False
    recorded = execution.get("trace") if isinstance(execution, dict) else None
    recorded = recorded if isinstance(recorded, dict) else {}

    def unavailable(reason, invalid=False):
        return _trace_view("unavailable", reason=reason), ["RTL_TRACE_UNAVAILABLE"], invalid

    if "trace-status" not in roles:
        if "trace" in roles:
            return unavailable("integrity-invalid", True)  # a waveform without its status is never admitted
        if recorded.get("verification") == "verified" or recorded.get("statusDigest") is not None:
            # The provider recorded a verified, retained status that the hardware source no longer holds.
            return unavailable("integrity-invalid", True)
        return unavailable("integrity-invalid" if recorded.get("verification") == "integrity-invalid"
                           else "missing-status")
    member = roles["trace-status"]
    data = _retained_bytes(root, member["name"], member["limit"], member["entry"])
    if data is None:
        return unavailable("integrity-invalid", True)
    try:
        value = provider.parse_trace_status(data)
    except ValueError:
        return unavailable("integrity-invalid", True)
    if (value["runId"] != context["runId"]
            or (capture is not None and value["captureNonce"] != capture.get("captureNonce"))
            or (recorded and recorded.get("statusDigest") != member["sha256"])):
        return unavailable("integrity-invalid", True)
    if value["status"] == "unavailable":
        if "trace" in roles:
            return unavailable("integrity-invalid", True)
        return unavailable(value["reason"])
    if "trace" not in roles:
        return unavailable("integrity-invalid", True)
    waveform = roles["trace"]
    trace = _retained_bytes(root, waveform["name"], waveform["limit"], waveform["entry"])
    if trace is None or len(trace) != value["sizeBytes"] or (recorded and recorded.get("traceDigest")
                                                              != waveform["sha256"]):
        return unavailable("integrity-invalid", True)
    try:
        provider.check_vcd_header(trace)
    except ValueError:
        return unavailable("integrity-invalid", True)
    codes = ["RTL_TRACE_PARTIAL"] if value["status"] == "partial" else []
    return _trace_view(value["status"], waveform["artifactId"], len(trace), value["lastCycle"], value["reason"]), \
        codes, False


def build_hardware_result(run, snapshot, data_root):
    """Pure projection over the frozen run context and the two retained original sources."""
    return evaluate_hardware_sources(run, snapshot, data_root)["result"]


def evaluate_hardware_sources(run, snapshot, data_root):
    """The single current-integrity decision for one run's hardware evidence (STV-T007 review T7-02).

    Returns `{result, root, roles}`: the validated typed result (whose hardware source `integrity`
    covers manifest, annotations, capture, provenance and trace checks) and the verified role facts it
    was derived from. Both GET hardware-result and GET hardware-artifacts use this one evaluation.
    """
    from xverse.argus import EvidenceLimits
    from xverse_studio.providers.renode_verilator import evidence

    context = frozen_context(run, snapshot)
    run_id = context["runId"]
    lifecycle_path = evidence.lifecycle_root(data_root, run_id)
    available, reader = _read_source(lifecycle_path, EvidenceLimits(**LIFECYCLE_LIMITS))
    lifecycle, _manifest = _source_projection("lifecycle", run_id, available, reader, context["planDigest"],
                                              lifecycle_path)
    root = evidence.hardware_root(data_root, run_id)
    available, reader = _read_source(root, evidence.LIMITS)
    hardware, manifest = _source_projection("hardware-verification", run_id, available, reader,
                                            context["planDigest"], root)

    execution, execution_view = _execution_projection(run)
    lifecycle_codes = [code for code in execution.get("reasonCodes") or () if code in REASON_CODES]
    limitations = list(RESULT_LIMITATIONS)
    integrity_codes = []
    roles = {}
    if manifest is not None:
        facts = _hardware_facts(root, reader, manifest, context)
        if facts["invalid"] is not None:
            hardware["integrity"] = "invalid"
            integrity_codes.append("RTL_ARTIFACT_UNAVAILABLE")
            limitations.append("The hardware source's annotations or artifact facts disagree; its retained "
                               "files are not interpreted.")
        else:
            # T7R4-01: the event stream's run-finalized reason codes are not projected. The provider passed
            # exactly execution.reasonCodes plus the trace codes to finalize; both are taken from the run
            # record and recomputed from the verified trace below, so a forged stream cannot add codes.
            roles = facts["artifacts"]
    else:
        record = execution.get("hardwareEvidence") if isinstance(execution.get("hardwareEvidence"), dict) else None
        if record is not None and record.get("state") in SETTLED_SOURCE_STATES:
            # T7R4-03: the provider recorded a settled source; its absence is missing evidence, not "not yet".
            hardware["integrity"] = "invalid"
            integrity_codes.append("RTL_ARTIFACT_UNAVAILABLE")
            limitations.append("The provider recorded a retained hardware evidence source for this run, but it is "
                               "missing or empty; recorded originals are missing and nothing is served.")
        elif hardware["availability"] == "unavailable":
            limitations.append("No hardware evidence source is retained for this run yet.")
        else:
            # T7R5-01: retained members without a readable manifest, under a record that settled no source.
            limitations.append("The hardware evidence source has retained files but no readable manifest; its "
                               "files are not interpreted and nothing is served.")

    state, data, byte_digest = _capture_state(root, roles, context, execution, lifecycle_codes)
    if state == "unavailable":
        hardware["integrity"] = "invalid"
    if state == "verified" and not isinstance(execution.get("capture"), dict):
        limitations.append("The provider's runtime capture verification record is unavailable; the capture "
                           "nonce binding was not rechecked.")
    verdict, assessment, reducer_codes = reduce_capture(context["caseId"], state, data)

    provenance = clocks = None
    projected, problem_reason = _provenance_projection(root, roles, context) if roles else (None, None)
    if projected is not None:
        provenance, clocks = projected
    elif problem_reason is not None:
        hardware["integrity"] = "invalid"
        integrity_codes.append("RTL_ARTIFACT_UNAVAILABLE")
        limitations.append("Retained provenance is unavailable or invalid; recorded identities are not "
                           "regenerated from current tools.")
    elif manifest is not None and "provenance" not in roles:
        limitations.append("Provenance is not retained for this run; clocks are therefore not reported.")

    trace, trace_codes, trace_invalid = trace_projection(root, roles, context, execution,
                                                         data if state == "verified" else None)
    if trace_invalid:
        hardware["integrity"] = "invalid"
        integrity_codes.append("RTL_ARTIFACT_UNAVAILABLE")
    if context["traceFormat"] == "vcd":
        limitations.append(TRACE_LIMITATION)

    # The complete run-record binding table (one shared decision for the result and every download).
    violations = binding_violations(root, manifest, roles, context, execution, trace) if manifest is not None else []
    if violations:
        hardware["integrity"] = "invalid"
        integrity_codes.append("RTL_ARTIFACT_UNAVAILABLE")
        limitations.append(("Retained hardware members disagree with the run record (" + ", ".join(violations[:6])
                            + "); the source is not served and disagreeing members are not projected.")[:256])
        if any(item.startswith(("PROVENANCE", "SOURCE_")) for item in violations):
            # Never project disagreeing provenance, or provenance of a root the provider did not record settling.
            provenance = clocks = None
        if "PROVENANCE_MISSING" in violations:  # recorded as retained: it is missing, not "not retained"
            limitations = [line for line in limitations if not line.startswith("Provenance is not retained")]

    if "invalid" in (lifecycle["integrity"], hardware["integrity"]):
        integrity_codes.append("RTL_ARTIFACT_UNAVAILABLE")
        if lifecycle["integrity"] == "invalid":
            limitations.append("The Maestro lifecycle source failed current integrity checks; its original "
                               "records are preserved and not regenerated.")
    reasons = []
    for code in (*lifecycle_codes, *reducer_codes, *integrity_codes, *trace_codes):
        if code in REASON_CODES and code not in reasons and len(reasons) < 16:
            reasons.append(code)
    result = {
        "schemaVersion": RESULT_SCHEMA_VERSION, "runId": run_id, "snapshotId": context["snapshotId"],
        "caseId": context["caseId"], "contractRef": CONTRACT_REF, "planDigest": context["planDigest"],
        "inputSemanticDigest": context["inputSemanticDigest"], "firmwareDigest": context["firmwareDigest"],
        "modelDigest": context["modelDigest"], "installationDigest": context["installationDigest"],
        "rtlSourceDigest": context["rtlSourceDigest"], "functionalConfigDigest": context["functionalConfigDigest"],
        "sources": [lifecycle, hardware], "expectedOutcome": EXPECTED_OUTCOMES[context["caseId"]],
        "firmwareVerdict": verdict, "caseAssessment": assessment, "execution": execution_view,
        "capture": None if state != "verified" else {"byteDigest": byte_digest, "data": data},
        "provenance": provenance, "clocks": clocks, "reasonCodes": reasons, "trace": trace,
        "limitations": limitations[:16],
    }
    if len(canonical(result).encode("utf-8")) > MAX_RESULT_BYTES:
        raise result_problem("RTL_LIMIT_EXCEEDED")
    HardwareResult.model_validate(result, strict=True)
    return {"result": result, "root": root, "roles": roles}


def read_hardware_result(runs, run_id):
    """GET /api/v1/runs/{runId}/hardware-result: current run plus retained originals, read-only."""
    run = runs.read(run_id)
    snapshot = runs.store.get("snapshot", run["snapshotId"])
    runs.verify_snapshot(snapshot)
    if run.get("providerId") != PROVIDER_ID:
        raise result_problem("RTL_ARTIFACT_UNAVAILABLE")
    return build_hardware_result(run, snapshot, runs.store.root)


# ===================================================================================
# STV-T007 — manifest-bound original artifact download (design section 9)
# ===================================================================================

ARTIFACT_ID_RE = re.compile(r"a-[0-9a-f]{32}")
ARTIFACT_STATUS = {"RTL_ARTIFACT_UNAVAILABLE": 404, "RTL_ARTIFACT_MISMATCH": 409, "RTL_LIMIT_EXCEEDED": 413,
                   "RTL_PROFILE_UNSUPPORTED": 422, "REQUEST_INVALID": 422}
ARTIFACT_MESSAGES = {
    "RTL_ARTIFACT_UNAVAILABLE": "No retained original hardware artifact with this identity is available for this run.",
    "RTL_ARTIFACT_MISMATCH": "The retained artifact or its hardware source no longer matches the original manifest; "
                             "current integrity is invalid and nothing is returned. The original record is preserved.",
    "RTL_LIMIT_EXCEEDED": "The retained artifact exceeds its fixed download bound.",
    "RTL_PROFILE_UNSUPPORTED": "The retained hardware evidence declares a schema version this Studio cannot read.",
    "REQUEST_INVALID": "Request one opaque artifact ID of this run.",
}
MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024
# Fixed attachment names per role; the opaque ID never selects a path.
DOWNLOAD_NAMES = {"capture": "capture.json", "provenance": "provenance.json", "build-receipt": "build-receipt.json",
                  "source-provenance": "reference-provenance.json", "trace-status": "trace-status.json",
                  "trace": "trace.vcd"}


def artifact_problem(code):
    return Problem(code, ARTIFACT_MESSAGES[code], ARTIFACT_STATUS[code])


def read_hardware_artifact(runs, run_id, artifact_id):
    """GET /api/v1/runs/{runId}/hardware-artifacts/{artifactId}: one verified original, read-only.

    The opaque ID resolves only through the run's own immutable hardware manifest and closed
    annotations to one fixed member name. The bytes are read without following links, bounded,
    rechecked against the original size/digest and their fixed type, and returned with a fixed media
    type. Returns `(data, mediaType, fileName, sha256)`; never a path, preview or executable member.
    """
    from xverse_studio.providers.renode_verilator import evidence, execution as provider
    from xverse_studio.providers.renode_verilator.installation import InstallationError, strict_json
    from xverse_studio.security.managed_io import SafeIOError, read_bounded

    if not isinstance(artifact_id, str) or ARTIFACT_ID_RE.fullmatch(artifact_id) is None:
        raise artifact_problem("REQUEST_INVALID")
    run = runs.read(run_id)
    snapshot = runs.store.get("snapshot", run["snapshotId"])
    runs.verify_snapshot(snapshot)
    if run.get("providerId") != PROVIDER_ID:
        raise artifact_problem("RTL_ARTIFACT_UNAVAILABLE")
    try:
        evaluated = evaluate_hardware_sources(run, snapshot, runs.store.root)
    except Problem as problem:
        code = {404: "RTL_ARTIFACT_UNAVAILABLE", 422: "RTL_PROFILE_UNSUPPORTED"}.get(problem.status,
                                                                                    "RTL_ARTIFACT_MISMATCH")
        raise artifact_problem(code) from None
    result, root, roles = evaluated["result"], evaluated["root"], evaluated["roles"]
    hardware = result["sources"][1]
    if hardware["availability"] != "available" or not roles:
        raise artifact_problem("RTL_ARTIFACT_MISMATCH" if hardware["integrity"] == "invalid"
                               else "RTL_ARTIFACT_UNAVAILABLE")
    if hardware["integrity"] != "valid":
        # Whatever the typed result reports as integrity-invalid is never served (one shared decision).
        raise artifact_problem("RTL_ARTIFACT_MISMATCH")
    matches = [(role, item) for role, item in roles.items() if item["artifactId"] == artifact_id]
    if len(matches) != 1:
        raise artifact_problem("RTL_ARTIFACT_UNAVAILABLE")
    [(role, member)] = matches
    name, limit = evidence.FILES[role]
    media_type, schema_version = evidence.MEDIA_TYPES[role]
    entry = member["entry"]
    if (name != member["name"] or DOWNLOAD_NAMES.get(role) != name or entry.get("mediaType") != media_type
            or entry.get("schemaVersion") != schema_version or entry.get("role") != "evidence"):
        raise artifact_problem("RTL_ARTIFACT_MISMATCH")  # type spoofing in the index
    if member["sizeBytes"] > min(limit, MAX_DOWNLOAD_BYTES):
        raise artifact_problem("RTL_LIMIT_EXCEEDED")
    try:
        data = read_bounded(root, root / name, min(limit, MAX_DOWNLOAD_BYTES))
    except SafeIOError as error:
        raise artifact_problem("RTL_ARTIFACT_UNAVAILABLE" if error.code == "FILE_MISSING"
                               else "RTL_ARTIFACT_MISMATCH") from None
    except OSError:
        raise artifact_problem("RTL_ARTIFACT_MISMATCH") from None
    sha256 = "sha256:" + hashlib.sha256(data).hexdigest()
    if len(data) != member["sizeBytes"] or sha256 != member["sha256"] or entry.get("bytes") != len(data):
        raise artifact_problem("RTL_ARTIFACT_MISMATCH")
    try:
        if role == "trace":
            provider.check_vcd_header(data)
        else:
            parsed = strict_json(data, limit, "RETAINED_ARTIFACT")
            if type(parsed) is not dict:
                raise ValueError()
    except (ValueError, InstallationError):
        raise artifact_problem("RTL_ARTIFACT_MISMATCH") from None
    return data, media_type, name, sha256
