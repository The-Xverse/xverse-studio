"""Independent host enrollment of the qualified M55/APB3 native reference bundle.

Authority is the operator-selected trust record passed to the native launcher, never the
bundle's own metadata (platform 024 trust-record.md). Enrollment validates the complete
package, embedded verification receipt, source provenance, ELF identities and runtime
closure, copies the eight admitted members into a private content-addressed installation
under the Studio data root, derives the stable installationDigest and the bounded
enrolled-build projection (installation-identity.md, enrollment-authoring.md).

Enrollment and every later check only read bytes: no process, download or native load.
"""

from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime
import hashlib
import os
from pathlib import Path
import platform
import re
import secrets
import stat
import threading

from xverse_studio.security.managed_io import (
    SafeIOError,
    create_directory,
    make_directory,
    open_write,
    publish_directory,
    remove_tree,
    stat_file,
)
from .installation import (
    CONTRACT_REF,
    MIB,
    PROVIDER_ID,
    RENODE_APPHOST,
    RENODE_ARCHIVE_SHA256,
    RENODE_LINKS,
    RENODE_VERSION,
    InstallationError,
    bytes_digest,
    canonical_bytes,
    check_apphost,
    check_firmware,
    check_model,
    closed,
    compatibility_source,
    directory,
    host_binding,
    host_path,
    implementation_files,
    implementation_preimage,
    installation_preimage,
    installed_platform_revision,
    integration_manifest,
    is_digest,
    is_int,
    is_pin_path,
    is_revision,
    need,
    object_digest,
    read_file,
    read_member,
    refuse,
    runtime_closure,
    strict_json,
    valid_timestamp,
)

FIXTURE = "examples/rtl-cosim/m55-apb3"
PROVENANCE_SOURCE = FIXTURE + "/reference-provenance.json"
RTL_MEMBER = FIXTURE + "/rtl/top.sv"
REFERENCE_REVISION = "70ca4217a417bd67c3a6d84a8010319c40812266"
HELPER_REVISION = "c9692ca32c8c160e0c268bd0f5207359cee1626d"
MANIFEST = "bundle-manifest.json"
BUILD_RECEIPT = "build-receipt.json"
SOURCE_PROVENANCE = "reference-provenance.json"
BUNDLE_ROLES = {
    "build-receipt.json": "build-receipt",
    "capture.py.in": "capture-template",
    "firmware.elf": "firmware",
    "libVtop.so": "native-model",
    "platform-no-irq.repl": "platform",
    "platform.repl": "platform",
    "reference-provenance.json": "source-provenance",
    "run.resc.in": "capture-template",
}
MEMBER_LIMITS = {"firmware.elf": MIB, "libVtop.so": 16 * MIB, SOURCE_PROVENANCE: 64 * 1024}
TEXT_LIMIT = MIB
BUNDLE_LIMIT = 32 * MIB
TRUST_LIMIT = MIB
VERIFICATION_LIMIT = 256 * 1024
TEMPLATE_SOURCES = {
    "capture.py.in": "capture/capture.py.in",
    "platform-no-irq.repl": "capture/platform-no-irq.repl",
    "platform.repl": "platform.repl",
    "run.resc.in": "capture/run.resc.in",
}
ARTIFACTS = {
    "firmware": ("firmware.elf", MIB),
    "model": ("libVtop.so", 16 * MIB),
    "rtlTest": ("rtl_test", 16 * MIB),
    "compatibilitySource": ("compat/renode_bus.cpp", MIB),
}
COMPATIBILITY_PATCH = {
    "sourcePath": "plugins/IntegrationLibrary/src/renode_bus.cpp",
    "originalSha256": "sha256:4ec89bb22cbcb85b000ea4635fa7bff2cc90f729d4a120dce9a7381a7e32f2e2",
    "generatedPath": "compat/renode_bus.cpp",
    "reason": "Adapt the pinned Renode 1.17.0 socket connect call to SocketConnectionArgs in a build-local copy.",
}
RECIPE_TOOLS = frozenset({"arm-none-eabi-gcc", "cmake", "ctest", "g++", "gcc", "git", "make", "python", "renode",
                          "robot", "verilator"})
TRUST_BUILD_KEYS = ("sourceRevision", "dirtyDiffDigest", "bundleManifestDigest", "buildReceiptDigest",
                    "referenceProvenanceDigest", "firmwareDigest", "modelDigest", "rtlSourceDigest",
                    "traceCapability", "verificationReceiptDigest", "approvedToolIdentityDigest")
INPUT_KEYS = ("sourceRevision", "dirtyDiffDigest", "sourceFilesDigest", "toolIdentityDigest", "helperRevision",
              "integrationSourceDigest", "compatibilitySourceDigest", "renodeClosureDigest", "firmwareDigest",
              "modelDigest", "rtlTestDigest", "templateDigest", "traceCapability")
OUTER_KEYS = ("schemaVersion", "sourceRevision", "dirtyDiffDigest", "sourceFiles", "tools", "helperRevision",
              "integrationSourceManifest", "integrationSourceDigest", "compatibilityPatch", "artifacts",
              "templates", "commands", "verification", "limitations")
