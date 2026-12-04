"""Closed, strict public shapes for RTL hardware verification (platform 024 enrollment.schema.json).

STV-T002 owns the pre-run enrollment projection and the original-member read envelope.
Later tasks add run-result, artifact, import and comparison shapes in this module.
Schema validation never authorizes execution; semantic checks remain in the readers.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONTRACT_REF = "urn:xverse:verification:m55-apb3-reference:v1"
ARTIFACT_SCHEMA_VERSION = "xverse.rtl-enrollment-artifact/1.0"
MAX_ARTIFACT_ENVELOPE_BYTES = 1_400_000
MAX_RECEIPT_BYTES = 1_048_576
MAX_PROVENANCE_BYTES = 65_536
DIGEST_PATTERN = r"^sha256:[0-9a-f]{64}$"
ENROLLMENT_ID_PATTERN = r"^rtl-enrollment-[0-9a-f]{64}$"
ARTIFACT_URI_PATTERN = r"^urn:xverse:artifact:sha256:[0-9a-f]{64}$"
BASE64_PATTERN = r"^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$"

Digest = Annotated[str, Field(pattern=DIGEST_PATTERN)]
EnrollmentId = Annotated[str, Field(pattern=ENROLLMENT_ID_PATTERN)]
ArtifactUri = Annotated[str, Field(pattern=ARTIFACT_URI_PATTERN)]
ArtifactKind = Literal["build-receipt", "source-provenance"]
FILE_NAMES = {"build-receipt": "build-receipt.json", "source-provenance": "reference-provenance.json"}


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class EnrolledArtifactReference(Closed):
    uri: ArtifactUri
    sha256: Digest
    sizeBytes: int = Field(ge=1, le=16_777_216)

    @model_validator(mode="after")
    def content_address(self):
        if self.uri.rsplit(":", 1)[-1] != self.sha256[len("sha256:"):]:
            raise ValueError("The artifact URI must name its own SHA-256.")
        return self


class EnrolledBuild(Closed):
    enrollmentId: EnrollmentId
    contractRef: Literal["urn:xverse:verification:m55-apb3-reference:v1"]
    sourceRevision: str = Field(pattern=r"^[0-9a-f]{40}$")
    dirtyDiffDigest: None
    bundleManifestDigest: Digest
    rtlSourceDigest: Digest
    traceCapability: Literal["none", "vcd"]
    verificationReceiptDigest: Digest
    approvedToolIdentityDigest: Digest
    firmwareArtifact: EnrolledArtifactReference
    modelArtifact: EnrolledArtifactReference
    buildReceipt: EnrolledArtifactReference
    sourceProvenance: EnrolledArtifactReference

    @model_validator(mode="after")
    def member_bounds(self):
        if (self.firmwareArtifact.sizeBytes > 1_048_576 or self.buildReceipt.sizeBytes > MAX_RECEIPT_BYTES
                or self.sourceProvenance.sizeBytes > MAX_PROVENANCE_BYTES):
            raise ValueError("An enrolled member exceeds its bound.")
        return self


class HardwareVerificationExtension(Closed):
    """The complete closed descriptor extension; hash relations are checked separately."""

    contractVersion: Literal["1.0"]
    profileNamespace: Literal["io.xverse.verification.rtl"]
    contractRefs: list[Literal["urn:xverse:verification:m55-apb3-reference:v1"]] = Field(min_length=1, max_length=1)
    resultSchema: Literal["xverse.hardware-result/1.0"]
    caseIds: list[Literal["poll-and-irq", "irq-disconnected"]] = Field(min_length=2, max_length=2)
    traceFormats: list[Literal["none", "vcd"]] = Field(min_length=1, max_length=2)
    externalComparison: bool
    installationDigest: Digest | None
    enrollmentSetDigest: Digest
    enrolledBuilds: list[EnrolledBuild] = Field(max_length=4)

    @model_validator(mode="after")
    def closed_relations(self):
        if self.caseIds != ["poll-and-irq", "irq-disconnected"] or self.traceFormats not in (["none"], ["none", "vcd"]):
            raise ValueError("Fixed case or trace lists differ.")
        if self.externalComparison is not (self.traceFormats == ["none", "vcd"]):
            raise ValueError("External comparison is admitted only with the M2 trace formats.")
        if (self.installationDigest is None) != (not self.enrolledBuilds):
            raise ValueError("A nonempty inventory requires an installation digest.")
        identities = [build.enrollmentId for build in self.enrolledBuilds]
        if identities != sorted(set(identities)):
            raise ValueError("Enrolled builds are unique and sorted by enrollmentId.")
        return self


class EnrollmentArtifact(Closed):
    uri: ArtifactUri
    sha256: Digest
    sizeBytes: int = Field(ge=1, le=MAX_RECEIPT_BYTES)
    fileName: Literal["build-receipt.json", "reference-provenance.json"]
    mediaType: Literal["application/json"]


class EnrollmentArtifactResponse(Closed):
    """Original host-enrolled build receipt or source provenance bytes, base64 encoded."""

    schemaVersion: Literal["xverse.rtl-enrollment-artifact/1.0"]
    providerId: Literal["renode.verilator"]
    enrollmentId: EnrollmentId
    enrollmentSetDigest: Digest
    artifactKind: ArtifactKind
    artifact: EnrollmentArtifact
    encoding: Literal["base64"]
    contentBase64: str = Field(min_length=4, max_length=1_398_104, pattern=BASE64_PATTERN)

    @model_validator(mode="after")
    def kind_bounds(self):
        if self.artifact.fileName != FILE_NAMES[self.artifactKind]:
            raise ValueError("The fixed file name differs from the artifact kind.")
        if self.artifactKind == "source-provenance" and (
                self.artifact.sizeBytes > MAX_PROVENANCE_BYTES or len(self.contentBase64) > 87_384):
            raise ValueError("Source provenance exceeds its bound.")
        if self.artifact.uri.rsplit(":", 1)[-1] != self.artifact.sha256[len("sha256:"):]:
            raise ValueError("The artifact URI must name its own SHA-256.")
        return self


# ===================================================================================
# STV-T006 — typed `xverse.hardware-result/1.0` run projection (runtime-and-evidence.md
# "Result model and reducer", provenance.schema.json, capture.schema.json).
# ===================================================================================

RESULT_SCHEMA_VERSION = "xverse.hardware-result/1.0"
MAX_RESULT_BYTES = 64 * 1024
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
SOURCE_ID_PATTERN = r"^(lc|hw)-[0-9a-f]{32}$"
ARTIFACT_ID_PATTERN = r"^a-[0-9a-f]{32}$"
DECIMAL_PATTERN = r"^(0|[1-9][0-9]*)$"
REVISION_PATTERN = r"^[0-9a-f]{40}$"
REASON_CODES = ("RTL_READY_MISSING", "RTL_READY_INVALID", "RTL_STARTUP_TIMEOUT", "RTL_CANCELLED", "RTL_WALL_TIMEOUT",
                "RTL_PROCESS_EXITED_UNEXPECTEDLY", "RTL_RESULT_MISSING", "RTL_RESULT_INVALID",
                "RTL_RESULT_IDENTITY_MISMATCH", "RTL_FIRMWARE_FAILED", "RTL_OBSERVATION_MISMATCH", "RTL_CLEANUP_FAILED",
                "RTL_CLEANUP_UNKNOWN", "RTL_SOURCE_CHANGED", "RTL_ARTIFACT_UNAVAILABLE", "RTL_TRACE_PARTIAL",
                "RTL_TRACE_UNAVAILABLE", "RTL_INSTALLATION_CHANGED", "RTL_RUN_ROOT_FULL")
STOP_REASONS = ("completed", "user-stop", "user-cancel", "startup-timeout", "wall-timeout", "unexpected-exit",
                "result-missing", "result-invalid", "ownership-unknown")

Id = Annotated[str, Field(min_length=1, max_length=128, pattern=ID_PATTERN)]
SourceId = Annotated[str, Field(pattern=SOURCE_ID_PATTERN)]
ArtifactId = Annotated[str, Field(pattern=ARTIFACT_ID_PATTERN)]
DecimalString = Annotated[str, Field(max_length=32, pattern=DECIMAL_PATTERN)]
Revision = Annotated[str, Field(pattern=REVISION_PATTERN)]
U32 = Annotated[int, Field(ge=0, le=4294967295)]
ReasonCode = Literal[
    "RTL_READY_MISSING", "RTL_READY_INVALID", "RTL_STARTUP_TIMEOUT", "RTL_CANCELLED", "RTL_WALL_TIMEOUT",
    "RTL_PROCESS_EXITED_UNEXPECTEDLY", "RTL_RESULT_MISSING", "RTL_RESULT_INVALID", "RTL_RESULT_IDENTITY_MISMATCH",
    "RTL_FIRMWARE_FAILED", "RTL_OBSERVATION_MISMATCH", "RTL_CLEANUP_FAILED", "RTL_CLEANUP_UNKNOWN",
    "RTL_SOURCE_CHANGED", "RTL_ARTIFACT_UNAVAILABLE", "RTL_TRACE_PARTIAL", "RTL_TRACE_UNAVAILABLE",
    "RTL_INSTALLATION_CHANGED", "RTL_RUN_ROOT_FULL"]
StopReason = Literal["completed", "user-stop", "user-cancel", "startup-timeout", "wall-timeout", "unexpected-exit",
                     "result-missing", "result-invalid", "ownership-unknown"]
CaseId = Literal["poll-and-irq", "irq-disconnected"]
ContractRef = Literal["urn:xverse:verification:m55-apb3-reference:v1"]


class HardwareCaptureWords(Closed):
    verdictWord: U32
    irqCount: U32
    mailboxResult: U32
    stage: U32
    ipStatus: U32
    ipResult: U32
    pending: U32


class HardwareCaptureSnapshot(Closed):
    phase: Literal["after-run", "after-settle"]
    requestedVirtualTimeNs: Literal[100000000, 110000000]
    raw: HardwareCaptureWords

    @model_validator(mode="after")
    def requested_pair(self):
        if {"after-run": 100000000, "after-settle": 110000000}[self.phase] != self.requestedVirtualTimeNs:
            raise ValueError("The phase and its requested virtual duration differ.")
        return self


class HardwareCaptureData(Closed):
    """Original raw capture.schema.json object; requestedVirtualTimeNs is a requested duration only."""

    schemaVersion: Literal["xverse.hardware-capture/1.0"]
    runId: Id
    snapshotId: Id
    captureNonce: str = Field(pattern=r"^[0-9a-f]{32}$")
    planDigest: Digest
    inputSemanticDigest: Digest
    contractRef: ContractRef
    caseId: CaseId
    firmwareDigest: Digest
    modelDigest: Digest
    installationDigest: Digest
    snapshots: list[HardwareCaptureSnapshot] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def snapshot_order(self):
        if [item.phase for item in self.snapshots] != ["after-run", "after-settle"]:
            raise ValueError("Snapshots are exactly after-run then after-settle.")
        return self


class HardwareCapture(Closed):
    byteDigest: Digest
    data: HardwareCaptureData


class HardwareSource(Closed):
    sourceId: SourceId
    role: Literal["lifecycle", "hardware-verification"]
    availability: Literal["available", "unavailable"]
    integrity: Literal["valid", "invalid", "unavailable"]
    recordedStatus: Literal["complete", "incomplete", "unassessed"] | None
    assessedStatus: Literal["complete", "incomplete"] | None


class HardwareExecution(Closed):
    studioState: str = Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z_-]*$")
    maestroState: Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z_-]*$")] | None
    childState: Literal["running", "exited", "unknown", "released"] | None
    processExitCode: None
    exitCodeAvailability: Literal["unsupported-by-public-handle"]
    stopReason: StopReason | None
    cleanup: Literal["released", "failed", "unknown"]


class HardwareProvider(Closed):
    providerId: Literal["renode.verilator"]
    version: Literal["0.1.0"]
    implementationDigest: Digest


class HardwareBaseline(Closed):
    revision: Revision
    dirtyDiffDigest: Digest | None


class HardwareBaselines(Closed):
    platform: HardwareBaseline
    studio: HardwareBaseline
    reference: HardwareBaseline


class HardwareArtifactReference(Closed):
    """A retained original member in the hardware source; the fixed internal path is replaced by its ID."""

    artifactId: ArtifactId
    sizeBytes: int = Field(ge=1, le=MAX_RECEIPT_BYTES)
    sha256: Digest


class HardwareBuildReferences(Closed):
    receipt: HardwareArtifactReference
    sourceProvenance: HardwareArtifactReference

    @model_validator(mode="after")
    def provenance_bound(self):
        if self.sourceProvenance.sizeBytes > MAX_PROVENANCE_BYTES:
            raise ValueError("Source provenance exceeds its bound.")
        return self


class HardwareTool(Closed):
    name: str = Field(min_length=1, max_length=128)
    version: str = Field(min_length=1, max_length=128)
    executableSha256: Digest


class HardwareProvenance(Closed):
    """Immutable projection of the verified retained provenance.json; no inline receipt contents."""

    artifactId: ArtifactId
    digest: Digest
    provider: HardwareProvider
    baselines: HardwareBaselines
    build: HardwareBuildReferences
    tools: list[HardwareTool] = Field(min_length=1, max_length=16)
    generatedScriptDigest: Digest | None
    launchDigest: Digest | None


class HardwareHostClock(Closed):
    domain: Literal["host-monotonic-elapsed"]
    unit: Literal["ns"]
    origin: Literal["backend-task-entry"]
    finalObservationValue: DecimalString | None


class HardwareRequestedVirtualClock(Closed):
    """Requested cumulative RunFor durations; explicitly not an observed clock."""

    unit: Literal["ns"]
    afterRun: Literal["100000000"]
    afterSettle: Literal["110000000"]
    observed: Literal[False]


class HardwareRtlClock(Closed):
    domain: Literal["rtl-reference-rising-edges"]
    unit: Literal["cycle"]
    configuredHz: Literal[1000000]
    origin: Literal["before-first-reset-tick"]
    includesReset: Literal[True]
    assertedResetCycles: Literal[1]
    releasedResetCycles: Literal[1]
    tickMeaning: Literal["completed-rising-edge"]
    lastCycle: DecimalString | None
    vcdTimescale: Literal["1 ns"] | None
    timestampMapping: Literal["no-cross-domain-mapping"]

    @model_validator(mode="after")
    def measured_only(self):
        if self.vcdTimescale is None and self.lastCycle is not None:
            raise ValueError("A cycle is reported only with a recorded VCD timescale.")
        return self


class HardwareClocks(Closed):
    host: HardwareHostClock
    requestedVirtual: HardwareRequestedVirtualClock
    rtl: HardwareRtlClock


class HardwareTrace(Closed):
    status: Literal["disabled", "complete", "partial", "unavailable"]
    artifactId: ArtifactId | None
    bytes: int = Field(ge=0, le=8388608)
    lastCycle: DecimalString | None
    clockDomain: Literal["rtl-reference-rising-edges"]
    origin: Literal["before-first-reset-tick"]
    includesReset: Literal[True]
    tickMeaning: Literal["completed-rising-edge"]
    reason: Literal["byte-cap", "cycle-cap", "io-error", "missing-signals", "close-incomplete", "missing-status",
                    "integrity-invalid"] | None


class HardwareResult(Closed):
    """Closed read-only `xverse.hardware-result/1.0` projection; every axis stays independent."""

    schemaVersion: Literal["xverse.hardware-result/1.0"]
    runId: Id
    snapshotId: Id
    caseId: CaseId
    contractRef: ContractRef
    planDigest: Digest
    inputSemanticDigest: Digest
    firmwareDigest: Digest
    modelDigest: Digest
    installationDigest: Digest
    rtlSourceDigest: Digest
    functionalConfigDigest: Digest
    sources: list[HardwareSource] = Field(min_length=2, max_length=2)
    expectedOutcome: Literal["firmware-pass", "missing-irq-failure"]
    firmwareVerdict: Literal["pass", "fail", "unknown"]
    caseAssessment: Literal["pass", "fail", "indeterminate", "error"]
    execution: HardwareExecution
    capture: HardwareCapture | None
    provenance: HardwareProvenance | None
    clocks: HardwareClocks | None
    reasonCodes: list[ReasonCode] = Field(max_length=16)
    trace: HardwareTrace
    limitations: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(max_length=16)

    @model_validator(mode="after")
    def closed_relations(self):
        if [source.role for source in self.sources] != ["lifecycle", "hardware-verification"]:
            raise ValueError("Sources are exactly lifecycle then hardware-verification.")
        if [source.sourceId[:3] for source in self.sources] != ["lc-", "hw-"]:
            raise ValueError("Source IDs carry their role prefix.")
        if self.sources[0].sourceId[3:] != self.sources[1].sourceId[3:]:
            raise ValueError("Both sources describe the same run.")
        if len(set(self.reasonCodes)) != len(self.reasonCodes):
            raise ValueError("Reason codes are unique.")
        if self.expectedOutcome != {"poll-and-irq": "firmware-pass",
                                    "irq-disconnected": "missing-irq-failure"}[self.caseId]:
            raise ValueError("The expected outcome is fixed by the case.")
        if self.capture is None and self.firmwareVerdict != "unknown":
            raise ValueError("Without a verified capture the firmware verdict is unknown.")
        if self.capture is None and self.caseAssessment in ("pass", "fail"):
            raise ValueError("Without a verified capture the case cannot be assessed.")
        if self.capture is not None and (self.capture.data.runId, self.capture.data.snapshotId, self.capture.data.caseId) \
                != (self.runId, self.snapshotId, self.caseId):
            raise ValueError("The capture belongs to this run.")
        if (self.provenance is None) != (self.clocks is None):
            raise ValueError("Clocks are projected only from retained provenance.")
        return self