# Normative fixed rosters: verification-receipt-examples.json requiredCaseIds.
REQUIRED_CASE_IDS = {
    "build": ["configure", "compile"],
    "rtl": ["reset_and_reserved_registers", "completion_latency_and_overflow", "busy_start_and_operand_snapshot",
            "interrupt_mask_and_acknowledge", "completion_wins_over_w1c", "reset_aborts_operation"],
    "runner": ["test_two_exact_tests_must_pass", "test_skipped_failed_missing_and_duplicate_tests_are_rejected",
               "test_invalid_xml_is_a_failure", "test_negative_platform_removes_exactly_the_expected_irq",
               "test_source_content_change_invalidates_identity", "test_nonzero_command_is_not_success",
               "test_timeout_is_recorded_and_process_is_stopped", "test_large_output_is_drained_but_log_is_bounded",
               "test_interrupt_stops_the_owned_child_before_returning",
               "test_cancellation_kills_descendant_that_ignores_term"],
    "robot": ["Firmware Should Verify Registers And Receive RTL Interrupt",
              "Disconnected RTL Interrupt Should Fail Firmware"],
    "direct-capture": ["test_positive_two_phase_and_stop", "test_negative_two_phase_and_stop",
                       "test_capture_rejects_malformed", "test_capture_rejects_stale_identity",
                       "test_capture_rejects_oversize", "test_unexpected_child_exit", "test_owner_wait_watchdog"],
    "package-validator": ["test_changed_input_refused", "test_missing_receipt_refused", "test_wrong_build_refused",
                          "test_incomplete_checks_refused", "test_dirty_source_refused",
                          "test_receipt_digest_mismatch_refused", "test_noncanonical_receipt_refused",
                          "test_partial_publication_refused"],
    "trace": ["test_cap_below_header", "test_cap_below_dump", "test_exact_byte_boundary", "test_trace_write_failure",
              "test_cancel_before_close", "test_repeated_close", "test_trace_disabled_equivalence",
              "test_malformed_close_command"],
}
CHECK_ORDER = ("build", "rtl", "runner", "robot", "direct-capture", "package-validator")
# Fixed native qualification recipe and case constants (qualification-identities.md section 3).
RECIPE = {
    "schemaVersion": "xverse.native-qualification-recipe/1.0",
    "contractRef": CONTRACT_REF,
    "cpu": {"model": "cortex-m55", "endian": "little", "performanceMips": 100},
    "memory": {"rom": {"base": 0, "size": 65536}, "ram": {"base": 536870912, "size": 65536},
               "mailbox": {"base": 536870912, "size": 16}},
    "bus": {"kind": "apb3", "base": 1073741824, "size": 256, "dataBits": 32, "addressBits": 8, "alignment": 4,
            "waitStates": False, "errorResponse": False},
    "clock": {"ipHz": 1000000, "resetPolarity": "active-high", "assertedResetCycles": 1, "releasedResetCycles": 1},
    "irq": {"modelLine": 0, "nvicLine": 0},
    "phases": [
        {"phase": "after-run", "runForDecimalSeconds": "0.1", "requestedVirtualTimeNs": 100000000},
        {"phase": "after-settle", "runForDecimalSeconds": "0.01", "requestedVirtualTimeNs": 110000000},
    ],
    "reads": [
        {"name": "verdictWord", "address": 536870912}, {"name": "irqCount", "address": 536870916},
        {"name": "mailboxResult", "address": 536870920}, {"name": "stage", "address": 536870924},
        {"name": "ipStatus", "address": 1073741840}, {"name": "ipResult", "address": 1073741844},
        {"name": "pending", "address": 1073741848},
    ],
    "captureLifecycle": {"stopSchemaVersion": "xverse.hardware-stop/1.0", "pollIntervalMs": 10,
                         "ownerWatchdogSeconds": 30, "normalStopMaximumNs": "1000000000"},
    "trace": {"maxBytes": 8388608, "maxCycles": 110000, "signalSet": "reference-public-v1",
              "closeWhen": "vcd-after-second-snapshot-last-read", "closeAddress": 1073742076, "closeWidthBits": 32,
              "closeValue": 1482052675},
}
CASES = {
    "poll-and-irq": {"caseId": "poll-and-irq", "platformTemplate": "platform.repl", "irqConnected": True},
    "irq-disconnected": {"caseId": "irq-disconnected", "platformTemplate": "platform-no-irq.repl",
                         "irqConnected": False},
}
ORACLE = {
    "poll-and-irq": {"verdictWord": 1611489293, "irqCount": 1, "mailboxResult": 591751049, "stage": 8,
                     "ipStatus": 2, "ipResult": 591751049, "pending": 0},
    "irq-disconnected": {"verdictWord": 3134193672, "irqCount": 0, "mailboxResult": 1, "stage": 6, "ipStatus": 2,
                         "ipResult": 591751049, "pending": 1},
}
RAW_FIELDS = ("verdictWord", "irqCount", "mailboxResult", "stage", "ipStatus", "ipResult", "pending")
PHASES = (("after-run", 100000000), ("after-settle", 110000000))
IDENTITY_KEYS = ("runId", "snapshotId", "captureNonce", "planDigest", "inputSemanticDigest", "installationDigest",
                 "firmwareDigest", "modelDigest")
STOP_KEYS = ("aliveAfterCapture", "stopMarkerPublished", "released", "exitCode", "escalated", "receiptToExitNs")
BASE64 = re.compile(r"(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?")
COMMAND_ID = re.compile(r"[a-z][a-z0-9-]{0,63}")
TOOL_NAME = re.compile(r"[a-z][a-z0-9.+_-]{0,63}")
QUALIFICATION_ID = re.compile(r"([0-9]{8}T[0-9]{6}Z)-[a-f0-9]{8}")
NONCE = re.compile(r"[0-9a-f]{32}")
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
# Portable metadata carries role placeholders, never an absolute host path or control text.
ABSOLUTE_HOST_PATH = re.compile(r"(?:^|[=:,])/")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
INSTALLATIONS = ("provider-installations", PROVIDER_ID)
KIND_MEMBERS = {"build-receipt": BUILD_RECEIPT, "source-provenance": SOURCE_PROVENANCE}
KIND_LIMITS = {"build-receipt": MIB, "source-provenance": 64 * 1024}


# -- independent trust record (trust-record.md "Closed format") -----------------------

def parse_trust(data):
    document = closed(strict_json(data, TRUST_LIMIT, "TRUST_RECORD"), ("schemaVersion", "contractRef", "builds", "renode"),
                      "TRUST_RECORD_FIELDS")
    need(document["schemaVersion"] == "xverse.rtl-host-trust/1.0", "TRUST_RECORD_VERSION")
    need(document["contractRef"] == CONTRACT_REF, "TRUST_RECORD_CONTRACT")
    builds = document["builds"]
    need(isinstance(builds, list) and 1 <= len(builds) <= 4, "TRUST_RECORD_BUILDS")
    for build in builds:
        closed(build, TRUST_BUILD_KEYS, "TRUST_RECORD_BUILD_FIELDS")
        need(is_revision(build["sourceRevision"]) and build["dirtyDiffDigest"] is None, "TRUST_RECORD_SOURCE")
        need(build["traceCapability"] in ("none", "vcd"), "TRUST_RECORD_TRACE")
        need(all(is_digest(build[key]) for key in TRUST_BUILD_KEYS
                 if key not in ("sourceRevision", "dirtyDiffDigest", "traceCapability")), "TRUST_RECORD_DIGEST")
    manifests = [build["bundleManifestDigest"] for build in builds]
    need(manifests == sorted(set(manifests)), "TRUST_RECORD_ORDER")
    renode = closed(document["renode"], ("version", "archiveSha256", "closureDigest", "files", "links"),
                    "TRUST_RECORD_RUNTIME_FIELDS")
    need(renode["version"] == RENODE_VERSION and renode["archiveSha256"] == RENODE_ARCHIVE_SHA256,
         "TRUST_RECORD_RUNTIME_VERSION")
    files = renode["files"]
    need(isinstance(files, list) and 1 <= len(files) <= 4096, "TRUST_RECORD_RUNTIME_FILES")
    total = 0
    for item in files:
        closed(item, ("path", "sizeBytes", "sha256"), "TRUST_RECORD_RUNTIME_FILE")
        need(is_pin_path(item["path"]) and is_int(item["sizeBytes"], 0, 256 * MIB) and is_digest(item["sha256"]),
             "TRUST_RECORD_RUNTIME_FILE")
        total += item["sizeBytes"]
    paths = [item["path"] for item in files]
    need(paths == sorted(set(paths)) and total <= 1024 * MIB, "TRUST_RECORD_RUNTIME_ORDER")
    need(renode["links"] == [dict(link) for link in RENODE_LINKS], "TRUST_RECORD_RUNTIME_LINKS")
    need(is_digest(renode["closureDigest"])
         and renode["closureDigest"] == object_digest({"files": files, "links": renode["links"]}),
         "TRUST_RECORD_CLOSURE_DIGEST")
    return document


# -- bundle package (runtime-and-evidence.md "Package receipt") -----------------------

def read_bundle(bundle_root):
    expected = sorted([*BUNDLE_ROLES, MANIFEST])
    members, total = {}, 0
    with directory(bundle_root, "BUNDLE_ROOT_UNSAFE") as descriptor:
        info = os.fstat(descriptor)
        need(not info.st_mode & 0o002, "BUNDLE_ROOT_WORLD_WRITABLE")
        need(sorted(os.listdir(descriptor)) == expected, "BUNDLE_MEMBERS_DIFFER")
        for name in expected:
            data, size, _value = read_member(descriptor, name, MEMBER_LIMITS.get(name, TEXT_LIMIT), "BUNDLE_MEMBER",
                                             sparse_check=True)
            need(size >= 1, "BUNDLE_MEMBER_EMPTY")
            total += size
            members[name] = data
    need(total <= BUNDLE_LIMIT, "BUNDLE_LIMIT", "RTL_LIMIT_EXCEEDED")
    return members


def check_manifest(members):
    manifest = closed(strict_json(members[MANIFEST], TEXT_LIMIT, "BUNDLE_MANIFEST"),
                      ("schemaVersion", "contractRef", "sourceRevision", "buildReceiptDigest", "files"),
                      "BUNDLE_MANIFEST_FIELDS")
    need(manifest["schemaVersion"] == "xverse.rtl-reference-bundle/1.0" and manifest["contractRef"] == CONTRACT_REF,
         "BUNDLE_MANIFEST_VERSION")
    need(is_revision(manifest["sourceRevision"]) and is_digest(manifest["buildReceiptDigest"]), "BUNDLE_MANIFEST_IDENTITY")
    files = manifest["files"]
    need(isinstance(files, list) and len(files) == len(BUNDLE_ROLES), "BUNDLE_MANIFEST_FILES")
    for item in files:
        closed(item, ("path", "sizeBytes", "sha256", "role"), "BUNDLE_MANIFEST_FILE")
    need([item["path"] for item in files] == sorted(BUNDLE_ROLES), "BUNDLE_MANIFEST_ORDER")
    for item in files:
        data = members[item["path"]]
        need(item["role"] == BUNDLE_ROLES[item["path"]], "BUNDLE_MANIFEST_ROLE")
        need(is_int(item["sizeBytes"], 1, MEMBER_LIMITS.get(item["path"], TEXT_LIMIT))
             and item["sizeBytes"] == len(data) and item["sha256"] == bytes_digest(data), "BUNDLE_MEMBER_HASH")
    need(manifest["buildReceiptDigest"] == bytes_digest(members[BUILD_RECEIPT]), "BUNDLE_RECEIPT_DIGEST")
    return manifest


# -- embedded verification receipt (verification-receipt.md) --------------------------

def check_commands(commands, reason):
    need(isinstance(commands, list) and 1 <= len(commands) <= 32, reason)
    identifiers = []
    for command in commands:
        closed(command, ("commandId", "argv", "workingDirectoryRole", "startedAt", "finishedAt", "exitCode",
                         "timedOut", "cancelled", "stdout", "stderr"), reason)
        need(type(command["commandId"]) is str and COMMAND_ID.fullmatch(command["commandId"]) is not None, reason)
        argv = command["argv"]
        need(isinstance(argv, list) and 1 <= len(argv) <= 64 and all(
            type(item) is str and 1 <= len(item) <= 1024 and not CONTROL.search(item)
            and not ABSOLUTE_HOST_PATH.search(item) for item in argv), reason + "_ARGV")
        need(command["workingDirectoryRole"] in ("repo-root", "build-root", "qualification-root"), reason)
        need(valid_timestamp(command["startedAt"]) and valid_timestamp(command["finishedAt"]), reason)
        need(type(command["exitCode"]) is int and command["exitCode"] == 0 and command["timedOut"] is False
             and command["cancelled"] is False, reason + "_FAILED")
        for stream in ("stdout", "stderr"):
            log = closed(command[stream], ("sha256", "sizeBytes", "truncatedBytes"), reason)
            need(is_digest(log["sha256"]) and is_int(log["sizeBytes"], 0, 2 * MIB)
                 and type(log["truncatedBytes"]) is int and log["truncatedBytes"] == 0, reason + "_LOG")
        identifiers.append(command["commandId"])
    need(len(identifiers) == len(set(identifiers)), reason + "_DUPLICATE")
    return identifiers


def derive_native_identities(inputs, qualification_id, case_id, nonce):
    """Exact native test-context preimages of qualification-identities.md section 4."""
    installation = object_digest({"schemaVersion": "xverse.native-qualification-installation/1.0", "inputs": inputs})
    semantic = object_digest({"schemaVersion": "xverse.native-qualification-input/1.0",
                              "installationDigest": installation, "recipe": RECIPE, "case": CASES[case_id],
                              "traceMode": inputs["traceCapability"]})
    plan = object_digest({"schemaVersion": "xverse.native-qualification-plan/1.0", "inputSemanticDigest": semantic,
                          "qualificationId": qualification_id, "captureNonce": nonce})
    run_id = "nq-run-" + hashlib.sha256(canonical_bytes({
        "schemaVersion": "xverse.native-qualification-run/1.0", "qualificationId": qualification_id,
        "caseId": case_id, "captureNonce": nonce, "planDigest": plan})).hexdigest()
    snapshot_id = "nq-snapshot-" + hashlib.sha256(canonical_bytes({
        "schemaVersion": "xverse.native-qualification-snapshot/1.0", "runId": run_id,
        "planDigest": plan})).hexdigest()
    return {"runId": run_id, "snapshotId": snapshot_id, "captureNonce": nonce, "planDigest": plan,
            "inputSemanticDigest": semantic, "installationDigest": installation,
            "firmwareDigest": inputs["firmwareDigest"], "modelDigest": inputs["modelDigest"]}


def decode_witness(record, limit, reason):
    closed(record, ("sha256", "sizeBytes", "contentBase64"), reason)
    text = record["contentBase64"]
    need(is_digest(record["sha256"]) and is_int(record["sizeBytes"], 1, limit) and type(text) is str
         and BASE64.fullmatch(text) is not None, reason)
    data = base64.b64decode(text, validate=True)
    need(base64.b64encode(data).decode("ascii") == text, reason + "_NONCANONICAL")
    need(len(data) == record["sizeBytes"] and bytes_digest(data) == record["sha256"], reason + "_BYTES")
    return data


def _capture(data, identity, case_id):
    capture = closed(strict_json(data, 16384, "DIRECT_CAPTURE"),
                     ("schemaVersion", *IDENTITY_KEYS, "contractRef", "caseId", "snapshots"), "DIRECT_CAPTURE_FIELDS")
    need(capture["schemaVersion"] == "xverse.hardware-capture/1.0" and capture["contractRef"] == CONTRACT_REF
         and capture["caseId"] == case_id, "DIRECT_CAPTURE_VERSION")
    need({key: capture[key] for key in IDENTITY_KEYS} == identity, "DIRECT_CAPTURE_IDENTITY")
    snapshots = capture["snapshots"]
    need(isinstance(snapshots, list) and len(snapshots) == 2, "DIRECT_CAPTURE_SNAPSHOTS")
    for snapshot, (phase, requested) in zip(snapshots, PHASES):
        closed(snapshot, ("phase", "requestedVirtualTimeNs", "raw"), "DIRECT_CAPTURE_SNAPSHOT")
        need(snapshot["phase"] == phase and type(snapshot["requestedVirtualTimeNs"]) is int
             and snapshot["requestedVirtualTimeNs"] == requested, "DIRECT_CAPTURE_PHASE")
        raw = closed(snapshot["raw"], RAW_FIELDS, "DIRECT_CAPTURE_RAW")
        need(all(is_int(raw[name], 0, 0xFFFFFFFF) for name in RAW_FIELDS), "DIRECT_CAPTURE_RAW")
        need(raw == ORACLE[case_id], "DIRECT_CAPTURE_ORACLE")


def check_direct_cases(verification):
    cases = verification["directCases"]
    need(isinstance(cases, list) and [case.get("caseId") if isinstance(case, dict) else None for case in cases]
         == list(CASES), "DIRECT_CASES")
    nonces = []
    for case in cases:
        closed(case, ("caseId", "ready", "capture", "stop"), "DIRECT_CASE_FIELDS")
        case_id = case["caseId"]
        ready_bytes = decode_witness(case["ready"], 4096, "DIRECT_READY")
        capture_bytes = decode_witness(case["capture"], 16384, "DIRECT_CAPTURE")
        ready = closed(strict_json(ready_bytes, 4096, "DIRECT_READY"), ("schemaVersion", *IDENTITY_KEYS),
                       "DIRECT_READY_FIELDS")
        nonce = ready["captureNonce"]
        need(type(nonce) is str and NONCE.fullmatch(nonce) is not None, "DIRECT_READY_NONCE")
        identity = derive_native_identities(verification["inputs"], verification["qualificationId"], case_id, nonce)
        need(ready == {"schemaVersion": "xverse.hardware-ready/1.0", **identity}, "DIRECT_READY_IDENTITY")
        need(RUN_ID.fullmatch(identity["runId"]) and RUN_ID.fullmatch(identity["snapshotId"]), "DIRECT_READY_IDENTITY")
        _capture(capture_bytes, identity, case_id)
        stop = closed(case["stop"], STOP_KEYS, "DIRECT_STOP_FIELDS")
        need(stop["aliveAfterCapture"] is True and stop["stopMarkerPublished"] is True and stop["released"] is True
             and type(stop["exitCode"]) is int and stop["exitCode"] == 0 and stop["escalated"] is False,
             "DIRECT_STOP_NOT_NORMAL")
        elapsed = stop["receiptToExitNs"]
        need(type(elapsed) is str and re.fullmatch(r"0|[1-9][0-9]{0,9}", elapsed) is not None
             and int(elapsed) <= 1_000_000_000, "DIRECT_STOP_BUDGET")
        nonces.append(nonce)
    need(len(set(nonces)) == len(nonces), "DIRECT_NONCE_REUSED")


def check_verification(verification):
    receipt = closed(verification, ("schemaVersion", "qualificationId", "operation", "status", "startedAt",
                                    "finishedAt", "inputs", "checks", "commands", "directCases"),
                     "VERIFICATION_FIELDS")
    need(receipt["schemaVersion"] == "xverse.rtl-verification-receipt/1.0", "VERIFICATION_VERSION")
    need(receipt["operation"] == "qualify" and receipt["status"] == "pass", "VERIFICATION_NOT_PASS")
    match = QUALIFICATION_ID.fullmatch(receipt["qualificationId"]) if type(receipt["qualificationId"]) is str else None
    need(match is not None, "VERIFICATION_QUALIFICATION_ID")
    try:
        datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ")
    except ValueError:
        refuse("VERIFICATION_QUALIFICATION_ID")
    need(valid_timestamp(receipt["startedAt"]) and valid_timestamp(receipt["finishedAt"]), "VERIFICATION_TIME")
    inputs = closed(receipt["inputs"], INPUT_KEYS, "VERIFICATION_INPUT_FIELDS")
    need(is_revision(inputs["sourceRevision"]) and inputs["dirtyDiffDigest"] is None, "VERIFICATION_DIRTY_SOURCE")
    need(inputs["helperRevision"] == HELPER_REVISION, "VERIFICATION_HELPER")
    need(inputs["traceCapability"] in ("none", "vcd"), "VERIFICATION_TRACE")
    need(all(is_digest(inputs[key]) for key in INPUT_KEYS
             if key not in ("sourceRevision", "dirtyDiffDigest", "helperRevision", "traceCapability")),
         "VERIFICATION_INPUT_DIGEST")
    identifiers = check_commands(receipt["commands"], "VERIFICATION_COMMAND")
    order = CHECK_ORDER + (("trace",) if inputs["traceCapability"] == "vcd" else ())
    checks = receipt["checks"]
    need(isinstance(checks, list) and [check.get("checkId") if isinstance(check, dict) else None
                                       for check in checks] == list(order), "VERIFICATION_CHECK_ORDER")
    for check in checks:
        closed(check, ("checkId", "caseIds", "expectedCount", "passedCount", "failedCount", "skippedCount", "status",
                       "commandIds"), "VERIFICATION_CHECK_FIELDS")
        roster = REQUIRED_CASE_IDS[check["checkId"]]
        need(check["caseIds"] == roster and is_int(check["expectedCount"], len(roster), len(roster))
             and is_int(check["passedCount"], len(roster), len(roster)) and is_int(check["failedCount"], 0, 0)
             and is_int(check["skippedCount"], 0, 0) and check["status"] == "pass", "VERIFICATION_CHECK_INCOMPLETE")
        references = check["commandIds"]
        need(isinstance(references, list) and 1 <= len(references) <= 16 and len(set(references)) == len(references)
             and all(type(item) is str and item in identifiers for item in references),
             "VERIFICATION_CHECK_COMMANDS")
    check_direct_cases(receipt)
    need(len(canonical_bytes(receipt)) <= VERIFICATION_LIMIT, "VERIFICATION_LIMIT", "RTL_LIMIT_EXCEEDED")
    return receipt


# -- source provenance and RTL composite (rtl-source-identity.md) ---------------------

def rtl_source_digest(source_files):
    members = [item for item in source_files if item["path"].startswith(FIXTURE + "/rtl/")]
    need([item["path"] for item in members] == [RTL_MEMBER], "RTL_SOURCE_MEMBERSHIP")
    return object_digest([[RTL_MEMBER, members[0]["sha256"]]])


def check_provenance(data, source_files, containing_revision):
    provenance = closed(strict_json(data, 64 * 1024, "SOURCE_PROVENANCE"),
                        ("schemaVersion", "referenceRevision", "successorRevision", "dirtyDiffDigest", "files",
                         "limitations"), "SOURCE_PROVENANCE_FIELDS")
    need(provenance["schemaVersion"] == "xverse.rtl-source-provenance/1.0", "SOURCE_PROVENANCE_VERSION")
    need(provenance["referenceRevision"] == REFERENCE_REVISION, "SOURCE_PROVENANCE_REFERENCE")
    successor = provenance["successorRevision"]
    need(successor is None or (is_revision(successor) and successor not in (REFERENCE_REVISION, containing_revision)),
         "SOURCE_PROVENANCE_SUCCESSOR")
    need(provenance["dirtyDiffDigest"] is None, "SOURCE_PROVENANCE_DIRTY")
    limitations = provenance["limitations"]
    need(isinstance(limitations, list) and len(limitations) <= 16 and all(
        type(item) is str and 0 < len(item) <= 256 and not CONTROL.search(item) for item in limitations),
        "SOURCE_PROVENANCE_LIMITATIONS")
    origin = successor or REFERENCE_REVISION
    files = provenance["files"]
    need(isinstance(files, list) and 1 <= len(files) <= 127, "SOURCE_PROVENANCE_FILES")
    for item in files:
        closed(item, ("path", "sizeBytes", "sha256", "sourceRevision"), "SOURCE_PROVENANCE_FILE")
        need(is_pin_path(item["path"]) and is_int(item["sizeBytes"], 0, 16 * MIB) and is_digest(item["sha256"])
             and item["sourceRevision"] == origin, "SOURCE_PROVENANCE_FILE")
    paths = [item["path"] for item in files]
    need(paths == sorted(set(paths)), "SOURCE_PROVENANCE_ORDER")
    projection = [{key: item[key] for key in ("path", "sizeBytes", "sha256")} for item in files]
    need(projection == [item for item in source_files if item["path"] != PROVENANCE_SOURCE],
         "SOURCE_PROVENANCE_INVENTORY")
    need(rtl_source_digest(projection) == rtl_source_digest(source_files), "SOURCE_PROVENANCE_RTL_CLOSURE")
    return provenance


# -- outer build receipt and all cross-checks (build-receipt.md section 6) ------------

def _pins(items, *, count, size, total, reason):
    need(isinstance(items, list) and 1 <= len(items) <= count, reason)
    aggregate = 0
    for item in items:
        closed(item, ("path", "sizeBytes", "sha256"), reason)
        need(is_pin_path(item["path"]) and is_int(item["sizeBytes"], 0, size) and is_digest(item["sha256"]), reason)
        aggregate += item["sizeBytes"]
    paths = [item["path"] for item in items]
    need(paths == sorted(set(paths)) and aggregate <= total, reason)


def check_build_receipt(members, build, trust, actual_closure, compatibility):
    """Return the admitted outer receipt after every reproducible enrollment-time equality."""
    data = members[BUILD_RECEIPT]
    receipt = closed(strict_json(data, MIB, "BUILD_RECEIPT"), OUTER_KEYS, "BUILD_RECEIPT_FIELDS")
    need(canonical_bytes(receipt) == data, "BUILD_RECEIPT_NONCANONICAL")
    need(receipt["schemaVersion"] == "xverse.rtl-build/1.0", "BUILD_RECEIPT_VERSION")
    need(is_revision(receipt["sourceRevision"]) and receipt["dirtyDiffDigest"] is None, "BUILD_RECEIPT_DIRTY_SOURCE")
    _pins(receipt["sourceFiles"], count=128, size=16 * MIB, total=64 * MIB, reason="BUILD_RECEIPT_SOURCE_FILES")
    tools = receipt["tools"]
    need(isinstance(tools, list) and 1 <= len(tools) <= 16, "BUILD_RECEIPT_TOOLS")
    for tool in tools:
        closed(tool, ("name", "version", "executableSha256"), "BUILD_RECEIPT_TOOLS")
        need(type(tool["name"]) is str and TOOL_NAME.fullmatch(tool["name"]) is not None
             and type(tool["version"]) is str and 1 <= len(tool["version"]) <= 512
             and not ABSOLUTE_HOST_PATH.search(tool["version"]) and is_digest(tool["executableSha256"]),
             "BUILD_RECEIPT_TOOLS")
    names = [tool["name"] for tool in tools]
    need(names == sorted(set(names)) and RECIPE_TOOLS <= set(names), "BUILD_RECEIPT_TOOL_SET")
    need(receipt["helperRevision"] == HELPER_REVISION, "BUILD_RECEIPT_HELPER")
    manifest = closed(receipt["integrationSourceManifest"], ("schemaVersion", "root", "files"),
                      "BUILD_RECEIPT_INTEGRATION")
    need(manifest["schemaVersion"] == "xverse.integration-library-source/1.0"
         and manifest["root"] == "plugins/IntegrationLibrary", "BUILD_RECEIPT_INTEGRATION")
    _pins(manifest["files"], count=1024, size=16 * MIB, total=64 * MIB, reason="BUILD_RECEIPT_INTEGRATION")
    need(len(canonical_bytes(manifest)) <= 262144, "BUILD_RECEIPT_INTEGRATION_LIMIT", "RTL_LIMIT_EXCEEDED")
    patch = closed(receipt["compatibilityPatch"], (*COMPATIBILITY_PATCH, "generatedSha256"), "BUILD_RECEIPT_PATCH")
    need({key: patch[key] for key in COMPATIBILITY_PATCH} == COMPATIBILITY_PATCH and is_digest(patch["generatedSha256"]),
         "BUILD_RECEIPT_PATCH")
    artifacts = closed(receipt["artifacts"], tuple(ARTIFACTS), "BUILD_RECEIPT_ARTIFACTS")
    for key, (path, limit) in ARTIFACTS.items():
        item = closed(artifacts[key], ("path", "sizeBytes", "sha256"), "BUILD_RECEIPT_ARTIFACTS")
        need(item["path"] == path and is_int(item["sizeBytes"], 1, limit) and is_digest(item["sha256"]),
             "BUILD_RECEIPT_ARTIFACTS")
    templates = closed(receipt["templates"], tuple(TEMPLATE_SOURCES), "BUILD_RECEIPT_TEMPLATES")
    for value in templates.values():
        closed(value, ("sizeBytes", "sha256"), "BUILD_RECEIPT_TEMPLATES")
        need(is_int(value["sizeBytes"], 1, MIB) and is_digest(value["sha256"]), "BUILD_RECEIPT_TEMPLATES")
    commands = check_commands(receipt["commands"], "BUILD_RECEIPT_COMMAND")
    limitations = receipt["limitations"]
    need(isinstance(limitations, list) and 1 <= len(limitations) <= 16 and all(
        type(item) is str and 0 < len(item) <= 1024 and not CONTROL.search(item) for item in limitations),
        "BUILD_RECEIPT_LIMITATIONS")
    verification = check_verification(receipt["verification"])
    inputs = verification["inputs"]
    sources = {item["path"]: item for item in receipt["sourceFiles"]}

    # Source revision and cleanliness across receipt, manifest and independent trust.
    need(inputs["sourceRevision"] == receipt["sourceRevision"] == build["sourceRevision"], "SOURCE_REVISION_BINDING")
    need(inputs["sourceFilesDigest"] == object_digest(receipt["sourceFiles"]), "SOURCE_FILES_BINDING")
    need(rtl_source_digest(receipt["sourceFiles"]) == build["rtlSourceDigest"], "RTL_SOURCE_BINDING")
    provenance_pin = sources.get(PROVENANCE_SOURCE)
    provenance = members[SOURCE_PROVENANCE]
    need(provenance_pin is not None and provenance_pin["sizeBytes"] == len(provenance)
         and provenance_pin["sha256"] == bytes_digest(provenance) == build["referenceProvenanceDigest"],
         "SOURCE_PROVENANCE_BINDING")
    check_provenance(provenance, receipt["sourceFiles"], receipt["sourceRevision"])
    need(inputs["toolIdentityDigest"] == object_digest(tools) == build["approvedToolIdentityDigest"], "TOOL_BINDING")
    need(inputs["helperRevision"] == receipt["helperRevision"], "HELPER_BINDING")
    need(inputs["integrationSourceDigest"] == receipt["integrationSourceDigest"] == object_digest(manifest),
         "INTEGRATION_DIGEST_BINDING")
    need(manifest == integration_manifest(trust["renode"]["files"]) == integration_manifest(actual_closure["files"]),
         "INTEGRATION_SOURCE_BINDING")
    originals = [item for item in manifest["files"] if item["path"] == "src/renode_bus.cpp"]
    need(len(originals) == 1 and originals[0]["sha256"] == COMPATIBILITY_PATCH["originalSha256"],
         "COMPATIBILITY_ORIGINAL_BINDING")
    need(inputs["compatibilitySourceDigest"] == patch["generatedSha256"] == artifacts["compatibilitySource"]["sha256"]
         and patch["generatedPath"] == artifacts["compatibilitySource"]["path"], "COMPATIBILITY_BINDING")
    need(len(compatibility) == artifacts["compatibilitySource"]["sizeBytes"]
         and bytes_digest(compatibility) == artifacts["compatibilitySource"]["sha256"], "COMPATIBILITY_REPRODUCTION")
    for key, member, trusted in (("firmware", "firmware.elf", "firmwareDigest"), ("model", "libVtop.so", "modelDigest")):
        actual = members[member]
        need(inputs[trusted] == artifacts[key]["sha256"] == bytes_digest(actual) == build[trusted]
             and artifacts[key]["sizeBytes"] == len(actual), key.upper() + "_BINDING")
    need(inputs["rtlTestDigest"] == artifacts["rtlTest"]["sha256"], "RTL_TEST_BINDING")
    for name, relative in TEMPLATE_SOURCES.items():
        source = sources.get(f"{FIXTURE}/{relative}")
        actual = {"sizeBytes": len(members[name]), "sha256": bytes_digest(members[name])}
        need(source is not None and templates[name] == actual
             == {"sizeBytes": source["sizeBytes"], "sha256": source["sha256"]}, "TEMPLATE_BINDING")
    need(inputs["templateDigest"] == object_digest(templates), "TEMPLATE_DIGEST_BINDING")
    need(canonical_bytes(receipt["commands"]) == canonical_bytes(verification["commands"]) and commands,
         "COMMAND_BINDING")
    need(inputs["renodeClosureDigest"] == trust["renode"]["closureDigest"]
         == object_digest({"files": actual_closure["files"], "links": actual_closure["links"]}), "RUNTIME_BINDING")
    need(inputs["traceCapability"] == build["traceCapability"], "TRACE_CAPABILITY_BINDING")
    need(object_digest(verification) == build["verificationReceiptDigest"], "VERIFICATION_RECEIPT_DIGEST")
    need(bytes_digest(data) == build["buildReceiptDigest"], "BUILD_RECEIPT_DIGEST")
    return receipt


# -- stable identities and bounded projection (enrollment-authoring.md section 2) -----

def fixed_template_pins(members):
    return [{"path": name, "sizeBytes": len(members[name]), "sha256": bytes_digest(members[name])}
            for name in sorted(TEMPLATE_SOURCES)]


def enrollment_id(build):
    return "rtl-enrollment-" + hashlib.sha256(canonical_bytes(build)).hexdigest()


def _reference(digest, size):
    return {"uri": "urn:xverse:artifact:sha256:" + digest[len("sha256:"):], "sha256": digest, "sizeBytes": size}


def enrolled_build(build, sizes):
    """One public tuple projected from the complete selected trust entry and verified sizes."""
    return {
        "enrollmentId": enrollment_id(build), "contractRef": CONTRACT_REF,
        "sourceRevision": build["sourceRevision"], "dirtyDiffDigest": None,
        "bundleManifestDigest": build["bundleManifestDigest"], "rtlSourceDigest": build["rtlSourceDigest"],
        "traceCapability": build["traceCapability"], "verificationReceiptDigest": build["verificationReceiptDigest"],
        "approvedToolIdentityDigest": build["approvedToolIdentityDigest"],
        "firmwareArtifact": _reference(build["firmwareDigest"], sizes["firmware.elf"]),
        "modelArtifact": _reference(build["modelDigest"], sizes["libVtop.so"]),
        "buildReceipt": _reference(build["buildReceiptDigest"], sizes[BUILD_RECEIPT]),
        "sourceProvenance": _reference(build["referenceProvenanceDigest"], sizes[SOURCE_PROVENANCE]),
    }


def enrollment_set_digest(installation_digest, builds):
    return object_digest({"schemaVersion": "xverse.rtl-enrollment-set/1.0", "installationDigest": installation_digest,
                          "enrolledBuilds": builds})


def global_trace_formats(builds):
    """Host trace formats (enrollment-authoring.md: M1 `[none]`, M2 `[none, vcd]`).

    STV-T007 decision: the M2 formats are advertised only when an enrolled build carries the
    independently qualified `vcd` capability (RV-T005 trace qualification); otherwise the host stays at
    the M1 `[none]`. Per-build choices remain the intersection with each build's own capability, so a
    trace-capable descriptor never upgrades a `none` build.
    """
    return ("none", "vcd") if any(item["traceCapability"] == "vcd" for item in builds) else ("none",)


def hardware_verification_extension(installation_digest, builds, *, trace_formats=("none",)):
    """The complete closed `hardwareVerification` descriptor extension."""
    builds = sorted(deepcopy(builds), key=lambda item: item["enrollmentId"])
    identities = [item["enrollmentId"] for item in builds]
    tuples = {(item["firmwareArtifact"]["sha256"], item["modelArtifact"]["sha256"], item["buildReceipt"]["sha256"])
              for item in builds}
    need(len(builds) <= 4 and len(set(identities)) == len(builds) and len(tuples) == len(builds),
         "ENROLLMENT_INVENTORY_AMBIGUOUS")
    need((installation_digest is None) == (not builds), "ENROLLMENT_INSTALLATION_DIGEST")
    formats = list(trace_formats)
    need(formats in (["none"], ["none", "vcd"]), "ENROLLMENT_TRACE_FORMATS")
    extension = {
        "contractVersion": "1.0", "profileNamespace": "io.xverse.verification.rtl", "contractRefs": [CONTRACT_REF],
        "resultSchema": "xverse.hardware-result/1.0", "caseIds": list(CASES), "traceFormats": formats,
        "externalComparison": formats == ["none", "vcd"], "installationDigest": installation_digest,
        "enrollmentSetDigest": enrollment_set_digest(installation_digest, builds), "enrolledBuilds": builds,
    }
    need(len(canonical_bytes(extension)) <= 16 * 1024, "ENROLLMENT_EXTENSION_LIMIT", "RTL_LIMIT_EXCEEDED")
    return extension


# -- private content-addressed installation ------------------------------------------

def _verify_published(target, members):
    with directory(target, "STAGED_INSTALLATION_UNSAFE") as descriptor:
        info = os.fstat(descriptor)
        need(info.st_uid == os.geteuid() and not stat.S_IMODE(info.st_mode) & 0o077, "STAGED_INSTALLATION_UNSAFE")
        need(sorted(os.listdir(descriptor)) == sorted(members), "STAGED_INSTALLATION_MEMBERS")
        for name, data in members.items():
            staged, _size, _value = read_member(descriptor, name, MEMBER_LIMITS.get(name, TEXT_LIMIT),
                                                "STAGED_INSTALLATION_MEMBER")
            need(staged == data, "STAGED_INSTALLATION_CHANGED")
            entry = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
            need(entry.st_uid == os.geteuid() and not stat.S_IMODE(entry.st_mode) & 0o077,
                 "STAGED_INSTALLATION_UNSAFE")


def _discard(anchor, staging, identity):
    try:
        remove_tree(anchor, staging, expected_identity=identity)
    except (OSError, SafeIOError):
        pass


def publish_installation(anchor, manifest_digest, members):
    """Atomically publish verified members at <data>/provider-installations/<provider>/<hex>."""
    base = Path(anchor.path, *INSTALLATIONS)
    target = base / manifest_digest[len("sha256:"):]
    try:
        make_directory(anchor, base, parents=True)
        try:
            stat_file(anchor, target)
            exists = True
        except SafeIOError as error:
            if error.code != "FILE_MISSING":
                raise
            exists = False
        if not exists:
            staging = base / (".staging-" + secrets.token_hex(8))
            with create_directory(anchor, staging) as staged:
                info = os.fstat(staged.descriptor)
                identity = (info.st_dev, info.st_ino)
                try:
                    for name in sorted(members):
                        with open_write(staged, staging / name) as stream:
                            if stream.write(members[name]) != len(members[name]):
                                raise SafeIOError("WRITE_FAILED")
                except BaseException:
                    _discard(anchor, staging, identity)
                    raise
            try:
                _verify_published(staging, members)
                publish_directory(anchor, staging, target, expected_identity=identity)
            except SafeIOError as error:
                _discard(anchor, staging, identity)
                if error.code != "TARGET_EXISTS":
                    raise
            except BaseException:
                _discard(anchor, staging, identity)
                raise
    except SafeIOError:
        refuse("STAGED_INSTALLATION_UNAVAILABLE", "RTL_INSTALLATION_UNAVAILABLE")
    _verify_published(target, members)
    return target


# -- the frozen enrolled installation -------------------------------------------------

class Enrollment:
    """Frozen private enrollment authority. Host paths and preimages never leave it."""

    provider_id = PROVIDER_ID

    def __init__(self, *, anchor, paths, trust_bytes_digest, trust_document, selected_build, closure, members,
                 staged_root, host_binding_value, implementation, preimage, extension, firmware, model, apphost):
        self._anchor = anchor
        self._paths = dict(paths)
        self._trust_bytes_digest = trust_bytes_digest
        self._trust = deepcopy(trust_document)
        self._build = deepcopy(selected_build)
        self._closure = deepcopy(closure)
        self._members = {name: {"sizeBytes": len(data), "sha256": bytes_digest(data)} for name, data in members.items()}
        self._staged_root = staged_root
        self._host_binding = deepcopy(host_binding_value)
        self._implementation = deepcopy(implementation)
        self._preimage = deepcopy(preimage)
        self._installation_digest = object_digest(preimage)
        self._extension = deepcopy(extension)
        self._facts = {"firmware": firmware, "model": model, "apphost": apphost}
        self._lock = threading.Lock()
        self._latched = None

    def __repr__(self):
        return f"<Enrollment {PROVIDER_ID} {self._installation_digest}>"

    # Public, path-free identities.
    @property
    def installation_digest(self):
        return self._installation_digest

    @property
    def implementation_digest(self):
        return self._preimage["implementationDigest"]

    @property
    def enrollment_set_digest(self):
        return self._extension["enrollmentSetDigest"]

    @property
    def selected_build(self):
        return deepcopy(self._build)

    @property
    def member_pins(self):
        return deepcopy(self._members)

    @property
    def runtime(self):
        return deepcopy(self._preimage["runtime"])

    @property
    def fixed_templates(self):
        return deepcopy(self._preimage["fixedTemplates"])

    @property
    def native_facts(self):
        return deepcopy(self._facts)

    def hardware_verification(self):
        return deepcopy(self._extension)

    def installation_record(self):
        """Bounded, path-free installation facts for frozen run metadata."""
        return {"providerId": PROVIDER_ID, "contractRef": CONTRACT_REF,
                "installationDigest": self._installation_digest,
                "implementationDigest": self.implementation_digest,
                "enrollmentSetDigest": self.enrollment_set_digest, "selectedBuild": self.selected_build,
                "runtime": self.runtime, "fixedTemplates": self.fixed_templates}

    # Private backend-only bindings for the later preparation task.
    @property
    def staged_directory(self):
        return self._staged_root

    @property
    def renode_root(self):
        return self._paths["renodeRoot"]

    @property
    def renode_apphost(self):
        return self._paths["renodeRoot"] / RENODE_APPHOST

    def _latch(self, code, reason):
        with self._lock:
            if self._latched is None:
                self._latched = (code, reason)
            code, reason = self._latched
        raise InstallationError(code, reason)

    def _check_latch(self):
        with self._lock:
            latched = self._latched
        if latched is not None:
            raise InstallationError(*latched)

    def check_trust_record(self):
        """Recheck the independently selected trust file's original bytes."""
        self._check_latch()
        try:
            data, _size, value = read_file(self._paths["trustRecord"], TRUST_LIMIT, "TRUST_RECORD")
        except InstallationError:
            self._latch("RTL_INSTALLATION_CHANGED", "TRUST_RECORD_CHANGED")
        if value != self._trust_bytes_digest:
            self._latch("RTL_INSTALLATION_CHANGED", "TRUST_RECORD_CHANGED")
        return data

    def verify_current(self, *, deadline=None):
        """Full current recheck before start; any observed mutation latches unavailability."""
        self._check_latch()
        self.check_trust_record()
        try:
            implementation = implementation_preimage(installed_platform_revision(), implementation_files())
            binding = host_binding(self._anchor, bundle_root=self._paths["bundleRoot"],
                                   renode_root=self._paths["renodeRoot"], trust_record=self._paths["trustRecord"])
            members = read_bundle(self._paths["bundleRoot"])
            closure = runtime_closure(self._paths["renodeRoot"], deadline=deadline)
        except InstallationError as error:
            self._latch("RTL_INSTALLATION_CHANGED", error.reason)
        if (object_digest(implementation) != self.implementation_digest
                or object_digest(binding) != self._preimage["hostBindingDigest"]
                or {name: {"sizeBytes": len(data), "sha256": bytes_digest(data)} for name, data in members.items()}
                != self._members
                or object_digest(closure) != self._preimage["runtime"]["closureDigest"]):
            self._latch("RTL_INSTALLATION_CHANGED", "ENROLLED_INPUT_CHANGED")
        try:
            _verify_published(self._staged_root, members)
        except InstallationError as error:
            self._latch("RTL_INSTALLATION_CHANGED", error.reason)
        return self._installation_digest

    def read_original_member(self, enrollment_id_value, artifact_kind, set_digest):
        """Original enrolled receipt/provenance bytes for the pre-run read endpoint."""
        self.check_trust_record()
        if set_digest != self.enrollment_set_digest:
            raise InstallationError("RTL_INSTALLATION_CHANGED", "ENROLLMENT_SET_STALE")
        build = next((item for item in self._extension["enrolledBuilds"] if item["enrollmentId"] == enrollment_id_value),
                     None)
        name = KIND_MEMBERS.get(artifact_kind)
        if build is None or name is None:
            raise InstallationError("RTL_ARTIFACT_UNAVAILABLE", "ENROLLMENT_MEMBER_UNAVAILABLE")
        reference = build["buildReceipt" if artifact_kind == "build-receipt" else "sourceProvenance"]
        limit = KIND_LIMITS[artifact_kind]
        if reference["sizeBytes"] > limit:
            raise InstallationError("RTL_LIMIT_EXCEEDED", "ENROLLMENT_MEMBER_LIMIT")
        try:
            data, size, value = read_file(self._staged_root / name, limit, "STAGED_INSTALLATION_MEMBER")
        except InstallationError as error:
            if error.code == "RTL_LIMIT_EXCEEDED":
                self._latch("RTL_ARTIFACT_MISMATCH", "ENROLLMENT_MEMBER_CHANGED")
            if error.reason.endswith("_MISSING"):
                self._latch("RTL_INSTALLATION_CHANGED", "ENROLLMENT_MEMBER_LOST")
            self._latch("RTL_ARTIFACT_MISMATCH", "ENROLLMENT_MEMBER_CHANGED")
        if size != reference["sizeBytes"] or value != reference["sha256"] or self._members[name]["sha256"] != value:
            self._latch("RTL_ARTIFACT_MISMATCH", "ENROLLMENT_MEMBER_CHANGED")
        try:
            parsed = strict_json(data, limit, "ENROLLMENT_MEMBER")
        except InstallationError:
            self._latch("RTL_ARTIFACT_MISMATCH", "ENROLLMENT_MEMBER_MALFORMED")
        if artifact_kind == "build-receipt" and canonical_bytes(parsed) != data:
            self._latch("RTL_ARTIFACT_MISMATCH", "ENROLLMENT_MEMBER_MALFORMED")
        return dict(reference), data


def enroll(anchor, *, renode_root, bundle_root, trust_record):
    """Explicit native-host enrollment; any refusal raises InstallationError before publication."""
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        refuse("LINUX_X86_64_REQUIRED", "RTL_INSTALLATION_UNAVAILABLE")
    paths = {"renodeRoot": host_path(renode_root, "RENODE_ROOT_PATH_UNSAFE"),
             "bundleRoot": host_path(bundle_root, "BUNDLE_ROOT_PATH_UNSAFE"),
             "trustRecord": host_path(trust_record, "TRUST_RECORD_PATH_UNSAFE")}
    need(not paths["trustRecord"].is_relative_to(paths["bundleRoot"]), "TRUST_RECORD_INSIDE_BUNDLE",
         "RTL_INSTALLATION_UNAVAILABLE")
    need(not paths["bundleRoot"].is_relative_to(paths["renodeRoot"])
         and not paths["renodeRoot"].is_relative_to(paths["bundleRoot"]), "BUNDLE_RUNTIME_OVERLAP",
         "RTL_INSTALLATION_UNAVAILABLE")

    # 1. Freeze the independent trust bytes and the direct runtime root.
    try:
        trust_bytes, _size, trust_bytes_digest = read_file(paths["trustRecord"], TRUST_LIMIT, "TRUST_RECORD")
    except InstallationError as error:
        code = error.code if error.code == "RTL_LIMIT_EXCEEDED" else "RTL_INSTALLATION_UNAVAILABLE"
        raise InstallationError(code, error.reason) from None
    trust = parse_trust(trust_bytes)
    closure = runtime_closure(paths["renodeRoot"])
    need(closure["files"] == trust["renode"]["files"] and closure["links"] == trust["renode"]["links"],
         "RUNTIME_CLOSURE_DIFFERS")
    by_path = {item["path"]: item for item in closure["files"]}
    need(RENODE_APPHOST in by_path, "RUNTIME_APPHOST_MISSING")
    with directory(paths["renodeRoot"], "RUNTIME_ROOT_UNSAFE") as root:
        need(os.stat(RENODE_APPHOST, dir_fd=root, follow_symlinks=False).st_mode & 0o100, "RUNTIME_APPHOST_NOT_EXECUTABLE")
        apphost, _size, value = read_member(root, RENODE_APPHOST, 256 * MIB, "RUNTIME_APPHOST")
        need(value == by_path[RENODE_APPHOST]["sha256"], "RUNTIME_APPHOST_CHANGED")
    apphost_facts = check_apphost(apphost)
    original = by_path.get(COMPATIBILITY_PATCH["sourcePath"])
    need(original is not None, "COMPATIBILITY_ORIGINAL_MISSING")
    source, _size, value = read_file(paths["renodeRoot"] / COMPATIBILITY_PATCH["sourcePath"], MIB,
                                     "RUNTIME_INTEGRATION_SOURCE")
    need(value == original["sha256"], "RUNTIME_INTEGRATION_SOURCE_CHANGED")
    compatibility = compatibility_source(source)

    # 2. The requested bundle's original manifest bytes select one complete trusted build.
    members = read_bundle(paths["bundleRoot"])
    manifest_digest = bytes_digest(members[MANIFEST])
    selected = [build for build in trust["builds"] if build["bundleManifestDigest"] == manifest_digest]
    need(len(selected) == 1, "BUNDLE_NOT_TRUSTED")
    build = selected[0]
    manifest = check_manifest(members)
    need(manifest["sourceRevision"] == build["sourceRevision"]
         and manifest["buildReceiptDigest"] == build["buildReceiptDigest"], "BUNDLE_TRUST_BINDING")

    # 3. Embedded verification receipt, provenance and every reproducible cross-check.
    check_build_receipt(members, build, trust, closure, compatibility)
    firmware = check_firmware(members["firmware.elf"])
    model = check_model(members["libVtop.so"])

    # 4. Stable identity from actual implementation bytes and the private host binding.
    anchor_binding = host_binding(anchor, bundle_root=paths["bundleRoot"], renode_root=paths["renodeRoot"],
                                  trust_record=paths["trustRecord"])
    implementation = implementation_preimage(installed_platform_revision(), implementation_files())
    preimage = installation_preimage(
        implementation_digest=object_digest(implementation),
        host_binding_digest=object_digest(anchor_binding),
        trust_record_bytes_digest=trust_bytes_digest,
        selected_build=build,
        runtime={"version": trust["renode"]["version"], "archiveSha256": trust["renode"]["archiveSha256"],
                 "closureDigest": trust["renode"]["closureDigest"]},
        fixed_templates=fixed_template_pins(members),
    )
    installation_digest = object_digest(preimage)
    sizes = {name: len(data) for name, data in members.items()}
    extension = hardware_verification_extension(installation_digest, [enrolled_build(build, sizes)],
                                                trace_formats=global_trace_formats([build]))

    # 5. Publish the private immutable copy only after every check passed.
    staged = {name: members[name] for name in [*BUNDLE_ROLES, MANIFEST]}
    staged_root = publish_installation(anchor, manifest_digest, staged)
    return Enrollment(anchor=anchor, paths=paths, trust_bytes_digest=trust_bytes_digest, trust_document=trust,
                      selected_build=build, closure=closure, members=staged, staged_root=staged_root,
                      host_binding_value=anchor_binding, implementation=implementation, preimage=preimage,
                      extension=extension, firmware=firmware, model=model, apphost=apphost_facts)
